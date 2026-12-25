"""Capability-aware AgentModelPolicy resolution inheriting Stage 1/2 user selections."""

from __future__ import annotations

from typing import Any

from ..contracts import AgentModelOverride, AgentModelPolicy
from .capabilities import validate_agent_model_capability
from .registry import SPECIALIST_CONTRACTS

CREATIVE_ROLES = (
    "director",
    "researcher",
    "fact_checker",
    "screenwriter",
    "storyboard",
    "reference_continuity",
    "audio_director",
    "critic",
    "revision_coordinator",
)
CODING_ROLES = ("video_coder",)
ALL_ROLES = CREATIVE_ROLES + CODING_ROLES


def resolve_agent_model_policy(
    *,
    stage1_selection: dict[str, Any],
    stage2_selection: dict[str, Any],
    workspace_policy: dict[str, Any] | None = None,
    job_policy: dict[str, Any] | None = None,
    default_max_cost_usd: float = 1.0,
) -> dict[str, dict[str, Any]]:
    """Build an immutable per-agent policy snapshot from Stage 1/2 defaults + workspace/job overrides."""
    ws_model_policy = AgentModelPolicy.model_validate(workspace_policy) if workspace_policy else AgentModelPolicy()
    job_model_policy = AgentModelPolicy.model_validate(job_policy) if job_policy else AgentModelPolicy()

    resolved: dict[str, dict[str, Any]] = {}
    for role in ALL_ROLES:
        base = stage2_selection if role in CODING_ROLES else stage1_selection
        override: AgentModelOverride | None = getattr(job_model_policy, role) or getattr(ws_model_policy, role)
        provider = override.provider if override and override.provider != "auto" else base.get("provider", "auto")
        same_provider = provider == base.get("provider", "auto")
        model = override.model if override and override.model else base.get("model") if same_provider else None
        effort = (
            override.reasoning_effort
            if override and override.reasoning_effort is not None
            else base.get("reasoning_effort") if same_provider else None
        )
        max_cost = override.max_cost_usd if override and override.max_cost_usd is not None else default_max_cost_usd
        max_retries = override.max_retries if override else 2
        if override and "timeout_seconds" in override.model_fields_set:
            timeout_seconds = override.timeout_seconds
        else:
            timeout_seconds = SPECIALIST_CONTRACTS["video_coder"].timeout_seconds if role in CODING_ROLES else 180
        fallback_models = list(override.fallback_models) if override else []

        caps = validate_agent_model_capability(
            role=role,
            provider=provider,
            model=model,
            reasoning_effort=effort,
            requires_coding=role in CODING_ROLES,
        )
        resolved[role] = {
            "role": role,
            "provider": caps["provider"],
            "model": caps["model"],
            "reasoning_effort": caps["reasoning_effort"],
            "connection_id": base.get("connection_id") if same_provider else None,
            "max_cost_usd": float(max_cost),
            "max_retries": int(max_retries),
            "timeout_seconds": int(timeout_seconds),
            "fallback_models": fallback_models,
            "capabilities": {
                "structured_output": caps["supports_structured_output"],
                "vision": caps["supports_vision"],
                "coding": caps["supports_coding"],
            },
        }
    return resolved
