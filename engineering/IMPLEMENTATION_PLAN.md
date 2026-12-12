# Integrated Implementation Plan — Full Scope, No Reduced-Feature Phases

## Work policy
Build the complete product described by PRD and acceptance criteria. **Workstreams are parallel ownership zones, not a promise to postpone requested features**. The critical path is real cloud session -> produced project/video -> verified artifact -> actual approval -> actual publisher, while all remaining features are built concurrently. Merge continuously into a single running application.

## Workstream A: Foundation / contracts / infrastructure
Owner: architecture lead. Deliver monorepo, CI, Docker, Postgres/Alembic, object store, queue, auth/RBAC, central Pydantic/TS schemas, job state machine, outbox, integration fixtures. Tests: migrations, tenancy, authorization, restart. Do not block other teams: publish schema and mock fixture adapters first, but never represent fixtures as provider integration.

## Workstream B: Stage 1 research and creative director
Owner: AI/research engineer. Deliver trend collectors, manual prompts, source snapshots and claims ledger, topic scoring/dedup, model adapters, structured output validation, narrative/editable script, creative direction, style and platform constraints; tests with source verification and schema fixtures. Split research facts and creativity to reduce hallucination.

## Workstream C: Stage 2 managed coding agents
Owner: cloud agents engineer. Deliver OpenAI Agents and Claude Managed VIDEO CODING AGENT adapters, eligibility/credential checks, remote sessions executing detailed full director prompt, **video-specific executable source code creation**, runnable project artifacts, logs, render handoff, cancellation/revision, safe retries, model/effort/speed mapping. Keep self-hosted adapters extensible. Require actual video fixture smoke test for each enabled provider.

## Workstream D: Rendering, assets and QA
Owner: media engineer. Deliver isolated sandbox RENDER WORKER that builds and executes **VIDEO CODING AGENT generated projects**, optional reusable starter libraries for mascot/doodle/comic coding, provider-agnostic audio/asset adapters, captions, licensed sound, FFmpeg QA, cloud/hybrid mode, render controls and manifest validation. Do not use hardcoded visual motifs as the main renderer. Reuse existing successful video project's animation setup when provided; otherwise original test templates. Document experimental 3D/advanced styles and implement explicit supported capability flags with tests.

## Workstream E: Frontend / review UX
Owner: web engineer. Deliver dashboard, creation form with provider stage selectors, real-time job details, autopilot rules, preview player, comments/QA sources, approval/reject/revise, library/version diff, publishing calendars, usage, connectors, account/admin settings, accessibility. Typed API client generated from contracts; implement all error/loading states.

## Workstream F: Stage 3 publishing and compliance
Owner: integrations engineer. Deliver YouTube OAuth/upload/polling, Meta professional account authorization/publish/polling, Postiz option, approval hash guard, publish metadata verification, duplicate-prevention, schedule/retry and audit, publishing/legal validations and integration tests. API integrations blocked by ungranted app/creator permissions must report exact reason and pass adapter conformance tests without fake posting.

## Workstream G: Cross-cutting QA, reliability and deployment
Owner: integrator/test engineer. Deliver regression tests, end-to-end jobs, source/policy/security testing, metrics/cost controls, kill switch, docs/state updates, deployment, incident runbook, cloud provider outage and worker crash recovery. Own cross-workstream merge.

## Parallel coordination
- One integrator owns `packages/contracts`, DB migrations and state machine, accepts contract change proposals through PR.
- Teams own nonoverlapping directories; each PR includes contract-version compatibility and tests.
- Merge slice by slice along one real job flow, not per UI page. Demonstrate generated MP4 early but **do not** treat that as end of project.
- Every merge updates state and verification; if CI integration fails, fix before expanding feature surface.

## Implementation task graph (all required)
A1 schemas/capabilities → A2 DB/auth/queue/artifacts → B1 source connectors → B2 structured stories → C1 cloud-session adapters → C2 retrieval/logging → D1 renderer/templates → D2 QA → E1 create/jobs UI → E2 review/history → F1 OAuth → F2 approval-locked publishing → G1 end-to-end tests/observability/deployment. In parallel: B3 Autopilot, E3 provider connections, C3 self-hosted/fallback, D3 style and audio library, F3 additional platforms, G2 security/cost.

## 24-hour execution cadence (planning, not feature cuts)
0–2h: contract freeze, credentials preflight, actual remote-agent artifact test, repo+CI boot.
2–7h: parallel implementation of all seven workstreams; first integrated manual creation/MP4 smoke test.
7–13h: connect auto discovery, extra providers, rendering controls, review and publishing; run integrated test after each connector.
13–19h: full UI, QA, revision/versioning, storage, security, recovery, video templates; real credentials tested.
19–24h: end-to-end manual + autonomous + publication tests, fix integration failures, deploy, document remaining external blockers. If team capacity insufficient, continue implementation; never claim incomplete features finished.

## Key risks/mitigations
Cloud API beta entitlement → check credentials at minute zero; self-hosted fallback. Managed sandbox lacks video dependencies → hybrid isolated renderer. OAuth app approval delays → honest blocked status and test-account walkthrough; no bypass. 3D/complex animation inconsistent → reusable template capability registry + per-style QA. Costs spike → budget reservation, policy limits and kill switch. Trend feed unavailable → multiple independent compliant sources and freshness fallbacks. Multiple coding agents conflict → directory ownership and contract gate.

## Deliverable proof
Working code, UI, production config, schema migrations, tests and generated video artifacts. Attach exact job trace, MP4 hash, research links, approvals, post URL/remote ID if connected, provider tests/capability status, cost report and unresolved external blockers. `product/ACCEPTANCE.md` controls finish line.

## Hard correction to existing codebase (not a restart)
Inspect `backend/studio/providers/production.py`, `backend/studio/media/composition.py`, `backend/studio/media/audio.py`, workflow/API/UI and current integration tests. Retain working auth/queue/storage/provider eventing/review. Replace composition-only Stage 2 with real code-authored video project contract and separate source-executing render worker. Update stale docs and acceptance evidence. Test two distinct creative prompts, revision, source bundle, actual MP4 and publishing approval. These are **parallel technical dependencies**, not an excuse to postpone full product goals.
