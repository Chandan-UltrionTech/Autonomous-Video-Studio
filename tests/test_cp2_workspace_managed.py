"""W02/W06 managed workspace contracts. HTTP is a fixture transport: this proves request/response contracts and
AVS-side behavior (streamed uploads, mounts, continuation, tool loop, collection, cancellation), not live provider
behavior or that a real agent consumed the files."""
import hashlib
import io
import json
import re
import zipfile

import httpx
import pytest
from studio.contracts import Error
from studio.providers.http import ProviderError
from studio.workspace.contracts import (
    ArtifactBinding,
    CodingTask,
    OutputSpec,
    WorkspacePolicy,
    WorkspaceRef,
    check_transition,
)
from studio.workspace.managed import ClaudeManagedWorkspace, OpenAIHostedWorkspace
from test_cp2_assets import wav_bytes


def _binding(tmp_path, name, data, mime):
    path = tmp_path / name.replace("/", "_")
    path.write_bytes(data)
    return ArtifactBinding(name, path, hashlib.sha256(data).hexdigest(), len(data), mime)


def _bundle():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("manifest.json", json.dumps({"kind": "character"}))
        z.writestr("design.svg", "<svg xmlns='http://www.w3.org/2000/svg'/>")
    return buf.getvalue()


def _multipart_file(request: httpx.Request) -> tuple[bytes, dict]:
    body = request.read()
    boundary = re.search(r"boundary=([^;]+)", request.headers["content-type"]).group(1).encode()
    fields, payload = {}, None
    for part in body.split(b"--" + boundary):
        if b"\r\n\r\n" not in part:
            continue
        head, content = part.split(b"\r\n\r\n", 1)
        content = content[:-2]
        name = re.search(rb'name="([^"]+)"', head).group(1).decode()
        if b"filename=" in head:
            payload = content
        else:
            fields[name] = content.decode()
    return payload, fields


class FakeOpenAI:
    def __init__(self):
        self.files, self.sessions, self.events, self.artifacts, self.list_calls = {}, {}, [], [], 0
        self.turns, self.required, self.env_files = [], [], []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path.removeprefix("/v1/"), request.method
        assert request.headers["OpenAI-Beta"] == "agents=v1"
        if path == "files" and method == "POST":
            data, fields = _multipart_file(request)
            assert fields["purpose"] == "user_data" and fields["expires_after[seconds]"] == "604800"
            assert "content-length" in request.headers  # streamed with a known length
            fid = f"file-{len(self.files) + 1}"
            self.files[fid] = data
            return httpx.Response(200, json={"id": fid, "bytes": len(data), "object": "file"})
        if path == "agents/sessions" and method == "POST":
            body = json.loads(request.content)
            self.sessions["sess_1"] = body
            self.turns.append({"id": "turn_1", "status": "in_progress", "subagent_id": None})
            return httpx.Response(200, json={"id": "sess_1", "environment": {"id": "env_1"}})
        if path == "agents/sessions/sess_1" and method == "GET":
            return httpx.Response(200, json={"id": "sess_1", "status": "running", "required_actions": self.required,
                                             "usage": {"input_tokens": 10}, "spend_control": {"limit": 500, "consumed": 12}})
        if path == "agents/sessions/sess_1/turns":
            return httpx.Response(200, json={"data": list(reversed(self.turns)), "has_more": False})
        if path == "agents/environments/env_1/files" and method == "POST":
            body = json.loads(request.content)
            self.env_files.append(body)
            return httpx.Response(201, json={"environment_id": "env_1", "path": body["path"],
                                             "size_bytes": len(self.files[body["file_id"]])})
        if path == "agents/sessions/sess_1/events" and method == "POST":
            body = json.loads(request.content)
            self.events.append((request.headers.get("Idempotency-Key"), body))
            kind = body["events"][0]["type"]
            if kind == "agent.session.input.message":
                self.turns.append({"id": f"turn_{len(self.turns) + 1}", "status": "in_progress", "subagent_id": None})
            if kind == "agent.session.input.cancel":
                self.turns[-1]["status"] = "cancelled"
            if kind == "agent.session.input.tool_result":
                self.required = []
            return httpx.Response(200, json={})
        if path == "agents/sessions/sess_1/artifacts":
            self.list_calls += 1
            visible = [{k: v for k, v in a.items() if k != "_bytes"} for a in self.artifacts] if self.list_calls > 1 else []  # publication lags the turn end
            return httpx.Response(200, json={"data": visible, "has_more": False})
        match = re.fullmatch(r"agents/sessions/sess_1/artifacts/(art_\d+)/content", path)
        if match:
            art = next(a for a in self.artifacts if a["id"] == match.group(1))
            return httpx.Response(200, content=art["_bytes"])
        raise AssertionError(f"unexpected {method} {path}")


def _ref(provider):
    return WorkspaceRef(id="ws-1", provider=provider, state="REQUESTED", policy_hash=WorkspacePolicy().digest())


def test_openai_hosted_workspace_full_contract(tmp_path):
    fake = FakeOpenAI()
    tools = [{"name": "asset.search", "description": "search", "input_schema": {"type": "object", "properties": {},
                                                                                "additionalProperties": False}}]
    driver = OpenAIHostedWorkspace(model="gpt-6-sol", instructions="AVS coder", budget_cents=500, tools=tools,
                                   transport=httpx.MockTransport(fake), sleep=lambda _: None)
    creds = {"api_key": "sk-test-key-000000000000"}
    audio, bundle = wav_bytes(5), _bundle()
    assert len(audio) > 384 * 1024
    ref = driver.prepare(_ref("openai_agents"), creds)
    receipts = driver.stage(ref, creds, [_binding(tmp_path, "audio/night.wav", audio, "audio/wav"),
                                         _binding(tmp_path, "assets/firefly.zip", bundle, "application/zip")])
    assert [r.state for r in receipts] == ["uploaded", "uploaded"]
    assert fake.files["file-1"] == audio and fake.files["file-2"] == bundle  # exact bytes left AVS
    turn = driver.submit_turn(ref, creds, CodingTask("Build scene 1.", "attempt-1"), 1)
    body = fake.sessions["sess_1"]
    assert body["environment"]["network"] == {"access": "disabled"}
    assert body["environment"]["files"] == [
        {"type": "file_id", "file_id": "file-1", "path": "/workspace/inputs/audio/night.wav"},
        {"type": "file_id", "file_id": "file-2", "path": "/workspace/inputs/assets/firefly.zip"}]
    assert "RIFF" not in json.dumps(body)  # no media bytes inside the model request
    assert body["agent"]["tools"][0]["name"] == "asset__search" and body["metadata"]["studio_ref"] == "attempt-1"
    assert (turn.provider_turn_id, ref.provider_environment_id) == ("turn_1", "env_1")

    fake.required = [{"type": "function_call", "turn_id": "turn_1", "call_id": "call_9", "name": "asset__search",
                      "arguments": {"query": "firefly"}}]
    obs = driver.poll_turn(ref, creds, turn)
    assert obs.state == "REQUIRES_ACTION" and obs.tool_calls[0].name == "asset.search"
    driver.submit_tool_result(ref, creds, obs.tool_calls[0], {"status": "succeeded", "content": {"results": []}})
    assert fake.events[-1][1]["events"][0] == {"type": "agent.session.input.tool_result", "turn_id": "turn_1",
                                              "call_id": "call_9", "success": True, "output": '{"results": []}'}

    fake.turns[0]["status"] = "completed"
    fake.artifacts = [
        {"id": "art_1", "turn_id": "turn_1", "path": "/workspace/outputs/turn-1/project.zip", "size_bytes": 4, "_bytes": b"PK.."},
        {"id": "art_2", "turn_id": "turn_1", "path": "/workspace/outputs/turn-1/preview.mp4", "size_bytes": 3, "_bytes": b"mp4"},
        {"id": "art_3", "turn_id": "turn_0", "path": "/workspace/outputs/turn-1/project.zip", "size_bytes": 5, "_bytes": b"stale"}]
    refs = driver.collect(ref, creds, turn, [OutputSpec("project.zip", 10), OutputSpec("preview.mp4", 10)], tmp_path / "out")
    assert {r.name: r.path.read_bytes() for r in refs} == {"project.zip": b"PK..", "preview.mp4": b"mp4"}
    assert fake.list_calls == 2  # bounded re-list instead of re-running the model

    # Continuation: new asset written between turns at a fresh path, then same session continues.
    more = driver.stage(ref, creds, [_binding(tmp_path, "assets/rig-v2.json", b'{"joints":[]}', "application/json")])
    assert more[0].state == "written" and fake.env_files[0]["path"] == "/workspace/inputs/assets/rig-v2.json"
    turn2 = driver.submit_turn(ref, creds, CodingTask("Refine wing motion.", "attempt-1-turn-2"), 2)
    key, sent = fake.events[-1]
    assert key == "attempt-1-turn-2" and sent["events"][0]["type"] == "agent.session.input.message"
    assert turn2.provider_turn_id == "turn_2" and len(fake.sessions) == 1  # no new paid session per refinement
    receipt = driver.cancel(ref, creds, turn2)
    assert receipt.requested and receipt.confirmed
    assert fake.events[-1][1] == {"events": [{"type": "agent.session.input.cancel"}]}


def test_openai_limits_fail_before_commitment(tmp_path):
    driver = OpenAIHostedWorkspace(model="gpt-6-sol", instructions="x", transport=httpx.MockTransport(FakeOpenAI()))
    big = ArtifactBinding("huge.bin", tmp_path / "missing", "0" * 64, 51 * 1024**2, "application/octet-stream")
    with pytest.raises(Error) as exc:
        driver.stage(_ref("openai_agents"), {"api_key": "sk-test-key-000000000000"}, [big])
    assert exc.value.code == "CODING_ASSET_LIMIT"


def test_openai_lost_create_response_reconciles_by_metadata(tmp_path):
    calls = {"create": 0}

    def handler(request):
        path = request.url.path.removeprefix("/v1/")
        if path == "agents/sessions" and request.method == "POST":
            calls["create"] += 1
            return httpx.Response(502)
        if path == "agents/sessions" and request.method == "GET":
            assert request.url.params["metadata[studio_ref]"] == "attempt-x"
            return httpx.Response(200, json={"data": [{"id": "sess_9", "metadata": {"studio_ref": "attempt-x"},
                                                       "environment": {"id": "env_9"}}], "has_more": False})
        if path == "agents/sessions/sess_9/turns":
            return httpx.Response(200, json={"data": [{"id": "turn_9", "subagent_id": None}], "has_more": False})
        raise AssertionError(path)

    driver = OpenAIHostedWorkspace(model="gpt-6-sol", instructions="x", transport=httpx.MockTransport(handler),
                                   sleep=lambda _: None)
    ref = _ref("openai_agents")
    turn = driver.submit_turn(ref, {"api_key": "sk-test-key-000000000000"}, CodingTask("go", "attempt-x"), 1)
    assert calls["create"] == 1 and ref.provider_session_id == "sess_9" and turn.provider_turn_id == "turn_9"


class FakeClaude:
    def __init__(self):
        self.files, self.session, self.events, self.resources, self.listing = {}, None, [], [], 0
        self.history = []

    def __call__(self, request):
        path, method = request.url.path.removeprefix("/v1/"), request.method
        assert request.headers["anthropic-beta"] == "managed-agents-2026-04-01"
        assert request.headers["anthropic-version"] == "2026-10-21"
        if path == "files" and method == "POST":
            data, _ = _multipart_file(request)
            fid = f"file_{len(self.files) + 1}"
            self.files[fid] = data
            return httpx.Response(200, json={"id": fid, "size_bytes": len(data)})
        if path == "environments/env_1":
            return httpx.Response(200, json={"config": {"type": "cloud", "networking": {"type": "limited"}}})
        if path == "agents/agent_1":
            return httpx.Response(200, json={"id": "agent_1", "version": 3})
        if path == "sessions" and method == "POST":
            self.session = json.loads(request.content)
            self.history.insert(0, {"id": "evt_u1", "type": "user.message"})
            return httpx.Response(200, json={"id": "sesn_1", "environment_id": "env_1"})
        if path == "sessions/sesn_1" and method == "GET":
            return httpx.Response(200, json={"id": "sesn_1", "status": "idle", "usage": {"list_cost": {"amount": "41", "currency": "USD"}}})
        if path == "sessions/sesn_1/events" and method == "GET":
            return httpx.Response(200, json={"data": self.history})
        if path == "sessions/sesn_1/events" and method == "POST":
            body = json.loads(request.content)
            self.events.append(body)
            event = body["events"][0]
            if event["type"] == "user.message":
                self.history.insert(0, {"id": "evt_u2", "type": "user.message"})
                return httpx.Response(200, json={"data": [{"id": "evt_u2", "type": "user.message"}]})
            self.history.insert(0, dict(event, id=f"evt_{len(self.history)}"))
            return httpx.Response(200, json={})
        if path == "sessions/sesn_1/resources" and method == "POST":
            self.resources.append(json.loads(request.content))
            return httpx.Response(200, json={"id": "sesrsc_1"})
        if path == "files" and method == "GET":
            assert request.url.params["scope_id"] == "sesn_1"
            self.listing += 1
            rows = [] if self.listing == 1 else [
                {"id": "file_out1", "filename": "/mnt/session/outputs/turn-1/project.zip", "downloadable": True,
                 "scope": {"id": "sesn_1"}, "size_bytes": 2},
                {"id": "file_other", "filename": "/mnt/session/outputs/turn-1/project.zip", "downloadable": True,
                 "scope": {"id": "sesn_other"}, "size_bytes": 2}]
            return httpx.Response(200, json={"data": rows, "next_page": None})
        if path == "files/file_out1/content":
            return httpx.Response(200, content=b"PK")
        raise AssertionError(f"unexpected {method} {path}")


def test_claude_managed_workspace_full_contract(tmp_path):
    fake = FakeClaude()
    driver = ClaudeManagedWorkspace(model="claude-sonnet-5-5", system="AVS coder", transport=httpx.MockTransport(fake),
                                    tools=[{"name": "asset.inspect", "input_schema": {"type": "object"}}],
                                    sleep=lambda _: None)
    creds = {"api_key": "sk-ant-test-0000000000000", "agent_id": "agent_1", "environment_id": "env_1"}
    audio = wav_bytes(5)
    ref = _ref("claude_managed")
    driver.stage(ref, creds, [_binding(tmp_path, "audio/night.wav", audio, "audio/wav"),
                              _binding(tmp_path, "assets/firefly.zip", _bundle(), "application/zip")])
    assert fake.files["file_1"] == audio
    turn = driver.submit_turn(ref, creds, CodingTask("Build.", "attempt-c"), 1)
    assert fake.session["resources"] == [
        {"type": "file", "file_id": "file_1", "mount_path": "/inputs/audio/night.wav"},
        {"type": "file", "file_id": "file_2", "mount_path": "/inputs/assets/firefly.zip"}]
    assert fake.session["agent"]["tools"][1] == {"type": "custom", "name": "asset__inspect", "description": "",
                                                 "input_schema": {"type": "object"}}
    assert fake.session["agent"]["version"] == 3 and turn.provider_turn_id == "evt_u1"

    fake.history.insert(0, {"id": "evt_tool", "type": "agent.custom_tool_use", "name": "asset__inspect",
                            "input": {"version_id": "x"}, "evaluated_permission": "allow"})
    fake.history.insert(0, {"id": "evt_idle", "type": "session.status_idle", "stop_reason": {"type": "requires_action"}})
    obs = driver.poll_turn(ref, creds, turn)
    assert obs.state == "REQUIRES_ACTION" and obs.tool_calls[0].call_id == "evt_tool"
    driver.submit_tool_result(ref, creds, obs.tool_calls[0], {"status": "failed", "error_code": "NOT_FOUND"})
    assert fake.events[-1]["events"][0]["custom_tool_use_id"] == "evt_tool" and fake.events[-1]["events"][0]["is_error"]
    fake.history.insert(0, {"id": "evt_end", "type": "session.status_idle", "stop_reason": {"type": "end_turn"}})
    assert driver.poll_turn(ref, creds, turn).state == "COMPLETED"
    refs = driver.collect(ref, creds, turn, [OutputSpec("project.zip", 10)], tmp_path / "c")
    assert refs[0].provider_artifact_id == "file_out1" and fake.listing == 2  # other-session file never accepted

    driver.stage(ref, creds, [_binding(tmp_path, "assets/extra.json", b"{}", "application/json")])
    assert fake.resources == [{"type": "file", "file_id": "file_3", "mount_path": "/inputs/assets/extra.json"}]
    turn2 = driver.submit_turn(ref, creds, CodingTask("Refine.", "attempt-c-2"), 2)
    assert turn2.provider_turn_id == "evt_u2" and driver.poll_turn(ref, creds, turn2).state == "RUNNING"
    assert driver.cancel(ref, creds, turn2).requested


def test_workspace_state_machine_and_policy():
    check_transition("REQUESTED", "PROVISIONING")
    with pytest.raises(Error):
        check_transition("CLOSED", "ACTIVE")
    with pytest.raises(Exception):
        WorkspacePolicy(max_turns=0)
    assert WorkspacePolicy(max_turns=12).digest() != WorkspacePolicy().digest()
    with pytest.raises(ProviderError):
        OpenAIHostedWorkspace(model="m", instructions="x").collect(
            _ref("openai_agents"), {"api_key": "k" * 20}, type("T", (), {"provider_turn_id": None})(), [], None)


@pytest.mark.parametrize("pending", [[], ["turn_2"], ["turn_2", "turn_3"]])
def test_interrupted_openai_continuation_is_read_only(pending):
    def handler(request):
        assert request.method == "GET" and request.url.path.endswith("/sess_1/turns")
        return httpx.Response(200, json={"data": [{"id": x} for x in ["turn_1", *pending]], "has_more": False})

    driver = OpenAIHostedWorkspace(model="gpt-6-sol", instructions="x", transport=httpx.MockTransport(handler))
    ref = _ref("openai_agents")
    ref.provider_session_id = "sess_1"
    ref.known_turn_ids.append("turn_1")
    ref.extra["reconcile_only"] = True
    args = ref, {"api_key": "sk-test-key-000000000000"}, CodingTask("revise", "attempt-y"), 2
    if len(pending) == 1:
        assert driver.submit_turn(*args).provider_turn_id == "turn_2"
    else:
        with pytest.raises(ProviderError) as error:
            driver.submit_turn(*args)
        assert error.value.code == "REMOTE_SUBMISSION_UNKNOWN"
