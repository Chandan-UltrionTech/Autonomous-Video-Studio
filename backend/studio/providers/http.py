"""Fixed-origin transport for provider operations. Provider bodies never become log messages."""

import json
import re

import httpx

from studio import spending


class ProviderError(RuntimeError):
    def __init__(
        self,
        message: str,
        code: str = "PROVIDER_UNAVAILABLE",
        retriable: bool = False,
        *,
        usage: dict | None = None,
        request_id: str | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.retriable = retriable
        self.usage = usage
        self.request_id = request_id


OPENAI = "https://api.openai.com/v1"
CLAUDE = "https://api.anthropic.com/v1"
GEMINI = "https://generativelanguage.googleapis.com/v1beta"
CLAUDE_MANAGED = "managed-agents-2026-04-01"
_SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
_REQUEST_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_:.\-]{0,127}\Z")


def path_segment(value, label="identifier") -> str:
    if not isinstance(value, str) or not _SEGMENT.fullmatch(value):
        raise ProviderError(f"Invalid provider {label}.", "INVALID_PROVIDER_CONFIGURATION")
    return value


def client(provider: str, credentials: dict) -> httpx.Client:
    key = credentials.get("api_key")
    if not isinstance(key, str) or not key.strip():
        raise ProviderError("Configure the provider API key in Connections.", "AUTH_REQUIRED")
    if not key.isascii() or any(ord(char) < 32 or ord(char) == 127 for char in key):
        raise ProviderError("The configured provider key is malformed.", "AUTH_REQUIRED")
    if provider in {"openai", "openai_agents"}:
        headers = {"Authorization": f"Bearer {key}"}
        origin = OPENAI
        if provider == "openai_agents":
            headers["OpenAI-Beta"] = "agents=v1"
    elif provider in {"anthropic", "claude_managed"}:
        headers = {"x-api-key": key, "anthropic-version": "2026-10-21"}
        origin = CLAUDE
        if provider == "claude_managed":
            headers["anthropic-beta"] = CLAUDE_MANAGED
        if credentials.get("workspace_id"):
            headers["anthropic-workspace-id"] = path_segment(credentials["workspace_id"], "workspace ID")
    else:
        headers = {"x-goog-api-key": key}
        origin = GEMINI
    return spending.http_client(
        base_url=origin,
        headers=headers,
        timeout=httpx.Timeout(120, connect=10),
        follow_redirects=False,
        trust_env=False,
    )


def _response_error(status: int, content: bytes, ambiguous: bool) -> ProviderError:
    try:
        body = json.loads(content)
    except (ValueError, UnicodeError):
        body = None
    error = body.get("error") if isinstance(body, dict) else None
    code = error.get("code") if isinstance(error, dict) else None
    err_type = error.get("type") if isinstance(error, dict) else None
    if status == 401:
        return ProviderError(
            "The provider rejected its configured credential (HTTP 401).",
            "AUTH_REQUIRED",
        )
    if status == 403:
        return ProviderError(
            "The provider denied access (HTTP 403). Check API scopes, workspace and entitlement.",
            "API_PERMISSION_DENIED",
        )
    if status == 404:
        return ProviderError(
            "The provider endpoint, model or configured resource was unavailable (HTTP 404).",
            "REMOTE_SESSION_LOST",
        )
    if status == 402 or (
        status == 429
        and (
            err_type == "insufficient_quota"
            or code in {"insufficient_quota", "credit_balance_exhausted", "usage_limit_exceeded", "billing_hard_limit_reached"}
        )
    ):
        return ProviderError(
            "The provider account has no available billing credits or quota capacity.",
            "PAYMENT_REQUIRED",
        )
    if status == 429:
        return ProviderError("The provider rate limit was reached (HTTP 429).", "RATE_LIMITED", True)
    if ambiguous and (status in {408, 409} or status >= 500):
        return _submission_unknown()
    if status >= 500 or status == 408:
        return ProviderError(f"The provider returned HTTP {status}.", "PROVIDER_UNAVAILABLE", True)
    if 400 <= status < 500:
        return ProviderError(
            f"The provider rejected the request or configuration (HTTP {status}).",
            "INVALID_PROVIDER_CONFIGURATION",
        )
    return ProviderError(f"Unexpected provider response (HTTP {status}).")


def _submission_unknown() -> ProviderError:
    return ProviderError(
        "The provider may have accepted the operation. Reconcile its record before retrying.",
        "REMOTE_SUBMISSION_UNKNOWN",
    )


def request(
    http: httpx.Client,
    method: str,
    path: str,
    *,
    binary: bool = False,
    limit: int = 2_000_000,
    ambiguous: bool = False,
    **kwargs,
) -> tuple[dict | bytes, str | None]:
    try:
        with http.stream(method, path, **kwargs) as response:
            if not response.is_success:
                error_body = next(response.iter_bytes(chunk_size=16384), b"")
                raise _response_error(response.status_code, error_body, ambiguous)
            chunks = bytearray()
            for chunk in response.iter_bytes(chunk_size=65536):
                chunks.extend(chunk)
                if len(chunks) > limit:
                    if ambiguous:
                        raise _submission_unknown()
                    raise ProviderError(
                        "The provider response exceeded the download limit.",
                        "ARTIFACT_TOO_LARGE",
                    )
            request_id = response.headers.get("x-request-id") or response.headers.get("request-id")
            if not request_id or not _REQUEST_ID.fullmatch(request_id):
                request_id = None
    except httpx.RequestError:
        if ambiguous:
            raise _submission_unknown() from None
        raise ProviderError("The provider request did not complete.", "PROVIDER_UNAVAILABLE", True) from None
    if binary:
        return bytes(chunks), request_id
    if not chunks:
        return {}, request_id
    try:
        parsed = json.loads(chunks)
    except (ValueError, UnicodeError):
        if ambiguous:
            raise _submission_unknown() from None
        raise ProviderError("The provider returned malformed JSON.") from None
    if not isinstance(parsed, dict):
        if ambiguous:
            raise _submission_unknown()
        raise ProviderError("The provider returned an unexpected JSON response.")
    return parsed, request_id


def pages(http: httpx.Client, path: str, params: dict, *, cursor_style: str, limit: int = 12):
    """Fail closed if enumeration cannot complete within the bounded scan."""
    query = params.copy()
    for _ in range(limit):
        response, _ = request(http, "GET", path, params=query)
        rows = response.get("data")
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise ProviderError("The provider returned an invalid list response.")
        yield from rows
        if cursor_style == "openai":
            if not response.get("has_more"):
                return
            cursor, parameter = response.get("last_id"), "after"
        elif cursor_style == "claude_models":
            if not response.get("has_more"):
                return
            cursor, parameter = response.get("last_id"), "after_id"
        else:
            cursor, parameter = response.get("next_page"), "page"
            if cursor is None:
                return
        if not isinstance(cursor, str) or not cursor or cursor == query.get(parameter):
            raise ProviderError("The provider returned an invalid pagination cursor.")
        query[parameter] = cursor
    raise ProviderError(
        "Provider enumeration reached its safe page limit.",
        "PROVIDER_UNAVAILABLE",
        True,
    )
