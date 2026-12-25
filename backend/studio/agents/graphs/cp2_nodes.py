"""Graph 3.0.0 nodes: concept development, technical consultation with runtime lock, and candidate evaluation with
fenced best-candidate selection. Wired into ``build_production_graph`` only for graph_version 3.0.0; historical
versions keep their frozen topology and request keys."""

from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path
from typing import Any

from langgraph.types import interrupt

from ...contracts import Error
from ...db import Job, db, lock_row
from ...runtime_adapters import available_runtimes, commit_runtime
from ...storage import file_hash
from ..services.artifact_store import save_creative_artifact
from ..services.run_manager import update_production_run
from ..services.scene_scheduler import get_latest_artifact_payload
from ..specialists import concepts as concept_specialist


def _cp2(job: Job) -> dict:
    return (job.applied or {}).get("cp2") or {}


def _policy(job: Job) -> dict:
    execution = (job.config or {}).get("execution") or {}
    return {"preset": execution.get("quality_preset", "balanced"), "concepts": execution.get("concepts"),
            "mode": execution.get("mode") or (job.config or {}).get("mode") or "autonomous",
            "av_evaluator": execution.get("av_evaluator"), "max_repair_cycles": int(execution.get("max_repair_cycles", 1)),
            "reserve_for_final_render_usd": float(execution.get("reserve_for_final_render_usd", 0))}


def _save_cp2(conf, job_id: str, lease_check, **values) -> None:
    with db(conf, write=True) as session:
        row = lock_row(session, Job, job_id)
        lease_check(row)
        row.applied = row.applied | {"cp2": (_cp2(row) | values)}


def concept_development(conf, state, *, runtime, load_job, lease_check) -> dict[str, Any]:
    update_production_run(conf, state["production_run_id"], current_node="concept_development")
    job = load_job(state["job_id"])
    existing = _cp2(job)
    if existing.get("selected_concept"):
        return {"current_stage": "concept_selected"}
    policy = _policy(job)
    rt = runtime(state)
    research = get_latest_artifact_payload(conf, state["workspace_id"], state.get("evidence_ledger_id")) if state.get(
        "evidence_ledger_id") else {}
    references = get_latest_artifact_payload(conf, state["workspace_id"], state.get("reference_spec_id")) if state.get(
        "reference_spec_id") else {}
    if existing.get("concepts"):
        concepts, assessments = existing["concepts"], existing["assessments"]
    else:
        concept_id, concepts = concept_specialist.develop_concepts(conf, rt, job, research=research, references=references,
                                                                   model_policy=state["model_policy"], policy=policy)
        if len(concepts) > 1:
            _review_id, assessments = concept_specialist.critique_concepts(
                conf, rt, job, concepts, model_policy=state["model_policy"], concept_artifact_id=concept_id)
        else:  # Fast preset: one concept still gets a recorded, explicitly single-candidate decision
            assessments = [{"concept_id": concepts[0]["id"], "hook": 3, "originality": 3, "payoff": 3, "evidence": 3,
                            "feasibility": 3, "viewing_experience": 3, "strongest_objection": "Single-concept preset; no alternatives reviewed."}]
        _save_cp2(conf, job.id, lease_check, concepts=concepts, assessments=assessments)
    budget = float(job.reserved or 0) or 1e9
    decision = concept_specialist.select_concept(concepts, assessments, budget_usd=budget, mode=policy["mode"],
                                                 user_choice=existing.get("concept_choice"))
    if decision["status"] == "awaiting_user_choice":
        from ...contracts import digest

        _save_cp2(conf, job.id, lease_check, choices_sha256=digest(concepts),
                  feasible_ids=[r["concept_id"] for r in decision["ranking"] if r["feasible"]])
        interrupt({"kind": "concept_choice", "job_id": job.id, "ranking": decision["ranking"],
                   "recommended": decision["recommended"]})
        raise Error("DECISION_REQUIRED", "Choose a concept to continue.", 409)
    if decision["status"] == "replan_required":
        raise Error("CONCEPT_INFEASIBLE", decision["reason"], 409)
    chosen = next(c for c in concepts if c["id"] == decision["selected"])
    record = save_creative_artifact(conf, workspace_id=job.workspace_id, project_id=job.project_id, job_id=job.id,
                                    production_run_id=state["production_run_id"], agent_run_id=None, artifact_type="concept_selection",
                                    payload={"schema_version": "1.0.0", **decision, "concept": chosen}, producer_agent="director")
    _save_cp2(conf, job.id, lease_check, selected_concept=chosen, concept_selection_id=record.id)
    return {"current_stage": "concept_selected"}


def technical_consult(conf, state, *, runtime, load_job, lease_check) -> dict[str, Any]:
    update_production_run(conf, state["production_run_id"], current_node="technical_consult")
    job = load_job(state["job_id"])
    cp2 = _cp2(job)
    if cp2.get("committed_runtime"):
        return {"current_stage": "runtime_committed"}
    available = available_runtimes()
    supported = {"web_canvas", "python_frame"}
    model = (job.applied.get("model_selection") or job.config).get("stage2", {})
    override = (job.applied.get("agent_model_policy") or {}).get("video_coder") or {}
    provider = job.stage2_provider or override.get("provider") or model.get("provider")
    if provider in {"openai_agents", "claude_managed"} and (
        job.config.get("stage2") or {}
    ).get("execution_mode", "hybrid") == "hybrid":
        supported.add("webgl_three_gsap")
        from ...media.motion import isolated_runtime
        if any(available[k].available for k in ("manim", "remotion")) and isolated_runtime():
            supported.update({"manim", "remotion"})
    execution = (job.applied or {}).get("execution") or {}
    if (job.config.get("production_profile") or {}).get("kind") == "long":
        from ...production_profiles import CHAPTER_RUNTIMES

        supported.intersection_update(CHAPTER_RUNTIMES)
    if execution.get("scene_parallel"):
        supported.difference_update({"manim", "remotion"})
    if required := execution.get("required_runtime"):
        supported.intersection_update({required})
        if required not in supported or not available[required].available:
            raise Error("UNSUPPORTED_CAPABILITY", f"Required renderer {required} is unavailable.", 409)
    probes = {k: {"available": v.available, "detail": v.detail} for k, v in available.items() if k in supported}
    inventory = [{"asset_id": o.get("asset_id"), "mime": o.get("mime"), "role": o.get("role")}
                 for o in (job.applied or {}).get("reference_observations", [])]
    plan_id, plan = concept_specialist.technical_consultation(conf, runtime(state), job, concept=cp2.get("selected_concept") or {},
                                                              asset_inventory=inventory, runtime_probes=probes,
                                                              model_policy=state["model_policy"])
    if plan["blocked_assets"]:
        raise Error("ASSET_UNAVAILABLE", "Required assets cannot be delivered: " + ", ".join(plan["blocked_assets"][:5]), 409)
    committed = commit_runtime(plan, {k: available[k] for k in probes})
    _save_cp2(conf, job.id, lease_check, runtime_plan_id=plan_id, committed_runtime=committed,
              technical_challenges=plan["challenges_to_brief"])
    return {"current_stage": "runtime_committed"}


def evaluate_candidate(conf, state, *, load_job, lease_check) -> dict[str, Any]:
    """Register the rendered candidate, attach the best available evidence, and move the fenced best pointer."""
    from sqlalchemy import select

    from ...connections import resolve
    from ...evaluation import selection, technical
    from ...evaluation.av_provider import frame_fallback_review, targeted_windows
    from ...evaluation.dispatch import evaluate_once, verified_av_duration

    update_production_run(conf, state["production_run_id"], current_node="av_evaluation")
    job = load_job(state["job_id"])
    work_dir = Path(job.applied["langgraph_work_dir"])
    render_dir = work_dir / job.applied["render_directory"]
    video = render_dir / "video.mp4"
    qa_bytes = (render_dir / "review_qa.json").read_bytes()
    qa = json.loads(qa_bytes)
    if not video.is_file() and (job.applied.get("langgraph_production_output") or {}).get("preview_failed"):
        _save_cp2(conf, job.id, lease_check, repair_plan=[], native_findings=False, retained_previous=False)
        return {"current_stage": "av_evaluation"}
    digest = file_hash(video)
    reviewed = _review_files(render_dir)
    if reviewed.get("review_qa.json") != hashlib.sha256(qa_bytes).hexdigest():
        raise Error("ARTIFACT_INVALID", "The review report changed.", 409)
    with db(conf) as session:
        previous = session.scalar(select(selection.ProductionCandidate).where(
            selection.ProductionCandidate.production_run_id == state["production_run_id"],
            selection.ProductionCandidate.video_storage_key == str(render_dir)))
        if previous:
            if previous.video_sha256 != digest:
                raise Error("ARTIFACT_INVALID", "Candidate changed after evaluation.", 409)
            parent = selection.best(session, state["production_run_id"])
            return {"current_stage": "av_evaluation", "best_candidate_id": parent.id if parent else None}
    measured = verified_av_duration(qa)
    duration = measured or float((qa.get("analysis") or {}).get("duration") or job.spec.get("duration_target_seconds") or 1)
    scenes = [{"id": s["id"], "start_seconds": float(s["start_seconds"]), "end_seconds": float(s["end_seconds"])}
              for s in job.spec.get("scenes", [])]
    policy = _policy(job)
    review = None
    limitation = "Native audiovisual evaluator not authorized or unavailable."
    evaluator_cfg = policy.get("av_evaluator") or {}
    if measured is None and evaluator_cfg.get("authorized") is True:
        limitation = "Native review skipped because decoded audio and video coverage could not be verified."
    elif evaluator_cfg.get("provider") == "gemini" and evaluator_cfg.get("authorized") is True:
        with db(conf) as session:
            provider, _, creds = resolve(session, conf, job.workspace_id,
                                         {"provider": "gemini", "connection_id": evaluator_cfg.get("connection_id")}, "research")
            creds = creds if provider == "gemini" else None
        if creds:
            with tempfile.TemporaryDirectory(prefix="avs-review-") as folder:
                audio = Path(folder) / "mix.wav"
                decoded = technical.extract_review_audio(video, audio, duration)
                review, limitation = evaluate_once(
                    conf, job.id, state["production_run_id"], lease_check, creds, policy, video=video,
                    audio=audio if decoded else None, candidate_sha256=digest, duration=duration,
                    scenes=scenes, windows=targeted_windows(duration, qa.get("analysis") or {}, scenes))
    if review is None:
        report = (qa.get("creative_qa") or {})
        times = [float(s.get("time_seconds", 0)) for s in (report.get("coverage") or {}).get("samples", [])] or [0.0]
        review = frame_fallback_review(digest, duration, times, [], {}, limitation)
    evidence = [scene | {key: original[key] for key in ("intended_hold", "intentional_repeat") if key in original}
                | {"speech_expected": bool(original.get("narration") and job.applied.get("render", {}).get("narration"))}
                for scene, original in zip(scenes, job.spec.get("scenes", []))]
    if qa.get("passed") and qa.get("authored_source_verified"):
        evidence, limitation = technical.measure_scenes(video, evidence, duration, qa.get("audio_info") or {})
        if limitation:
            review.limitations.append(limitation)
    review = technical.supplement(review, qa.get("analysis") or {}, evidence)
    with db(conf, write=True) as session:
        row = lock_row(session, Job, job.id)
        lease_check(row)

        parent = selection.best(session, state["production_run_id"])
        previous = session.scalar(select(selection.ProductionCandidate).where(
            selection.ProductionCandidate.production_run_id == state["production_run_id"],
            selection.ProductionCandidate.video_storage_key == str(render_dir)))
        if previous:
            if previous.video_sha256 != digest:
                raise Error("ARTIFACT_INVALID", "Candidate changed after evaluation.", 409)
            return {"current_stage": "av_evaluation", "best_candidate_id": parent.id if parent else None}
        repair_targets = [
            {k: patch[k] for k in ("candidate_sha256", "window", "scene_ids", "criterion")}
            for patch in _cp2(row).get("repair_plan", [])
            if parent and patch.get("candidate_id") == parent.id and patch.get("severity") in {"major", "critical"}
        ]
        source_root = render_dir if (render_dir / "production-manifest.json").is_file() else work_dir
        candidate = selection.register_candidate(
            session, workspace_id=job.workspace_id, production_run_id=state["production_run_id"], job_id=job.id,
            video_sha256=digest, source_manifest_sha256=hashlib.sha256((source_root / "production-manifest.json").read_bytes()).hexdigest(),
            runtime=(_cp2(row).get("committed_runtime") or {}).get("runtime", "web_canvas"),
            scene_hashes={s["scene_id"]: s["visual_sha256"] for s in (qa.get("motion_render") or {}).get("scenes", [])},
            technical_qa={"review_files": reviewed, "repair_targets": repair_targets,
                          "passed": bool(qa.get("passed")) and bool(qa.get("authored_source_verified")),
                          "rights_blockers": qa.get("rights_blockers") or [], "security_blockers": qa.get("security_blockers") or []},
            parent_id=parent.id if parent else None, video_storage_key=str(render_dir))
        selection.attach_review(session, candidate, review)
        pointer = session.get(selection.BestCandidatePointer, state["production_run_id"])
        decision = selection.select_best(session, production_run_id=state["production_run_id"], challenger_id=candidate.id,
                                         expected_fence=pointer.fence if pointer else None)
        candidate.technical_qa = candidate.technical_qa | {"selection_reason": decision.reason}
        best = selection.best(session, state["production_run_id"])
        from ...finance import production_headroom_usd

        committed = (float(row.applied.get("research_reserved", 0)) + float(row.applied.get("narration_reserved_usd", 0))
                     + float(row.applied.get("managed_reserved_cents", 0)) / 100)
        retained = best is not None and best.id != candidate.id
        plan = [] if retained else selection.plan_repairs(
            review, remaining_budget_usd=production_headroom_usd(session, row, committed),
            reserve_usd=policy["reserve_for_final_render_usd"],
            cost_per_class={f.repair_class: max(0.01, float(row.applied.get("managed_budget_cents", 100)) / 100)
                            for f in review.findings},
            rounds_used=int(state.get("repair_cycle") or 0), max_rounds=policy["max_repair_cycles"])
        for patch in plan:
            start, end = patch["window"]
            affected = [s["id"] for s in scenes if s["start_seconds"] < end and s["end_seconds"] > start]
            if patch["scene_ids"] and not set(patch["scene_ids"]).issubset(affected):
                patch["unsupported"] = True
                continue
            patch.update(job_id=row.id, production_run_id=state["production_run_id"], candidate_id=candidate.id,
                         scene_ids=patch["scene_ids"] or affected)
        plan = [patch for patch in plan if not patch.get("unsupported") and patch["scene_ids"]]
        candidates = {**_cp2(row).get("candidates", {}), candidate.id: {
            "sha256": digest, "full_av_review": review.full_av_review, "limitations": review.limitations,
            "reason": decision.reason, "repair_plan": plan}}
        row.applied = row.applied | {"cp2": _cp2(row) | {
            "repair_plan": plan, "native_findings": bool(review.findings), "retained_previous": retained,
            "candidates": candidates,
            "best_candidate_id": best.id if best else None, "last_selection": decision.reason,
            "evaluation_coverage": {"full_av_review": review.full_av_review, "limitations": review.limitations}}}
    from ..events import emit_graph_event
    emit_graph_event(conf, job_id=job.id, production_run_id=state["production_run_id"], stage="qa",
                     display_title="Previous cut retained" if retained else "Candidate evaluated",
                     summary=("Full audiovisual review." if review.full_av_review else "Limited media review.") +
                             (f" {len(plan)} repair instructions within budget." if plan else " No further patch scheduled."),
                     extra={"candidate_id": candidate.id, "selection": decision.reason,
                            "full_av_review": review.full_av_review})
    return {"current_stage": "av_evaluation", "best_candidate_id": best.id if best else None}


def _review_files(render_dir):
    bound = {}
    for name in ("review_qa.json", "qa.json", "project.zip", "render_manifest.json", "thumbnail.jpg", "captions.vtt",
                 "production-manifest.json", "agent_project.zip", "program-plan.json"):
        path = render_dir / name
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise Error("ARTIFACT_INVALID", "Unexpected candidate artifact type.", 409)
        if path.is_file():
            bound[name] = file_hash(path)
    return bound


def restore_best_for_final(conf, job_id: str, production_run_id: str, lease_check) -> None:
    """If a later valid repair was worse, final assembly uses the stronger retained candidate."""
    from ...evaluation import selection

    with db(conf, write=True) as session:
        row = lock_row(session, Job, job_id)
        lease_check(row)
        best = selection.best(session, production_run_id)
        if best is None or not best.video_storage_key:
            raise Error("QA_FAILED", "No candidate cleared the mandatory gates.", 409)
        render_dir = Path(best.video_storage_key)
        bound = best.technical_qa.get("review_files")
        if bound is not None and bound != _review_files(render_dir):
            raise Error("ARTIFACT_INVALID", "Retained candidate artifacts changed after evaluation.", 409)
        if file_hash(render_dir / "video.mp4") != best.video_sha256:
            raise Error("ARTIFACT_INVALID", "The retained best candidate changed on disk.", 409)
        source_dir = render_dir if (render_dir / "production-manifest.json").is_file() else render_dir.parent
        source = source_dir / "production-manifest.json"
        if hashlib.sha256(source.read_bytes()).hexdigest() != best.source_manifest_sha256:
            raise Error("ARTIFACT_INVALID", "Retained candidate source manifest changed.", 409)
        manifest = json.loads(source.read_bytes())
        if file_hash(source_dir / "agent_project.zip") != manifest["source_artifact_sha256"]:
            raise Error("ARTIFACT_INVALID", "Retained candidate source changed.", 409)
        row.attempt_ref, row.remote_id = render_dir.parent.name, manifest["remote_session_id"]
        previous = row.applied.get("repair_candidate") or {}
        if previous.get("attempt") == row.attempt_ref:
            row.applied = row.applied | {"langgraph_production_output": previous["output"]}
        row.applied = row.applied | {"langgraph_work_dir": str(render_dir.parent), "render_directory": render_dir.name}


def experiment(conf, state, *, load_job, lease_check):
    """Try one caption layout locally when a long opening creates legibility risk."""
    from PIL import ImageFont
    from sqlalchemy import select

    from ...contracts import digest
    from ...db import Experiment, now
    from ...finance import production_headroom_usd

    job = load_job(state["job_id"])
    policy = _policy(job)
    concept = _cp2(job).get("selected_concept") or {}
    opening = str(concept.get("opening_event") or "")[:500]
    execution = job.config.get("execution") or {}
    limit = int(execution.get("max_parallel_experiments", 1))
    if policy["preset"] == "fast" or len(opening) < 28 or limit < 1:
        return {"current_stage": "prototype_skipped"}
    ratio = job.config.get("aspect_ratio", "9:16")
    key = digest([opening, ratio, concept.get("id"), "caption-layout-v1"])
    run = state["production_run_id"]
    # Every transition commits independently. Replay resumes the last durable state.
    while True:
        with db(conf, write=True) as session:
            row = lock_row(session, Job, job.id)
            lease_check(row)
            record = session.scalar(select(Experiment).where(Experiment.production_run_id == run,
                                                              Experiment.experiment_key == key))
            if record is None:
                running = session.scalars(select(Experiment).where(Experiment.production_run_id == run,
                    Experiment.status.in_(["RESERVED", "RUNNING"]))).all()
                if len(running) >= limit or production_headroom_usd(session, row) <= policy["reserve_for_final_render_usd"]:
                    return {"current_stage": "prototype_skipped"}
                session.add(Experiment(workspace_id=row.workspace_id, production_run_id=run, experiment_key=key,
                    kind="caption_layout", concept_id=concept.get("id"), input_hash=key, policy_hash=digest(policy),
                    status="PLANNED", cost_usd=0, output_refs=[], evaluation_refs=[]))
                continue
            if record.status == "PLANNED":
                record.status = "RESERVED"
            elif record.status == "RESERVED":
                record.status = "RUNNING"
            elif record.status == "RUNNING":
                width = 288 if ratio == "9:16" else 512
                font = ImageFont.load_default(size=22)
                lines = [""]
                for word in opening.split():
                    proposed = (lines[-1] + " " + word).strip()
                    if lines[-1] and font.getlength(proposed) > width:
                        lines.append(word)
                    else:
                        lines[-1] = proposed
                record.output_refs = [{"lines": lines, "safe_width": width, "font_px": 22,
                                       "widest": max(font.getlength(line) for line in lines)}]
                record.status = "VERIFIED"
            elif record.status == "VERIFIED":
                layout = record.output_refs[0]
                fits = len(layout["lines"]) <= 2 and layout["widest"] <= layout["safe_width"]
                record.evaluation_refs = [{"fits_two_lines": fits}]
                record.status = "EVALUATED"
            elif record.status == "EVALUATED":
                record.status = "SELECTED" if record.evaluation_refs[0]["fits_two_lines"] else "REJECTED"
                record.disposition = record.status.lower()
                row.applied = row.applied | {"cp2": _cp2(row) | {"opening_layout": {
                    "experiment_id": record.id, "status": record.status, **record.output_refs[0]}}}
            else:
                return {"current_stage": "prototype_complete"}
            record.updated_at = now()
