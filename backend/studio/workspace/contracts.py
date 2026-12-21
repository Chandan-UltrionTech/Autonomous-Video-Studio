"""Workspace driver contract (v1). Managed drivers execute through their agent's native tools and turns; only the
self-managed guest exposes argument-vector execution. A missing capability is a typed failure, never a downgrade."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from ..contracts import Error, digest, utcnow

CONTRACT_VERSION = "avs.workspace/1"
LEVELS = ("unknown", "documented", "contract_tested", "live_confirmed", "unavailable")
CAPABILITIES = ("native_workspace", "file_mount", "file_update", "output_artifacts", "code_execution", "packages",
                "network_control", "skill_loading", "tool_callback", "continuation", "cancellation", "usage",
                "checkpoint_restore", "browser_preview", "argv_execution")

STATES = ("REQUESTED", "PROVISIONING", "READY", "ACTIVE", "CHECKPOINTED", "PAUSED", "RESTORING", "CANCELLING",
          "CANCELLED", "EXPIRED", "FAILED", "CLOSED")
TRANSITIONS: dict[str, set[str]] = {
    "REQUESTED": {"PROVISIONING", "FAILED", "CANCELLED"},
    "PROVISIONING": {"READY", "ACTIVE", "FAILED", "CANCELLING", "EXPIRED"},
    "READY": {"ACTIVE", "CANCELLING", "CLOSED", "EXPIRED", "FAILED"},
    "ACTIVE": {"CHECKPOINTED", "READY", "PAUSED", "CANCELLING", "FAILED", "EXPIRED"},
    "CHECKPOINTED": {"ACTIVE", "READY", "CLOSED", "EXPIRED", "PAUSED", "CANCELLING"},
    "PAUSED": {"ACTIVE", "RESTORING", "CANCELLING", "CLOSED", "EXPIRED"},
    "RESTORING": {"READY", "ACTIVE", "FAILED"},
    "CANCELLING": {"CANCELLED", "FAILED"},
    "EXPIRED": {"RESTORING", "CLOSED"},
    "FAILED": {"RESTORING", "CLOSED"},
    "CANCELLED": {"CLOSED"},
    "CLOSED": set(),
}
TURN_STATES = ("PLANNED", "SUBMITTING", "SUBMITTED", "RUNNING", "REQUIRES_ACTION", "COLLECTING", "COMPLETED", "FAILED", "CANCELLED",
               "RECONCILIATION_REQUIRED")


def check_transition(current: str, target: str) -> None:
    if target not in TRANSITIONS.get(current, set()):
        raise Error("WORKSPACE_STATE_INVALID", f"Workspace cannot move from {current} to {target}.", 409)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CapabilityEntry(_Strict):
    level: Literal[LEVELS]  # type: ignore[valid-type]
    detail: str = ""
    evidence: str | None = None


class CapabilitySnapshot(_Strict):
    contract_version: str = CONTRACT_VERSION
    provider: str
    connection_fingerprint: str
    api_version: str
    model: str | None = None
    account_tier: str | None = None
    capabilities: dict[str, CapabilityEntry]
    max_input_file_bytes: int | None = None
    max_inline_total_bytes: int | None = None
    max_output_file_bytes: int | None = None
    max_files_per_session: int | None = None
    supported_runtimes: list[str] = Field(default_factory=list)
    probed_at: str = Field(default_factory=lambda: utcnow().isoformat())
    expires_at: str | None = None

    def require(self, *names: str, minimum: str = "contract_tested") -> None:
        order = {"unavailable": -1, "unknown": 0, "documented": 1, "contract_tested": 2, "live_confirmed": 3}
        missing = [n for n in names if order[self.capabilities.get(n, CapabilityEntry(level="unknown")).level] < order[minimum]]
        if missing:
            raise Error("UNSUPPORTED_CAPABILITY", f"{self.provider} lacks verified capabilities: {', '.join(missing)}.", 409)

    def digest(self) -> str:
        return digest(self.model_dump(mode="json", exclude={"probed_at", "expires_at"}))


class WorkspacePolicy(_Strict):
    """Replaces the fixed four-action allowance with user-policy limits enforced by orchestration."""
    max_turns: int = Field(default=6, ge=1, le=64)
    max_tool_calls: int = Field(default=60, ge=0, le=2000)
    max_compute_seconds: int = Field(default=1800, ge=10, le=86_400)
    max_wall_seconds: int = Field(default=7200, ge=60, le=172_800)
    max_parallel_experiments: int = Field(default=1, ge=1, le=8)
    max_repair_rounds: int = Field(default=2, ge=0, le=8)
    reserve_for_final_render_usd: float = Field(default=0.0, ge=0)
    network: Literal["disabled", "mediated"] = "disabled"
    max_input_bytes: int = Field(default=200 * 1024**2, ge=1)

    def digest(self) -> str:
        return digest(self.model_dump(mode="json"))


_DEST = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.\-/]{0,239}\Z")


@dataclass(frozen=True)
class ArtifactBinding:
    """One verified file to place in the workspace. ``source`` is a local verified file path (never model bytes)."""
    destination: str  # relative to the provider's input root
    source: Path
    sha256: str
    size: int
    mime: str
    library_version_id: str | None = None
    role: str = "input"

    def __post_init__(self):
        if (not _DEST.fullmatch(self.destination) or any(p in {"..", "."} for p in PurePosixPath(self.destination).parts)
                or not re.fullmatch(r"[a-f0-9]{64}", self.sha256)):
            raise Error("ARTIFACT_INVALID", "Workspace destination or digest failed validation.", 422)


@dataclass
class TransferReceipt:
    destination: str
    sha256: str
    size: int
    mime: str
    provider_file_id: str | None
    state: str  # uploaded | mounted | written | failed
    detail: dict = field(default_factory=dict)


@dataclass
class WorkspaceRef:
    id: str
    provider: str
    state: str
    policy_hash: str
    provider_session_id: str | None = None
    provider_environment_id: str | None = None
    fence: int = 0
    pending_files: list[TransferReceipt] = field(default_factory=list)
    known_turn_ids: list[str] = field(default_factory=list)
    extra: dict = field(default_factory=dict)


@dataclass(frozen=True)
class CodingTask:
    instructions: str
    idempotency_key: str
    expected_outputs: tuple[str, ...] = ("project.zip", "production-manifest.json")

    def __post_init__(self):
        if len(self.instructions.encode()) > 3_500_000:
            raise Error("SPEC_INVALID", "The task envelope exceeds the provider input limit.", 422)


@dataclass
class TurnRef:
    workspace_id: str
    sequence: int
    provider_turn_id: str | None
    idempotency_key: str
    state: str = "SUBMITTED"


@dataclass
class ToolCallRequest:
    call_id: str
    name: str
    arguments: dict
    turn_id: str | None = None


@dataclass
class TurnObservation:
    state: str
    events: list[str] = field(default_factory=list)
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    usage: dict = field(default_factory=dict)
    error_code: str | None = None
    cursor: str | None = None


@dataclass(frozen=True)
class OutputSpec:
    name: str
    max_bytes: int
    required: bool = True


@dataclass
class ArtifactRef:
    name: str
    path: Path
    sha256: str
    size: int
    provider_artifact_id: str | None
    turn_id: str | None


@dataclass
class CheckpointRef:
    workspace_id: str
    sha256: str
    path: Path
    manifest: dict


@dataclass
class CancelReceipt:
    requested: bool
    confirmed: bool
    detail: str = ""


class WorkspaceDriver(Protocol):
    provider_id: str

    def probe(self, credentials: dict) -> CapabilitySnapshot: ...

    def prepare(self, ref: WorkspaceRef, credentials: dict) -> WorkspaceRef: ...

    def stage(self, ref: WorkspaceRef, credentials: dict, files: list[ArtifactBinding]) -> list[TransferReceipt]: ...

    def submit_turn(self, ref: WorkspaceRef, credentials: dict, task: CodingTask, sequence: int) -> TurnRef: ...

    def poll_turn(self, ref: WorkspaceRef, credentials: dict, turn: TurnRef) -> TurnObservation: ...

    def submit_tool_result(self, ref: WorkspaceRef, credentials: dict, call: ToolCallRequest, result: dict) -> None: ...

    def collect(self, ref: WorkspaceRef, credentials: dict, turn: TurnRef, expected: list[OutputSpec],
                staging: Path) -> list[ArtifactRef]: ...

    def cancel(self, ref: WorkspaceRef, credentials: dict, turn: TurnRef | None) -> CancelReceipt: ...

    def close(self, ref: WorkspaceRef, credentials: dict) -> None: ...
