import os

from sqlalchemy import select

from .contracts import Error, digest
from .db import Connection, Workspace, db, now
from .instagram import _configuration as instagram_oauth_configuration
from .providers import PROVIDERS, readiness
from .providers.speech_registry import speech_capability_list
from .storage import decrypt
from .video_gen_service import video_gen_capability_list
from .workflow import audit, scoped
from .youtube import _configuration as youtube_oauth_configuration

ENV_KEYS = {
    "openai": "OPENAI_API_KEY",
    "openai_agents": "OPENAI_API_KEY",
    "self_managed_openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "claude_managed": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "gemini_omni": "GEMINI_API_KEY",
    "veo": "GEMINI_API_KEY",
    "runway": "RUNWAYML_API_SECRET",
}
EXTRAS = [
    ("codex_sdk", "production", "Self-hosted Codex", "A dedicated isolated SDK worker is required."),
    ("claude_agent_sdk", "production", "Self-hosted Claude", "A dedicated isolated SDK worker is required."),
    ("postiz", "publish", "Postiz", "The optional Postiz connector is unavailable."),
]


def env_credentials(conf, session, workspace, provider):
    organization = session.get(Workspace, workspace)
    if not conf.environment_workspace or organization.slug != conf.environment_workspace:
        return {}
    key = os.getenv(ENV_KEYS.get(provider, "STUDIO_NO_PROVIDER_KEY"))
    if not key:
        return {}
    configured = {"api_key": key}
    for name, env in {
        "agent_id": "STUDIO_CLAUDE_AGENT_ID",
        "environment_id": "STUDIO_CLAUDE_ENVIRONMENT_ID",
        "workspace_id": "STUDIO_CLAUDE_WORKSPACE_ID",
    }.items():
        if provider == "claude_managed" and os.getenv(env):
            configured[name] = os.environ[env]
    return configured


def capability_list(session, conf, workspace):
    from .providers.capability_registry import CAPABILITY_REGISTRY_VERSION, list_model_capabilities

    saved = {
        item.provider_id: item
        for item in session.scalars(select(Connection).where(Connection.workspace_id == workspace))
    }
    result = []
    for entry in PROVIDERS:
        provider = entry["provider_id"]
        item = saved.get(provider)
        environment = {} if item else env_credentials(conf, session, workspace, provider)
        metadata = item.capabilities if item else readiness(provider, environment)
        # A saved probe can predate the current adapter's capability contract.
        creds_for_registry = decrypt(conf, item.encrypted) if item else environment
        result.append(
            entry | metadata | {
                "limits": metadata.get("limits", {}) | entry.get("limits", {}),
                "connection_id": item.id if item else None,
                "credential_source": "workspace" if item else "environment" if environment else None,
                "capability_registry_version": CAPABILITY_REGISTRY_VERSION,
                "model_capabilities": list_model_capabilities(
                    provider,
                    credentials=creds_for_registry,
                    readiness_report=metadata,
                ),
            }
        )
    youtube_status, youtube_reason = _oauth_setup(conf, youtube_oauth_configuration)
    result.append(
        {
            "provider_id": "youtube",
            "stage": "publish",
            "label": "YouTube",
            "status": youtube_status,
            "reason": youtube_reason,
            "documentation_url": "https://developers.google.com/youtube/data/guides/authentication",
            "supports": {"resumable_upload": True},
            "last_verified_at": None,
        }
    )
    instagram_status, instagram_reason = _oauth_setup(conf, instagram_oauth_configuration)
    result.append(
        {
            "provider_id": "instagram",
            "stage": "publish",
            "label": "Instagram",
            "status": instagram_status,
            "reason": instagram_reason,
            "documentation_url": "https://www.postman.com/meta/instagram/collection/6yqw8pt/instagram-api",
            "supports": {"reels_publish": True},
            "last_verified_at": None,
        }
    )
    result += [
        {
            "provider_id": identifier,
            "stage": stage,
            "label": label,
            "status": "unsupported",
            "reason": why,
            "supports": {},
            "last_verified_at": None,
        }
        for identifier, stage, label, why in EXTRAS
    ]
    result += speech_capability_list(session, conf, workspace)
    result += video_gen_capability_list(session, conf, workspace)
    return result


def _oauth_setup(conf, configure):
    try:
        configure(conf)
    except Error as error:
        return "not_connected", str(error)
    return "untested", "The server is configured for OAuth. Authorize an account to verify access."


def styles():
    from .media import renderer_status
    from .media.sandbox_runner import dynamic_renderer_status
    from .media.voice_audition import available_voice_auditions
    from .providers.speech import REALTIME_VOICES

    status = renderer_status()
    dynamic = dynamic_renderer_status()
    all_ready = bool(status["ready"] and (dynamic["web_canvas_ready"] or dynamic["python_frame_ready"]))
    local_voices = list(status.get("voice_ids", [])) if status.get("voice_engine") else []
    voices = list(REALTIME_VOICES) + local_voices
    previews = available_voice_auditions()
    dynamic_styles = [
        ("motion_graphics", "Dynamic agent-authored motion graphics (web_canvas / python_frame)"),
        ("mascot", "Dynamic agent-authored 2D mascot animation"),
        ("doodle", "Dynamic agent-authored whiteboard / doodle animation"),
        ("comics", "Dynamic agent-authored motion comics & panels"),
        ("animated_documentary", "Dynamic agent-authored documentary graphics & maps"),
        ("custom", "Custom scene-specific animation authored by VIDEO CODING AGENT"),
    ]
    return [
        {
            "id": style,
            "label": style.replace("_", " ").title(),
            "status": "ready" if (all_ready if style not in {"animated_documentary", "custom"} else dynamic["web_canvas_ready"]) else "unsupported",
            "template_version": "2.0.0",
            "license": description,
            "voice_ids": voices,
            "voice_previews": previews,
        }
        for style, description in dynamic_styles
    ] + [
        {
            "id": "complex_3d",
            "label": "Complex 3D",
            "status": "unsupported",
            "reason": "A dedicated GPU 3D rendering runtime (Blender/WebGPU farm) is not provisioned.",
        }
    ]


def resolve(session, conf, workspace, requested, stage, *, prior_provider=None, prior_connection=None, prior_hash=None):
    old = bool(prior_provider)
    provider_id = prior_provider or requested["provider"]
    pinned = prior_connection if old else requested.get("connection_id")
    entries = {row["provider_id"]: row for row in PROVIDERS if row["stage"] == stage}
    if provider_id != "auto" and provider_id not in entries:
        raise Error("UNSUPPORTED_CAPABILITY", "The selected production adapter is not installed.", 503)
    if pinned and pinned != "environment":
        record = scoped(session, Connection, pinned, workspace)
        if record.provider_id not in entries or provider_id not in ("auto", record.provider_id):
            raise Error("PROVIDER_MISMATCH", "The selected credential belongs to another provider.")
        creds = decrypt(conf, record.encrypted)
        if prior_hash and digest(creds) != prior_hash:
            raise Error("API_PERMISSION_DENIED", "Restore the credential used for the existing remote session.")
        return record.provider_id, record.id, creds
    options = [provider_id] if provider_id != "auto" else list(entries)
    for name in options:
        if pinned != "environment":
            record = session.scalar(
                select(Connection).where(Connection.workspace_id == workspace, Connection.provider_id == name)
            )
            if record and record.capabilities.get("status") not in (
                "missing_permission",
                "not_connected",
                "unsupported",
            ):
                return name, record.id, decrypt(conf, record.encrypted)
        creds = env_credentials(conf, session, workspace, name)
        if creds and readiness(name, creds)["status"] == "untested":
            if prior_hash and digest(creds) != prior_hash:
                raise Error("API_PERMISSION_DENIED", "Restore the credential used for the existing remote session.")
            return name, "environment", creds
    raise Error("AUTH_REQUIRED", f"No authorized credential is configured for {stage} provider {provider_id}.", 503)


def probe_connection(conf, workspace, user, identifier):
    with db(conf) as session:
        row = scoped(session, Connection, identifier, workspace)
        encrypted = row.encrypted
        report = readiness(row.provider_id, decrypt(conf, encrypted), probe=True)
    with db(conf, write=True) as session:
        row = scoped(session, Connection, identifier, workspace)
        if row.encrypted != encrypted:
            raise Error("CONNECTION_CHANGED", "The connection changed during its test. Run the test again.")
        row.capabilities = row.capabilities | report | {"last_verified_at": report.get("last_verified_at") or now()}
        audit(session, workspace, user, "connection.tested", row.id, status=report["status"])
        return {"id": row.id} | row.capabilities
