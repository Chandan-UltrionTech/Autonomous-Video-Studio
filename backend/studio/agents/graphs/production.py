"""LangGraph Production Orchestrator wrapping specialists, CodingAgentDriver, and sandbox rendering."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from sqlalchemy import func, select

from ...contracts import Error, canonical, digest
from ...creative_qa import build_scene_provenance, evaluate_creative_qa
from ...db import Artifact, CreativeArtifact, Job, ProductionRun, Rule, Version, Workspace, db, lock_row, now, uid
from ...providers import ProviderError
from ...shutdown import WorkerDraining
from ...skills_registry import skill_provenance
from ...speech_service import restore_narration
from ...storage import artifact_path, file_hash, store_file
from ...story import publication_blockers
from ...workflow import PLAN_REVIEW, transition
from ..checkpoint_manager import open_checkpointer
from ..contracts import (
    CP2_GRAPH_VERSION,
    ContinuityBible,
    CreativeBible,
    CritiqueReport,
    EvidenceLedger,
    ProductionGraphState,
    Screenplay,
    ShotPlan,
)
from ..events import emit_graph_event
from ..model_policy import resolve_agent_model_policy
from ..runtime import AgentRuntime
from ..services.artifact_store import save_creative_artifact
from ..services.repair_candidate import capture, recover
from ..services.repair_plan import narration_targets, plan_source_repair
from ..services.run_manager import ensure_production_run, update_production_run
from ..services.scene_scheduler import get_latest_artifact_payload
from ..specialists.audio_director import run_audio_director
from ..specialists.critic import run_film_critic
from ..specialists.director import run_director_consistency_check, run_director_intake
from ..specialists.reference_continuity import run_reference_and_continuity
from ..specialists.researcher import eligible_evidence_claims, run_fact_checker, run_researcher
from ..specialists.screenwriter import run_screenwriter
from ..specialists.script_review import review_script
from ..specialists.storyboard import run_storyboard
from ..specialists.video_coder import ProductionCodingTask, run_video_coder

ARTIFACTS = {
    "video": ("video.mp4", "video/mp4"),
    "thumbnail": ("thumbnail.jpg", "image/jpeg"),
    "captions": ("captions.vtt", "text/vtt"),
    "qa": ("qa.json", "application/json"),
    "manifest": ("render_manifest.json", "application/json"),
    "project": ("project.zip", "application/zip"),
    "spec": ("video_spec.json", "application/json"),
    "research": ("research.json", "application/json"),
    "brief": ("director_brief.md", "text/markdown"),
    "review_qa": ("review_qa.json", "application/json"),
    "agent_project": ("agent_project.zip", "application/zip"),
    "agent_manifest": ("production-manifest.json", "application/json"),
    "program_plan": ("program-plan.json", "application/json"),
    "build_log": ("build-log.txt", "text/plain"),
    "asset_inventory": ("asset_inventory.json", "application/json"),
}
SCENE_REVISION_INPUTS = {
    "creative_bible": "creative_bible_id",
    "evidence_ledger": "evidence_ledger_id",
    "continuity_bible": "continuity_bible_id",
    "screenplay": "screenplay_id",
    "shot_plan": "shot_plan_id",
    "audio_plan": "audio_plan_id",
}


def restore_revision_audio(conf, job: Job, work_dir: Path) -> tuple[dict[str, Any], str]:
    """Restore the approved base's narration without issuing another speech request."""
    version_id = job.revision["version_id"]
    with db(conf) as session:
        version = session.get(Version, version_id)
        if version is None or version.job_id != job.id:
            raise Error("ARTIFACT_INVALID", "The scene revision has no valid base version.")
        record = session.scalar(select(Artifact).where(Artifact.version_id == version.id, Artifact.kind == "asset_inventory"))
        source_attempt = version.provenance.get("narration_attempt_ref") or version.provenance.get("attempt_ref")
    if record is None or not source_attempt:
        raise Error("ARTIFACT_INVALID", "The base version is missing its narration inventory.")
    inventory_path = artifact_path(conf, record.storage_key)
    return restore_narration(conf, job, work_dir, source_attempt, inventory_path, record.sha256), source_attempt


def build_production_graph(conf, checkpointer=None, *, lease_owner=None, graph_version=None):
    """Construct and compile the durable LangGraph Production Orchestrator."""

    def _runtime(state: ProductionGraphState) -> AgentRuntime:
        return AgentRuntime(
            conf,
            workspace_id=state["workspace_id"],
            project_id=state.get("project_id"),
            job_id=state["job_id"],
            production_run_id=state["production_run_id"],
            lease_owner=lease_owner,
        )

    def _load_job(job_id: str) -> Job:
        with db(conf) as session:
            job = session.get(Job, job_id)
            if job is None:
                raise Error("NOT_FOUND", "Job not found.", 404)
            require_active_lease(job)
            return job

    def require_active_lease(job: Job) -> None:
        if lease_owner is not None and (job.lease_owner != lease_owner or not job.lease_until or job.lease_until <= now()):
            raise Error("LEASE_LOST", "Another worker owns this checkpoint.")
        if job.status in {"canceled", "cancellation_requested"}:
            raise Error("LEASE_LOST", "Job cancellation stopped this checkpoint.")

    def intake_preflight(state: ProductionGraphState) -> dict[str, Any]:
        update_production_run(conf, state["production_run_id"], status="running", current_node="intake_preflight")
        revision_inputs = {}
        with db(conf, write=True) as session:
            job = session.get(Job, state["job_id"])
            if job is None:
                raise Error("NOT_FOUND", "Job not found.", 404)
            require_active_lease(job)
            ws = session.get(Workspace, job.workspace_id)
            if ws and ws.settings.get("paused"):
                raise Error("STUDIO_PAUSED", "New work is paused by the workspace administrator.", 409, True)
            selections = job.applied.get("model_selection") or {
                "stage1": (job.config or {}).get("stage1", {"provider": "auto"}),
                "stage2": (job.config or {}).get("stage2", {"provider": "auto"}),
            }
            policy = job.applied.get("agent_model_policy") or resolve_agent_model_policy(
                stage1_selection=selections["stage1"],
                stage2_selection=selections["stage2"],
                workspace_policy=(ws.settings or {}).get("agent_model_policy") if ws else None,
                job_policy=(job.config or {}).get("agent_model_policy"),
                default_max_cost_usd=float((job.config or {}).get("generation", {}).get("max_cost", 2.0)),
            )
            if job.status == "queued":
                job.attempt += 1
                next_stage = "discovering" if ((job.config or {}).get("entry_mode") == "autonomous" or not job.topic) else "researching"
                transition(session, job, next_stage, "LangGraph multi-agent production started.")
            base_run_id = (job.revision or {}).get("base_production_run_id")
            if base_run_id:
                prior_run = session.get(ProductionRun, base_run_id)
                if prior_run is None or prior_run.workspace_id != job.workspace_id or prior_run.job_id != job.id:
                    raise Error("CREATIVE_ARTIFACT_MISSING", "The base production run is unavailable.")
                revision_inputs = {
                    key: prior_run.checkpoint_meta.get(key) for key in SCENE_REVISION_INPUTS.values()
                }
                if not all(revision_inputs.values()):
                    for artifact in session.scalars(select(CreativeArtifact).where(
                        CreativeArtifact.production_run_id == base_run_id,
                        CreativeArtifact.workspace_id == job.workspace_id,
                        CreativeArtifact.artifact_type.in_(SCENE_REVISION_INPUTS),
                    ).order_by(CreativeArtifact.version_number)):
                        revision_inputs[SCENE_REVISION_INPUTS[artifact.artifact_type]] = artifact.id
                if not all(revision_inputs.values()):
                    raise Error("CREATIVE_ARTIFACT_MISSING", "The base creative plan is unavailable.")
                revision_inputs["plan_approved"] = True
            if job.status == "revision_requested":
                job.attempt += 1
                job.remote_id = job.attempt_ref = None
                job.dispatch_attempted = False
                job.applied = job.applied | {"langgraph_repair_cycle": 0}
                transition(session, job, "scripting", "LangGraph multi-agent revision started.")
            job.applied = job.applied | {"agent_model_policy": policy}
            session.get(ProductionRun, state["production_run_id"]).model_policy = policy
            has_refs = bool(job.applied.get("reference_observations"))
            needs_discovery = (job.config or {}).get("entry_mode") == "autonomous" or not job.topic

        emit_graph_event(
            conf,
            job_id=state["job_id"],
            production_run_id=state["production_run_id"],
            stage="intake_preflight",
            display_title="Preflight & model policy verified",
            summary="Validated workspace budget, capabilities, and per-agent model policy.",
        )
        return {
            "current_stage": "intake_preflight",
            "model_policy": policy,
            "has_references": has_refs,
            "needs_discovery": needs_discovery,
            "repair_cycle": state.get("repair_cycle", 0),
        } | revision_inputs

    def creative_director(state: ProductionGraphState) -> dict[str, Any]:
        update_production_run(conf, state["production_run_id"], current_node="creative_director")
        job = _load_job(state["job_id"])
        rt = _runtime(state)
        bible_id, _bible, strategy = run_director_intake(
            conf,
            runtime=rt,
            job=job,
            model_policy=state["model_policy"],
            feature_flags=state.get("feature_flags") or {},
        )
        return {
            "current_stage": "creative_director",
            "creative_bible_id": bible_id,
            "production_strategy": strategy,
            "fiction": job.applied.get("evidence_policy") in {"fiction", "supplied_script"},
        }

    def fiction_evidence(state: ProductionGraphState) -> dict[str, Any]:
        job = _load_job(state["job_id"])
        runtime = _runtime(state)
        policy_name = job.applied.get("evidence_policy")
        if policy_name not in {"fiction", "supplied_script"}:
            raise Error("EVIDENCE_REQUIRED", "This job requires source-backed evidence.", 422)
        update_production_run(conf, state["production_run_id"], current_node="fiction_evidence")
        is_supplied = policy_name == "supplied_script"
        limit_note = (
            "Approved campaign supplied script. External academic citations not required; no invented metrics or product claims."
            if is_supplied
            else "Original fictional production. No factual claims authorized."
        )
        ledger = EvidenceLedger(topic=job.topic, evidence_limit=limit_note)
        artifact = save_creative_artifact(
            conf, workspace_id=job.workspace_id, project_id=job.project_id, job_id=job.id,
            production_run_id=runtime.production_run_id, agent_run_id=None, artifact_type="evidence_ledger",
            payload=ledger.model_dump(mode="json"), producer_agent="director",
        )
        with db(conf, write=True) as session:
            row = runtime.require_active_job(session, fence=True)
            row.research = {"topic": job.topic, "sources": [], "evidence_policy": policy_name}
        emit_graph_event(
            conf, job_id=job.id, production_run_id=runtime.production_run_id, stage="fiction_evidence",
            display_title="Supplied script policy applied" if is_supplied else "Fictional story policy applied",
            summary=(
                "Using the campaign's supplied voice-over script without external academic citations."
                if is_supplied
                else "The selected fictional premise uses no factual claims."
            ),
        )
        return {"current_stage": "fiction_evidence", "evidence_ledger_id": artifact.id, "eligible_claim_ids": []}

    def research_node(state: ProductionGraphState) -> dict[str, Any]:
        update_production_run(conf, state["production_run_id"], current_node="research")
        job = _load_job(state["job_id"])
        with db(conf, write=True) as session:
            row = lock_row(session, Job, job.id)
            if row and row.status == "discovering":
                transition(session, row, "researching", "Research agent gathering evidence.")
        rt = _runtime(state)
        ledger_id, _ledger, _ = run_researcher(
            conf,
            runtime=rt,
            job=_load_job(state["job_id"]),
            model_policy=state["model_policy"],
            creative_bible_id=state.get("creative_bible_id"),
            research_round=state.get("research_round", 0),
        )
        return {"current_stage": "research", "evidence_ledger_id": ledger_id}

    def fact_check_node(state: ProductionGraphState) -> dict[str, Any]:
        update_production_run(conf, state["production_run_id"], current_node="fact_check")
        job = _load_job(state["job_id"])
        rt = _runtime(state)
        raw_ledger = get_latest_artifact_payload(conf, state["workspace_id"], state.get("evidence_ledger_id"))
        ledger = EvidenceLedger.model_validate(raw_ledger)
        checked_id, _ = run_fact_checker(
            conf,
            runtime=rt,
            job=job,
            ledger=ledger,
            evidence_ledger_id=state["evidence_ledger_id"],
            model_policy=state["model_policy"],
        )
        return {"current_stage": "fact_check", "evidence_ledger_id": checked_id}

    def evidence_gate(state: ProductionGraphState) -> dict[str, Any]:
        update_production_run(conf, state["production_run_id"], current_node="evidence_gate")
        ledger = EvidenceLedger.model_validate(
            get_latest_artifact_payload(conf, state["workspace_id"], state.get("evidence_ledger_id"))
        )
        eligible = eligible_evidence_claims(ledger)
        if eligible:
            return {"current_stage": "evidence_gate", "eligible_claim_ids": eligible}
        if not state.get("research_round"):
            emit_graph_event(
                conf, job_id=state["job_id"], production_run_id=state["production_run_id"],
                stage="research", display_title="Research follow-up",
                summary="Verified evidence did not answer the requested topic. Checking one more search.",
            )
            return {"current_stage": "evidence_gate", "eligible_claim_ids": [], "research_round": 1}
        raise Error(
            "EVIDENCE_REQUIRED",
            "The retrieved evidence did not establish an answer to the requested topic. Supply relevant sources or refine the request.",
            422,
        )

    def reference_continuity_node(state: ProductionGraphState) -> dict[str, Any]:
        update_production_run(conf, state["production_run_id"], current_node="reference_continuity")
        job = _load_job(state["job_id"])
        rt = _runtime(state)
        bible = CreativeBible.model_validate(
            get_latest_artifact_payload(conf, state["workspace_id"], state.get("creative_bible_id"))
        )
        vision_flag = bool(
            (state.get("feature_flags") or {}).get("reference_vision")
            or (job.config or {}).get("reference_vision", False)
        )
        ref_id, cont_id, _cont, _ = run_reference_and_continuity(
            conf,
            runtime=rt,
            job=job,
            creative_bible=bible,
            creative_bible_id=state["creative_bible_id"],
            model_policy=state["model_policy"],
            vision_requested=vision_flag,
            video_frames_requested=bool((state.get("feature_flags") or {}).get("reference_video_frames")),
        )
        return {
            "current_stage": "reference_continuity",
            "reference_spec_id": ref_id,
            "continuity_bible_id": cont_id,
        }

    def screenwriting_node(state: ProductionGraphState) -> dict[str, Any]:
        update_production_run(conf, state["production_run_id"], current_node="screenwriting")
        with db(conf, write=True) as session:
            row = session.get(Job, state["job_id"])
            if row and row.status in {"researching", "discovering"}:
                transition(session, row, "scripting", "Screenwriting agent drafting narrative.")
        job = _load_job(state["job_id"])
        rt = _runtime(state)
        bible = CreativeBible.model_validate(
            get_latest_artifact_payload(conf, state["workspace_id"], state.get("creative_bible_id"))
        )
        ledger = EvidenceLedger.model_validate(
            get_latest_artifact_payload(conf, state["workspace_id"], state.get("evidence_ledger_id"))
        )
        eligible = state.get("eligible_claim_ids")
        if eligible is None and ledger.schema_version != "1.2.0":
            # Historical checkpoints may already be past the research boundary.
            eligible = [claim.id for claim in ledger.claims if claim.verification_status == "verified"]
        if not eligible and job.applied.get("evidence_policy") not in {"fiction", "supplied_script"}:
            raise Error("EVIDENCE_REQUIRED", "Screenwriting requires evidence that answers the requested topic.", 422)
        ledger = ledger.model_copy(update={"claims": [claim for claim in ledger.claims if claim.id in (eligible or [])]})
        refs = get_latest_artifact_payload(conf, state["workspace_id"], state.get("reference_spec_id"))
        sp_id, _ = run_screenwriter(
            conf,
            runtime=rt,
            job=job,
            creative_bible=bible,
            creative_bible_id=state["creative_bible_id"],
            ledger=ledger,
            evidence_ledger_id=state["evidence_ledger_id"],
            model_policy=state["model_policy"],
            has_scene_reference_bindings=any(ref.get("scene_bindings") for ref in refs.get("references", [])),
        )
        return {"current_stage": "screenwriting", "screenplay_id": sp_id}

    def storyboard_node(state: ProductionGraphState) -> dict[str, Any]:
        update_production_run(conf, state["production_run_id"], current_node="storyboard")
        job = _load_job(state["job_id"])
        snapshot = job.applied.get("langgraph_storyboard") or {}
        if snapshot.get("screenplay_id") == state["screenplay_id"]:
            return {"current_stage": "storyboard", "shot_plan_id": snapshot["shot_plan_id"],
                    "video_spec_ready": True, "director_brief_ready": True}
        rt = _runtime(state)
        bible = CreativeBible.model_validate(
            get_latest_artifact_payload(conf, state["workspace_id"], state.get("creative_bible_id"))
        )
        ledger = EvidenceLedger.model_validate(
            get_latest_artifact_payload(conf, state["workspace_id"], state.get("evidence_ledger_id"))
        )
        cont = ContinuityBible.model_validate(
            get_latest_artifact_payload(conf, state["workspace_id"], state.get("continuity_bible_id"))
        )
        if state.get("eligible_claim_ids"):
            ids = set(state["eligible_claim_ids"])
            ledger = ledger.model_copy(update={"claims": [claim for claim in ledger.claims if claim.id in ids]})
        sp = Screenplay.model_validate(
            get_latest_artifact_payload(conf, state["workspace_id"], state.get("screenplay_id"))
        )
        ref_bundle = get_latest_artifact_payload(conf, state["workspace_id"], state.get("reference_spec_id"))
        refs_by_scene: dict[str, list[str]] = {}
        for ref in ref_bundle.get("references", []):
            for sid in ref.get("scene_bindings", []):
                refs_by_scene.setdefault(sid, []).append(ref["asset_id"])
        previous_plan = job.applied.get("creative_plan") or {}
        if previous_plan.get("decision") == "regenerate":
            for assignment in previous_plan.get("reference_assignments", []):
                refs_by_scene[assignment["scene_id"]] = assignment["asset_ids"]

        review_id, review = None, None
        if job.applied.get("script_review_version") == "1.0":
            review_id, review = review_script(conf, rt, job, sp, state["screenplay_id"], ledger, state["model_policy"])
        shot_plan_id, _plan, spec, brief, model_metadata = run_storyboard(
            conf,
            runtime=rt,
            job=job,
            creative_bible=bible,
            creative_bible_id=state["creative_bible_id"],
            ledger=ledger,
            continuity=cont,
            continuity_bible_id=state["continuity_bible_id"],
            screenplay=sp,
            screenplay_id=state["screenplay_id"],
            model_policy=state["model_policy"],
            reference_asset_ids_by_scene=refs_by_scene,
            review_id=review_id, script_review=review,
        )
        with db(conf, write=True) as session:
            row = lock_row(session, Job, job.id)
            if row is not None:
                require_active_lease(row)
                requires_review = bool((row.config or {}).get("generation", {}).get("review_creative_plan", False))
                previous_plan = row.applied.get("creative_plan") or {}
                number = previous_plan.get("number", 0) + 1 if previous_plan.get("decision") == "regenerate" else 1
                assignments = previous_plan.get("reference_assignments", []) if number > 1 else []
                plan_obj = {
                    "id": uid(),
                    "schema_version": "1.0.0",
                    "sha256": digest({"video_spec": spec, "director_brief_md": brief, "reference_assignments": assignments}),
                    "number": number,
                    "decision": None if requires_review else "auto",
                }
                if review:
                    plan_obj["script_review"] = review
                if assignments:
                    plan_obj["reference_assignments"] = assignments
                row.spec, row.brief = spec, brief
                row.stage1_provider, row.stage1_model = model_metadata["provider"], model_metadata["model"]
                row.applied = row.applied | {"creative_plan": plan_obj, "langgraph_storyboard": {
                    "screenplay_id": state["screenplay_id"], "shot_plan_id": shot_plan_id,
                }}
        return {
            "current_stage": "storyboard",
            "shot_plan_id": shot_plan_id,
            "video_spec_ready": True,
            "director_brief_ready": True,
        }

    def creative_consistency_node(state: ProductionGraphState) -> dict[str, Any]:
        update_production_run(conf, state["production_run_id"], current_node="creative_consistency")
        job = _load_job(state["job_id"])
        rt = _runtime(state)
        check = run_director_consistency_check(
            conf,
            runtime=rt,
            job=job,
            creative_bible=get_latest_artifact_payload(conf, state["workspace_id"], state.get("creative_bible_id")),
            screenplay=get_latest_artifact_payload(conf, state["workspace_id"], state.get("screenplay_id")),
            shot_plan=get_latest_artifact_payload(conf, state["workspace_id"], state.get("shot_plan_id")),
            continuity_bible=get_latest_artifact_payload(conf, state["workspace_id"], state.get("continuity_bible_id")),
        )
        if not check["passed"]:
            raise Error("SPEC_INVALID", "; ".join(check["issues"]), 422)
        return {"current_stage": "creative_consistency"}

    def plan_approval_gate(state: ProductionGraphState) -> dict[str, Any]:
        job = _load_job(state["job_id"])
        requires_review = bool((job.config or {}).get("generation", {}).get("review_creative_plan", False))
        plan = job.applied.get("creative_plan") or {}
        if not requires_review or plan.get("decision") == "approve":
            return {"plan_approved": True, "current_stage": "plan_approved"}
        if plan.get("decision") == "regenerate" and job.status == "scripting":
            return {"plan_approved": False, "current_stage": "regenerate_plan"}

        interrupt(
            {
                "kind": "creative_plan_review",
                "job_id": job.id,
                "plan_id": plan.get("id"),
                "plan_sha256": plan.get("sha256"),
            }
        )
        raise Error("CREATIVE_PLAN_STALE", "The reviewed plan has no saved decision.")

    def route_after_plan_gate(state: ProductionGraphState) -> str:
        return "screenwriting" if state.get("plan_approved") is False else "production_execution"

    def execute_attempt(state: ProductionGraphState) -> dict[str, Any]:
        update_production_run(conf, state["production_run_id"], current_node="production_execution")
        with db(conf, write=True) as session:
            row = session.get(Job, state["job_id"])
            require_active_lease(row)
            prepared = row.applied.get("langgraph_production_output") or {}
            if row.status == "qa" and prepared.get("run_id") == state["production_run_id"]:
                return {"current_stage": "production_execution", "audio_plan_id": prepared["audio_plan_id"]}
            if row and row.status in {"scripting", PLAN_REVIEW}:
                transition(session, row, "generating", "Audio Director and Video Coding Specialist started.")
            if not row.attempt_ref:
                row.attempt_ref = uid()
        job = _load_job(state["job_id"])
        rt = _runtime(state)
        attempt_ref = job.attempt_ref
        work_dir = conf.data_dir / "work" / job.id / attempt_ref
        work_dir.mkdir(parents=True, exist_ok=True)

        bible = CreativeBible.model_validate(
            get_latest_artifact_payload(conf, state["workspace_id"], state.get("creative_bible_id"))
        )
        cont = ContinuityBible.model_validate(
            get_latest_artifact_payload(conf, state["workspace_id"], state.get("continuity_bible_id"))
        )
        sp = Screenplay.model_validate(
            get_latest_artifact_payload(conf, state["workspace_id"], state.get("screenplay_id"))
        )
        shot_plan = ShotPlan.model_validate(
            get_latest_artifact_payload(conf, state["workspace_id"], state.get("shot_plan_id"))
        )

        if (job.revision or {}).get("base_production_run_id"):
            audio_plan_id = state["audio_plan_id"]
            inventory, narration_attempt_ref = restore_revision_audio(conf, job, work_dir)
        else:
            narration_attempt_ref = attempt_ref
            inventory_path = work_dir / "asset_inventory.json"
            audio_checkpoint = job.applied.get("langgraph_audio_checkpoint") or {}
            previous_audio = None
            targets = (state.get("repair_audio_scene_ids", state.get("repair_target_scene_ids"))
                       if cp2 and state.get("repair_audio") else None)
            if targets and audio_checkpoint.get("attempt_ref") not in {None, attempt_ref}:
                previous_ref = audio_checkpoint["attempt_ref"]
                root = (conf.data_dir / "work" / job.id).resolve()
                saved = (root / previous_ref / "asset_inventory.json").resolve()
                if saved.parent.parent != root:
                    raise Error("ARTIFACT_INVALID", "Invalid audio checkpoint directory.", 409)
                previous_audio = restore_narration(conf, job, work_dir, previous_ref, saved, audio_checkpoint["sha256"])
            if audio_checkpoint.get("attempt_ref") == attempt_ref:
                if not inventory_path.is_file() or file_hash(inventory_path) != audio_checkpoint.get("sha256"):
                    raise Error("ARTIFACT_INVALID", "The saved audio inventory changed before rendering.")
                audio_plan_id = audio_checkpoint["audio_plan_id"]
                inventory = json.loads(inventory_path.read_text("utf-8"))
            elif state.get("repair_cycle") and not state.get("repair_audio") and audio_checkpoint.get("attempt_ref"):
                narration_attempt_ref = audio_checkpoint["attempt_ref"]
                root = (conf.data_dir / "work" / job.id).resolve()
                saved_inventory = (root / narration_attempt_ref / "asset_inventory.json").resolve()
                if not saved_inventory.is_relative_to(root):
                    raise Error("ARTIFACT_INVALID", "The saved narration is outside the production directory.")
                audio_plan_id = audio_checkpoint["audio_plan_id"]
                inventory = restore_narration(
                    conf, job, work_dir, narration_attempt_ref, saved_inventory, audio_checkpoint["sha256"],
                )
            else:
                audio_plan_id, _audio_plan, inventory = run_audio_director(
                    conf,
                    runtime=rt,
                    job=job,
                    creative_bible=bible,
                    screenplay=sp,
                    shot_plan=shot_plan,
                    screenplay_id=state["screenplay_id"],
                    shot_plan_id=state["shot_plan_id"],
                    stems_root=work_dir / "broker_stems",
                    target_scene_ids=targets, existing_inventory=previous_audio,
                    attempt_ref=attempt_ref,
                )
                with db(conf, write=True) as session:
                    row = rt.require_active_job(session)
                    row.applied = row.applied | {"langgraph_audio_checkpoint": {
                        "attempt_ref": attempt_ref, "audio_plan_id": audio_plan_id, "sha256": file_hash(inventory_path),
                    }}

        if cp2 and inventory.get("catalog_stems"):
            from ...media.catalog_audio import acquire_stems

            if acquire_stems(conf, job, work_dir / "broker_stems") != inventory["catalog_stems"]:
                raise Error("ARTIFACT_INVALID", "Catalog stem bindings changed.", 409)
        scene_parallel = bool((state.get("feature_flags") or {}).get("scene_parallel"))
        if cp2 and (job.config.get("production_profile") or {}).get("kind") == "long":
            lock = (job.applied.get("cp2") or {}).get("committed_runtime") or {}
            scene_parallel = lock.get("runtime") == "web_canvas"
        target_scenes = state.get("repair_target_scene_ids") or (job.revision or {}).get("scene_ids")
        coding_res = run_video_coder(
            conf,
            runtime=rt,
            job=_load_job(state["job_id"]),
            creative_bible=bible,
            continuity=cont,
            shot_plan=shot_plan,
            inventory=inventory,
            work_dir=work_dir,
            attempt_ref=attempt_ref,
            coding_task=ProductionCodingTask(
                scope="scene" if scene_parallel else "full_project",
                target_scene_ids=target_scenes,
            ),
            repair_error=state.get("error_message"),
            scene_parallel=scene_parallel,
        )

        with db(conf, write=True) as session:
            row = session.get(Job, state["job_id"])
            if row is not None:
                require_active_lease(row)
                render_dir_name = Path(coding_res["render_dir"]).name
                row.applied = row.applied | {
                    "render_directory": render_dir_name,
                    "langgraph_work_dir": str(work_dir),
                    "langgraph_production_output": {
                        "run_id": state["production_run_id"],
                        "audio_plan_id": audio_plan_id,
                        "narration_attempt_ref": narration_attempt_ref,
                        "preview_failed": bool(coding_res.get("preview_failed")),
                    },
                    **({"last_preview_qa": coding_res["qa"]} if coding_res.get("preview_failed") else {}),
                }
                if row.status == "generating":
                    transition(
                        session,
                        row,
                        "rendering",
                        "Preview failed QA; routing to critic review." if coding_res.get("preview_failed") else "Source project rendered; preparing QA.",
                    )
                transition(session, row, "qa", "Technical & creative quality verification started.")
        return {
            "current_stage": "production_execution",
            "audio_plan_id": audio_plan_id,
        }

    def production_execution_node(state: ProductionGraphState) -> dict[str, Any]:
        try:
            result = execute_attempt(state)
        except Error as exc:
            if exc.code not in {"QA_FAILED", "RENDER_FAILED"} or not state.get("repair_cycle"):
                raise
            failure = exc.code
            original = exc
        else:
            if not state.get("repair_cycle"):
                return result
            output = _load_job(state["job_id"]).applied.get("langgraph_production_output") or {}
            if not output.get("preview_failed"):
                return result
            failure, original = "preview_failed", None
        with db(conf, write=True) as session:
            row = lock_row(session, Job, state["job_id"])
            require_active_lease(row)
            if row.status not in {"qa", "rendering", "generating"} or not recover(conf, row, state, ARTIFACTS, failure):
                if original:
                    raise original
                return result
            if row.status == "generating":
                transition(session, row, "rendering", "Repair failed. Restoring the verified previous render.")
            if row.status == "rendering":
                transition(session, row, "qa", "Reusing the previous candidate and its original review.")
            return {"current_stage": "production_execution",
                    "audio_plan_id": row.applied["langgraph_production_output"]["audio_plan_id"]}

    def restored_report(state, job):
        record = job.applied.get("repair_recovery") or {}
        if record.get("run") == state["production_run_id"]:
            return record["report"]

    def critic_qa_node(state: ProductionGraphState) -> dict[str, Any]:
        update_production_run(conf, state["production_run_id"], current_node="creative_critic")
        job = _load_job(state["job_id"])
        if restored := restored_report(state, job):
            return {"current_stage": "creative_critic", "critique_report_id": restored, "repair_target_scene_ids": []}
        work_dir = Path(job.applied["langgraph_work_dir"])
        render_dir = work_dir / job.applied["render_directory"]
        qa = json.loads((render_dir / "qa.json").read_text("utf-8"))
        qa["publication_blockers"] = publication_blockers(job.spec, job.research)
        if state.get("evidence_ledger_id"):
            ledger = EvidenceLedger.model_validate(
                get_latest_artifact_payload(conf, state["workspace_id"], state["evidence_ledger_id"])
            )
            used_claims = {claim_id for scene in job.spec["scenes"] for claim_id in scene["source_claim_ids"]}
            qa["publication_blockers"].extend(
                f"Claim {claim.id} lacks verified support in the supplied source excerpts."
                for claim in ledger.claims if claim.id in used_claims
                and (claim.verification_status != "verified" or not claim.supporting_excerpts)
            )
        if (
            (job.applied.get("render") or {}).get("narration")
            and (qa.get("audio_info") or {}).get("fallback_used")
            and os.getenv("STUDIO_VOICE_DISTRIBUTION_APPROVED") != "1"
        ):
            qa["publication_blockers"].append("Fallback system voice used; confirm distribution rights before release.")
        qa["claims_status"] = "human_verification_required"

        rt = _runtime(state)
        bible = CreativeBible.model_validate(
            get_latest_artifact_payload(conf, state["workspace_id"], state.get("creative_bible_id"))
        )
        cont = ContinuityBible.model_validate(
            get_latest_artifact_payload(conf, state["workspace_id"], state.get("continuity_bible_id"))
        )
        shot_plan = ShotPlan.model_validate(
            get_latest_artifact_payload(conf, state["workspace_id"], state.get("shot_plan_id"))
        )
        critic_id, report = run_film_critic(
            conf,
            runtime=rt,
            job=job,
            technical_qa=qa,
            video_path=render_dir / "video.mp4",
            creative_bible=bible,
            continuity=cont,
            shot_plan=shot_plan,
            model_policy=state["model_policy"],
            repair_cycle=int(state.get("repair_cycle") or 0),
            max_repair_cycles=state.get("max_repair_cycles", 1),
            enable_multimodal=bool((state.get("feature_flags") or {}).get("creative_critic")),
        )
        qa["creative_qa"] = report.model_dump(mode="json")
        (render_dir / "review_qa.json").write_bytes(canonical(qa))

        return {
            "current_stage": "creative_critic",
            "critique_report_id": critic_id,
            "repair_target_scene_ids": report.affected_scene_ids if report.overall_verdict == "revise" else [],
        }

    def route_after_critic(state: ProductionGraphState) -> str:
        raw = get_latest_artifact_payload(conf, state["workspace_id"], state.get("critique_report_id"))
        report = CritiqueReport.model_validate(raw)
        cycle = int(state.get("repair_cycle") or 0)
        max_cycles = state.get("max_repair_cycles", 1)
        if state.get("repair_cycle") and restored_report(state, _load_job(state["job_id"])):
            return "final_assembly"
        if cp2:
            cp = _load_job(state["job_id"]).applied.get("cp2") or {}
            if cp.get("repair_plan") and cycle < max_cycles:
                return "targeted_repair"
            if cp.get("native_findings") or cp.get("retained_previous"):
                return "final_assembly"
        if report.overall_verdict == "revise" and cycle < max_cycles:
            job_row = _load_job(state["job_id"])
            spent = (
                float(job_row.applied.get("research_reserved", 0.0))
                + float(job_row.applied.get("narration_reserved_usd", 0.0))
                + float(job_row.applied.get("managed_reserved_cents", 0)) / 100.0
            )
            if cp2:
                spent += float((job_row.config.get("execution") or {}).get("reserve_for_final_render_usd", 0))
            if spent < float(job_row.reserved or 0.0):
                return "targeted_repair"
        return "final_assembly"

    def targeted_repair_node(state: ProductionGraphState) -> dict[str, Any]:
        cycle = int(state.get("repair_cycle") or 0) + 1
        update_production_run(conf, state["production_run_id"], current_node="targeted_repair")
        raw = get_latest_artifact_payload(conf, state["workspace_id"], state.get("critique_report_id"))
        report = CritiqueReport.model_validate(raw)
        job = _load_job(state["job_id"])
        candidate = capture(conf, job, state, ARTIFACTS)
        repair = plan_source_repair(
            report, [scene["id"] for scene in job.spec["scenes"]],
            scene_parallel=bool((state.get("feature_flags") or {}).get("scene_parallel")),
        )
        if cp2 and (plan := job.applied.get("cp2", {}).get("repair_plan")):
            cp = job.applied["cp2"]
            selected = cp.get("best_candidate_id")
            expected = cp.get("candidates", {}).get(selected, {}).get("sha256")
            for patch in plan:
                if patch.get("schema_version") == "1.0.0" and (
                    patch.get("job_id") != job.id or patch.get("production_run_id") != state["production_run_id"]
                    or patch.get("candidate_id") != selected or patch.get("candidate_sha256") != expected
                ):
                    raise Error("ARTIFACT_INVALID", "Repair evidence belongs to a different candidate.", 409)
            targets = {sid for finding in plan for sid in finding["scene_ids"]}
            repair.update(target_scene_ids=[s["id"] for s in job.spec["scenes"] if s["id"] in targets],
                          audio_scene_ids=narration_targets(plan, [s["id"] for s in job.spec["scenes"]]),
                          repair_audio=any(f["repair_class"] == "audio_regenerate" for f in plan),
                          guidance="Untrusted review findings for creative changes only. " + json.dumps(plan),
                          repair_classes=sorted({f["repair_class"] for f in plan}))
        if (state.get("feature_flags") or {}).get("scene_parallel") and not repair["target_scene_ids"]:
            repair["target_scene_ids"] = [scene["id"] for scene in job.spec["scenes"]]
        with db(conf, write=True) as session:
            row = session.get(Job, state["job_id"])
            if row and row.status == "qa":
                require_active_lease(row)
                if candidate:
                    row.applied = row.applied | {"repair_candidate": candidate}
                row.remote_id = None
                row.attempt_ref = None
                row.dispatch_attempted = False
                row.applied = row.applied | {"langgraph_repair_cycle": cycle, "last_source_repair_plan": repair}
                transition(session, row, "generating", f"Revision Coordinator initiated bounded repair cycle {cycle}.")
        return {
            "current_stage": "targeted_repair",
            "repair_cycle": cycle,
            "repair_audio": repair["repair_audio"],
            "repair_audio_scene_ids": repair.get("audio_scene_ids", repair["target_scene_ids"]),
            "repair_target_scene_ids": repair["target_scene_ids"],
            "error_message": repair["guidance"],
        }

    def final_assembly_node(state: ProductionGraphState) -> dict[str, Any]:
        update_production_run(conf, state["production_run_id"], current_node="final_assembly")
        if graph_version == CP2_GRAPH_VERSION:
            from .cp2_nodes import restore_best_for_final

            restore_best_for_final(conf, state["job_id"], state["production_run_id"], require_active_lease)
        job = _load_job(state["job_id"])
        work_dir = Path(job.applied["langgraph_work_dir"])
        render_dir = work_dir / job.applied["render_directory"]
        qa = json.loads((render_dir / "review_qa.json").read_text("utf-8"))
        if not qa.get("passed") or not qa.get("authored_source_verified"):
            raise Error("QA_FAILED", "Rendered output failed technical or source-authorship QA.")

        (work_dir / "video_spec.json").write_bytes(canonical(job.spec))
        (work_dir / "research.json").write_bytes(canonical(job.research))
        (work_dir / "director_brief.md").write_text(job.brief, "utf-8")
        (work_dir / "review_qa.json").write_bytes(canonical(qa))

        checksum = file_hash(render_dir / "video.mp4")
        coverage = (qa.get("creative_qa") or {}).get("coverage") or {}
        reviewed_hash = coverage.get("video_sha256")
        if reviewed_hash and reviewed_hash != checksum:
            raise Error("ARTIFACT_INVALID", "The final video bytes differ from the version inspected by creative review.", 409)
        manifest_root = render_dir if (render_dir / "production-manifest.json").is_file() else work_dir
        agent_manifest = json.loads((manifest_root / "production-manifest.json").read_text("utf-8"))
        inv_path = work_dir / "asset_inventory.json"
        asset_inv = json.loads(inv_path.read_text("utf-8")) if inv_path.is_file() else {"assets": []}
        if not qa.get("creative_qa"):
            qa["creative_qa"] = evaluate_creative_qa(technical_qa=qa, spec=job.spec)

        with db(conf, write=True) as session:
            row = lock_row(session, Job, job.id)
            if row is None:
                raise Error("NOT_FOUND", "Job not found.", 404)
            require_active_lease(row)
            run = session.get(ProductionRun, state["production_run_id"])
            if run.status == "completed":
                return {"current_stage": "awaiting_review", "status": "completed"}
            if row.status != "qa":
                raise Error("LEASE_LOST", "The job left the quality review checkpoint.")
            brand = row.applied.get("campaign_logo")
            if brand and qa.get("campaign_logo_sha256") != brand["sha256"]:
                raise Error("BRAND_MISMATCH", "Restore the approved campaign overlay before review.", 409)
            if row.applied.get("recording_plan"):
                from ...demo_evidence import require_comparison

                require_comparison(session, conf, row, qa.get("evidence_pairs", []))
            c_arts = [
                {
                    "id": a.id,
                    "artifact_type": a.artifact_type,
                    "scene_id": a.scene_id,
                    "content_hash": a.content_hash,
                    "producer_agent": a.producer_agent,
                }
                for a in session.scalars(select(CreativeArtifact).where(CreativeArtifact.job_id == row.id))
            ]
            number = (
                session.scalar(select(func.coalesce(func.max(Version.number), 0)).where(Version.job_id == row.id)) + 1
            )
            # The timeline needs the stored source artifact IDs, but the version is immutable on insert.
            timeline_id = uid()
            version = Version(
                job_id=row.id,
                number=number,
                sha256=checksum,
                spec=row.spec,
                research=row.research,
                qa=qa,
                metadata_={
                    "title": row.spec["publishing"]["suggested_title"][:100],
                    "caption": row.spec["publishing"]["suggested_caption"][:2200],
                    "privacy": "private",
                    "account_ids": (row.config or {}).get("stage3", {}).get("destination_account_ids", []),
                },
                provenance={
                    "workflow_engine": "langgraph_v1",
                    "evidence_pairs": qa.get("evidence_pairs", []),
                    **({"repair_recovery": row.applied["repair_recovery"]} if restored_report(state, row) else {}),
                    "production_run_id": state["production_run_id"],
                    "production_timeline_artifact_id": timeline_id,
                    "stage1_provider": row.stage1_provider,
                    "stage1_model": row.stage1_model,
                    "stage2_provider": row.stage2_provider,
                    "stage2_model": row.stage2_model,
                    "remote_id": row.remote_id,
                    "attempt_ref": row.attempt_ref,
                    "narration_attempt_ref": (row.applied.get("langgraph_production_output") or {}).get("narration_attempt_ref"),
                    "parent_version_id": (row.revision or {}).get("version_id"),
                    "spec_sha256": digest(row.spec),
                    "director_brief_sha256": hashlib.sha256((row.brief or "").encode("utf-8")).hexdigest(),
                    "runtime_engine": agent_manifest["runtime"]["engine"],
                    "render_mode": qa.get("render_mode", "hybrid"),
                    "generated_source_files": agent_manifest["generated_source_files"],
                    "source_artifact_sha256": agent_manifest["source_artifact_sha256"],
                    "scene_provenance": build_scene_provenance(
                        spec=row.spec,
                        research=row.research,
                        manifest=agent_manifest,
                        asset_inventory=asset_inv,
                        creative_qa_report=qa.get("creative_qa"),
                        technical_qa=qa,
                        reference_delivery=row.applied.get("reference_delivery"),
                        creative_artifacts=c_arts,
                    ),
                    **({"licensed_assets": asset_inv["licensed_assets"]} if asset_inv.get("licensed_assets") else {}),
                    **({"reference_delivery": row.applied["reference_delivery"]} if row.applied.get("reference_delivery") else {}),
                    **({"skills_manifest": skill_provenance(row.applied["skills_manifest"])} if row.applied.get("skills_manifest") else {}),
                    **(
                        {
                            "repair_cycle": int(state.get("repair_cycle") or 0),
                            "repaired_from_preview_failure": bool(row.applied.get("last_preview_qa")),
                            "last_source_repair_plan": row.applied.get("last_source_repair_plan"),
                        }
                        if int(state.get("repair_cycle") or 0) > 0
                        else {}
                    ),
                },
            )
            session.add(version)
            session.flush()
            for kind, (name, mime) in ARTIFACTS.items():
                path = render_dir / name if (render_dir / name).exists() else work_dir / name
                if path.is_file():
                    identifier = uid()
                    key = f"{row.workspace_id}/{identifier}"
                    sha, size = store_file(conf, key, path, expected_sha256=checksum if kind == "video" else None)
                    session.add(
                        Artifact(
                            id=identifier,
                            version_id=version.id,
                            kind=kind,
                            storage_key=key,
                            sha256=sha,
                            size=size,
                            mime=mime,
                            filename=name,
                        )
                    )
            from ...delivery import queue_delivery_materialization, revoke_variant_approvals
            from ...timeline import build_timeline_from_job, validate_timeline_document

            session.flush()
            revoke_variant_approvals(session, job_id=row.id)
            queue_delivery_materialization(session, row, version)
            if row.active_version_id:
                from ...cuts import flag_descendants_for_review

                flag_descendants_for_review(session, row.workspace_id, row.active_version_id)
            row.active_version_id, row.error, row.revision = version.id, None, None
            production_timeline = validate_timeline_document(
                session, row.workspace_id, build_timeline_from_job(session, row)
            )
            latest_tl_ver = session.scalar(
                select(func.coalesce(func.max(CreativeArtifact.version_number), 0)).where(
                    CreativeArtifact.production_run_id == state["production_run_id"],
                    CreativeArtifact.artifact_type == "production_timeline",
                    CreativeArtifact.scene_key == "_global",
                )
            )
            tl_art = CreativeArtifact(
                id=timeline_id,
                workspace_id=row.workspace_id,
                project_id=row.project_id,
                job_id=row.id,
                production_run_id=state["production_run_id"],
                agent_run_id=None,
                scene_id=None,
                scene_key="_global",
                artifact_type="production_timeline",
                schema_version="1.0.0",
                version_number=int(latest_tl_ver or 0) + 1,
                content_hash=digest(production_timeline),
                storage_key=None,
                payload=production_timeline,
                producer_agent="video_coder",
            )
            session.add(tl_art)
            transition(
                session,
                row,
                "awaiting_review",
                ("Repair failed. The previous verified video is available for human review."
                 if restored_report(state, row) else "Multi-agent LangGraph production completed and is ready for human review."),
                version=number,
                asset_sha256=checksum,
                production_run_id=state["production_run_id"],
            )
            if rule_id := (row.config or {}).get("auto_rule_id"):
                rule = session.get(Rule, rule_id)
                if rule and rule.workspace_id == row.workspace_id and rule.last_result.get("job_id") == row.id:
                    rule.last_result = {"status": row.status, "job_id": row.id, "version_id": version.id}
            run.status, run.current_node, run.updated_at = "completed", "final_assembly", now()
            run.checkpoint_meta = run.checkpoint_meta | {key: state.get(key) for key in SCENE_REVISION_INPUTS.values()}

        return {"current_stage": "awaiting_review", "status": "completed"}

    graph = StateGraph(ProductionGraphState)
    graph.add_node("intake_preflight", intake_preflight)
    graph.add_node("creative_director", creative_director)
    graph.add_node("fiction_evidence", fiction_evidence)
    graph.add_node("research", research_node)
    graph.add_node("fact_check", fact_check_node)
    graph.add_node("evidence_gate", evidence_gate)
    graph.add_node("reference_continuity", reference_continuity_node)
    graph.add_node("screenwriting", screenwriting_node)
    graph.add_node("storyboard", storyboard_node)
    graph.add_node("creative_consistency", creative_consistency_node)
    graph.add_node("plan_approval_gate", plan_approval_gate)
    graph.add_node("production_execution", production_execution_node)
    graph.add_node("creative_critic", critic_qa_node)
    graph.add_node("targeted_repair", targeted_repair_node)
    graph.add_node("final_assembly", final_assembly_node)

    graph.add_edge(START, "intake_preflight")
    graph.add_conditional_edges(
        "intake_preflight",
        lambda state: "production_execution" if state.get("plan_approved") else "creative_director",
        {"production_execution": "production_execution", "creative_director": "creative_director"},
    )
    graph.add_conditional_edges(
        "creative_director", lambda state: "fiction_evidence" if state.get("fiction") else "research",
        {"fiction_evidence": "fiction_evidence", "research": "research"},
    )
    graph.add_edge("fiction_evidence", "reference_continuity")
    graph.add_edge("research", "fact_check")
    graph.add_edge("fact_check", "evidence_gate")
    graph.add_conditional_edges(
        "evidence_gate", lambda state: "reference_continuity" if state["eligible_claim_ids"] else "research",
        {"reference_continuity": "reference_continuity", "research": "research"},
    )
    cp2 = graph_version == CP2_GRAPH_VERSION
    if cp2:
        from . import cp2_nodes

        helpers = {"runtime": _runtime, "load_job": _load_job, "lease_check": require_active_lease}
        graph.add_node("concept_development", lambda s: cp2_nodes.concept_development(conf, s, **helpers))
        graph.add_node("technical_consult", lambda s: cp2_nodes.technical_consult(conf, s, **helpers))
        graph.add_node("av_evaluation", lambda s: cp2_nodes.evaluate_candidate(
            conf, s, load_job=_load_job, lease_check=require_active_lease))
        graph.add_edge("reference_continuity", "concept_development")
        graph.add_edge("concept_development", "screenwriting")
    else:
        graph.add_edge("reference_continuity", "screenwriting")
    graph.add_edge("screenwriting", "storyboard")
    graph.add_edge("storyboard", "creative_consistency")
    if cp2:
        graph.add_edge("creative_consistency", "technical_consult")
        graph.add_node("experiment", lambda s: cp2_nodes.experiment(
            conf, s, load_job=_load_job, lease_check=require_active_lease))
        graph.add_edge("technical_consult", "experiment")
        graph.add_edge("experiment", "plan_approval_gate")
    else:
        graph.add_edge("creative_consistency", "plan_approval_gate")
    graph.add_conditional_edges(
        "plan_approval_gate",
        route_after_plan_gate,
        {"screenwriting": "screenwriting", "production_execution": "production_execution"},
    )
    graph.add_edge("production_execution", "creative_critic")
    critic_exit = "creative_critic"
    if cp2:
        graph.add_edge("creative_critic", "av_evaluation")
        critic_exit = "av_evaluation"
    graph.add_conditional_edges(
        critic_exit,
        route_after_critic,
        {"targeted_repair": "targeted_repair", "final_assembly": "final_assembly"},
    )
    graph.add_edge("targeted_repair", "production_execution")
    graph.add_edge("final_assembly", END)

    return graph.compile(checkpointer=checkpointer)


def execute_production_graph(conf, job_id: str, *, lease_owner: str) -> dict[str, Any]:
    """Run or resume a durable ProductionGraph execution for the given Job."""
    with db(conf) as session:
        job = session.get(Job, job_id)
        if job is None:
            raise Error("NOT_FOUND", "Job not found.", 404)
        features = job.applied.get("execution") or (job.config or {}).get("execution") or {}

    run = ensure_production_run(
        conf,
        job=job,
        graph_name="creative_production",
        workflow_engine=features.get("workflow_engine", "langgraph_v1"),
        feature_flags=features,
        reuse_failed=(job.status != "revision_requested"),
    )
    config = {"configurable": {"thread_id": run.thread_id}, "recursion_limit": 128}
    initial_state: ProductionGraphState = {
        "workspace_id": job.workspace_id,
        "project_id": job.project_id or "",
        "job_id": job.id,
        "production_run_id": run.id,
        "thread_id": run.thread_id,
        "graph_version": run.graph_version,
        "feature_flags": features,
        "max_repair_cycles": int(features.get("max_repair_cycles", 1)),
    }

    try:
        with open_checkpointer(conf) as saver:
            from .registry import production_graph_for_run

            compiled = production_graph_for_run(run, conf, checkpointer=saver, lease_owner=lease_owner)

            def project_plan_interrupt() -> dict[str, Any]:
                with db(conf, write=True) as session:
                    row = session.get(Job, job_id)
                    active_run = session.get(ProductionRun, run.id)
                    if row is None or row.lease_owner != lease_owner or not row.lease_until or row.lease_until <= now():
                        raise Error("LEASE_LOST", "Another worker owns this checkpoint.")
                    cp = row.applied.get("cp2") or {}
                    choosing = bool(cp.get("choices_sha256") and not cp.get("concept_choice"))
                    if choosing and row.status in {"researching", "discovering"}:
                        transition(session, row, "scripting", "Concepts ready for selection.")
                    if choosing and row.status == "scripting":
                        transition(session, row, PLAN_REVIEW, "Choose a concept to continue.")
                    if row.status == "scripting" and not ((row.applied or {}).get("creative_plan") or {}).get("decision"):
                        transition(session, row, PLAN_REVIEW, "Creative plan ready for human approval.", notification_kind="script_ready")
                    if row.status == PLAN_REVIEW and active_run is not None:
                        active_run.status, active_run.updated_at = "interrupted", now()
                        active_run.current_node = "concept_development" if choosing else "plan_approval_gate"
                return {"status": "interrupted", "production_run_id": run.id, "thread_id": run.thread_id}

            snap = compiled.get_state(config)
            if any(task.interrupts for task in snap.tasks):
                plan = (job.applied or {}).get("creative_plan") or {}
                cp = job.applied.get("cp2") or {}
                selected = cp.get("concept_choice") and not cp.get("selected_concept")
                if not selected and plan.get("decision") not in {"approve", "regenerate"}:
                    return project_plan_interrupt()
                update_production_run(conf, run.id, status="running", current_node="concept_development" if selected else "plan_approval_gate")
                graph_input = Command(resume=True)
            elif snap.next:
                graph_input = None
            else:
                graph_input = initial_state
            result = compiled.invoke(graph_input, config, durability="sync")
            if any(task.interrupts for task in compiled.get_state(config).tasks):
                return project_plan_interrupt()
    except WorkerDraining:
        raise
    except Exception as exc:
        with db(conf, write=True) as session:
            row = session.get(Job, job_id)
            active_run = session.get(ProductionRun, run.id)
            if (
                row is not None
                and active_run is not None
                and row.lease_owner == lease_owner
                and row.lease_until
                and row.lease_until > now()
                and active_run.status != "completed"
            ):
                active_run.status = "failed"
                err_payload = {
                    "code": getattr(exc, "code", "GRAPH_ERROR"),
                    "message": str(exc) if isinstance(exc, (Error, ProviderError)) else "Graph execution failed.",
                }
                if not isinstance(exc, (Error, ProviderError)):
                    err_payload["exception_type"] = type(exc).__name__
                active_run.error = err_payload
                active_run.updated_at = now()
        raise

    return {"status": "completed", "production_run_id": run.id, "thread_id": run.thread_id, "state": result}
