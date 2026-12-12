# START_HERE — Single entry point for builders

## Critical first reads
Read `ROLE_GLOSSARY.md`, `GOAL.md`, `product/USER_JOURNEYS_AND_BOUNDARIES.md`, `contracts/VIDEO_PROJECT_ARTIFACT_CONTRACT.md`, `engineering/VIDEO_CODING_AGENT_EXECUTION.md`, and `quality/DYNAMIC_VIDEO_E2E_PROOF.md` **before** interpreting any older provider/template instructions. Current repository contains partial implementation: preserve it and repair Stage 2; do not reset to a blank repository.


Read `GOAL.md` and `AGENTS.md` first, then **`CLOUD_INTEGRATION_AND_LAUNCH_GATE.md`** (mandatory cloud execution, media and publishing proof), PRD, architecture, contracts, security, acceptance, implementation plan. Verify actual repository code and installed dependencies. Create or update project state files (templates provided). Implement actual functionality against the contracts. Run concrete integration and end-to-end tests; document truthful failures.

## Order of technical dependency, not reductions in product scope
- Freeze schemas, provider capability model, job state machine, storage contract and approval invariant.
- Establish real cloud-agent-to-MP4 artifact execution and a local/hybrid fallback.
- Build independent API, worker, dashboard, research and publishing capabilities against those contracts in parallel; integrate continuously.
- Verify manual/autopilot, provider switching, revision, approval and publishing together.

## Workspace conventions
Keep **existing** `web/` and `backend/studio/` directories if present; never force a monorepo restructuring merely because early docs proposed `apps/*` and `packages/*`. Use whatever working structure is present, with clear provider/renderer boundaries. API is the source of truth for state. Workers never write browser state directly.

## Mandatory first preflight
Check environment: Python/Node/FFmpeg/Chromium dependencies, network restrictions, container runtime, selected cloud agent API eligibility, provider key scopes, credential storage, OAuth callback domain, test channels, Remotion license, disk and RAM. Record status in `project/PROJECT_STATE.yaml`; absent access is a blocker not an invitation to fabricate a connector.

## Top-level success definition
One real user creates a video, one unattended cycle discovers a source-backed topic, workers create playable MP4s, manager reviews and approves a specific artifact, at least one connected social channel records a real uploaded post. If external review/permissions prevent upload, document exact external impediment and keep the rest production-ready.
