"""Repeatable creative benchmark & managed vs self-managed comparison harness."""

from __future__ import annotations

import time
from typing import Any

BENCHMARK_CASES: list[dict[str, Any]] = [
    {
        "case_id": "mascot",
        "style_id": "mascot",
        "topic": "Why do fireflies glow?",
        "brief": "Explain firefly bioluminescence with wing motion, changing expressions, and a glowing abdomen.",
        "duration_seconds": 45,
    },
    {
        "case_id": "doodle",
        "style_id": "doodle",
        "topic": "The water cycle",
        "brief": "Teach the water cycle through an evolving hand-drawn diagram with stroke reveals and arrow continuity.",
        "duration_seconds": 45,
    },
    {
        "case_id": "motion_comics",
        "style_id": "comics",
        "topic": "Rainy station mystery",
        "brief": "Follow a detective through a rainy station and reveal a clue in the final panel.",
        "duration_seconds": 6,
    },
    {
        "case_id": "animated_documentary",
        "style_id": "animated_documentary",
        "topic": "Old coastal lighthouse",
        "brief": "Explain how an old lighthouse signaled through coastal fog with establishing shot and historical scale.",
        "duration_seconds": 60,
    },
    {
        "case_id": "custom",
        "style_id": "custom",
        "topic": "How a zipper works",
        "brief": "Animate how a zipper closes with an exploded view of the slider and interlocking teeth.",
        "duration_seconds": 6,
    },
    {
        "case_id": "narration_heavy",
        "style_id": "motion_graphics",
        "topic": "Weather versus climate",
        "brief": "Explain the difference between weather and climate in short, information-dense scenes with clean pacing.",
        "duration_seconds": 6,
    },
    {
        "case_id": "dense_captions",
        "style_id": "motion_graphics",
        "topic": "Battery cell layers",
        "brief": "Show three distinct labels and a multiline caption while a diagram changes cleanly in portrait safe areas.",
        "duration_seconds": 6,
    },
    {
        "case_id": "complex_transitions",
        "style_id": "animated_documentary",
        "topic": "Night train corridor",
        "brief": "Move between a train map, platform detail, and moving train with motivated transitions.",
        "duration_seconds": 6,
    },
]


def summarize_benchmark_run(
    *,
    case_id: str,
    backend_id: str,
    model_id: str,
    measurement_basis: str,
    started_at: float,
    total_cost_usd: float | None,
    source_valid: bool,
    render_success: bool,
    repair_attempts: int,
    interventions: int,
    qa_report: dict[str, Any] | None,
    mp4_sha256: str | None,
    provenance: dict[str, Any] | None = None,
    review_scorecard: dict[str, Any] | None = None,
) -> dict[str, Any]:
    qa_passed = bool(qa_report and qa_report.get("passed"))
    ffprobe = (qa_report or {}).get("ffprobe") or {}
    v_stream = next((s for s in ffprobe.get("streams", []) if s.get("codec_type") == "video"), {})
    scene_prov = (provenance or {}).get("scene_provenance") or []
    return {
        "case_id": case_id,
        "backend_id": backend_id,
        "model_id": model_id,
        "measurement_basis": measurement_basis,
        "elapsed_seconds": round(time.monotonic() - started_at, 3),
        "total_cost_usd": total_cost_usd,
        "cost_per_approved_video_usd": total_cost_usd if qa_passed and total_cost_usd is not None else None,
        "source_valid": source_valid,
        "render_success": render_success,
        "repair_attempts": repair_attempts,
        "interventions": interventions,
        "qa_passed": qa_passed,
        "creative_qa": (qa_report or {}).get("creative_qa"),
        "scene_count": len(scene_prov),
        "scene_provenance_complete": bool(scene_prov) and all(
            bool(s.get("source_files")) and bool(s.get("rendered_frames", {}).get("rendered_mp4_passed"))
            for s in scene_prov
        ),
        "review_scorecard": review_scorecard,
        "mp4_sha256": mp4_sha256,
        "resolution": f"{v_stream.get('width')}x{v_stream.get('height')}" if v_stream.get("width") else None,
        "duration_seconds": float(ffprobe.get("format", {}).get("duration")) if ffprobe.get("format", {}).get("duration") else None,
    }


def build_comparison_report(results: list[dict[str, Any]], *, live_authorized: bool = False) -> dict[str, Any]:
    by_backend: dict[str, list[dict[str, Any]]] = {}
    for row in results:
        by_backend.setdefault(row["backend_id"], []).append(row)
    summary = {}
    for backend_id, items in by_backend.items():
        priced = [i["total_cost_usd"] for i in items if i.get("total_cost_usd") is not None]
        summary[backend_id] = {
            "cases_run": len(items),
            "render_successes": sum(1 for i in items if i["render_success"]),
            "qa_passes": sum(1 for i in items if i["qa_passed"]),
            "total_cost_usd": round(sum(priced), 6) if len(priced) == len(items) and priced else None,
            "total_repairs": sum(i["repair_attempts"] for i in items),
        }
    return {
        "schema_version": "1.0.0",
        "live_authorized": live_authorized,
        "live_savings_unmeasured": not live_authorized,
        "note": (
            "Measured using authorized live provider execution."
            if live_authorized
            else "Measured using deterministic provider transport fixtures; live provider cost savings remain unmeasured until authorized live runs execute."
        ),
        "summary_by_backend": summary,
        "cases": results,
    }
