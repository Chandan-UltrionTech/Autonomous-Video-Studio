# RUNTIME_CONTRACT — Operational API/website compatibility (replaces IMPLEMENTATION_V1.md)

**Status:** Canonical runtime detail below `contracts/CONTRACTS.md` and `contracts/VIDEO_PROJECT_ARTIFACT_CONTRACT.md`. Last revised 2026-12-11.

## API/session behavior preserved from previous runtime contract
- Endpoints use `/api/v1` unless versioned API migration explicitly changes them. Use envelope behavior documented in `contracts/OPENAPI_ENDPOINTS.md`.
- Browser sessions use HttpOnly SameSite=Strict cookies as appropriate; unsafe methods require `X-Studio-Request: 1` unless approved CSRF defense supersedes it. OAuth callback uses a one-use state/nonce and PKCE verifier stored encrypted; only workspace-authorized users view assets.
- `CreateVideoRequest` in `CONTRACTS.md` is canonical. Presets resolve before enqueue and are persisted. Supported portrait sizes include 720×1280 and 1080×1920, delivery h264, fps 24/30 as supported by selected renderer; reject unsupported modes truthfully.
- Video inputs may omit topic when genre-only discovery or Autopilot is enabled; no artificial required-topic check.
- Review POST accepts decision (approve/reject/revision), asset version, artifact SHA256, comments and exact publish metadata (title, caption, privacy, accounts, disclosure flags and optional publication time). Server computes metadata digest and binds target IDs. Publication POST cannot override the approved media or publish metadata. Authentication and roles enforced in API.
- Expected endpoints include logout, publish account discovery/connection/disconnection, settings, project templates. Job events replay after monotonic cursor; SSE supported where configured. Media URLs are workspace-authenticated and use immutable artifact IDs.

## Stage 2 contract is fundamentally DIFFERENT from old file
Production adapters MUST send the CREATIVE AGENT's complete director brief and VideoSpec to selected Codex/Claude VIDEO CODING AGENT, and request generation/modification of real executable animation **source code plus audio integration**. Deliver `project.zip`, manifest, logs, and MP4 if cloud rendered, or send **the generated project** to isolated hybrid renderer. See `VIDEO_PROJECT_ARTIFACT_CONTRACT.md`.

**REMOVE the previous requirement**: "hybrid worker only interprets allowlisted declarative composition; agent-supplied source retained as opaque download." It is replaced by safe, isolated execution of the actual agent-authored project. Allowlisted *dependencies and sandbox capabilities* are a security control; allowlisted *visual motifs as the only executable output* are not.

## Safe compatibility strategy
Keep old videos viewable/downloadable as legacy library assets. Old `composition.json` may be preserved as optional storyboard metadata. Do not label legacy fixed-motif output as verified Stage 2 coding-agent generation. New Video Project Manifest schema version `2.0.0` is authoritative for new jobs. Provide migrations and tests instead of erasing user records.
