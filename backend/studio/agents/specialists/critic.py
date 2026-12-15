"""Film Critic / Creative QA Agent and Revision Coordinator."""

from __future__ import annotations

import base64
import json
import subprocess
import time
from pathlib import Path
from typing import Any

from ...contracts import digest
from ...creative_qa import evaluate_creative_qa
from ...db import Job
from ...media.audio import child_env
from ..contracts import ContinuityBible, CreativeBible, CritiqueFinding, CritiqueReport, ShotPlan
from ..events import emit_graph_event
from ..runtime import AgentRuntime
from ..services.artifact_store import save_creative_artifact


def _extract_sample_frames(video_path: Path, shot_plan: ShotPlan) -> list[dict[str, str]]:
    """Sample shot midpoints across the rendered timeline, within a fixed vision budget."""
    if not video_path.is_file():
        return []
    shots = sorted(shot_plan.shots, key=lambda shot: shot.start_frame)
    count = min(6, len(shots))
    indexes = [round(i * (len(shots) - 1) / (count - 1)) for i in range(count)] if count > 1 else [0]
    frames = []
    for index in indexes:
        shot = shots[index]
        seconds = (shot.start_frame + shot.duration_frames // 2) / shot_plan.fps
        try:
            proc = subprocess.run(
                [
                    "ffmpeg", "-nostdin", "-v", "error", "-ss", f"{seconds:.6f}",
                    "-i", str(video_path), "-map", "0:v:0", "-an", "-frames:v", "1",
                    "-vf", "scale=512:512:force_original_aspect_ratio=decrease",
                    "-f", "image2pipe", "-vcodec", "png", "-threads", "1", "pipe:1",
                ],
                stdin=subprocess.DEVNULL, capture_output=True, env=child_env(), timeout=8, check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if proc.returncode == 0 and 0 < len(proc.stdout) <= 2 * 1024 * 1024:
            frames.append({
                "asset_id": f"render_frame_{index + 1}",
                "description": f"At {seconds:.3f}s, planned shot {shot.shot_id}, scene {shot.scene_id}.",
                "sample_seconds": f"{seconds:.6f}",
                "shot_id": shot.shot_id,
                "scene_id": shot.scene_id,
                "image_url": f"data:image/png;base64,{base64.b64encode(proc.stdout).decode('ascii')}",
            })
    return frames


def _critique_schema(sample_ids=()) -> dict[str, Any]:
    schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["overall_verdict", "subjective_judgments", "affected_scene_ids"],
        "properties": {
            "overall_verdict": {"type": "string", "enum": ["pass", "revise", "human_review_required"]},
            "affected_scene_ids": {"type": "array", "items": {"type": "string"}},
            "subjective_judgments": {
                "type": "array",
                "maxItems": 8,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["issue_id", "severity", "affected_scene_ids", "summary", "evidence", "proposed_repair", "repair_route"],
                    "properties": {
                        "issue_id": {"type": "string", "minLength": 1},
                        "severity": {"type": "string", "enum": ["critical", "warning", "info"]},
                        "affected_scene_ids": {"type": "array", "items": {"type": "string"}},
                        "summary": {"type": "string", "minLength": 5},
                        "evidence": {"type": "string", "minLength": 5},
                        "proposed_repair": {"type": "string"},
                        "repair_route": {"type": "string", "enum": ["none", "deterministic", "audio", "source_code", "scene_regenerate"]},
                    },
                },
            },
        },
    }
    if sample_ids:
        finding = schema["properties"]["subjective_judgments"]["items"]
        finding["required"].append("sample_ids")
        finding["properties"]["sample_ids"] = {
            "type": "array", "minItems": 1, "maxItems": len(sample_ids),
            "items": {"type": "string", "enum": list(sample_ids)},
        }
    return schema


def run_film_critic(
    conf,
    *,
    runtime: AgentRuntime,
    job: Job,
    technical_qa: dict[str, Any],
    video_path: Path,
    creative_bible: CreativeBible,
    continuity: ContinuityBible,
    shot_plan: ShotPlan,
    model_policy: dict[str, Any],
    repair_cycle: int = 0,
    max_repair_cycles: int = 1,
    enable_multimodal: bool = False,
) -> tuple[str, CritiqueReport]:
    """Evaluate technical QA + rendered frames, separating objective facts from subjective judgments."""
    started = time.monotonic()
    deterministic_cqa = evaluate_creative_qa(technical_qa=technical_qa, spec=job.spec)

    objective_failures: list[CritiqueFinding] = []
    evidence_failures: list[CritiqueFinding] = []
    subjective_judgments: list[CritiqueFinding] = []
    affected_scenes: set[str] = set()

    if not technical_qa.get("passed"):
        errors_text = " ".join(str(e) for e in (technical_qa.get("errors") or []))
        is_preview = bool(technical_qa.get("preview_failed"))
        is_audio = "narration is missing" in errors_text.lower() or "inaudible" in errors_text.lower()
        target_scenes = list(technical_qa.get("affected_scene_ids") or [s.scene_id for s in shot_plan.shots])
        route = (
            "audio"
            if is_audio
            else ("scene_regenerate" if technical_qa.get("scene_parallel") and technical_qa.get("affected_scene_ids") else "source_code")
        )
        objective_failures.append(
            CritiqueFinding(
                issue_id="preview-qa-failed" if is_preview else "tech-qa-failed",
                category="objective_technical",
                severity="critical",
                affected_scene_ids=target_scenes,
                summary=(
                    f"Technical preview ({technical_qa.get('preview_profile', 'balanced')}, "
                    f"{technical_qa.get('execution_path', technical_qa.get('execution_mode', 'hybrid'))}) failed QA."
                    if is_preview
                    else "Rendered MP4 failed technical FFprobe/frame QA."
                ),
                evidence=json.dumps(technical_qa.get("errors") or technical_qa.get("analysis") or {}),
                proposed_repair=(
                    "Re-synthesize audio and repair timing." if is_audio else "Repair authored video source code using the existing project and re-render."
                ),
                repair_route=route,
            )
        )
        affected_scenes.update(target_scenes)

    for idx, finding in enumerate(deterministic_cqa.get("measured_findings", [])):
        sev = "warning" if finding.get("status") == "warning" else "info"
        objective_failures.append(
            CritiqueFinding(
                issue_id=f"measured-{idx + 1}",
                category="objective_technical",
                severity=sev,
                affected_scene_ids=[],
                summary=str(finding.get("detail") or finding.get("dimension")),
                evidence=f"Measured deterministic QA dimension: {finding.get('dimension')}",
                proposed_repair=None,
                repair_route="none",
            )
        )

    for idx, blocker in enumerate(technical_qa.get("publication_blockers", [])):
        evidence_failures.append(
            CritiqueFinding(
                issue_id=f"evidence-{idx + 1}",
                category="evidence_requirement",
                severity="warning",
                affected_scene_ids=[],
                summary=str(blocker),
                evidence="Reported by publication_blockers policy check.",
                repair_route="none",
            )
        )

    critic_cfg = model_policy.get("critic") or {}
    supports_vision = bool((critic_cfg.get("capabilities") or {}).get("vision"))
    frames = _extract_sample_frames(video_path, shot_plan) if (enable_multimodal and supports_vision) else []
    grounded = job.applied.get("storyboard_wire_version") == "2.0"
    samples = {frame["asset_id"]: frame for frame in frames} if grounded else {}

    analysis_basis = "deterministic_metrics_only"
    review_model = None
    agent_run_id = None
    verdict = "revise" if any(f.severity == "critical" for f in objective_failures) else "pass"

    if frames:
        analysis_basis = "multimodal_frames"
        prompt = (
            "You are the FILM CRITIC / CREATIVE QA AGENT for Autonomous Video Studio.\n"
            "Inspect the attached rendered video frames alongside the CreativeBible and ContinuityBible.\n"
            "Cite the supplied sample timestamps in your evidence and judge editing choices against the creative intent. "
            "Still frames cannot establish audio quality or continuous motion. "
            "Only return `revise` when there is a concrete, fixable visual/continuity/readability defect.\n"
            "CONTEXT:\n"
            + json.dumps(
                {
                    "creative_bible": creative_bible.model_dump(mode="json"),
                    "continuity_bible": continuity.model_dump(mode="json"),
                    "technical_qa_passed": technical_qa.get("passed"),
                    "repair_cycle": repair_cycle,
                    "max_repair_cycles": max_repair_cycles,
                    **({"sample_ids": {key: frame["description"] for key, frame in samples.items()}} if samples else {}),
                },
                ensure_ascii=False,
            )
        )
        agent_run_id, raw_critique, meta = runtime.invoke_structured_specialist(
            role="critic",
            node_name="creative_critic",
            policy=model_policy,
            prompt=prompt,
            output_schema=_critique_schema(samples),
            tool_name="inspect_rendered_frames",
            style_id=(job.config or {}).get("style_id"),
            input_hashes={"video_qa": digest(technical_qa)},
            max_output_tokens=1600,
            vision_images=[{key: frame[key] for key in ("asset_id", "description", "image_url")} for frame in frames],
        )
        review_model = meta.get("model")
        reparable = False
        for item in raw_critique.get("subjective_judgments", []):
            bound = [samples[key] for key in item.get("sample_ids", []) if key in samples]
            scene_ids = sorted({frame["scene_id"] for frame in bound}) if grounded else (item.get("affected_scene_ids") or [])
            route = item.get("repair_route", "none")
            can_repair = item["severity"] in {"critical", "warning"} and route in {"source_code", "scene_regenerate"}
            if not grounded or (bound and can_repair):
                affected_scenes.update(scene_ids)
                reparable = True
            subjective_judgments.append(
                CritiqueFinding(
                    issue_id=item["issue_id"],
                    category="subjective_creative",
                    severity=item["severity"],
                    affected_scene_ids=scene_ids,
                    affected_shot_ids=sorted({frame["shot_id"] for frame in bound}),
                    evidence_timestamps_seconds=sorted({float(frame["sample_seconds"]) for frame in bound}),
                    summary=item["summary"],
                    evidence=item["evidence"],
                    proposed_repair=item.get("proposed_repair"),
                    repair_route=route if not grounded or can_repair else "none",
                )
            )
        if raw_critique.get("overall_verdict") == "revise" and repair_cycle < max_repair_cycles:
            verdict = "revise" if reparable or verdict == "revise" else "human_review_required"
        elif raw_critique.get("overall_verdict") == "human_review_required":
            verdict = "human_review_required"
    else:
        agent_run_id = runtime.start_agent_run(
            "critic",
            node_name="creative_critic",
            input_hashes={"video_qa": digest(technical_qa)},
        )
        runtime.finish_agent_run(
            agent_run_id,
            status="completed",
            tool_calls=["read_technical_qa", "write_critique_report"],
            usage={"analysis_basis": analysis_basis, "repair_cycle": repair_cycle},
            latency_ms=int((time.monotonic() - started) * 1000),
        )

    # Enforce hard bounded loop limit: never return `revise` once max_repair_cycles is exhausted
    if verdict == "revise" and repair_cycle >= max_repair_cycles:
        verdict = "human_review_required"

    report = CritiqueReport(
        schema_version="1.1.0" if grounded else "1.0.0",
        reviewed_version=(job.attempt or 1),
        overall_verdict=verdict,
        objective_failures=objective_failures,
        evidence_failures=evidence_failures,
        subjective_judgments=subjective_judgments,
        affected_scene_ids=sorted(affected_scenes),
        review_model=review_model,
        analysis_basis=analysis_basis,
        repair_cycle=repair_cycle,
    )
    artifact = save_creative_artifact(
        conf,
        workspace_id=job.workspace_id,
        project_id=job.project_id,
        job_id=job.id,
        production_run_id=runtime.production_run_id,
        agent_run_id=agent_run_id,
        artifact_type="critique_report",
        payload=report.model_dump(mode="json"),
        schema_version=report.schema_version,
        producer_agent="critic",
    )
    emit_graph_event(
        conf,
        job_id=job.id,
        production_run_id=runtime.production_run_id,
        agent_run_id=agent_run_id,
        stage="creative_critic",
        display_title="Creative critique completed",
        summary=f"Verdict: {verdict} ({analysis_basis}, cycle {repair_cycle}/{max_repair_cycles}).",
    )
    return artifact.id, report
