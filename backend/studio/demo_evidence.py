"""Authentic product demo evidence spans and clearance verification."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from .contracts import Error
from .db import EvidenceSpan, now, uid

REQUIRED_S25_EVENTS = ("invoice_input", "extracted_fields", "uncertain_field", "human_check")


def _utc(value):
    try:
        stamp = datetime.fromisoformat(value)
        if not stamp.tzinfo:
            raise ValueError
        return stamp.astimezone(UTC)
    except (ValueError, OverflowError) as exc:
        raise Error("EVIDENCE_TIME_INVALID", "Supply an expiry with a timezone offset.", 422) from exc


def record_evidence_span(
    session,
    *,
    workspace_id: str,
    idea_id: str | None,
    source_sha256: str,
    source_duration_ms: int,
    in_ms: int,
    out_ms: int,
    feature_name: str,
    claim: str,
    event_tags: list[str] | None = None,
    dataset_kind: str = "fictional",
    permission_ref: str | None = None,
    clearance_status: str = "pending",
    cleared_by: str | None = None,
    expires_at: str | None = None,
    transforms: dict[str, Any] | None = None,
    source_artifact_id: str | None = None,
) -> EvidenceSpan:
    if len(source_sha256) != 64:
        raise Error("EVIDENCE_HASH_INVALID", "source_sha256 must be a 64-character hex digest.", 422)
    if source_duration_ms <= 0:
        raise Error("EVIDENCE_DURATION_INVALID", "Measured source duration must be positive.", 422)
    if in_ms < 0 or out_ms <= in_ms or out_ms > source_duration_ms:
        raise Error(
            "EVIDENCE_RANGE_INVALID",
            f"Evidence span [{in_ms}, {out_ms}) must lie within measured source duration [0, {source_duration_ms}].",
            422,
        )
    if dataset_kind not in ("fictional", "client_exception"):
        raise Error("EVIDENCE_DATASET_INVALID", "dataset_kind must be 'fictional' or 'client_exception'.", 422)
    if not claim.strip() or not feature_name.strip():
        raise Error("EVIDENCE_CLAIM_REQUIRED", "Describe the feature and demonstrated claim.", 422)
    if expires_at is not None:
        expires_at = _utc(expires_at).isoformat()
    if dataset_kind == "client_exception" and not (permission_ref or "").strip():
        raise Error(
            "EVIDENCE_PERMISSION_REQUIRED",
            "Client material requires a documented written permission reference.",
            422,
        )
    if clearance_status == "cleared" and not cleared_by:
        raise Error(
            "EVIDENCE_CLEARANCE_ACTOR_REQUIRED",
            "Cleared evidence requires a human clearance reviewer ID.",
            422,
        )
    row = EvidenceSpan(
        id=uid(),
        workspace_id=workspace_id,
        idea_id=idea_id,
        source_artifact_id=source_artifact_id,
        source_sha256=source_sha256,
        source_duration_ms=source_duration_ms,
        in_ms=in_ms,
        out_ms=out_ms,
        feature_name=feature_name,
        claim=claim,
        event_tags=list(event_tags or []),
        dataset_kind=dataset_kind,
        permission_ref=permission_ref,
        clearance_status=clearance_status,
        cleared_by=cleared_by,
        expires_at=expires_at,
        superseded_by_id=None,
        transforms=dict(transforms or {}),
        created_at=now(),
        updated_at=now(),
    )
    session.add(row)
    session.flush()
    return row


def verify_evidence_for_idea(
    session,
    *,
    workspace_id: str,
    idea_id: str,
    required_events: tuple[str, ...] = (),
    current_time: str | None = None,
) -> dict[str, Any]:
    """Fail-closed check that active, cleared, unexpired evidence spans cover required demo claims."""
    ts = current_time or now()
    spans = list(
        session.scalars(
            select(EvidenceSpan).where(
                EvidenceSpan.workspace_id == workspace_id,
                EvidenceSpan.idea_id == idea_id,
            )
        )
    )
    if not spans:
        raise Error(
            "EVIDENCE_MISSING",
            "No product screen recording evidence spans are linked to this demo idea.",
            409,
        )
    active_cleared = []
    for sp in spans:
        if sp.superseded_by_id is not None:
            continue
        if sp.clearance_status != "cleared" or not sp.cleared_by:
            continue
        if sp.expires_at and _utc(sp.expires_at) <= _utc(ts):
            continue
        if sp.dataset_kind == "client_exception" and not (sp.permission_ref or "").strip():
            continue
        active_cleared.append(sp)
    if not active_cleared:
        raise Error(
            "EVIDENCE_NOT_CLEARED",
            "All linked evidence spans are uncleared, expired, superseded, or missing client permission.",
            409,
        )
    covered_events = {tag for sp in active_cleared for tag in (sp.event_tags or [])}
    missing_events = [ev for ev in required_events if ev not in covered_events]
    if missing_events:
        raise Error(
            "EVIDENCE_EVENT_MISSING",
            f"Required demonstrated event(s) missing from cleared recording: {', '.join(missing_events)}. "
            "Revise the script or block the idea — generated product UI cannot satisfy evidence.",
            409,
        )
    return {
        "cleared": True,
        "span_ids": [sp.id for sp in active_cleared],
        "covered_events": sorted(covered_events),
        "comparison_pairs": [
            {
                "span_id": sp.id,
                "source_sha256": sp.source_sha256,
                "source_in_ms": sp.in_ms,
                "source_out_ms": sp.out_ms,
                "feature_name": sp.feature_name,
                "claim": sp.claim,
                "transforms": sp.transforms,
            }
            for sp in active_cleared
        ],
    }


def evidence_dict(sp: EvidenceSpan) -> dict[str, Any]:
    return {
        "id": sp.id,
        "workspace_id": sp.workspace_id,
        "idea_id": sp.idea_id,
        "source_sha256": sp.source_sha256,
        "source_duration_ms": sp.source_duration_ms,
        "in_ms": sp.in_ms,
        "out_ms": sp.out_ms,
        "feature_name": sp.feature_name,
        "claim": sp.claim,
        "event_tags": list(sp.event_tags or []),
        "dataset_kind": sp.dataset_kind,
        "permission_ref": sp.permission_ref,
        "clearance_status": sp.clearance_status,
        "cleared_by": sp.cleared_by,
        "expires_at": sp.expires_at,
        "superseded_by_id": sp.superseded_by_id,
        "transforms": dict(sp.transforms or {}),
    }


def cleared_recordings(session, conf, workspace_id, job_id):
    """Resolve S25 footage from the linked idea, independently of generated source."""
    from .db import CampaignIdea, JobIdeaLink
    from .workflow import scoped

    link = session.scalar(select(JobIdeaLink).where(JobIdeaLink.job_id == job_id))
    if not link:
        return []
    if link.workspace_id != workspace_id:
        raise Error("EVIDENCE_MISMATCH", "Invalid recording workspace.", 409)
    idea = scoped(session, CampaignIdea, link.idea_id, workspace_id)
    if idea.bank_id != "S25":
        return []
    if idea.current_revision_id != link.idea_revision_id:
        raise Error("EVIDENCE_MISMATCH", "The demonstration revision changed.", 409)
    records = resolve_recordings(session, conf, workspace_id, idea)
    from .db import Job

    job = scoped(session, Job, job_id, workspace_id)
    if job.applied.get("recording_plan") != recording_plan(records):
        raise Error("EVIDENCE_MISMATCH", "The approved recording plan changed.", 409)
    return records


def recording_plan(records):
    return [{"span_id": span.id, "source_sha256": span.source_sha256,
             "source_in_ms": span.in_ms, "source_out_ms": span.out_ms,
             "events": span.event_tags, "placement": span.transforms} for span, _ in records]


def resolve_recordings(session, conf, workspace_id, idea):
    from .api import claims
    from .db import MediaAsset, Project, User
    from .storage import artifact_path, file_hash
    from .workflow import scoped

    if idea.workspace_id != workspace_id or idea.bank_id != "S25" or idea.evidence_status != "cleared":
        raise Error("EVIDENCE_REQUIRED", "Select cleared S25 footage in this workspace.", 409)
    result = verify_evidence_for_idea(session, workspace_id=workspace_id, idea_id=idea.id,
                                      required_events=REQUIRED_S25_EVENTS)
    records = []
    for sid in result["span_ids"]:
        span = scoped(session, EvidenceSpan, sid, workspace_id)
        claims(scoped(session, User, span.cleared_by, workspace_id), "review")
        asset = session.get(MediaAsset, span.source_artifact_id) if span.source_artifact_id else None
        if (not asset or asset.source_type != "upload" or asset.rights != "authorized_reuse"
                or not asset.mime.startswith("video/") or asset.sha256 != span.source_sha256
                or scoped(session, Project, asset.project_id, workspace_id).is_draft
                or round(float(asset.details.get("duration_seconds") or 0)*1000) != span.source_duration_ms):
            raise Error("EVIDENCE_MISMATCH", "A cleared uploaded recording is required.", 409)
        path = artifact_path(conf, f"{workspace_id}/{asset.id}")
        if not path.is_file() or file_hash(path) != span.source_sha256:
            raise Error("EVIDENCE_MISMATCH", "Recording bytes changed.", 409)
        records.append((span, path))
    return sorted(records, key=lambda item: (item[0].in_ms, item[0].id))


def require_comparison(session, conf, job, pairs):
    records = cleared_recordings(session, conf, job.workspace_id, job.id)
    if not records or len(records) != len(pairs):
        raise Error("EVIDENCE_REQUIRED", "The final video lacks required recording evidence.", 409)
    cursor = 0
    for expected, pair in zip(recording_plan(records), pairs, strict=True):
        if (any(pair.get(k) != v for k, v in expected.items() if k != "placement")
                or pair.get("transforms", {}).get("overlay") != "opaque_fit"
                or pair["final_in_ms"] < cursor or pair["final_out_ms"] <= pair["final_in_ms"]):
            raise Error("EVIDENCE_MISMATCH", "Rebuild the demo from the cleared recording.", 409)
        cursor = pair["final_out_ms"]


def check_variant_recording(session, conf, variant):
    from .db import Job, Version

    job = session.get(Job, variant.job_id)
    if not job or not job.applied.get("recording_plan"):
        return
    version = session.get(Version, variant.source_version_id)
    if not version or version.job_id != job.id or variant.media_sha256 != version.sha256:
        raise Error("EVIDENCE_MISMATCH", "Review the exact composited version before release.", 409)
    require_comparison(session, conf, job, version.provenance.get("evidence_pairs", []))
