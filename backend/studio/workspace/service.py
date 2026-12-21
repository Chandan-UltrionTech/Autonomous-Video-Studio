"""Durable workspace orchestration around a WorkspaceDriver.

* Session and turn rows are written BEFORE any provider call (state SUBMITTING with an idempotency key), and provider
  identifiers are persisted immediately after. A crash between the two leaves RECONCILIATION_REQUIRED; recovery asks
  the provider (metadata/idempotency lookup) instead of issuing a second paid request.
* Policy limits (turns, tool calls, wall time) are enforced here, independent of the model.
* Tool calls from the provider are executed only through the gateway with a principal derived from the durable
  session mapping, then answered with the documented result event.
* Collected outputs are verified, hashed and recorded per turn; staged inputs get ArtifactTransfer receipts.
"""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from sqlalchemy import select

from ..contracts import Error, digest
from ..db import ArtifactTransfer, WorkspaceSession, WorkspaceTurn, db, lock_row, now, uid
from ..tools import gateway
from .contracts import CodingTask, OutputSpec, WorkspacePolicy, WorkspaceRef, check_transition


def _ref(row: WorkspaceSession) -> WorkspaceRef:
    return WorkspaceRef(id=row.id, provider=row.provider_id, state=row.state, policy_hash=row.policy_hash,
                        provider_session_id=row.provider_session_id, provider_environment_id=row.provider_environment_id,
                        fence=row.fence, known_turn_ids=list(row.known_turn_ids or []))


def open_session(conf, *, workspace_id: str, job_id: str, attempt_ref: str, provider_id: str, policy: WorkspacePolicy,
                 capability: dict, production_run_id: str | None = None, lease_owner: str | None = None) -> str:
    with db(conf, write=True) as session:
        row = session.scalar(select(WorkspaceSession).where(WorkspaceSession.workspace_id == workspace_id,
                                                            WorkspaceSession.job_id == job_id,
                                                            WorkspaceSession.attempt_ref == attempt_ref))
        if row is not None:
            if (row.policy_hash != policy.digest() or row.provider_id != provider_id
                    or row.production_run_id != production_run_id):
                raise Error("QUOTE_STALE", "The workspace policy changed; re-quote before continuing.", 409)
            return row.id
        row = WorkspaceSession(id=uid(), workspace_id=workspace_id, job_id=job_id, production_run_id=production_run_id,
                               attempt_ref=attempt_ref, provider_id=provider_id, policy_hash=policy.digest(),
                               policy=policy.model_dump(mode="json"), capability_snapshot=capability, state="REQUESTED",
                               lease_owner=lease_owner, fence=1, turns_used=0, tool_calls_used=0, compute_seconds=0,
                               known_turn_ids=[], created_at=now(), updated_at=now())
        session.add(row)
        return row.id


def _set_state(row: WorkspaceSession, target: str) -> None:
    if row.state != target:
        check_transition(row.state, target)
        row.state, row.updated_at = target, now()


def stage_inputs(conf, driver, credentials, session_id: str, bindings) -> list:
    from studio.spending import require_remote

    require_remote()
    with db(conf) as session:
        row = session.get(WorkspaceSession, session_id)
        ref = _ref(row)
        policy = WorkspacePolicy.model_validate(row.policy)
    if sum(b.size for b in bindings) > policy.max_input_bytes:
        raise Error("CODING_ASSET_LIMIT", "Inputs exceed the production's transfer allowance.", 422)
    if len({b.destination for b in bindings}) != len(bindings):
        raise Error("ARTIFACT_INVALID", "Duplicate workspace input destinations.", 409)
    from ..upload_cleanup import adopt, tracking

    with tracking(conf, row.job_id, row.provider_id, credentials, staging=True) as tickets:
        receipts = driver.stage(ref, credentials, bindings)
    if len(receipts) != len(bindings) or any(
        (r.destination, r.sha256, r.size) != (b.destination, b.sha256, b.size) or r.state == "failed"
        for b, r in zip(bindings, receipts)
    ):
        raise Error("ARTIFACT_INVALID", "Workspace upload receipt does not match the inputs.", 409)
    with db(conf, write=True) as session:
        row = lock_row(session, WorkspaceSession, session_id)
        if row.fence != ref.fence:
            raise Error("LEASE_LOST", "Workspace ownership changed during upload.", 409)
        adopt(session, tickets, row.job_id)
        for binding, receipt in zip(bindings, receipts):
            key = f"{session_id}:{binding.destination}:{binding.sha256}"
            if session.scalar(select(ArtifactTransfer.id).where(ArtifactTransfer.workspace_id == row.workspace_id,
                                                                ArtifactTransfer.operation_key == key)):
                continue
            session.add(ArtifactTransfer(
                id=uid(), workspace_id=row.workspace_id, operation_key=key, workspace_session_id=session_id,
                connection_fingerprint=(row.capability_snapshot or {}).get("connection_fingerprint", "unknown"),
                library_version_id=binding.library_version_id, source_sha256=binding.sha256, size_bytes=binding.size,
                mime=binding.mime, provider_id=row.provider_id, provider_file_id=receipt.provider_file_id,
                provider_session_id=row.provider_session_id, destination=receipt.detail.get("path", binding.destination),
                state=receipt.state, receipt=receipt.detail, consumed_evidence={}, created_at=now(), updated_at=now()))
        _pending = [r.__dict__ for r in ref.pending_files]
        row.capability_snapshot = (row.capability_snapshot or {}) | {"_pending_files": _pending}
    return receipts


def _restore_pending(ref: WorkspaceRef, row: WorkspaceSession) -> None:
    from .contracts import TransferReceipt

    ref.pending_files = [TransferReceipt(**p) for p in (row.capability_snapshot or {}).get("_pending_files", [])]


def run_turn(conf, driver, credentials, session_id: str, task: CodingTask, *, purpose: str, expected: list[OutputSpec],
             staging: Path, principal_policy: dict, poll_interval: float = 2.0, sleep=time.sleep,
             max_polls: int = 900, lease_check=None) -> dict:
    """Submit (or reconcile) one turn, service tool calls via the gateway, then collect verified outputs."""
    from studio.spending import require_remote

    require_remote()
    with db(conf, write=True) as session:
        row = lock_row(session, WorkspaceSession, session_id)
        policy = WorkspacePolicy.model_validate(row.policy)
        if lease_check:
            lease_check(session)
        turn = session.scalar(select(WorkspaceTurn).where(WorkspaceTurn.session_id == session_id,
                                                          WorkspaceTurn.idempotency_key == task.idempotency_key))
        elapsed = (datetime.fromisoformat(now()) - datetime.fromisoformat(row.created_at)).total_seconds()
        remaining = min(policy.max_wall_seconds, policy.max_compute_seconds) - elapsed
        if turn is None:
            if remaining <= 0:
                raise Error("WORKSPACE_LIMIT", "Session time allowance exhausted before dispatch.", 409)
            if row.turns_used >= policy.max_turns:
                raise Error("WORKSPACE_LIMIT", "The production reached its turn limit.", 409)
            turn = WorkspaceTurn(id=uid(), workspace_id=row.workspace_id, session_id=session_id,
                                 sequence=row.turns_used + 1, idempotency_key=task.idempotency_key, purpose=purpose,
                                 task_sha256=digest(task.instructions), state="SUBMITTING", usage={}, outputs=[],
                                 created_at=now(), updated_at=now())
            session.add(turn)
            row.turns_used += 1
            if row.state == "REQUESTED":
                _set_state(row, "PROVISIONING")
            fresh = True
        else:
            if turn.task_sha256 != digest(task.instructions) or turn.purpose != purpose:
                raise Error("QUOTE_STALE", "Turn identity reused with different instructions.", 409)
            if turn.state in {"FAILED", "CANCELLED", "RECONCILIATION_REQUIRED"}:
                raise Error((turn.error or {}).get("code") or "REMOTE_EXECUTION_FAILED", "Turn requires recovery.", 409)
            fresh = False
        turn_id, sequence, state = turn.id, turn.sequence, turn.state
        ref = _ref(row)
        _restore_pending(ref, row)
    if state == "COMPLETED":
        with db(conf) as session:
            return {"turn_id": turn_id, "outputs": session.get(WorkspaceTurn, turn_id).outputs, "reused": True}
    if fresh or state == "SUBMITTING":
        # An interrupted create may already be billable. Lookup only, never create again.
        remote_id_before_submit = ref.provider_session_id
        ref.extra["reconcile_only"] = not fresh
        try:
            remote = driver.submit_turn(ref, credentials, task, sequence)
        except Exception as exc:
            code = getattr(exc, "code", "")
            with db(conf, write=True) as session:
                t = session.get(WorkspaceTurn, turn_id)
                if ref.provider_session_id:
                    current = lock_row(session, WorkspaceSession, session_id)
                    if current.fence != ref.fence:
                        raise Error("LEASE_LOST", "Workspace ownership changed during reconciliation.", 409) from None
                    current.provider_session_id = ref.provider_session_id
                    current.provider_environment_id = ref.provider_environment_id
                    if not remote_id_before_submit:
                        code = "REMOTE_SUBMISSION_UNKNOWN"
                t.state = "RECONCILIATION_REQUIRED" if code == "REMOTE_SUBMISSION_UNKNOWN" else "FAILED"
                t.error, t.updated_at = {"code": code or type(exc).__name__}, now()
            raise
        with db(conf, write=True) as session:
            row = lock_row(session, WorkspaceSession, session_id)
            if row.fence != ref.fence:
                raise Error("LEASE_LOST", "Workspace ownership changed during dispatch.", 409)
            row.provider_session_id, row.provider_environment_id = ref.provider_session_id, ref.provider_environment_id
            for receipt in session.scalars(select(ArtifactTransfer).where(ArtifactTransfer.workspace_session_id == row.id)):
                receipt.provider_session_id = ref.provider_session_id
            row.known_turn_ids = list(ref.known_turn_ids)
            row.capability_snapshot = (row.capability_snapshot or {}) | {"_pending_files": []}
            if row.state in {"PROVISIONING", "READY", "CHECKPOINTED"}:
                _set_state(row, "ACTIVE")
            t = session.get(WorkspaceTurn, turn_id)
            t.provider_turn_id, t.state, t.updated_at = remote.provider_turn_id, "SUBMITTED", now()
    from .contracts import TurnRef

    with db(conf) as session:
        t = session.get(WorkspaceTurn, turn_id)
        remote = TurnRef(session_id, t.sequence, t.provider_turn_id, t.idempotency_key, t.state)
    started = time.monotonic()
    for _ in range(max_polls):
        if state == "COLLECTING":
            break
        if time.monotonic() - started > remaining:
            driver.cancel(ref, credentials, remote)
            raise Error("WORKSPACE_LIMIT", "The turn exceeded the production wall-time limit; cancellation requested.", 409)
        observation = driver.poll_turn(ref, credentials, remote)
        with db(conf, write=True) as session:
            row = lock_row(session, WorkspaceSession, session_id)
            if lease_check:
                lease_check(session)
            if row.fence != ref.fence:
                raise Error("LEASE_LOST", "Stale workspace observation.", 409)
            t = session.get(WorkspaceTurn, turn_id)
            t.provider_turn_id = remote.provider_turn_id or t.provider_turn_id
            # A turn can first become visible during polling, after submission committed.
            if t.provider_turn_id and t.provider_turn_id not in (row.known_turn_ids or []):
                row.known_turn_ids = [*(row.known_turn_ids or []), t.provider_turn_id]
            t.state = "COLLECTING" if observation.state == "COMPLETED" else observation.state
            t.usage, t.updated_at = observation.usage, now()
            if observation.error_code:
                t.error = {"code": observation.error_code}
                if observation.error_code == "REMOTE_SESSION_LOST":
                    _set_state(row, "EXPIRED")
        if observation.state == "REQUIRES_ACTION":
            for call in observation.tool_calls:
                with db(conf, write=True) as session:
                    principal = gateway.resolve_principal_for_provider_session(
                        session, provider_id=ref.provider, provider_session_id=ref.provider_session_id)
                    principal = gateway.Principal(principal.workspace_id, principal.job_id, principal.role,
                                                  principal.production_run_id, principal.workspace_session_id,
                                                  principal.fence, principal_policy)
                    try:
                        result = gateway.invoke(gateway.ToolContext(conf, session, principal), call_id=f"{ref.provider}:{call.call_id}",
                                                tool_name=call.name, arguments=call.arguments).as_dict()
                    except Error as exc:
                        result = {"status": "failed", "error_code": exc.code, "limitations": [str(exc)[:300]]}
                driver.submit_tool_result(ref, credentials, call, result)
            continue
        if observation.state in {"FAILED", "CANCELLED"}:
            raise Error(observation.error_code or "REMOTE_EXECUTION_FAILED", "The coding turn did not complete.", 409)
        if observation.state == "COMPLETED":
            break
        sleep(poll_interval)
    else:
        raise Error("PROVIDER_UNAVAILABLE", "The turn is still running; resume later without resubmitting.", 503, True)
    refs = driver.collect(ref, credentials, remote, expected, staging / uid())
    outputs = [{"name": r.name, "sha256": r.sha256, "size": r.size, "path": str(r.path), "provider_artifact_id":
                r.provider_artifact_id} for r in refs]
    with db(conf, write=True) as session:
        t = session.get(WorkspaceTurn, turn_id)
        if lease_check:
            lease_check(session)
        t.outputs, t.state, t.updated_at = outputs, "COMPLETED", now()
        row = lock_row(session, WorkspaceSession, session_id)
        if row.fence != ref.fence:
            raise Error("LEASE_LOST", "Workspace ownership changed during collection.", 409)
        if purpose in {"preview", "refine", "restore", "final"}:
            from ..db import WorkspaceCheckpoint
            from ..production_assets.blobstore import store_from_config
            from ..production_assets.library import ingest_blob

            store = store_from_config(conf)
            for output in outputs:
                with Path(output["path"]).open("rb") as stream:
                    blob = ingest_blob(session, store, workspace_id=row.workspace_id, stream=stream,
                                       fmt="workspace_output", variant="checkpoint", expected_size=output["size"],
                                       expected_sha256=output["sha256"], max_bytes=output["size"])
                checkpoint = WorkspaceCheckpoint(id=uid(), workspace_id=row.workspace_id, session_id=row.id,
                    turn_id=t.id, blob_id=blob.id, sha256=blob.sha256,
                    manifest={"name": output["name"], "size": output["size"], "purpose": purpose})
                session.add(checkpoint)
                if output["name"] == "project.zip":
                    row.current_checkpoint_id = checkpoint.id
        if row.state == "ACTIVE":
            _set_state(row, "CHECKPOINTED")
    return {"turn_id": turn_id, "outputs": outputs, "reused": False}


def record_consumption(conf, session_id: str, *, destination_prefix: str, evidence: dict, source_sha256: str | None = None) -> int:
    """Bind preview/final evidence to transfers; attachment alone never counts as consumption."""
    with db(conf, write=True) as session:
        rows = session.scalars(select(ArtifactTransfer).where(ArtifactTransfer.workspace_session_id == session_id)).all()
        count = 0
        for row in rows:
            if row.destination.startswith(destination_prefix) and (source_sha256 is None or row.source_sha256 == source_sha256):
                row.consumed_evidence = (row.consumed_evidence or {}) | evidence
                row.state, row.updated_at = "consumed", now()
                count += 1
        return count

def record_render_reads(conf, session_id, render_result, lease_check):
    """Join trusted renderer receipts to the staged bytes, once per successful render."""
    qa = render_result["qa"]
    if not qa.get("passed") or not qa.get("authored_source_verified"):
        return 0
    manifest = render_result["manifest"]
    video_sha = manifest["files"]["video"]["sha256"]
    reads = {sha: {"browser_resource_read": sha} for sha in qa.get("browser_read_sha256", [])}
    for stem in manifest["audio"].get("stems", []):
        if stem.get("samples", 0) > 0:
            reads.setdefault(stem["sha256"], {})["stem"] = stem
    if not reads:
        return 0
    with db(conf, write=True) as session:
        job = lease_check(session, fence=True)
        ws = lock_row(session, WorkspaceSession, session_id)
        if ws.workspace_id != job.workspace_id or ws.job_id != job.id:
            raise Error("LEASE_LOST", "The render does not belong to this session.", 409)
        count = 0
        for row in session.scalars(select(ArtifactTransfer).where(ArtifactTransfer.workspace_session_id == session_id)):
            if evidence := reads.get(row.source_sha256):
                row.consumed_evidence = evidence | {"render_sha256": video_sha}
                row.state, row.updated_at = "consumed", now()
                count += 1
        return count
