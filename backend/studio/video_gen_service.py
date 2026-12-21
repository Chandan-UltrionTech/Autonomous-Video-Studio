"""Durable lifecycle, reconciliation, and artifact ingestion for direct AI video generation."""

from __future__ import annotations

import base64
import json
from datetime import timedelta
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from sqlalchemy import select

from studio import spending

from .contracts import Error, utcnow
from .db import Connection, MediaAsset, Project, ProviderOperation, Usage, Workspace, db, lock_row, now, uid
from .media.audio import run_local
from .projects import require_project_budget
from .providers.http import ProviderError
from .providers.video_gen import VIDEO_GEN_ADAPTERS, get_video_gen_adapter
from .storage import artifact_path, decrypt, store_file
from .workflow import audit, require_budget, scoped

ACTIVE_OP_STATES = {"prepared", "dispatching", "submitted", "queued_externally", "running", "completed_externally", "downloading", "validating"}
VIDEO_GEN_ENV_KEYS = {
    "gemini_omni": "GEMINI_API_KEY",
    "veo": "GEMINI_API_KEY",
    "runway": "RUNWAYML_API_SECRET",
}


def scoped_video_operation(session, op_id: str, workspace_id: str) -> ProviderOperation:
    operation = scoped(session, ProviderOperation, op_id, workspace_id)
    if operation.domain != "video_generation":
        raise Error("NOT_FOUND", "That video generation operation was not found.", 404)
    return operation


def resolve_video_gen_credentials(session, conf, workspace_id: str, provider_id: str) -> tuple[str | None, dict]:
    import os

    saved = session.scalar(
        select(Connection).where(Connection.workspace_id == workspace_id, Connection.provider_id == provider_id)
    )
    if saved:
        status = saved.capabilities.get("status")
        if status in {"missing_permission", "not_connected", "unsupported"}:
            raise Error("AUTH_REQUIRED", f"Reconnect {provider_id} in Connections.", 422)
        return saved.id, decrypt(conf, saved.encrypted)
    org = session.get(Workspace, workspace_id)
    if conf.environment_workspace and org and org.slug == conf.environment_workspace:
        env_var = VIDEO_GEN_ENV_KEYS.get(provider_id)
        if env_var and os.getenv(env_var):
            return "environment", {"api_key": os.environ[env_var]}
    raise Error("AUTH_REQUIRED", f"No authorized credential is configured for {provider_id}.", 503)


def video_gen_capability_list(session, conf, workspace_id: str) -> list[dict[str, Any]]:
    saved = {
        row.provider_id: row
        for row in session.scalars(select(Connection).where(Connection.workspace_id == workspace_id))
        if row.provider_id in VIDEO_GEN_ADAPTERS
    }
    out = []
    for pid, adapter in VIDEO_GEN_ADAPTERS.items():
        row = saved.get(pid)
        has_env = False
        if row is None:
            try:
                _, creds = resolve_video_gen_credentials(session, conf, workspace_id, pid)
                has_env = bool(creds.get("api_key"))
            except Error:
                has_env = False
        caps = row.capabilities if row else {}
        status = caps.get("status") if row else ("untested" if has_env else "not_connected")
        reason = caps.get("reason") if row else (
            "Credentials configured via environment. Probe to verify video model entitlement."
            if has_env
            else f"Configure an authorized {adapter.label} key in Connections."
        )
        out.append(
            {
                "provider_id": pid,
                "stage": "video_generation",
                "label": adapter.label,
                "documentation_url": adapter.documentation_url,
                "status": status,
                "reason": reason,
                "models": [m.to_dict() for m in adapter.models.values()],
                "supports": {
                    "direct_video_generation": True,
                    "async_operations": True,
                    "durable_ingest": True,
                },
                "connection_id": row.id if row else None,
                "credential_source": "workspace" if row else ("environment" if has_env else None),
                "last_verified_at": caps.get("last_verified_at"),
            }
        )
    return out


def _record_operation_usage(session, op: ProviderOperation, *, outcome: str, amount: float | None, basis: str) -> None:
    existing = session.scalar(select(Usage).where(Usage.operation_id == op.id))
    metrics = {
        "operation_id": op.id,
        "remote_operation_id": op.remote_operation_id,
        "attempt_ref": op.attempt_ref,
        "operation_type": op.operation_type,
        "outcome": outcome,
    }
    if existing is None:
        session.add(
            Usage(
                workspace_id=op.workspace_id,
                project_id=op.project_id,
                job_id=op.job_id,
                operation_id=op.id,
                provider=op.provider_id,
                model=op.model_id,
                stage="video_generation",
                metrics=metrics,
                amount=amount,
                basis=basis if amount is not None else "unavailable",
            )
        )
    else:
        existing.metrics = existing.metrics | metrics
        if amount is not None and not (existing.basis in {"observed", "provider_reported"} and basis == "estimated"):
            existing.amount = amount
            existing.basis = basis
        elif existing.amount is None:
            existing.basis = "unavailable"


def _probe_and_validate_mp4(mp4_path: Path) -> dict[str, Any]:
    if not mp4_path.is_file() or mp4_path.stat().st_size < 64:
        raise Error("INVALID_REFERENCE_MEDIA", "Generated video output is empty.", 422)
    with mp4_path.open("rb") as fh:
        head = fh.read(12)
    if len(head) < 12 or head[4:8] != b"ftyp":
        raise Error("INVALID_REFERENCE_MEDIA", "Generated video output is not a valid MP4 container.", 422)
    probe = run_local(
        [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-show_format",
            "-show_streams",
            "-print_format",
            "json",
            str(mp4_path),
        ],
        timeout=30,
    )
    if probe.returncode:
        raise Error("INVALID_REFERENCE_MEDIA", "FFprobe could not inspect the generated MP4.", 422)
    report = json.loads(probe.stdout)
    streams = report.get("streams") or []
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not v_stream:
        raise Error("INVALID_REFERENCE_MEDIA", "Generated MP4 contains no video stream.", 422)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    decode = run_local(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-err_detect",
            "explode",
            "-protocol_whitelist",
            "file",
            "-i",
            str(mp4_path),
            "-f",
            "null",
            "-",
        ],
        timeout=60,
    )
    if decode.returncode:
        raise Error("INVALID_REFERENCE_MEDIA", "Generated MP4 failed full FFmpeg decode verification.", 422)
    fps = float(Fraction(v_stream.get("avg_frame_rate") or "24/1"))
    duration = float(report.get("format", {}).get("duration") or v_stream.get("duration") or 0)
    return {
        "original_format": "MP4",
        "width": int(v_stream["width"]),
        "height": int(v_stream["height"]),
        "fps": round(fps, 3),
        "duration_seconds": round(duration, 3),
        "has_audio": a_stream is not None,
        "codec": v_stream.get("codec_name", "h264"),
    }


def _collect_reference_inputs(session, conf, workspace_id: str, project_id: str | None, asset_ids: list[str]) -> tuple[list[dict], str | None]:
    if not asset_ids:
        return [], None
    ref_images: list[dict] = []
    source_video_b64: str | None = None
    for aid in asset_ids:
        asset = session.get(MediaAsset, aid)
        if asset is None or (project_id and asset.project_id != project_id):
            raise Error("NOT_FOUND", "Selected reference asset was not found in this project.", 404)
        proj = session.get(Project, asset.project_id)
        if proj is None or proj.workspace_id != workspace_id:
            raise Error("NOT_FOUND", "Selected reference asset was not found in this workspace.", 404)
        path = artifact_path(conf, f"{workspace_id}/{asset.id}")
        if not path.is_file():
            raise Error("ARTIFACT_MISSING", "Reference asset bytes are missing.", 404)
        if asset.mime == "image/png":
            ref_images.append({"asset_id": asset.id, "mime": asset.mime, "base64": base64.b64encode(path.read_bytes()).decode("ascii")})
        elif asset.mime == "video/mp4" and source_video_b64 is None:
            if asset.rights != "authorized_reuse":
                raise Error("REFERENCE_REUSE_REQUIRED", "Video-guided editing requires authorized_reuse rights.", 422)
            source_video_b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return ref_images, source_video_b64


def create_video_operation(
    conf,
    actor,
    *,
    project_id: str | None,
    job_id: str | None,
    provider_id: str,
    model_id: str,
    operation_type: str,
    prompt: str,
    duration_seconds: int,
    aspect_ratio: str,
    resolution: str,
    reference_asset_ids: list[str],
    previous_operation_id: str | None = None,
    confirm_budget: bool = False,
    idempotency_key: str,
) -> ProviderOperation:
    spending.require_remote()
    try:
        adapter = get_video_gen_adapter(provider_id)
        adapter.validate_request(
            model_id,
            operation_type,
            {
                "duration_seconds": duration_seconds,
                "aspect_ratio": aspect_ratio,
                "resolution": resolution,
                "reference_images": [{} for _ in reference_asset_ids],
            },
        )
    except ProviderError as err:
        raise Error(err.code, str(err), 422) from None
    est_cost, est_basis = adapter.estimate_cost(model_id, duration_seconds)
    snapshot = {
        "prompt": prompt,
        "duration_seconds": duration_seconds,
        "aspect_ratio": aspect_ratio,
        "resolution": resolution,
        "reference_asset_ids": reference_asset_ids,
        "previous_operation_id": previous_operation_id,
    }

    with db(conf, write=True) as session:
        existing = session.scalar(
            select(ProviderOperation).where(
                ProviderOperation.workspace_id == actor.workspace_id,
                ProviderOperation.idempotency_key == idempotency_key,
            )
        )
        if existing:
            if (
                existing.domain != "video_generation" or existing.request_snapshot != snapshot
                or (existing.project_id, existing.job_id, existing.provider_id, existing.model_id, existing.operation_type)
                != (project_id, job_id, provider_id, model_id, operation_type)
            ):
                raise Error("IDEMPOTENCY_CONFLICT", "This request key is already in use for a different operation.")
            return existing
        project = scoped(session, Project, project_id, actor.workspace_id) if project_id else None
        if job_id:
            scoped(session, __import__("studio.db", fromlist=["Job"]).Job, job_id, actor.workspace_id)
        resolve_video_gen_credentials(session, conf, actor.workspace_id, provider_id)
        budget_check_cost = est_cost if est_cost is not None else 0.50
        require_budget(session, actor.workspace_id, budget_check_cost)
        require_project_budget(session, project, budget_check_cost)

        needs_confirm = not confirm_budget and (est_cost is None or est_cost >= 0.25)
        state = "awaiting_budget_authorization" if needs_confirm else "prepared"
        op = ProviderOperation(
            workspace_id=actor.workspace_id,
            project_id=project_id,
            job_id=job_id,
            domain="video_generation",
            provider_id=provider_id,
            model_id=model_id,
            operation_type=operation_type,
            idempotency_key=idempotency_key,
            attempt_ref=uid(),
            state=state,
            request_snapshot=snapshot,
            estimated_cost_usd=est_cost,
            cost_basis=est_basis,
        )
        session.add(op)
        session.flush()
        _record_operation_usage(session, op, outcome="pending", amount=est_cost, basis=est_basis)
        audit(session, actor.workspace_id, actor.id, "video_operation.created", op.id, provider_id=provider_id, state=state)
        return op


def authorize_video_operation(conf, actor, op_id: str) -> ProviderOperation:
    with db(conf, write=True) as session:
        op = scoped_video_operation(session, op_id, actor.workspace_id)
        if op.state != "awaiting_budget_authorization":
            raise Error("INVALID_TRANSITION", "This operation is not awaiting budget authorization.")
        project = scoped(session, Project, op.project_id, actor.workspace_id) if op.project_id else None
        budget_check = op.estimated_cost_usd if op.estimated_cost_usd is not None else 0.50
        require_budget(session, actor.workspace_id, budget_check)
        require_project_budget(session, project, budget_check)
        op.state = "prepared"
        op.updated_at = now()
        audit(session, actor.workspace_id, actor.id, "video_operation.authorized", op.id)
        return op


def _submit_video_operation(conf, workspace_id: str, op_id: str) -> ProviderOperation:
    with db(conf, write=True) as session:
        op = _lock_video_operation(session, op_id, workspace_id)
        if op.state != "prepared":
            return op
        if op.dispatch_attempted:
            return _reconcile_unknown_submission(op)
        if session.get(Workspace, workspace_id).settings.get("paused"):
            raise Error("STUDIO_PAUSED", "The workspace paused new paid work.", 409, True)
        _, creds = resolve_video_gen_credentials(session, conf, workspace_id, op.provider_id)
        adapter = get_video_gen_adapter(op.provider_id)
        ref_images, src_video_b64 = _collect_reference_inputs(
            session, conf, workspace_id, op.project_id, op.request_snapshot.get("reference_asset_ids") or []
        )
        params = dict(op.request_snapshot)
        params["reference_images"] = ref_images
        if src_video_b64:
            params["source_video_base64"] = src_video_b64
        if params.get("previous_operation_id"):
            prev = scoped_video_operation(session, params["previous_operation_id"], workspace_id)
            if prev.project_id != op.project_id or prev.provider_id != op.provider_id:
                raise Error("OPERATION_MISMATCH", "Choose a prior clip from this project and provider.", 422)
            if prev.remote_operation_id:
                params["previous_interaction_id"] = prev.remote_operation_id
        op.dispatch_attempted = True
        op.state = "dispatching"
        op.next_at = (utcnow() + timedelta(minutes=5)).isoformat()
        op.updated_at = now()

    try:
        submitted = adapter.submit(creds, op.model_id, op.operation_type, params, idempotency_key=op.idempotency_key)
        remote_id = submitted.get("remote_operation_id")
        if not remote_id:
            raise ProviderError("The provider did not return an operation ID.", "REMOTE_SUBMISSION_UNKNOWN")
    except ProviderError as err:
        with db(conf, write=True) as session:
            current = scoped_video_operation(session, op_id, workspace_id)
            if err.retriable or err.code == "REMOTE_SUBMISSION_UNKNOWN":
                return _reconcile_unknown_submission(current)
            current.state = "failed"
            current.error = {"code": err.code, "message": str(err)}
            current.updated_at = now()
            _record_operation_usage(session, current, outcome="failed", amount=None, basis="unavailable")
            return current
    with db(conf, write=True) as session:
        current = scoped_video_operation(session, op_id, workspace_id)
        current.remote_operation_id = remote_id
        current.state = "running"
        current.error = None
        current.next_at = current.updated_at = now()
        return current


def _reconcile_unknown_submission(op: ProviderOperation) -> ProviderOperation:
    op.state = "reconciliation_required"
    op.error = {
        "code": "REMOTE_SUBMISSION_UNKNOWN",
        "message": "The provider has not confirmed the operation ID. Reconcile the existing submission before any retry.",
    }
    op.updated_at = now()
    return op


def _lock_video_operation(session, op_id, workspace_id):
    operation = lock_row(session, ProviderOperation, op_id)
    if operation is None or operation.workspace_id != workspace_id or operation.domain != "video_generation":
        raise Error("NOT_FOUND", "That video generation operation was not found.", 404)
    return operation


def _claim_video_operation(operation):
    if operation.lease_owner and (operation.lease_until or "") > now():
        return None
    operation.lease_owner = uid()
    operation.lease_until = (utcnow() + timedelta(minutes=10)).isoformat()
    return operation.lease_owner


def _owns_video_operation(operation, lease):
    return operation.lease_owner == lease and (operation.lease_until or "") > now()


def advance_video_operation(conf, workspace_id: str, op_id: str) -> ProviderOperation:
    from studio.spending import require_remote

    require_remote()
    with db(conf) as session:
        prepared = scoped_video_operation(session, op_id, workspace_id).state == "prepared"
    if prepared:
        return _submit_video_operation(conf, workspace_id, op_id)
    with db(conf, write=True) as session:
        op = _lock_video_operation(session, op_id, workspace_id)
        if op.state == "dispatching":
            return _reconcile_unknown_submission(op) if op.next_at <= now() else op
        if op.state not in ACTIVE_OP_STATES | {"reconciliation_required"}:
            return op
        if not op.remote_operation_id:
            return _reconcile_unknown_submission(op)
        lease = _claim_video_operation(op)
        if lease is None:
            return op
        _, creds = resolve_video_gen_credentials(session, conf, workspace_id, op.provider_id)
        adapter = get_video_gen_adapter(op.provider_id)

    storage_key = None
    stored = False
    try:
        polled = adapter.poll(creds, op.remote_operation_id, op.model_id)
        stage = polled["state"]
        if stage not in {"running", "failed", "canceled"}:
            with TemporaryDirectory(prefix="avs-vgen-") as tmp:
                tmp_mp4 = Path(tmp) / "output.mp4"
                tmp_mp4.write_bytes(adapter.download_output(creds, polled))
                facts = _probe_and_validate_mp4(tmp_mp4)
                asset_id = uid()
                storage_key = f"{workspace_id}/{asset_id}"
                sha, size = store_file(conf, storage_key, tmp_mp4)

        with db(conf, write=True) as session:
            op = _lock_video_operation(session, op_id, workspace_id)
            if not _owns_video_operation(op, lease):
                return op
            op.lease_owner = op.lease_until = None
            op.updated_at = now()
            if stage == "running":
                op.state, op.error = "running", None
                op.next_at = (utcnow() + timedelta(seconds=5)).isoformat()
                return op
            if stage in {"failed", "canceled"}:
                op.state = stage
                op.error = {"code": "REMOTE_EXECUTION_FAILED", "message": polled.get("error") or f"Operation {stage}."}
                _record_operation_usage(session, op, outcome="failed", amount=op.observed_cost_usd, basis="unavailable")
                return op
            _register_video_output(session, op, adapter.label, polled, facts, asset_id, storage_key, sha, size)
        stored = True
        return op
    except (Error, ProviderError, OSError) as error:
        with db(conf, write=True) as session:
            op = _lock_video_operation(session, op_id, workspace_id)
            if not _owns_video_operation(op, lease):
                return op
            op.lease_owner = op.lease_until = None
            if isinstance(error, OSError):
                error = Error("ARTIFACT_STORAGE_FAILED", "The generated asset could not be stored.", 503, True)
            op.error = {"code": error.code, "message": str(error)}
            if error.retriable:
                op.next_at = (utcnow() + timedelta(seconds=15)).isoformat()
            else:
                op.state = "failed"
                _record_operation_usage(session, op, outcome="failed", amount=op.observed_cost_usd, basis="unavailable")
            op.updated_at = now()
            return op
    finally:
        if storage_key and not stored:
            artifact_path(conf, storage_key).unlink(missing_ok=True)


def _register_video_output(session, op, provider_label, polled, facts, asset_id, storage_key, sha, size):
    if op.project_id:
        existing = session.scalar(select(MediaAsset).where(
            MediaAsset.project_id == op.project_id, MediaAsset.source_sha256 == sha, MediaAsset.role == "source",
        ))
        if existing:
            op.output_asset_id = existing.id
        else:
            session.add(MediaAsset(
                id=asset_id, project_id=op.project_id, user_id=session.get(Project, op.project_id).user_id,
                label=f"{provider_label} clip ({op.model_id})", source_type="generated", role="source",
                rights="authorized_reuse", source_sha256=sha, sha256=sha, size=size, mime="video/mp4",
                details=facts | {
                    "provider_id": op.provider_id, "model_id": op.model_id, "operation_id": op.id,
                    "remote_operation_id": op.remote_operation_id, "ephemeral_url_ingested": bool(polled.get("ephemeral_output")),
                },
            ))
            session.flush()
            op.output_asset_id = asset_id
    cost = polled.get("provider_cost_usd")
    if isinstance(cost, (int, float)):
        op.observed_cost_usd, op.cost_basis = float(cost), "provider_reported"
    elif op.estimated_cost_usd is not None:
        op.observed_cost_usd, op.cost_basis = op.estimated_cost_usd, "estimated"
    else:
        op.cost_basis = "unavailable"
    op.result_metadata = facts | {
        "sha256": sha, "bytes": size, "storage_key": storage_key,
        "ephemeral_url_ingested": bool(polled.get("ephemeral_output")),
    }
    op.state, op.error = "artifact_ready", None
    _record_operation_usage(session, op, outcome="completed", amount=op.observed_cost_usd, basis=op.cost_basis)


def cancel_video_operation(conf, actor, op_id: str) -> ProviderOperation:
    with db(conf, write=True) as session:
        op = _lock_video_operation(session, op_id, actor.workspace_id)
        if op.state in {"artifact_ready", "failed", "canceled", "expired"}:
            return op
        if op.state in {"dispatching", "reconciliation_required"} and not op.remote_operation_id:
            raise Error("REMOTE_SUBMISSION_UNKNOWN", "Reconcile the pending remote submission before canceling.")
        if not op.remote_operation_id:
            op.state, op.updated_at = "canceled", now()
            audit(session, actor.workspace_id, actor.id, "video_operation.canceled", op.id)
            return op
        lease = _claim_video_operation(op)
        if lease is None:
            raise Error("OPERATION_BUSY", "The remote operation is being checked. Retry shortly.", 409, True)
        _, creds = resolve_video_gen_credentials(session, conf, actor.workspace_id, op.provider_id)
    confirmed = False
    try:
        confirmed = get_video_gen_adapter(op.provider_id).cancel(creds, op.remote_operation_id)
        if not confirmed:
            raise Error("CANCELLATION_UNCONFIRMED", "The provider has not confirmed cancellation. Refresh the operation status.")
    finally:
        with db(conf, write=True) as session:
            op = _lock_video_operation(session, op_id, actor.workspace_id)
            if _owns_video_operation(op, lease):
                op.lease_owner = op.lease_until = None
                if confirmed:
                    op.state, op.updated_at = "canceled", now()
                    audit(session, actor.workspace_id, actor.id, "video_operation.canceled", op.id)
    return op
