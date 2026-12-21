import base64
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


def test_stage1_rejects_unverified_reasoning_before_request(sandbox_http):
    sandbox_http(lambda _: pytest.fail("An unverified setting reached the provider"))
    with pytest.raises(providers.ProviderError) as error:
        providers.generate_spec("openai", KEY, "gpt-4o-mini", "Topic", SCHEMA, {"reasoning_effort": "high"})
    assert error.value.code == "UNSUPPORTED_MODEL_SETTING"


def test_gemini_flash_thinking_uses_token_budget_on_generate_content(sandbox_http):
    def respond(request):
        body = json.loads(request.content)
        assert body["generationConfig"]["thinkingConfig"] == {"thinkingBudget": 1024}
        return httpx.Response(200, json={"candidates": [{
            "finishReason": "STOP", "content": {"parts": [{"text": '{"title":"Story"}'}]},
        }]})

    sandbox_http(respond)
    result = providers.generate_spec("gemini", KEY, "gemini-2.5-flash", "Topic", SCHEMA, {"reasoning_effort": "low"})
    assert result["spec"]["title"] == "Story"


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
    instructions = "Evaluate the supplied evidence as an editorial fact checker."

    def respond(request):
        assert (request.url.host, request.url.path) == (host, path)
        payload = json.loads(request.content)
        if provider_id == "openai":
            assert payload["instructions"] == instructions
            assert payload["text"]["format"]["strict"] is True
            assert payload["max_output_tokens"] == 2048
            assert payload["store"] is False
        elif provider_id == "anthropic":
            assert payload["system"] == instructions
            assert payload["output_config"]["format"]["type"] == "json_schema"
            assert payload["max_tokens"] == 2048
        else:
            assert payload["systemInstruction"]["parts"] == [{"text": instructions}]
            assert payload["generationConfig"]["responseMimeType"] == "application/json"
            assert request.headers["x-goog-api-key"] == KEY["api_key"]
            assert KEY["api_key"] not in str(request.url)
        return httpx.Response(200, json=body_result)

    sandbox_http(respond)
    result = providers.generate_spec(
        provider_id, KEY, "test-model", "A topic", SCHEMA,
        {"max_output_tokens": 2048, "system_instructions": instructions},
    )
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
    assert "[\"title\"]" in str(error.value)
    assert "minLength=2" in str(error.value)


def test_structured_output_error_hides_untrusted_map_keys_and_values(sandbox_http):
    schema = {
        "type": "object",
        "properties": {"notes": {"type": "object", "additionalProperties": {"type": "string", "maxLength": 3}}},
        "required": ["notes"],
    }
    sandbox_http(lambda _: httpx.Response(200, json={
        "status": "completed",
        "output": [{"type": "message", "content": [{
            "type": "output_text", "text": '{"notes":[{"key":"private-key","value":"private-value"}]}',
        }]}],
    }))
    with pytest.raises(providers.ProviderError) as error:
        providers.generate_spec("openai", KEY, "gpt-5.4-mini", "Topic", schema, {})
    assert error.value.code == "SPEC_INVALID"
    assert '["notes","*"]' in str(error.value)
    assert "maxLength=3" in str(error.value)
    assert "private" not in str(error.value)


def test_openai_creates_an_isolated_session_and_persists_correlation(sandbox_http):
    def respond(request):
        assert request.url.path == "/v1/agents/sessions"
        assert request.headers["OpenAI-Beta"] == "agents=v1"
        payload = json.loads(request.content)
        assert payload["environment"]["network"] == {"access": "disabled"}
        assert payload["agent"]["model"] == "gpt-6-sol"
        assert payload["metadata"]["studio_ref"] == "attempt-5"
        assert payload["spend_control"] == {"limit": 25}
        skill_file = next(file for file in payload["environment"]["files"] if file["path"].endswith("/skill_guidance.json"))
        skill_payload = json.loads(base64.b64decode(skill_file["data"]))
        assert skill_payload["delivery"] == "instruction_only"
        assert skill_payload["skills"][0]["guidance"] == "Leave room for the title."
        assert skill_payload["read_only_resources"]["1" * 64]["files"] == {"references/notes.md": "Use high contrast."}
        assert "Leave room for the title." not in payload["agent"]["instructions"]
        assert KEY["api_key"] not in request.content.decode()
        return httpx.Response(200, json={"id": "sess_1", "environment": {"id": "env_1"}})

    sandbox_http(respond)
    result = providers.submit("openai_agents", KEY, "attempt-5", {
        "budget_cents": 25,
        "skills_manifest": {"skills": [
            {"id": "quiet-title", "version": "1.0.0", "sha256": "1" * 64, "guidance": "Leave room for the title."},
        ]},
        "skill_resources": {"1" * 64: {"files": {"references/notes.md": "Use high contrast."}, "withheld": []}},
    })
    assert result["remote_id"] == "sess_1"
    assert result["environment_id"] == "env_1"


def test_openai_session_applies_explicit_model_and_reasoning(sandbox_http):
    def respond(request):
        agent = json.loads(request.content)["agent"]
        assert agent["model"] == "gpt-6-astra"
        assert agent["reasoning"] == {"effort": "low"}
        return httpx.Response(200, json={"id": "sess_1", "agent": agent})

    sandbox_http(respond)
    result = providers.submit(
        "openai_agents", KEY | {"model": "gpt-6-sol"}, "attempt-5",
        {"budget_cents": 25, "reasoning_effort": "low"}, model="gpt-6-astra",
    )
    assert result["model"] == "gpt-6-astra"
    assert result["reasoning_effort"] == "low"


def test_openai_rejects_unsupported_effort_before_contacting_provider(sandbox_http):
    sandbox_http(lambda _: pytest.fail("Unsupported effort must not reach the provider"))
    with pytest.raises(providers.ProviderError) as error:
        providers.submit(
            "openai_agents", KEY, "attempt-5",
            {"budget_cents": 25, "reasoning_effort": "none"}, model="gpt-6-astra",
        )
    assert error.value.code == "UNSUPPORTED_MODEL_SETTING"


@pytest.mark.parametrize(
    ("state", "turn_error", "expected"),
    [
        ("budget_reached", None, "REMOTE_SESSION_BUDGET_EXCEEDED"),
        ("idle", "session_budget_exceeded", "REMOTE_SESSION_BUDGET_EXCEEDED"),
        ("idle", "credit_balance_exhausted", "PAYMENT_REQUIRED"),
        ("idle", "project_spend_limit_exceeded", "PROVIDER_SPEND_LIMIT_EXCEEDED"),
        ("idle", "organization_usage_limit_exceeded", "PROVIDER_USAGE_LIMIT_EXCEEDED"),
        ("idle", KEY["api_key"], "REMOTE_EXECUTION_FAILED"),
    ],
)
def test_openai_poll_distinguishes_limits_without_leaking_errors(sandbox_http, state, turn_error, expected):
    def respond(request):
        if request.url.path.endswith("/turns"):
            assert state != "budget_reached"
            return httpx.Response(200, json={"data": [{"status": "failed", "error": {"code": turn_error}}]})
        return httpx.Response(
            200, json={"status": state, "spend_control": {"limit": 25, "consumed": 27}},
        )

    sandbox_http(respond)
    result = providers.poll("openai_agents", KEY, "sess_1")
    assert result["status"] == "failed"
    assert result["error_code"] == expected
    assert result["usage"]["provider_cost_usd"] == 0.27
    assert KEY["api_key"] not in str(result)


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
            rows = [
                {
                    "id": "artifact_other",
                    "path": "/workspace/outputs/project.zip",
                    "turn_id": "turn_b",
                    "size_bytes": 2,
                },
                {
                    "id": "artifact_bad",
                    "path": "/workspace/outputs/../../project.zip",
                    "turn_id": "turn_a",
                    "size_bytes": 2,
                },
                {
                    "id": "artifact_zip",
                    "path": "/workspace/outputs/project.zip",
                    "turn_id": "turn_a",
                    "size_bytes": 2,
                },
                {
                    "id": "artifact_manifest",
                    "path": "/workspace/outputs/production-manifest.json",
                    "turn_id": "turn_a",
                    "size_bytes": 2,
                },
            ]
            return httpx.Response(200, json={"data": rows, "has_more": False})
        if path.endswith("/artifact_zip/content"):
            return httpx.Response(200, content=b"PK")
        assert path.endswith("/artifacts/artifact_manifest/content")
        return httpx.Response(200, content=b"{}")

    sandbox_http(respond)
    assert providers.collect("openai_agents", KEY, "sess_1") == {
        "project.zip": b"PK",
        "production-manifest.json": b"{}",
    }


CLAUDE = {**KEY, "agent_id": "agent_1", "environment_id": "env_1"}


@pytest.mark.parametrize("with_media", [False, True])
def test_claude_session_pins_only_stock_sandbox_tools_and_mounts_files(sandbox_http, tmp_path, with_media):
    import hashlib
    import wave

    from backend.studio.agents.services.licensed_assets import VerifiedUpload

    inputs = {"budget_cents": 25, "reasoning_effort": "medium"}
    mount = "authorized_assets/ambience.wav"
    if with_media:
        path = tmp_path / "ambience.wav"
        with wave.open(str(path), "wb") as wav:
            wav.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
            wav.writeframes(b"\x00\x00" * 48000 * 20)
        raw = path.read_bytes()
        assert len(raw) > 1_500_000
        digest = hashlib.sha256(raw).hexdigest()
        inputs["licensed_assets"] = {
            "assets": [{"path": mount, "sha256": digest, "kind": "audio", "mime": "audio/wav"}],
            "files": {mount: VerifiedUpload(path, len(raw), digest, "audio/wav")},
        }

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
            if b'filename="ambience.wav"' in request.content:
                assert with_media and b"Content-Type: audio/wav" in request.content
                assert raw in request.content
                return httpx.Response(201, json={"id": "file_audio"})
            return httpx.Response(201, json={"id": "file_1"})
        assert request.url.path == "/v1/sessions"
        body = json.loads(request.content)
        if with_media:
            assert {"type": "file", "file_id": "file_audio", "mount_path": "/job-input/" + mount} in body["resources"]
            assert len(request.content) < 100_000
        assert body["agent"]["version"] == 2
        assert body["agent"]["model"] == {"id": "claude-sonnet-5-5", "effort": "medium"}
        assert body["agent"]["mcp_servers"] == []
        assert body["agent"]["skills"] == []
        assert body["vault_ids"] == []
        assert body["agent"]["tools"][0]["default_config"] == {"enabled": False}
        assert {
            "type": "file",
            "file_id": "file_1",
            "mount_path": "/job-input/STARTER_RUNTIME.md",
        } in body["resources"]
        assert body["initial_events"][0]["type"] == "user.message"
        assert body["budget"]["max_list_cost"] == {"amount": "25", "currency": "USD"}
        assert KEY["api_key"] not in request.content.decode()
        return httpx.Response(
            200,
            json={"id": "sesn_1", "environment_id": "env_1", "agent": body["agent"]},
        )

    sandbox_http(respond)
    session = providers.submit(
        "claude_managed", CLAUDE, "attempt-1",
        inputs, model="claude-sonnet-5-5",
    )
    assert session["remote_id"] == "sesn_1"
    assert session["agent_version"] == 2
    assert session["reasoning_effort"] == "medium"


def test_claude_paused_session_reports_budget_category(sandbox_http):
    def respond(request):
        if request.url.path.endswith("/events"):
            return httpx.Response(200, json={"data": [
                {"type": "session.status_idle", "stop_reason": {"type": "budget_reached"}},
            ]})
        return httpx.Response(200, json={"status": "idle", "usage": {
            "list_cost": {"amount": "27", "currency": "USD"},
        }})

    sandbox_http(respond)
    snapshot = providers.poll("claude_managed", CLAUDE, "sesn_1")
    assert snapshot["status"] == "failed"
    assert snapshot["error_code"] == "REMOTE_SESSION_BUDGET_EXCEEDED"
    assert snapshot["usage"]["provider_cost_usd"] == 0.27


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
                    "filename": "../project.zip",
                    "downloadable": True,
                    "size_bytes": 2,
                },
                {
                    "id": "file_2",
                    "scope": {"id": "sesn_2"},
                    "filename": "project.zip",
                    "downloadable": True,
                    "size_bytes": 2,
                },
                {
                    "id": "file_3",
                    "scope": {"id": "sesn_1"},
                    "filename": "project.zip",
                    "downloadable": True,
                    "size_bytes": 2,
                },
                {
                    "id": "file_4",
                    "scope": {"id": "sesn_1"},
                    "filename": "production-manifest.json",
                    "downloadable": True,
                    "size_bytes": 2,
                },
            ]
            return httpx.Response(200, json={"data": rows, "next_page": None})
        if request.url.path.endswith("/file_3/content"):
            return httpx.Response(200, content=b"PK")
        assert request.url.path.endswith("/file_4/content")
        return httpx.Response(200, content=b"{}")

    sandbox_http(respond)
    assert providers.collect("claude_managed", CLAUDE, "sesn_1") == {
        "project.zip": b"PK",
        "production-manifest.json": b"{}",
    }


def test_reject_200_with_unreadable_create_response_as_ambiguous(sandbox_http):
    sandbox_http(lambda request: httpx.Response(201, content=b"invalid response"))
    with pytest.raises(providers.ProviderError) as error:
        providers.submit("openai_agents", KEY, "attempt-5", {"budget_cents": 25})
    assert error.value.code == "REMOTE_SUBMISSION_UNKNOWN"
