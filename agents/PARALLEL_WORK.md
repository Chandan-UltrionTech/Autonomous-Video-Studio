# Parallel engineering ownership — existing repository, full product

**No reduction of final product scope.** These are simultaneously executable workstreams, not deferred phases. BUILDER AGENT coordinates and owns integration. VIDEO CODING AGENT is a remote runtime provider invoked *by the finished application* to author each user's video, not an independent engineer implementing the AVS website.

## Coordinate on the actual repository layout
The 2026-12-11 code snapshot uses `backend/studio/`, `web/`, `tests/`, `migrations/`, `infra/`, `contracts/` and root infrastructure. Preserve this structure rather than gratuitously moving everything to hypothetical `apps/*` paths in early planning docs.

- **Owner A — Contracts, persistence and migration:** `contracts/*`, `backend/studio/contracts.py`, `db.py`, `storage.py`, `migrations/*`; adds actual code project/artifact manifest, removes composition-only runtime contract, preserves immutable versions and approval invariants. Main integrator approves edits to shared contracts.
- **Owner B — CREATIVE AGENT and trends:** `backend/studio/research.py`, `story.py`, `autopilot.py`, research/provider adapters; builds source-backed director-quality briefs and genre-only/blank Autopilot paths.
- **Owner C — VIDEO CODING AGENT API adapters:** `backend/studio/providers/production.py` and related provider HTTP/file/session modules; genuine OpenAI Agents and Claude Managed sessions and code artifacts; no fixed motif as required output.
- **Owner D — Dynamic source renderer/audio/QA:** `backend/studio/media/*` and new isolated render worker; executes C's actual generated source, provides safe audio APIs/utilities, media validation and reproducible rerender. Coordinate contracts with A and C; do not delete legacy modules before caller migration.
- **Owner E — Web application:** `web/src/*`, component tests; actual Stage 1/Stage 2 selector, trace, code-artifact files, MP4, versions, review, cost/quality controls and publishing UX.
- **Owner F — Publishing and security:** `backend/studio/youtube.py`, Instagram connector, approval/publisher logic in workflow/routes, secret isolation, OAuth and idempotent posting. Coordinate shared routes with integrator.
- **Owner G — Integrator/reliability:** `backend/studio/workflow.py`, `worker.py`, `api.py`, `routes.py`, end-to-end tests, deployment/compose, docs and project checkpoints. Integrates all workstreams and keeps CI/test proof authoritative.

Main integrator assigns *actual ownership* before delegation; if two teams need the same module, settle a change contract and designate one committer. Parallel agents must not edit the same file simultaneously. Feature branches/worktrees may be used, but merge and test continuously; no isolated demonstrations that do not use the real application API.

## Shared cutover rules
1. Freeze `ROLE_GLOSSARY.md`, project artifact schema, provider adapter contract, job-state transition and artifact storage semantics before diverging.
2. Provide contract tests with test-only fixtures; **never** use fixtures as proof cloud coding works.
3. Stage 2 provider must output real executable code project; renderer must execute it; two distinct prompts must yield distinct generated code. Check DG-01..DG-10.
4. Preserve existing auth, DB, jobs, historical videos, approvals and functionality. Migrate incrementally with regression tests.
5. Keep `project/PROJECT_STATE.yaml`, `CURRENT_WORK.md`, `CURRENT_HANDOFF.md`, and `VERIFICATION.md` updated after meaningful integrated work.
