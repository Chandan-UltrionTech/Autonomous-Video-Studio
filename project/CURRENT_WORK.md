# Current Work

The rebuilt local API and worker load the Stage 2 timeout patch with `STUDIO_NO_SPEND=1`. The direct Claude coding path pins a per-attempt poll deadline and reports provider activity. Newly resolved video-coder policies use the specialist's 900-second default subject to the job limit. Job `54faafcf-d326-4b98-8e4e-b556caf1d16e` recovered the completed Claude session and reached review with version 1.

Worker SIGTERM now allows in-flight specialist results to persist and stops new specialist dispatches. Compose grants five minutes.

## Submission candidate · OFFLINE_COMPLETE_READY_FOR_CREDITS

[Current evidence and pilot runbook](SUBMISSION_REPORT.md). STUDIO_NO_SPEND=1 is verified locally. Long execution stays off by default. Two L1 cuts rendered with stacked panels, burned captions and closing cards. Campaign logo policy and project replay passed with a contrast probe. Dual-worker recovery, MinIO, both migration cycles, 28 unit and 28 Playwright checks passed. Manim and Remotion each rendered six chapters and replayed identical bytes. Guest isolation, reference ingestion and all four guard cases passed on runsc. All 473 current pytest IDs passed across runs. The initial full run exited 1. See [case outcomes](evidence/submission-tests.json) for 19 skips and three failures or errors resolved in follow-up runs. Live authorship, OAuth, approved assets and Yug review remain external. No live activity.

## Earlier checkpoints

## 24 December 2026 | ENGINEERING OPEN

MinIO persistence and cleanup now pass. Both pinned motion engines passed under runsc. Keep STUDIO_NO_SPEND=1 and long programs disabled by default.

The full selection exited 1 with 462 passed, 3 skipped and 2 guest setup errors. After fixing the temporary WSL bridge and MinIO fixture cleanup, all 22 affected tests passed. Both Linux-only cases passed separately. All 467 unique cases have passing evidence across runs.

[Commands and evidence](evidence/p8_1224_verification.md) | [Exit codes, hashes and skip reconciliation](evidence/p8_1224_results.json) | [Worker and cut evidence](evidence/p8_1223_local.md)

## Earlier checkpoint

> Older entries prior to 2026-12-21 were rotated to `archive/project/CURRENT_WORK.full-2026-12-21.md` (do not read unless explicitly asked).

## Current Status (2026-12-22)

- **Phase** — Local integration, engineering open. The [final results](evidence/p8_results.json) show 449 passes, 3 skips, zero failures. Two skips passed on Linux. MinIO remains open. No pilot. See [sign-off](PRE_LIVE_ENGINEERING_SIGNOFF.md).
- **Schema head:** Alembic `0027_campaign_commands` (verified on SQLite and disposable PostgreSQL 18.3).
- **Active graph:** Graph `3.0.0` (`STUDIO_ENABLE_LONG_PROGRAMS` remains unset/gated).
- **Key deliverables added (2026-12-22):**
  - P0: [ENGINEERING_EVIDENCE.md](file:///e:/Autonomous-Video-Studio/project/ENGINEERING_EVIDENCE.md) baseline, route/no-spend/180s inventory, AC/LG ledger.
  - P1: `production_profiles.py`, `GET /api/v1/production-profiles`, 390s quote & scenario parity, UI clamps removed.
  - P2: `product/campaigns/ultrion-tech.v1.json` (48 rows, PDF pp. 9–11 visually verified), `0023_campaign_bank`, `campaigns.py`, `campaign_routes.py`, `CampaignBankPage.tsx`.
  - P3: `program_plan.py`, `media/program_assembly.py`, real 390s 11,700-frame L1 fixture MP4 + recovery tests.
  - P4: `0024_evidence_and_cuts`, `demo_evidence.py`, `cuts.py`, `CutEditor.tsx`, two real 9:16 portrait cuts from L1.
  - P5: `0025_release_reservations`, `release_reservations.py` (Yug approver guard, IST slot math, conditional claim fencing).
  - P6: `distribution.py` (5 injected recovery conditions, independent thumbnail retry, visibility mismatch hold, long IG disabled).
  - P7: `0026_campaign_outcomes`, `campaign_outcomes.py`, `OutcomesPage.tsx` (15-creative panel, IST working-day SLA, keyword-only unknown).
  - P8: `tests/test_campaign_offline_journey.py` and [PRE_LIVE_ENGINEERING_SIGNOFF.md](file:///e:/Autonomous-Video-Studio/project/PRE_LIVE_ENGINEERING_SIGNOFF.md).

## Open External & Remaining Local Gates

- Current integration includes explicit seed apply, recording verification, a portrait preview, 1,350-frame cut fixtures, pre-dispatch recall, thumbnail retry on the same remote ID, and follow-up and calendar controls. The unmocked browser uses temporary storage.
- See the sign-off for the unresolved managed long graph, recording compositor, independent child lifecycle, distribution and runtime gates. The browser boundary matrix, keyboard cut preview, project-image selection and both PostgreSQL lock orders for edit and cancel passed. Linux guest, Manim, Remotion, reference, broker and lease checks now have separate local results.
- External activity remains blocked. No deployment, real provider session, live account or pilot was authorized.
