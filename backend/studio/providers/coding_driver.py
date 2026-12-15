"""Unified CodingAgentDriver interface for managed and self-managed Stage 2 video coding backends."""

from __future__ import annotations

from typing import Any, Protocol

from .http import ProviderError
from .production import (
    MANAGED,
    openai_session_settings,
    validate_managed_effort,
)
from .production import cancel as managed_cancel
from .production import collect as managed_collect
from .production import poll as managed_poll
from .production import probe_access as managed_probe
from .production import recover_submission as managed_recover
from .production import submit as managed_submit
from .self_managed import (
    SELF_MANAGED_MODELS,
    cancel_self_managed,
    collect_self_managed,
    poll_self_managed,
    probe_self_managed,
    recover_self_managed,
    start_self_managed,
    validate_self_managed_settings,
)


class CodingAgentDriver(Protocol):
    provider_id: str

    def resolve_config(
        self, credentials: dict, requested_model: str | None, effort: str | None
    ) -> tuple[str, str | None]: ...

    def validate_model(self, model: str | None, effort: str | None) -> None: ...

    def probe(self, credentials: dict) -> dict[str, Any]: ...

    def start_execution(
        self,
        credentials: dict,
        attempt_ref: str,
        inputs: dict[str, Any],
        *,
        model: str | None = None,
    ) -> dict[str, Any]: ...

    def poll_execution(self, credentials: dict, remote_id: str) -> dict[str, Any]: ...

    def collect_outputs(self, credentials: dict, remote_id: str) -> dict[str, bytes]: ...

    def cancel_execution(self, credentials: dict, remote_id: str) -> bool: ...

    def recover_submission(self, credentials: dict, attempt_ref: str) -> dict[str, Any] | None: ...


class ManagedCodingDriver:
    def __init__(self, provider_id: str):
        if provider_id not in MANAGED:
            raise ProviderError("Unsupported managed coding provider.", "UNSUPPORTED_CAPABILITY")
        self.provider_id = provider_id

    def resolve_config(
        self, credentials: dict, requested_model: str | None, effort: str | None
    ) -> tuple[str, str | None]:
        if self.provider_id == "openai_agents":
            return openai_session_settings(credentials, requested_model, effort)
        model = requested_model or credentials.get("model") or "claude-sonnet-5-5"
        validate_managed_effort(self.provider_id, model, effort)
        return model, effort

    def validate_model(self, model: str | None, effort: str | None) -> None:
        validate_managed_effort(self.provider_id, model, effort)

    def probe(self, credentials: dict) -> dict[str, Any]:
        return managed_probe(self.provider_id, credentials)

    def start_execution(
        self,
        credentials: dict,
        attempt_ref: str,
        inputs: dict[str, Any],
        *,
        model: str | None = None,
    ) -> dict[str, Any]:
        return managed_submit(self.provider_id, credentials, attempt_ref, inputs, model=model)

    def poll_execution(self, credentials: dict, remote_id: str) -> dict[str, Any]:
        return managed_poll(self.provider_id, credentials, remote_id)

    def collect_outputs(self, credentials: dict, remote_id: str) -> dict[str, bytes]:
        return managed_collect(self.provider_id, credentials, remote_id)

    def cancel_execution(self, credentials: dict, remote_id: str) -> bool:
        return managed_cancel(self.provider_id, credentials, remote_id)

    def recover_submission(self, credentials: dict, attempt_ref: str) -> dict[str, Any] | None:
        return managed_recover(self.provider_id, credentials, attempt_ref)


class SelfManagedCodingDriver:
    provider_id = "self_managed_openai"

    def resolve_config(
        self, credentials: dict, requested_model: str | None, effort: str | None
    ) -> tuple[str, str | None]:
        return validate_self_managed_settings(credentials, requested_model, effort)

    def validate_model(self, model: str | None, effort: str | None) -> None:
        validate_self_managed_settings({}, model, effort)

    def probe(self, credentials: dict) -> dict[str, Any]:
        return probe_self_managed(credentials)

    def start_execution(
        self,
        credentials: dict,
        attempt_ref: str,
        inputs: dict[str, Any],
        *,
        model: str | None = None,
    ) -> dict[str, Any]:
        return start_self_managed(credentials, attempt_ref, inputs, model=model)

    def poll_execution(self, credentials: dict, remote_id: str) -> dict[str, Any]:
        return poll_self_managed(credentials, remote_id)

    def collect_outputs(self, credentials: dict, remote_id: str) -> dict[str, bytes]:
        return collect_self_managed(credentials, remote_id)

    def cancel_execution(self, credentials: dict, remote_id: str) -> bool:
        return cancel_self_managed(remote_id)

    def recover_submission(self, credentials: dict, attempt_ref: str) -> dict[str, Any] | None:
        return recover_self_managed(attempt_ref)


def get_coding_driver(provider_id: str) -> CodingAgentDriver:
    if provider_id in MANAGED:
        return ManagedCodingDriver(provider_id)
    if provider_id == "self_managed_openai":
        return SelfManagedCodingDriver()
    raise ProviderError(f"Unsupported video coding provider: {provider_id}", "UNSUPPORTED_CAPABILITY")


__all__ = [
    "CodingAgentDriver",
    "ManagedCodingDriver",
    "SELF_MANAGED_MODELS",
    "SelfManagedCodingDriver",
    "get_coding_driver",
]
