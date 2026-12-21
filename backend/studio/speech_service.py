"""Application services for speech discovery, auditions, custom voices, cost accounting, and targeted regeneration."""

from __future__ import annotations

import hashlib
import json
from collections import OrderedDict
from pathlib import Path
from shutil import copyfile
from threading import Lock
from typing import Any

from sqlalchemy import select

from .contracts import Error, Settings, canonical, digest
from .db import (
    Artifact,
    BudgetReservation,
    CustomVoice,
    Job,
    Publication,
    StageArtifact,
    Usage,
    Version,
    Workspace,
    db,
    lock_row,
    now,
    uid,
)
from .finance import (
    authorize_job_budget_change,
    production_headroom_usd,
    record_or_reconcile_billable_event,
    release_unused_reservation,
    usd_to_micro,
    workspace_budget_exposure,
)
from .media.tts_broker import synthesize_narration_stems
from .providers.http import ProviderError
from .providers.speech import OPENAI_NARRATION_ORIGINS
from .providers.speech_base import VoiceConfiguration, normalize_language_code
from .providers.speech_pricing import estimate_speech_cost
from .providers.speech_registry import (
    get_speech_adapter,
    resolve_speech_credentials,
    safe_speech_error_status,
)
from .storage import artifact_path, file_hash, store_file
from .workflow import ACTIVE, SENDING, audit, job_event, revoke_reviews, scoped, transition

_AUDITION_CACHE_LOCK = Lock()
_AUDITION_CACHE: OrderedDict[str, dict[str, Any]] = OrderedDict()
_MAX_AUDITION_CACHE = 48


def _cache_key(
    workspace_id: str,
    provider_id: str,
    model_id: str | None,
    voice_id: str,
    language: str,
    config: VoiceConfiguration | None,
    text: str,
) -> str:
    payload = {
        "workspace_id": workspace_id,
        "provider_id": provider_id,
        "model_id": model_id or "",
        "voice_id": voice_id,
        "language": normalize_language_code(language).lower(),
        "config": config.model_dump(mode="json") if config else None,
        "text": text.strip(),
    }
    return digest(payload)


def validate_custom_voice_access(
    session,
    workspace_id: str,
    project_id: str | None,
    provider_id: str,
    voice_id: str,
) -> None:
    """Block usage of revoked, deleted, or cross-project-restricted custom voices (never replace silently)."""
    rows = session.scalars(
        select(CustomVoice).where(
            CustomVoice.workspace_id == workspace_id,
            CustomVoice.provider_id == provider_id,
            CustomVoice.provider_voice_id == voice_id,
        )
    ).all()
    if not rows:
        return
    # Prefer any active ready row if multiple exist, otherwise fail explicitly with the latest status.
    ready_row = next((r for r in rows if r.status == "ready" and r.revoked_at is None), None)
    if ready_row is not None:
        if ready_row.consent_status == "revoked":
            raise Error(
                "CUSTOM_VOICE_REVOKED",
                f"Custom voice '{ready_row.name}' consent was revoked. Select a replacement voice.",
                422,
            )
        if ready_row.kind == "voice_clone" and ready_row.consent_status != "verified":
            raise Error(
                "CONSENT_REQUIRED",
                f"Custom voice '{ready_row.name}' lacks verified consent.",
                422,
            )
        allowed_projects = ready_row.allowed_project_ids or []
        if allowed_projects and project_id not in allowed_projects:
            raise Error(
                "CUSTOM_VOICE_RESTRICTED",
                f"Custom voice '{ready_row.name}' is restricted to specific projects.",
                403,
            )
        return
    latest = sorted(rows, key=lambda r: r.updated_at, reverse=True)[0]
    raise Error(
        "CUSTOM_VOICE_UNAVAILABLE",
        f"Custom voice '{latest.name}' is {latest.status}. Choose an authorized replacement voice rather than substituting automatically.",
        422,
    )


def checkpoint_narration_inventory(
    conf,
    session,
    job: Job,
    stems_root: Path,
    inventory: dict[str, Any],
    *,
    attempt_ref: str | None = None,
    checkpointed_speech: bool = False,
    usage_scene_ids: set[str] | None = None,
) -> list[str]:
    """Store immutable StageArtifact WAV files and record narration Usage entries."""
    target_ref = attempt_ref or job.attempt_ref or uid()
    assets = inventory.get("assets") or []
    if not assets:
        return []
    if session.scalar(
        select(StageArtifact.id)
        .where(StageArtifact.job_id == job.id, StageArtifact.attempt_ref == target_ref)
        .limit(1)
    ):
        return []

    created_ids: list[str] = []
    grouped_usage: dict[tuple[str, str | None, str], dict[str, Any]] = {}

    for asset in assets:
        source = (stems_root / asset["path"]).resolve()
        if not source.is_relative_to(stems_root.resolve()) or source.suffix.lower() != ".wav":
            raise Error("ARTIFACT_INVALID", "The narration checkpoint has an invalid WAV path.")
        identifier = uid()
        digest_value, size = store_file(conf, f"{job.workspace_id}/{identifier}", source)
        if digest_value != asset["sha256"] or size != asset["bytes"]:
            raise Error("ARTIFACT_INVALID", "The narration file no longer matches its checkpoint.")

        details = {
            "origin": asset.get("origin"),
            "license": asset.get("license"),
            "voice_config_snapshot": asset.get("voice_config_snapshot"),
            "speaker_cast_snapshot": asset.get("speaker_cast_snapshot"),
            "word_timings": asset.get("word_timings"),
            "timing_source": asset.get("timing_source"),
            "usage": asset.get("usage"),
            "cost_usd": asset.get("cost_usd"),
            "cost_basis": asset.get("cost_basis"),
            "attempt": asset.get("attempt", 1),
            "generation_status": asset.get("generation_status", "completed"),
            "audio_qa": asset.get("audio_qa"),
        }
        session.add(
            StageArtifact(
                id=identifier,
                job_id=job.id,
                attempt_ref=target_ref,
                scene_id=asset["scene_id"],
                sha256=digest_value,
                size=size,
                provider_id=asset.get("provider_id"),
                model_id=asset.get("model_id"),
                voice_id=asset.get("voice_id") or asset.get("voice"),
                speaker_id=asset.get("speaker_id"),
                duration_seconds=asset.get("duration_seconds"),
                sample_rate=asset.get("sample_rate"),
                channels=asset.get("channels"),
                codec=asset.get("codec"),
                details=details,
            )
        )
        created_ids.append(identifier)

        # Group usage per (provider, model, basis)
        if usage_scene_ids is not None and asset["scene_id"] not in usage_scene_ids:
            continue
        prov = asset.get("provider_id")
        mod = asset.get("model_id")
        if not prov and asset.get("origin") in OPENAI_NARRATION_ORIGINS:
            prov = "openai"
            mod = OPENAI_NARRATION_ORIGINS[asset["origin"]]
        if prov and prov != "local_system" and (not checkpointed_speech or prov == "self_hosted_kokoro"):
            basis = asset.get("cost_basis") or "unavailable"
            key = (prov, mod, basis)
            bucket = grouped_usage.setdefault(
                key,
                {
                    "clips": 0,
                    "seconds": 0.0,
                    "characters": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "amount": 0.0,
                    "has_amount": False,
                    "pricing_source": None,
                    "scene_ids": [],
                },
            )
            bucket["clips"] += 1
            bucket["seconds"] = round(bucket["seconds"] + float(asset.get("duration_seconds") or 0.0), 4)
            asset_usage = asset.get("usage") or {}
            bucket["characters"] += int(asset_usage.get("characters") or 0)
            if isinstance(asset_usage.get("input_tokens"), int):
                bucket["input_tokens"] += asset_usage["input_tokens"]
            if isinstance(asset_usage.get("output_tokens"), int):
                bucket["output_tokens"] += asset_usage["output_tokens"]
            if asset.get("cost_usd") is not None:
                bucket["amount"] += float(asset["cost_usd"])
                bucket["has_amount"] = True
            if asset_usage.get("pricing_source"):
                bucket["pricing_source"] = asset_usage["pricing_source"]
            bucket["scene_ids"].append(asset["scene_id"])

    if created_ids:
        job_event(
            session,
            job,
            "Narration is available to play.",
            notification_kind="narration_ready",
            artifact_id=created_ids[0],
        )

    for (prov, mod, basis), bucket in grouped_usage.items():
        metrics: dict[str, Any] = {
            "project_id": job.project_id,
            "attempt_ref": target_ref,
            "attempt_number": job.attempt,
            "outcome": "completed",
            "clips": bucket["clips"],
            "preview_seconds": round(bucket["seconds"], 2),
            "audio_seconds": round(bucket["seconds"], 2),
            "characters": bucket["characters"],
            "scene_ids": bucket["scene_ids"],
            "source": "speech_synthesis",
        }
        if bucket["input_tokens"]:
            metrics["input_tokens"] = bucket["input_tokens"]
        if bucket["output_tokens"]:
            metrics["output_tokens"] = bucket["output_tokens"]
        if bucket["pricing_source"]:
            metrics["pricing_source"] = bucket["pricing_source"]
        session.add(
            Usage(
                workspace_id=job.workspace_id,
                job_id=job.id,
                stage="narration",
                provider="openai" if prov == "openai_realtime" else prov,
                model=mod,
                amount=round(bucket["amount"], 6) if bucket["has_amount"] else None,
                basis=basis if bucket["has_amount"] else "unavailable",
                metrics=metrics,
            )
        )
    return created_ids


def run_speech_audition(
    conf,
    actor,
    *,
    provider_id: str,
    model_id: str | None,
    voice_id: str,
    language: str,
    voice_config: VoiceConfiguration | None,
    text: str,
    confirm_paid_preview: bool,
) -> dict[str, Any]:
    """Generate or fetch a real provider/model/voice audition with explicit paid-preview gating & caching."""
    cache_id = _cache_key(actor.workspace_id, provider_id, model_id, voice_id, language, voice_config, text)
    with _AUDITION_CACHE_LOCK:
        cached = _AUDITION_CACHE.get(cache_id)
        if cached is not None:
            _AUDITION_CACHE.move_to_end(cache_id)
            return cached | {"cached": True}

    if provider_id != "local_system":
        from .spending import require_remote

        require_remote()
    with db(conf) as session:
        adapter = get_speech_adapter(provider_id)
        _, _, creds, _ = resolve_speech_credentials(session, conf, actor.workspace_id, provider_id)
        validate_custom_voice_access(session, actor.workspace_id, None, provider_id, voice_id)
        settings = Settings.model_validate(session.get(Workspace, actor.workspace_id).settings)
        exposure_micro = workspace_budget_exposure(session, actor.workspace_id)

    effective_cfg = voice_config or VoiceConfiguration(
        provider_id=provider_id,
        model_id=model_id,
        voice_id=voice_id,
        language=language,
    )
    estimate = estimate_speech_cost(provider_id, model_id, text=text, is_preview=True)
    if estimate.get("estimated_usd") and (
        exposure_micro + usd_to_micro(float(estimate["estimated_usd"]))
    ) > usd_to_micro(settings.max_daily_spend):
        raise Error("QUOTA_EXCEEDED", "This paid voice preview would exceed the workspace daily spend limit.", 402)

    try:
        result = adapter.generate_audition(
            voice_id,
            model_id,
            effective_cfg,
            creds,
            text,
            confirm_paid_preview=confirm_paid_preview,
        )
    except ProviderError as err:
        raise Error(err.code, str(err), safe_speech_error_status(err), err.retriable) from None

    if result.is_paid:
        with db(conf, write=True) as session:
            # Record preview spend under workspace audit & usage when tied to a synthetic preview or workspace.
            audit(
                session,
                actor.workspace_id,
                actor.id,
                "speech.audition_paid",
                f"{provider_id}:{voice_id}",
                model_id=result.model_id,
                estimated_cost_usd=result.estimated_cost_usd,
                cost_basis=result.cost_basis,
                duration_seconds=result.duration_seconds,
            )
            record_or_reconcile_billable_event(
                session,
                workspace_id=actor.workspace_id,
                project_id=None,
                job_id=None,
                operation_id=None,
                target_id=None,
                provider="openai" if provider_id == "openai_realtime" else provider_id,
                model=result.model_id,
                stage="speech_audition",
                event_key=f"audition:{cache_id}:{result.request_id or uid()}",
                provider_request_id=result.request_id,
                usage_metrics={"characters": len(text), "duration_seconds": result.duration_seconds},
                cost_micro_usd=usd_to_micro(result.estimated_cost_usd) if result.estimated_cost_usd is not None else None,
                cost_basis="observed_estimate" if result.estimated_cost_usd is not None else "unavailable",
                allocation_scope="shared",
                state="completed",
            )

    payload = {
        "audio_bytes": result.audio_bytes,
        "mime": result.mime,
        "duration_seconds": result.duration_seconds,
        "sample_rate": result.sample_rate,
        "provider_id": result.provider_id,
        "model_id": result.model_id,
        "voice_id": result.voice_id,
        "origin": result.origin,
        "is_paid": result.is_paid,
        "estimated_cost_usd": result.estimated_cost_usd,
        "cost_basis": result.cost_basis,
        "cached": False,
        "nondeterministic": result.nondeterministic,
        "notice": result.notice,
    }
    with _AUDITION_CACHE_LOCK:
        _AUDITION_CACHE[cache_id] = payload
        while len(_AUDITION_CACHE) > _MAX_AUDITION_CACHE:
            _AUDITION_CACHE.popitem(last=False)
    return payload


def narration_base_artifacts(conf, job, version_id, kinds):
    with db(conf) as session:
        base = session.get(Version, version_id)
        if base is None or base.job_id != job.id:
            raise Error("VERSION_NOT_FOUND", "Select a rendered version before regenerating narration.", 409)
        records = list(session.scalars(select(Artifact).where(
            Artifact.version_id == base.id, Artifact.kind.in_(kinds),
        )))
    paths = {}
    for record in records:
        path = artifact_path(conf, record.storage_key)
        if not path.is_file() or file_hash(path) != record.sha256:
            raise Error("ARTIFACT_INVALID", "A base video artifact failed its hash check.", 422)
        paths[record.kind] = path
    if paths.keys() != set(kinds):
        raise Error("ARTIFACT_INVALID", "The base video lacks artifacts needed to regenerate narration.", 422)
    return base, paths


def restore_narration(conf, job, work_dir, source_attempt, inventory_path, checksum):
    if not inventory_path.is_file() or file_hash(inventory_path) != checksum:
        raise Error("ARTIFACT_INVALID", "The base narration inventory failed its hash check.")
    with db(conf) as session:
        stems = {item.sha256: item for item in session.scalars(select(StageArtifact).where(
            StageArtifact.job_id == job.id, StageArtifact.attempt_ref == source_attempt,
        ))}
    inventory = json.loads(inventory_path.read_text("utf-8"))
    stems_dir = (work_dir / "broker_stems").resolve()
    for asset in inventory.get("assets", []):
        stem = stems.get(asset["sha256"])
        target = (stems_dir / asset["path"]).resolve()
        if stem is None or not target.is_relative_to(stems_dir) or target.suffix.lower() != ".wav":
            raise Error("ARTIFACT_INVALID", "The base narration stem is missing or has an invalid path.")
        path = artifact_path(conf, f"{job.workspace_id}/{stem.id}")
        if not path.is_file() or file_hash(path) != stem.sha256:
            raise Error("ARTIFACT_INVALID", "The base narration stem failed its hash check.")
        target.parent.mkdir(parents=True, exist_ok=True)
        copyfile(path, target)
    copyfile(inventory_path, work_dir / "asset_inventory.json")
    return inventory


def regenerate_job_narration(
    conf,
    job_id: str,
    actor,
    *,
    scope: str,
    scene_ids: list[str],
    speaker_id: str | None,
    voice_config: VoiceConfiguration | None,
    narration_overrides: dict[str, str],
    pronunciations: dict[str, str],
) -> dict[str, Any]:
    """Regenerate targeted narration segments without altering prior immutable artifacts."""
    with db(conf) as session:
        job = scoped(session, Job, job_id, actor.workspace_id)
        if not job.spec:
            raise Error("SPEC_REQUIRED", "Generate the video script before regenerating narration.", 422)
        if job.status in ACTIVE:
            raise Error("JOB_ACTIVE", "Wait for the active worker stage to finish before regenerating narration.", 409)
        spec = json.loads(json.dumps(job.spec))
        applied = dict(job.applied or {})
        attempt_dir = job.attempt_ref or "unassigned"
        directory = (conf.data_dir / "work" / job.id / attempt_dir)
        graph_job = (applied.get("execution") or {}).get("workflow_engine") == "langgraph_v1"
        if graph_job and job.status not in {"awaiting_review", "approved", "rejected", "failed", "blocked_external"}:
            raise Error("INVALID_TRANSITION", "Narration regeneration requires a rendered version ready for revision.", 409)
        if graph_job and session.scalar(select(Publication.id).where(
            Publication.job_id == job.id, Publication.status.in_(SENDING),
        ).limit(1)):
            raise Error("RELEASE_IN_PROGRESS", "Reconcile the active destination before changing this version.", 409)

    all_scene_ids = {s["id"] for s in spec.get("scenes", [])}
    if scope == "scene":
        if not scene_ids or set(scene_ids) - all_scene_ids:
            raise Error("SCENE_NOT_FOUND", "Select one or more valid scene IDs to regenerate.", 422)
        targeted = set(scene_ids)
    elif scope == "speaker":
        if not speaker_id:
            raise Error("SPEAKER_REQUIRED", "Specify speaker_id for speaker-scoped regeneration.", 422)
        targeted = {
            s["id"]
            for s in spec.get("scenes", [])
            if (s.get("speaker_id") or "narrator") == speaker_id
            or any(turn.get("speaker_id") == speaker_id for turn in (s.get("dialogue") or []))
        }
        if not targeted:
            raise Error("SCENE_NOT_FOUND", f"No scenes match speaker '{speaker_id}'.", 422)
    else:
        targeted = set(all_scene_ids)

    # Apply requested narration text or pronunciation overrides cleanly
    for scene in spec.get("scenes", []):
        if scene["id"] in narration_overrides and scene["id"] in targeted:
            text = narration_overrides[scene["id"]].strip()
            if graph_job and (not text or scene.get("dialogue")):
                raise Error("UNSUPPORTED_CAPABILITY", "Provide nonempty narration text for a single-narrator scene.", 422)
            scene["narration"] = text
            if graph_job:
                scene["caption_text"] = text
    if pronunciations:
        audio_plan = spec.setdefault("audio_plan", {})
        existing_pron = dict(audio_plan.get("pronunciations") or {})
        existing_pron.update(pronunciations)
        audio_plan["pronunciations"] = existing_pron

    voice_sel = applied.get("voice_selection") or {}
    raw_cfg = voice_config.model_dump(mode="json") if voice_config else voice_sel.get("voice_config")
    effective_cfg = VoiceConfiguration.model_validate(raw_cfg) if raw_cfg else None
    speaker_cast = voice_sel.get("speaker_cast") or {}

    graph_revision = None
    speech_checkpoint = None
    if graph_job:
        from .agents.runtime import AgentRuntime
        from .agents.services.speech_checkpoint import checkpoint_speech

        base, paths = narration_base_artifacts(
            conf, job, job.active_version_id, ("asset_inventory", "agent_project", "agent_manifest"),
        )
        if base.qa.get("render_mode") == "managed_cloud" or base.qa.get("audio_info", {}).get("mode") == "project_final_mix":
            raise Error("UNSUPPORTED_CAPABILITY", "The base video does not have separately mixable narration.", 422)
        run_id = base.provenance.get("production_run_id")
        prior_narration = base.provenance.get("narration_attempt_ref") or base.provenance.get("attempt_ref")
        if not run_id or not prior_narration:
            raise Error("ARTIFACT_INVALID", "The base video lacks production and narration provenance.", 422)
        identifier = f"narration-{uid()}"
        directory = conf.data_dir / "work" / job.id / identifier
        directory.mkdir(parents=True, exist_ok=False)
        restore_narration(conf, job, directory, prior_narration, paths["asset_inventory"], file_hash(paths["asset_inventory"]))
        graph_revision = {"directory": identifier, "base_version_id": base.id, "production_run_id": run_id}
        runtime = AgentRuntime(conf, workspace_id=job.workspace_id, project_id=job.project_id,
                               job_id=job.id, production_run_id=run_id)
        request = digest({"base": base.id, "spec": spec, "scenes": sorted(targeted), "voice": raw_cfg})

        def speech_checkpoint(provider, model, destination, inputs, synthesize):
            return checkpoint_speech(runtime, request, provider, model, destination, inputs, synthesize)

    stems_root = directory / "broker_stems"
    inventory_path = directory / "asset_inventory.json"
    existing_inventory = json.loads(inventory_path.read_text("utf-8")) if inventory_path.is_file() else None
    next_attempt = int((applied.get("narration_attempt") or 1)) + 1
    new_attempt_ref = graph_revision["directory"] if graph_revision else f"{attempt_dir}:narration:{next_attempt}:{uid()[:8]}"

    from .agents.services.speech_checkpoint import durable_speech_dispatch

    # Claim + resolve credentials + check initial budget in a short read transaction, then close DB before TTS I/O
    needed_providers: set[str] = set()
    if effective_cfg:
        needed_providers.add(effective_cfg.provider_id)
    for entry in speaker_cast.values():
        if isinstance(entry, dict) and entry.get("provider_id"):
            needed_providers.add(entry["provider_id"])
    creds_cache: dict[str, dict[str, Any]] = {}
    retargeted_from_terminal = False
    with db(conf, write=True) as session:
        job_row = scoped(session, Job, job_id, actor.workspace_id)
        if (job_row.applied or {}).get("production_plan"):
            res_row = session.scalar(select(BudgetReservation).where(
                BudgetReservation.workspace_id == actor.workspace_id, BudgetReservation.job_id == job_id,
            ))
            if res_row is not None and res_row.status != "active":
                authorize_job_budget_change(session, job_row, actor_id=actor.id, reason="narration_regeneration")
                retargeted_from_terminal = True
        project_id = job_row.project_id
        requested_job_voice = (job_row.config or {}).get("voice_id")
        openai_key = None
        try:
            _, _, openai_creds, _ = resolve_speech_credentials(session, conf, actor.workspace_id, "openai_realtime")
            openai_key = openai_creds.get("api_key")
        except Error:
            pass
        for pid in needed_providers:
            _, _, c, _ = resolve_speech_credentials(session, conf, actor.workspace_id, pid)
            creds_cache[pid] = c
        if effective_cfg:
            validate_custom_voice_access(session, actor.workspace_id, project_id, effective_cfg.provider_id, effective_cfg.voice_id)
        for entry in speaker_cast.values():
            if isinstance(entry, dict) and entry.get("provider_id") and entry.get("voice_id"):
                validate_custom_voice_access(session, actor.workspace_id, project_id, entry["provider_id"], entry["voice_id"])
        committed_so_far = (
            float((job_row.applied or {}).get("research_reserved", 0.0))
            + float((job_row.applied or {}).get("narration_reserved_usd", 0.0))
            + float((job_row.applied or {}).get("managed_reserved_cents", 0)) / 100.0
        )
        initial_headroom = production_headroom_usd(session, job_row, committed_so_far)

    def resolver(pid: str):
        if pid not in creds_cache:
            with db(conf) as s:
                _, _, c, _ = resolve_speech_credentials(s, conf, actor.workspace_id, pid)
                creds_cache[pid] = c
        return get_speech_adapter(pid), creds_cache[pid]

    def custom_validator(pid: str, vid: str):
        with db(conf) as s:
            validate_custom_voice_access(s, actor.workspace_id, project_id, pid, vid)

    def budget_check(est_usd: float, ctx: dict[str, Any]):
        cum_est = float(ctx.get("cumulative_estimated_usd", est_usd))
        if round(cum_est, 6) > round(initial_headroom, 6):
            raise Error("QUOTA_EXCEEDED", "Cumulative narration cost exceeds the remaining job budget.", 402)

    if not graph_job:
        regen_req_key = digest({"job": job_id, "attempt": next_attempt, "spec": spec, "scenes": sorted(targeted), "voice": raw_cfg})

        def speech_checkpoint(provider, model, destination, inputs, synthesize):
            return durable_speech_dispatch(
                conf,
                workspace_id=actor.workspace_id,
                project_id=project_id,
                job_id=job_id,
                attempt_ref=f"{new_attempt_ref}:{regen_req_key[:12]}",
                provider=provider,
                model=model,
                destination=destination,
                inputs=inputs,
                synthesize=synthesize,
                domain="legacy_speech",
                reuse_unchanged_stem=False,
            )
    else:
        # Graph narration revision also forces fresh synthesis on targeted scenes when text/voice changed
        def speech_checkpoint(provider, model, destination, inputs, synthesize):
            return durable_speech_dispatch(
                conf,
                workspace_id=actor.workspace_id,
                project_id=project_id,
                job_id=job_id,
                attempt_ref=new_attempt_ref,
                provider=provider,
                model=model,
                destination=destination,
                inputs=inputs,
                synthesize=synthesize,
                domain="graph_speech",
                production_run_id=graph_revision["production_run_id"],
                reuse_unchanged_stem=False,
            )

    # Execute synthesis strictly OUTSIDE any database transaction
    try:
        new_inventory = synthesize_narration_stems(
            spec,
            stems_root,
            narration_enabled=True,
            requested_voice_id=effective_cfg.voice_id if effective_cfg else requested_job_voice,
            openai_api_key=openai_key,
            voice_config=effective_cfg,
            speaker_cast=speaker_cast,
            speech_resolver=resolver if (effective_cfg or speaker_cast) else None,
            custom_voice_validator=custom_validator,
            budget_guard=budget_check,
            targeted_scene_ids=targeted if existing_inventory else None,
            existing_inventory=existing_inventory,
            attempt=next_attempt,
            speech_checkpoint=speech_checkpoint,
        )
    except ProviderError as err:
        if retargeted_from_terminal:
            with db(conf, write=True) as session:
                release_unused_reservation(session, workspace_id=actor.workspace_id, job_id=job_id, reason="narration_regen_failed")
        raise Error(err.code, str(err), safe_speech_error_status(err), err.retriable) from None
    except Exception:
        if retargeted_from_terminal:
            with db(conf, write=True) as session:
                release_unused_reservation(session, workspace_id=actor.workspace_id, job_id=job_id, reason="narration_regen_failed")
        raise

    # Only commit inventory and new immutable StageArtifacts after synthesis succeeds!
    inventory_path.parent.mkdir(parents=True, exist_ok=True)
    inventory_path.write_bytes(canonical(new_inventory))

    with db(conf, write=True) as session:
        row = lock_row(session, Job, job_id)
        if row is None or row.workspace_id != actor.workspace_id:
            raise Error("NOT_FOUND", "That item was not found in this workspace.", 404)
        if graph_revision and (row.status != job.status or row.active_version_id != graph_revision["base_version_id"]):
            raise Error("VERSION_CONFLICT", "The base video changed while its narration was generated.", 409)
        row.spec = spec
        updated_voice_sel = dict(voice_sel)
        if effective_cfg:
            updated_voice_sel["voice_config"] = effective_cfg.model_dump(mode="json")
        row.applied = (row.applied or {}) | {
            "narration_attempt": next_attempt,
            "voice_selection": updated_voice_sel,
        }
        # Only checkpoint newly generated/regenerated stems under the new immutable attempt_ref
        regen_subset = {
            **new_inventory,
            "assets": [a for a in new_inventory.get("assets", []) if a.get("scene_id") in targeted],
        }
        created_ids = checkpoint_narration_inventory(
            conf, session, row, stems_root, new_inventory if graph_revision else regen_subset,
            attempt_ref=new_attempt_ref, checkpointed_speech=True, usage_scene_ids=targeted,
        )
        # If an authored project already exists on disk, invalidate prior approval and schedule render-only update!
        re_render_scheduled = False
        if graph_revision or ((directory / "agent_project.zip").is_file() and (directory / "production-manifest.json").is_file()):
            revoke_reviews(session, row)
            row.attempt_ref = attempt_dir
            if row.status in {"awaiting_review", "approved", "rejected", "failed", "blocked_external"}:
                row.error = None
                if graph_revision:
                    row.applied = row.applied | {"graph_narration_revision": graph_revision | {
                        "inventory_sha256": file_hash(inventory_path),
                    }}
                transition(
                    session,
                    row,
                    "rendering",
                    f"Targeted narration regenerated ({scope}); re-rendering audio mix and captions.",
                    regenerated_scenes=sorted(targeted),
                    narration_attempt=next_attempt,
                )
                re_render_scheduled = True
        audit(
            session,
            actor.workspace_id,
            actor.id,
            "narration.regenerated",
            row.id,
            scope=scope,
            scenes=sorted(targeted),
            re_render_scheduled=re_render_scheduled,
        )

    return {
        "job_id": job_id,
        "scope": scope,
        "regenerated_scenes": sorted(targeted),
        "narration_attempt": next_attempt,
        "artifact_ids": created_ids,
        "re_render_scheduled": re_render_scheduled,
        "audio_qa": new_inventory.get("audio_qa"),
    }


def custom_voice_data(row: CustomVoice) -> dict[str, Any]:
    return {
        "id": row.id,
        "workspace_id": row.workspace_id,
        "provider_id": row.provider_id,
        "provider_voice_id": row.provider_voice_id,
        "kind": row.kind,
        "name": row.name,
        "description": row.description,
        "owner_user_id": row.owner_user_id,
        "allowed_project_ids": row.allowed_project_ids or [],
        "consent_status": row.consent_status,
        "consent_reference": row.consent_reference,
        "consent_recorded_at": row.consent_recorded_at,
        "rights_declaration": row.rights_declaration,
        "status": row.status,
        "error_message": row.error_message,
        "details": row.details or {},
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "revoked_at": row.revoked_at,
    }


def create_designed_custom_voice(
    conf,
    actor,
    *,
    provider_id: str,
    name: str,
    voice_description: str,
    sample_text: str,
    allowed_project_ids: list[str],
) -> dict[str, Any]:
    if provider_id != "elevenlabs":
        raise Error("UNSUPPORTED_CAPABILITY", f"Voice design is not supported on '{provider_id}'.", 422)
    with db(conf) as session:
        _, _, creds, _ = resolve_speech_credentials(session, conf, actor.workspace_id, provider_id)
    adapter = get_speech_adapter(provider_id)
    try:
        created = adapter.design_voice(
            creds,
            name=name,
            voice_description=voice_description,
            sample_text=sample_text,
        )
    except ProviderError as err:
        raise Error(err.code, str(err), safe_speech_error_status(err), err.retriable) from None
    with db(conf, write=True) as session:
        row = CustomVoice(
            workspace_id=actor.workspace_id,
            provider_id=provider_id,
            provider_voice_id=created["provider_voice_id"],
            kind="voice_design",
            name=name,
            description=voice_description,
            owner_user_id=actor.id,
            allowed_project_ids=allowed_project_ids,
            consent_status="not_required",
            status="ready",
            details={"synthetic": True},
        )
        session.add(row)
        session.flush()
        audit(session, actor.workspace_id, actor.id, "custom_voice.designed", row.id, provider_id=provider_id)
        return custom_voice_data(row)


def create_cloned_custom_voice(
    conf,
    actor,
    *,
    provider_id: str,
    name: str,
    description: str,
    audio_sample_bytes: bytes,
    filename: str,
    consent_verified: bool,
    consent_reference: str | None,
    rights_declaration: str | None,
    allowed_project_ids: list[str],
) -> dict[str, Any]:
    with db(conf) as session:
        settings = Settings.model_validate(session.get(Workspace, actor.workspace_id).settings)
        if not settings.allow_voice_cloning:
            raise Error(
                "VOICE_CLONING_DISABLED",
                "Voice replication is disabled in workspace settings. Enable allow_voice_cloning after compliance review.",
                403,
            )
    if not consent_verified or not consent_reference or not rights_declaration or len(rights_declaration.strip()) < 16:
        raise Error(
            "CONSENT_REQUIRED",
            "Identifiable voice replication requires explicit verified consent, a consent reference, and a rights declaration.",
            422,
        )
    if provider_id != "elevenlabs":
        raise Error("UNSUPPORTED_CAPABILITY", f"Voice replication is not supported or verified on '{provider_id}'.", 422)
    if len(audio_sample_bytes) < 1024 or len(audio_sample_bytes) > 10 * 1024 * 1024:
        raise Error("INVALID_AUDIO_SAMPLE", "Provide a valid audio recording between 1 KB and 10 MB.", 422)

    with db(conf) as session:
        _, _, creds, _ = resolve_speech_credentials(session, conf, actor.workspace_id, provider_id)
    adapter = get_speech_adapter(provider_id)
    try:
        created = adapter.create_voice_clone(
            creds,
            name=name,
            description=description,
            audio_sample_bytes=audio_sample_bytes,
            filename=filename,
        )
    except ProviderError as err:
        raise Error(err.code, str(err), safe_speech_error_status(err), err.retriable) from None

    sample_sha = hashlib.sha256(audio_sample_bytes).hexdigest()
    with db(conf, write=True) as session:
        row = CustomVoice(
            workspace_id=actor.workspace_id,
            provider_id=provider_id,
            provider_voice_id=created["provider_voice_id"],
            kind="voice_clone",
            name=name,
            description=description,
            owner_user_id=actor.id,
            allowed_project_ids=allowed_project_ids,
            consent_status="verified",
            consent_reference=consent_reference,
            consent_recorded_at=now(),
            rights_declaration=rights_declaration,
            status="ready",
            details={"sample_sha256": sample_sha, "sample_bytes": len(audio_sample_bytes)},
        )
        session.add(row)
        session.flush()
        # Never log raw biometric sample bytes!
        audit(session, actor.workspace_id, actor.id, "custom_voice.cloned", row.id, provider_id=provider_id, consent_reference=consent_reference)
        return custom_voice_data(row)
