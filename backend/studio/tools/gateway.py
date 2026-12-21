"""Single authorization point for tools used by specialist agents, managed provider custom tools and the self-managed
loop. Authority comes from the trusted principal (resolved from durable provider-session mapping or a job-scoped
credential), the immutable run policy and approved, pinned tool definitions. Model-supplied text never grants
permission; tool descriptions and results are untrusted data.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import jsonschema
from sqlalchemy import select

from ..contracts import Error, digest
from ..db import Job, ToolDefinition, ToolInvocation, WorkspaceSession, lock_row, now, uid

NAME = re.compile(r"[a-z][a-z0-9_]{0,31}(\.[a-z][a-z0-9_]{0,47}){1,2}\Z")
CLASSIFICATIONS = {"read", "write", "acquire", "execute", "paid"}
FORBIDDEN_PREFIXES = ("publish.", "oauth.", "credentials.", "billing.", "admin.")
MAX_RESULT_BYTES = 256_000
_SECRETISH = re.compile(r"(sk-[A-Za-z0-9_-]{16,}|sk-ant-[A-Za-z0-9_-]{16,}|AIza[0-9A-Za-z_-]{30,}|"
                        r"(?i:bearer\s+[A-Za-z0-9._-]{16,})|X-Amz-Signature=[a-f0-9]+|ya29\.[A-Za-z0-9._-]+)")


@dataclass(frozen=True)
class Principal:
    """Who is calling, derived by trusted services only."""
    workspace_id: str
    job_id: str
    role: str
    production_run_id: str | None = None
    workspace_session_id: str | None = None
    fence: int | None = None
    policy: dict = field(default_factory=dict)  # immutable run policy snapshot (tool allowlist, limits)

    @property
    def policy_hash(self) -> str:
        return digest(self.policy)


@dataclass
class ToolContext:
    conf: Any
    session: Any
    principal: Principal
    store: Any = None
    deadline: float = 0.0


@dataclass(frozen=True)
class ToolResult:
    status: str
    content: Any
    artifact_refs: list = field(default_factory=list)
    usage: dict = field(default_factory=dict)
    limitations: list = field(default_factory=list)
    error_code: str | None = None

    def as_dict(self):
        return {"status": self.status, "content": self.content, "artifact_refs": self.artifact_refs,
                "usage": self.usage, "limitations": self.limitations, "error_code": self.error_code}


Handler = Callable[[ToolContext, dict], ToolResult]
HANDLERS: dict[str, Handler] = {}


def handler(name: str):
    def register(fn: Handler) -> Handler:
        HANDLERS[name] = fn
        return fn
    return register


def schema_digest(definition: dict) -> str:
    return digest({k: definition[k] for k in ("name", "version", "input_schema", "classification", "permissions")})


def require_local_schema(value):
    """Disallow schema fetches outside the acquisition transport, including nested references."""
    if isinstance(value, dict):
        for key, child in value.items():
            if key in {"$ref", "$dynamicRef", "$recursiveRef"} and not (
                isinstance(child, str) and child.startswith("#")
            ):
                raise Error("TOOL_DEFINITION_INVALID", "Only local schema references are supported.", 422)
            require_local_schema(child)
    elif isinstance(value, list):
        for child in value:
            require_local_schema(child)


def register_definition(session, *, workspace_id: str, definition: dict, approved_by: str | None) -> ToolDefinition:
    name = definition.get("name", "")
    if not NAME.fullmatch(name) or name.startswith(FORBIDDEN_PREFIXES):
        raise Error("TOOL_DEFINITION_INVALID", "Tool names must be namespaced and cannot target publication or credentials.", 422)
    if definition.get("classification") not in CLASSIFICATIONS:
        raise Error("TOOL_DEFINITION_INVALID", "Unknown tool classification.", 422)
    try:
        require_local_schema(definition["input_schema"])
        jsonschema.Draft202012Validator.check_schema(definition["input_schema"])
    except (KeyError, jsonschema.SchemaError):
        raise Error("TOOL_DEFINITION_INVALID", "The tool input schema is invalid.", 422) from None
    if definition["input_schema"].get("type") != "object" or definition["input_schema"].get("additionalProperties") is not False:
        raise Error("TOOL_DEFINITION_INVALID", "Tool inputs must be closed JSON objects.", 422)
    row = ToolDefinition(
        id=uid(), workspace_id=workspace_id, name=name, version=str(definition.get("version", "1.0.0")),
        schema_digest=schema_digest(definition | {"version": str(definition.get("version", "1.0.0"))}),
        provider=definition.get("provider", "avs"), source=definition.get("source", "builtin"),
        permissions=list(definition.get("permissions", [])), classification=definition["classification"],
        data_policy=definition.get("data_policy", "workspace_only"),
        destinations=list(definition.get("destinations", [])), cost_model=definition.get("cost_model", {}),
        timeout_seconds=int(definition.get("timeout_seconds", 30)), max_bytes=int(definition.get("max_bytes", MAX_RESULT_BYTES)),
        sandbox_required=bool(definition.get("sandbox_required", False)),
        approval_status="approved" if approved_by else "pending_review", approved_by=approved_by,
        definition={k: definition[k] for k in ("description", "input_schema") if k in definition}, created_at=now())
    session.add(row)
    session.flush()
    return row


def resolve_principal_for_provider_session(session, *, provider_id: str, provider_session_id: str) -> Principal:
    """Map a provider event to the AVS job that owns the session. Never trust tenant/role fields from the model."""
    row = session.scalar(select(WorkspaceSession).where(WorkspaceSession.provider_id == provider_id,
                                                        WorkspaceSession.provider_session_id == provider_session_id))
    if row is None or row.state in {"CLOSED", "CANCELLED", "FAILED", "EXPIRED"}:
        raise Error("FORBIDDEN", "The tool call does not belong to an active AVS workspace.", 403)
    job = session.get(Job, row.job_id)
    policy = (job.applied or {}).get("cp2_policy") or {}
    return Principal(workspace_id=row.workspace_id, job_id=row.job_id, role="video_coder",
                     production_run_id=row.production_run_id, workspace_session_id=row.id, fence=row.fence, policy=policy)


def _allowed(principal: Principal, definition: ToolDefinition) -> None:
    allow = (principal.policy.get("tools") or {})
    pinned = allow.get(definition.name)
    if pinned is None:
        raise Error("TOOL_NOT_PERMITTED", f"{definition.name} is not enabled for this production.", 403)
    if pinned not in {definition.version, definition.schema_digest}:
        raise Error("TOOL_NOT_PERMITTED", "The approved tool version changed. A new quote is required.", 409)
    roles = principal.policy.get("tool_roles", {}).get(definition.name)
    if roles is not None and principal.role not in roles:
        raise Error("TOOL_NOT_PERMITTED", "This role may not use the tool.", 403)
    if definition.classification in {"write", "execute"} and principal.role in {"critic", "av_critic", "script_critic"}:
        raise Error("TOOL_NOT_PERMITTED", "Independent critics have read-only tools.", 403)


def _redact(value):
    if isinstance(value, str):
        return _SECRETISH.sub("[redacted]", value)
    if isinstance(value, list):
        return [_redact(v) for v in value]
    if isinstance(value, dict):
        return {k: _redact(v) for k, v in value.items()}
    return value


def invoke(ctx: ToolContext, *, call_id: str, tool_name: str, arguments: Any) -> ToolResult:
    """Validate, authorize, de-duplicate, execute and persist one tool call."""
    principal, session = ctx.principal, ctx.session
    if not isinstance(call_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", call_id):
        raise Error("TOOL_CALL_INVALID", "Invalid tool call identifier.", 422)
    if not isinstance(arguments, dict) or len(json.dumps(arguments, default=str)) > 64_000:
        raise Error("TOOL_CALL_INVALID", "Tool arguments must be a JSON object under 64 KB.", 422)
    if tool_name.startswith(FORBIDDEN_PREFIXES):
        raise Error("TOOL_NOT_PERMITTED", "Publishing and credential tools are not available to creative agents.", 403)
    input_hash = digest({"tool": tool_name, "arguments": arguments})
    definition = session.scalar(select(ToolDefinition).where(
        ToolDefinition.workspace_id == principal.workspace_id, ToolDefinition.name == tool_name,
        ToolDefinition.approval_status == "approved").order_by(ToolDefinition.created_at.desc()))
    if definition is None:
        raise Error("TOOL_NOT_PERMITTED", f"{tool_name} is not an approved tool.", 403)
    _allowed(principal, definition)
    _check_fence(session, principal)
    prior = session.scalar(select(ToolInvocation).where(ToolInvocation.workspace_id == principal.workspace_id,
                                                        ToolInvocation.call_id == call_id))
    if prior is not None:
        if prior.input_hash != input_hash or prior.job_id != principal.job_id or prior.tool_definition_id != definition.id:
            raise Error("TOOL_CALL_CONFLICT", "This call ID was already used with different input.", 409)
        if prior.status in {"succeeded", "failed"}:
            return ToolResult(**(prior.result or {"status": prior.status, "content": None}))
        raise Error("TOOL_CALL_IN_PROGRESS", "The call is still being reconciled.", 409, True)
    try:
        require_local_schema(definition.definition["input_schema"])
        jsonschema.validate(arguments, definition.definition["input_schema"])
    except jsonschema.ValidationError as exc:
        raise Error("TOOL_CALL_INVALID", f"Arguments do not match the tool schema: {exc.message[:200]}", 422) from None
    _check_fence(session, principal)
    _check_limits(session, principal, definition)
    invocation = ToolInvocation(id=uid(), workspace_id=principal.workspace_id, job_id=principal.job_id,
                                production_run_id=principal.production_run_id, role=principal.role, call_id=call_id,
                                tool_definition_id=definition.id, tool_name=tool_name, input_hash=input_hash,
                                policy_hash=principal.policy_hash, fence=principal.fence, status="dispatching",
                                created_at=now(), updated_at=now())
    session.add(invocation)
    session.flush()
    fn = HANDLERS.get(tool_name)
    if definition.provider == "mcp":
        from . import mcp_client

        def fn(context, args):
            return mcp_client.invoke(context, definition, args)

    if fn is None:
        result = ToolResult("failed", None, error_code="TOOL_UNAVAILABLE",
                            limitations=["No executor is registered for this tool in this deployment."])
    else:
        ctx.deadline = time.monotonic() + definition.timeout_seconds
        try:
            result = fn(ctx, arguments)
        except Error as exc:
            result = ToolResult("failed", None, error_code=exc.code, limitations=[str(exc)[:300]])
        if time.monotonic() > ctx.deadline:
            result = ToolResult("failed", None, error_code="TOOL_TIMEOUT", limitations=["The tool exceeded its time limit."])
    payload = _redact(result.as_dict())
    if len(json.dumps(payload, default=str)) > definition.max_bytes:
        payload = ToolResult("failed", None, error_code="TOOL_RESULT_TOO_LARGE",
                             limitations=["The tool result exceeded its size limit."]).as_dict()
    invocation.status = "succeeded" if payload["status"] == "succeeded" else "failed"
    invocation.result, invocation.usage = payload, payload.get("usage") or {}
    invocation.error_code, invocation.updated_at = payload.get("error_code"), now()
    if principal.workspace_session_id:
        ws = lock_row(session, WorkspaceSession, principal.workspace_session_id)
        ws.tool_calls_used = (ws.tool_calls_used or 0) + 1
    return ToolResult(**payload)


def _check_fence(session, principal: Principal) -> None:
    if principal.workspace_session_id is None:
        return
    ws = session.get(WorkspaceSession, principal.workspace_session_id)
    if ws is None or ws.fence != principal.fence or ws.state in {"CLOSED", "CANCELLED", "FAILED", "EXPIRED", "CANCELLING"}:
        raise Error("LEASE_LOST", "The workspace lease changed; stale tool calls are rejected.", 409)


def _check_limits(session, principal: Principal, definition: ToolDefinition) -> None:
    limits = principal.policy.get("limits") or {}
    if principal.workspace_session_id and limits.get("max_tool_calls") is not None:
        ws = session.get(WorkspaceSession, principal.workspace_session_id)
        if (ws.tool_calls_used or 0) >= int(limits["max_tool_calls"]):
            raise Error("TOOL_BUDGET_EXHAUSTED", "The production reached its tool-call limit.", 409)
    estimate = float((definition.cost_model or {}).get("max_usd_per_call") or 0)
    if definition.classification == "paid" or estimate > 0:
        from ..finance import production_headroom_usd

        job = session.get(Job, principal.job_id)
        reserve = float(limits.get("reserve_for_final_render_usd") or 0)
        if job is None or production_headroom_usd(session, job) - reserve < estimate:
            raise Error("BUDGET_EXCEEDED", "The tool call would exceed the remaining authorized budget.", 402)


# ---------------------------------------------------------------------------------------------------------------------
# Built-in definitions. Executors live with their subsystems and register via @handler.
# ---------------------------------------------------------------------------------------------------------------------

BUILTIN_DEFINITIONS = [
    {"name": "asset.search", "version": "1.0.0", "classification": "read", "permissions": ["library:read"],
     "description": "Search approved workspace library assets by text, kind, runtime and tags.",
     "input_schema": {"type": "object", "additionalProperties": False, "properties": {
         "query": {"type": "string", "maxLength": 200}, "kind": {"type": "string", "maxLength": 40},
         "runtime": {"type": "string", "maxLength": 40},
         "tags": {"type": "array", "items": {"type": "string", "maxLength": 40}, "maxItems": 8},
         "limit": {"type": "integer", "minimum": 1, "maximum": 50}}}},
    {"name": "asset.inspect", "version": "1.0.0", "classification": "read", "permissions": ["library:read"],
     "description": "Inspect one exact library version: components, rights, compatibility and dependencies.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["version_id"],
                      "properties": {"version_id": {"type": "string", "minLength": 36, "maxLength": 36}}}},
    {"name": "asset.bind", "version": "1.0.0", "classification": "write", "permissions": ["library:bind"],
     "description": "Bind an exact approved library version to this production at a destination path.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["version_id", "purpose", "destination"],
                      "properties": {"version_id": {"type": "string", "minLength": 36, "maxLength": 36},
                                     "purpose": {"type": "string", "maxLength": 120},
                                     "destination": {"type": "string", "pattern": "^[a-z0-9][a-z0-9_./-]{0,159}$"},
                                     "scene_id": {"type": "string", "maxLength": 80}}}},
    {"name": "skill.catalog", "version": "1.0.0", "classification": "read", "permissions": ["skills:read"],
     "description": "List approved skills (name and description only) pinned to this production.",
     "input_schema": {"type": "object", "additionalProperties": False, "properties": {}}},
    {"name": "skill.load", "version": "1.0.0", "classification": "read", "permissions": ["skills:read"],
     "description": "Load SKILL.md for one pinned skill, or one referenced file within the package.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["skill"],
                      "properties": {"skill": {"type": "string", "maxLength": 64},
                                     "path": {"type": "string", "maxLength": 200}}}},
]


def ensure_builtin_definitions(session, workspace_id: str, approved_by: str | None = "system") -> list[ToolDefinition]:
    rows = []
    for definition in BUILTIN_DEFINITIONS:
        existing = session.scalar(select(ToolDefinition).where(ToolDefinition.workspace_id == workspace_id,
                                                               ToolDefinition.name == definition["name"],
                                                               ToolDefinition.version == definition["version"]))
        rows.append(existing or register_definition(session, workspace_id=workspace_id, definition=definition,
                                                    approved_by=approved_by))
    return rows


@handler("asset.search")
def _asset_search(ctx: ToolContext, args: dict) -> ToolResult:
    from ..production_assets import library

    results = library.search(ctx.session, workspace_id=ctx.principal.workspace_id, query=args.get("query", ""),
                             kind=args.get("kind"), runtime=args.get("runtime"), tags=args.get("tags"),
                             limit=args.get("limit", 10))
    return ToolResult("succeeded", {"results": results})


@handler("asset.inspect")
def _asset_inspect(ctx: ToolContext, args: dict) -> ToolResult:
    from ..production_assets import library

    return ToolResult("succeeded", library.inspect(ctx.session, workspace_id=ctx.principal.workspace_id,
                                                   version_id=args["version_id"]))


@handler("asset.bind")
def _asset_bind(ctx: ToolContext, args: dict) -> ToolResult:
    from ..production_assets import library

    row = library.bind(ctx.session, workspace_id=ctx.principal.workspace_id, job_id=ctx.principal.job_id,
                       production_run_id=ctx.principal.production_run_id, version_id=args["version_id"],
                       purpose=args["purpose"], destination=args["destination"], scene_id=args.get("scene_id"))
    return ToolResult("succeeded", {"binding_id": row.id, "dependency_hash": row.dependency_hash})
