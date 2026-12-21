"""W02/W11: durable workspace turns over the OpenAI fixture transport: persisted identities, gateway-mediated tool
calls answered with documented events, policy limits, reconciliation on ambiguous submission, and consumption
evidence that is separate from attachment."""
import httpx
import pytest
from cp2_helpers import make_job
from sqlalchemy import select
from studio.config import Config
from studio.contracts import Error
from studio.db import ArtifactTransfer, ToolInvocation, User, Workspace, WorkspaceTurn, bootstrap, create_schema, db
from studio.tools import gateway
from studio.workspace import service
from studio.workspace.contracts import CodingTask, OutputSpec, WorkspacePolicy
from studio.workspace.managed import OpenAIHostedWorkspace
from test_cp2_assets import wav_bytes
from test_cp2_workspace_managed import FakeOpenAI, _binding

CREDS = {"api_key": "sk-test-key-000000000000"}


@pytest.fixture
def env(tmp_path):
    conf = Config(data_dir=tmp_path, database_url=f"sqlite:///{(tmp_path / 'w.db').as_posix()}")
    create_schema(conf)
    bootstrap(conf, "WS Studio", "w@example.com", "correct horse battery")
    with db(conf, write=True) as s:
        ws, user = s.scalar(select(Workspace)).id, s.scalar(select(User)).id
        gateway.ensure_builtin_definitions(s, ws)
        job = make_job(s, ws, user)
    return conf, ws, job.id


def test_turn_lifecycle_tool_loop_and_consumption(env, tmp_path):
    conf, ws, job_id = env
    fake = FakeOpenAI()
    driver = OpenAIHostedWorkspace(model="gpt-6-sol", instructions="x", transport=httpx.MockTransport(fake),
                                   tools=[d for d in gateway.BUILTIN_DEFINITIONS if d["name"] == "asset.search"],
                                   sleep=lambda _: None)
    policy = WorkspacePolicy(max_turns=2, max_tool_calls=5)
    sid = service.open_session(conf, workspace_id=ws, job_id=job_id, attempt_ref="a1", provider_id="openai_agents",
                               policy=policy, capability={"connection_fingerprint": "fp"})
    assert service.open_session(conf, workspace_id=ws, job_id=job_id, attempt_ref="a1", provider_id="openai_agents",
                                policy=policy, capability={}) == sid
    with pytest.raises(Error):  # changed policy needs a re-quote
        service.open_session(conf, workspace_id=ws, job_id=job_id, attempt_ref="a1", provider_id="openai_agents",
                             policy=WorkspacePolicy(max_turns=3), capability={})
    service.stage_inputs(conf, driver, CREDS, sid, [_binding(tmp_path, "audio/night.wav", wav_bytes(5), "audio/wav")])

    polls = {"n": 0}

    def poll_hook(_):
        polls["n"] += 1
        if polls["n"] == 1:
            fake.required = [{"type": "function_call", "turn_id": "turn_1", "call_id": "call_1", "name": "asset__search",
                              "arguments": {"query": "night"}}]
        elif polls["n"] >= 2:
            fake.turns[0]["status"] = "completed"
            fake.artifacts = [{"id": "art_1", "turn_id": "turn_1", "path": "/workspace/outputs/turn-1/project.zip",
                               "size_bytes": 2, "_bytes": b"PK"}]

    fake.required = [{"type": "function_call", "turn_id": "turn_1", "call_id": "call_1", "name": "asset__search",
                      "arguments": {"query": "night"}}]
    result = service.run_turn(conf, driver, CREDS, sid, CodingTask("Build it.", "a1-t1"), purpose="develop",
                              expected=[OutputSpec("project.zip", 10)], staging=tmp_path / "o",
                              principal_policy={"tools": {"asset.search": "1.0.0"}}, sleep=poll_hook)
    assert result["outputs"][0]["sha256"] and not result["reused"]
    tool_result = next(e for _, b in fake.events for e in b["events"] if e["type"] == "agent.session.input.tool_result")
    assert tool_result["success"] is True and tool_result["call_id"] == "call_1"
    with db(conf) as s:
        assert s.scalar(select(ToolInvocation)).call_id == "openai_agents:call_1"
        turn = s.scalar(select(WorkspaceTurn))
        assert (turn.state, turn.provider_turn_id) == ("COMPLETED", "turn_1")
        transfer = s.scalar(select(ArtifactTransfer))
        assert transfer.state == "uploaded" and transfer.provider_file_id == "file-1" and transfer.consumed_evidence == {}
    again = service.run_turn(conf, driver, CREDS, sid, CodingTask("Build it.", "a1-t1"), purpose="develop",
                             expected=[OutputSpec("project.zip", 10)], staging=tmp_path / "o2", principal_policy={})
    assert again["reused"] and len(fake.sessions) == 1  # replay never creates another paid session
    assert service.record_consumption(conf, sid, destination_prefix="/workspace/inputs/audio/",
                                      evidence={"render_sha256": "f" * 64, "scene": "s1"}) == 1
    def finish_latest(_):
        fake.turns[-1]["status"] = "completed"

    service.run_turn(conf, driver, CREDS, sid, CodingTask("Refine.", "a1-t2"), purpose="refine",
                     expected=[OutputSpec("project.zip", 10, required=False)], staging=tmp_path / "o3",
                     principal_policy={}, sleep=finish_latest, max_polls=5)
    with pytest.raises(Error) as exc:
        service.run_turn(conf, driver, CREDS, sid, CodingTask("Third.", "a1-t3"), purpose="refine",
                         expected=[], staging=tmp_path / "o4", principal_policy={})
    assert exc.value.code == "WORKSPACE_LIMIT"


def test_ambiguous_submission_pauses_for_reconciliation(env, tmp_path):
    conf, ws, job_id = env

    def handler(request):
        if request.url.path == "/v1/agents/sessions" and request.method == "POST":
            return httpx.Response(504)
        if request.url.path == "/v1/agents/sessions":
            return httpx.Response(200, json={"data": [], "has_more": False})  # not visible yet
        raise AssertionError(request.url.path)

    driver = OpenAIHostedWorkspace(model="gpt-6-sol", instructions="x", transport=httpx.MockTransport(handler))
    sid = service.open_session(conf, workspace_id=ws, job_id=job_id, attempt_ref="a2", provider_id="openai_agents",
                               policy=WorkspacePolicy(), capability={})
    with pytest.raises(Exception):
        service.run_turn(conf, driver, CREDS, sid, CodingTask("Go.", "a2-t1"), purpose="develop", expected=[],
                         staging=tmp_path, principal_policy={})
    with db(conf) as s:
        assert s.scalar(select(WorkspaceTurn)).state == "RECONCILIATION_REQUIRED"


def test_managed_production_checkpoint_and_replay(env, monkeypatch):
    from types import SimpleNamespace

    from studio.db import Job
    from studio.production_assets import library
    from studio.production_assets.blobstore import store_from_config
    from studio.workspace import production
    from test_cp2_assets import register_audio

    conf, ws, job_id = env
    audio = wav_bytes()
    with db(conf, write=True) as s:
        job = s.get(Job, job_id)
        job.attempt_ref = "attempt"
        job.config = {"execution": {"graph_version": "3.0.0", "max_turns": 2}}
        version = register_audio(s, store_from_config(conf), ws, job.user_id, audio)
        library.bind(s, workspace_id=ws, job_id=job_id, version_id=version.id, purpose="sound", destination="night.wav")
    fake = FakeOpenAI()
    counts = {"create": 0, "failure": 0, "disconnect": 0, "outage": 0}
    original_ingest = library.ingest_blob

    def storage(*args, **kwargs):
        if not counts["outage"]:
            counts["outage"] += 1
            raise OSError("store outage")
        return original_ingest(*args, **kwargs)

    monkeypatch.setattr(library, "ingest_blob", storage)

    def transport(request):
        if request.url.path == "/v1/agents/sessions":
            if request.method == "GET":
                return httpx.Response(200, json={"data": []})
            counts["create"] += 1
        if request.url.path.endswith("/sess_1") and counts["disconnect"] == 0:
            counts["disconnect"] += 1
            raise RuntimeError("poll disconnected")
        if request.url.path.endswith("/turns"):
            for n, turn in enumerate(fake.turns, 1):
                if turn["status"] == "completed":
                    continue
                turn["status"] = "completed"
                for name in ("project.zip", "production-manifest.json", "preview.jpg"):
                    fake.artifacts.append({"id": f"art_{len(fake.artifacts)}", "turn_id": turn["id"],
                                           "path": f"/workspace/outputs/turn-{n}/{name}", "_bytes": str(n).encode()})
        if request.url.path.endswith("/artifacts") and counts["failure"] == 0:
            counts["failure"] += 1
            raise RuntimeError("interrupted collection")
        return fake(request)

    monkeypatch.setattr(production, "OpenAIHostedWorkspace",
                        lambda **kw: OpenAIHostedWorkspace(**kw, transport=httpx.MockTransport(transport),
                                                           sleep=lambda _: None))
    runtime = SimpleNamespace(production_run_id=None, require_active_job=lambda s, **kw: s.get(Job, job_id))
    args = (conf, runtime, job, "attempt", "openai_agents", CREDS,
            {"budget_cents": 100, "container_size": "small", "brief": "Night"}, "gpt-6-sol")
    with pytest.raises(RuntimeError, match="poll disconnected"):
        production.produce(*args)
    with pytest.raises(RuntimeError, match="interrupted collection"):
        production.produce(*args)
    with pytest.raises(OSError, match="store outage"):
        production.produce(*args)
    with db(conf) as s:
        assert s.scalar(select(WorkspaceTurn)).state == "COLLECTING"
    for _ in range(2):
        remote, status, outputs = production.produce(*args)
        assert remote == "sess_1" and outputs["project.zip"] == b"2"
        assert status["usage"]["provider_cost_usd"] == 0.12
    assert counts == {"create": 1, "failure": 1, "disconnect": 1, "outage": 1}
    assert len(fake.turns) == 2 and list(fake.files.values()).count(audio) == 1
    with db(conf) as s:
        assert all(not r.consumed_evidence for r in s.scalars(select(ArtifactTransfer)))


def test_expired_workspace_restores_checkpoint_once(env, tmp_path, monkeypatch):
    import hashlib
    from types import SimpleNamespace

    from studio.db import Job, WorkspaceCheckpoint, WorkspaceSession
    from studio.workspace import production
    from studio.workspace.contracts import ArtifactRef, TransferReceipt, TurnObservation, TurnRef

    conf, _, job_id = env
    with db(conf, write=True) as s:
        job = s.get(Job, job_id)
        job.attempt_ref = "expiry"
        job.config = {"execution": {"max_turns": 3}}
    runtime = SimpleNamespace(production_run_id=None, require_active_job=lambda s, **kw: s.get(Job, job_id))
    calls, stages = [], []

    class Driver:
        def __init__(self, **kw):
            self.budget_cents = kw["budget_cents"]

        def probe(self, creds):
            return SimpleNamespace(model_dump=lambda **kw: {})

        def stage(self, ref, creds, bindings):
            stages.append({item.destination: item.source.read_bytes() for item in bindings})
            return [TransferReceipt(b.destination, b.sha256, b.size, b.mime, "file", "uploaded") for b in bindings]

        def submit_turn(self, ref, creds, task, sequence):
            calls.append((sequence, self.budget_cents))
            ref.provider_session_id = "remote-" + ref.id
            return TurnRef(ref.id, sequence, "turn", task.idempotency_key)

        def poll_turn(self, ref, creds, remote):
            if remote.sequence == 2:
                return TurnObservation("FAILED", usage={"provider_cost_cents": 20}, error_code="REMOTE_SESSION_LOST")
            return TurnObservation("COMPLETED", usage={"provider_cost_cents": 10})

        def collect(self, ref, creds, remote, expected, staging):
            staging.mkdir(parents=True)
            outputs = []
            for item in expected:
                if item.required:
                    path = staging / item.name
                    data = item.name.encode()
                    path.write_bytes(data)
                    outputs.append(ArtifactRef(item.name, path, hashlib.sha256(data).hexdigest(), len(data), None, "turn"))
            return outputs

    monkeypatch.setattr(production, "OpenAIHostedWorkspace", Driver)
    args = (conf, runtime, job, "expiry", "openai_agents", CREDS,
            {"budget_cents": 100, "container_size": "small", "brief": "Night"}, "gpt-6-sol")
    first = production.produce(*args)
    assert first[1]["usage"]["provider_cost_usd"] == .30
    for cached in (tmp_path / "workspace-turns").rglob("*"):
        if cached.is_file():
            cached.unlink()
    assert production.produce(*args) == first
    assert stages[1]["checkpoint/project.zip"] == b"project.zip"
    assert len(stages) == 2 and calls == [(1, 100), (2, 100), (1, 80)]
    with db(conf) as s:
        assert sorted(s.scalars(select(WorkspaceSession.state))) == ["CHECKPOINTED", "EXPIRED"]
        assert len(s.scalars(select(WorkspaceCheckpoint)).all()) == 5



def test_interrupted_upload_and_lease_loss_never_submit(env, tmp_path):
    from studio.db import WorkspaceSession
    from studio.workspace.contracts import TransferReceipt

    conf, ws, job_id = env
    sid = service.open_session(conf, workspace_id=ws, job_id=job_id, attempt_ref="lost", provider_id="openai_agents",
                               policy=WorkspacePolicy(), capability={})
    calls = []

    class Upload:
        def stage(self, ref, creds, bindings):
            calls.append("upload")
            b = bindings[0]
            if len(calls) == 1:
                raise OSError("upload interrupted")
            with db(conf, write=True) as s:
                s.get(WorkspaceSession, sid).fence += 1
            return [TransferReceipt(b.destination, b.sha256, b.size, b.mime, "file-1", "uploaded")]

    bindings = [_binding(tmp_path, "clip.wav", wav_bytes(), "audio/wav")]
    with pytest.raises(OSError):
        service.stage_inputs(conf, Upload(), CREDS, sid, bindings)
    with pytest.raises(Error) as exc:
        service.stage_inputs(conf, Upload(), CREDS, sid, bindings)
    assert exc.value.code == "LEASE_LOST"
    with db(conf) as s:
        assert calls == ["upload", "upload"]
        assert s.scalar(select(ArtifactTransfer)) is None
        assert s.scalar(select(WorkspaceTurn)) is None
        assert s.get(WorkspaceSession, sid).provider_session_id is None


def test_known_session_survives_missing_first_turn(env, tmp_path):
    from studio.db import WorkspaceSession

    conf, ws, job_id = env
    posts = []

    def handler(request):
        if request.method == "POST":
            posts.append(request.url.path)
            return httpx.Response(200, json={"id": "sess_visible", "environment": {"id": "env_visible"}})
        assert request.url.path.endswith("/sess_visible/turns")
        return httpx.Response(503)

    driver = OpenAIHostedWorkspace(model="gpt-6-sol", instructions="x", transport=httpx.MockTransport(handler),
                                   sleep=lambda _: None)
    sid = service.open_session(conf, workspace_id=ws, job_id=job_id, attempt_ref="early", provider_id="openai_agents",
                               policy=WorkspacePolicy(), capability={})
    for _ in range(2):
        with pytest.raises(Exception):
            service.run_turn(conf, driver, CREDS, sid, CodingTask("Go.", "early-t1"), purpose="develop",
                             expected=[], staging=tmp_path, principal_policy={})
    with db(conf) as s:
        assert s.get(WorkspaceSession, sid).provider_session_id == "sess_visible"
        assert s.scalar(select(WorkspaceTurn)).state == "RECONCILIATION_REQUIRED"
    assert posts == ["/v1/agents/sessions"]
