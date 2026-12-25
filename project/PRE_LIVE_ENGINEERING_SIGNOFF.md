# Pre-Live Engineering Sign-Off (P8)

> See [the submission report](SUBMISSION_REPORT.md) for current verification and remaining gates. The findings below predate the rendered cuts, logo, selector and runtime changes.

## 24 December 2026 | ENGINEERING OPEN

**The three runtime blockers are resolved.** Real MinIO multipart and restart checks passed with an anonymous volume. Pinned Manim and Remotion passed rendering, graph, hard-exit and concurrent restart checks under runsc. Both 390 s worker cases passed in the full run.

The build, 27 unit tests, 28 Playwright tests, real API browser journey, both database migration cycles and PostgreSQL restore passed. One Playwright proxy request to loopback was refused.

**Remaining local scope.** P4 table reflow is still a draft option. The renderer supports center crop and WebVTT, and the browser edits the opening subtitle. The closing action is retained as metadata. The review UI and media owners need to prove table reflow through a saved, rendered child before signing off that requirement. The long-program coding and speech boundaries still use isolated fixtures. Keep long programs disabled by default. Real cleared footage, account permissions, provider execution and human review remain separate external gates. No pilot is authorized.

The full selection exited 1 with 462 passed, 3 skipped and 2 guest setup errors. After fixing the temporary WSL bridge and MinIO fixture cleanup, all 22 affected tests passed. Both Linux-only cases passed separately. All 467 unique cases have passing evidence across runs.

[Commands and evidence](evidence/p8_1224_verification.md) | [Exit codes, hashes and skip reconciliation](evidence/p8_1224_results.json) | [Worker and cut evidence](evidence/p8_1223_local.md)

## Earlier checkpoint

- **Date:** 2026-12-22
- **Plan:** [docs/superpowers/plans/2026-12-22-avs-engineering.md](file:///e:/Autonomous-Video-Studio/docs/superpowers/plans/2026-12-22-avs-engineering.md)
- **Base Revision:** `f9b8476d0fb1f228496640ddddc9a95d393a2bf1` + working tree (uncommitted, unrelated untracked PDF/docs preserved)
- **Schema head:** `0027_campaign_commands` (verified on SQLite AND disposable PostgreSQL 18.3, `alembic check` clean)
- **Graph Version:** `3.0.0` (unchanged; legacy graphs remain registered)
- **Safety Lock:** `STUDIO_NO_SPEND=1` throughout; `STUDIO_ENABLE_LONG_PROGRAMS` remains unset (long-form execution gated)
- **Environment:** Windows, Python 3.12.0 (`.venv`), Node v24.11.1, npm 11.12.0, FFmpeg/ffprobe 8.1.2, local PostgreSQL 18.3 disposable instance

## Decision

**P8 decision — ENGINEERING OPEN.** The [full rerun](evidence/p8_results.json) finished with **449 passed, 3 skipped, 0 failed** in 2,491.12 s. The Unix lease and broker tests passed separately on Linux. MinIO multipart immutability and restart is the only unverified test. All four Remotion cases passed with the confirmed free-tier determination. Build, 27 Vitest tests, 28 Playwright tests, four PostgreSQL interleavings, Ruff and whitespace checks passed. Supplemental selections overlap. Live testing remains unauthorised.

Do not request or start a live pilot. This review supersedes earlier completion labels. The existing implementation was resumed in place at base f9b8476. See [the evidence ledger](ENGINEERING_EVIDENCE.md) for current results and the difference between fixture and provider evidence.

### Findings after the integration pass

| Phase | Verified locally | Remaining gate |
|---|---|---|
| P0 | Source fingerprint and no-spend lock recorded. A disposable loopback database and network-disabled Linux fixtures were used. | The full run and per-case skip reconciliation are recorded in the result file. |
| P1–P2 | Restored drafts respect the legacy 180 s limit and preserve profiled duration for validation. The browser previews 48 additions before explicit apply. Five drafts and L1 navigation work. | The supplemental browser journey checked 180, 181, 299, 300, 390, 420 and 421 seconds, mixed unsupported outputs, exact usage estimates and blocked long execution. Creating a recurring rule was deliberately excluded. |
| P3 | A fresh temporary 390 s master has 11,700 frames. Chapter hashes are mandatory. The scene path saves immutable program revisions under the active job fence and links new scene sources to their plan. Linux runsc development and Manim tests cover isolation, restart, timeouts and checkpoint restore. | A managed 3.0.0 long job still stops before authoring. The scene path has no verified managed recovery through captions, audio mix and export. Keep the feature disabled. |
| P4 | Saved-project recording selector, measured ranges, required S25 tags, source rights, reviewer and file revalidation, portrait excerpt and opening subtitle preview. Verified two distinct 1,350-frame 9:16 test-pattern clips. | Missing trusted insertion and frame comparison of cleared footage. The full table view is a reference before reflow. A saved draft does not itself produce independent child versions, captions and delivery sets. Keep demo generation blocked. |
| P5 | Designated reviewer, account policy and UTC reservations. Stale masters, changed metadata, leases and stale revisions block release or recall. Same-day edits revoke the approval and cancel unsent outbox work. Two-connection slot contention covered separately. | The PostgreSQL probe proves both lock orders for edit and cancellation against the real YouTube claim query. Claims stop before transport. Hosted permissions are external. |
| P6 | The actual variant approval, queue and YouTube worker paths run against a simulated transport. A lost thumbnail reply recovers by existing video ID with one media transfer and one creative receipt. | The image picker and exact hash check use saved, authorised assets and revoke existing approval. Unified status across both adapters and a complete multi-account campaign recovery journey remain open. Provider processing and public visibility are unverified. |
| P7 | Browser covers manual profile checks, reply defaults, holiday-adjusted deadline, first reply and incident entry with bank ID, resolution and evidence reference. Attribution is bound to a released creative. Reports exclude later releases and compare full-window exposure. | The UI loads older enquiries, incidents and releases. A 201-row test covers timestamp ties, concurrent insertion and foreign cursors. The real API browser check loaded all 201 incidents by keyboard at 390 px. Late follow-up audit and human editorial review remain unverified. |
| P8 | Web build, 27 unit and 28 browser tests passed. Local Linux broker lifecycle, guest, lease, Manim and reference-container tests passed. | MinIO is absent from the isolated cache. All four Remotion cases passed with the operator-confirmed free-tier determination in the isolated process. All earlier open checkpoints remain blocking. |

### Current media evidence

Temporary session fixtures regenerate the master and cuts from source. No previous .studio-data files are required. FFprobe measured H.264 and AAC at exactly 45.000 s for each 360 × 640 cut. Decoding returned 1,350 frames per cut. At 13 s the scoring excerpt is blue and the invoice excerpt purple. FFmpeg measured mean volume of −24.1 dB in both. These are synthetic colour and tone fixtures. They do not establish intelligibility, a real demonstration or phone readability.

| Output | SHA-256 |
|---|---|
| L1, 390 s, audio 390.0213 s | `29f74aedf282025fb01b5baadaac00ae3dda6bdcbcc505ace3eaa582336e789d` |
| 90–135 s | `1e35ecc9e5c1f4d1c9a2efc24ae15edd524dce0bec06649edd3b8054eea7fe98` |
| 210–255 s | `58ffe5806ae24f575fd167d5a85ca87f9b61c24884b29e888c7c35df9af8a920` |

### Earlier verification snapshot

The commands below document the original worktree. Results from the resumed pass are in the ledger and take precedence.

## Historical commands and results

| Check | Command | Exit | Result |
|---|---|---:|---|
| P0–P8 Python bundle | `STUDIO_NO_SPEND=1 .\.venv\Scripts\python.exe -m pytest -q -ra tests/test_no_spend.py tests/test_graph_version_registry.py tests/test_migrations.py tests/test_production_profiles.py tests/test_campaign_bank.py tests/test_long_program.py tests/test_program_recovery.py tests/test_demo_evidence.py tests/test_campaign_cuts.py tests/test_campaign_approval.py tests/test_release_reservations.py tests/test_campaign_distribution.py tests/test_campaign_outcomes.py tests/test_campaign_offline_journey.py` | 0 | **39 passed, 1 skipped** (PG skip covered separately below) in 26.70s |
| Disposable PG 18.3 + SQLite migrations | `STUDIO_TEST_POSTGRES_DSN=postgresql+psycopg://postgres@127.0.0.1:15433/postgres .\.venv\Scripts\python.exe -m pytest -v -ra tests/test_migrations.py` | 0 | **2 passed** (`sqlite` + `postgresql`) in 8.98s; `0023`–`0026` clean |
| P1 adjacent regressions | `pytest -q tests/test_production_profiles.py tests/test_usage_analytics.py tests/test_concurrency_and_finance.py tests/test_phase_e_autopilot.py` | 0 | **19 passed, 1 skipped** in 24.84s |
| P2 adjacent regressions | `pytest -q tests/test_campaign_bank.py tests/test_migrations.py tests/test_creative_plan.py` | 0 | **4 passed, 1 skipped** in 4.78s |
| P3 adjacent regressions | `pytest -q tests/test_graph_version_registry.py tests/test_hybrid_timeline.py tests/test_source_export.py` | 0 | **Passed** |
| P4 adjacent regressions | `pytest -q tests/test_demo_evidence.py tests/test_campaign_cuts.py tests/test_references.py tests/test_multiplatform_delivery.py` | 0 | **7 passed, 4 skipped** (docker ref media) in 21.46s |
| P5 adjacent regressions | `pytest -q tests/test_campaign_approval.py tests/test_release_reservations.py tests/test_release_policy.py tests/test_multi_account_schedules_research.py tests/test_phase_f_publishing.py` | 0 | **11 passed** in 6.11s |
| P6 adjacent regressions | `pytest -q tests/test_campaign_distribution.py tests/test_youtube.py tests/test_instagram.py tests/test_multiplatform_delivery.py tests/test_release_policy.py` | 0 | **17 passed** in 21.52s |
| Ruff lint | `.\.venv\Scripts\ruff.exe check backend tests quality` | 0 | **All checks passed (0 errors)** |
| Git whitespace check | `git diff --check` | 0 | Clean (exit 0) |
| Web build | `npm --prefix web run build` | 0 | **PASS** (`tsc --noEmit` 0 errors, Vite built in 710ms) |
| Web unit tests | `npm --prefix web run test:unit` | 0 | **12 files, 26 passed** in 7.98s |
| Web Playwright (campaign) | `npm --prefix web test -- campaign-bank.spec.ts campaign-media.spec.ts` | 0 | **2 passed** in 9.4s |

## Historical media before the one-frame correction

| Artefact | Path | SHA-256 | Verified Properties |
|---|---|---|---|
| L1 390s 16:9 master fixture | `.studio-data/p3-fixture/l1-390s-fixture.mp4` | `29F74AEDF282025FB01B5BAADAAC00AE3DDA6BDCBCC505ACE3EAA582336E789D` | 6 chapters, 30 fps, exact **11,700 decoded frames**, A/V delta <= 0.06s, H.264/AAC |
| L1 Cut 1 (scoring window) | `.studio-data/p4-cuts/l1-cut1-scoring-45s.mp4` | `D37C8B3C851B5E99B0F29698FE17098C36DA50969D703E13F476AE31DA65BB40` | 9:16 portrait (360x640), 45s from 90–135s parent window |
| L1 Cut 2 (invoice window) | `.studio-data/p4-cuts/l1-cut2-invoice-45s.mp4` | `A012F4EE1054234F514C8BD3F353EF0C3A5A66A33FA7E23F47403AFD8CD6BF71` | 9:16 portrait (360x640), 45s from 210–255s parent window |
| Assembly report & plan | `.studio-data/p3-fixture/l1-assembly-report.json`, `l1-program-plan.json` | — | Generated by `tests/test_long_program.py` |
| Cuts manifest | `.studio-data/p4-cuts/cuts-manifest.json` | — | Generated by `tests/test_campaign_cuts.py` |

## Evidence Group Crosswalk (Local vs Kept Open)

| Evidence group | Local coverage attached | Later proof kept open (`BLOCKED_EXTERNAL`) |
|---|---|---|
| AC-01–06, LG-01–07 | P1 profile/quote parity, P3 390s fixture MP4 + plan + recovery, `test_production_profiles.py`, `test_long_program.py` | Authorised provider sessions, real coding outputs, sourced discovery, genuine playback |
| AC-07, 13, 15, 16 · LG-10, 13 | P3 chapter reuse + lease fencing, P6 recovery ledger, P7 weekly outcomes & SLA | Real session recovery, actual cost reconciliation, hosted persistence |
| AC-08–11 · LG-08, 09, 14 | P5 approver/policy/thumbnail/remote-ID guard, IST timezone & reservation races, P6 idempotency | Verified organisation accounts, controlled authorised release, remote visibility and timing |
| AC-12, 14, 17, 18 · LG-11, 12 | `test_no_spend.py`, tenant isolation in P2/P4/P7, P4 evidence clearance, P6 disabled long IG, responsive UI tests | Hosted `runsc` isolation, provider permissions, real phone inspection, creative review |

## Rollback Procedure

1. Keep `STUDIO_NO_SPEND=1` and `STUDIO_ENABLE_LONG_PROGRAMS` unset to disable new long-form runs immediately without touching existing jobs.
2. Disable campaign UI exposure by omitting `/campaigns` links or returning read-only responses; retain all immutable rows in `campaigns`, `campaign_ideas`, `campaign_idea_revisions`, `evidence_spans`, `cut_sources`, `release_reservations`, and outcome tables.
3. Never downgrade a live/production database. On disposable databases only, `alembic downgrade 0022_multi_account_and_schedules` cleanly reverses `0023`–`0027`.

## Excluded Live Checks & Smallest Future Private Pilot (Requires Separate Authorization)

- **Excluded from this run:** Paid LLM/coding calls, live YouTube/Instagram OAuth, real uploads, visibility audits, real product screen recording for S25, hosted Linux `runsc` deployment, Yug's real user ID confirmation, responder/backup assignment, cadence/start date, and the registered 30-video blinded benchmark with 3 independent reviewers.
- **Proposed smallest future pilot (for separate owner approval only):** Planning ceiling **$50 USD API budget** (from `project/SANDBOX_AND_PRODUCTION_READINESS.md`, actual metered cost unavailable until authorized). Scope: 1 S1 short (supplied script), 1 S3 short (row-only), 1 L1 390s master (private draft only) + 2 cuts, and 1 disposable private YouTube upload test on an allowlisted channel. Public release remains separately gated on Yug's exact-payload approval and an assigned reply owner.
