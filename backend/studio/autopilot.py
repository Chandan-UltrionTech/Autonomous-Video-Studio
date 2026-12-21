import math
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select

from studio import spending

from .contracts import AutopilotInput, CreateVideo, Error, digest, utcnow
from .db import Account, Job, Rule, User, Workspace, db, now
from .research import (
    SENSITIVE,
    extract_format_angles,
    freshness_tier,
    nasa_candidates,
    public_link,
    trend_candidates,
    words,
)
from .workflow import audit, enqueue

_VISUAL_CUES = frozenset({
    "orbit", "planet", "moon", "sun", "galaxy", "ocean", "reef", "forest", "storm",
    "battery", "cell", "engine", "robot", "telescope", "rocket", "bridge", "water",
    "light", "glow", "biology", "fossil", "volcano", "glacier", "particle", "laser",
})


def ranked_topics(rule, *, prior_topics: list[dict] | None = None, rejection_log: list[dict] | None = None):
    outages = []
    try:
        candidates = trend_candidates(rule.region, rule.max_age_hours, rule.min_sources)
    except (Error, ValueError) as exc:
        outages.append(str(exc))
        candidates = []
    categories = words(" ".join(rule.categories))
    output = []
    for candidate in candidates:
        rank_candidate(candidate, rule, categories, output, prior_topics=prior_topics, rejection_log=rejection_log)
    if not output:
        try:
            for candidate in nasa_candidates(rule.max_age_hours, rule.min_sources):
                rank_candidate(candidate, rule, categories, output, prior_topics=prior_topics, rejection_log=rejection_log)
        except (Error, ValueError) as exc:
            outages.append(str(exc))
    if not output and len(outages) == 2:
        raise Error("SOURCE_UNAVAILABLE", "The configured live discovery endpoints did not respond.", 503, True)
    return sorted(output, key=lambda item: item["score"], reverse=True)[:12]


def _reject(rejection_log: list[dict] | None, title: str, reason: str) -> None:
    if rejection_log is not None:
        rejection_log.append({"topic": title, "reason": reason})


def rank_candidate(
    candidate,
    rule,
    categories,
    output,
    *,
    prior_topics: list[dict] | None = None,
    rejection_log: list[dict] | None = None,
):
    title = candidate["topic"]
    sources = candidate.get("sources") or []
    evidence_text = " ".join([title] + [row.get("title", "") + " " + row.get("excerpt", "") for row in sources])
    token_set = words(evidence_text)
    if any(exclusion.casefold() in evidence_text.casefold() for exclusion in rule.exclusions if exclusion.strip()):
        _reject(rejection_log, title, "excluded_keyword")
        return
    if SENSITIVE.search(title):
        _reject(rejection_log, title, "sensitive_high_risk_topic")
        return
    if categories and not (token_set & categories):
        _reject(rejection_log, title, "category_mismatch")
        return

    valid_sources = [s for s in sources if public_link(s.get("url"))]
    publishers = {str(s.get("publisher") or "").casefold() for s in valid_sources if s.get("publisher")}
    if len(valid_sources) < rule.min_sources or len(publishers) < rule.min_sources:
        _reject(rejection_log, title, "insufficient_corroborating_sources")
        return
    rich_excerpts = sum(1 for s in valid_sources if len(str(s.get("excerpt") or "").strip()) >= 20)
    if rich_excerpts == 0:
        _reject(rejection_log, title, "weak_evidence_excerpts")
        return

    age = max(0.0, (utcnow() - datetime.fromisoformat(candidate["published_at"])).total_seconds() / 3600)
    if age > rule.max_age_hours:
        _reject(rejection_log, title, "stale_source_age")
        return

    evidence_quality = min(1.0, (len(publishers) / max(rule.min_sources, 3)) * 0.6 + (rich_excerpts / len(valid_sources)) * 0.4)
    min_eq = getattr(rule, "min_evidence_quality", 0.35)
    if evidence_quality < min_eq:
        _reject(rejection_log, title, "evidence_quality_below_threshold")
        return

    title_words = words(title)
    prior_used = [words(p.get("title", "")) for p in (prior_topics or ())]
    overlap_max = max((len(title_words & u) / max(1, len(title_words | u)) for u in prior_used), default=0.0)
    novelty_score = round(10.0 * max(0.0, 1.0 - overlap_max), 2)
    prev_penalty = round(-10.0 * overlap_max if overlap_max >= 0.5 else 0.0, 2)

    audience_hits = len(words(rule.audience) & token_set)
    visual_hits = len(token_set & _VISUAL_CUES)
    expected_cost = float(rule.video.generation.max_cost)
    cost_fit = 6.0 if expected_cost >= 1.5 else 3.0
    search_floor = candidate.get("search_count_floor")

    audience_fit_score = round(min(10.0, 4.0 + audience_hits * 3.0), 2)
    source_diversity_count = len(publishers)
    recency_tier = freshness_tier(candidate.get("published_at"))
    format_angles = extract_format_angles(
        title,
        valid_sources,
        audience=getattr(rule, "audience", "General audience"),
        genre=getattr(getattr(rule, "video", None), "genre", "educational"),
    )

    # 10-factor evaluation; high search count cannot override weak evidence
    components = {
        "relevance": round(12.0 if (not categories or (words(title) & categories)) else 7.0, 2),
        "freshness": round(18.0 * max(0.0, 1.0 - age / rule.max_age_hours), 2),
        "evidence_quality": round(22.0 * evidence_quality, 2),
        "audience_suitability": audience_fit_score,
        "creative_potential": round(min(10.0, 4.0 + len(valid_sources) * 2.0), 2),
        "visual_feasibility": round(min(10.0, 4.0 + visual_hits * 2.0), 2),
        "novelty": novelty_score,
        "previous_coverage": prev_penalty,
        "expected_cost_fit": cost_fit,
        "safety_factual_risk": 10.0 if len(publishers) >= 2 else 4.0,
        "distinct_publishers": min(12, source_diversity_count * 4),
        "search_count_signal": min(8.0, round(2.0 * math.log10(1 + search_floor), 2)) if search_floor else 0.0,
    }
    evidence_hash = digest(sorted(s["url"] for s in valid_sources))
    output.append(
        candidate
        | {
            "score_components": components,
            "score": round(sum(components.values()), 2),
            "evidence_quality": round(evidence_quality, 3),
            "evidence_hash": evidence_hash,
            "audience_fit_score": audience_fit_score,
            "source_diversity_count": source_diversity_count,
            "freshness_tier": recency_tier,
            "format_angles": format_angles,
            "selection_reason": "Ranked by 10-factor evaluation (evidence quality, freshness, visual feasibility, novelty, safety, audience fit).",
            "fingerprint": digest(sorted(title_words)),
            "observed_at": utcnow().isoformat(),
        }
    )


def select_novel_topic(
    candidates: list[dict],
    prior_topics: list,
    prior_job_topics: list[str],
    *,
    dedup_window_hours: int = 168,
) -> dict | None:
    """Pick first distinct candidate, permitting follow-up coverage only with materially new evidence (>6h newer)."""
    now_dt = utcnow()
    window_records = []
    for item in prior_topics:
        try:
            age_h = (now_dt - datetime.fromisoformat(item.created_at)).total_seconds() / 3600
        except (TypeError, ValueError):
            age_h = 0.0
        if age_h <= dedup_window_hours:
            window_records.append(item)

    job_token_sets = [words(t) for t in prior_job_topics]

    for candidate in candidates:
        tokens = words(candidate["topic"])
        matched_prior = [
            p for p in window_records
            if len(tokens & words(p.title)) / max(1, len(tokens | words(p.title))) >= 0.72
        ]
        if matched_prior:
            # Allow follow-up ONLY when evidence URLs changed completely AND source publication is >6h newer
            cand_ev_hash = candidate.get("evidence_hash") or digest(sorted(s["url"] for s in candidate.get("sources") or []))
            try:
                cand_pub_dt = datetime.fromisoformat(candidate.get("published_at") or now_dt.isoformat())
            except ValueError:
                cand_pub_dt = now_dt
            is_followup = all(
                (p.evidence or {}).get("evidence_hash") != cand_ev_hash
                and (cand_pub_dt - datetime.fromisoformat(p.created_at)).total_seconds() >= 6 * 3600
                for p in matched_prior
            )
            if not is_followup:
                continue
            return candidate | {"fingerprint": digest([candidate["fingerprint"], cand_ev_hash]), "is_followup": True}

        if any(len(tokens & other) / max(1, len(tokens | other)) >= 0.72 for other in job_token_sets):
            continue
        return candidate
    return None


def enqueue_rule(session, row, actor, key, *, conf=None):
    spending.require_remote()
    past = session.scalar(select(Job).where(Job.workspace_id == row.workspace_id, Job.idempotency_key == key))
    if past:
        if past.config.get("auto_rule_id") != row.id or past.user_id != actor:
            raise Error("IDEMPOTENCY_CONFLICT", "This request key has already been used.")
        return past
    config = AutopilotInput.model_validate(row.config)
    local = utcnow().astimezone(ZoneInfo(config.timezone))
    start = local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(ZoneInfo("UTC")).isoformat()
    today = session.scalars(select(Job).where(Job.workspace_id == row.workspace_id, Job.created_at >= start)).all()
    own = [j for j in today if j.config.get("auto_rule_id") == row.id]
    if (
        len(own) >= config.max_daily_jobs
        or sum(j.reserved for j in own) + config.video.generation.max_cost > config.max_daily_spend
    ):
        raise Error("QUOTA_EXCEEDED", "The Autopilot rule reached its daily budget or job count.")
    # Multi-account target resolution & per-account daily cap enforcement
    eligible_accounts: list[str] = []
    if config.target_account_ids:
        for account_id in config.target_account_ids:
            acc = session.get(Account, account_id)
            if acc is None or acc.workspace_id != row.workspace_id or acc.status != "ready":
                continue
            rule_cap = config.per_account_daily_cap.get(account_id)
            acc_cap = acc.daily_publish_cap
            effective_cap = min(c for c in (rule_cap, acc_cap) if c is not None) if (rule_cap is not None or acc_cap is not None) else None
            if effective_cap is not None:
                used_today = sum(
                    1
                    for j in today
                    if account_id in (((j.config or {}).get("stage3") or {}).get("destination_account_ids") or [])
                )
                if used_today >= effective_cap:
                    continue
            eligible_accounts.append(account_id)
        if not eligible_accounts:
            raise Error("QUOTA_EXCEEDED", "All target accounts for this Autopilot rule reached their daily cap or are disconnected.")

    values = config.video.model_dump() | {
        "entry_mode": "autonomous",
        "topic": None,
        "auto_rule_id": row.id,
        "region": config.region,
        "audience": config.audience,
        "language": config.language,
    }
    if config.format_class == "long_form":
        values["aspect_ratio"] = "16:9"
    elif config.format_class == "shorts":
        values["aspect_ratio"] = "9:16"
    if eligible_accounts:
        values["stage3"] = dict(values.get("stage3") or {}) | {"destination_account_ids": eligible_accounts}
    cv = CreateVideo.model_validate(values)
    if conf is not None:
        from .finance import create_production_quote

        quote = create_production_quote(
            session,
            workspace_id=row.workspace_id,
            user_id=actor,
            project_id=cv.project_id,
            request=cv,
            ceiling_usd=config.video.generation.max_cost,
            conf=conf,
        )
        cv = CreateVideo.model_validate(values | {"quote_id": quote.id, "quote_hash": quote.quote_hash})
    item = enqueue(session, row.workspace_id, actor, cv, key, conf=conf)
    row.last_run_at, row.last_result = now(), {"job_id": item.id, "status": "queued"}
    return item


def schedule(conf):
    if spending.no_spend():
        return False
    with db(conf, write=True) as session:
        for row in session.scalars(select(Rule)):
            settings = session.get(Workspace, row.workspace_id).settings
            if not row.config.get("enabled") or settings.get("paused"):
                continue
            local = utcnow().astimezone(ZoneInfo(row.config["timezone"]))
            day = local.date().isoformat()
            if row.last_day == day or local.strftime("%H:%M") < row.config["local_time"]:
                continue
            row.last_day = day
            actor = session.get(User, row.user_id)
            if "admin" not in actor.roles and "producer" not in actor.roles:
                row.last_result = {"status": "blocked", "reason": "Rule owner cannot create jobs."}
                continue
            try:
                enqueue_rule(session, row, row.user_id, f"rule:{row.id}:{day}", conf=conf)
            except Error as exc:
                row.last_result = {"status": "blocked", "reason": str(exc)}
                audit(session, row.workspace_id, row.user_id, "rule.skipped", row.id, code=exc.code)
