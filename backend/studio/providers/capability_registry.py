"""Versioned provider and model capability registry across Stage 1, Stage 2, and coding agents."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

CAPABILITY_REGISTRY_VERSION = "2026-12-14.1"

_CATALOG: dict[tuple[str, str], dict[str, Any]] = {
    # Stage 2 Managed OpenAI Coding Agents
    ("openai_agents", "gpt-6-sol"): {
        "provider_id": "openai_agents",
        "model_id": "gpt-6-sol",
        "stage": "production",
        "supports_managed_coding": True,
        "supported_reasoning_efforts": ["none", "low", "medium", "high", "xhigh", "max"],
        "supported_environments": ["openai_sandbox", "web_canvas", "python_frame"],
        "supports_artifacts": True,
        "supports_session_resumption": True,
        "usage_reporting": "provider_reported_usage",
        "billing_precision": "provider_reported",
        "supported_service_tiers": ["default", "flex"],
        "capability_verification_status": "catalog_verified",
        "documentation_url": "https://developers.openai.com/api/docs/guides/agents-api/overview",
        "last_verified_at": "2026-12-14T00:00:00+00:00",
    },
    ("openai_agents", "gpt-6-astra"): {
        "provider_id": "openai_agents",
        "model_id": "gpt-6-astra",
        "stage": "production",
        "supports_managed_coding": True,
        "supported_reasoning_efforts": ["low", "medium", "high", "xhigh", "max"],
        "supported_environments": ["openai_sandbox", "web_canvas", "python_frame"],
        "supports_artifacts": True,
        "supports_session_resumption": True,
        "usage_reporting": "provider_reported_usage",
        "billing_precision": "provider_reported",
        "supported_service_tiers": ["default", "flex"],
        "capability_verification_status": "catalog_verified",
        "documentation_url": "https://developers.openai.com/api/docs/guides/agents-api/overview",
        "last_verified_at": "2026-12-14T00:00:00+00:00",
    },
    # Stage 2 Claude Managed Agents
    ("claude_managed", "claude-sonnet-5-5"): {
        "provider_id": "claude_managed",
        "model_id": "claude-sonnet-5-5",
        "stage": "production",
        "supports_managed_coding": True,
        "supported_reasoning_efforts": ["low", "medium", "high", "xhigh", "max"],
        "supported_environments": ["claude_restricted_env", "web_canvas", "python_frame"],
        "supports_artifacts": True,
        "supports_session_resumption": True,
        "usage_reporting": "provider_reported_usage",
        "billing_precision": "provider_reported",
        "supported_service_tiers": ["default"],
        "capability_verification_status": "catalog_verified",
        "documentation_url": "https://platform.claude.com/docs/en/managed-agents/overview",
        "last_verified_at": "2026-12-14T00:00:00+00:00",
    },
    # Stage 2 Self-Managed OpenAI Coding Agent
    ("self_managed_openai", "gpt-5.4-mini"): {
        "provider_id": "self_managed_openai",
        "model_id": "gpt-5.4-mini",
        "stage": "production",
        "supports_managed_coding": True,
        "supported_reasoning_efforts": ["none", "low", "medium", "high", "xhigh"],
        "supported_environments": ["self_managed_local", "web_canvas", "python_frame"],
        "supports_artifacts": True,
        "supports_session_resumption": True,
        "usage_reporting": "token_usage",
        "billing_precision": "estimated",
        "supported_service_tiers": ["default"],
        "capability_verification_status": "catalog_verified",
        "documentation_url": "https://developers.openai.com/api/docs/guides/tools-shell",
        "last_verified_at": "2026-12-14T00:00:00+00:00",
    },
    ("self_managed_openai", "gpt-5.4"): {
        "provider_id": "self_managed_openai",
        "model_id": "gpt-5.4",
        "stage": "production",
        "supports_managed_coding": True,
        "supported_reasoning_efforts": ["none", "low", "medium", "high", "xhigh"],
        "supported_environments": ["self_managed_local", "web_canvas", "python_frame"],
        "supports_artifacts": True,
        "supports_session_resumption": True,
        "usage_reporting": "token_usage",
        "billing_precision": "estimated",
        "supported_service_tiers": ["default"],
        "capability_verification_status": "catalog_verified",
        "documentation_url": "https://developers.openai.com/api/docs/guides/tools-shell",
        "last_verified_at": "2026-12-14T00:00:00+00:00",
    },
    ("self_managed_openai", "gpt-4o-mini"): {
        "provider_id": "self_managed_openai",
        "model_id": "gpt-4o-mini",
        "stage": "production",
        "supports_managed_coding": True,
        "supported_reasoning_efforts": ["none"],
        "supported_environments": ["self_managed_local", "web_canvas", "python_frame"],
        "supports_artifacts": True,
        "supports_session_resumption": True,
        "usage_reporting": "token_usage",
        "billing_precision": "estimated",
        "supported_service_tiers": ["default"],
        "capability_verification_status": "catalog_verified",
        "documentation_url": "https://developers.openai.com/api/docs/guides/tools-shell",
        "last_verified_at": "2026-12-14T00:00:00+00:00",
    },
    ("self_managed_openai", "gpt-6-sol"): {
        "provider_id": "self_managed_openai",
        "model_id": "gpt-6-sol",
        "stage": "production",
        "supports_managed_coding": True,
        "supported_reasoning_efforts": ["none", "low", "medium", "high", "xhigh", "max"],
        "supported_environments": ["self_managed_local", "web_canvas", "python_frame"],
        "supports_artifacts": True,
        "supports_session_resumption": True,
        "usage_reporting": "token_usage",
        "billing_precision": "estimated",
        "supported_service_tiers": ["default"],
        "capability_verification_status": "catalog_verified",
        "documentation_url": "https://developers.openai.com/api/docs/guides/tools-shell",
        "last_verified_at": "2026-12-14T00:00:00+00:00",
    },
    # Stage 1 Structured Research & Creative Models
    ("openai", "gpt-5.4-mini"): {
        "provider_id": "openai",
        "model_id": "gpt-5.4-mini",
        "stage": "research",
        "supports_managed_coding": False,
        "supported_reasoning_efforts": ["none", "low", "medium", "high", "xhigh"],
        "supported_environments": ["responses_structured_json"],
        "supports_artifacts": False,
        "supports_session_resumption": False,
        "usage_reporting": "token_usage",
        "billing_precision": "estimated",
        "supported_service_tiers": ["default", "flex"],
        "capability_verification_status": "catalog_verified",
        "documentation_url": "https://developers.openai.com/api/docs/guides/structured-outputs",
        "last_verified_at": "2026-12-14T00:00:00+00:00",
    },
    ("openai", "gpt-5.4"): {
        "provider_id": "openai",
        "model_id": "gpt-5.4",
        "stage": "research",
        "supports_managed_coding": False,
        "supported_reasoning_efforts": ["none", "low", "medium", "high", "xhigh"],
        "supported_environments": ["responses_structured_json"],
        "supports_artifacts": False,
        "supports_session_resumption": False,
        "usage_reporting": "token_usage",
        "billing_precision": "estimated",
        "supported_service_tiers": ["default", "flex"],
        "capability_verification_status": "catalog_verified",
        "documentation_url": "https://developers.openai.com/api/docs/guides/structured-outputs",
        "last_verified_at": "2026-12-14T00:00:00+00:00",
    },
    ("anthropic", "claude-sonnet-5-5"): {
        "provider_id": "anthropic",
        "model_id": "claude-sonnet-5-5",
        "stage": "research",
        "supports_managed_coding": False,
        "supported_reasoning_efforts": ["low", "medium", "high", "xhigh", "max"],
        "supported_environments": ["messages_structured_json"],
        "supports_artifacts": False,
        "supports_session_resumption": False,
        "usage_reporting": "token_usage",
        "billing_precision": "estimated",
        "supported_service_tiers": ["default"],
        "capability_verification_status": "catalog_verified",
        "documentation_url": "https://platform.claude.com/docs/en/build-with-claude/structured-outputs",
        "last_verified_at": "2026-12-14T00:00:00+00:00",
    },
    ("gemini", "gemini-3.5-flash-lite"): {
        "provider_id": "gemini",
        "model_id": "gemini-3.5-flash-lite",
        "stage": "research",
        "supports_managed_coding": False,
        "supported_reasoning_efforts": ["minimal", "low", "medium", "high"],
        "supported_environments": ["generate_content_structured_json"],
        "supports_artifacts": False,
        "supports_session_resumption": False,
        "usage_reporting": "token_usage",
        "billing_precision": "estimated",
        "supported_service_tiers": ["default"],
        "capability_verification_status": "catalog_verified",
        "documentation_url": "https://ai.google.dev/api/generate-content",
        "last_verified_at": "2026-12-14T00:00:00+00:00",
    },
    ("gemini", "gemini-3.5-flash"): {
        "provider_id": "gemini",
        "model_id": "gemini-3.5-flash",
        "stage": "research",
        "supports_managed_coding": False,
        "supported_reasoning_efforts": ["minimal", "low", "medium", "high"],
        "supported_environments": ["generate_content_structured_json"],
        "supports_artifacts": False,
        "supports_session_resumption": False,
        "usage_reporting": "token_usage",
        "billing_precision": "estimated",
        "supported_service_tiers": ["default"],
        "capability_verification_status": "catalog_verified",
        "documentation_url": "https://ai.google.dev/api/generate-content",
        "last_verified_at": "2026-12-14T00:00:00+00:00",
    },
}


def _resolve_entitlement(
    provider_id: str,
    model_id: str,
    *,
    credentials: dict[str, Any] | None = None,
    readiness_report: dict[str, Any] | None = None,
) -> tuple[str, str, str | None]:
    rep = readiness_report or {}
    status = rep.get("status")
    verified_at = rep.get("last_verified_at")
    visible_models = set(rep.get("models") or ())
    if status == "ready":
        if not visible_models or model_id in visible_models:
            return "entitled", "live_session_verified", verified_at
        return "blocked", "api_probed", verified_at
    if status in {"missing_permission", "billing_required", "rate_limited", "invalid_credentials"}:
        return "blocked", "api_probed", verified_at
    if status == "not_connected":
        return "unconfigured", "catalog_verified", verified_at
    if credentials:
        if provider_id == "claude_managed" and (
            not credentials.get("agent_id") or not credentials.get("environment_id")
        ):
            return "unconfigured", "catalog_verified", verified_at
        if status == "untested" and visible_models and model_id not in visible_models:
            return "blocked", "api_probed", verified_at
        return (
            ("entitled", "api_probed", verified_at)
            if visible_models and model_id in visible_models
            else ("configured_unverified", "api_probed" if status == "untested" and verified_at else "catalog_verified", verified_at)
        )
    return "unconfigured", "catalog_verified", verified_at


def get_model_capability(
    provider_id: str,
    model_id: str,
    *,
    credentials: dict[str, Any] | None = None,
    readiness_report: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Return a full capability-registry entry for (provider_id, model_id), if cataloged."""
    base = _CATALOG.get((provider_id, model_id))
    if base is None:
        return None
    entitlement, ver_status, verified_at = _resolve_entitlement(
        provider_id, model_id, credentials=credentials, readiness_report=readiness_report,
    )
    entry = deepcopy(base)
    entry["registry_version"] = CAPABILITY_REGISTRY_VERSION
    entry["entitlement_status"] = entitlement
    entry["capability_verification_status"] = ver_status
    if verified_at:
        entry["last_verified_at"] = verified_at
    return entry


def list_model_capabilities(
    provider_id: str | None = None,
    *,
    credentials: dict[str, Any] | None = None,
    readiness_report: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """List versioned provider/model capability records, optionally filtered by provider_id."""
    out: list[dict[str, Any]] = []
    for (pid, mid), _ in _CATALOG.items():
        if provider_id and pid != provider_id:
            continue
        item = get_model_capability(pid, mid, credentials=credentials, readiness_report=readiness_report)
        if item is not None:
            out.append(item)
    return out
