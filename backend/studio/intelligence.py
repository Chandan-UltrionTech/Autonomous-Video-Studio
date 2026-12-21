"""Durable standalone discovery against the existing public evidence sources."""

import logging
from datetime import timedelta

from sqlalchemy import func, select

from studio import spending

from .autopilot import ranked_topics
from .contracts import AutopilotInput, Error, digest, utcnow
from .db import IntelligenceOperation, Rule, db, lock_row, lock_workspace, now, uid, with_skip_locked
from .workflow import audit, scoped

LOGGER = logging.getLogger(__name__)
ACTIVE = ("queued", "running")
MAX_ATTEMPTS = 3


def discovery_view(row):
    return {
        "schema_version": "1.0",
        "id": row.id,
        "status": row.status,
        "candidates": [candidate | {"candidate_id": digest(candidate)} for candidate in (row.result or [])],
        "generated_at": row.updated_at if row.status == "completed" else None,
        "error": row.error,
    }


def enqueue_discovery(session, actor, body, key):
    lock_workspace(session, actor.workspace_id)
    request_hash = digest(body.model_dump(mode="json"))
    existing = session.scalar(select(IntelligenceOperation).where(
        IntelligenceOperation.workspace_id == actor.workspace_id,
        IntelligenceOperation.requested_by == actor.id,
        IntelligenceOperation.idempotency_key == key,
    ))
    if existing:
        if existing.request_hash != request_hash:
            raise Error("IDEMPOTENCY_CONFLICT", "This key was used for another discovery request.", 409)
        return existing
    spending.require_remote()
    pending = session.scalar(select(func.count()).select_from(IntelligenceOperation).where(
        IntelligenceOperation.workspace_id == actor.workspace_id,
        IntelligenceOperation.status.in_(ACTIVE),
    ))
    if pending >= 4:
        raise Error("DISCOVERY_QUEUE_FULL", "Wait for an existing discovery request to finish.", 429, True)
    if body.rule_id:
        rule = scoped(session, Rule, body.rule_id, actor.workspace_id)
        config = AutopilotInput.model_validate(rule.config)
    else:
        config = AutopilotInput(name="One-time discovery", **body.model_dump(exclude={"rule_id", "schema_version"}))
    row = IntelligenceOperation(
        workspace_id=actor.workspace_id, requested_by=actor.id, idempotency_key=key,
        request_hash=request_hash, operation_type="idea_discovery", status="queued",
        payload=config.model_dump(mode="json"),
    )
    session.add(row)
    session.flush()
    audit(session, row.workspace_id, row.requested_by, "discovery.queued", row.id)
    return row


def _finish(session, row, *, candidates=None, error=None):
    row.result = candidates
    row.error = error
    row.status = "completed" if error is None else "failed"
    row.lease_token = None
    row.updated_at = now()
    audit(session, row.workspace_id, row.requested_by, f"discovery.{row.status}", row.id)


def cancel_discovery(session, actor, identifier):
    row = lock_row(session, IntelligenceOperation, identifier)
    if (
        row is None or row.workspace_id != actor.workspace_id
        or row.requested_by != actor.id or row.operation_type != "idea_discovery"
    ):
        raise Error("NOT_FOUND", "Discovery request not found.", 404)
    if row.status in ACTIVE:
        row.status = "cancelled"
        row.lease_token = None
        row.updated_at = now()
        audit(session, row.workspace_id, row.requested_by, "discovery.cancelled", row.id)
    return row


def process_discovery(conf):
    if spending.no_spend():
        return False
    with db(conf, write=True) as session:
        row = session.scalar(with_skip_locked(
            select(IntelligenceOperation).where(
                IntelligenceOperation.operation_type == "idea_discovery",
                IntelligenceOperation.status.in_(ACTIVE),
                IntelligenceOperation.next_at <= now(),
            ).order_by(IntelligenceOperation.next_at, IntelligenceOperation.created_at).limit(1),
            session,
        ))
        if row is None:
            return False
        if row.attempts >= MAX_ATTEMPTS:
            _finish(session, row, error={"code": "DISCOVERY_INTERRUPTED", "message": "Discovery was interrupted repeatedly."})
            return True
        identifier, token, payload = row.id, uid(), row.payload
        row.status = "running"
        row.attempts += 1
        row.lease_token = token
        row.next_at = (utcnow() + timedelta(minutes=5)).isoformat()
        row.updated_at = now()
    candidates, error, retriable = None, None, False
    try:
        candidates = ranked_topics(AutopilotInput.model_validate(payload))
    except Error as exc:
        error = {"code": exc.code, "message": str(exc)}
        retriable = exc.retriable
    except Exception:
        LOGGER.error("Discovery operation %s failed unexpectedly", identifier)
        error = {"code": "DISCOVERY_FAILED", "message": "Discovery could not complete."}
    with db(conf, write=True) as session:
        row = lock_row(session, IntelligenceOperation, identifier)
        if row is not None and row.lease_token == token:
            if retriable and row.attempts < MAX_ATTEMPTS:
                row.status = "queued"
                row.next_at = (utcnow() + timedelta(seconds=10 * row.attempts)).isoformat()
                row.lease_token = None
                row.updated_at = now()
            else:
                _finish(session, row, candidates=candidates, error=error)
    return True
