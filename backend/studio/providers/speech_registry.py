"""Central registry and credential resolution for all speech providers."""

from __future__ import annotations

import os
from copy import deepcopy
from typing import Any

from .http import ProviderError
from .speech import OpenAIRealtimeAdapter
from .speech_base import SpeechAdapter
from .speech_edge import EdgeTTSAdapter
from .speech_elevenlabs import ElevenLabsAdapter
from .speech_extra import AzureSpeechAdapter, CartesiaAdapter, DeepgramAdapter, is_speech_provider_enabled
from .speech_gemini import GeminiTTSAdapter
from .speech_selfhosted import LocalSystemSpeechAdapter, SelfHostedKokoroAdapter

_ADAPTERS: dict[str, SpeechAdapter] = {
    "openai_realtime": OpenAIRealtimeAdapter(),
    "elevenlabs": ElevenLabsAdapter(),
    "gemini_tts": GeminiTTSAdapter(),
    "azure_speech": AzureSpeechAdapter(),
    "cartesia": CartesiaAdapter(),
    "deepgram": DeepgramAdapter(),
    "self_hosted_kokoro": SelfHostedKokoroAdapter(),
    "edge_tts": EdgeTTSAdapter(),
    "local_system": LocalSystemSpeechAdapter(),
}

SPEECH_ENV_KEYS = {
    "openai_realtime": "OPENAI_API_KEY",
    "elevenlabs": "ELEVENLABS_API_KEY",
    "gemini_tts": "GEMINI_API_KEY",
    "azure_speech": "AZURE_SPEECH_KEY",
    "cartesia": "CARTESIA_API_KEY",
    "deepgram": "DEEPGRAM_API_KEY",
}

SPEECH_PROVIDERS: list[dict[str, Any]] = [
    adapter.capabilities()
    for adapter in _ADAPTERS.values()
]

# Cloud/research fallback credentials ONLY between matching vendor APIs — never to self-hosted endpoints.
_VENDOR_FALLBACK = {
    "openai_realtime": "openai",
    "gemini_tts": "gemini",
}


def get_speech_adapter(provider_id: str) -> SpeechAdapter:
    from ..contracts import Error

    adapter = _ADAPTERS.get(provider_id)
    if adapter is None:
        raise Error("UNSUPPORTED_CAPABILITY", f"Speech provider '{provider_id}' is not registered.", 422)
    if not is_speech_provider_enabled(provider_id):
        raise Error("UNSUPPORTED_CAPABILITY", f"Speech provider '{provider_id}' is disabled by deployment policy.", 503)
    return adapter


def speech_env_credentials(conf, session, workspace_id: str, provider_id: str) -> dict[str, Any]:
    from ..db import Workspace

    if provider_id in {"local_system", "self_hosted_kokoro", "edge_tts"}:
        return {}
    organization = session.get(Workspace, workspace_id)
    if not conf.environment_workspace or not organization or organization.slug != conf.environment_workspace:
        return {}
    env_var = SPEECH_ENV_KEYS.get(provider_id)
    if not env_var:
        return {}
    key = os.getenv(env_var, "").strip()
    if not key:
        return {}
    creds: dict[str, Any] = {"api_key": key}
    if provider_id == "azure_speech" and os.getenv("AZURE_SPEECH_REGION"):
        creds["region"] = os.environ["AZURE_SPEECH_REGION"].strip()
    return creds


def speech_readiness(provider_id: str, credentials: dict[str, Any], *, probe: bool = False) -> dict[str, Any]:
    adapter = _ADAPTERS.get(provider_id)
    if adapter is None:
        return {
            "provider_id": provider_id,
            "stage": "speech",
            "status": "unsupported",
            "reason": "This speech provider is unsupported.",
            "supports": {},
            "limits": {},
            "last_verified_at": None,
        }
    if not is_speech_provider_enabled(provider_id):
        return adapter.capabilities() | {
            "status": "unsupported",
            "reason": "This speech provider is disabled by deployment feature flag.",
            "last_verified_at": None,
        }
    return deepcopy(adapter.validate_connection(credentials, probe=probe))


def resolve_speech_credentials(
    session,
    conf,
    workspace_id: str,
    provider_id: str,
    *,
    connection_id: str | None = None,
) -> tuple[str, str | None, dict[str, Any], str | None]:
    """Return (provider_id, connection_id_or_env, credentials, credential_source) without leaking cloud keys."""
    from sqlalchemy import select

    from ..contracts import Error
    from ..db import Connection
    from ..storage import decrypt
    from ..workflow import scoped

    get_speech_adapter(provider_id)
    if provider_id in {"local_system", "edge_tts"}:
        return provider_id, None, {}, "local"

    if connection_id and connection_id != "environment":
        row = scoped(session, Connection, connection_id, workspace_id)
        allowed = {provider_id}
        if provider_id in _VENDOR_FALLBACK:
            allowed.add(_VENDOR_FALLBACK[provider_id])
        if row.provider_id not in allowed:
            raise Error("PROVIDER_MISMATCH", "The selected connection belongs to another speech provider.", 422)
        return provider_id, row.id, decrypt(conf, row.encrypted), "workspace"

    direct = session.scalar(
        select(Connection).where(Connection.workspace_id == workspace_id, Connection.provider_id == provider_id)
    )
    if direct:
        return provider_id, direct.id, decrypt(conf, direct.encrypted), "workspace"

    fallback_pid = _VENDOR_FALLBACK.get(provider_id)
    if fallback_pid:
        fallback_conn = session.scalar(
            select(Connection).where(Connection.workspace_id == workspace_id, Connection.provider_id == fallback_pid)
        )
        if fallback_conn:
            return provider_id, fallback_conn.id, decrypt(conf, fallback_conn.encrypted), "workspace_shared"

    env_creds = speech_env_credentials(conf, session, workspace_id, provider_id)
    if env_creds:
        return provider_id, "environment", env_creds, "environment"

    raise Error("AUTH_REQUIRED", f"No authorized credential is configured for speech provider '{provider_id}'.", 503)


def speech_capability_list(session, conf, workspace_id: str) -> list[dict[str, Any]]:
    from sqlalchemy import select

    from ..db import Connection

    saved = {
        row.provider_id: row
        for row in session.scalars(select(Connection).where(Connection.workspace_id == workspace_id))
    }
    result: list[dict[str, Any]] = []
    for provider_id, adapter in _ADAPTERS.items():
        base = adapter.capabilities()
        item = saved.get(provider_id)
        shared_item = saved.get(_VENDOR_FALLBACK[provider_id]) if not item and provider_id in _VENDOR_FALLBACK else None
        env_creds = {} if (item or shared_item) else speech_env_credentials(conf, session, workspace_id, provider_id)

        if not is_speech_provider_enabled(provider_id):
            result.append(base | {
                "status": "unsupported",
                "reason": "Disabled by deployment feature flag.",
                "connection_id": item.id if item else None,
                "credential_source": None,
                "last_verified_at": None,
            })
            continue

        if provider_id in {"local_system", "edge_tts"}:
            meta = speech_readiness(provider_id, {}, probe=True)
            result.append(base | meta | {"connection_id": None, "credential_source": "local"})
            continue

        if item:
            meta = item.capabilities or {}
            # Reconcile fresh capability metadata while preserving saved verification state.
            merged_supports = base.get("supports", {}) | meta.get("supports", {})
            merged_limits = base.get("limits", {}) | meta.get("limits", {})
            result.append(
                base
                | meta
                | {
                    "supports": merged_supports,
                    "limits": merged_limits,
                    "connection_id": item.id,
                    "credential_source": "workspace",
                }
            )
        elif shared_item:
            # Shared OpenAI/Gemini credential exists, but speech capability must be validated separately!
            shared_status = shared_item.capabilities.get("status")
            meta = speech_readiness(provider_id, {"api_key": "shared"}, probe=False)
            if provider_id == "gemini_tts" and shared_status in {"ready", "untested"}:
                meta["reason"] = "Shared Gemini key is configured, but Gemini TTS model entitlement has not been separately verified."
            elif provider_id == "openai_realtime" and shared_status in {"ready", "untested"}:
                meta["reason"] = "Shared OpenAI key is configured. Test OpenAI Realtime Speech to verify Realtime audio access."
            result.append(
                base
                | meta
                | {
                    "connection_id": shared_item.id,
                    "credential_source": "workspace_shared",
                }
            )
        elif env_creds:
            meta = speech_readiness(provider_id, env_creds, probe=False)
            result.append(
                base
                | meta
                | {
                    "connection_id": "environment",
                    "credential_source": "environment",
                }
            )
        else:
            meta = speech_readiness(provider_id, {}, probe=False)
            result.append(
                base
                | meta
                | {
                    "connection_id": None,
                    "credential_source": None,
                }
            )
    return result


def safe_speech_error_status(err: ProviderError | Exception) -> int:
    from ..contracts import Error

    if isinstance(err, Error):
        return err.status
    return {
        "AUTH_REQUIRED": 401,
        "API_PERMISSION_DENIED": 403,
        "VOICE_NOT_FOUND": 404,
        "MODEL_UNAVAILABLE": 422,
        "LANGUAGE_UNSUPPORTED": 422,
        "UNSUPPORTED_CAPABILITY": 422,
        "PAID_PREVIEW_CONFIRMATION_REQUIRED": 402,
        "PAYMENT_REQUIRED": 402,
        "QUOTA_EXCEEDED": 402,
        "RATE_LIMITED": 429,
        "UNSAFE_PROVIDER_CONFIGURATION": 422,
        "PROVIDER_TIMEOUT": 504,
        "PROVIDER_UNAVAILABLE": 503,
    }.get(getattr(err, "code", ""), 422)
