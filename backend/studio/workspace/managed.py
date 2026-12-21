"""Managed workspace drivers.

OpenAI: Agents API managed harness with an ``openai_hosted`` environment (not the Responses API, ChatGPT or Codex CLI).
Files are uploaded with the Files API (``purpose=user_data``) and attached as ``{"type":"file_id"}`` entries at session
creation or through the environment Files API between turns. Follow-up turns use ``agent.session.input.message`` with
an ``Idempotency-Key``. Outputs are published as immutable artifacts per completed turn and are matched by turn ID and
exact path. Cancellation uses ``agent.session.input.cancel``.

Claude: Managed Agents (beta ``managed-agents-2026-04-01``). Files are uploaded with the Files API and mounted as
read-only session resources (``/mnt/session/uploads/...``); later files use the session resources API. Turns are
``user.message`` events; outputs written under ``/mnt/session/outputs/`` are listed by ``scope_id`` with bounded polling
because the list may lag the idle event. Cancellation uses ``user.interrupt``.

Uploads and downloads stream through bounded buffers. Model prompts carry a concise task envelope and a manifest,
never media bytes.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path, PurePosixPath
from typing import Callable

import httpx

from ..contracts import Error
from ..providers.http import CLAUDE_MANAGED, ProviderError, client, pages, path_segment, request
from .contracts import (
    ArtifactBinding,
    ArtifactRef,
    CancelReceipt,
    CapabilityEntry,
    CapabilitySnapshot,
    CodingTask,
    OutputSpec,
    ToolCallRequest,
    TransferReceipt,
    TurnObservation,
    TurnRef,
    WorkspaceRef,
)

OPENAI_FILE_LIMIT = 50 * 1024**2  # file copied from the Files API into an environment (docs, 2026-12)
OPENAI_SESSION_FILES = 50
OPENAI_ARTIFACT_LIMIT = 200 * 1024**2
CLAUDE_SESSION_FILES = 500
CLAUDE_FILE_LIMIT = 500 * 1024**2  # Files API storage limit per file (verify per account before live use)
INPUT_ROOT = {"openai_agents": "/workspace/inputs", "claude_managed": "/mnt/session/uploads/inputs"}
OUTPUT_ROOT = {"openai_agents": "/workspace/outputs", "claude_managed": "/mnt/session/outputs"}


def tool_wire_name(name: str) -> str:
    return name.replace(".", "__")


def tool_avs_name(wire: str) -> str:
    return wire.replace("__", ".")


def _fingerprint(credentials: dict) -> str:
    key = credentials.get("api_key") or ""
    return hashlib.sha256(("avs-connection:" + key).encode()).hexdigest()[:16]


def _download(http: httpx.Client, path: str, dest: Path, limit: int) -> tuple[str, int]:
    sha, size = hashlib.sha256(), 0
    try:
        with http.stream("GET", path) as response:
            if not response.is_success:
                raise ProviderError(f"Artifact download returned HTTP {response.status_code}.", "ARTIFACT_MISSING",
                                    response.status_code >= 500)
            with dest.open("xb") as out:
                for chunk in response.iter_bytes(1024 * 1024):
                    size += len(chunk)
                    if size > limit:
                        raise ProviderError("The artifact exceeded its size limit.", "ARTIFACT_TOO_LARGE")
                    sha.update(chunk)
                    out.write(chunk)
    except httpx.RequestError:
        dest.unlink(missing_ok=True)
        raise ProviderError("The artifact download did not complete.", "PROVIDER_UNAVAILABLE", True) from None
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return sha.hexdigest(), size


def _upload(http: httpx.Client, binding: ArtifactBinding, data: dict | None = None) -> dict:
    """Stream one verified file to POST /files, re-hashing as bytes leave the trusted worker."""
    sha = hashlib.sha256()

    class _Hashing:
        """File wrapper that hashes bytes as httpx streams them; exposes size so multipart has a Content-Length."""

        def __init__(self, raw):
            self._raw = raw

        def read(self, n=-1):
            chunk = self._raw.read(n if n and n > 0 else 1024 * 1024)
            sha.update(chunk)
            return chunk

        def fileno(self):
            return self._raw.fileno()

        def tell(self):
            return self._raw.tell()

        def seek(self, offset, whence=0):
            nonlocal sha
            position = self._raw.seek(offset, whence)
            if position == 0:
                sha = hashlib.sha256()
            return position

    with binding.source.open("rb") as raw:
        from ..upload_cleanup import begin, recorded

        name, ticket = begin(PurePosixPath(binding.destination).name, binding.sha256, binding.size, binding.mime)
        uploaded, _ = request(http, "POST", "files", data=data or {},
                              files={"file": (name, _Hashing(raw), binding.mime)})
    recorded(ticket, uploaded.get("id"))
    if sha.hexdigest() != binding.sha256:
        raise Error("REFERENCE_MEDIA_CHANGED", "A staged file changed while uploading.", 409)
    declared = uploaded.get("bytes", uploaded.get("size_bytes"))
    if declared is not None and declared != binding.size:
        raise ProviderError("The provider recorded a different file size.", "ARTIFACT_INVALID")
    return uploaded


class OpenAIHostedWorkspace:
    provider_id = "openai_agents"

    def __init__(self, *, model: str, instructions: str, effort: str | None = None, budget_cents: int = 500,
                 tools: list[dict] | None = None, container_size: str = "small",
                 transport: httpx.BaseTransport | None = None, sleep: Callable[[float], None] = time.sleep):
        self.model, self.instructions, self.effort = model, instructions, effort
        self.budget_cents, self.tools, self.container_size = budget_cents, tools or [], container_size
        self._transport, self._sleep = transport, sleep

    def _http(self, credentials):
        http = client(self.provider_id, credentials)
        if self._transport is not None:
            http._transport = self._transport
        return http

    def probe(self, credentials: dict) -> CapabilitySnapshot:
        documented = "documented"
        with self._http(credentials) as http:
            request(http, "GET", "agents/sessions", params={"limit": 1})
        caps = {name: CapabilityEntry(level=documented, detail=detail) for name, detail in {
            "native_workspace": "openai_hosted environment", "file_mount": "Files API file_id at session creation",
            "file_update": "POST /agents/environments/{id}/files between turns",
            "output_artifacts": "turn-scoped artifacts under /workspace/outputs",
            "code_execution": "agent-native shell in hosted container", "continuation": "agent.session.input.message",
            "cancellation": "agent.session.input.cancel", "usage": "session usage and spend_control",
            "tool_callback": "function tools via required_actions", "network_control": "network.access disabled",
        }.items()}
        caps["argv_execution"] = CapabilityEntry(level="unavailable", detail="No remote shell API; use agent turns.")
        caps["hybrid_motion_source"] = CapabilityEntry(
            level="contract_tested", detail="AVS accepts Manim and Remotion source. Rendering requires pinned AVS workers.")
        caps["packages"] = CapabilityEntry(level="unknown", detail="Environment packages require template schema review.")
        caps["checkpoint_restore"] = CapabilityEntry(level="documented", detail="Portable checkpoint re-attached to a new session.")
        caps["skill_loading"] = CapabilityEntry(level="documented", detail="Approved skill package files mounted as inputs.")
        caps["browser_preview"] = CapabilityEntry(level="unknown", detail="Depends on hosted image tools.")
        return CapabilitySnapshot(provider=self.provider_id, connection_fingerprint=_fingerprint(credentials),
                                  api_version="OpenAI-Beta: agents=v1", model=self.model, capabilities=caps,
                                  max_input_file_bytes=OPENAI_FILE_LIMIT, max_files_per_session=OPENAI_SESSION_FILES,
                                  max_output_file_bytes=OPENAI_ARTIFACT_LIMIT, supported_runtimes=["web_canvas", "python_frame"])

    def prepare(self, ref: WorkspaceRef, credentials: dict) -> WorkspaceRef:
        ref.state = "PROVISIONING" if ref.state == "REQUESTED" else ref.state
        return ref

    def stage(self, ref: WorkspaceRef, credentials: dict, files: list[ArtifactBinding]) -> list[TransferReceipt]:
        too_big = [f.destination for f in files if f.size > OPENAI_FILE_LIMIT]
        if too_big:
            raise Error("CODING_ASSET_LIMIT", f"OpenAI hosted environments accept Files API inputs up to 50 MiB: {too_big[0]}", 422)
        if ref.provider_environment_id is None and len(ref.pending_files) + len(files) > OPENAI_SESSION_FILES:
            raise Error("CODING_ASSET_LIMIT", "OpenAI session creation accepts at most 50 files; bundle inputs into an archive.", 422)
        receipts = []
        with self._http(credentials) as http:
            for binding in files:
                uploaded = _upload(http, binding, {"purpose": "user_data", "expires_after[anchor]": "created_at",
                                                   "expires_after[seconds]": "604800"})
                file_id = path_segment(uploaded.get("id"), "file ID")
                destination = f"{INPUT_ROOT[self.provider_id]}/{binding.destination}"
                receipt = TransferReceipt(binding.destination, binding.sha256, binding.size, binding.mime, file_id,
                                          "uploaded", {"path": destination})
                if ref.provider_environment_id:
                    env = path_segment(ref.provider_environment_id, "environment ID")
                    written, _ = request(http, "POST", f"agents/environments/{env}/files",
                                         json={"type": "file_id", "file_id": file_id, "path": destination})
                    if written.get("size_bytes") not in {None, binding.size}:
                        raise ProviderError("The environment recorded a different file size.", "ARTIFACT_INVALID")
                    receipt.state = "written"
                else:
                    ref.pending_files.append(receipt)
                receipts.append(receipt)
        return receipts

    def _turns(self, http, session_id) -> list[dict]:
        return [t for t in pages(http, f"agents/sessions/{session_id}/turns", {"limit": 50, "order": "desc"},
                                 cursor_style="openai") if t.get("subagent_id") is None]

    def submit_turn(self, ref: WorkspaceRef, credentials: dict, task: CodingTask, sequence: int) -> TurnRef:
        with self._http(credentials) as http:
            if ref.provider_session_id is None:
                agent = {"model": self.model, "instructions": self.instructions}
                if self.effort:
                    agent["reasoning"] = {"effort": self.effort}
                if self.tools:
                    agent["tools"] = [{"type": "function", "name": tool_wire_name(t["name"]),
                                       "description": t.get("description", "")[:1000],
                                       "parameters": t["input_schema"]} for t in self.tools]
                body = {"agent": agent,
                        "environment": {"type": "openai_hosted", "container_size": self.container_size,
                                        "network": {"access": "disabled"},
                                        "files": [{"type": "file_id", "file_id": r.provider_file_id, "path": r.detail["path"]}
                                                  for r in ref.pending_files]},
                        "metadata": {"studio_ref": task.idempotency_key[:64]},
                        "spend_control": {"limit": self.budget_cents}, "stream": False, "input": task.instructions}
                if ref.extra.get("reconcile_only"):
                    created = self._recover(http, task.idempotency_key[:64])
                    if created is None:
                        raise ProviderError("Session identity needs reconciliation.", "REMOTE_SUBMISSION_UNKNOWN")
                else:
                    try:
                        created, _ = request(http, "POST", "agents/sessions", ambiguous=True, json=body)
                    except ProviderError as exc:
                        if exc.code != "REMOTE_SUBMISSION_UNKNOWN":
                            raise
                        created = self._recover(http, task.idempotency_key[:64])
                        if created is None:
                            raise
                ref.provider_session_id = path_segment(created.get("id"), "session ID")
                ref.provider_environment_id = (created.get("environment") or {}).get("id")
                for r in ref.pending_files:
                    r.state = "mounted"
                ref.pending_files = []
            else:
                session_id = path_segment(ref.provider_session_id, "session ID")
                if ref.extra.get("reconcile_only"):
                    # A prior POST may have succeeded before the worker lost its lease.
                    pending = [t["id"] for t in self._turns(http, session_id)
                               if t.get("id") and t["id"] not in ref.known_turn_ids]
                    if len(pending) != 1:
                        raise ProviderError("Continuation needs reconciliation.", "REMOTE_SUBMISSION_UNKNOWN")
                    ref.known_turn_ids.append(pending[0])
                    return TurnRef(ref.id, sequence, pending[0], task.idempotency_key, "SUBMITTED")
                event = {"type": "agent.session.input.message",
                         "input": [{"role": "user", "content": [{"type": "input_text", "text": task.instructions}]}]}
                request(http, "POST", f"agents/sessions/{session_id}/events", ambiguous=True,
                        headers={"Idempotency-Key": task.idempotency_key}, json={"events": [event]})
            turn_id = self._new_turn_id(http, ref)
        return TurnRef(ref.id, sequence, turn_id, task.idempotency_key, "SUBMITTED")

    def _recover(self, http, studio_ref: str) -> dict | None:
        rows = [r for r in pages(http, "agents/sessions", {"limit": 100, "metadata[studio_ref]": studio_ref},
                                 cursor_style="openai") if (r.get("metadata") or {}).get("studio_ref") == studio_ref]
        if len(rows) > 1:
            raise ProviderError("Several sessions match this attempt; reconcile before continuing.", "REMOTE_SUBMISSION_UNKNOWN")
        return rows[0] if rows else None

    def _new_turn_id(self, http, ref: WorkspaceRef, attempts: int = 6) -> str | None:
        for i in range(attempts):
            for turn in self._turns(http, ref.provider_session_id):
                if turn.get("id") and turn["id"] not in ref.known_turn_ids:
                    ref.known_turn_ids.append(turn["id"])
                    return turn["id"]
            if i + 1 < attempts:
                self._sleep(min(2.0, 0.25 * 2**i))
        return None  # resolved on the next poll; never resubmit because an ID is not yet visible

    def poll_turn(self, ref: WorkspaceRef, credentials: dict, turn: TurnRef) -> TurnObservation:
        session_id = path_segment(ref.provider_session_id, "session ID")
        with self._http(credentials) as http:
            record, _ = request(http, "GET", f"agents/sessions/{session_id}")
            if turn.provider_turn_id is None:
                turn.provider_turn_id = self._new_turn_id(http, ref, attempts=1)
            current = next((t for t in self._turns(http, session_id) if t.get("id") == turn.provider_turn_id), {})
        usage = record.get("usage") or {}
        spend = (record.get("spend_control") or {}).get("consumed")
        usage_out = {k: usage[k] for k in ("input_tokens", "output_tokens", "active_seconds") if type(usage.get(k)) is int}
        if type(spend) is int:
            usage_out["provider_cost_cents"] = spend
        calls = [ToolCallRequest(a["call_id"], tool_avs_name(a.get("name", "")), a.get("arguments") or {}, a.get("turn_id"))
                 for a in record.get("required_actions") or [] if a.get("type") == "function_call" and a.get("call_id")]
        if record.get("status") == "expired":
            return TurnObservation("FAILED", usage=usage_out, error_code="REMOTE_SESSION_LOST")
        if record.get("status") == "budget_reached":
            return TurnObservation("FAILED", ["The session reached its spending limit."], usage=usage_out,
                                   error_code="REMOTE_SESSION_BUDGET_EXCEEDED")
        status = current.get("status")
        state = {"completed": "COMPLETED", "failed": "FAILED", "cancelled": "CANCELLED"}.get(status, "RUNNING")
        if calls and state == "RUNNING":
            state = "REQUIRES_ACTION"
        error = None
        if state == "FAILED":
            error = str((current.get("error") or {}).get("code") or "REMOTE_EXECUTION_FAILED")[:60]
        return TurnObservation(state, [f"OpenAI turn status: {status or 'pending'}"], calls, usage_out, error,
                               cursor=current.get("id"))

    def submit_tool_result(self, ref: WorkspaceRef, credentials: dict, call: ToolCallRequest, result: dict) -> None:
        session_id = path_segment(ref.provider_session_id, "session ID")
        event = {"type": "agent.session.input.tool_result", "turn_id": call.turn_id, "call_id": call.call_id}
        if result.get("status") == "succeeded":
            event |= {"success": True, "output": json.dumps(result.get("content"), default=str)[:3_900_000]}
        else:
            event |= {"success": False, "error": (result.get("error_code") or "TOOL_FAILED") + ": "
                      + "; ".join(result.get("limitations") or [])[:2000]}
        with self._http(credentials) as http:
            request(http, "POST", f"agents/sessions/{session_id}/events", json={"events": [event]})

    def collect(self, ref: WorkspaceRef, credentials: dict, turn: TurnRef, expected: list[OutputSpec],
                staging: Path, attempts: int = 5) -> list[ArtifactRef]:
        if not turn.provider_turn_id:
            raise ProviderError("The completed turn has no recorded ID.", "ARTIFACT_MISSING", True)
        session_id = path_segment(ref.provider_session_id, "session ID")
        wanted = {f"{OUTPUT_ROOT[self.provider_id]}/turn-{turn.sequence}/{spec.name}": spec for spec in expected}
        found: dict[str, dict] = {}
        with self._http(credentials) as http:
            for i in range(attempts):
                rows = pages(http, f"agents/sessions/{session_id}/artifacts", {"limit": 100}, cursor_style="openai")
                for row in rows:
                    if row.get("turn_id") == turn.provider_turn_id and row.get("path") in wanted:
                        if row["path"] in found and found[row["path"]].get("id") != row.get("id"):
                            raise ProviderError("The turn published duplicate artifact paths.", "ARTIFACT_INVALID")
                        found[row["path"]] = row
                if all(p in found for p, s in wanted.items() if s.required):
                    break
                if i + 1 < attempts:
                    self._sleep(min(4.0, 0.5 * 2**i))
            missing = [s.name for p, s in wanted.items() if s.required and p not in found]
            if missing:
                raise ProviderError(f"Expected outputs are not yet published: {', '.join(missing)}.", "ARTIFACT_MISSING", True)
            refs = []
            staging.mkdir(parents=True, exist_ok=True)
            for path, row in found.items():
                spec = wanted[path]
                artifact_id = path_segment(row.get("id"), "artifact ID")
                declared = row.get("size_bytes")
                if type(declared) is int and declared > spec.max_bytes:
                    raise ProviderError("A managed artifact exceeds its size limit.", "ARTIFACT_TOO_LARGE")
                dest = staging / f"turn-{turn.sequence}-{spec.name}"
                sha, size = _download(http, f"agents/sessions/{session_id}/artifacts/{artifact_id}/content", dest,
                                      spec.max_bytes)
                if type(declared) is int and declared != size:
                    dest.unlink(missing_ok=True)
                    raise ProviderError("A managed artifact did not match its declared size.", "ARTIFACT_INVALID")
                refs.append(ArtifactRef(spec.name, dest, sha, size, artifact_id, turn.provider_turn_id))
        return refs

    def cancel(self, ref: WorkspaceRef, credentials: dict, turn: TurnRef | None) -> CancelReceipt:
        if not ref.provider_session_id:
            return CancelReceipt(False, True, "No provider session was created.")
        session_id = path_segment(ref.provider_session_id, "session ID")
        with self._http(credentials) as http:
            request(http, "POST", f"agents/sessions/{session_id}/events", ambiguous=True,
                    json={"events": [{"type": "agent.session.input.cancel"}]})
        if turn is None:
            return CancelReceipt(True, False, "Cancellation requested; reconcile the turn state.")
        observed = self.poll_turn(ref, credentials, turn)
        return CancelReceipt(True, observed.state in {"CANCELLED", "COMPLETED", "FAILED"}, observed.state)

    def close(self, ref: WorkspaceRef, credentials: dict) -> None:
        """Published artifacts outlive the environment; retention policy deletes sessions after collection."""
        return None


class ClaudeManagedWorkspace:
    provider_id = "claude_managed"

    def __init__(self, *, model: str, system: str, effort: str | None = None, budget_cents: int = 500,
                 tools: list[dict] | None = None, transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep):
        self.model, self.system, self.effort = model, system, effort
        self.budget_cents, self.tools = budget_cents, tools or []
        self._transport, self._sleep = transport, sleep

    def _http(self, credentials):
        http = client(self.provider_id, credentials)
        if self._transport is not None:
            http._transport = self._transport
        return http

    def probe(self, credentials: dict) -> CapabilitySnapshot:
        from ..providers.production import _claude_resources

        with self._http(credentials) as http:
            _claude_resources(http, credentials)
        caps = {name: CapabilityEntry(level="documented", detail=detail) for name, detail in {
            "native_workspace": "cloud environment sandbox", "file_mount": "session resources (read-only mounts)",
            "file_update": "POST /sessions/{id}/resources", "output_artifacts": "/mnt/session/outputs scoped files",
            "code_execution": "bash tool in sandbox", "continuation": "user.message on idle session",
            "cancellation": "user.interrupt", "usage": "session usage list_cost",
            "tool_callback": "agent.custom_tool_use / user.custom_tool_result",
            "network_control": "limited networking environment", "checkpoint_restore": "portable checkpoint re-mounted",
            "skill_loading": "approved skill package mounted as resource"}.items()}
        caps["argv_execution"] = CapabilityEntry(level="unavailable", detail="No remote shell API; use agent turns.")
        caps["hybrid_motion_source"] = CapabilityEntry(
            level="documented", detail="AVS accepts Manim and Remotion source. Rendering requires pinned AVS workers.")
        caps["packages"] = CapabilityEntry(level="unavailable", detail="Environment must disable package registries.")
        caps["browser_preview"] = CapabilityEntry(level="unknown")
        return CapabilitySnapshot(provider=self.provider_id, connection_fingerprint=_fingerprint(credentials),
                                  api_version=f"anthropic-version 2026-10-21; beta {CLAUDE_MANAGED}", model=self.model,
                                  capabilities=caps, max_input_file_bytes=CLAUDE_FILE_LIMIT,
                                  max_files_per_session=CLAUDE_SESSION_FILES, supported_runtimes=["web_canvas", "python_frame"])

    def prepare(self, ref: WorkspaceRef, credentials: dict) -> WorkspaceRef:
        ref.state = "PROVISIONING" if ref.state == "REQUESTED" else ref.state
        return ref

    def stage(self, ref: WorkspaceRef, credentials: dict, files: list[ArtifactBinding]) -> list[TransferReceipt]:
        if len(ref.pending_files) + len(files) > CLAUDE_SESSION_FILES:
            raise Error("CODING_ASSET_LIMIT", "Claude sessions accept at most 500 mounted files.", 422)
        receipts = []
        with self._http(credentials) as http:
            for binding in files:
                uploaded = _upload(http, binding)
                file_id = path_segment(uploaded.get("id"), "file ID")
                mount = f"/inputs/{binding.destination}"
                receipt = TransferReceipt(binding.destination, binding.sha256, binding.size, binding.mime, file_id,
                                          "uploaded", {"mount_path": mount, "path": f"/mnt/session/uploads{mount}"})
                if ref.provider_session_id:
                    session_id = path_segment(ref.provider_session_id, "session ID")
                    added, _ = request(http, "POST", f"sessions/{session_id}/resources",
                                       json={"type": "file", "file_id": file_id, "mount_path": mount})
                    receipt.state, receipt.detail["resource_id"] = "mounted", added.get("id")
                else:
                    ref.pending_files.append(receipt)
                receipts.append(receipt)
        return receipts

    def submit_turn(self, ref: WorkspaceRef, credentials: dict, task: CodingTask, sequence: int) -> TurnRef:
        from ..providers.production import _CLAUDE_TOOLS, _claude_resources

        message = {"type": "user.message", "content": [{"type": "text", "text": task.instructions}]}
        with self._http(credentials) as http:
            if ref.provider_session_id is None:
                agent, env_id = _claude_resources(http, credentials)
                override = {"type": "agent_with_overrides", "id": path_segment(agent.get("id"), "agent ID"),
                            "model": {"id": self.model}, "system": self.system, "mcp_servers": [], "skills": [],
                            "tools": [_CLAUDE_TOOLS, *({"type": "custom", "name": tool_wire_name(t["name"]),
                                                        "description": t.get("description", "")[:1000],
                                                        "input_schema": t["input_schema"]} for t in self.tools)]}
                if self.effort:
                    override["model"]["effort"] = self.effort
                if type(agent.get("version")) is int:
                    override["version"] = agent["version"]
                body = {"agent": override, "environment_id": env_id,
                        "resources": [{"type": "file", "file_id": r.provider_file_id, "mount_path": r.detail["mount_path"]}
                                      for r in ref.pending_files],
                        "metadata": {"studio_ref": task.idempotency_key[:64]}, "title": "AVS production workspace",
                        "vault_ids": [], "async_tools": {"type": "disabled"},
                        "budget": {"type": "limit", "max_list_cost": {"amount": str(self.budget_cents), "currency": "USD"}},
                        "initial_events": [message]}
                if ref.extra.get("reconcile_only"):
                    created = self._recover(http, credentials, task.idempotency_key[:64])
                    if created is None:
                        raise ProviderError("Session identity needs reconciliation.", "REMOTE_SUBMISSION_UNKNOWN")
                else:
                    try:
                        created, _ = request(http, "POST", "sessions", ambiguous=True, json=body)
                    except ProviderError as exc:
                        if exc.code != "REMOTE_SUBMISSION_UNKNOWN":
                            raise
                        created = self._recover(http, credentials, task.idempotency_key[:64])
                        if created is None:
                            raise
                ref.provider_session_id = path_segment(created.get("id"), "session ID")
                ref.provider_environment_id = created.get("environment_id")
                for r in ref.pending_files:
                    r.state = "mounted"
                ref.pending_files = []
                marker = self._latest_user_message(http, ref.provider_session_id)
            else:
                session_id = path_segment(ref.provider_session_id, "session ID")
                if ref.extra.get("reconcile_only"):
                    raise ProviderError("Continuation needs reconciliation.", "REMOTE_SUBMISSION_UNKNOWN")
                sent, _ = request(http, "POST", f"sessions/{session_id}/events", ambiguous=True, json={"events": [message]})
                ids = [e.get("id") for e in (sent.get("data") or sent.get("events") or []) if isinstance(e, dict)]
                marker = ids[0] if ids and ids[0] else self._latest_user_message(http, session_id)
        if marker:
            ref.known_turn_ids.append(marker)
        return TurnRef(ref.id, sequence, marker, task.idempotency_key, "SUBMITTED")

    def _recover(self, http, credentials, studio_ref):
        params = {"limit": 100}
        if credentials.get("agent_id"):
            params["agent_id"] = path_segment(credentials["agent_id"], "agent ID")
        rows = [r for r in pages(http, "sessions", params, cursor_style="claude")
                if (r.get("metadata") or {}).get("studio_ref") == studio_ref]
        if len(rows) > 1:
            raise ProviderError("Several sessions match this attempt; reconcile before continuing.", "REMOTE_SUBMISSION_UNKNOWN")
        return rows[0] if rows else None

    def _events(self, http, session_id, limit=100) -> list[dict]:
        snapshot, _ = request(http, "GET", f"sessions/{session_id}/events", params={"limit": limit, "order": "desc"})
        return [e for e in snapshot.get("data", []) if isinstance(e, dict)]

    def _latest_user_message(self, http, session_id) -> str | None:
        return next((e.get("id") for e in self._events(http, session_id) if e.get("type") == "user.message"), None)

    def poll_turn(self, ref: WorkspaceRef, credentials: dict, turn: TurnRef) -> TurnObservation:
        session_id = path_segment(ref.provider_session_id, "session ID")
        with self._http(credentials) as http:
            record, _ = request(http, "GET", f"sessions/{session_id}")
            history = self._events(http, session_id)
        # Events are newest first; only events after this turn's user.message belong to the turn.
        index = next((i for i, e in enumerate(history) if e.get("id") == turn.provider_turn_id), len(history))
        newer = history[:index]
        answered = {e.get("custom_tool_use_id") for e in newer if e.get("type") == "user.custom_tool_result"}
        calls = [ToolCallRequest(e["id"], tool_avs_name(e.get("name", "")), e.get("input") or {})
                 for e in newer if e.get("type") == "agent.custom_tool_use" and e.get("id") not in answered
                 and e.get("evaluated_permission", "allow") == "allow"]
        idle = next((e for e in newer if e.get("type") == "session.status_idle"), None)
        usage = record.get("usage") or {}
        list_cost = (usage.get("list_cost") or {}).get("amount")
        usage_out = {k: usage[k] for k in ("input_tokens", "output_tokens") if type(usage.get(k)) is int}
        if (usage.get("list_cost") or {}).get("currency") == "USD" and isinstance(list_cost, str) and list_cost.isdecimal():
            usage_out["provider_list_cost_cents"] = int(list_cost)
        if record.get("status") == "terminated":
            return TurnObservation("FAILED", ["Claude terminated the session."], usage=usage_out, error_code="REMOTE_SESSION_LOST")
        if idle is not None:
            reason = (idle.get("stop_reason") or {}).get("type")
            if reason == "end_turn":
                interrupted = any(e.get("type") == "user.interrupt" for e in newer)
                return TurnObservation("CANCELLED" if interrupted else "COMPLETED", ["Claude turn ended."], usage=usage_out)
            if reason == "requires_action":
                return TurnObservation("REQUIRES_ACTION", ["Claude is waiting on a tool result."], calls, usage_out)
            if reason == "budget_reached":
                return TurnObservation("FAILED", ["Claude reached its session budget."], usage=usage_out,
                                       error_code="REMOTE_SESSION_BUDGET_EXCEEDED")
        return TurnObservation("REQUIRES_ACTION" if calls else "RUNNING", ["Claude is working."], calls, usage_out)

    def submit_tool_result(self, ref: WorkspaceRef, credentials: dict, call: ToolCallRequest, result: dict) -> None:
        session_id = path_segment(ref.provider_session_id, "session ID")
        text = json.dumps(result.get("content"), default=str) if result.get("status") == "succeeded" else (
            "ERROR " + (result.get("error_code") or "TOOL_FAILED") + ": " + "; ".join(result.get("limitations") or []))
        event = {"type": "user.custom_tool_result", "custom_tool_use_id": call.call_id,
                 "content": [{"type": "text", "text": text[:3_900_000]}]}
        if result.get("status") != "succeeded":
            event["is_error"] = True
        with self._http(credentials) as http:
            request(http, "POST", f"sessions/{session_id}/events", json={"events": [event]})

    def collect(self, ref: WorkspaceRef, credentials: dict, turn: TurnRef, expected: list[OutputSpec],
                staging: Path, attempts: int = 6) -> list[ArtifactRef]:
        session_id = path_segment(ref.provider_session_id, "session ID")
        prefix = f"turn-{turn.sequence}/"
        names = {prefix + s.name: s for s in expected}
        found: dict[str, dict] = {}
        with self._http(credentials) as http:
            for i in range(attempts):
                for row in pages(http, "files", {"limit": 100, "scope_id": session_id}, cursor_style="claude"):
                    if row.get("downloadable") is not True or (row.get("scope") or {}).get("id") not in {None, session_id}:
                        continue
                    name = str(row.get("filename") or "").removeprefix("/mnt/session/outputs/")
                    if name in names:
                        if name in found and found[name].get("id") != row.get("id"):
                            raise ProviderError("The session returned duplicate artifact paths.", "ARTIFACT_INVALID")
                        found[name] = row
                if all(n in found for n, s in names.items() if s.required):
                    break
                if i + 1 < attempts:
                    self._sleep(min(4.0, 0.5 * 2**i))  # list can lag the idle event
            missing = [s.name for n, s in names.items() if s.required and n not in found]
            if missing:
                raise ProviderError(f"Expected outputs are not yet listed: {', '.join(missing)}.", "ARTIFACT_MISSING", True)
            refs = []
            staging.mkdir(parents=True, exist_ok=True)
            for name, row in found.items():
                spec = names[name]
                file_id = path_segment(row.get("id"), "file ID")
                declared = row.get("size_bytes")
                if type(declared) is int and declared > spec.max_bytes:
                    raise ProviderError("A managed artifact exceeds its size limit.", "ARTIFACT_TOO_LARGE")
                dest = staging / f"turn-{turn.sequence}-{spec.name}"
                sha, size = _download(http, f"files/{file_id}/content", dest, spec.max_bytes)
                if type(declared) is int and declared != size:
                    dest.unlink(missing_ok=True)
                    raise ProviderError("A managed artifact did not match its declared size.", "ARTIFACT_INVALID")
                refs.append(ArtifactRef(spec.name, dest, sha, size, file_id, turn.provider_turn_id))
        return refs

    def cancel(self, ref: WorkspaceRef, credentials: dict, turn: TurnRef | None) -> CancelReceipt:
        if not ref.provider_session_id:
            return CancelReceipt(False, True, "No provider session was created.")
        session_id = path_segment(ref.provider_session_id, "session ID")
        with self._http(credentials) as http:
            request(http, "POST", f"sessions/{session_id}/events", ambiguous=True,
                    json={"events": [{"type": "user.interrupt"}]})
        if turn is None:
            return CancelReceipt(True, False, "Interrupt requested; reconcile the session state.")
        observed = self.poll_turn(ref, credentials, turn)
        return CancelReceipt(True, observed.state in {"CANCELLED", "COMPLETED", "FAILED"}, observed.state)

    def close(self, ref: WorkspaceRef, credentials: dict) -> None:
        return None
