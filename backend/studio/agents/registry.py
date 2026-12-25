"""Specialist agent registry and progressive role-scoped skill resolution."""

from __future__ import annotations

from typing import Any

from ..contracts import Error
from ..skills_registry import curated_skills
from .contracts import AgentContract, AgentRoleId

SPECIALIST_CONTRACTS: dict[AgentRoleId, AgentContract] = {
    "director": AgentContract(
        agent_id="director",
        version="1.0.0",
        display_name="Creative Director",
        responsibility="Interpret creative brief, define CreativeBible, select production strategy, and govern creative consistency.",
        required_capabilities=["structured_output"],
        allowed_tools=["read_project_brief", "read_reference_metadata", "write_creative_bible", "route_strategy",
                       "propose_concepts", "select_concept"],
        allowed_skills=["documentary-storytelling", "short-form-storytelling", "cinematic-direction"],
        max_budget_usd=0.50,
        timeout_seconds=120,
        max_retries=2,
    ),
    "researcher": AgentContract(
        agent_id="researcher",
        version="1.0.0",
        display_name="Research Agent",
        responsibility="Gather grounded evidence from verified retrieval endpoints and emit a structured EvidenceLedger.",
        required_capabilities=["structured_output"],
        allowed_tools=["retrieve_crossref", "retrieve_wikipedia", "retrieve_trends", "write_evidence_ledger"],
        allowed_skills=["documentary-storytelling"],
        max_budget_usd=0.40,
        timeout_seconds=120,
        max_retries=2,
    ),
    "fact_checker": AgentContract(
        agent_id="fact_checker",
        version="1.0.0",
        display_name="Fact-Checking Agent",
        responsibility="Validate factual claims against EvidenceLedger sources, enforcing dual-publisher rules for sensitive topics.",
        required_capabilities=["structured_output"],
        allowed_tools=["inspect_evidence_ledger", "validate_claim_citations"],
        allowed_skills=["documentary-storytelling"],
        max_budget_usd=0.30,
        timeout_seconds=90,
        max_retries=1,
    ),
    "screenwriter": AgentContract(
        agent_id="screenwriter",
        version="1.0.0",
        display_name="Screenwriting Agent",
        responsibility="Author structured Screenplay with hook, beats, pacing, narration, dialogue, and claim citations.",
        required_capabilities=["structured_output"],
        allowed_tools=["read_creative_bible", "read_evidence_ledger", "write_screenplay"],
        allowed_skills=["documentary-storytelling", "short-form-storytelling"],
        max_budget_usd=0.60,
        timeout_seconds=150,
        max_retries=2,
    ),
    "storyboard": AgentContract(
        agent_id="storyboard",
        version="1.0.0",
        display_name="Storyboard & Visual Direction Agent",
        responsibility="Translate Screenplay and ContinuityBible into integer-frame ShotPlan and canonical VideoSpec/director_brief.",
        required_capabilities=["structured_output"],
        allowed_tools=["read_screenplay", "read_continuity_bible", "write_shot_plan", "compile_video_spec"],
        allowed_skills=["cinematic-direction", "visual-narrative-composition", "typography-animation"],
        max_budget_usd=0.60,
        timeout_seconds=150,
        max_retries=2,
    ),
    "reference_continuity": AgentContract(
        agent_id="reference_continuity",
        version="1.0.0",
        display_name="Reference & Continuity Specialist",
        responsibility="Analyze authorized references via pixels/metadata into ReferenceSpec and enforce ContinuityBible invariants.",
        required_capabilities=["structured_output"],
        allowed_tools=["read_authorized_references", "inspect_vision_frames", "write_continuity_bible"],
        allowed_skills=["scene-continuity", "character-animation"],
        max_budget_usd=0.50,
        timeout_seconds=120,
        max_retries=2,
    ),
    "video_coder": AgentContract(
        agent_id="video_coder",
        version="1.0.0",
        display_name="Video Coding Specialist",
        responsibility="Invoke CodingAgentDriver to author executable video-specific animation/audio source code for full projects or individual scenes.",
        required_capabilities=["coding"],
        allowed_tools=["coding_agent_driver", "validate_source_archive", "sandbox_render", "technical_consultation"],
        allowed_skills=[
            "motion-hierarchy",
            "character-animation",
            "mascot-animation",
            "doodle-animation",
            "comics-panel-composition",
            "infographic-animation",
            "typography-animation",
            "source-code-rendering",
        ],
        max_budget_usd=5.00,
        timeout_seconds=1800,
        max_retries=2,
    ),
    "audio_director": AgentContract(
        agent_id="audio_director",
        version="1.0.0",
        display_name="Audio Director",
        responsibility="Plan narration delivery, speaker casting, pronunciations, SFX cues, and music transitions via the speech broker.",
        required_capabilities=[],
        allowed_tools=["speech_broker", "audio_qa", "write_audio_plan"],
        allowed_skills=["audio-direction"],
        max_budget_usd=1.00,
        timeout_seconds=180,
        max_retries=2,
    ),
    "critic": AgentContract(
        agent_id="critic",
        version="1.0.0",
        display_name="Film Critic / Creative QA Agent",
        responsibility="Evaluate rendered frames, audio metrics, and spec adherence; emit CritiqueReport separating measured facts from subjective judgment.",
        required_capabilities=["structured_output"],
        allowed_tools=["review_screenplay", "inspect_rendered_frames", "read_technical_qa", "write_critique_report",
                       "review_concepts"],
        allowed_skills=["visual-quality-assessment", "scene-continuity"],
        max_budget_usd=0.50,
        timeout_seconds=120,
        max_retries=1,
        requires_human_review=True,
    ),
    "revision_coordinator": AgentContract(
        agent_id="revision_coordinator",
        version="1.0.0",
        display_name="Revision Coordinator",
        responsibility="Compute minimal dependency closure for user edits or critic repairs and route to cheapest valid execution strategy.",
        required_capabilities=[],
        allowed_tools=["compute_dependency_closure", "plan_timeline_edit", "schedule_scene_repair"],
        allowed_skills=["scene-continuity"],
        max_budget_usd=0.50,
        timeout_seconds=120,
        max_retries=1,
    ),
}


ROLE_SKILLS_CATALOG: list[dict[str, Any]] = [
    {
        "id": "documentary-storytelling",
        "name": "Documentary Storytelling",
        "version": "1.0.0",
        "purpose": "Structure evidence-backed investigative hooks, chronological causality, and transparent uncertainty framing.",
        "supported_roles": ["director", "researcher", "fact_checker", "screenwriter"],
        "compatible_providers": ["openai", "anthropic", "gemini"],
        "guidance": "Lead with a concrete question or tension. Anchor every empirical claim to retrieved source IDs. Separate established fact from unresolved hypotheses.",
    },
    {
        "id": "short-form-storytelling",
        "name": "Short-Form Storytelling",
        "version": "1.0.0",
        "purpose": "Craft sub-60s hooks, rhythmic escalation, and payoff loops for vertical 9:16 viewing.",
        "supported_roles": ["director", "screenwriter"],
        "compatible_providers": ["openai", "anthropic", "gemini"],
        "guidance": "Establish the hook in the first 2.5 seconds. Keep spoken pacing between 2.0 and 2.3 words/second and end each beat with a visual curiosity bridge.",
    },
    {
        "id": "cinematic-direction",
        "name": "Cinematic Direction",
        "version": "1.0.0",
        "purpose": "Translate beats into camera grammar, depth parallax, lighting contrast, and motivated transitions.",
        "supported_roles": ["director", "storyboard"],
        "compatible_providers": ["openai", "anthropic", "gemini"],
        "guidance": "Specify framing scale (wide, medium, macro), lens motion (dolly, pan, rack), and motivated cut/crossfade continuity across adjacent shots.",
    },
    {
        "id": "visual-narrative-composition",
        "name": "Visual Narrative Composition",
        "version": "1.0.0",
        "purpose": "Maintain 9:16 safe zones, foreground/midground/background layering, and focal hierarchy.",
        "supported_roles": ["storyboard", "video_coder"],
        "compatible_providers": ["openai", "anthropic", "gemini", "self_managed_openai", "openai_agents", "claude_managed"],
        "guidance": "Reserve the bottom 18% and right 12% of 9:16 frames for platform UI safe zones; place captions in clear high-contrast bands.",
    },
    {
        "id": "character-animation",
        "name": "Character Animation",
        "version": "1.0.0",
        "purpose": "Animate expressive character poses, anticipation, follow-through, and silhouette readability.",
        "supported_roles": ["reference_continuity", "video_coder"],
        "compatible_providers": ["self_managed_openai", "openai_agents", "claude_managed"],
        "guidance": "Drive character motion deterministically from timeSeconds with anticipation, secondary wing/limb overlap, and consistent proportions across scenes.",
    },
    {
        "id": "mascot-animation",
        "name": "Mascot Animation",
        "version": "1.0.0",
        "purpose": "Keep recurring 2D mascot anatomy, colors, and expressive states consistent across explanatory scenes.",
        "supported_roles": ["video_coder"],
        "compatible_providers": ["self_managed_openai", "openai_agents", "claude_managed"],
        "guidance": "Extract shared mascot drawing primitives into a reusable module imported across scenes so anatomy and palette never drift.",
    },
    {
        "id": "doodle-animation",
        "name": "Doodle & Whiteboard Animation",
        "version": "1.0.0",
        "purpose": "Implement progressive stroke-reveal paths, hand-drawn sketch jitter, and paper textures.",
        "supported_roles": ["video_coder"],
        "compatible_providers": ["self_managed_openai", "openai_agents", "claude_managed"],
        "guidance": "Use deterministic stroke-dashoffset/path progress curves tied to narration beats rather than static fades.",
    },
    {
        "id": "comics-panel-composition",
        "name": "Comics & Panel Composition",
        "version": "1.0.0",
        "purpose": "Lay out dynamic comic gutters, speech bubbles, halftone shading, and camera panel zooms.",
        "supported_roles": ["video_coder", "storyboard"],
        "compatible_providers": ["self_managed_openai", "openai_agents", "claude_managed", "openai", "anthropic", "gemini"],
        "guidance": "Animate crisp panel borders, kinetic zoom transitions between frames, and high-contrast ink lettering.",
    },
    {
        "id": "infographic-animation",
        "name": "Infographic Animation",
        "version": "1.0.0",
        "purpose": "Render data-driven charts, timelines, callouts, and map overlays with crisp numeric legibility.",
        "supported_roles": ["video_coder"],
        "compatible_providers": ["self_managed_openai", "openai_agents", "claude_managed"],
        "guidance": "Animate bars, arcs, and map routes with eased interpolation and explicit unit labels anchored to verified data points.",
    },
    {
        "id": "typography-animation",
        "name": "Typography Animation",
        "version": "1.0.0",
        "purpose": "Direct kinetic headlines, emphasis highlights, and reading-time stability.",
        "supported_roles": ["storyboard", "video_coder"],
        "compatible_providers": ["self_managed_openai", "openai_agents", "claude_managed", "openai", "anthropic", "gemini"],
        "guidance": "Hold new headline text stationary for at least 0.6s after reveal; keep contrast >= 4.5:1 against background gradients.",
    },
    {
        "id": "audio-direction",
        "name": "Audio Direction",
        "version": "1.0.0",
        "purpose": "Plan vocal cadence, pronunciation overrides, SFX timing markers, and music ducking transitions.",
        "supported_roles": ["audio_director"],
        "compatible_providers": ["openai", "anthropic", "gemini"],
        "guidance": "Align SFX timestamps to visual action peaks and preserve 48kHz vocal clarity with -16 LUFS target loudness.",
    },
    {
        "id": "source-code-rendering",
        "name": "Source-Code Rendering",
        "version": "1.0.0",
        "purpose": "Structure deterministic frame-accurate web_canvas and python_frame projects for sandbox execution.",
        "supported_roles": ["video_coder"],
        "compatible_providers": ["self_managed_openai", "openai_agents", "claude_managed"],
        "guidance": "Compute all animation purely from (frameIndex, timeSeconds) in window.__AVS_RENDER_FRAME__ without wall-clock timers or external network calls.",
    },
    {
        "id": "scene-continuity",
        "name": "Scene Continuity",
        "version": "1.0.0",
        "purpose": "Audit persistent character traits, color palettes, and state transitions across scene boundaries.",
        "supported_roles": ["reference_continuity", "critic", "revision_coordinator"],
        "compatible_providers": ["openai", "anthropic", "gemini"],
        "guidance": "Verify every entity defined in ContinuityBible preserves its visual invariants unless an approved state change is documented.",
    },
    {
        "id": "visual-quality-assessment",
        "name": "Visual Quality Assessment",
        "version": "1.0.0",
        "purpose": "Evaluate rendered frames for framing, legibility, contrast, pacing, and creative-brief alignment.",
        "supported_roles": ["critic"],
        "compatible_providers": ["openai", "anthropic", "gemini"],
        "guidance": "Distinguish objective measured defects from subjective creative suggestions and target only the minimal affected scenes.",
    },
]


def list_registered_skills() -> list[dict[str, Any]]:
    """Return both curated SKILL.md packages and multi-agent role skills without duplicating IDs."""
    curated = curated_skills(include_guidance=False)
    seen = {item["id"] for item in curated}
    combined = [
        item | {"state": "registered", "supported_roles": item.get("supported_roles", ["video_coder"])}
        for item in curated
    ]
    for skill in ROLE_SKILLS_CATALOG:
        if skill["id"] in seen:
            continue
        combined.append(
            {
                "id": skill["id"],
                "name": skill["name"],
                "version": skill["version"],
                "description": skill["purpose"],
                "publisher": "Autonomous Video Studio",
                "trust": "role_skill",
                "compatible_providers": skill["compatible_providers"],
                "supported_roles": skill["supported_roles"],
                "permissions": [],
                "state": "registered",
            }
        )
    return combined


def resolve_skills_for_role(
    role: AgentRoleId,
    *,
    requested_skill_ids: list[str] | None = None,
    style_id: str | None = None,
    provider: str = "auto",
    pinned_skills: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Progressively resolve and activate only skills relevant to a specific specialist role."""
    contract = SPECIALIST_CONTRACTS[role]
    by_id = {row["id"]: row for row in ROLE_SKILLS_CATALOG}
    curated_by_id = {row["id"]: row for row in curated_skills(include_guidance=True)}

    activated_ids: list[str] = []
    for sid in requested_skill_ids or []:
        if sid in contract.allowed_skills:
            activated_ids.append(sid)

    style_skill_map = {
        "motion_graphics": "motion-hierarchy",
        "mascot": "mascot-animation",
        "doodle": "doodle-animation",
        "comics": "comics-panel-composition",
        "animated_documentary": "documentary-storytelling",
    }
    auto_sid = style_skill_map.get(style_id or "")
    if auto_sid and auto_sid in contract.allowed_skills and auto_sid not in activated_ids:
        activated_ids.append(auto_sid)

    if not activated_ids and contract.allowed_skills:
        activated_ids.append(contract.allowed_skills[0])

    delivered: list[dict[str, Any]] = []
    for sid in activated_ids:
        if sid in curated_by_id:
            entry = curated_by_id[sid]
            compat = entry.get("compatible_providers", [])
            is_delivered = provider == "auto" or provider in compat
            delivered.append(
                {
                    "id": sid,
                    "version": entry["version"],
                    "state": "delivered" if is_delivered else "activated_incompatible",
                    "guidance": entry["guidance"] if is_delivered else "",
                }
            )
        elif sid in by_id:
            entry = by_id[sid]
            compat = entry.get("compatible_providers", [])
            is_delivered = provider == "auto" or provider in compat
            delivered.append(
                {
                    "id": sid,
                    "version": entry["version"],
                    "state": "delivered" if is_delivered else "activated_incompatible",
                    "guidance": entry["guidance"] if is_delivered else "",
                }
            )

    seen_pinned = {d["id"] for d in delivered}
    for pin in pinned_skills or []:
        pin_id = str(pin.get("id") or "")
        roles = pin.get("supported_roles") or ["video_coder"]
        if role not in roles or pin_id in seen_pinned or pin.get("state") == "blocked_review":
            continue
        compat = pin.get("compatible_providers") or []
        is_delivered = not compat or provider == "auto" or provider in compat
        activated_ids.append(pin_id)
        delivered.append(
            {
                "id": pin_id,
                "package_id": pin.get("package_id"),
                "version_id": pin.get("version_id"),
                "version": pin.get("version", "1.0.0"),
                "sha256": pin.get("sha256"),
                "supported_roles": list(roles),
                "state": "delivered" if is_delivered else "activated_incompatible",
                "guidance": (pin.get("guidance") or "") if is_delivered else "",
            }
            | ({"trust": "bundled"} if pin.get("trust") == "bundled" else {})
            | ({"resource_delivery": pin["resource_delivery"]} if "resource_delivery" in pin else {})
            | ({"required": True} if pin.get("required") is True and pin.get("trust") in {"curated", "bundled"} else {})
        )
        seen_pinned.add(pin_id)

    return {
        "role": role,
        "registered": list(contract.allowed_skills),
        "activated": activated_ids,
        "delivered": [d for d in delivered if d["state"] == "delivered"],
        "skipped": [d for d in delivered if d["state"] != "delivered"],
    }


def enforce_tool_permission(role: AgentRoleId, tool_name: str) -> None:
    """Reject tool invocation outside the specialist's explicit contract."""
    contract = SPECIALIST_CONTRACTS[role]
    if tool_name not in contract.allowed_tools:
        raise Error(
            "TOOL_PERMISSION_DENIED",
            f"Agent '{role}' is not permitted to invoke tool '{tool_name}'.",
            403,
        )
