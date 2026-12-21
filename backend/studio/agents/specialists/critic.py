"""Film Critic / Creative QA Agent and Revision Coordinator."""

from __future__ import annotations

import base64
import json
import subprocess
import time
from pathlib import Path
from typing import Any, get_args

from ...contracts import CRITIQUE_EVIDENCE_VERSION, CRITIQUE_MAX_OUTPUT_TOKENS, Error, digest
from ...creative_qa import evaluate_creative_qa
from ...db import Job
from ...media.audio import child_env
from ...storage import file_hash
from ..contracts import (
    ContinuityBible,
    CreativeBible,
    CritiqueCoverage,
    CritiqueFinding,
    CritiqueReport,
    CritiqueSample,
    FrameCritiqueCriterion,
    ShotPlan,
)
from ..events import emit_graph_event
from ..runtime import AgentRuntime
from ..services.artifact_store import save_creative_artifact


def _extract_sample_frames(video_path: Path, shot_plan: ShotPlan, *, ordered: bool = False) -> list[dict[str, str]]:
    """Sample the verified render with a fixed image budget and an integer frame schedule."""
    if not video_path.is_file():
        return []
    shots = sorted(shot_plan.shots, key=lambda shot: shot.start_frame)
    count = min(6, len(shots))
    indexes = [round(i * (len(shots) - 1) / (count - 1)) for i in range(count)] if count > 1 else [0]
    if ordered and shots:
        # Inspect both sides of evenly distributed cuts in short, ordered bursts.
        # Opening and closing shots take priority when the plan has few cuts.
        cuts = [shot.start_frame for shot in shots[1:]]
        selected = [cuts[round(i * (len(cuts) - 1) / 2)] for i in range(3)] if len(cuts) > 3 else cuts
        step = max(1, round(shot_plan.fps / 8))
        last = min(shot_plan.total_frames, shots[-1].start_frame + shots[-1].duration_frames) - 1
        positions = {0, min(last, step), last}
        for cut in selected:
            positions.update((max(0, cut - 1), cut, min(last, cut + step)))
        schedule = []
        for frame in sorted(positions):
            for shot in shots:
                if shot.start_frame <= frame < shot.start_frame + shot.duration_frames:
                    schedule.append((f"render_frame_{frame}", frame, shot))
                    break
    else:
        schedule = [
            (f"render_frame_{i + 1}", shots[i].start_frame + shots[i].duration_frames // 2, shots[i])
            for i in indexes
        ]
    frames = []
    for sample_id, frame, shot in schedule:
        seconds = frame / shot_plan.fps
        try:
            proc = subprocess.run(
                [
                    "ffmpeg", "-nostdin", "-v", "error", "-ss", f"{seconds:.6f}",
                    "-protocol_whitelist", "file,pipe", "-f", "mp4", "-i", str(video_path),
                    "-map", "0:v:0", "-an", "-frames:v", "1",
                    "-vf", "scale=512:512:force_original_aspect_ratio=decrease",
                    "-f", "image2pipe", "-vcodec", "png", "-threads", "1", "pipe:1",
                ],
                stdin=subprocess.DEVNULL, capture_output=True, env=child_env(), timeout=8, check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if proc.returncode == 0 and 0 < len(proc.stdout) <= 2 * 1024 * 1024:
            frames.append({
                "asset_id": sample_id,
                "description": f"At {seconds:.3f}s, planned shot {shot.shot_id}, scene {shot.scene_id}.",
                "sample_seconds": f"{seconds:.6f}",
                "shot_id": shot.shot_id,
                "scene_id": shot.scene_id,
                "image_url": f"data:image/png;base64,{base64.b64encode(proc.stdout).decode('ascii')}",
            })
    return frames


def _critique_schema(sample_ids=(), *, ordered=False) -> dict[str, Any]:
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
    if ordered:
        finding = schema["properties"]["subjective_judgments"]["items"]
        finding["required"].extend(["criterion", "confidence"])
        finding["properties"].update({
            "criterion": {"type": "string", "enum": list(get_args(FrameCritiqueCriterion))},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        })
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
    ordered = job.applied.get("critique_evidence_version") == CRITIQUE_EVIDENCE_VERSION
    frames = []
    if enable_multimodal and supports_vision:
        if ordered:
            frames = _extract_sample_frames(video_path, shot_plan, ordered=True)
        else:
            frames = _extract_sample_frames(video_path, shot_plan)
    grounded = ordered or job.applied.get("storyboard_wire_version") == "2.0"
    samples = {frame["asset_id"]: frame for frame in frames} if grounded else {}
    coverage = None
    audio_measurements = {}
    input_hashes = {"video_qa": digest(technical_qa)}
    if ordered:
        streams = (technical_qa.get("ffprobe") or {}).get("streams")
        analysis = technical_qa.get("analysis") or {}
        has_audio = streams is not None and any(stream.get("codec_type") == "audio" for stream in streams)
        audio = "unassessed"
        if has_audio and analysis.get("max_volume_dbfs") is not None:
            audio = "measured_levels"
            audio_measurements = {
                "peak_dbfs": analysis["max_volume_dbfs"],
                "integrated_loudness_lufs": analysis.get("integrated_loudness_lufs"),
                "true_peak_dbtp": analysis.get("true_peak_dbtp"),
                "quiet_intervals": analysis.get("quiet_intervals", [])[:20],
            }
        elif streams is not None and not has_audio:
            audio = "absent"
        coverage = CritiqueCoverage(
            video_sha256=file_hash(video_path) if video_path.is_file() else None,
            samples=[CritiqueSample(id=key, scene_id=frame["scene_id"], shot_id=frame["shot_id"],
                                    seconds=float(frame["sample_seconds"])) for key, frame in samples.items()],
            audio=audio,
        )
        if coverage.video_sha256 is not None:
            input_hashes["reviewed_video"] = coverage.video_sha256

    analysis_basis = "deterministic_metrics_only"
    review_model = None
    agent_run_id = None
    verdict = "revise" if any(f.severity == "critical" for f in objective_failures) else "pass"
    raw_critique = None

    if frames:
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
                    **({"reviewed_video_sha256": coverage.video_sha256} if coverage else {}),
                    **({"audio_measurements_only": audio_measurements} if audio_measurements else {}),
                    **({"measured_near_static_holds_may_be_intentional":
                        analysis.get("near_static_intervals", [])[:20]} if ordered else {}),
                },
                ensure_ascii=False,
            )
        )
        try:
            agent_run_id, raw_critique, meta = runtime.invoke_structured_specialist(
                role="critic",
                node_name="creative_critic",
                policy=model_policy,
                prompt=prompt,
                output_schema=_critique_schema(samples, ordered=ordered),
                tool_name="inspect_rendered_frames",
                style_id=(job.config or {}).get("style_id"),
                input_hashes=input_hashes,
                max_output_tokens=CRITIQUE_MAX_OUTPUT_TOKENS,
                vision_images=[{key: frame[key] for key in ("asset_id", "description", "image_url")} for frame in frames],
            )
        except Error as exc:
            # The local quota checks run before dispatch. Provider failures retain normal reconciliation.
            if coverage is None or exc.code != "QUOTA_EXCEEDED":
                raise
            coverage = coverage.model_copy(update={"samples": [], "budget_limited": True})

    if raw_critique is not None:
        analysis_basis = "ordered_frame_samples" if ordered else "multimodal_frames"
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
                    criterion=item.get("criterion") if ordered else None,
                    confidence=item.get("confidence") if ordered else None,
                    affected_scene_ids=scene_ids,
                    affected_shot_ids=sorted({frame["shot_id"] for frame in bound}),
                    evidence_timestamps_seconds=sorted({float(frame["sample_seconds"]) for frame in bound}),
                    summary=item["summary"],
                    evidence=item["evidence"],
                    proposed_repair=item.get("proposed_repair"),
                    repair_route=route if not grounded or can_repair else "none",
                )
            )
        if ordered:
            # A subjective verdict cannot suppress a failed technical gate.
            if verdict != "revise" and raw_critique.get("overall_verdict") == "revise" and reparable:
                verdict = "revise"
        elif raw_critique.get("overall_verdict") == "revise" and repair_cycle < max_repair_cycles:
            verdict = "revise" if reparable or verdict == "revise" else "human_review_required"
        elif raw_critique.get("overall_verdict") == "human_review_required":
            verdict = "human_review_required"
    else:
        agent_run_id = runtime.start_agent_run(
            "critic",
            node_name="creative_critic",
            input_hashes=input_hashes,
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
    if ordered and verdict == "pass":
        verdict = "human_review_required"

    report = CritiqueReport(
        schema_version=CRITIQUE_EVIDENCE_VERSION if ordered else "1.1.0" if grounded else "1.0.0",
        reviewed_version=(job.attempt or 1),
        overall_verdict=verdict,
        objective_failures=objective_failures,
        evidence_failures=evidence_failures,
        subjective_judgments=subjective_judgments,
        affected_scene_ids=sorted(affected_scenes),
        review_model=review_model,
        analysis_basis=analysis_basis,
        coverage=coverage,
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
