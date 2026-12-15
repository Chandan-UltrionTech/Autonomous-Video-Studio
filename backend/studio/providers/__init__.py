"""Video Studio provider registry and connection probes."""

from copy import deepcopy
from datetime import UTC, datetime

from .capability_registry import (
    CAPABILITY_REGISTRY_VERSION,
    get_model_capability,
    list_model_capabilities,
)
from .coding_driver import get_coding_driver
from .http import ProviderError
from .production import (
    CLAUDE_MODEL_EFFORTS,
    MANAGED,
    OPENAI_DEFAULT_MODEL,
    OPENAI_MODEL_EFFORTS,
    cancel,
    collect,
    continue_openai_budget,
    openai_session_settings,
    poll,
    probe_access,
    recover_submission,
    submit,
    validate_managed_effort,
)
from .research import (
    DEFAULT_MODELS,
    RESEARCH_EFFORTS,
    available_models,
    generate_spec,
    probe_research_model,
    research_model,
)
from .self_managed import DEFAULT_SELF_MANAGED_MODEL, SELF_MANAGED_MODELS, probe_self_managed
from .speech_registry import SPEECH_PROVIDERS, speech_readiness
from .video_gen import VIDEO_GEN_ADAPTERS, get_video_gen_adapter


def _research_entry(provider_id, label, documentation_url, **extra):
    return {
        "provider_id": provider_id,
        "stage": "research",
        "label": label,
        "documentation_url": documentation_url,
        "supports": {
            "structured_output": True,
            "model_selection": True,
            "reasoning_effort": True,
            **extra,
        },
        "limits": {
            "default_model": DEFAULT_MODELS[provider_id],
            "max_output_tokens": 32768,
            "model_reasoning_efforts": RESEARCH_EFFORTS[provider_id],
        },
    }


def _managed_entry(provider_id, label, documentation_url, **limits):
    return {
        "provider_id": provider_id,
        "stage": "production",
        "label": label,
        "documentation_url": documentation_url,
        "supports": {
            "remote_sessions": True,
            "shell": True,
            "filesystem": True,
            "artifact_download": True,
            "resume": True,
            "cancel": True,
            "revision": True,
            "sandbox_render": False,
            "hybrid_render": True,
            "source_code_generation": True,
            "engines": ["web_canvas", "python_frame"],
            "stream_events": False,
            "poll_events": True,
            "model_selection": True,
            "cost_accounting": True,
        },
        "limits": {
            "network_access": "disabled",
            "project_zip_bytes": 32 * 1024**2,
            **limits,
        },
    }


PROVIDERS = [
    _research_entry(
        "openai",
        "OpenAI Responses",
        "https://developers.openai.com/api/docs/guides/structured-outputs",
        service_tier=True,
    ),
    _research_entry(
        "anthropic",
        "Anthropic Messages",
        "https://platform.claude.com/docs/en/build-with-claude/structured-outputs",
    ),
    _research_entry("gemini", "Gemini", "https://ai.google.dev/api/generate-content"),
    _managed_entry(
        "openai_agents",
        "OpenAI Agents API",
        "https://developers.openai.com/api/docs/guides/agents-api/overview",
        sandbox_sizes=["small", "medium", "large"],
        default_model=OPENAI_DEFAULT_MODEL,
        model_reasoning_efforts=OPENAI_MODEL_EFFORTS,
    ),
    _managed_entry(
        "claude_managed",
        "Claude Managed Agents",
        "https://platform.claude.com/docs/en/managed-agents/overview",
        sandbox_sizes=[],
        model_reasoning_efforts=CLAUDE_MODEL_EFFORTS,
    ),
    {
        "provider_id": "self_managed_openai",
        "stage": "production",
        "label": "Self-Managed OpenAI Coding Agent",
        "documentation_url": "https://developers.openai.com/api/docs/guides/tools-shell",
        "supports": {
            "remote_sessions": False,
            "self_managed": True,
            "shell": False,
            "filesystem": True,
            "artifact_download": True,
            "resume": True,
            "cancel": True,
            "revision": True,
            "sandbox_render": False,
            "hybrid_render": True,
            "source_code_generation": True,
            "engines": ["web_canvas", "python_frame"],
            "stream_events": False,
            "poll_events": True,
            "model_selection": True,
            "cost_accounting": True,
        },
        "limits": {
            "network_access": "disabled",
            "project_zip_bytes": 32 * 1024**2,
            "sandbox_sizes": [],
            "default_model": DEFAULT_SELF_MANAGED_MODEL,
            "model_reasoning_efforts": SELF_MANAGED_MODELS,
        },
    },
]
_ENTRIES = {entry["provider_id"]: entry for entry in PROVIDERS}
_SPEECH_IDS = {entry["provider_id"] for entry in SPEECH_PROVIDERS}
_VIDEO_GEN_IDS = set(VIDEO_GEN_ADAPTERS)
_STATUS = {
    "AUTH_REQUIRED": "not_connected",
    "API_PERMISSION_DENIED": "missing_permission",
    "REMOTE_SESSION_LOST": "missing_permission",
    "UNSAFE_PROVIDER_CONFIGURATION": "missing_permission",
    "UNSUPPORTED_CAPABILITY": "unsupported",
}


def readiness(provider_id: str, credentials: dict, *, probe: bool = False) -> dict:
    if provider_id in _SPEECH_IDS:
        return speech_readiness(provider_id, credentials, probe=probe)
    if provider_id in _VIDEO_GEN_IDS:
        adapter = get_video_gen_adapter(provider_id)
        report = {
            "provider_id": provider_id,
            "stage": "video_generation",
            "label": adapter.label,
            "documentation_url": adapter.documentation_url,
            "models": [m.to_dict() for m in adapter.models.values()],
            "last_verified_at": None,
        }
        if not credentials.get("api_key"):
            return {**report, "status": "not_connected", "reason": f"Configure an authorized {adapter.label} API key in Connections."}
        if not probe:
            return {**report, "status": "untested", "reason": "Credentials configured. Probe to verify model entitlement."}
        report["last_verified_at"] = datetime.now(UTC).isoformat()
        try:
            probed = adapter.probe(credentials)
            return {
                **report,
                "status": "ready",
                "reason": f"{adapter.label} authentication and model entitlement verified.",
                "probed_models": probed.get("models", []),
            }
        except ProviderError as error:
            return {**report, "status": _STATUS.get(error.code, "degraded"), "reason": str(error), "error_code": error.code}
    entry = _ENTRIES.get(provider_id)
    if entry is None:
        return {
            "provider_id": provider_id,
            "status": "unsupported",
            "reason": "This provider is unsupported.",
            "last_verified_at": None,
        }
    report = {**deepcopy(entry), "last_verified_at": None}
    if not credentials.get("api_key"):
        return {
            **report,
            "status": "not_connected",
            "reason": "Configure an authorized provider API key in Connections.",
        }
    if provider_id == "claude_managed" and (not credentials.get("agent_id") or not credentials.get("environment_id")):
        return {
            **report,
            "status": "not_connected",
            "reason": "Configure the Claude agent and restricted environment IDs.",
        }
    if not probe:
        return {
            **report,
            "status": "untested",
            "reason": "Credentials are configured. Run a connection probe.",
        }
    report["last_verified_at"] = datetime.now(UTC).isoformat()
    try:
        if provider_id in MANAGED:
            report.update(probe_access(provider_id, credentials))
            return {
                **report,
                "status": "untested",
                "reason": "Managed API read access and model visibility confirmed. Run a capped project to verify write access and artifact export.",
            }
        if provider_id == "self_managed_openai":
            report.update(probe_self_managed(credentials))
            return {
                **report,
                "status": "ready",
                "reason": "OpenAI model access and local isolated project validation verified.",
            }
        report["models"] = available_models(provider_id, credentials)
        if not report["models"]:
            return {
                **report,
                "status": "missing_permission",
                "reason": "API authentication succeeded. No usable generation model was listed.",
            }
        return {
            **report,
            "status": "ready",
            "reason": "API authentication and model listing verified. Monitor generation results for model-specific capabilities.",
        }
    except ProviderError as error:
        return {
            **report,
            "status": _STATUS.get(error.code, "degraded"),
            "reason": str(error),
            "error_code": error.code,
        }


__all__ = [
    "CAPABILITY_REGISTRY_VERSION",
    "PROVIDERS",
    "ProviderError",
    "cancel",
    "collect",
    "continue_openai_budget",
    "generate_spec",
    "get_coding_driver",
    "get_model_capability",
    "list_model_capabilities",
    "openai_session_settings",
    "poll",
    "probe_access",
    "probe_research_model",
    "readiness",
    "recover_submission",
    "research_model",
    "submit",
    "validate_managed_effort",
]
