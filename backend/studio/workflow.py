from hashlib import sha256
from hmac import compare_digest

from sqlalchemy import select

from studio import spending

from .agents.model_policy import resolve_agent_model_policy
from .agents.services.licensed_assets import source_transport
from .contracts import (
    CREATIVE_DIRECTION_VERSION,
    CRITIQUE_EVIDENCE_VERSION,
    PRODUCTION_PLAN_VERSION,
    Error,
    ExecutionFeatures,
    Settings,
    digest,
)
from .db import (
    Account,
    Artifact,
    Audit,
    Connection,
    IntelligenceOperation,
    Job,
    JobEvent,
    OutboxMessage,
    ProductionRun,
    Project,
    Publication,
    Review,
    Rule,
    Version,
    Workspace,
    lock_workspace,
    now,
    uid,
)
from .development import pin_runtime
from .finance import (
    authorize_budget_reservation,
    authorize_job_budget_change,
    release_unused_reservation,
    require_current_quote,
    usd_to_micro,
    workspace_budget_exposure,
)
from .naming import derive_display_title
from .platform_profiles import materialize_job_targets_and_plan, resolve_profile, validate_duration_for_profile
from .projects import (
    apply_project_defaults,
    promote_or_attach_draft,
    reference_observations,
    standalone_project,
)
from .providers import PROVIDERS, ProviderError, get_coding_driver, research_model
from .providers.production import ANTHROPIC_DEFAULT_MODEL
from .publication_policy import ACTIVE_RELEASE, freeze_release, verify_release
from .skill_policy import required_skill_ids
from .skills_registry import apply_required_skills, resolve_skills
from .skills_service import resolve_project_skills
from .storage import artifact_path, file_hash

STAGES = {"queued", "discovering", "researching", "scripting", "generating", "rendering", "qa"}
ACTIVE = STAGES | {"revision_requested", "cancellation_requested"}
PLAN_REVIEW = "awaiting_plan_review"
FAILED = {"failed", "blocked_external"}
SENDING = ACTIVE_RELEASE
MOVES = {
    "queued": {"discovering", "researching"},
    "discovering": {"researching"},
    "researching": {"scripting"},
    "scripting": {"generating", PLAN_REVIEW},
    PLAN_REVIEW: {"scripting", "generating", "canceled", "cancellation_requested"},
    "generating": {"rendering"},
    "rendering": {"qa", "generating"},
    "qa": {"awaiting_review", "generating"},
    "awaiting_review": {"approved", "rejected", "revision_requested", "rendering"},
    "approved": {"awaiting_review", "rejected", "revision_requested", "rendering"},
    "rejected": {"revision_requested", "rendering"},
    "revision_requested": {"scripting", "cancellation_requested", "canceled"},
    "cancellation_requested": {"canceled"},
    "failed": ACTIVE,
    "blocked_external": ACTIVE,
}
MILESTONES = {
    "awaiting_review": "ready_for_review",
    "failed": "job_failed",
    "blocked_external": "job_blocked",
    "canceled": "job_canceled",
}


def scoped(session, model, identifier, workspace):
    row = session.get(model, identifier)
    if row is None or row.workspace_id != workspace:
        raise Error("NOT_FOUND", "That item was not found in this workspace.", 404)
    return row


def audit(session, workspace, actor, action, subject, **details):
    session.add(Audit(workspace_id=workspace, actor_id=actor, action=action, subject=subject, details=details))


def job_event(session, job, message, **details):
    session.add(JobEvent(job_id=job.id, status=job.status, message=message[:240], details=details))
    job.updated_at = now()


def transition(session, job, status, message, **details):
    allowed = MOVES.get(job.status, set())
    if job.status in ACTIVE:
        allowed = allowed | FAILED
    if job.status in STAGES:
        allowed = allowed | {"cancellation_requested", "canceled"}
    if status not in allowed:
        raise Error("INVALID_TRANSITION", f"The job cannot move from {job.status} to {status}.")
    job.status, job.next_at, job.step_attempt = status, now(), 0
    if status == "canceled" and (job.applied.get("execution") or {}).get("workflow_engine") == "langgraph_v1":
        run = session.scalar(select(ProductionRun).where(ProductionRun.job_id == job.id)
                             .order_by(ProductionRun.created_at.desc()).limit(1))
        if run and run.status in {"queued", "running", "interrupted", "failed"}:
            run.status, run.updated_at = "canceled", now()
    if status in MILESTONES:
        details.setdefault("notification_kind", MILESTONES[status])
    if status in {"awaiting_review", "failed", "blocked_external", "canceled"}:
        release_unused_reservation(session, workspace_id=job.workspace_id, job_id=job.id, reason=f"status_{status}")
    job_event(session, job, message, **details)


def require_budget(session, workspace, cost):
    lock_workspace(session, workspace)
    settings = Settings.model_validate(session.get(Workspace, workspace).settings)
    if settings.paused:
        raise Error("STUDIO_PAUSED", "New work is paused by the workspace administrator.")
    if workspace_budget_exposure(session, workspace) + usd_to_micro(cost) > usd_to_micro(settings.max_daily_spend):
        raise Error("QUOTA_EXCEEDED", "The requested budget exceeds the workspace daily limit.")


def model_selection(session, workspace, data):
    preferences = Settings.model_validate(session.get(Workspace, workspace).settings).model_preferences
    selections = {}
    for stage in ("stage1", "stage2"):
        selected = data[stage].copy()
        preferred = getattr(preferences, stage)
        if preferred and not selected.get("connection_id") and selected["provider"] in ("auto", preferred.provider):
            selected["provider"] = preferred.provider
            selected["model"] = selected.get("model") or preferred.model
            if selected["model"] == preferred.model and selected.get("reasoning_effort") is None:
                selected["reasoning_effort"] = preferred.reasoning_effort
        selections[stage] = selected
    coding = selections["stage2"]
    research = selections["stage1"]
    try:
        if research["provider"] != "auto" and research.get("model") and research.get("reasoning_effort") is not None:
            research_model(research["provider"], {}, research["model"], research["reasoning_effort"])
        if coding.get("model") and coding.get("reasoning_effort") is not None:
            get_coding_driver(coding["provider"]).validate_model(coding["model"], coding["reasoning_effort"])
    except ProviderError as error:
        raise Error(error.code, str(error), 422) from None
    return selections


def voice_selection(session, workspace, request):
    settings = Settings.model_validate(session.get(Workspace, workspace).settings)
    voice_cfg = None
    if request.voice_config is not None:
        voice_cfg = request.voice_config.model_dump(mode="json")
    elif not request.voice_id and settings.speech_defaults is not None:
        voice_cfg = settings.speech_defaults.model_dump(mode="json")
    cast = {}
    if settings.speaker_cast_defaults:
        cast.update({k: v.model_dump(mode="json") for k, v in settings.speaker_cast_defaults.items()})
    if voice_cfg and isinstance(voice_cfg.get("speaker_assignments"), dict):
        cast.update(voice_cfg["speaker_assignments"])
    if request.speaker_cast:
        cast.update({k: v.model_dump(mode="json") for k, v in request.speaker_cast.items()})
    if voice_cfg is None and not cast and not request.voice_id:
        return None
    return {
        "voice_id": request.voice_id,
        "voice_config": voice_cfg,
        "speaker_cast": cast,
    }


def quoted_model_selection(session, workspace, request, data, conf):
    selections = model_selection(session, workspace, data)
    for field, stage in (("stage1", "research"), ("stage2", "production")):
        selected = selections[field]
        entries = {entry["provider_id"]: entry for entry in PROVIDERS if entry["stage"] == stage}
        provider = selected["provider"]
        credentials = {}
        if field == "stage2" and request.stage2.execution_mode == "self_hosted":
            provider = "self_managed_openai"
        if selected.get("connection_id"):
            row = scoped(session, Connection, selected["connection_id"], workspace)
            if row.provider_id not in entries or provider not in ("auto", row.provider_id):
                raise Error("PROVIDER_MISMATCH", "The connection does not match the requested provider stage.", 422)
            provider = row.provider_id
        if conf is not None:
            from .connections import resolve

            try:
                provider, connection, credentials = resolve(
                    session, conf, workspace, selected | {"provider": provider}, stage
                )
                selected["connection_id"] = connection
            except Error as error:
                if error.code != "AUTH_REQUIRED":
                    raise
        if provider == "auto":
            provider = next(iter(entries))
        if provider not in entries:
            raise Error("UNSUPPORTED_CAPABILITY", "The selected provider is unavailable for this stage.", 422)
        model = selected.get("model") or credentials.get("model") or entries[provider]["limits"].get("default_model") or ANTHROPIC_DEFAULT_MODEL
        effort = selected.get("reasoning_effort")
        try:
            if stage == "research":
                model = research_model(provider, credentials, model, effort)
                if selected.get("service_tier") and not entries[provider]["supports"].get("service_tier"):
                    raise Error("UNSUPPORTED_MODEL_SETTING", "The selected provider does not offer this service-tier control.", 422)
            else:
                model, effort = get_coding_driver(provider).resolve_config(credentials, model, effort)
        except ProviderError as error:
            raise Error(error.code, str(error), 422) from None
        selected.update(provider=provider, model=model, reasoning_effort=effort)
    return selections


def selected_discovery_candidate(session, workspace, user, request):
    if not (selection := request.discovery_selection):
        return None
    operation = scoped(session, IntelligenceOperation, selection.operation_id, workspace)
    if operation.requested_by != user or operation.operation_type != "idea_discovery":
        raise Error("NOT_FOUND", "Discovery request not found.", 404)
    if operation.status == "completed":
        for candidate in operation.result or []:
            if candidate["topic"] == request.topic and digest(candidate) == selection.candidate_id:
                return candidate
    raise Error("DISCOVERY_SELECTION_INVALID", "Select a completed discovery result matching this topic.", 422)


def resolve_production_plan(
    session,
    workspace,
    user,
    request,
    *,
    conf=None,
    freeze_models=True,
    allow_gated_profile=False,
):
    from .production_profiles import default_targets_for_profile, long_execution_enabled

    if (
        request.production_profile is not None
        and request.production_profile.kind == "long"
        and not allow_gated_profile
        and not long_execution_enabled()
    ):
        raise Error(
            "LONG_PROGRAM_GATED",
            "Long-form program execution is gated until P3 verification is enabled. Draft preparation and quoting remain available.",
            409,
        )
    project = scoped(session, Project, request.project_id, workspace) if request.project_id else None
    draft_id = getattr(request, "draft_id", None)
    draft = scoped(session, Project, draft_id, workspace) if draft_id else None
    if draft is not None:
        if not draft.is_draft or draft.user_id != user:
            raise Error("NOT_FOUND", "That draft session was not found.", 404)
        if draft.draft_expires_at and draft.draft_expires_at <= now():
            raise Error("DRAFT_EXPIRED", "Your reference draft session expired. Upload references again.", 410)
    references = reference_observations(session, project, request.reference_asset_ids, draft=draft)
    request = apply_project_defaults(request, project)
    selected_discovery_candidate(session, workspace, user, request)
    effective = request.model_dump(mode="json", exclude={"quote_id", "quote_hash"})
    if request.discovery_selection is None:
        effective.pop("discovery_selection")
    effective["aspect_ratio"] = request.resolved_aspect_ratio()
    if freeze_models:
        selections = quoted_model_selection(session, workspace, request, effective, conf)
    else:
        selections = model_selection(session, workspace, effective)
    ws_settings = Settings.model_validate(session.get(Workspace, workspace).settings)
    rollout = ws_settings.rollout_controls
    rollout_bucket = sha256(
        f"{workspace}:{request.project_id or request.topic or 'auto'}".encode("utf-8")
    ).digest()[0] % 100
    if request.execution is not None:
        execution_cfg = request.execution.model_dump(mode="json")
    else:
        default_engine = ws_settings.default_workflow_engine
        if default_engine == "langgraph_v1" and rollout_bucket >= rollout.workflow_canary_percent:
            default_engine = "legacy"
        execution_cfg = ExecutionFeatures(
            workflow_engine=default_engine,
            creative_critic=rollout.enable_creative_critic_rollout,
            scene_parallel=rollout.enable_scene_parallel_rollout,
            agent_editor=rollout.enable_agent_editor_rollout,
            max_repair_cycles=rollout.max_repair_cycles_cap,
        ).model_dump(mode="json")
    blocked_flags = set(rollout.blocked_feature_flags)
    for flag in ("creative_critic", "scene_parallel", "agent_editor", "reference_vision", "reference_video_frames", "multi_agent_stage1"):
        if flag in blocked_flags:
            execution_cfg[flag] = False
    execution_cfg["max_repair_cycles"] = min(
        int(execution_cfg.get("max_repair_cycles", 1)),
        int(rollout.max_repair_cycles_cap),
    )
    if execution_cfg.get("workflow_engine") == "langgraph_v1" or request.agent_model_policy is not None:
        try:
            agent_policy = resolve_agent_model_policy(
                stage1_selection=selections["stage1"],
                stage2_selection=selections["stage2"],
                workspace_policy=ws_settings.agent_model_policy.model_dump(mode="json", exclude_unset=True)
                if ws_settings.agent_model_policy
                else None,
                job_policy=request.agent_model_policy.model_dump(mode="json", exclude_unset=True)
                if request.agent_model_policy
                else None,
                default_max_cost_usd=request.generation.max_cost,
            )
        except ProviderError as error:
            raise Error(error.code, str(error), 422) from None
    else:
        agent_policy = None
    skills = resolve_skills(
        request.skill_ids,
        selections["stage2"]["provider"],
        session=session,
        workspace_id=workspace,
        actor_id=user,
    )
    skills.extend(resolve_project_skills(
        session, project=project, actor_id=user,
        agent_policy=agent_policy if execution_cfg["workflow_engine"] == "langgraph_v1" else None,
        coding_provider=selections["stage2"]["provider"], explicit_skills=skills,
    ))
    required = required_skill_ids(request, references, scene_parallel=execution_cfg["scene_parallel"])
    if required:
        skills = apply_required_skills(skills, required, selections["stage2"]["provider"])
    for skill in skills:
        pin_runtime(skill)
    voice_snapshot = voice_selection(session, workspace, request)
    if request.auto_rule_id:
        rule = scoped(session, Rule, request.auto_rule_id, workspace)
        rule_settings = rule.config
    else:
        rule_settings = None
    legacy_accounts = [scoped(session, Account, target, workspace) for target in request.stage3.destination_account_ids]
    for selection, allowed in (
        (request.stage1, {"openai", "anthropic", "gemini"}),
        (request.stage2, {"openai_agents", "claude_managed", "self_managed_openai"}),
    ):
        if selection.connection_id:
            row = scoped(session, Connection, selection.connection_id, workspace)
            if row.provider_id not in allowed or selection.provider not in ("auto", row.provider_id):
                raise Error("PROVIDER_MISMATCH", "The connection does not match the requested provider stage.", 422)
    targets_input = [t.model_dump(mode="json") for t in request.targets]
    if not targets_input:
        aspect_now = request.resolved_aspect_ratio()
        if request.production_profile is not None and not request.stage3.destination_account_ids:
            targets_input = default_targets_for_profile(request.production_profile.kind, export_only=True)
        elif request.stage3.destination_account_ids:
            for acc_id in request.stage3.destination_account_ids:
                acc = scoped(session, Account, acc_id, workspace)
                if acc.platform == "instagram":
                    targets_input.append({"platform": "instagram", "surface": "reels", "account_id": acc.id})
                elif acc.platform == "youtube":
                    targets_input.append(
                        {
                            "platform": "youtube",
                            "surface": "standard" if aspect_now == "16:9" else "shorts",
                            "account_id": acc.id,
                        }
                    )
        else:
            targets_input.append(
                {
                    "platform": "youtube" if aspect_now == "16:9" else "instagram",
                    "surface": "standard" if aspect_now == "16:9" else "reels",
                    "export_only": True,
                }
            )
    applied = request.applied() | {
        "model_selection": selections,
        "execution": execution_cfg,
        "production_profile": request.production_profile.model_dump(mode="json") if request.production_profile else None,
        "storyboard_wire_version": rollout.default_storyboard_wire_version,
        "rollout": {
            "canary_percent": rollout.workflow_canary_percent,
            "wire_version": rollout.default_storyboard_wire_version,
            "blocked_feature_flags": list(rollout.blocked_feature_flags),
            "max_repair_cycles_cap": rollout.max_repair_cycles_cap,
        },
    }
    if request.production_profile and request.production_profile.kind == "long" and not allow_gated_profile:
        coder = ((agent_policy or {}).get("video_coder") or {}).get("provider")
        if coder in {None, "auto"}:
            coder = selections["stage2"]["provider"]
        if (execution_cfg.get("graph_version") != "3.0.0" or execution_cfg["workflow_engine"] != "langgraph_v1"
                or request.stage2.execution_mode != "hybrid" or coder not in {"openai_agents", "claude_managed"}):
            raise Error("UNSUPPORTED_CAPABILITY", "Long programs require a managed Graph 3 hybrid provider.", 422)
    if execution_cfg.get("required_runtime") in {"webgl_three_gsap", "manim", "remotion"}:
        coder = ((agent_policy or {}).get("video_coder") or {}).get("provider")
        if coder in {None, "auto"}:
            coder = selections["stage2"]["provider"]
        if request.stage2.execution_mode != "hybrid" or coder not in {"openai_agents", "claude_managed"}:
            raise Error("UNSUPPORTED_CAPABILITY", "This runtime requires a managed hybrid coding provider.", 422)
    if (execution_cfg.get("av_evaluator") or {}).get("authorized"):
        if execution_cfg["workflow_engine"] != "langgraph_v1" or execution_cfg["graph_version"] != "3.0.0":
            raise Error("UNSUPPORTED_CAPABILITY", "Native review requires production graph 3.", 422)
        from .connections import resolve as resolve_critic

        if conf is not None:
            resolve_critic(session, conf, workspace, execution_cfg["av_evaluator"], "research")
    if execution_cfg.get("mcp_tools") or execution_cfg.get("library_version_ids"):
        from .db import ToolDefinition
        from .production_assets.library import production_closure

        if execution_cfg["workflow_engine"] != "langgraph_v1" or execution_cfg["graph_version"] != "3.0.0":
            raise Error("UNSUPPORTED_CAPABILITY", "Workspace bindings require graph 3.0.0.", 422)
        pins = execution_cfg["mcp_tools"]
        for name, pin in pins.items():
            definition = session.scalar(select(ToolDefinition).where(
                ToolDefinition.workspace_id == workspace, ToolDefinition.name == name,
                ToolDefinition.approval_status == "approved").order_by(ToolDefinition.created_at.desc()))
            if (definition is None or definition.provider != "mcp" or definition.classification != "read"
                    or definition.schema_digest != pin):
                raise Error("TOOL_NOT_PERMITTED", "A requested MCP tool is unavailable or has changed.", 409)
        production_closure(session, workspace, execution_cfg["library_version_ids"])
        applied["cp2_policy"] = {"tools": pins}
    if (execution_cfg["workflow_engine"] == "langgraph_v1" and not execution_cfg["scene_parallel"]
            and ((agent_policy or {}).get("video_coder") or selections["stage2"]).get("provider") == "self_managed_openai"):
        import os

        if os.getenv("STUDIO_DEV_PREVIEWS") == "1":
            from .development_workspace import probe

            applied["development_workspace"] = {"version": "1.0", "image": probe(), "max_actions": 4}
    if execution_cfg.get("script_review"):
        if execution_cfg["workflow_engine"] != "langgraph_v1":
            raise Error("UNSUPPORTED_CAPABILITY", "Independent script review requires LangGraph.", 422)
        applied["script_review_version"] = "1.0"
    if execution_cfg["workflow_engine"] == "langgraph_v1" and execution_cfg["creative_critic"]:
        applied["critique_evidence_version"] = CRITIQUE_EVIDENCE_VERSION
        applied["repair_fallback_version"] = "1.0"
    if execution_cfg["workflow_engine"] == "langgraph_v1" and rollout.default_storyboard_wire_version == "2.0":
        applied["creative_direction_version"] = CREATIVE_DIRECTION_VERSION
        applied["stem_mix_version"] = "1.1"
        applied["max_screenplay_scenes"] = min(36, max(3, round(request.target_duration_seconds / 3)))
    if agent_policy is not None:
        applied["agent_model_policy"] = agent_policy
    if voice_snapshot is not None:
        applied["voice_selection"] = voice_snapshot
    if references:
        if execution_cfg["workflow_engine"] == "langgraph_v1":
            coder = (agent_policy or {}).get("video_coder") or selections["stage2"]
            if transport := source_transport(references, coder.get("provider"),
                                             workspace_files=execution_cfg.get("graph_version") == "3.0.0"):
                applied["source_transport"] = transport
        applied["reference_observations"] = references
    if skills:
        applied["skills_manifest"] = {"schema_version": "1.0.0", "state": "resolved", "skills": skills}
    target_snapshots = []
    for item in targets_input:
        profile = resolve_profile(session, platform=item["platform"], surface=item["surface"], profile_id=item.get("profile_id"))
        validate_duration_for_profile(request.target_duration_seconds, profile)
        account_snapshot = None
        if account_id := item.get("account_id"):
            account = scoped(session, Account, account_id, workspace)
            if account.platform != profile.platform or not profile.account_requirements.get("publish_adapter_available"):
                raise Error("PUBLISH_ACCOUNT_INVALID", "Selected publishing account does not match target capabilities.", 422)
            account_snapshot = {"id": account.id, "remote_account_id": account.remote_account_id, "status": account.status}
        target_snapshots.append(item | {"profile_hash": profile.profile_hash, "account": account_snapshot})
    plan = {
        "schema_version": PRODUCTION_PLAN_VERSION,
        "workspace_id": workspace,
        "project_id": request.project_id,
        "user_id": user,
        "request": effective,
        "targets": target_snapshots,
        "legacy_accounts": [
            {"id": account.id, "platform": account.platform, "remote_account_id": account.remote_account_id,
             "status": account.status} for account in legacy_accounts
        ],
        "execution": execution_cfg,
        "applied": {
            k: v for k, v in applied.items() if k != "skills_manifest"
        } | {"skills": [{k: v for k, v in skill.items() if k != "guidance"} for skill in skills]},
        "autopilot_rule": rule_settings,
        "project_budget_cents": project.settings.get("budget_cents") if project else None,
        "ceiling_micro_usd": usd_to_micro(request.generation.max_cost),
    }
    return request, project, targets_input, applied, plan


def enqueue(session, workspace, user, request, key, *, conf=None):
    lock_workspace(session, workspace)
    data = request.model_dump(mode="json")
    if request.project_id is None:
        data.pop("project_id")
    if request.discovery_selection is None:
        data.pop("discovery_selection")
    if getattr(request, "draft_id", None) is None:
        data.pop("draft_id", None)
    if getattr(request, "title", None) is None:
        data.pop("title", None)
    if getattr(request, "production_profile", None) is None:
        data.pop("production_profile", None)
    if not request.reference_asset_ids:
        data.pop("reference_asset_ids")
    if not request.reference_vision:
        data.pop("reference_vision")
    if not request.skill_ids:
        data.pop("skill_ids")
    if not request.targets:
        data.pop("targets", None)
    if request.target_duration_seconds is None:
        data.pop("target_duration_seconds", None)
    if request.quote_id is None:
        data.pop("quote_id", None)
    if request.quote_hash is None:
        data.pop("quote_hash", None)
    if request.voice_config is None:
        data.pop("voice_config", None)
    if request.speaker_cast is None:
        data.pop("speaker_cast", None)
    if not request.generation.review_creative_plan:
        data["generation"].pop("review_creative_plan")
    if request.execution is None:
        data.pop("execution", None)
    elif not request.execution.reference_video_frames:
        data["execution"].pop("reference_video_frames", None)
    if request.agent_model_policy is None:
        data.pop("agent_model_policy", None)
    if data["stage2"].get("reasoning_effort") is None:
        data["stage2"].pop("reasoning_effort", None)
    project_defaults = {"brief", "audience", "language", "style_id", "voice_config", "speaker_cast"}
    legacy_fingerprint = digest(
        {"request": data, "explicit": sorted(request.model_fields_set & project_defaults)}
        if request.project_id else data
    )
    fingerprint = digest({
        "request": data,
        "project_overrides": sorted(request.model_fields_set & project_defaults) if request.project_id else [],
        "effective_aspect_ratio": request.resolved_aspect_ratio(),
    })
    past = session.scalar(select(Job).where(Job.workspace_id == workspace, Job.idempotency_key == key))
    if past:
        expected = fingerprint if past.applied.get("production_plan") else legacy_fingerprint
        if past.request_hash != expected or past.user_id != user:
            raise Error("IDEMPOTENCY_CONFLICT", "This request key has already been used.")
        return past
    spending.require_remote()
    if bool(request.quote_id) != bool(request.quote_hash):
        raise Error("QUOTE_STALE", "Supply the ID and hash of the approved production quote.", 409)
    quote = require_current_quote(session, workspace_id=workspace, actor_id=user, quote_id=request.quote_id) if request.quote_id else None
    if quote is not None and not compare_digest(quote.quote_hash, request.quote_hash):
        raise Error("QUOTE_STALE", "The quote hash changed. Calculate a fresh quote.", 409)
    request, project, targets_input, applied, plan = resolve_production_plan(
        session, workspace, user, request, conf=conf, freeze_models=quote is not None,
    )
    if quote is not None:
        if quote.project_id != request.project_id or not compare_digest(quote.request_hash, digest(plan)):
            raise Error("QUOTE_PLAN_MISMATCH", "Production settings changed. Calculate and approve a fresh quote.", 409)
        if quote.ceiling_micro_usd != plan["ceiling_micro_usd"]:
            raise Error("QUOTE_AMOUNT_MISMATCH", "The spending ceiling differs from the quote authorization.", 409)
        applied["quote"] = {
            "quote_id": quote.id,
            "quote_hash": quote.quote_hash,
            "expected_micro_usd": quote.expected_micro_usd,
            "conservative_micro_usd": quote.conservative_micro_usd,
            "ceiling_micro_usd": quote.ceiling_micro_usd,
        }
    applied["production_plan"] = plan
    discovery = selected_discovery_candidate(session, workspace, user, request)
    from .agents.specialists.director import resolve_genre_routing

    genre_routing = resolve_genre_routing(
        request.genre, request.style_id, duration_seconds=float(request.target_duration_seconds or 30),
    )
    applied["genre_routing"] = genre_routing
    has_campaign_brief = (
        bool((applied.get("production_profile") or {}).get("editorial_revision"))
        and not (applied.get("production_profile") or {}).get("cleared_asset_hashes")
        and any(marker in (request.brief or "") for marker in ("Supplied voice-over:", "Opening:", "Timed outline:", "Main point:"))
    )
    if (
        applied.get("execution", {}).get("workflow_engine") == "langgraph_v1"
        and request.entry_mode == "manual" and request.topic
        and genre_routing["evidence_policy"] == "fiction"
    ):
        applied["evidence_policy"] = "fiction"
    elif (
        applied.get("execution", {}).get("workflow_engine") == "langgraph_v1"
        and request.entry_mode == "manual" and request.topic
        and has_campaign_brief
    ):
        applied["evidence_policy"] = "supplied_script"
    data.update(request.model_dump(mode="json", include=project_defaults | {"voice_config", "speaker_cast"}, exclude_none=True))
    data["aspect_ratio"] = plan["request"]["aspect_ratio"]
    draft_id = getattr(request, "draft_id", None)
    if draft_id:
        draft_row = scoped(session, Project, draft_id, workspace)
        project, resolved_asset_ids = promote_or_attach_draft(
            session, workspace=workspace, user=user, request=request, project=project, draft=draft_row,
        )
        if resolved_asset_ids:
            data["reference_asset_ids"] = resolved_asset_ids
    elif project is None:
        project = standalone_project(workspace, user, request)
        session.add(project)
        session.flush()
    else:
        project.updated_at = now()
    display_title, display_title_manual = derive_display_title(
        explicit_title=getattr(request, "title", None),
        topic=request.topic,
        brief=request.brief,
    )
    job_id = uid()
    row = Job(
        id=job_id,
        workspace_id=workspace,
        project_id=project.id,
        user_id=user,
        idempotency_key=key,
        request_hash=fingerprint,
        topic=request.topic,
        display_title=display_title,
        display_title_manual=display_title_manual,
        status="queued",
        config=data,
        applied=applied,
        research={"discovery": discovery} if discovery else None,
        priority=request.generation.priority,
        reserved=request.generation.max_cost,
    )
    session.add(row)
    session.flush()
    if request.production_profile and request.production_profile.editorial_revision:
        from .campaigns import pin_job_to_idea_revision

        pin_job_to_idea_revision(session, workspace, row.id, request.production_profile.editorial_revision, conf=conf)
    for vid in applied["execution"].get("library_version_ids", []):
        from .production_assets.library import bind

        bind(session, workspace_id=workspace, job_id=row.id, version_id=vid, purpose="production", destination=f"assets/{vid}")
    authorize_budget_reservation(
        session,
        workspace_id=workspace,
        project_id=project.id,
        job_id=row.id,
        quote_id=quote.id if quote else None,
        amount_micro_usd=usd_to_micro(request.generation.max_cost),
        idempotency_key=f"job:{key}",
        actor_id=user,
        exclude_job_id=row.id,
    )
    duration_seconds = float(request.target_duration_seconds or 42.0)
    resolved_targets, output_plan = materialize_job_targets_and_plan(
        session,
        workspace_id=workspace,
        job_id=row.id,
        targets_input=targets_input,
        primary_render=applied["render"],
        duration_seconds=duration_seconds,
        source_contract_hash=digest(plan),
    )
    row.applied = row.applied | {
        "output_plan_id": output_plan.id,
        "output_plan_digest": output_plan.immutable_digest,
        "targets_summary": output_plan.plan_json.get("targets", []),
    }
    job_event(session, row, "Request accepted by the durable queue.", actor_id=user, entry_mode=request.entry_mode)
    audit(session, workspace, user, "video.requested", row.id)
    return row


def review_creative_plan(session, job, actor, body):
    plan = job.applied.get("creative_plan")
    if not plan or plan["id"] != body.plan_id or not compare_digest(plan["sha256"], body.plan_sha256):
        raise Error("CREATIVE_PLAN_STALE", "The production plan changed. Review the current plan.")
    if job.status != PLAN_REVIEW:
        submitted = None if body.reference_assignments is None else [item.model_dump() for item in body.reference_assignments]
        if (
            plan.get("decision") == body.decision and plan.get("feedback", "") == body.feedback
            and (submitted is None or plan.get("reference_assignments", []) == submitted)
        ):
            return job
        raise Error("CREATIVE_PLAN_STALE", "This plan is no longer awaiting your decision.")
    if body.decision == "regenerate" and plan["number"] >= job.config["generation"]["max_iterations"]:
        raise Error("CREATIVE_PLAN_LIMIT", "The configured limit for production plans has been reached.")
    decided = plan | {"decision": body.decision, "feedback": body.feedback}
    if body.reference_assignments is not None:
        if body.decision != "regenerate":
            raise Error("REFERENCE_REQUIRES_REGENERATION", "Regenerate the plan to change its scene references.", 422)
        scene_ids = {scene["id"] for scene in job.spec["scenes"]}
        asset_ids = {item["asset_id"] for item in job.applied.get("reference_observations", [])}
        seen = set()
        for assignment in body.reference_assignments:
            references = set(assignment.asset_ids)
            if (
                assignment.scene_id not in scene_ids or assignment.scene_id in seen
                or not references <= asset_ids or len(references) != len(assignment.asset_ids)
            ):
                raise Error("INVALID_SCENE_REFERENCE", "Use unique scenes and references selected for this job.", 422)
            seen.add(assignment.scene_id)
        decided["reference_assignments"] = [item.model_dump() for item in body.reference_assignments]
    job.applied = job.applied | {"creative_plan": decided}
    if body.decision == "approve":
        transition(session, job, "generating", "Production plan approved.", actor_id=actor.id, plan_id=plan["id"])
    else:
        transition(session, job, "scripting", "Production plan regeneration requested.", actor_id=actor.id, plan_id=plan["id"])
    audit(session, job.workspace_id, actor.id, f"plan.{body.decision}", job.id, plan_id=plan["id"])
    return job


def video_asset(session, config, version):
    item = session.scalar(select(Artifact).where(Artifact.version_id == version.id, Artifact.kind == "video"))
    if item is None or item.sha256 != version.sha256:
        raise Error("APPROVAL_STALE", "The approved version has no matching video.")
    path = artifact_path(config, item.storage_key)
    if not path.is_file() or not compare_digest(file_hash(path), version.sha256):
        raise Error("APPROVAL_STALE", "Stored bytes no longer match the immutable version.")
    return path


def revoke_reviews(session, job):
    publications = list(session.scalars(select(Publication).where(Publication.job_id == job.id)
                                       .order_by(Publication.id).with_for_update()))
    if any(item.status in SENDING or (item.status == "failed" and item.encrypted_upload) for item in publications):
        raise Error("RELEASE_IN_PROGRESS", "Reconcile the active destination before changing this version.")
    for item in session.scalars(
        select(Review).where(Review.job_id == job.id, Review.decision == "approve", Review.revoked_at.is_(None))
    ):
        item.revoked_at = now()
    for item in publications:
        if item.status in {"scheduled", "queued", "failed"}:
            item.status, item.error = "canceled", "The corresponding approval was revoked."
            if item.outbox_message_id and (outbox := session.get(OutboxMessage, item.outbox_message_id)):
                outbox.status, outbox.updated_at = "canceled", now()


def valid_reviews(session, job, version, binding=None):
    query = select(Review).where(
        Review.job_id == job.id,
        Review.workspace_id == job.workspace_id,
        Review.version_id == version.id,
        Review.asset_hash == version.sha256,
        Review.decision == "approve",
        Review.revoked_at.is_(None),
    )
    if binding:
        query = query.where(Review.metadata_hash == binding)
    return [
        item
        for item in session.scalars(query.order_by(Review.created_at.desc()))
        if item.release and digest(item.release) == item.metadata_hash
    ]


def decide(session, config, job, actor, body, key):
    lock_workspace(session, job.workspace_id)
    if body.decision == "approve":
        from .release_reservations import reject_campaign_legacy_release

        reject_campaign_legacy_release(session, job)
    payload = body.model_dump(mode="json")
    if body.additional_budget_usd is None:
        payload.pop("additional_budget_usd")
    fingerprint = digest(payload)
    past = session.scalar(select(Review).where(Review.job_id == job.id, Review.idempotency_key == key))
    if past:
        if past.request_hash != fingerprint or past.reviewer_id != actor.id:
            raise Error("IDEMPOTENCY_CONFLICT", "This review key belongs to another decision.")
        return past
    version = session.get(Version, job.active_version_id) if job.active_version_id else None
    if (
        version is None
        or version.id != body.asset_version_id
        or not compare_digest(version.sha256, body.artifact_sha256)
    ):
        raise Error("APPROVAL_STALE", "Review the current immutable video version.")
    if job.status not in ("awaiting_review", "approved") and not (
        job.status == "rejected" and body.decision == "revision"
    ):
        raise Error("REVIEW_NOT_READY", "The job has no version available for this review decision.")
    release, binding = None, None
    if body.decision == "approve":
        if not (body.confirm_publish_policy and body.metadata):
            raise Error("APPROVAL_REQUIRED", "Confirm the release policy and exact metadata.", 422)
        if not version.qa.get("passed"):
            raise Error("QA_FAILED", "This version has no passing media QA.")
        video_asset(session, config, version)
        release = body.metadata.binding()
        binding = digest(release)
        if body.metadata_sha256 and not compare_digest(body.metadata_sha256, binding):
            raise Error("APPROVAL_STALE", "The metadata digest does not match the release.")
        for target in body.metadata.account_ids:
            if scoped(session, Account, target, job.workspace_id).status != "ready":
                raise Error("PUBLISH_ACCOUNT_INVALID", "A selected publication account needs reconnection.")
        if body.metadata.account_ids and version.qa.get("publication_blockers"):
            raise Error("POLICY_BLOCKED", "The current video has unresolved source or rights checks.")
        if any(item.metadata_hash != binding for item in valid_reviews(session, job, version)):
            revoke_reviews(session, job)
            if job.status == "approved":
                transition(session, job, "awaiting_review", "Release metadata changed. Prior approval revoked.")
    else:
        if not body.comments:
            raise Error("REVIEW_REASON_REQUIRED", "Add feedback to reject or revise this version.", 422)
        revoke_reviews(session, job)
        if body.decision == "revision":
            if set(body.scene_ids) - {s["id"] for s in version.spec["scenes"]}:
                raise Error("SCENE_NOT_FOUND", "Choose scenes from the current version.", 422)
            if job.applied.get("quote") and body.additional_budget_usd is None:
                raise Error("REVISION_BUDGET_REQUIRED", "Authorize an additional spending amount for this revision.", 422)
            cost = body.additional_budget_usd or job.config["generation"]["max_cost"]
            try:
                authorize_job_budget_change(session, job, actor_id=actor.id, reason="revision",
                                            additional_micro=usd_to_micro(cost))
            except Error as error:
                if error.code != "PROJECT_BUDGET_EXCEEDED":
                    raise
                raise Error(error.code, str(error), 409) from None
            from .cuts import flag_descendants_for_review

            flag_descendants_for_review(session, job.workspace_id, version.id)
            job.revision = {"version_id": version.id, "scene_ids": body.scene_ids, "comments": body.comments}
            job.remote_id = job.attempt_ref = job.stage2_connection = job.stage2_connection_hash = None
            job.dispatch_attempted = False
    scorecard_payload = (
        body.creative_scorecard.model_dump(mode="json") | {"average_score": body.creative_scorecard.average_score()}
        if body.creative_scorecard
        else None
    )
    item = Review(
        job_id=job.id,
        workspace_id=job.workspace_id,
        version_id=version.id,
        reviewer_id=actor.id,
        decision=body.decision,
        asset_hash=version.sha256,
        metadata_hash=binding,
        release=release,
        creative_scorecard=scorecard_payload,
        comments=body.comments,
        idempotency_key=key,
        request_hash=fingerprint,
    )
    session.add(item)
    session.flush()
    if body.decision == "approve":
        dual = session.get(Workspace, job.workspace_id).settings.get("dual_approval")
        approved = {review.reviewer_id for review in valid_reviews(session, job, version, binding)}
        if len(approved) >= (2 if dual else 1) and job.status != "approved":
            transition(session, job, "approved", "Required reviewers approved this exact version.", review_id=item.id)
        else:
            job_event(session, job, "An authorized reviewer signed this version.", review_id=item.id)
    else:
        transition(
            session,
            job,
            "revision_requested" if body.decision == "revision" else "rejected",
            "Review feedback saved. Prior approval revoked.",
            review_id=item.id,
        )
    audit(session, job.workspace_id, actor.id, f"review.{body.decision}", version.id, review_id=item.id)
    return item


def guard_program_destination(job, platform, duration_ms=0):
    if platform != "instagram":
        return
    cfg = job.config or {}
    if ((cfg.get("production_profile") or {}).get("kind") == "long"
            or float(cfg.get("target_duration_seconds") or 0) >= 300
            or (duration_ms or 0) >= 300_000):
        raise Error("POLICY_BLOCKED", "Create a separately reviewed cut for Instagram.", 403)


def authorize_release(session, config, job, account, scheduled_at, publication=None):
    guard_program_destination(job, account.platform)
    from .release_reservations import reject_campaign_legacy_release

    if not publication or not publication.delivery_variant_id:
        reject_campaign_legacy_release(session, job)
    settings = session.get(Workspace, job.workspace_id).settings
    if settings.get("paused"):
        raise Error("STUDIO_PAUSED", "Publication is paused by the workspace administrator.")
    if publication is not None and getattr(publication, "delivery_variant_id", None):
        from .db import DeliveryApproval, DeliveryVariant

        variant = session.get(DeliveryVariant, publication.delivery_variant_id)
        if (
            variant is None
            or variant.workspace_id != job.workspace_id
            or variant.job_id != job.id
            or variant.account_id != account.id
        ):
            raise Error("APPROVAL_STALE", "Deliverable target mismatch.", 403)
        if not (variant.qa_json or {}).get("passed") or (variant.qa_json or {}).get("publication_blockers"):
            raise Error("POLICY_BLOCKED", "The deliverable did not pass platform QA and rights policy.", 403)
        if account.workspace_id != job.workspace_id or account.status != "ready" or account.platform not in {"youtube", "instagram"}:
            raise Error("PUBLISH_ACCOUNT_INVALID", "This destination is disconnected or unsupported.")
        from .demo_evidence import check_variant_recording

        guard_program_destination(job, account.platform, variant.duration_ms)
        check_variant_recording(session, config, variant)
        schedule_hash = digest({"scheduled_at": scheduled_at})
        matching_var = [
            a
            for a in session.scalars(
                select(DeliveryApproval).where(
                    DeliveryApproval.variant_id == variant.id,
                    DeliveryApproval.asset_hash == variant.media_sha256,
                    DeliveryApproval.metadata_hash == variant.metadata_sha256,
                    DeliveryApproval.schedule_hash == schedule_hash,
                    DeliveryApproval.decision == "approve",
                    DeliveryApproval.revoked_at.is_(None),
                )
            )
            if a.account_id == account.id
        ]
        if len({a.reviewer_id for a in matching_var}) < (2 if settings.get("dual_approval") else 1):
            raise Error("APPROVAL_STALE", "The deliverable, account, metadata, and schedule need matching approval.", 403)
        if publication.asset_hash != variant.media_sha256 or publication.version_id != variant.source_version_id:
            raise Error("APPROVAL_STALE", "The queued publication's deliverable hash is no longer valid.", 403)
        path = artifact_path(config, variant.storage_key)
        if not path.is_file() or not compare_digest(file_hash(path), variant.media_sha256):
            raise Error("APPROVAL_STALE", "Stored deliverable bytes no longer match the approved hash.", 409)
        version = session.get(Version, variant.source_version_id)
        review = session.get(Review, publication.review_id)
        if review is None or review.revoked_at is not None or review.asset_hash != publication.asset_hash:
            raise Error("APPROVAL_STALE", "The queued release approval is no longer valid.", 403)
        from .release_reservations import guard_variant

        guard_variant(session, variant, account.id, variant.metadata_json, review.reviewer_id, "dispatch")
        verify_release(publication, account=account, review=review, variant=variant)
        return version, review, path

    if job.status != "approved" or not job.active_version_id:
        raise Error("APPROVAL_REQUIRED", "An authorized review of the current version is required.", 403)
    version = session.get(Version, job.active_version_id)
    if version is None or version.qa.get("publication_blockers") or not version.qa.get("passed"):
        raise Error("POLICY_BLOCKED", "The current version did not pass publication policy.")
    if account.workspace_id != job.workspace_id or account.status != "ready" or account.platform not in {"youtube", "instagram"}:
        raise Error("PUBLISH_ACCOUNT_INVALID", "This destination is disconnected or unsupported.")
    candidates = valid_reviews(session, job, version, publication.metadata_hash if publication else None)
    matching = [
        item
        for item in candidates
        if account.id in item.release.get("account_ids", []) and item.release.get("scheduled_at") == scheduled_at
    ]
    if len({r.reviewer_id for r in matching}) < (2 if settings.get("dual_approval") else 1):
        raise Error("APPROVAL_STALE", "The version, account and publication time need matching approval.", 403)
    if publication and (
        publication.asset_hash != version.sha256
        or publication.version_id != version.id
        or not any(item.id == publication.review_id for item in matching)
    ):
        raise Error("APPROVAL_STALE", "The queued publication's approval is no longer valid.", 403)
    approval = next(item for item in matching if item.id == publication.review_id) if publication else matching[0]
    if publication:
        verify_release(publication, account=account, review=approval)
    return version, approval, video_asset(session, config, version)


def enqueue_publication(session, config, actor, body, key):
    spending.require_remote()
    lock_workspace(session, actor.workspace_id)
    fingerprint = digest(body.model_dump(mode="json"))
    existing = session.scalar(
        select(Publication).where(Publication.workspace_id == actor.workspace_id, Publication.idempotency_key == key)
    )
    if existing:
        if existing.request_hash != fingerprint or existing.user_id != actor.id:
            raise Error("IDEMPOTENCY_CONFLICT", "This request key belongs to another publication.")
        return existing
    job = scoped(session, Job, body.job_id, actor.workspace_id)
    account = scoped(session, Account, body.account_id, actor.workspace_id)
    scheduled = body.model_dump(mode="json")["scheduled_at"]
    version, approval, _ = authorize_release(session, config, job, account, scheduled)
    prior = session.scalar(
        select(Publication).where(
            Publication.workspace_id == actor.workspace_id,
            Publication.account_id == account.id,
            Publication.asset_hash == version.sha256,
        )
    )
    if prior and (prior.status != "canceled" or prior.encrypted_upload or prior.remote_post_id):
        raise Error("DUPLICATE_RELEASE", "A release record already exists for these exact bytes and destination.")
    row = prior or Publication(
        workspace_id=job.workspace_id, job_id=job.id, account_id=account.id, asset_hash=version.sha256
    )
    row.version_id, row.review_id, row.metadata_hash = version.id, approval.id, approval.metadata_hash
    row.user_id, row.idempotency_key, row.request_hash = actor.id, key, fingerprint
    row.status, row.scheduled_at, row.error = ("scheduled" if scheduled else "queued"), scheduled, None
    row.next_at = body.scheduled_at.isoformat() if body.scheduled_at else now()
    row.release_snapshot = freeze_release(row, account=account, review=approval)
    session.add(row)
    session.flush()
    audit(session, job.workspace_id, actor.id, "publication.requested", row.id, account_id=account.id)
    return row
