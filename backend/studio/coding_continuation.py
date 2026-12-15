"""Budget authorization for paused, persisted OpenAI coding sessions."""

from math import floor
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select

from .contracts import Error
from .db import ProviderOperation, Workspace, now

BUDGET_EXCEEDED = "REMOTE_SESSION_BUDGET_EXCEEDED"


def coding_continuation(session, job):
    if (
        job.status != "failed" or job.resume_status != "generating"
        or (job.error or {}).get("code") != BUDGET_EXCEEDED or job.stage2_provider != "openai_agents"
        or (job.lease_owner and job.lease_until and job.lease_until > now())
    ):
        return None
    applied = job.applied
    total = floor((job.reserved - applied.get("research_reserved", 0) - applied.get("narration_reserved_usd", 0)) * 100)
    reserved = applied.get("managed_reserved_cents", 0)
    committed = applied.get("managed_attempt_committed_cents", applied.get("managed_budget_cents", 0))
    role_cap = (applied.get("agent_model_policy") or {}).get("video_coder", {}).get("max_cost_usd")
    available = total - reserved
    if role_cap is not None:
        available = min(available, floor(role_cap * 100) - committed)
    if session.get(Workspace, job.workspace_id).settings.get("paused"):
        available = 0
    result = {"available_cents": max(0, available), "sessions": []}
    if job.remote_id:
        result["sessions"] = [{"operation_id": None, "scene_id": None, "minimum_additional_cents": 1}]
        return result
    if not job.attempt_ref:
        return None
    scene_ids = {
        str(uuid5(NAMESPACE_URL, f"avs:scene:{job.attempt_ref}:{scene['id']}")): scene["id"]
        for scene in (job.spec or {}).get("scenes", [])
    }
    operations = session.scalars(select(ProviderOperation).where(
        ProviderOperation.workspace_id == job.workspace_id, ProviderOperation.job_id == job.id,
        ProviderOperation.domain == "scene_coding", ProviderOperation.provider_id == "openai_agents",
        ProviderOperation.state == "failed", ProviderOperation.remote_operation_id.is_not(None),
    ).order_by(ProviderOperation.created_at, ProviderOperation.id))
    for op in operations:
        snapshot = op.request_snapshot or {}
        if snapshot.get("coding_attempt") != job.attempt_ref or (op.error or {}).get("code") not in {None, BUDGET_EXCEEDED}:
            continue
        limit = snapshot.get("budget_cents")
        if type(limit) is not int or limit < 1:
            continue
        consumed_cents = round((op.observed_cost_usd or 0) * 100) if op.cost_basis == "provider_reported" else 0
        result["sessions"].append({
            "operation_id": op.id, "scene_id": snapshot.get("scene_id") or scene_ids.get(op.attempt_ref),
            "minimum_additional_cents": max(1, consumed_cents - limit + 1),
        })
    return result if result["sessions"] else None


def authorize_coding_continuation(session, job, *, operation_id, additional_cents):
    option = coding_continuation(session, job)
    selected = next((item for item in option["sessions"] if item["operation_id"] == operation_id), None) if option else None
    if selected is None:
        raise Error("CONTINUATION_UNAVAILABLE", "Select an eligible saved coding session for this job.")
    if session.get(Workspace, job.workspace_id).settings.get("paused"):
        raise Error("STUDIO_PAUSED", "The workspace paused new paid work.")
    if additional_cents > option["available_cents"]:
        raise Error("QUOTA_EXCEEDED", "The requested increase exceeds the remaining approved job budget.")
    if additional_cents < selected["minimum_additional_cents"]:
        raise Error("REMOTE_BUDGET_TOO_LOW", "The new limit must exceed the session's recorded spend.", 422)
    applied = job.applied
    reserved = applied.get("managed_reserved_cents", 0)
    committed = applied.get("managed_attempt_committed_cents", applied.get("managed_budget_cents", 0))
    job.applied = applied | {
        "managed_reserved_cents": reserved + additional_cents,
        "managed_attempt_committed_cents": committed + additional_cents,
    }
    if operation_id:
        operation = session.get(ProviderOperation, operation_id)
        limit = operation.request_snapshot["budget_cents"] + additional_cents
        operation.request_snapshot = operation.request_snapshot | {"pending_limit_cents": limit}
    else:
        limit = committed + additional_cents
        job.applied = job.applied | {
            "managed_budget_cents": limit, "managed_pending_limit_cents": limit, "managed_started_at": now(),
        }
    return limit
