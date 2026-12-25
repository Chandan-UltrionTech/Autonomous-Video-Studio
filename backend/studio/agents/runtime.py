"""AgentRuntime: budget guard, tool permission enforcement, agent_runs ledger, and model calls."""

from __future__ import annotations

import time
from typing import Any

from sqlalchemy import select

from .. import shutdown
from ..connections import resolve
from ..contracts import Error, digest
from ..db import (
    AgentRun,
    Job,
    ProductionRun,
    ProviderOperation,
    Usage,
    Workspace,
    db,
    lock_row,
    lock_workspace,
    now,
    uid,
)
from ..finance import production_headroom_usd
from ..providers import ProviderError, generate_spec, research_model
from ..skills_service import require_pinned_skill_access, role_skill_resources
from ..story import rate
from .context import compile_context
from .contracts import AgentRoleId
from .registry import SPECIALIST_CONTRACTS, enforce_tool_permission, resolve_skills_for_role


class AgentRuntime:
    """Trusted execution runtime mediating LLM calls, budget checks, and agent_run provenance."""

    def __init__(self, conf, *, workspace_id: str, project_id: str | None, job_id: str, production_run_id: str, lease_owner: str | None = None):
        self.conf = conf
        self.workspace_id = workspace_id
        self.project_id = project_id
        self.job_id = job_id
        self.production_run_id = production_run_id
        self.lease_owner = lease_owner

    def require_active_job(self, session, *, fence=False) -> Job:
        job = lock_row(session, Job, self.job_id) if fence else session.get(Job, self.job_id)
        if job is None or job.workspace_id != self.workspace_id:
            raise Error("NOT_FOUND", "Job not found.", 404)
        if self.lease_owner and (job.lease_owner != self.lease_owner or not job.lease_until or job.lease_until <= now()):
            raise Error("LEASE_LOST", "Another worker owns this checkpoint.")
        if job.status in {"canceled", "cancellation_requested"}:
            raise Error("LEASE_LOST", "The job was canceled before this operation.")
        return job

    def check_budget(self, role: AgentRoleId, estimated_usd: float, *, max_agent_usd: float | None = None) -> None:
        contract = SPECIALIST_CONTRACTS[role]
        agent_cap = max_agent_usd if max_agent_usd is not None else contract.max_budget_usd
        if estimated_usd > agent_cap:
            raise Error(
                "QUOTA_EXCEEDED",
                f"Estimated cost (${estimated_usd:.4f}) exceeds {contract.display_name} limit (${agent_cap:.2f}).",
                402,
            )
        with db(self.conf) as session:
            ws = session.get(Workspace, self.workspace_id)
            if ws and ws.settings.get("paused"):
                raise Error("STUDIO_PAUSED", "The workspace paused new paid work.", 409, True)
            job = self.require_active_job(session)
            spent = float(job.applied.get("research_reserved", 0)) + float(job.applied.get("narration_reserved_usd", 0)) + (
                float(job.applied.get("managed_reserved_cents", 0)) / 100.0
            )
            if spent + estimated_usd > float(job.reserved):
                raise Error(
                    "QUOTA_EXCEEDED",
                    f"Job budget (${job.reserved:.2f}) cannot safely cover {contract.display_name} request (${estimated_usd:.4f}).",
                    402,
                )

    def start_agent_run(
        self,
        role: AgentRoleId,
        *,
        node_name: str,
        scene_id: str | None = None,
        provider: str | None = None,
        model: str | None = None,
        reasoning_effort: str | None = None,
        skill_versions: list[dict[str, str]] | None = None,
        input_hashes: dict[str, Any] | None = None,
        attempt: int = 1,
    ) -> str:
        contract = SPECIALIST_CONTRACTS[role]
        run_id = uid()
        with db(self.conf, write=True) as session:
            session.add(
                AgentRun(
                    id=run_id,
                    workspace_id=self.workspace_id,
                    production_run_id=self.production_run_id,
                    agent_id=role,
                    agent_version=contract.version,
                    scene_id=scene_id,
                    node_name=node_name,
                    status="running",
                    attempt=attempt,
                    provider=provider,
                    model=model,
                    reasoning_effort=reasoning_effort,
                    skill_versions=skill_versions or [],
                    input_hashes=input_hashes or {},
                    output_artifact_ids=[],
                    tool_calls=[],
                    usage={},
                )
            )
            prod = session.get(ProductionRun, self.production_run_id)
            if prod is not None:
                prod.current_node = node_name
                prod.updated_at = now()
        return run_id

    def finish_agent_run(
        self,
        agent_run_id: str,
        *,
        status: str,
        output_artifact_ids: list[str] | None = None,
        tool_calls: list[str] | None = None,
        usage: dict[str, Any] | None = None,
        estimated_cost_usd: float | None = None,
        actual_cost_usd: float | None = None,
        latency_ms: int | None = None,
        provider: str | None = None,
        model: str | None = None,
        error: dict[str, Any] | None = None,
    ) -> None:
        with db(self.conf, write=True) as session:
            row = session.get(AgentRun, agent_run_id)
            if row is None:
                return
            row.status = status
            if output_artifact_ids is not None:
                row.output_artifact_ids = output_artifact_ids
            if tool_calls is not None:
                row.tool_calls = tool_calls
            if usage is not None:
                row.usage = usage
            if estimated_cost_usd is not None:
                row.estimated_cost_usd = estimated_cost_usd
            if actual_cost_usd is not None:
                row.actual_cost_usd = actual_cost_usd
            if latency_ms is not None:
                row.latency_ms = latency_ms
            if provider is not None:
                row.provider = provider
            if model is not None:
                row.model = model
            if error is not None:
                row.error = error
            row.updated_at = now()

    def invoke_structured_specialist(
        self,
        *,
        role: AgentRoleId,
        node_name: str,
        policy: dict[str, Any],
        prompt: str,
        output_schema: dict[str, Any],
        tool_name: str,
        style_id: str | None = None,
        requested_skill_ids: list[str] | None = None,
        scene_id: str | None = None,
        input_hashes: dict[str, str] | None = None,
        max_output_tokens: int = 4096,
        vision_images: list[dict[str, str]] | None = None,
        request_contract_versions: dict[str, int] | None = None,
    ) -> tuple[str, dict[str, Any], dict[str, Any]]:
        """Execute a bounded, permission-checked, budget-enforced structured LLM specialist turn."""
        enforce_tool_permission(role, tool_name)
        role_cfg = policy.get(role) or {"provider": "auto", "model": None, "reasoning_effort": None}

        with db(self.conf) as session:
            provider, _, creds = resolve(
                session,
                self.conf,
                self.workspace_id,
                {"provider": role_cfg.get("provider", "auto"), "connection_id": role_cfg.get("connection_id")},
                "research",
            )
        model = research_model(provider, creds, role_cfg.get("model"), role_cfg.get("reasoning_effort"))
        prices = rate(model)
        with db(self.conf) as session:
            job_row = session.get(Job, self.job_id)
            pinned_skills = ((job_row.applied or {}).get("skills_manifest") or {}).get("skills") or [] if job_row else []
            skill_info = resolve_skills_for_role(
                role,
                requested_skill_ids=requested_skill_ids,
                style_id=style_id,
                provider=provider,
                pinned_skills=pinned_skills,
            )
            role_resources = role_skill_resources(session, self.conf, skill_info["delivered"], role) if job_row else {}
        skill_versions = [
            {k: s[k] for k in ("id", "version", "state", "sha256", "package_id", "required") if s.get(k) is not None}
            for s in skill_info["delivered"]
        ]
        # Anthropic adaptive thinking shares max_tokens with the final structured JSON.
        # Reserve enough headroom so medium/high effort turns do not truncate at stop_reason=max_tokens.
        if provider == "anthropic" and role_cfg.get("reasoning_effort"):
            floor = 16384 if role == "storyboard" else 12288 if role == "screenwriter" else 6144
            max_output_tokens = min(max(max_output_tokens, floor), 32768)
        settings: dict[str, Any] = {"max_output_tokens": max_output_tokens}
        if role_cfg.get("reasoning_effort") is not None:
            settings["reasoning_effort"] = role_cfg["reasoning_effort"]
        if vision_images:
            settings["vision_images"] = vision_images
        context = compile_context(
            role, provider, prompt, output_schema, settings, skill_info["delivered"],
            guarded=bool(job_row and job_row.applied.get("production_plan")),
            skill_resources=role_resources,
        )
        full_prompt, instructions = context.prompt, context.instructions
        prompt_provenance = context.manifest["system_prompt"]

        with db(self.conf) as session:
            job = self.require_active_job(session)
            plan = job.applied.get("creative_plan") or {}
            plan_revision = plan.get("id") if role in {"screenwriter", "storyboard"} and plan.get("decision") == "regenerate" else None
            request_key = digest({
                "run": self.production_run_id, "role": role, "node": node_name, "scene": scene_id,
                "provider": provider, "model": model, "prompt": full_prompt, "schema": output_schema,
                "settings": settings, "revision": plan_revision,
            })
            operation = session.scalar(select(ProviderOperation).where(
                ProviderOperation.workspace_id == self.workspace_id, ProviderOperation.idempotency_key == request_key,
            ))
            system_request_key = digest({"previous_request_key": request_key, "system_prompt": prompt_provenance})
            if operation is None:
                operation = session.scalar(select(ProviderOperation).where(
                    ProviderOperation.workspace_id == self.workspace_id, ProviderOperation.idempotency_key == system_request_key,
                ))
            contract_version = (request_contract_versions or {}).get(provider)
            old_output_invalid = (
                operation is not None and operation.state == "failed"
                and (operation.error or {}).get("code") == "SPEC_INVALID"
            )
            if contract_version and (operation is None or old_output_invalid):
                request_key = digest({"previous_request_key": request_key, "wire_contract_version": contract_version})
                operation = session.scalar(select(ProviderOperation).where(
                    ProviderOperation.workspace_id == self.workspace_id, ProviderOperation.idempotency_key == request_key,
                ))
                request_key = digest({"previous_request_key": request_key, "system_prompt": prompt_provenance})
                if operation is None:
                    operation = session.scalar(select(ProviderOperation).where(
                        ProviderOperation.workspace_id == self.workspace_id, ProviderOperation.idempotency_key == request_key,
                    ))
            elif operation is None:
                request_key = system_request_key
            if operation and operation.state == "completed":
                saved = operation.result_metadata
                return saved["agent_run_id"], saved["spec"], saved["model_metadata"]
            if operation and operation.state in {"dispatching", "unknown"}:
                raise Error("REMOTE_SUBMISSION_UNKNOWN", f"{role} has no confirmed response from {provider}. Check provider records before retrying.")
            if operation and operation.state == "failed":
                raise Error("SPEC_INVALID", "The provider's saved response did not satisfy the specialist contract.", 422)

        if shutdown.draining:
            raise shutdown.WorkerDraining()

        est_input_tokens = context.manifest["estimated_input_tokens"]
        est_usd = (
            round((est_input_tokens * prices[0] + max_output_tokens * prices[1]) / 1_000_000.0, 6)
            if prices
            else 0.05
        )
        self.check_budget(role, est_usd, max_agent_usd=role_cfg.get("max_cost_usd"))

        agent_run_id = self.start_agent_run(
            role,
            node_name=node_name,
            scene_id=scene_id,
            provider=provider,
            model=model,
            reasoning_effort=role_cfg.get("reasoning_effort"),
            skill_versions=skill_versions,
            input_hashes=(input_hashes or {"prompt_sha256": digest(prompt)}) | {"context_manifest": context.manifest},
        )

        started = time.monotonic()
        operation_id = None
        try:
            with db(self.conf, write=True) as session:
                lock_workspace(session, self.workspace_id)
                job = self.require_active_job(session, fence=True)
                if session.get(Workspace, self.workspace_id).settings.get("paused"):
                    raise Error("STUDIO_PAUSED", "The workspace paused new paid work.", 409, True)
                operation = session.scalar(select(ProviderOperation).where(
                    ProviderOperation.workspace_id == self.workspace_id,
                    ProviderOperation.idempotency_key == request_key,
                ))
                if operation and operation.state == "completed":
                    saved = operation.result_metadata
                    session.get(AgentRun, agent_run_id).status = "skipped"
                    return saved["agent_run_id"], saved["spec"], saved["model_metadata"]
                if operation and operation.state in {"dispatching", "unknown"}:
                    raise Error("REMOTE_SUBMISSION_UNKNOWN", "The specialist request already has a pending provider outcome.")
                if operation and operation.state == "failed":
                    raise Error("SPEC_INVALID", "The provider's saved response did not satisfy the specialist contract.", 422)
                unresolved = session.scalar(
                    select(ProviderOperation.id)
                    .join(AgentRun, AgentRun.id == ProviderOperation.attempt_ref)
                    .where(
                        ProviderOperation.workspace_id == self.workspace_id,
                        ProviderOperation.job_id == self.job_id,
                        ProviderOperation.domain == "structured_specialist",
                        ProviderOperation.state.in_(("dispatching", "unknown")),
                        AgentRun.production_run_id == self.production_run_id,
                        AgentRun.agent_id == role,
                        AgentRun.node_name == node_name,
                        AgentRun.scene_id == scene_id,
                    )
                    .limit(1)
                )
                if unresolved is not None:
                    raise Error("REMOTE_SUBMISSION_UNKNOWN", "Reconcile the previous specialist request before sending changed inputs.")
                reserved_so_far = float(job.applied.get("research_reserved", 0.0))
                managed = float(job.applied.get("managed_reserved_cents", 0)) / 100
                require_pinned_skill_access(session, job)
                committed = reserved_so_far + float(job.applied.get("narration_reserved_usd", 0)) + managed
                if est_usd > production_headroom_usd(session, job, committed):
                    raise Error("QUOTA_EXCEEDED", "The job budget cannot safely cover this specialist request.", 402)
                job.applied = job.applied | {"research_reserved": round(reserved_so_far + est_usd, 6)}
                row = session.get(ProviderOperation, operation.id) if operation else ProviderOperation(
                    workspace_id=self.workspace_id, project_id=self.project_id, job_id=self.job_id,
                    domain="structured_specialist", operation_type=role, provider_id=provider, model_id=model,
                    idempotency_key=request_key, attempt_ref=agent_run_id,
                    request_snapshot={
                        "production_run_id": self.production_run_id, "node": node_name,
                        "system_prompt": prompt_provenance, "estimated_input_tokens": est_input_tokens,
                        "context_manifest": context.manifest,
                    },
                )
                row.state, row.dispatch_attempted, row.estimated_cost_usd = "dispatching", True, est_usd
                session.add(row)
                session.flush()
                operation_id = row.id

            res = generate_spec(provider, creds, model, full_prompt, output_schema, settings | {"system_instructions": instructions})
            latency_ms = int((time.monotonic() - started) * 1000)
            usage = res.get("usage") or {}
            in_tok = usage.get("input_tokens")
            out_tok = usage.get("output_tokens")
            actual_usd = (
                round((in_tok * prices[0] + out_tok * prices[1]) / 1_000_000.0, 6)
                if prices and isinstance(in_tok, int) and isinstance(out_tok, int)
                else None
            )
            metadata = {"provider": provider, "model": res["model"], "usage": usage, "cost_usd": actual_usd}
            with db(self.conf, write=True) as session:
                row = session.get(ProviderOperation, operation_id)
                row.state, row.updated_at = "completed", now()
                row.remote_operation_id = res.get("request_id")
                row.result_metadata = {"spec": res["spec"], "agent_run_id": agent_run_id, "model_metadata": metadata}
                row.cost_basis = "estimated" if actual_usd is not None else "unavailable"
                session.add(
                    Usage(
                        workspace_id=self.workspace_id,
                        project_id=self.project_id,
                        job_id=self.job_id,
                        operation_id=operation_id,
                        provider=provider,
                        model=res["model"],
                        stage=f"agent_{role}",
                        metrics=usage | {
                            "request_id": res.get("request_id"),
                            "agent_run_id": agent_run_id,
                            "production_run_id": self.production_run_id,
                            "outcome": "completed",
                        },
                        amount=actual_usd,
                        basis="estimated" if actual_usd is not None else "unavailable",
                    )
                )
                agent_run = session.get(AgentRun, agent_run_id)
                agent_run.status, agent_run.tool_calls = "completed", [tool_name]
                agent_run.usage, agent_run.model = usage, res["model"]
                agent_run.estimated_cost_usd, agent_run.actual_cost_usd = est_usd, actual_usd
                agent_run.latency_ms, agent_run.updated_at = latency_ms, now()
                from ..finance import record_or_reconcile_billable_event, usd_to_micro

                record_or_reconcile_billable_event(
                    session,
                    workspace_id=self.workspace_id,
                    project_id=self.project_id,
                    job_id=self.job_id,
                    operation_id=operation_id,
                    target_id=None,
                    provider=provider,
                    model=res["model"],
                    stage=f"agent_{role}",
                    event_key=f"op:{operation_id}",
                    provider_request_id=res.get("request_id"),
                    usage_metrics=usage,
                    cost_micro_usd=usd_to_micro(actual_usd) if actual_usd is not None else None,
                    cost_basis="observed_estimate" if actual_usd is not None else "unavailable",
                    allocation_scope="shared",
                    state="completed",
                )
            return agent_run_id, res["spec"], metadata
        except (ProviderError, Error) as exc:
            latency_ms = int((time.monotonic() - started) * 1000)
            failed_usage = exc.usage if isinstance(exc, ProviderError) and isinstance(exc.usage, dict) else None
            failed_req_id = exc.request_id if isinstance(exc, ProviderError) else None
            failed_usd = None
            if failed_usage:
                in_tok = failed_usage.get("input_tokens")
                out_tok = failed_usage.get("output_tokens")
                if prices and isinstance(in_tok, int) and isinstance(out_tok, int):
                    failed_usd = round((in_tok * prices[0] + out_tok * prices[1]) / 1_000_000.0, 6)
            if operation_id is not None:
                with db(self.conf, write=True) as session:
                    row = session.get(ProviderOperation, operation_id)
                    if exc.code in {"AUTH_REQUIRED", "API_PERMISSION_DENIED", "PAYMENT_REQUIRED", "RATE_LIMITED"}:
                        row.state = "rejected"
                        job = session.get(Job, self.job_id)
                        job.applied = job.applied | {"research_reserved": round(max(0.0, job.applied["research_reserved"] - est_usd), 6)}
                    elif exc.code == "SPEC_INVALID":
                        row.state = "failed"
                    else:
                        row.state = "unknown"
                    if failed_req_id:
                        row.remote_operation_id = failed_req_id
                    if failed_usage:
                        row.cost_basis = "estimated" if failed_usd is not None else "unavailable"
                        session.add(
                            Usage(
                                workspace_id=self.workspace_id,
                                project_id=self.project_id,
                                job_id=self.job_id,
                                operation_id=operation_id,
                                provider=provider,
                                model=model,
                                stage=f"agent_{role}",
                                metrics=failed_usage | {
                                    "request_id": failed_req_id,
                                    "agent_run_id": agent_run_id,
                                    "production_run_id": self.production_run_id,
                                    "outcome": "failed",
                                },
                                amount=failed_usd,
                                basis="estimated" if failed_usd is not None else "unavailable",
                            )
                        )
                        from ..finance import record_or_reconcile_billable_event, usd_to_micro

                        record_or_reconcile_billable_event(
                            session,
                            workspace_id=self.workspace_id,
                            project_id=self.project_id,
                            job_id=self.job_id,
                            operation_id=operation_id,
                            target_id=None,
                            provider=provider,
                            model=model,
                            stage=f"agent_{role}",
                            event_key=f"op:{operation_id}",
                            provider_request_id=failed_req_id,
                            usage_metrics=failed_usage,
                            cost_micro_usd=usd_to_micro(failed_usd) if failed_usd is not None else None,
                            cost_basis="observed_estimate" if failed_usd is not None else "unavailable",
                            allocation_scope="shared",
                            state="failed",
                        )
                    row.error, row.updated_at = {"code": exc.code}, now()
            self.finish_agent_run(
                agent_run_id,
                status="failed",
                tool_calls=[tool_name],
                usage=failed_usage,
                estimated_cost_usd=est_usd,
                actual_cost_usd=failed_usd,
                latency_ms=latency_ms,
                provider=provider,
                model=model,
                error={"code": exc.code, "message": str(exc)},
            )
            raise
