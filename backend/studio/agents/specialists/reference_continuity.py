"""Reference and Continuity Specialist."""

from __future__ import annotations

import json
import time
from typing import Any

from ...contracts import digest
from ...db import Job, db
from ..contracts import ContinuityBible, ContinuityEntity, CreativeBible
from ..events import emit_graph_event
from ..runtime import AgentRuntime
from ..services.artifact_store import save_creative_artifact
from ..services.reference_resolver import resolve_reference_bundle


def _continuity_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["entities", "global_invariants", "continuity_warnings"],
        "properties": {
            "entities": {
                "type": "array",
                "maxItems": 12,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["entity_id", "kind", "name", "visual_invariants", "palette", "approved_exceptions"],
                    "properties": {
                        "entity_id": {"type": "string", "minLength": 1},
                        "kind": {"type": "string", "enum": ["character", "object", "prop", "location", "environment", "brand"]},
                        "name": {"type": "string", "minLength": 1},
                        "visual_invariants": {"type": "array", "items": {"type": "string"}},
                        "palette": {"type": "array", "items": {"type": "string"}},
                        "approved_exceptions": {"type": "array", "items": {"type": "string"}},
                    },
                },
            },
            "global_invariants": {"type": "array", "items": {"type": "string"}},
            "continuity_warnings": {"type": "array", "items": {"type": "string"}},
        },
    }


def run_reference_and_continuity(
    conf,
    *,
    runtime: AgentRuntime,
    job: Job,
    creative_bible: CreativeBible,
    creative_bible_id: str,
    model_policy: dict[str, Any],
    vision_requested: bool,
    video_frames_requested: bool = False,
) -> tuple[str | None, str, ContinuityBible, list[dict[str, str]]]:
    """Resolve authorized references and establish ContinuityBible invariants across scenes."""
    role_cfg = model_policy.get("reference_continuity") or {"provider": "auto", "model": None}
    provider = role_cfg.get("provider", "auto")
    model = role_cfg.get("model")
    if provider == "auto":
        # Resolve effective provider for vision check
        from ...connections import resolve
        from ...providers import research_model

        with db(conf) as session:
            provider, _, creds = resolve(
                session, conf, job.workspace_id, {"provider": "auto", "connection_id": role_cfg.get("connection_id")},
                "research",
            )
        model = research_model(provider, creds, model, role_cfg.get("reasoning_effort"))

    draft = job.applied.get("creative_plan") or {}
    assignments = draft.get("reference_assignments", []) if draft.get("decision") == "regenerate" else []
    bundle, vision_images, delivery = resolve_reference_bundle(
        conf,
        job=job,
        provider=provider,
        model=model,
        vision_requested=vision_requested,
        video_frames_requested=video_frames_requested,
        assignments=assignments,
    )

    # Build ContinuityBible (LLM-assisted when vision or references/mascot require deep continuity, deterministic fallback otherwise)
    can_use_llm = bool(bundle.references or creative_bible.animation_style in {"mascot", "comics", "animated_documentary"})
    if can_use_llm and model_policy.get("reference_continuity", {}).get("capabilities", {}).get("structured_output", True):
        vision_note = (
            "Authorized reference images are attached. Video contact sheets show timestamped samples from across the clip. "
            "Describe only visible evidence and supplied measurements. Do not infer audio or motion between samples."
            if vision_images
            else "Only measured metadata and operator notes are supplied; never claim you visually inspected raw pixels."
        )
        prompt = (
            "You are the REFERENCE AND CONTINUITY SPECIALIST for Autonomous Video Studio.\n"
            f"{vision_note}\n"
            "Define persistent characters, props, locations, visual invariants, and continuity rules.\n"
            "INPUT:\n"
            + json.dumps(
                {
                    "creative_bible": creative_bible.model_dump(mode="json"),
                    "references": [r.model_dump(mode="json") for r in bundle.references],
                },
                ensure_ascii=False,
            )
        )
        agent_run_id, raw_cont, _ = runtime.invoke_structured_specialist(
            role="reference_continuity",
            node_name="reference_continuity",
            policy=model_policy,
            prompt=prompt,
            output_schema=_continuity_schema(),
            tool_name="write_continuity_bible",
            style_id=(job.config or {}).get("style_id"),
            input_hashes={"creative_bible": digest(creative_bible.model_dump(mode="json"))},
            max_output_tokens=1600,
            vision_images=vision_images or None,
        )
        entities = [
            ContinuityEntity(
                entity_id=e["entity_id"],
                kind=e["kind"],
                name=e["name"],
                visual_invariants=e["visual_invariants"],
                palette=e["palette"],
                approved_exceptions=e["approved_exceptions"],
                source_asset_ids=[r.asset_id for r in bundle.references if r.rights == "authorized_reuse"],
            )
            for e in raw_cont.get("entities", [])
        ]
        continuity = ContinuityBible(
            entities=entities,
            global_invariants=raw_cont.get("global_invariants") or [f"Color palette: {', '.join(creative_bible.color_palette)}"],
            continuity_warnings=raw_cont.get("continuity_warnings") or [],
        )
    else:
        started = time.monotonic()
        agent_run_id = runtime.start_agent_run(
            "reference_continuity",
            node_name="reference_continuity",
            input_hashes={"creative_bible": digest(creative_bible.model_dump(mode="json"))},
        )
        continuity = ContinuityBible(
            entities=[
                ContinuityEntity(
                    entity_id="primary-world",
                    kind="environment",
                    name=creative_bible.title,
                    visual_invariants=[creative_bible.visual_language, creative_bible.typography_direction],
                    palette=list(creative_bible.color_palette),
                    source_asset_ids=[r.asset_id for r in bundle.references],
                )
            ],
            global_invariants=[creative_bible.visual_language, *creative_bible.creative_constraints],
            continuity_warnings=[],
        )
        runtime.finish_agent_run(
            agent_run_id,
            status="completed",
            tool_calls=["read_authorized_references", "write_continuity_bible"],
            latency_ms=int((time.monotonic() - started) * 1000),
        )

    ref_artifact_id: str | None = None
    if bundle.references:
        ref_art = save_creative_artifact(
            conf,
            workspace_id=job.workspace_id,
            project_id=job.project_id,
            job_id=job.id,
            production_run_id=runtime.production_run_id,
            agent_run_id=agent_run_id,
            artifact_type="reference_spec",
            schema_version=bundle.schema_version,
            payload=bundle.model_dump(mode="json"),
            producer_agent="reference_continuity",
            upstream_dependencies=[(creative_bible_id, "creative_direction")],
        )
        ref_artifact_id = ref_art.id
        with db(conf, write=True) as session:
            row = session.get(Job, job.id)
            if row is not None and delivery:
                row.applied = row.applied | {
                    "reference_delivery": {
                        "schema_version": "1.0.0",
                        "creative": {"provider": provider, "model": model, "assets": delivery},
                    }
                }

    deps = [(creative_bible_id, "creative_direction")]
    if ref_artifact_id:
        deps.append((ref_artifact_id, "reference"))
    cont_artifact = save_creative_artifact(
        conf,
        workspace_id=job.workspace_id,
        project_id=job.project_id,
        job_id=job.id,
        production_run_id=runtime.production_run_id,
        agent_run_id=agent_run_id,
        artifact_type="continuity_bible",
        payload=continuity.model_dump(mode="json"),
        producer_agent="reference_continuity",
        upstream_dependencies=deps,
    )
    emit_graph_event(
        conf,
        job_id=job.id,
        production_run_id=runtime.production_run_id,
        agent_run_id=agent_run_id,
        stage="reference_continuity",
        display_title="Continuity setup complete",
        summary=f"Tracked {len(continuity.entities)} continuity entities and {len(bundle.references)} references.",
    )
    return ref_artifact_id, cont_artifact.id, continuity, vision_images
