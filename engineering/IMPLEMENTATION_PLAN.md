# Live Pilot & Production Closure Plan

> **Updated 2026-12-21.** The original Dec 11 multi-team build plan is superseded by the current working tree (Graph `3.0.0`, Alembic `0022_multi_account_and_schedules`, isolated Manim/Remotion/Three.js+GSAP renderers verified locally under WSL gVisor `runsc`). Do **not** consult `archive/` for planning.

## Current Baseline
- Local offline engineering verification is complete under `STUDIO_NO_SPEND=1` (407 Python tests reconciled, Vitest 24, Playwright 26, PostgreSQL 18.3 & SQLite migrations verified).
- See [project/FINAL_OFFLINE_AUDIT.md](file:///e:/Autonomous-Video-Studio/project/FINAL_OFFLINE_AUDIT.md) and [project/SANDBOX_AND_PRODUCTION_READINESS.md](file:///e:/Autonomous-Video-Studio/project/SANDBOX_AND_PRODUCTION_READINESS.md).

## Remaining Milestones (Live Pilot → Launch)

1. **Freeze Release Candidate**
   - Review uncommitted working-tree changes, freeze an exact revision, build pinned API/worker/web/Manim/Remotion images, and run the full regression suite against that revision.
2. **Provision Hosted Environment (Linux + gVisor)**
   - Deploy Linux workers, private isolated rendering brokers (`runsc`), PostgreSQL 18, S3-compatible object storage, HTTPS ingress, secrets store, backups, and monitoring.
   - Apply Alembic migrations through `0022_multi_account_and_schedules` before starting updated API/worker processes.
   - Verify restore, isolation, cancellation, socket ownership recovery, and browser-disconnect continuity on the actual host.
3. **Controlled Live Pilot**
   - Keep `STUDIO_NO_SPEND=1` until explicit funding/authorization is granted.
   - Proposed pilot cap: `$50` API funding, `$10` first-job target, concurrency `1`, auto-publishing disabled.
   - Verify live OpenAI Managed Agents, Claude Managed Agents (separate run), Gemini audiovisual review, usage/cost reconciliation, and provider file cleanup.
   - Inspect one deliberately weak first cut, its critique, and the bounded repair delta.
4. **Autopilot & Multi-Account Publishing**
   - Validate blank-topic discovery → draft → approval queue using multi-account rules (`target_account_ids`, `per_account_daily_cap`, `format_class`, `use_global_schedule`).
   - Connect real YouTube Data API v3 and Instagram API OAuth test accounts, approve one exact artifact hash, upload, and verify remote post ID/URL.
5. **Registered Creative Benchmark**
   - Execute [quality/CREATIVE_BENCHMARK.md](file:///e:/Autonomous-Video-Studio/quality/CREATIVE_BENCHMARK.md): 30 videos across 5 categories, 15 blinded pairs, 3 independent human reviewers (≥ 45 judgments).
   - Promotion requires ≥ 70% preference on non-tied pairs, median ≥ 4/5, no category regression, and zero critical integrity/rights failures.
6. **Sign-Off**
   - Reconcile every binding item in [product/ACCEPTANCE.md](file:///e:/Autonomous-Video-Studio/product/ACCEPTANCE.md) (AC-01–18) and [CLOUD_INTEGRATION_AND_LAUNCH_GATE.md](file:///e:/Autonomous-Video-Studio/CLOUD_INTEGRATION_AND_LAUNCH_GATE.md) (LG-01–14) before production release.
