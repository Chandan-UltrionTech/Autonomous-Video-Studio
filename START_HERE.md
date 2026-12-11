# START_HERE — Single entry point for builders

Read `GOAL.md` and `AGENTS.md` first, then PRD, architecture, contracts, security, acceptance, implementation plan. Verify actual repository code and installed dependencies. Create or update project state files (templates provided). Implement actual functionality against the contracts. Run concrete integration and end-to-end tests; document truthful failures.

## Order of technical dependency, not reductions in product scope
- Freeze schemas, provider capability model, job state machine, storage contract and approval invariant.
- Establish real cloud-agent-to-MP4 artifact execution and a local/hybrid fallback.
- Build independent API, worker, dashboard, research and publishing capabilities against those contracts in parallel; integrate continuously.
- Verify manual/autopilot, provider switching, revision, approval and publishing together.

## Workspace conventions
Use monorepo `apps/web`, `apps/api`, `workers/orchestrator`, `workers/renderer`, `packages/contracts`, `packages/renderer-templates`, `infra`, `tests`, `project`. Spec pack has documents; agent creates implementation directories. API is the source of truth for state. Workers never write browser state directly.

## Mandatory first preflight
Check environment: Python/Node/FFmpeg/Chromium dependencies, network restrictions, container runtime, selected cloud agent API eligibility, provider key scopes, credential storage, OAuth callback domain, test channels, Remotion license, disk and RAM. Record status in `project/PROJECT_STATE.yaml`; absent access is a blocker not an invitation to fabricate a connector.

## Top-level success definition
One real user creates a video, one unattended cycle discovers a source-backed topic, workers create playable MP4s, manager reviews and approves a specific artifact, at least one connected social channel records a real uploaded post. If external review/permissions prevent upload, document exact external impediment and keep the rest production-ready.
