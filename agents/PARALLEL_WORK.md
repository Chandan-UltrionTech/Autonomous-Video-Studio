# Parallel coding-agent collaboration and ownership

## Worktree ownership
A foundation: `apps/api/core`, `packages/contracts`, `infra`, `migrations`; B research: `apps/api/research`, `apps/api/autopilot`; C cloud: `apps/api/providers/production`; D media: `workers/renderer`, `packages/renderer-templates`, `apps/api/qa`; E web: `apps/web`; F publish: `apps/api/publishing`, OAuth; G integrator: CI/tests, project state/docs. Change shared contracts through lead-reviewed proposals only.

## Working agreement
Every agent uses separate branch/worktree, reads `AGENTS.md`, contracts and acceptance, publishes merge-ready changes with tests and code review. Do not run two agents concurrently on same file. Integrator merges against live CI and re-runs E2E on every joint milestone. Do not change data semantics via frontend-only patches. Each branch gives a clear handoff summary, any required migrations, new env vars and external blockers.

## Handoff format
`Task`, `Owner`, `Branch/commit`, `Files changed`, `Contract version`, `Commands executed`, `Tests PASS/FAIL/BLOCKED_EXTERNAL`, `Known blockers`, `Next executable task`, `Migration/deployment note`, `Proof artifacts`.

## Agent prompt
See `agents/MASTER_BUILD_PROMPT.md` for the single executable assignment; it instructs continuous, complete integration and acceptance verification.
