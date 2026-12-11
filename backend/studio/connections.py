import os
from functools import lru_cache

from sqlalchemy import select

from .contracts import Error, digest
from .db import Connection, Workspace, db, now
from .providers import PROVIDERS, readiness
from .storage import decrypt
from .workflow import audit, scoped

ENV_KEYS = {
    "openai": "OPENAI_API_KEY",
    "openai_agents": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "claude_managed": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
}
EXTRAS = [
    ("codex_sdk", "production", "Self-hosted Codex", "A dedicated isolated SDK worker is required."),
    ("claude_agent_sdk", "production", "Self-hosted Claude", "A dedicated isolated SDK worker is required."),
    (
        "instagram",
        "publish",
        "Instagram",
        "Instagram publishing requires an eligible account and a configured connector.",
    ),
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
    saved = {
        item.provider_id: item
        for item in session.scalars(select(Connection).where(Connection.workspace_id == workspace))
    }
    result = []
    for entry in PROVIDERS:
        provider = entry["provider_id"]
        item = saved.get(provider)
        metadata = (
            item.capabilities if item else readiness(provider, env_credentials(conf, session, workspace, provider))
        )
        result.append(entry | metadata | {"connection_id": item.id if item else None})
    youtube_status = (
        "untested"
        if os.getenv("GOOGLE_OAUTH_CLIENT_ID") and os.getenv("GOOGLE_OAUTH_CLIENT_SECRET")
        else "not_connected"
    )
    result.append(
        {
            "provider_id": "youtube",
            "stage": "publish",
            "label": "YouTube",
            "status": youtube_status,
            "reason": "Connect and authorize a designated YouTube channel using Google OAuth.",
            "supports": {"resumable_upload": True},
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
    return result


@lru_cache(maxsize=1)
def styles():
    from .media import renderer_status

    status = renderer_status()
    return [
        {
            "id": style,
            "label": style.replace("_", " ").title(),
            "status": "ready" if status["ready"] else "unsupported",
            "template_version": status["template_version"],
            "license": "Original repository-owned template",
            "voice_ids": status.get("voice_ids", []),
        }
        for style in status["styles"]
    ] + [
        {"id": style, "label": style.replace("_", " ").title(), "status": "unsupported", "reason": why}
        for style, why in status["unavailable_styles"].items()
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
