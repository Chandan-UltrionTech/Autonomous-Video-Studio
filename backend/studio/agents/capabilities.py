"""Capability discovery and validation for multi-agent model & provider selection."""

from __future__ import annotations

from typing import Any

from ..providers import PROVIDERS
from ..providers.capability_registry import (
    CAPABILITY_REGISTRY_VERSION,
    get_model_capability,
    list_model_capabilities,
)
from ..providers.coding_driver import get_coding_driver
from ..providers.http import ProviderError
from ..providers.research import DEFAULT_MODELS, RESEARCH_EFFORTS, research_model
from ..reference_delivery import _OPENAI_IMAGE_MODELS


def provider_capabilities_index() -> dict[str, dict[str, Any]]:
    return {entry["provider_id"]: entry for entry in PROVIDERS}


def capability_registry_snapshot(
    provider_id: str | None = None,
    *,
    credentials: dict[str, Any] | None = None,
    readiness_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return the versioned provider/model capability catalog."""
    return {
        "registry_version": CAPABILITY_REGISTRY_VERSION,
        "models": list_model_capabilities(
            provider_id,
            credentials=credentials,
            readiness_report=readiness_report,
        ),
    }


def validate_agent_model_capability(
    *,
    role: str,
    provider: str,
    model: str | None,
    reasoning_effort: str | None,
    requires_vision: bool = False,
    requires_coding: bool = False,
) -> dict[str, Any]:
    """Validate that the resolved provider/model/effort genuinely supports the specialist's requirements."""
    if provider == "auto":
        return {
            "provider": "auto",
            "model": model,
            "reasoning_effort": reasoning_effort,
            "supports_structured_output": not requires_coding,
            "supports_vision": False,
            "supports_coding": requires_coding,
        }
    if requires_coding:
        try:
            driver = get_coding_driver(provider)
            default_model = (provider_capabilities_index().get(provider) or {}).get("limits", {}).get("default_model")
            effective_model = model or default_model
            if effective_model or reasoning_effort is not None:
                driver.validate_model(effective_model, reasoning_effort)
        except ProviderError as exc:
            raise ProviderError(
                f"Agent '{role}' coding model validation failed: {exc}",
                exc.code,
                exc.retriable,
            ) from None
        cap_entry = get_model_capability(provider, effective_model) if effective_model else None
        return {
            "provider": provider,
            "model": effective_model,
            "reasoning_effort": reasoning_effort,
            "supports_structured_output": False,
            "supports_vision": False,
            "supports_coding": True,
            "capability_registry_version": CAPABILITY_REGISTRY_VERSION,
            "capability": cap_entry,
        }

    if provider not in DEFAULT_MODELS:
        raise ProviderError(
            f"Provider '{provider}' does not support structured creative reasoning for '{role}'.",
            "UNSUPPORTED_CAPABILITY",
        )
    resolved_model = research_model(provider, {}, model, reasoning_effort)
    supports_vision = provider == "openai" and resolved_model in _OPENAI_IMAGE_MODELS
    if requires_vision and not supports_vision:
        raise ProviderError(
            f"Agent '{role}' requires vision support, which '{provider}/{resolved_model}' does not advertise.",
            "UNSUPPORTED_CAPABILITY",
        )
    return {
        "provider": provider,
        "model": resolved_model,
        "reasoning_effort": reasoning_effort,
        "supports_structured_output": True,
        "supports_vision": supports_vision,
        "supports_coding": False,
        "supported_efforts": list(RESEARCH_EFFORTS.get(provider, {}).get(resolved_model, ())),
    }
