"""Charge-aware, digest-bound dispatch for the optional native critic."""
from ..contracts import Error, digest
from ..db import Job, Workspace, db, lock_row
from ..finance import (
    compute_token_cost_micro,
    lookup_price_card,
    micro_to_usd,
    production_headroom_usd,
    record_or_reconcile_billable_event,
)
from ..providers.http import ProviderError
from ..spending import require_remote
from .av_provider import GeminiAVEvaluator
from .review import validate_review


def verified_av_duration(qa):
    """Only request full AV coverage when both decoded streams span the candidate."""
    import math

    if not (qa.get("analysis") or {}).get("full_decode"):
        return None
    try:
        probe = qa["ffprobe"]
        duration = float(probe["format"]["duration"])
        if not math.isfinite(duration) or duration <= 0:
            return None
        tolerance = min(0.5, duration * 0.05)
        for kind in ("video", "audio"):
            streams = [s for s in probe["streams"] if s["codec_type"] == kind]
            if len(streams) != 1:
                return None
            stream = streams[0]
            start = float(stream.get("start_time", 0))
            end = start + float(stream["duration"])
            if not (abs(start) <= tolerance and abs(end - duration) <= tolerance):
                return None
        return duration
    except (TypeError, KeyError, ValueError, OverflowError):
        return None


def estimate(session, model, duration, windows=None):
    evaluator = GeminiAVEvaluator(model)
    card = lookup_price_card(session, provider="gemini", model=model, capability="llm")
    if not card or card.verified_status not in {"official_verified", "override"}:
        raise Error("PRICING_UNAVAILABLE", "Native critic pricing is unavailable.", 409)
    # Planning allows four dense windows. At dispatch charge for only the requested windows.
    count = 4 if windows is None else len(windows)
    tokens = evaluator.estimate_tokens(duration, windows or [])
    if windows is None:
        tokens += int(min(24, duration * 4) * 4 * 66)
    amount = compute_token_cost_micro(card, input_tokens=tokens + 4096 * (count + 2),
                                      output_tokens=4096 * (count + 2), include_fixed=True) + 1
    return amount, card.id


def evaluate_once(conf, job_id, run_id, lease_check, credentials, policy, **media):
    cfg = policy["av_evaluator"]
    if cfg.get("authorized") is not True or cfg.get("provider") != "gemini":
        return None, "Native review was not authorized."
    model, sha = cfg["model"], media["candidate_sha256"]
    key = digest([run_id, job_id, model, sha])
    with db(conf, write=True) as session:
        row = lock_row(session, Job, job_id)
        lease_check(row)
        attempts = row.applied.get("native_review_attempts", {})
        if key in attempts:
            prior = attempts[key]
            if prior.get("review"):
                return validate_review(prior["review"]), None
            return None, "The previous native review needs reconciliation. No repeat request was sent."
        require_remote()
        if not row.applied.get("production_plan"):
            return None, "Native review requires a reserved production plan."
        if session.get(Workspace, row.workspace_id).settings.get("paused"):
            raise Error("STUDIO_PAUSED", "Native evaluation is paused.", 409)
        amount, tariff = estimate(session, model, media["duration"], media["windows"])
        forecast = micro_to_usd(amount)
        committed = (float(row.applied.get("research_reserved", 0)) + float(row.applied.get("narration_reserved_usd", 0))
                     + float(row.applied.get("managed_reserved_cents", 0)) / 100)
        available = production_headroom_usd(session, row, committed) - policy["reserve_for_final_render_usd"]
        if forecast > min(available, cfg.get("max_cost_usd") or available):
            return None, "Insufficient remaining budget for native audiovisual review."
        event = dict(workspace_id=row.workspace_id, project_id=row.project_id, job_id=job_id,
                     operation_id=None, target_id=None, provider="gemini", model=model, stage="av_evaluation",
                     event_key="av:" + key, tariff_version=tariff)
        record_or_reconcile_billable_event(session, **event, cost_micro_usd=amount, cost_basis="forecast",
                                           state="pending", usage_metrics={"candidate_sha256": sha})
        intent = {"candidate_sha256": sha, "forecast_usd": forecast, "state": "pending"}
        row.applied = row.applied | {
            "native_review_reserved_usd": row.applied.get("native_review_reserved_usd", 0) + forecast,
            "native_review_attempts": attempts | {key: intent}}
    evaluator = GeminiAVEvaluator(model)
    try:
        from ..upload_cleanup import tracking

        with tracking(conf, job_id, "gemini", credentials, cfg.get("connection_id")):
            review = evaluator.review(credentials, **media)
        if review.candidate_sha256 != sha or review.duration_seconds != media["duration"]:
            raise Error("ARTIFACT_INVALID", "Mismatched review digest or duration.", 409)
    except (ProviderError, Error, ValueError, KeyError, TypeError):
        # A timeout or malformed response after upload can still be billable.
        review = None
    with db(conf, write=True) as session:
        row = lock_row(session, Job, job_id)
        lease_check(row)
        state = "completed" if review else "reconciliation_required"
        record_or_reconcile_billable_event(session, **event, state=state,
                                           usage_metrics=review.usage if review else {})
        attempts = row.applied["native_review_attempts"]
        outcome = intent | {"state": state, "review": review.model_dump(mode="json") if review else None,
                            "cleanup_pending": evaluator.cleanup_pending}
        row.applied = row.applied | {"native_review_attempts": attempts | {key: outcome}}
    return review, None if review else "Native review could not be verified. Check the pending charge before retrying."
