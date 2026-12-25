# Verification Log

Local backend rollout on 2026-12-24. With `STUDIO_NO_SPEND=1`, `docker compose build api worker` and `docker compose up -d --no-build --no-deps --force-recreate --wait --wait-timeout 75 api worker` passed. Both containers loaded the 900-second default, honored an explicit override and contained the persisted deadline code. Both health checks passed, the browser-facing readiness endpoint returned HTTP 200, and the recovered job remained in `awaiting_review`. The targeted no-spend suite passed 48 tests with 5 deselected. No live provider work was started during rollout.

Stage 2 recovery on 2026-12-24. Claude reported `end_turn` after 11m 12s. Its event history showed 17 model requests and 32 sandbox tool calls. AVS recovered the pinned Graph 2.0.0 session through Retry from checkpoint. Version 1 passed deterministic QA and reached `awaiting_review`. FFprobe reported 45 seconds, H.264 720×1280 at 30 fps, 1,350 frames and AAC. Full FFmpeg decode passed. Five frames were inspected, and the file matched the stored SHA-256 `882b179b587d7ef706d6623a37e1aee87381daf85611a5d3e26a6b7999bed651`. The running stack used its existing backend image for this recovery.

STUDIO_NO_SPEND=1 python -m pytest -q tests/test_production_recovery_matrix.py --tb=short passed all 3 tests. docker compose config --quiet passed. No live restart or provider retry.

## Submission candidate · OFFLINE_COMPLETE_READY_FOR_CREDITS

[Current evidence and pilot runbook](SUBMISSION_REPORT.md). STUDIO_NO_SPEND=1 is verified locally. Long execution stays off by default. Two L1 cuts rendered with stacked panels, burned captions and closing cards. Campaign logo policy and project replay passed with a contrast probe. Dual-worker recovery, MinIO, both migration cycles, 28 unit and 28 Playwright checks passed. Manim and Remotion each rendered six chapters and replayed identical bytes. Guest isolation, reference ingestion and all four guard cases passed on runsc. All 473 current pytest IDs passed across runs. The initial full run exited 1. See [case outcomes](evidence/submission-tests.json) for 19 skips and three failures or errors resolved in follow-up runs. Live authorship, OAuth, approved assets and Yug review remain external. No live activity.

## Earlier checkpoints

## 24 December 2026 | ENGINEERING OPEN

Real MinIO, Manim, Remotion, both managed worker cases, database migration cycles, PostgreSQL restore and four claim interleavings passed. Build, Vitest (27), Playwright (28), loopback API browser, Ruff and whitespace checks passed. No live or pilot activity.

The full selection exited 1 with 462 passed, 3 skipped and 2 guest setup errors. After fixing the temporary WSL bridge and MinIO fixture cleanup, all 22 affected tests passed. Both Linux-only cases passed separately. All 467 unique cases have passing evidence across runs.

[Commands and evidence](evidence/p8_1224_verification.md) | [Exit codes, hashes and skip reconciliation](evidence/p8_1224_results.json) | [Worker and cut evidence](evidence/p8_1223_local.md)

## Earlier checkpoint

> Older entries prior to 2026-12-21 were rotated to `archive/project/VERIFICATION.full-2026-12-21.md` (do not read unless explicitly asked).

## Final offline regression · 22 December 2026

**P8 decision — ENGINEERING OPEN.** The [full rerun](evidence/p8_results.json) finished with **449 passed, 3 skipped, 0 failed** in 2,491.12 s. The Unix lease and broker tests passed separately on Linux. MinIO multipart immutability and restart is the only unverified test. All four Remotion cases passed with the confirmed free-tier determination. Build, 27 Vitest tests, 28 Playwright tests, four PostgreSQL interleavings, Ruff and whitespace checks passed. Supplemental selections overlap. Live testing remains unauthorised.

See the [ledger](ENGINEERING_EVIDENCE.md) for exact commands and [decision](PRE_LIVE_ENGINEERING_SIGNOFF.md) for the unresolved managed long graph, recording comparison and independent child releases. The most recent code fingerprint starts with `70d130f288a2`.

## Earlier summary from 2026-12-22 (`STUDIO_NO_SPEND=1`)

| Area | Latest Result | Evidence |
|---|---|---|
| P0–P8 Ultrion Tech offline bundle (14 test modules) | **39 passed, 1 skipped** in 26.70s (exit 0) | `project/PRE_LIVE_ENGINEERING_SIGNOFF.md`, `project/ENGINEERING_EVIDENCE.md` |
| Alembic `0023`–`0026` (SQLite + disposable PG 18.3) | **2 passed** (`sqlite` + `postgresql`) in 8.98s (exit 0) | `tests/test_migrations.py` (`STUDIO_TEST_POSTGRES_DSN` port 15433) |
| P1–P6 adjacent backend regressions | P1: 19/1 skip; P2: 4/1 skip; P4: 7/4 skip; P5: 11/0; P6: 17/0 (all exit 0) | `project/ENGINEERING_EVIDENCE.md` |
| Ruff lint & whitespace | `ruff check backend tests quality` → 0 errors; `git diff --check` → exit 0 | P8 sign-off |
| Web build, unit & campaign Playwright | `tsc --noEmit` + Vite build 710ms; Vitest 12 files / **26 passed**; Playwright campaign **2 passed** | P8 sign-off |
| P3 390s L1 fixture & P4 two 9:16 cuts | 11,700 decoded frames verified, A/V sync <= 0.06s, two 45s 9:16 portrait MP4s | `.studio-data/p3-fixture/`, `.studio-data/p4-cuts/` |
| Full legacy suites, worker/delivery wiring, live gates | **Open (`ENGINEERING OPEN`)** | `project/PRE_LIVE_ENGINEERING_SIGNOFF.md` |

## Standard Verification Commands

```powershell
.\.venv\Scripts\ruff.exe check backend tests quality
.\.venv\Scripts\python.exe -m pytest -q
npm --prefix web run build
npm --prefix web run test:unit
npm --prefix web test
```

## Resumed offline integration · 22 December 2026

P8 remains **ENGINEERING OPEN** at migration 0027_campaign_commands. See [the integration record](ENGINEERING_EVIDENCE.md) for exact commands, evidence and open skips. Full Python snapshot 418 passed, 24 skipped, one stale browser selector failed and passed on rerun. Integrated selection 74 passed and 4 skipped, PostgreSQL selection 10 passed, preview selection 18 passed and 2 skipped, latest controls 7 passed and 1 skipped. Web build, 27 Vitest, 28 Playwright, Ruff and whitespace checks passed. Suites overlap. No live authorization.
