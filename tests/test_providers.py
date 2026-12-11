import json

import httpx
import pytest

from backend.studio import providers

KEY = {"api_key": "test credential"}
SCHEMA = {
    "type": "object",
    "properties": {"title": {"type": "string", "minLength": 2}},
    "required": ["title"],
}


@pytest.fixture
def sandbox_http(monkeypatch):
    original_client = httpx.Client

    def install(handler):
        monkeypatch.setattr(
            httpx,
            "Client",
            lambda **kwargs: original_client(transport=httpx.MockTransport(handler), **kwargs),
        )

    return install


def test_disconnected_provider_does_not_request_network(sandbox_http):
    sandbox_http(lambda request: pytest.fail("A disconnected provider called the network"))
    connection = providers.readiness("openai_agents", {}, probe=True)
    assert connection["status"] == "not_connected"
    assert connection["last_verified_at"] is None


@pytest.mark.parametrize(
    ("provider_id", "host", "path", "body_result", "usage"),
    [
        (
            "openai",
            "api.openai.com",
            "/v1/responses",
            {
                "status": "completed",
                "model": "test-model-version",
                "output": [
                    {
                        "type": "message",
                        "content": [{"type": "output_text", "text": '{"title":"Story"}'}],
                    }
                ],
                "usage": {"input_tokens": 2, "output_tokens": 3},
            },
            {"input_tokens": 2, "output_tokens": 3},
        ),
        (
            "anthropic",
            "api.anthropic.com",
            "/v1/messages",
            {
                "stop_reason": "end_turn",
                "model": "test-model-version",
                "content": [{"type": "text", "text": '{"title":"Story"}'}],
                "usage": {"input_tokens": 2, "output_tokens": 3},
            },
            {"input_tokens": 2, "output_tokens": 3},
        ),
        (
            "gemini",
            "generativelanguage.googleapis.com",
            "/v1beta/models/test-model:generateContent",
            {
                "modelVersion": "test-model-version",
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {"parts": [{"text": '{"title":"Story"}'}]},
                    }
                ],
                "usageMetadata": {"promptTokenCount": 2, "candidatesTokenCount": 3},
            },
            {"input_tokens": 2, "output_tokens": 3},
        ),
    ],
)
def test_stage1_uses_the_selected_provider_and_records_resolved_model(
    sandbox_http,
    provider_id,
    host,
    path,
    body_result,
    usage,
):
    def respond(request):
        assert (request.url.host, request.url.path) == (host, path)
        payload = json.loads(request.content)
        if provider_id == "openai":
            assert payload["text"]["format"]["strict"] is True
            assert payload["max_output_tokens"] == 2048
            assert payload["store"] is False
        elif provider_id == "anthropic":
            assert payload["output_config"]["format"]["type"] == "json_schema"
            assert payload["max_tokens"] == 2048
        else:
            assert payload["generationConfig"]["responseMimeType"] == "application/json"
            assert request.headers["x-goog-api-key"] == KEY["api_key"]
            assert KEY["api_key"] not in str(request.url)
        return httpx.Response(200, json=body_result)

    sandbox_http(respond)
    result = providers.generate_spec(provider_id, KEY, "test-model", "A topic", SCHEMA, {"max_output_tokens": 2048})
    assert result["spec"] == {"title": "Story"}
    assert result["model"] == "test-model-version"
    assert result["usage"] == usage


def test_stage1_enforces_original_schema(sandbox_http):
    sandbox_http(
        lambda _request: httpx.Response(
            200,
            json={
                "status": "completed",
                "output": [
                    {
                        "type": "message",
                        "content": [{"type": "output_text", "text": '{"title":"A"}'}],
                    }
                ],
            },
        )
    )
    with pytest.raises(providers.ProviderError) as error:
        providers.generate_spec("openai", KEY, "test-model", "A topic", SCHEMA, {})
    assert error.value.code == "SPEC_INVALID"


def test_openai_creates_an_isolated_session_and_persists_correlation(sandbox_http):
    def respond(request):
        assert request.url.path == "/v1/agents/sessions"
        assert request.headers["OpenAI-Beta"] == "agents=v1"
        payload = json.loads(request.content)
        assert payload["environment"]["network"] == {"access": "disabled"}
        assert payload["metadata"]["studio_ref"] == "attempt-5"
        assert payload["spend_control"] == {"limit": 25}
        assert KEY["api_key"] not in request.content.decode()
        return httpx.Response(200, json={"id": "sess_1", "environment": {"id": "env_1"}})

    sandbox_http(respond)
    result = providers.submit("openai_agents", KEY, "attempt-5", {"budget_cents": 25})
    assert result["remote_id"] == "sess_1"
    assert result["environment_id"] == "env_1"


def test_ambiguous_openai_creation_never_retries_post_automatically(sandbox_http):
    calls = []

    def respond(request):
        calls.append(request.method)
        if request.method == "POST":
            raise httpx.ReadTimeout("Ambiguous timeout", request=request)
        return httpx.Response(200, json={"data": [], "has_more": False})

    sandbox_http(respond)
    with pytest.raises(providers.ProviderError) as error:
        providers.submit("openai_agents", KEY, "attempt-5", {"budget_cents": 25})
    assert error.value.code == "REMOTE_SUBMISSION_UNKNOWN"
    assert error.value.retriable is False
    assert calls.count("POST") == 1


def test_provider_errors_do_not_leak_upstream_response(sandbox_http):
    sandbox_http(lambda _request: httpx.Response(403, json={"error": KEY["api_key"]}))
    status = providers.readiness("openai_agents", KEY, probe=True)
    assert status["status"] == "missing_permission"
    assert KEY["api_key"] not in status["reason"]


def test_recover_openai_session_uses_exact_reference_and_never_creates(sandbox_http):
    def respond(request):
        assert request.method == "GET"
        assert request.url.params.get("metadata[studio_ref]") == "attempt-5"
        data = [
            {"id": "sess_other", "metadata": {"studio_ref": "other"}},
            {"id": "sess_original", "metadata": {"studio_ref": "attempt-5"}},
        ]
        return httpx.Response(200, json={"data": data, "has_more": False})

    sandbox_http(respond)
    result = providers.recover_submission("openai_agents", KEY, "attempt-5")
    assert result["remote_id"] == "sess_original"


def test_openai_collect_checks_turn_scope_path_and_byte_count(sandbox_http):
    def respond(request):
        path = request.url.path
        if path.endswith("/turns"):
            return httpx.Response(
                200,
                json={
                    "data": [{"id": "turn_a", "status": "completed"}],
                    "has_more": False,
                },
            )
        if path.endswith("/artifacts"):
            source_path = "/workspace/outputs/composition.json"
            rows = [
                {
                    "id": "artifact_other",
                    "path": source_path,
                    "turn_id": "turn_b",
                    "size_bytes": 2,
                },
                {
                    "id": "artifact_bad",
                    "path": "/workspace/outputs/../../composition.json",
                    "turn_id": "turn_a",
                    "size_bytes": 2,
                },
                {
                    "id": "artifact_valid",
                    "path": source_path,
                    "turn_id": "turn_a",
                    "size_bytes": 2,
                },
            ]
            return httpx.Response(200, json={"data": rows, "has_more": False})
        assert path.endswith("/artifacts/artifact_valid/content")
        return httpx.Response(200, content=b"{}")

    sandbox_http(respond)
    assert providers.collect("openai_agents", KEY, "sess_1") == {"composition.json": b"{}"}


CLAUDE = {**KEY, "agent_id": "agent_1", "environment_id": "env_1"}


def test_claude_session_pins_only_stock_sandbox_tools_and_mounts_files(sandbox_http):
    def respond(request):
        assert request.headers["anthropic-beta"] == "managed-agents-2026-04-01"
        if request.url.path.endswith("/env_1"):
            return httpx.Response(
                200,
                json={"config": {"type": "cloud", "networking": {"type": "limited"}}},
            )
        if request.url.path.endswith("/agent_1"):
            return httpx.Response(
                200,
                json={
                    "id": "agent_1",
                    "version": 2,
                    "execution_identity": {"type": "service_account"},
                    "model": {"id": "claude-sonnet-5-5"},
                },
            )
        if request.url.path.endswith("/files"):
            assert "multipart/form-data" in request.headers["content-type"]
            return httpx.Response(201, json={"id": "file_1"})
        assert request.url.path == "/v1/sessions"
        body = json.loads(request.content)
        assert body["agent"]["version"] == 2
        assert body["agent"]["mcp_servers"] == []
        assert body["agent"]["skills"] == []
        assert body["vault_ids"] == []
        assert body["agent"]["tools"][0]["default_config"] == {"enabled": False}
        assert body["resources"] == [
            {
                "type": "file",
                "file_id": "file_1",
                "mount_path": "/production-inputs.json",
            }
        ]
        assert body["initial_events"][0]["type"] == "user.message"
        assert body["budget"]["max_list_cost"] == {"amount": "25", "currency": "USD"}
        assert KEY["api_key"] not in request.content.decode()
        return httpx.Response(
            200,
            json={"id": "sesn_1", "environment_id": "env_1", "agent": body["agent"]},
        )

    sandbox_http(respond)
    session = providers.submit("claude_managed", CLAUDE, "attempt-1", {"budget_cents": 25})
    assert session["remote_id"] == "sesn_1"
    assert session["agent_version"] == 2


def test_claude_idle_without_terminal_event_is_not_completion(sandbox_http):
    def respond(request):
        if request.url.path.endswith("/events"):
            return httpx.Response(
                200,
                json={"data": [{"type": "agent.message", "text": "pretend finished"}]},
            )
        return httpx.Response(200, json={"status": "idle"})

    sandbox_http(respond)
    snapshot = providers.poll("claude_managed", CLAUDE, "sesn_1")
    assert snapshot["status"] == "running"
    assert "pretend finished" not in str(snapshot)


def test_claude_artifacts_require_matching_scope_and_exact_safe_basename(sandbox_http):
    def respond(request):
        if request.url.path.endswith("/files"):
            assert request.url.params.get("scope_id") == "sesn_1"
            assert request.headers["anthropic-beta"] == "managed-agents-2026-04-01"
            rows = [
                {
                    "id": "file_0",
                    "scope": {"id": "sesn_1"},
                    "filename": "../composition.json",
                    "downloadable": True,
                    "size_bytes": 2,
                },
                {
                    "id": "file_2",
                    "scope": {"id": "sesn_2"},
                    "filename": "composition.json",
                    "downloadable": True,
                    "size_bytes": 2,
                },
                {
                    "id": "file_3",
                    "scope": {"id": "sesn_1"},
                    "filename": "composition.json",
                    "downloadable": True,
                    "size_bytes": 2,
                },
            ]
            return httpx.Response(200, json={"data": rows, "next_page": None})
        assert request.url.path.endswith("/file_3/content")
        return httpx.Response(200, content=b"{}")

    sandbox_http(respond)
    assert providers.collect("claude_managed", CLAUDE, "sesn_1") == {"composition.json": b"{}"}


def test_reject_200_with_unreadable_create_response_as_ambiguous(sandbox_http):
    sandbox_http(lambda request: httpx.Response(201, content=b"invalid response"))
    with pytest.raises(providers.ProviderError) as error:
        providers.submit("openai_agents", KEY, "attempt-5", {"budget_cents": 25})
    assert error.value.code == "REMOTE_SUBMISSION_UNKNOWN"
