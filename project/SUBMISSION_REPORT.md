# Autonomous Video Studio · Ultrion Tech submission

## Executive verdict — OFFLINE_COMPLETE_READY_FOR_CREDITS

24 December 2026 · working tree based on f9b8476 · Graph 3.0.0 · Alembic 0027_campaign_commands

**The local .env had STUDIO_NO_SPEND=0. It was changed to 1 and verified.** All shell runs set the lock independently. No live provider traffic, deployment, upload or credit use was authorized. Keep long execution off by default. No commit or push.

**OFFLINE_VERIFIED** for the requested local scope. All 473 currently collected Python cases have passing executions across the full run and targeted reruns. The initial full command exited 1. Build, 28 web unit tests and 28 Playwright tests passed. **READY_FOR_CREDITS** for a controlled private pilot. **BLOCKED_EXTERNAL** for live validation and launch.

Working tree at submission, excluding the prohibited historical directory, had 82 modified and 49 untracked entries including pre-existing work and grouped directories. No staged entries. Command used was `git status --porcelain -- . ':!archive'`.

The offline demonstration covers a real 390-second MP4 and two independently rendered downloads. The test provider transports, chapter visuals, tones and S25 comparison frames are synthetic. They establish timing, integrity and workflow behavior only. They do not demonstrate live authorship, real product capabilities, speech quality or campaign performance.

**Scope.** The long profile uses managed hybrid Graph 3. Web Canvas chapters use independent scene modules. Manim and Remotion use a managed source project with an ordered scene map, a locked image and isolated per-chapter execution. Two-panel reflow assumes a vertical center seam. Other table layouts require authoring or separate framing. An admin can supply the official PNG under Weekly outcomes. New campaign jobs and cuts snapshot it. Existing rendered versions stay immutable. The logo test uses one black pixel on a transparent canvas. No official artwork was available. LG-01–14, AC-01–18 and dynamic source proof remain binding.

## PDF traceability

Source checked with Poppler against [the 13-page plan](../Ultrion%20Tech%20content%20pillars%20and%20tool%20test%20plan.pdf). OFFLINE_VERIFIED refers to the named local check. READY_FOR_CREDITS marks a planned provider trial. BLOCKED_EXTERNAL needs a real account, asset, host or person.

| Page | Requirement | Evidence and status |
|---|---|---|
| 1 | 48 ideas in four pillars | OFFLINE_VERIFIED · [seed](../product/campaigns/ultrion-tech.v1.json), test_campaign_bank. Short/long counts 14/2, 10/2, 8/2, 8/2. |
| 2 | Enquiry path, call offer, S1–S2 | OFFLINE_VERIFIED · profile checks, attribution and intake in Outcomes. BLOCKED_EXTERNAL · working inbox and staffed reply rota. |
| 3 | S3–S11 | OFFLINE_VERIFIED · brief-only S3 has no fabricated script. READY_FOR_CREDITS · compare its generated script with S1. |
| 4 | S12–S19 | OFFLINE_VERIFIED · revisioned inventory and S15 save action. |
| 5 | S20–S25 | OFFLINE_VERIFIED · S25 blocks missing invoice footage and requires annotated evidence. |
| 6 | S26–S33 | OFFLINE_VERIFIED · S26–S32 blocked, S33 retains TEAM. BLOCKED_EXTERNAL · approved recordings. Only S25 has a clearance workflow. |
| 7 | S34–S40 | OFFLINE_VERIFIED · fourth pillar and related IDs checked. |
| 8 | L1–L8 | OFFLINE_VERIFIED · eight long briefs including one supplied outline. L5 and L6 cannot start without evidence. |
| 9 | S1, S2, S15 scripts | OFFLINE_VERIFIED · supplied copy and CTA exceptions preserved. READY_FOR_CREDITS · render and review. |
| 10 | S25 and S33 scripts | OFFLINE_VERIFIED · five supplied scripts total. Original and rendered S25 frames decoded side by side on desktop and stacked on mobile using test colors. BLOCKED_EXTERNAL · authentic input, extracted fields, uncertainty and human check. |
| 11 | S33 continuation and L1 outline | OFFLINE_VERIFIED · six chapters at 0, 30, 90, 210, 300, 360 and 390 seconds. Restart and narration-change fixtures, QA, project artifacts and independent child versions. READY_FOR_CREDITS · actual agent-authored project and narration. |
| 11–12 | YouTube audit and Instagram professional account | BLOCKED_EXTERNAL · verify ownership, OAuth and public visibility separately. |
| 12 | S1, S3, five private shorts and L1 | OFFLINE_VERIFIED · draft batch preparation only. READY_FOR_CREDITS · five timed private renders, source review and actual costs. |
| 12 | Two L1 cuts | OFFLINE_VERIFIED · 90–135 and 210–255 seconds, two stacked panels, opening captions, closing CTA, independent child checksums and authenticated MP4 export. |
| 12 | Release approval and brand | OFFLINE_VERIFIED · reviewer, exact bytes, metadata and target checks. Black transparent PNG guard and white plate. BLOCKED_EXTERNAL · official Ultrion Tech PNG, Yug's actual reviewer ID and phone review. |
| 12 | Both destinations, thumbnail, long Instagram block, disconnect, retry and visibility hold | OFFLINE_VERIFIED · ledger deduplication, isolated worker transports, paused Instagram preflight, thumbnail retry on existing YouTube ID and visibility mismatch. BLOCKED_EXTERNAL · verify actual accounts, destination IDs and permalinks. |
| 12 | IST schedule, edit, cancel and incident log | OFFLINE_VERIFIED · test_release_reservations, approval invalidation, slot release and local incident entry. BLOCKED_EXTERNAL · confirm dispatch wall time. |
| 13 | One-working-day SLA, Friday and 15-video review | OFFLINE_VERIFIED · calendar, attribution, enquiries, calls, messages, useful comments, visits, clicks, views and watch time with fixtures. BLOCKED_EXTERNAL · assign owner and backup, actual metrics, publication cadence and start date. |

## Evidence

The common PowerShell prefix was `$env:STUDIO_NO_SPEND='1'`. Python commands use .venv/Scripts, PostgreSQL 18 bin first on PATH and PYTHONUTF8=1. Browser screenshots use AVS_SCREENSHOT_DIR set to project/evidence/submission-ui.

| Command | Exit and observation |
|---|---|
| .\.venv\Scripts\ruff.exe check backend tests quality | 0 |
| git diff --check -- . ':!archive' | 0, line-ending warnings only |
| docker compose config --quiet | 0 |
| docker compose -f compose.yaml -f infra/compose.motion.yaml config --quiet | 0, AVS_MOTION_SOCKET_DIRECTORY=/run/avs-motion for validation |
| python project/evidence/submission_migrations.py | 0. SQLite and disposable PostgreSQL 18 each ran python -m alembic upgrade head, check, downgrade 0022_multi_account_and_schedules, upgrade head, check. All ten exits 0. |
| python -m pytest tests/test_campaign_cuts.py tests/test_campaign_browser.py tests/test_campaign_offline_journey.py tests/test_campaign_distribution.py -v -s --tb=short --basetemp=$env:TEMP\avs-proof-659a2b64-61e8-4d5d-ad56-db2c6d4ea90d | 0, 10 passed after fixing odd-height FFmpeg padding. Two Pillow warnings subsequently fixed. |
| python -m pytest tests/test_instagram.py tests/test_campaign_cuts.py::test_black_logo_guard -q --tb=short | 0, 7 passed |
| python -m pytest -q tests/test_production_profiles.py tests/test_program_recovery.py --tb=short | 0, 12 passed after adding isolated-engine checks |
| python -m pytest -q -s --tb=short tests/test_campaign_browser.py project/evidence/p8_browser_boundaries.py | 0, 2 passed. Negative login and missing-evidence checks produced 401/409. A server teardown logged zero running tasks at timeout. |
| npm --prefix web run build | 0, bundle-size advisory |
| npm --prefix web run test:unit | 0, 28 passed in 12 files |
| npm --prefix web test | 0, 28 passed. No proxy refusal, page exception or unexpected console error. The negative HTTP tests deliberately trigger 401 for session/login, 422 for invalid credentials, and two dropped discovery requests. These browser network messages are logged separately. |
| python -m pytest tests/test_youtube.py -k dual_worker -q --tb=short | 0, 2 passed, 12 deselected. Expired and disconnected cases each used one S1 job, two approved variants, real local persistence with MockTransport. Exactly one YouTube session and upload, one Instagram container and publish, one creative release. |
| python -m pytest -q -ra --tb=short tests/test_v2_dynamic.py tests/test_campaign_offline_journey.py tests/test_campaign_cuts.py tests/test_release_reservations.py tests/test_campaign_approval.py tests/test_campaign_outcomes.py tests/test_campaign_bank.py | 0, 20 passed, one concurrent reservation test skipped without a PostgreSQL DSN. See full run for that case. |
| python -m pytest -q tests/test_cp2_assets.py::test_s3_parity_multipart_immutability_and_restart --tb=short | 0, 1 passed in 49.48 s. Local MinIO image sha256:13c33b1b5166704079458ee96983f3fe22ee4dd3822ed5acd7f63a7c63286ce8 verified from cached OCI blobs. Separate runsc daemon with loopback port, stopped empty. |
| wsl -d Ubuntu --exec env STUDIO_NO_SPEND=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=backend python3 tests/test_socket_owner.py | 0, 1 passed |
| python -m pytest -p no:cacheprovider -q test_motion_guard.py::test_recovery_requires_private_directory | 0, 1 passed in non-root, network-disabled runsc Linux guest with read-only root and tmpfs |
| python -m pytest -v -ra --tb=short tests/test_cp2_guest_skills.py tests/test_development.py tests/test_cp2_runtimes.py tests/test_cp2_graph.py tests/test_motion_guard.py -k "real or guest or malicious or manim or remotion" | 1 · 22 passed, 27 deselected. Manim hard-exit polling failed when docker container ls returned 4294967295. |
| python -m pytest -v -ra --tb=short tests/test_references.py tests/test_motion_guard.py -k "references or manim or remotion" | 0 · 12 passed, 7 deselected. All four deadline and restart checks passed unchanged, plus real image, MP4, WAV and MP3 reference tests. |
| python project/evidence/p8_full_suite.py | 1 · 445 passed, 19 skipped, 1 failed and 2 setup errors in 49m17s. Disposable PostgreSQL 18. The browser, cuts and journey cases encountered odd-height padding before correction. |
| python -m pytest -v -ra --tb=short tests/test_campaign_browser.py tests/test_youtube.py tests/test_instagram.py tests/test_campaign_bank.py tests/test_campaign_approval.py tests/test_campaign_outcomes.py tests/test_demo_evidence.py | 0 · 31 passed including browser export and both expiry and disconnect recovery |
| python -m pytest -v -ra --tb=short tests/test_cp2_graph.py::test_l1_managed_worker tests/test_youtube.py tests/test_instagram.py tests/test_program_recovery.py tests/test_production_profiles.py tests/test_campaign_offline_journey.py tests/test_campaign_cuts.py tests/test_v2_dynamic.py tests/test_campaign_distribution.py | 0 · 46 passed including restart, narration revision, QA, authenticated exports and both prior setup errors |
| python -m pytest --collect-only -q | 473 collected |
| python project/evidence/submission_ledger.py --collection "$env:TEMP\avs-case-list.txt" @inputs | 0 · [case ledger](evidence/submission-tests.json) matches all 473 current IDs. |
| python project/evidence/submission_motion.py manim | 0 · [Manim receipt](evidence/submission-media/manim-motion.json) |
| python project/evidence/submission_motion.py remotion | 0 · [Remotion receipt](evidence/submission-media/remotion-motion.json) |

The ledger retains every original skip and reason, failure, setup error and subsequent result. Its six input logs in order are avs-p8-local-bh3kk3nz, avs-runsc, avs-guards, avs-transcribed, avs-supplement and avs-current (.log in TEMP). The transcribed entries record the three standalone passes for MinIO, Linux socket ownership and private-directory permissions. Two earlier unparameterized Instagram and dual-worker IDs are listed separately under superseded. Raw logs remain local. The total counts distinct current cases across runs on an evolving checkout. A single full pass on a frozen revision remains unproven.

The host checks used a private WSL Docker engine with runsc, a temporary Windows CLI bridge, local motion pins below and STUDIO_DEV_IMAGE and STUDIO_PYTHON_SANDBOX_IMAGE set to sha256:88b20423686d5b4a5638288d483023dd25cc86c7fe98f632e64e2c3a25d285fc. STUDIO_DEV_PREVIEWS, AVS_TEST_REFERENCE_CONTAINER and AVS_TEST_MOTION_GUARD were 1. The test-only Remotion license setting requires independent confirmation for business use. The private engine stopped with no containers or volumes.

Each isolated runtime rendered six silent fixture chapters totaling 390 seconds at 320×180, 12 fps and 4,680 frames. Cached replay matched the initial SHA-256 in each linked receipt. Only the receipts were retained for these two temporary visual outputs. The workflow tests separately exercise fixture narration, assembly, restart, revisions, cuts and export.

One concurrent unit run exited 1 after the four-step Create test exceeded five seconds. The same command passed all 28 on rerun with its original timeout. Earlier runs exposed a filter padding failure, a discovery recovery timeout, an EventSource fixture returning JSON, and a TypeScript test using an invalid production mode. The corrected focused and web runs above supersede these failures. The second loopback run served the favicon locally.

### Decoded media

[Files](evidence/submission-media) · The assembly report copy uses a relative output filename in place of the temporary path. H.264 30 fps, AAC 48 kHz. Used Get-FileHash (SHA-256) and ffprobe -v error -count_frames -show_entries stream=codec_name,width,height,r_frame_rate,nb_read_frames,sample_rate,duration -of csv FILE. All probes returned media data. Extracted frames with ffmpeg -v error -ss TIME -i FILE -frames:v 1 PNG.

| File | Decoded video and audio | SHA-256 |
|---|---|---|
| [L1](evidence/submission-media/l1-390s-fixture.mp4) | 640×360, 11,700 frames, 390.000 s, audio 390.021333 s | aee16f588b2e5b105098ba51600b124466e1fc9433eca264c3b23c0384efb8a9 |
| [Scoring](evidence/submission-media/l1-cut1-scoring-45s.mp4) | 360×640, 1,350 frames, both 45.000 s | 14cb751c5a3a6c6d90b31a11e15e76c9d4abd3bf3c6c34ee4800170b2920254c |
| [Invoice](evidence/submission-media/l1-cut2-invoice-45s.mp4) | 360×640, 1,350 frames, both 45.000 s | 86b8ff495f52686857442ed765ea75558526d3fff75d8778987948e407c9ab17 |

Inspected [scoring at 1 s](evidence/submission-media/l1-cut1-scoring-45s-1.png), [43 s](evidence/submission-media/l1-cut1-scoring-45s-43.png), [invoice at 1 s](evidence/submission-media/l1-cut2-invoice-45s-1.png) and [43 s](evidence/submission-media/l1-cut2-invoice-45s-43.png). Both panels were visible, with separate caption and CTA areas. These files come from the cut fixture. The browser export test checks its own two stored hashes.

[UI evidence](evidence/submission-ui) contains 39 captures and uses isolated fixtures. Reviewed desktop and 390px contact sheets covering campaign, create-l1, cut-editor, outcomes, publishing, s25-blocked, s25-comparison and the desktop/mobile Production, Connections and Usage captures. Example amounts and statuses in screenshots are test data.

## Credit unlock and first pilot

1. Obtain separate written spend approval. Proposed caps are **$50 total** ($35 OpenAI, $10 Gemini, $5 Anthropic for optional cross-provider checks) or **$15 total** ($12 OpenAI, $3 Gemini for an S1-first comparison). These are planning allocations. Actual minimum credits cannot be established without selected models, current rates, account limits and quotes. Requote before every step. No guaranteed render count.
2. Keep the lock at 1 during configuration. Configure STUDIO_PROVIDER_WORKSPACE, OPENAI_API_KEY and GEMINI_API_KEY in the backend secret store. Add ANTHROPIC_API_KEY and managed agent identifiers only for an approved Claude run. Set STUDIO_STRICT_PRICING=1, validate rate inputs and keep voice distribution disabled without rights. Use PUBLIC_BASE_URL with HTTPS, STUDIO_LOCAL_HTTP=0 and a persistent STUDIO_ENCRYPTION_KEY.
3. Set GOOGLE_OAUTH_CLIENT_ID, GOOGLE_OAUTH_CLIENT_SECRET and GOOGLE_OAUTH_REDIRECT_URI to the registered origin plus /api/v1/publish-accounts/youtube/callback. Set INSTAGRAM_APP_ID, INSTAGRAM_APP_SECRET and INSTAGRAM_REDIRECT_URI with /api/v1/publish-accounts/instagram/callback. Confirm the exact business channels. PATCH /api/v1/campaigns/{campaign_id}/policy with approver_user_id set to Yug's verified workspace reviewer UUID, allowed_account_ids, reply_owner_user_id and reply_backup_user_id. No reviewer environment variable exists.
4. Verify runsc, isolated sockets and local immutable images. The offline checks used these pins. Verify matching bytes before use.

       STUDIO_MANIM_IMAGE=sha256:47849f21239969e11c963a5a0a66b2e9785719595755f90b5a9329b086860b2b
       STUDIO_REMOTION_IMAGE=sha256:b6fc49f595aa9fca72282ac854e83162e23a67736764710e39ee9649e94c4717

   Confirm Remotion eligibility before setting STUDIO_REMOTION_LICENSE_DETERMINATION=free_tier_eligible. Keep STUDIO_ENABLE_LONG_PROGRAMS=0 until chapter execution, QA and export have passed on the intended host.
5. Only in the authorized window, set STUDIO_NO_SPEND=0 and recreate API and workers after verifying no queued releases or autopilot rules. Keep publishing off. Generate S1 privately, inspect executable source, project, MP4, rights, narration, captions and actual usage. For the smaller pilot quote S3 next and compare its row-only result. For the expanded trial enable STUDIO_ENABLE_LONG_PROGRAMS=1 on API and worker only after the host gate, run L1, inspect all six chapter joins, then render and independently review both cuts.
6. With separate upload permission and exact-hash approval, test a disposable private YouTube upload. Verify remote ID, observed privacy and thumbnail. A public audit test requires fresh authorization and approval for the new visibility. Never publish an Instagram test under private assumptions.
7. Stop on an unpriced call, exceeded cap, unverifiable source or rights, bad timing, missing footage, channel mismatch, stale approval, ambiguous receipt or visibility mismatch. Preserve receipts, reconcile existing IDs, restore STUDIO_NO_SPEND=1 and STUDIO_ENABLE_LONG_PROGRAMS=0 and verify both processes. Public release remains gated on Yug, a phone review and a staffed response rota.
