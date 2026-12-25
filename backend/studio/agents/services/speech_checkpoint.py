"""Durable speech dispatch records and cumulative budget guards for legacy and LangGraph flows."""

from __future__ import annotations

from pathlib import Path
from shutil import copyfile
from typing import Any

from sqlalchemy import select

from ...contracts import Error, digest
from ...db import Job, ProviderOperation, Usage, Workspace, db, lock_row, lock_workspace, now, uid
from ...finance import production_headroom_usd, record_or_reconcile_billable_event, usd_to_micro
from ...providers.http import ProviderError
from ...providers.speech_pricing import SPEECH_PRICING, estimate_speech_cost
from ...storage import artifact_path, file_hash, store_file
from ..registry import SPECIALIST_CONTRACTS

_KNOWN_UNPRICED_CLOUD = {
    provider
    for (provider, _), entry in SPEECH_PRICING.items()
    if entry.get("basis") == "unavailable" and provider not in {"local_system", "self_hosted_kokoro", "edge_tts"}
}
_KNOWN_REJECTION_CODES = {
    "AUTH_REQUIRED",
    "API_PERMISSION_DENIED",
    "PAYMENT_REQUIRED",
    "RATE_LIMITED",
    "LANGUAGE_UNSUPPORTED",
    "VOICE_NOT_FOUND",
    "UNSUPPORTED_CAPABILITY",
    "CUSTOM_VOICE_REVOKED",
    "CUSTOM_VOICE_UNAVAILABLE",
    "CUSTOM_VOICE_RESTRICTED",
    "CONSENT_REQUIRED",
}


def _reconcile_speech_billable(
    session,
    *,
    operation: ProviderOperation,
    provider: str,
    model: str | None,
    usage_metrics: dict[str, Any] | None,
    cost_usd: float | None,
    cost_basis: str,
    remote_request_id: str | None,
    state: str,
) -> None:
    basis_map = {
        "observed": "provider_reported",
        "provider_reported": "provider_reported",
        "estimated": "observed_estimate",
        "settled": "settled_actual",
        "settled_actual": "settled_actual",
    }
    mapped_basis = basis_map.get(cost_basis, "unavailable") if cost_usd is not None else "unavailable"
    record_or_reconcile_billable_event(
        session,
        workspace_id=operation.workspace_id,
        project_id=operation.project_id,
        job_id=operation.job_id,
        operation_id=operation.id,
        target_id=None,
        provider="openai" if provider == "openai_realtime" else provider,
        model=model,
        stage="narration",
        event_key=f"op:{operation.id}",
        provider_request_id=remote_request_id,
        usage_metrics=usage_metrics or {},
        cost_micro_usd=usd_to_micro(cost_usd) if cost_usd is not None else None,
        cost_basis=mapped_basis,
        allocation_scope="shared",
        state=state,
    )


def durable_speech_dispatch(
    conf,
    *,
    workspace_id: str,
    project_id: str | None,
    job_id: str,
    attempt_ref: str,
    provider: str,
    model: str | None,
    destination: Path,
    inputs: dict[str, Any],
    synthesize,
    domain: str = "legacy_speech",
    production_run_id: str | None = None,
    lease_owner: str | None = None,
    max_speech_budget_usd: float | None = None,
    reuse_unchanged_stem: bool = True,
) -> dict[str, Any]:
    """Execute speech synthesis outside DB transactions with durable intent, stem reuse, and cumulative budget checks."""
    if provider != "local_system":
        from studio.spending import require_remote

        require_remote()
    if provider in {"local_system", "self_hosted_kokoro", "edge_tts"}:
        return synthesize()

    input_fp = digest({"provider": provider, "model": model, "inputs": inputs})
    request_key = digest({
        "run": production_run_id,
        "job": job_id if production_run_id is None else None,
        "attempt": attempt_ref,
        "provider": provider,
        "model": model,
        "segment": destination.name,
        "inputs": inputs,
    })
    est_info = estimate_speech_cost(provider, model, text=inputs.get("text", ""))
    price = est_info.get("estimated_usd")
    allow_unpriced_cloud = price is None and provider in _KNOWN_UNPRICED_CLOUD

    # Phase 1: Claim -> Authorize -> Persist Intent (short write transaction)
    with db(conf, write=True) as session:
        lock_workspace(session, workspace_id)
        job = lock_row(session, Job, job_id)
        if job is None or job.workspace_id != workspace_id:
            raise Error("NOT_FOUND", "Job not found.", 404)
        if lease_owner and (job.lease_owner != lease_owner or not job.lease_until or job.lease_until <= now()):
            raise Error("LEASE_LOST", "Another worker owns this checkpoint.")
        if job.status in {"canceled", "cancellation_requested"}:
            raise Error("LEASE_LOST", "The job was canceled before this speech operation.")

        operation = session.scalar(
            select(ProviderOperation).where(
                ProviderOperation.workspace_id == workspace_id,
                ProviderOperation.idempotency_key == request_key,
            )
        )
        if operation and operation.state == "completed":
            result = operation.result_metadata or {}
            path = artifact_path(conf, result["storage_key"])
            if not path.is_file() or file_hash(path) != result.get("sha256"):
                raise Error("ARTIFACT_INVALID", "The saved speech bytes no longer match their checkpoint.")
            destination.parent.mkdir(parents=True, exist_ok=True)
            copyfile(path, destination)
            return result["synthesis"]
        if operation and operation.state in {"dispatching", "unknown", "reconciliation_required"}:
            raise Error(
                "REMOTE_SUBMISSION_UNKNOWN",
                "A speech request has an unknown provider outcome. Reconcile it before retrying.",
                409,
                True,
            )

        if reuse_unchanged_stem:
            prior_completed = list(
                session.scalars(
                    select(ProviderOperation)
                    .where(
                        ProviderOperation.workspace_id == workspace_id,
                        ProviderOperation.job_id == job_id,
                        ProviderOperation.provider_id == provider,
                        ProviderOperation.state == "completed",
                        ProviderOperation.domain.in_(("graph_speech", "legacy_speech")),
                    )
                    .order_by(ProviderOperation.created_at.desc())
                )
            )
            for prev in prior_completed:
                snap = prev.request_snapshot or {}
                res_meta = prev.result_metadata or {}
                if snap.get("input_fingerprint") == input_fp and res_meta.get("storage_key") and res_meta.get("sha256"):
                    cached_path = artifact_path(conf, res_meta["storage_key"])
                    if cached_path.is_file() and file_hash(cached_path) == res_meta["sha256"]:
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        copyfile(cached_path, destination)
                        return res_meta["synthesis"]

        if session.get(Workspace, workspace_id).settings.get("paused"):
            raise Error("STUDIO_PAUSED", "The workspace paused new paid work.", 409, True)
        if price is None and not allow_unpriced_cloud:
            raise Error(
                "PRICING_UNVERIFIED",
                "Configure a speech model with a known rate before requesting paid narration.",
                503,
            )

        applied = dict(job.applied or {})
        reserved = float(applied.get("narration_reserved_usd", 0.0))
        other = float(applied.get("research_reserved", 0.0)) + float(applied.get("managed_reserved_cents", 0)) / 100.0
        headroom = production_headroom_usd(session, job, other + reserved)
        charge_est = float(price or 0.0)

        if max_speech_budget_usd is not None and price is not None and round(reserved + charge_est, 6) > round(max_speech_budget_usd, 6):
            raise Error("QUOTA_EXCEEDED", "The remaining narration budget cannot cover this speech request.", 402)
        if price is not None and round(charge_est, 6) > round(headroom, 6):
            raise Error("QUOTA_EXCEEDED", "The remaining job budget cannot cover this speech request.", 402)
        if allow_unpriced_cloud and headroom <= 0:
            raise Error("QUOTA_EXCEEDED", "The remaining job budget cannot cover this speech request.", 402)

        job.applied = applied | {"narration_reserved_usd": round(reserved + charge_est, 6)}
        if operation is None:
            operation = ProviderOperation(
                workspace_id=workspace_id,
                project_id=project_id,
                job_id=job_id,
                domain=domain,
                provider_id=provider,
                model_id=model or "default",
                operation_type="synthesize",
                idempotency_key=request_key,
                attempt_ref=str(attempt_ref)[:120],
                request_snapshot={
                    "production_run_id": production_run_id,
                    "coding_attempt": attempt_ref,
                    "input_fingerprint": input_fp,
                    "segment": destination.name,
                },
            )
            session.add(operation)
        operation.state = "dispatching"
        operation.dispatch_attempted = True
        operation.estimated_cost_usd = price
        operation.updated_at = now()
        session.flush()
        operation_id = operation.id

    # Phase 2: Execute Outside Transaction + Store Immutable Object
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        synthesis = synthesize()
        if not destination.is_file() or destination.stat().st_size <= 0:
            raise RuntimeError("Speech synthesis produced no audio file.")
        key = f"{workspace_id}/{uid()}"
        checksum, size = store_file(conf, key, destination)
    except Exception as exc:
        err_code = getattr(exc, "code", "REMOTE_SUBMISSION_UNKNOWN")
        known_rejection = isinstance(exc, (ProviderError, Error)) and err_code in _KNOWN_REJECTION_CODES
        with db(conf, write=True) as session:
            operation = session.get(ProviderOperation, operation_id)
            operation.state = "rejected" if known_rejection else "unknown"
            operation.error = {"code": err_code}
            operation.updated_at = now()
            if known_rejection:
                job = lock_row(session, Job, job_id)
                if job is not None:
                    cur_res = float((job.applied or {}).get("narration_reserved_usd", 0.0))
                    job.applied = (job.applied or {}) | {
                        "narration_reserved_usd": round(max(0.0, cur_res - charge_est), 6),
                    }
            else:
                session.add(
                    Usage(
                        workspace_id=workspace_id,
                        project_id=project_id,
                        job_id=job_id,
                        operation_id=operation.id,
                        provider="openai" if provider == "openai_realtime" else provider,
                        model=model,
                        stage="narration",
                        amount=None,
                        basis="unavailable",
                        metrics={"outcome": "unknown", "attempt_ref": attempt_ref, "error_code": err_code},
                    )
                )
                _reconcile_speech_billable(
                    session,
                    operation=operation,
                    provider=provider,
                    model=model,
                    usage_metrics={"outcome": "unknown", "attempt_ref": attempt_ref},
                    cost_usd=None,
                    cost_basis="unavailable",
                    remote_request_id=None,
                    state="unknown",
                )
        if known_rejection:
            raise
        raise Error(
            "REMOTE_SUBMISSION_UNKNOWN",
            "The speech request may have been charged. Reconcile it before retrying.",
            409,
            True,
        ) from None

    # Phase 3: Validate + Finalize + Reconcile (short write transaction)
    with db(conf, write=True) as session:
        operation = session.get(ProviderOperation, operation_id)
        operation.result_metadata = {
            "storage_key": key,
            "sha256": checksum,
            "bytes": size,
            "synthesis": synthesis,
            "input_fingerprint": input_fp,
        }
        operation.state = "completed"
        operation.error = None
        operation.updated_at = now()
        cost = synthesis.get("cost_usd")
        basis = (synthesis.get("cost_basis") or "unavailable") if cost is not None else "unavailable"
        operation.observed_cost_usd = cost
        operation.cost_basis = basis
        operation.remote_operation_id = synthesis.get("request_id") or synthesis.get("response_id")
        session.add(
            Usage(
                workspace_id=workspace_id,
                project_id=project_id,
                job_id=job_id,
                operation_id=operation.id,
                provider="openai" if provider == "openai_realtime" else provider,
                model=model,
                stage="narration",
                amount=cost,
                basis=basis,
                metrics=(synthesis.get("usage") or {})
                | {
                    "outcome": "completed",
                    "attempt_ref": attempt_ref,
                    "request_id": synthesis.get("request_id") or synthesis.get("response_id"),
                },
            )
        )
        _reconcile_speech_billable(
            session,
            operation=operation,
            provider=provider,
            model=model,
            usage_metrics=synthesis.get("usage") or {},
            cost_usd=cost,
            cost_basis=basis,
            remote_request_id=synthesis.get("request_id") or synthesis.get("response_id"),
            state="completed",
        )
        if cost is not None:
            job = lock_row(session, Job, job_id)
            if job is not None:
                cur_res = float((job.applied or {}).get("narration_reserved_usd", 0.0))
                delta = float(cost) - charge_est
                job.applied = (job.applied or {}) | {
                    "narration_reserved_usd": round(max(0.0, cur_res + delta), 6),
                }
    return synthesis


def checkpoint_speech(runtime, attempt_ref, provider, model, destination: Path, inputs: dict, synthesize):
    """LangGraph-compatible wrapper around durable_speech_dispatch."""
    with db(runtime.conf) as session:
        job = runtime.require_active_job(session)
        applied = job.applied or {}
        cap = (applied.get("agent_model_policy") or {}).get("audio_director", {}).get("max_cost_usd")
        if cap is None:
            cap = SPECIALIST_CONTRACTS["audio_director"].max_budget_usd
    return durable_speech_dispatch(
        runtime.conf,
        workspace_id=runtime.workspace_id,
        project_id=runtime.project_id,
        job_id=runtime.job_id,
        attempt_ref=attempt_ref,
        provider=provider,
        model=model,
        destination=destination,
        inputs=inputs,
        synthesize=synthesize,
        domain="graph_speech",
        production_run_id=runtime.production_run_id,
        lease_owner=runtime.lease_owner,
        max_speech_budget_usd=float(cap),
        reuse_unchanged_stem=True,
    )
