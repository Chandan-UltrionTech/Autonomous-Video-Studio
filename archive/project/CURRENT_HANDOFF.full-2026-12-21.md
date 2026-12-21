## 2026-12-21 · Both motion safeguards implemented and verified locally. Hosted checks pending

AC-12/13, LG-10/11. Updated project/SANDBOX_AND_PRODUCTION_READINESS.md Sections 6–7 and operations/RUNBOOK.md. No database migration for these safeguards. Keep broker leases private and persistent per engine. STUDIO_NO_SPEND=1 and AVS_TEST_MOTION_GUARD=1 with reviewed local images on private WSL runsc. python -u -m pytest -v -ra --tb=short tests/test_motion_guard.py tests/test_cp2_runtimes.py tests/test_scene_motion.py tests/test_render_service.py tests/test_workspace_process_recovery.py tests/test_no_spend.py passed 51, skipped Unix directory permissions on Windows. Native Linux python3 .studio-data/guard/linux.py verified permission refusal, live locks, abandoned recovery and wrong-label protection for both images. Separate 10-case guard run passed. Four independent deadline trials exited at 12.09–12.21s. python .studio-data/closure18/guard_wsl.py guard1 passed both graph cases, 10 deselected, in 300.08s. Ruff and git diff --check passed. Evidence .studio-data/guard/sandbox-verification.zip. No remaining test containers or active motion leases. No merge, hosting, live provider calls or publication. Actual host and cloud-authored job verification remain open.

## 2026-12-21 · Motion deadline survived hard supervisor exits for both engines

AC-12/13 and LG-10/11. Motion attempt leases and a guest PID 1 timeout now guard Manim and Remotion. STUDIO_NO_SPEND=1, AVS_TEST_MOTION_GUARD=1, reviewed local images, private WSL gVisor. python -u -m pytest -v --tb=short tests/test_motion_guard.py passed both test_deadline_survives_hard_exit cases in .studio-data/guard/real.log. A Windows test harness import conflict was resolved before running the cases. Concurrent cleanup and workflow checks in progress. No production deployment, credentials or paid calls.

## 2026-12-21 · Final offline audit reconciled 407 Python cases across environments

See project/FINAL_OFFLINE_AUDIT.md and .studio-data/final-audit/coverage.json for AC-01–18 and LG-01–14. Base c7d7263 plus existing uncommitted work. No merge or deployment. Long run 384 passed, 18 skipped, 1 local rehearsal failure. All skips, the fixed failure and four added cases have passing supplemental results. Fresh 21 December repeat passed 47 in 49.46s (confirm.log). Web build, 24 unit and 22 Playwright tests, Ruff, git diff --check and both Compose validations passed. No paid requests or approval to publish. Live authoring, autonomous repair quality, authenticated cleanup, independent reviewers, licensing, hosted operation and approved publication remain external gates. Retain the no-spend lock until authorized. Apply Alembic 0021_upload_cleanup on deployment.

## 2026-12-20 · Verified bounded repair decisions and the rebuilt client

Graph 3 defaults now skip findings below confidence 0.5 and require full A/V review, a serious finding and confidence 0.8 for full restructuring guidance. These are uncalibrated defaults. A higher score cannot promote an overlapping unresolved targeted serious finding. Archive snapshots include selection reasons and targeted criteria. python -m pytest -v --tb=short tests/test_cp2_evaluation.py tests/test_cp2_graph.py::test_cp2_graph_end_to_end[worse_repair] tests/test_cp2_graph.py::test_cp2_graph_end_to_end[native] passed 26 (selector.log). Fresh collection now 407. Client build, strengthened local rehearsal, 24 unit and 22 Playwright checks passed in rebuild, rehearsal-final, last-test-unit and last-test logs. Full run reconciliation pending.

## 2026-12-20 · Recovered synchronized browser exports after cancellation

Full-suite local rehearsal export failed. Three original retries reproduced the WebM failure under concurrent rendering. Decoder recovery alone still left two exports outside the existing 400 ms end-time tolerance. Priming a silent audio source and waiting for the actual Web Audio clock before recording passed three consecutive python -m pytest -q --tb=short tests/test_local_rehearsal_browser.py runs (warm1–3.log). FFprobe observed first audio PTS 40, 31 and 34 ms. Added a start PTS assertion for both streams. Recheck pending. Pinned runsc audit20.log passed both real graphs with scene hash assertions in 397.55s. replay.log shows both project ZIPs reused all cuts and fully decoded. Linux dev.log passed 25 covering guest containment, development, runtime adapters and real offline renderers. No live cloud testing.

## 2026-12-20 · Scoped speech regeneration and renderer crash recovery

Graph 3 checkpoints separate paid speech targets from all scene targets. Linux broker entry points use studio.socket_owner to guard against stale sockets, live duplicates and unrelated files. wsl -d Ubuntu --exec env PYTHONPATH=backend PYTHONDONTWRITEBYTECODE=1 python3 tests/test_socket_owner.py passed a real hard-exit and restart (socket.log). Initial WSL import needed Pillow, resolved by placing the dependency-free helper at studio package level. extra.log passed 19 with real local MinIO, isolated timed media uploads, repair targeting and voice tests. pg2.log had one connection failure on first database startup. Waiting for pg_isready on TCP before both PostgreSQL phase A and G tests passed 2 in pg3.log. docker compose config -q and docker compose -f compose.yaml -f infra/compose.motion.yaml config -q passed with AVS_MOTION_SOCKET_DIRECTORY=/run/avs-motion for the overlay. No hosted deployment. Fresh collection has 406 cases including three added after the full run began. Supplemental runs must cover these and environment skips.

## 2026-12-20 · Validated retained output bindings and paired review protocol

Evidence 1.1 adds version-scoped run, session, turn and checkpoint records and scene hashes. Candidate restoration checks replay ZIP, captions, QA, thumbnail and render manifest against review-time hashes. A tamper test rejected a modified replay ZIP. Benchmark verification decodes both streams, checks profile and source, rechecks the private register and computes the preregistered majority per pair. No real votes. .studio-data/final-audit/changed.log passed 4 with python -m pytest -v --tb=short tests/test_matched_benchmark.py tests/test_cp2_graph.py::test_cp2_graph_end_to_end[worse_repair] tests/test_cp2_graph.py::test_cp2_graph_end_to_end[native]. pg.log passed 32 on the targeted database, concurrency, cleanup, motion, worse_repair and WebGL run. Docker Desktop needed a restart after WSL startup timed out. Web npm run build, npm run test:unit and npm run test passed (24 unit and 22 browser cases). Full SQLite run continues.

## 2026-12-20 · Final acceptance audit baseline

Review started from c7d7263 plus 195 pre-existing workspace changes. Preserve all work. Original campaign sections 1–12, LG-01 through LG-14 and AC-01 through AC-18 apply. Audit found retained candidate validation covered MP4 and agent source but omitted the replay ZIP and review report. Evidence lacked turn and checkpoint lineage. Offline benchmark accepted arbitrary bytes if their hashes matched. STUDIO_NO_SPEND=1. Web build passed with existing chunk warning and Vitest passed 24. Full regression and browser verification in progress.

## 2026-12-20 · Both scene repair graphs and saved archives verified under runsc

The isolated rerun supersedes the discovery timeout in scn2. STUDIO_NO_SPEND=1, PYTHONPATH=backend;tests. From .studio-data/closure18 scripts, python wsl_pinned.py scn3 ran both managed motion graph cases (2 passed, 10 deselected in 322.67s). python standalone-scenes.py standalone ran the two standalone image checks skipped in last.log (2 passed, 9 deselected in 18.12s). python extract-scenes.py scn3 verified all four MP4 digests and full decodes. python replay-scenes.py scn3 verified two cache hits per selected project and full decode. Sample sheets inspected. .studio-data/scene-cleanup/verification.zip passed CRC and byte comparison for all 23 entries. The agents, critics and provider endpoints were test fixtures. Production credentials, independent human evaluation, hosted deployment and approved publication remain unverified. No remote submission, merge or production migration performed.

## 2026-12-20 · Crash recovery and integrated offline regression passed

In STUDIO_NO_SPEND=1 the SQLite and disposable PostgreSQL 18 suite passed 128 with 2 standalone runtime skips (139.67s, .studio-data/scene-cleanup/last.log). It ran python -m pytest -v -ra --tb=short tests/test_upload_cleanup.py tests/test_scene_motion.py tests/test_cp2_workspace_service.py tests/test_migrations.py tests/test_phase_h_i_j_ops.py tests/test_concurrency_and_finance.py tests/test_providers.py tests/test_multiplatform_delivery.py tests/test_hybrid_timeline.py tests/test_phase_b_coding_lifecycle.py tests/test_cp2_workspace_managed.py tests/test_cp2_evaluation.py tests/test_workspace_process_recovery.py tests/test_cp2_graph.py::test_cp2_graph_end_to_end[native] tests/test_cp2_runtimes.py tests/test_licensed_coding_assets.py tests/test_no_spend.py. After adding paginated OpenAI and Claude discovery cases, python -m pytest -q --tb=short tests/test_upload_cleanup.py passed 10 in 10.91s (recovery.log). HTTP was simulated. Manim project replay reused both clips and passed full decode (first.log). See operations/RUNBOOK.md for migration, worker and retention instructions. Live provider verification remains outstanding.

## 2026-12-20 · Fenced managed upload adoption and tested database upgrades

A worker crash before workspace receipts commit now leaves provisional tickets eligible for recovery after lease expiry. Committed tickets stay protected. See backend/studio/upload_cleanup.py and tests/test_upload_cleanup.py. No-spend suite target.log passed 115 with 3 skips before this refinement. Disposable PostgreSQL 18 and SQLite migration, restore, concurrency, scene and cleanup checks passed 26 in pg.log. The second isolated graph trial scn2 stopped at Remotion runtime discovery. Increased Docker runtime discovery timeout from five to fifteen seconds without bypassing runsc. Repeat verification in progress. Local only, no provider calls, deployment, or publication.

## 2026-12-20 · Independent scene repair and crash cleanup verified locally

AC-05, AC-08, AC-12, AC-13 and LG-05, LG-10, LG-11. Windows Python 3.12 with STUDIO_NO_SPEND=1 and private WSL Ubuntu runsc. PYTHONPATH=backend;tests python .studio-data/closure18/wsl_pinned.py scn1 exited 0 with two passes in 314.60s (10 deselected). See .studio-data/scene-cleanup/scn1.log. Scripted agent repairs changed the first scene while both engines retained the second segment hash. Independent manifests permit visual reuse across preview and final revisions at matching settings. Old root-entry archives retain whole-project rendering. No cloud creative claim.

Alembic 0021_upload_cleanup adds the cleanup journal. Apply migrations before deploying the new worker. python -m pytest -q -ra --tb=short tests/test_upload_cleanup.py passed 5 in 9.07s (crash.log). Two real process exits used controlled HTTP. focus.log 62 passed and 3 skipped including PostgreSQL and standalone image checks. Provider retention and actual authenticated list/delete remain live gates. No provider calls or publication.

## 2026-12-18 · Zero-spend integration verified. Live and independent acceptance pending.

Final update 18 December 2026, 10:04 IST. Windows Python 3.12, STUDIO_NO_SPEND=1, reviewed WebGL vendor files, .venv/Scripts/python -u -m pytest -v -ra --tb=short. Disposable PostgreSQL 18 via STUDIO_TEST_POSTGRES_DSN exited 0 with 372 passed and 13 skips in 1458.55s (closed-pg.log). SQLite exited 0 with 364 passed and 18 skips in 1372.65s (verified-sq.log). SQLite preceded three new nested timeout cases. The changed module passed 33 separately on both databases (wrapper-sq.log and wrapper.log). Earlier intermittent failures are documented below. The browser failure did not reproduce on staggered runs. Its root cause remains uncertain. Default skips require separate motion, guest, reference and MinIO environments plus five PostgreSQL cases on SQLite. Full suite totals overlap.

Web build, 24 unit tests and 22 Playwright checks passed with the existing chunk warning. Both Compose configurations passed. Temporary database stopped, isolated WSL daemon stopped and Docker Desktop restored to stopped. No migration or compress.py change. No paid request, external deployment or publication. The new .studio-data/closure18/AVS-required-engine-evidence.zip has verified checksums and SHA256 71269486a057f9f2a5113f7f9004b45236333ac630c1e8ae5bd76810f5ef520c. Follow operations/PRODUCT_GUIDE.md for required renderers, version-bound evidence and independent ballots. All 30 actual comparison slots are pending.

Use this result for local engineering review. Simulated cloud source and critic results cannot establish live compatibility or creative quality. Manim and Remotion rerender full compositions. Abrupt termination can leave unconfirmed provider uploads. For acceptance use one explicitly funded managed hybrid job, obtain and reconcile the real receipts, complete the remaining live cases and arrange blinded human review. Hosted infrastructure, rights checks and an exact-version test publication still require independent authorization. See product/ACCEPTANCE.md for the binding AC and LG matrix.

## 2026-12-18 · Gateway deadline classification extended through outer session teardown.

The initial two concurrent full suites each reported one local timing browser failure (finish-pg.log 368 passed, 13 skipped and finish-sq.log 363 passed, 18 skipped). Original failure diagnostics omitted the start of the assertion. Preserved all checks, improved failure text and repeated the real test individually, in pairs and in triplicate with six passes. Both staggered reruns passed the browser test. verified-pg.log reported one inconsistent gateway timeout classification, 368 passed and 13 skipped. Adjusted the exception classifier to handle nested timeout groups at the outer call boundary and preserve ordinary connection failures. The exact exception chain in the intermittent case was not captured. PostgreSQL 18 python -m pytest -v -ra tests/test_cp2_tools.py --tb=short exited 0 with 33 passed in wrapper.log, including 3 new deterministic cases. Full PostgreSQL repeat in progress.

## 2026-12-18 · Required runtime and separate critic audio verified locally. Full reruns underway.

Graph 3 accepts execution.required_runtime with managed hybrid and scene compatibility checks, a queued worker preflight and restricted technical consultation. Automatic selection remains the default. See contracts/VIDEO_PROJECT_ARTIFACT_CONTRACT.md. Draft runtime and concept controls persist, paid review remains opt-in. Evidence downloads now include a scoped execution snapshot. The new native graph fixture detected a missing separate audio stream. Extracting 48 kHz stereo PCM from the exact assembled MP4 fixed the issue. Simulated HTTP exercised video windows, audio, receipt and cleanup end to end. No vendor session or human ratings.

Evidence under .studio-data/closure18 with STUDIO_NO_SPEND=1. npm run build, test:unit and test in web exited 0 (chunk warning, 24 unit, 22 browser). pinned.log 56 passed and 5 environment skips. snapshot.log 22 passed across real local workflow, WebGL receipt, release, publication, spending locks and recovery. native-flow.log failed missing standalone audio. python -m pytest -q -ra --tb=short tests/test_cp2_graph.py -k native then exited 0 (1 passed, 11 deselected) in native-flow2.log. Initial pinrun.log failed before pytest because the Docker Desktop WSL CLI symlink was unavailable. PYTHONPATH=backend;tests python .studio-data/closure18/wsl_pinned.py pinrun2 used the private Linux CLI and passed 2 with 9 deselected in 262.90s. extract-pin.py pinrun2 required a fresh pin-proof directory, then verified the version hashes and full decode of both candidate pairs. Private daemon stopped.

## 2026-12-18 · Critic upload cleanup verified against controlled HTTP.

After receiving validated file IDs, the evaluator attempts deletion on success and failure. Unconfirmed handles are recorded on a normally completed dispatch and successful assessments disclose cleanup failure. A crash before recording the handle can still leave an upload pending provider expiry. No provider calls. .venv/Scripts/python -m pytest -q -ra --tb=short tests/test_cp2_evaluation.py exited 0 with 23 passed. See .studio-data/closure18/lifetime.log and https://ai.google.dev/api/files.

## 2026-12-18 · Offline blind review form verified with synthetic pairs only.

quality/matched_benchmark.py blind now writes public/index.html with only randomized IDs and the existing rubric. Completed ballots can include a veto flag. Per-pair variance and vetoes appear in score output. .venv/Scripts/python -m pytest -q tests/test_matched_benchmark.py --tb=short exited 0 with 1 passed. From web with NODE_PATH set to node_modules, node ../.studio-data/closure18/ballot.cjs exited 0. Edge loaded both media files at 375px, blocked incomplete submission and exported synthetic votes with zero scores and separate critical flags. Temporary test data removed. All 30 real slots remain pending.

## 2026-12-18 · Version evidence export verified through revision and tampering.

GET /api/v1/videos/{job}/versions/{version}/evidence and Final Review now deliver a hash-checked ZIP with a whole-job ledger snapshot. The versioned contract is in contracts/VIDEO_PROJECT_ARTIFACT_CONTRACT.md. STUDIO_NO_SPEND=1 .venv/Scripts/python -m pytest -q -ra --tb=short tests/test_e2e_workflow.py tests/test_release_policy.py passed 4, exit 0. See .studio-data/closure18/evidence2.log. Web npm run build, test:unit and test exited 0 with a chunk warning, 24 unit and 22 browser passes. See evidence-web.txt and evidence-test.log.

## 2026-12-18 · Workspace exposure counts critic forecasts until reconciliation.

The job ledger already settled the forecast. Including the same event in daily exposure keeps the total constant during dispatch. Uncertain holds survive midnight. A later invoice replaces the forecast idempotently. STUDIO_NO_SPEND=1 .venv/Scripts/python -m pytest -q --tb=short tests/test_cp2_evaluation.py tests/test_concurrency_and_finance.py exited 0 with 24 passed, one PostgreSQL skip. Evidence in .studio-data/closure18/caps.log.

## 2026-12-18 · LOCAL_VERIFIED rendering and MOCK_VERIFIED agents. External gates open.

**Reproduction and scope.** Baseline main c7d7263b96a3fc3b438e7b586a9660706bf31a3e with 173 prior status entries in .studio-data/closure18/baseline.txt. Preserve that work. Inspect the evidence ZIP there. Operations are in operations/RUNBOOK.md. The full-timeline source archive can be replayed with pinned dependencies. Each patch still rerenders the composition. All provider results below are simulated.

| Component | Current evidence | Outstanding proof |
|---|---|---|
| OpenAI Agents and Claude Managed Agents | Staged inputs, operation recovery and file contracts in test_cp2_workspace_managed and test_workspace_process_recovery | Entitlement, real session IDs, events, source authorship and final usage on each service |
| Gemini native AV | Explicit Create opt-in, quote, reserved evaluation, digest recovery and limited fallback. Tests use controlled responses | Live audiovisual assessment, genuinely improved cut and reconciliation |
| Manim 0.19.0 and Remotion 4.0.550 | Portrait and landscape graph fixtures with full decode, two previews and two candidates per engine, separate offline replay and Unix socket renders | Cloud-authored content, deployment rights, hosted runsc and sustained load |
| Web Canvas and Three.js/GSAP | Graph and dependency checks in stable18.log | Live authored original 3D and character productions |
| YouTube and Instagram | Local authorization, per-target failures and recovery cases | Current official API and account checks, individually approved exact artifact and platform receipt |

**Next external decisions.** Authorize one provider and model, secure connection, campaign ceiling and per-job ceiling. Start with one short Manim job, one concurrent job and at most one repair. Use the current conservative AVS quote for the selected models and duration including research, coding, narration and optional critic before releasing any funds. A dollar estimate without those inputs would be unsupported. Reserve for late usage before expansion. Verify the remaining live experiment cases and retain real session receipts. Supply matched rights-cleared material and independent reviewers for all 30 pending slots. Separately select a hosting target, confirm license eligibility, and authorize deployment. After hosted restore, isolation and monitoring checks, approve a specific hash, destination, metadata and visibility for each test post. No automatic posting.

The 18 December campaign supersedes the earlier progress entries. PostgreSQL 18 finished with 362 passed, 13 skipped. SQLite finished with 355 passed, 18 skipped before the final two regressions were added. Both exited 0. Browser 22 and unit 24 passed. The worker and private WSL test daemon were stopped and Docker Desktop restored to stopped after confirming no active containers. No deployment, live calls, publishing or spend. See product/ACCEPTANCE.md for AC-01 through AC-18 and LG-01 through LG-14. Detailed evidence follows in project/VERIFICATION.md. The original working tree was retained. No new migration, source deletion or compress.py change.

## 2026-12-18 · PostgreSQL 18 focused rerun passed after timeout fix. SQLite pending.

Full PostgreSQL 18 run pg18.log exited 1 with 354 passed, 13 skipped and one gateway timeout misclassification. Test passed in isolation (tools18.log) and in cov18.log (79 passed, 4 motion skips). A guard now checks the asyncio deadline during transport teardown and recognizes nested HTTP timeouts. tests/test_cp2_tools.py covers wrapped deadlines and ordinary offline errors. PostgreSQL 18 deadline.log exited 0 with 63 passed, 2 missing standalone image pins, including tests/test_cp2_tools.py, tests/test_cp2_evaluation.py, tests/test_cp2_runtimes.py and tests/test_concurrency_and_finance.py. Full suite preceded this fix. coverage.log earlier recorded a failing partial finding test, corrected by checking required fields at the provider response boundary. duration.log and cov18.log cover the correction.

See .studio-data/closure18/AVS-local-render-evidence.zip for both source/manifest pairs per engine, hashes and QA. Verified ZIP CRC, four media digests, four manifest digests and all generated source hashes. Candidate source_hash refers to the manifest. The artifact archive has its own SHA256SUMS entry.

## 2026-12-18 · Internally testable with fixtures. Live acceptance blocked.

2026-12-18 Windows / Python 3.12 and Ubuntu WSL private runsc. See product/ACCEPTANCE.md for AC and LG evidence. The complete stream check now uses measured FFprobe duration, requires decoded audio and video, and skips the native request if coverage is uncertain. python -m pytest -q -ra --tb=short tests/test_cp2_evaluation.py exited 0 with 18 passed. native-duration.log shows 6.0s for each actual cut. Source credentials and raw critic receipts stay outside coding settings.

Broker restart probe was initially unavailable (socket2.exit 1). After startup socket3.exit 0 for socket_test.py. ffprobe -count_frames found 72 frames each and ffmpeg -v error -xerror -i FILE -f null - exited 0 twice. During interrupt.py SIGTERM stopped the recorded container, client exited 1 with RENDER_FAILED as expected. Empty private engine verified and stopped. Both Compose config checks, Ruff and git diff --check exited 0. Full database results pending.

## 2026-12-18 · Local runsc graph verified with simulated providers. Full suites in progress.

Private Ubuntu WSL gVisor ran Graph 3 with controlled source and critic responses. Two engine cases passed in 383.26s (wsl2.log). Both chose the original six-second cut over a scripted worse patch. See .studio-data/closure18/{manim,remotion}/evidence.json, samples.jpg and both MP4s. Samples show basic circle animation and small equation text on Manim. No creative pass. The Unix service is a separate rendering test. See operations/RUNBOOK.md.

Graph 3 supports explicit Gemini audiovisual review with quoted per-cut budget, pending ledger entry and digest-bound recovery. Critic receipts are withheld from agent settings. No native request was sent. dispatch.log 40 passed, 1 database skip. final-web.txt exit 0 for npm run build (chunk warning), test:unit (24) and test (22). PostgreSQL 16 restore failed with newer dump syntax. PostgreSQL 18 restore, migrations and finance passed 11 in restore.log. Full PostgreSQL 18 reported a gateway failure, isolated tools18.log passed 29. Zero spending, no publishing.

## CP2 final remediation handoff (2026-12-16)

2026-12-17 | Added an audited 15-minute admin control in the no-spend banner. Single-workspace loopback installations only. Explicit operator locks win. Local Compose now defaults to local-ui, protected until confirmation. No change to the actual workspace or .env. Backend and real browser 15 passed in 20.06s, Vitest 24, Playwright 22. Build passed with size warning. Ruff, Compose and whitespace clean. See operations/PRODUCT_GUIDE.md. Updated build must be running on API, worker and web.

2026-12-17 | Final focused checks passed with no skips. Docker Desktop 38 in 125.45s. Ubuntu WSL gVisor repeat 14 in 71.48s. Inspected both 24-frame H.264 renders. Ruff and whitespace clean. Temporary Linux engine stopped and Desktop returned to stopped state. See project/CP2_RUNTIME_VERIFICATION_2026-12-17.md for commands, caches and limitations. AVS-runtime-verification.zip verified. No spend, deployment, production engine change or publication.

2026-12-17 | Ubuntu WSL2 private Docker 29.1.3 daemon registered gVisor release-20261214.0. AVS development image root layers matched Desktop. STUDIO_DEV_PREVIEWS=1 default runsc, no runc exception. tests/test_development.py and tests/test_cp2_guest_skills.py passed 14 in 74.42s including real preview and isolation. Reusable check in infra/development/verify-runsc.sh. Remotion probe now requires a pinned image and decoded moving fixture. No hosted change.

2026-12-17 | Docker Desktop started for local checks. 31 passed, 2 skipped and one MinIO setup error in docker-local.log. Corrected fixture ordering and disabled pulls for MinIO. S3 parity rerun passed in 9.24s. Manim and reference inspections passed. Guest tests used trusted runc only. Individual Remotion eligibility confirmed by owner. First offline Orbit render produced MP4. gVisor checks pending.

2026-12-17 | Local timing player and WebM preview verified with real Windows speech, short muted clip, mobile seek, cancellation, re-export, ratio invalidation, VP8/Opus packet timing and full decode. No jobs or reservations. Web build passed with size warning, 24 unit and 21 browser tests passed. Focused pytest 12 passed. See project/CP2_LOCAL_BUILD_2026-12-17.md and .studio-data/zero-budget-1217/export-*.log. Production gates remain open.

2026-12-17 | Final unchanged application tree 07:35 IST. PostgreSQL enabled 342 passed, 10 skipped in 1573.87s. SQLite 337 passed, 15 skipped in 1546.90s. No failures. Web build passed with chunk warning, Vitest 24 and Playwright 21 passed. Ruff, Git diff whitespace and both Alembic checks clean. Restored 4 objects and decoded a restored MP4. See project/VERIFICATION.md and .studio-data/zero-budget-1217/stable-{pg,sq}.log. Docker stopped. Skips cover container toolchains, reference media, guest isolation, MinIO, Manim and SQLite-only exclusions. No paid action or deployment.

2026-12-17 | Disposable graph 3 worker killed at final assembly. Existing lease blocked an early claim, then expiry allowed recovery. One controlled managed session, two turns, one selected candidate and one final version. tests/test_cp2_graph.py -k kill passed 1 in 26.83s. Archived 45s Lake Magadi hash rechecked and 24.7084s of near-static intervals reproduced. Revised dense review windows now include longest hold and payoff. Offline measurement, evaluator and benchmark tests passed 17. First full pg.log 328 passed and 10 skipped, sq.log 323 passed and 15 skipped. Repeating both after late additions.

2026-12-17 | Graph 3 now retains runtime probe evidence, restricts planning to integrated formats, mounts digest-verified Three.js and GSAP files, checks the returned engine and validates package dependencies and browser receipts. tests/test_cp2_graph.py -k webgl passed 1 in 25.54s. Inspected .studio-data/zero-budget-1217/webgl/frames.png and checked all three browser script hashes. The mechanism is a trusted fixture. Standalone Manim and Remotion remain outside this managed format.

2026-12-17 | Real browser test found 429 caused by simultaneous voice enumeration. Added bounded wait and duplicate-request guard. Retest with built UI, real local SAPI, SQLite and Playwright passed playback and WAV/SRT downloads, zero jobs/reservations. ui3.log 20 passed including 2 process kills. Readiness and Home now reflect no-spend and pause authorization and preflight. Offline benchmark plan under .studio-data/zero-budget-1217/benchmark has 30 pending slots and no ballots. Added matched asset pins, attempts, spread, preferences and cost disclosure. No actual ratings.

2026-12-17 | No-spend Create now offers a temporary English rehearsal using system speech and a measured WAV and SRT export. API /api/v1/voices/local-rehearsal, private no-store. Before tail trimming 20 targeted pytest checks passed, build, 24 Vitest and 21 Playwright passed. .studio-data/zero-budget-1217/prove_voice.py remixed the six-second compound fixture with local narration, synthesized chimes and caption track. First take 6.283s exceeded 6s. Trimmed near-zero tails, final take 5.212s. Identical visual frame hashes and full decode verified. Audio QA peak -1.5 dBTP, no warnings. No human listening or provider quality claim.

2026-12-17 | Decoded-media regression tests now cover a black opening, silent speech, repeated motion, intentional loop and hold, clipping and isolated WAV onset drift. .venv/Scripts/python -m pytest -q -ra --tb=short tests/test_local_measurements.py tests/test_cp2_evaluation.py tests/test_cp2_audio_timeline.py passed 17. Exact 4 fps thumbnail matches only, ambiguous effects left unassigned. Measured the compound AAC at 440 Hz then confirmed silence after the stem. tests/test_workspace_process_recovery.py passed 2 with real process kills after controlled submit and during collection. SQLite recovered one turn and one checkpoint per case. Hosted failover unverified.

2026-12-17 | Graph 3 test .venv/Scripts/python -m pytest -q tests/test_cp2_graph.py -k compound passed 1 in 46.51s. The controlled coding fixture reads mounted geometry and rig and mixes the dependent 480 KB WAV (240000 samples). Reviewed six frames from .studio-data/zero-budget-1217/compound/video.mp4 and verified H.264/AAC, 720x1280, 6s. Test signal only. Web build passed, Vitest 24 and Playwright 21 passed including no-spend banner. Live use remains unverified.

2026-12-17 | No-spend is now the default. Only literal STUDIO_NO_SPEND=0 enables external clients in a process. Keep this unset or at 1. Restart updated services before relying on it. Holds provider queues, publisher, autopilot and external HTTP, S3 and realtime speech. Existing in-flight or older processes are outside this gate. Local provider fixtures use test-only overrides and a Python socket trap. .venv/Scripts/python -m pytest -q tests/test_no_spend.py --tb=short passed 10. Docker stopped, no paid services requested.

**Owner direction, 16 December 2026.** Current budget is USD 0. Continue local product development and isolated tests. The previous paid probe proposal is withdrawn. Do not request funding or run paid services unless the owner reopens the subject and explicitly authorizes a scope. This is a work instruction, not a runtime spending control. See the [detailed engineering report](CP2_BUILD_REPORT_2026-12-16.md).

2026-12-16 09:55 IST local verification. PostgreSQL enabled 319 passed, 6 skipped in 1630.21s. SQLite 314 passed, 11 skipped in 1549.05s. Both full runs started before final binding, receipt and schema edits. Latest focused set 69 passed in 175.46s. Ruff, Node syntax, web build (chunk warning), Vitest 24 and Playwright 20 passed. Alembic checks clean on both, coordinated restore verified. Commands in project/VERIFICATION.md and logs under .studio-data/cp2-final/{final-pg,final-sqlite,latest}.log. Trusted runc fixtures only. Gate E awaits funding, authorization and isolation. No deployment, publication or human ballots.

W03/W06 2026-12-16. MCP requires local schema references on discovery and before validation. Gateway suite passed 29. Autonomous compound render passed in 21.74s. The browser read the SVG, the rig and dependent 480 KB WAV remained staged with no consumption credit. Rebuilt web client successfully. These are fixture results.

W02/W03/W06 follow-up 2026-12-16. Job execution pins approved MCP definitions and library versions. Production checks dependency rights and quarantine. Trusted browser response hashes and verified mixer hashes now supersede mixer-only evidence. Attachment alone does not count. Local pins.log 52 passed, render-reads.log 1 passed, 5 deselected, final-faults.log 3 passed. Live consumption remains unverified.

The graph 3 HTTP fixture produced a real 720×1280, 6 s H.264/AAC movie. The image is a pulsing circle from a test project. Review it only as a pipeline check. See .studio-data/cp2-final/fixture-inspection for media, source, QA and frame samples. The ledger records fault boundaries and the remaining evidence gaps.

The local Windows user variable STUDIO_WEBGL_VENDOR_DIR points to .studio-data/avs-cp2-runtime-libraries/vendor. Restart existing worker shells to inherit it. The bundle lock and every file digest are checked at probe time. Keep trusted runc overrides test-only.

The catalog worker accepts pre-reviewed, pinned, attribution-free WAV records from STUDIO_AUDIO_CATALOG. A JSON object maps workspace IDs to lists with role (music or sfx), origin (licensed_catalog or generated_provider), name, public HTTPS url without tokens, sha256 and license. Pin the canonical record digest in execution.music_catalog_sha256 or execution.sfx_catalog_sha256. There is no paid audio generation call. MCP tools require reviewed definition digests in the trusted job policy. Credentials are read only inside the gateway from STUDIO_MCP_TOKEN_ plus the uppercase digest of [workspace_id, endpoint]. Use the secret store, never job metadata.

### Gate E deferred by owner

No funding request is outstanding. See the report for the future proof scope. Earlier references to pending approval are historical.

W02/W06/W09/W10 2026-12-16. Portable blob checkpoints and expiry budget carry-forward, catalog WAV worker, six technical fixtures and worse-repair E2E. pytest -q tests/test_cp2_assets.py tests/test_cp2_evaluation.py tests/test_cp2_workspace_service.py tests/test_cp2_workspace_managed.py --tb=short passed 26. Subsequent pytest -q tests/test_cp2_workspace_service.py tests/test_cp2_graph.py tests/test_cp2_workspace_managed.py --tb=short passed 13 including offline checkpoint replay with local turn files removed. Initial consumption test covered matching mixed stems. Live Gate E pending approval.

W08–W11 2026-12-16. Local opening layout experiment, speech measurements, mixer hash checks and onset alignment, repair routing and production panels added. pytest -q tests/test_cp2_graph.py tests/test_cp2_evaluation.py tests/test_cp2_audio_timeline.py --tb=short passed 10 before adding worse-repair regression. npm run build passed with chunk warning, npm run test:unit 24 passed, npm test 19 passed including director choice and asset rights. Alembic checks clean on avs_mig, pg_dump -Fc / pg_restore into avs_restore_e8e446ac and fresh SQLite. No hosted proof.

W03 and W09 2026-12-16. uv add --no-sync mcp==1.30.0 and uv pip install mcp==1.30.0. pytest -q tests/test_cp2_tools.py passed 27 with FastMCP ASGI. pytest -q tests/test_cp2_graph.py passed 2 with managed HTTP fixture. STUDIO_WEBGL_VENDOR_DIR=.studio-data/avs-cp2-runtime-libraries/vendor built using package_files from pinned tgz files, WebGL probe available in configured process. No live calls.

W02/W06 follow-up 2026-12-16. Managed graph 3 coding uses workspace/production.py. Fixture verifies large WAV delivery, two turns and interrupted collection replay. At that checkpoint only mixer hash evidence was available. Live unverified. Subsequent tests cover expiry. PostgreSQL enabled `.venv/Scripts/python -m pytest -q tests/test_migrations.py tests/test_cp2_workspace_service.py tests/test_licensed_coding_assets.py --tb=short` passed 11 in 36.44s.

- Schema head is `0020_cp2_foundations` (additive). Apply with `alembic upgrade head` before starting API/workers. Downgrade refuses to drop compound library versions.
- Opt into the new graph per job with `execution.graph_version="3.0.0"` (Create video > Creative Production 2.0 toggle). Historical graph versions keep their topology; new jobs default to the legacy graph.
- Graph 3.0.0 adds concept alternatives + independent critique + recorded selection (director mode interrupts for a choice), selected concept in the screenplay prompt, coding-role technical consultation with probe-backed runtime lock, candidate registration with fenced best-candidate selection, and final assembly from the retained best candidate.
- Native AV review runs only when `execution.av_evaluator = {"provider":"gemini","model":"gemini-4-hydrogen","connection_id":...,"authorized":true}`; otherwise the run records an honest partial review (`full_av_review=false`).
- Managed graph 3.0.0 jobs call workspace/production.py through video_coder.py. Legacy delivery is unchanged. CP2 uses a single managed project and can target individual scenes in repair instructions. Parallel managed scene sessions are not wired through this route.
- Environment: `STUDIO_DEV_IMAGE`, `STUDIO_MANIM_IMAGE`, `STUDIO_OBJECT_STORE` (local|s3) with `STUDIO_S3_ENDPOINT/_BUCKET/_ACCESS_KEY/_SECRET_KEY/_REGION`, `STUDIO_REMOTION_LICENSE_DETERMINATION` (keeps Remotion disabled when unset), `STUDIO_WEBGL_VENDOR_DIR`.
- Test-only: `AVS_TEST_TRUSTED_RUNC=1` + `AVS_TEST_GUEST_RUNTIME=runc` runs guest tests without gVisor and labels receipts `runc_trusted_fixture`. Never set in production.
- Disposable PostgreSQL used for verification: data dir `%TEMP%\avs-cp2-pg`, port 55471. Stop with `pg_ctl -D %TEMP%\avs-cp2-pg stop`.
- Exact user actions still needed: (1) a Linux Docker host with gVisor `runsc` registered; (2) a scoped spend authorization plus funded OpenAI Agents project and/or Claude agent+environment for the live capability probe; (3) Gemini spend authorization for live AV probes; (4) hosted infrastructure and test publishing accounts; (5) reviewers for the matched benchmark.

## QA final assembly recovery (2026-12-15)

- The saved graph for `f3c8148c-bec5-49c3-ac49-b4b8b6f415a3` resumes at `final_assembly`. The copied checkpoint replay reached review with the original MP4 using the updated code and blocked network connections.
- The local job is now `awaiting_review` on version 1. Recovery reused the checkpoint with network connections blocked and preserved the provider operation and publication counts. The fresh generation worker completed the export-only delivery. The publisher was left stopped.

## Offline speech and benchmark checkpoint (2026-12-15)

- Project References → Reference guidance → Transcribe locally generates a reviewable speech draft, estimated pace and segment gaps for normalized audio. The local English medium.en model recovered both sentences from a Windows SAPI test recording at 109 estimated words/minute. Only reviewed guidance is saved explicitly. Deployment requires Whisper, cached weights and FFmpeg on the API host. General sound classification and embedded MP4 speech are outside this WAV path.
- `npm --prefix web run build` passed. `uv run --frozen python -m pytest -q tests/test_references.py tests/test_paid_intelligence.py tests/test_phase_f_publishing.py tests/test_concurrency_and_finance.py --tb=short` passed 18, skipped four Docker and one PostgreSQL case. `pytest -q tests/test_references.py -k fixture` passed the additional tenant and MIME denial checks.
- `python quality/local_cases.py` produced eight authored local fixtures with distinct scenarios and SAPI speech. All eight decoded fully via FFmpeg. FFprobe records and hashes are in `.studio-data/local-cases/results.json`. Three samples per video were reviewed in `.studio-data/local-cases/review.png`. All narration stems fit their slots. The long examples have substantial pauses. These fixtures exercise technical output. Managed creative performance remains unmeasured.
- No paid calls or pilot actions. Docker was unavailable for a fresh status check. Manual and scheduled managed runs, billing comparison, blind review and approved OAuth publication still require external authorization or credentials.

## Creative Intelligence V2 — Follow-up handoff (2026-12-15)

- Catalog acquisition now verifies provider metadata, and Project References exposes search/import and consented audio-only metrics analysis. Reimport earlier catalog assets for new coding runs. Production Settings exposes admin rollout controls. Partial settings updates preserve saved rollout configuration.
- Previously skipped Docker and PostgreSQL tests passed with the Docker reference sandbox and a disposable PostgreSQL instance. Detailed results are in `project/VERIFICATION.md`.
- The subsequent checkpoint covers speech and fixture rendering. The older benchmark report counted report inputs and separately verified a sample render.
- Keep pilot `4575628b-bed3-4640-afa5-32eb81572387` paused. The pilot worker is exited and this follow-up made zero paid calls. Keep live manual/Autopilot, live billing and model comparison, and approved OAuth publish deferred.

## Creative Intelligence V2 — Earlier Local Release Handoff (2026-12-15)

- **Status at that checkpoint:** Five V2 workstreams had local implementation and test evidence. The follow-up above supersedes this checkpoint's closure assessment.
- **Verified Checks:** `ruff check backend tests migrations` clean; `alembic check` clean; Workstreams 1–4 suites + 30/2-PG-skip cross-cutting backend/benchmark/migration/recovery suite + 40/2-PG-skip lifecycle/security/research/timeline suite + Vitest (`10 files, 22 passed`) + `vite build` (`1.75s`) + Playwright (`13 passed`) + FFprobe/FFmpeg playback & source lineage inspection all passed cleanly.
- **Deferred External / Operational Blockers (`BLOCKED_EXTERNAL`):** Live managed manual & Autopilot paid executions, blind live-model creative comparison, live invoice spend reconciliation, approved YouTube/Instagram OAuth publication, Linux Docker `AVS_TEST_REFERENCE_CONTAINER=1` container runs, and dedicated PostgreSQL 18 `STUDIO_TEST_POSTGRES_DSN` runs (not launched under current pause/no-spend constraints).

## Creative Intelligence V2 — Workstream 4 Handoff (2026-12-15)

- **Completed:** Prompt evaluation rubric checks & workspace `rollout_controls` (`contracts.py`, `workflow.py`, `paid_intelligence.py`), deterministic `genre_routing` (`director.py`, `screenwriter.py`, `agents/contracts.py`), dialogue turn offsets & `AudioPlan.timing_summary` (`audio_director.py`), validated `production_timeline` `CreativeArtifact` persistence (`timeline.py`, `production.py`), and approved non-executable `.yaml/.yml/.vtt/.srt/.svg` role-scoped skill resource delivery (`skills_service.py`, `agents/registry.py`, `agents/runtime.py`, `agents/context.py`). Pilot job `4575628b-bed3-4640-afa5-32eb81572387` untouched; live worker stopped; zero paid calls.
- **Verified Checks:** `.\.venv\Scripts\ruff.exe check backend tests migrations` (`All checks passed!`); `.\.venv\Scripts\python.exe -m pytest -v tests/test_workstream4_specialist_skills_workflow.py tests/test_screenwriter_dialogue.py tests/test_skills_platform.py tests/test_skill_source.py --tb=short` -> **13 passed in 34.60s**.
- **Next Workstream:** Run Workstream 5 local release evidence (backend regression, migrations, recovery, security, benchmark harness with local executable-source renders, frontend unit/build/Playwright E2E, playback/lineage/repair inspection).

## Creative Intelligence V2 — Workstream 3 Handoff (2026-12-15)

- **Completed:** Measured motion/editing-rhythm/audio-dialogue cadence extraction (`inspect_reference_av.py`, `reference_media.py`), structured `measured_observations`/`model_inferences`/`limitations`/`consent_and_rights` persistence (`reference_intelligence.py`, `paid_intelligence.py`), exact asset-SHA-256 reuse (`reusable_reference_analysis`, `reference_snapshot`), and pre-Director creative guidance assembly (`director.prepare_reference_direction_guidance`). Zero paid calls; pilot job `4575628b-bed3-4640-afa5-32eb81572387` untouched.
- **Verified Checks:** `.\.venv\Scripts\ruff.exe check backend tests migrations` (`All checks passed!`); `.\.venv\Scripts\python.exe -m pytest -v tests/test_paid_intelligence.py tests/test_references.py --tb=short` -> **10 passed, 4 skipped**.
- **Next Workstreams:** Remaining specialist, skills, and workflow requirements (Workstream 4) and local release evidence (Workstream 5).

## Creative Intelligence V2 — Workstream 2 Handoff (2026-12-15)

- **Completed:** Preview profiles (`fast`, `balanced`, `studio`), Stage 2 preview execution modes (`hybrid`, `auto`, `self_hosted`, `cloud`, `scene_parallel`), bounded actionable preview/scene repair routing reusing original authored source & preserving unaffected scenes/audio stems, immutable version hash approval isolation, budget exhaustion stop (`QUOTA_EXCEEDED`), restart/retry continuity, and unsupported route blocking.
- **Verified Checks:** `.\.venv\Scripts\ruff.exe check backend tests migrations` (`All checks passed!`); `.\.venv\Scripts\python.exe -m pytest -v tests/test_source_repair_plan.py tests/test_preview_and_repair_routing.py --tb=short` -> **4 passed** in `134.06s`.
- **Next Workstreams:** Deeper audiovisual reference analysis (Workstream 3), specialist/skills/workflow completions (Workstream 4), and local release evidence (Workstream 5).

## Creative Intelligence V2 — Workstream 1 Handoff (2026-12-15)

- **Completed:** Verifiable licensed catalog sourcing (`backend/studio/licensed_catalog.py`, `reference_routes.py`, `licensed_assets.py`, `contracts/VIDEO_PROJECT_MANIFEST.schema.json`, `video_coder.py`, `sandbox_runner.py`, `creative_qa.py`, `production.py`, `worker.py`). Pilot job `4575628b-bed3-4640-afa5-32eb81572387` remains untouched and live worker stays stopped (zero paid calls).
- **Verified Checks:** `.\.venv\Scripts\ruff.exe check backend tests migrations` (`All checks passed!`); `.\.venv\Scripts\pytest.exe -v tests/test_licensed_coding_assets.py tests/test_references.py` -> **6 passed, 4 skipped** (Docker reference cases skipped without `AVS_TEST_REFERENCE_CONTAINER`).
- **Next Workstreams:** Preview coverage and repair routing (Workstream 2), deeper audiovisual reference analysis (Workstream 3), specialist/skills/workflow completions (Workstream 4), and local release evidence (Workstream 5).

## Worker Checkpoint Diagnostics & Stale-Worker Hardening Handoff (2026-12-15)

- **Process Hygiene:** Stale `2026-12-14` worker (`PID 6376` / `12236`) was terminated; `studio.db` has 0 active leases (`active/leased jobs: []`, `resource_leases: []`), and `python -m studio.worker --once` succeeded against `0018_intelligence_finance`. Start a single fresh API, worker, publisher, and Vite dev server with `.env` loaded when resuming local testing.
- **Verified Local Checks:** `ruff check backend tests migrations` (`All checks passed!`), `alembic check` (`No new upgrade operations detected.`), `pytest -q tests/test_phase_a_reliability.py tests/test_migrations.py tests/test_production_recovery_matrix.py tests/test_ux_redesign_api.py` (`14 passed, 2 skipped` PG cases without `STUDIO_TEST_POSTGRES_DSN`), `npm --prefix web run test:unit -- --maxWorkers=2` (`10 files, 22 passed`), and `npm --prefix web run build` (`tsc --noEmit` 0 errors, `vite build` `2.38s`).

## Creative Control Room UX Redesign Handoff (2026-12-15)

- **Status:** `UX_REDESIGN_COMPLETE_LOCAL_VERIFIED` (`BLOCKED_EXTERNAL` remains for live paid cloud provider runs, live OAuth social publishing, and Linux Docker container tests when Docker daemon is not started).
- **Schema Head:** `0016_ux_redesign_foundations` (migrations `0015_ux_redesign_display_title.py` and `0016_ux_redesign_foundations.py` verified via `test_migrations.py` on both SQLite and PostgreSQL 18.3).
- **Frontend Entry & Preserved Engine:** `web/src/app/{AppShell.tsx,AppRoutes.tsx,providers.tsx}` serves all routes cleanly using Tailwind v4 + Radix + TanStack Query + TanStack Table + Recharts + Sonner + Geist Variable with zero pill (`rounded-full`) shapes. `web/src/editor.tsx` (`HybridEditorPanel` frame/timeline engine) and all Stage 1 / Stage 2 coding-agent, budget/quote ceiling, and SHA-256 approval safety gates are preserved intact.
- **API Route Alignments Verified Against FastAPI:** Authenticated identity queries `GET /api/v1/me` (`providers.tsx`), notification settings use `/api/v1/notification-preferences`, LangGraph run diagnostics query `/api/v1/videos/{id}/production-run`, health probes `/api/v1/health/ready`, and workspace accounts `/api/v1/publish-accounts`.
- **Verified Local Checks:**
  - `.\.venv\Scripts\ruff.exe check backend tests migrations`: `All checks passed!`
  - `.\.venv\Scripts\alembic.exe check`: `No new upgrade operations detected.` (`0016_ux_redesign_foundations`)
  - `npm --prefix web run test:unit`: **10 files, 21 passed** (`9.92s`)
  - `npm --prefix web run build`: `tsc --noEmit` 0 errors; `vite build` `1.10s`
  - `npm --prefix web test -- --reporter=list`: **7 Playwright specs passed** (`55.6s`, 24 screenshots in `test-results/ux-screenshots/`, Axe WCAG 2.2 AA 0 serious/critical issues)
  - Full PostgreSQL 18.3 `pytest -q --tb=short -ra`: **160 passed, 4 skipped** (`test_references.py` container cases) in `892.74s`

## LangGraph research evidence checkpoint

Graph and evidence ledger 1.2 add topic coverage and freshness checks before screenwriting. The runtime uses Crossref, Wikipedia, and discovery evidence. Firecrawl is a development research tool for this change. Worker rollout remains pending, and no paid AVS job was started.

## December 14 Stage 1 reliability checkpoint

The generation worker was reloaded after it became idle. One authorized retry then resumed Swiggy job `37842f0e` at the existing $5 cap and reached `awaiting_review` with version 1. The prior invalid operation remains in the audit trail. The returned video explains what drives share prices and states that the retrieved sources lacked Swiggy-specific pricing data. No publication exists for this version.

Job `37842f0e` reached OpenAI `gpt-5.4-mini` fact-checking and failed before screenwriting. The historical response and validator path are unavailable. The fixture reproduces a concrete schema translation defect, and the failed-job regression verifies that no coding session starts when a response violates its contract. The successful fixture run hands the spec and brief to the coding adapter, then renders a local MP4 and reaches human review. Paid-provider handoff proof remains pending spend authorization.

The full suite passed 155 tests against a disposable PostgreSQL 18.3 instance and the configured isolated Docker reference inspector. The disposable server used loopback port 55447.

## Production remediation checkpoint

Preserve owner changes in the existing dirty main checkout. The schema head is `0013_publication_snapshot` after the skill namespace and review migration. The disposable PostgreSQL 18 test cluster used loopback port 55439 and role `avs_test`. The isolated Compose smoke stack used project `avs-remediation-local` and port 15173. Smoke containers and the disposable PostgreSQL server were stopped after verification. Test data was retained. Provider and OAuth environment values were absent from that stack. Docker reference tests used the locally built approved image by immutable ID.

No paid or publishing operation was performed. The deployed render runtime and authorized provider/channel journeys remain the launch blockers. See [Production hardening report](PRODUCTION_HARDENING_REPORT.md).

# Current handoff

## Official product branding

Use `web/public/logo.svg` as the approved artwork and `web/src/branding.ts` for product display names. Run `node web/scripts/generate-brand-assets.mjs` with Playwright Chromium installed, or append `msedge` to use a local Edge installation. Update the icon URL version in `web/index.html` after regenerating changed artwork.

The desktop sidebar, compact mobile header, navigation drawer, sign-in, startup, and interface error state are locally verified. Screenshots are in `test-results/branding/`. The app has a light interface and supports the favicon in both light and dark browser tabs. The frontend has no web app manifest.

## Production Readiness Upgrade — Checkpoints 7 & 8 Complete (2026-12-13)

- **Status:** `LOCAL_VERIFIED` across all local unit, integration, media, Playwright, and PostgreSQL 18 concurrency tests; live paid cloud coding and OAuth channel publishing remain `BLOCKED_EXTERNAL` until authorized credentials/test channels are provided.
- **Final Verified Commands:**
  - `uv run --no-sync ruff check backend tests migrations compress.py`: **All checks passed!**
  - `npm --prefix web run build && npm --prefix web test`: **`tsc --noEmit` + Vite clean (`503ms`); Playwright 22 passed (`32.3s`, incl. null `cost_per_successful_video_usd` rendering `'Unavailable'`)**
  - `STUDIO_TEST_POSTGRES_DSN=postgresql+psycopg://postgres@127.0.0.1:55433/avs_test uv run --no-sync python -m pytest -v --tb=short`: **113 passed, 4 skipped (`test_references.py` Docker container cases), 0 failed (`432.65s`)**
- **Deployment Notes:** Run `.venv\Scripts\alembic.exe upgrade head` (reaches `0011_production_readiness`) before starting API, worker, and publisher (`python -m studio.worker` / `--publisher`). Note `python compress.py --check` excludes untracked workspace files until staged with `git add` per tracked-file export policy.

## Production Readiness Upgrade — Checkpoints 3–6 (2026-12-13)

- **Backend & API Complete:** All Checkpoint 1–6 backend services, routes (`/api/v1/platform-profiles`, `/production-quotes*`, `/jobs/{id}/deliveries`, `/deliveries/*`, `/delivery-sets/*`, `/usage/forecast`, `/usage/scenarios`, `/operations/capacity`, `/skills/*`, `/projects/{id}/skill-assignments`), delivery variant materialization, and LangGraph billable reconciliation / budget bounds are implemented and verified.
- **Verified Backend Checks:**
  - `tests/test_multiplatform_delivery.py`: 1/1 passed (real Chromium+FFmpeg 9:16 & 16:9 reflow circle geometry proof, byte reuse, partial IG+YT publish retry).
  - `tests/test_skills_platform.py`: 1/1 passed (byte-identical ZIP/MD import+export, traversal/symlink/nested-zip blocking, tenant isolation, mid-job version pinning).
  - `tests/test_production_recovery_matrix.py`: 2/2 passed (ambiguous `dispatching` block, zero double `BillableEvent`, mid-job pinned skill continuity, full LangGraph E2E budget bound).
- **Next Action:** Checkpoint 7 — Update React/TypeScript frontend (`web/src/`) and Playwright suite (`web/tests/control-room.spec.ts`), then Checkpoint 8 final full-repo verification + runbook/handoff.

## Production Readiness Upgrade — Checkpoints 1 & 2 (2026-12-13)

- **Branch / Schema:** `main`, Alembic head `0011_production_readiness` (verified on SQLite & PostgreSQL 18.3).
- **PostgreSQL Concurrency & Finance:** Global `pg_advisory_xact_lock(738132700)` replaced with scoped `lock_workspace` / `lock_row` / `with_skip_locked` + `ResourceLease`. `workflow.enqueue()` and `transition()` now enforce atomic `BudgetReservation`, quote hash validation (`QUOTE_STALE`), target/output-plan materialization, and unused hold release on terminal transitions.
- **Verified Checks:** `tests/test_migrations.py` 2/2 passed (SQLite + PostgreSQL 18.3), `tests/test_concurrency_and_finance.py` 3/3 passed (PostgreSQL 18.3 concurrent race, non-blocking workspaces, date-effective tariffs, idempotent reconciliation), `ruff check` 0 errors.
- **Next Action:** Wire `materialize_delivery_set` into `worker.py`/`production.py`/`timeline.py`, expose Checkpoints 1-4 `/api/v1` endpoints in `platform_routes.py`, wire durable outbox publishing, and prove 9:16 + 16:9 reflow renders + partial publish retries (`tests/test_multiplatform_delivery.py`).

## Production Readiness Upgrade — Checkpoint 0 (2026-12-13)

- **Branch / Schema:** `main`, Alembic head `0010_multi_agent_langgraph`.
- **Baseline Tests:** `ruff check` clean (0 errors), `npm --prefix web run build` clean, `npm --prefix web test` 19 passed, `compress.py` restored (`tests/test_source_export.py` 5 passed; baseline full pytest was 100 passed, 5 skipped, 5 failed before `compress.py` fix).
- **Environment:** PostgreSQL 18, FFmpeg 8.1.2, FFprobe 8.1.2, Node v24.11.1 available locally. `.env` has `OPENAI_API_KEY`, `GEMINI_API_KEY`, `GOOGLE_OAUTH_CLIENT_ID`/`SECRET`; `ANTHROPIC_API_KEY` and `INSTAGRAM_APP_ID`/`SECRET` are empty.
- **Next Action:** Implement Checkpoint 1 (`db.py`, `migrations/versions/0011_production_readiness.py`, scoped PostgreSQL locks, platform profiles, and delivery/quote/skills/outbox tables) and verify SQLite + PostgreSQL 18 migrations & concurrency.

## LangGraph narration-only revision

The narration route verifies the current base and queues two worker checkpoints for mix and QA. Source and video hashes are checked. The source manifest keeps its original spec hash while the version records the revised spec and predecessor. The exported proof index under `.studio-data/closure-evidence-2026-12-13/` records the manual, scheduled Autopilot and scene-revision fixture artifacts. Cloud-only final audio and mixed projects with an inseparable track need the editor or a fresh production run.

The final suite passed 110 backend tests and 19 browser fixture tests. A separate real FastAPI and built-frontend smoke test played the local fixture video in Edge. The release verdict is READY_FOR_INTERNAL_TESTING.

## Recoverable edit execution

Keep a production worker running for edit sessions returned as HTTP 202. A saved clip operation is advanced before final timeline assembly. If the base changes, the edit fails with a stale-version result and a completed clip remains in project media. If a self-managed source attempt has an ambiguous dispatch, reconcile the saved attempt before trying again. Legacy standalone speech still uses the earlier recovery behavior.

## Narration, edit planning and reference verification

Paid graph speech and model edit planning reuse the existing provider-operation and usage tables. Review unknown outcomes through the operation ledger before proceeding. Live visual adherence and managed coding with binary reference inputs still need authorized provider evidence or further implementation.

## Operation recovery closure

Use the job detail to select a paused scene and authorize only its additional budget. For historical scene records without an error code, the worker verifies whether the provider still reports a budget pause. Ambiguous direct video submissions remain in reconciliation with their durable attempt references. The reported production records were inspected read-only. No existing job was resubmitted or authorized for extra provider spend.

## Recovery checkpoint

Worker-owned review resume and final assembly changes are in `backend/studio/agents/graphs/production.py`. The resume alias uses the existing `CreativePlanReview` contract. Continue with coding dispatch reconciliation, budget enforcement and scene source reuse. See the verification ledger for current-run evidence.

Graph 1.1.0 uses existing `provider_operations`, `usage`, `scene_tasks` and creative artifact storage. No new schema migration was added. The current scene source and render cache must match its dependency fingerprint and stored hashes. Test coverage exercises a two-scene scoped revision and a restart after a paid storyboard result was written to the local ledger using fixture transport. The next work is a fully reconciled speech and paid editing path, actual multimodal video/reference support and live proof against authorized, funded provider and OAuth accounts.

Use `preview_only` on the editing graph endpoint to inspect its plan and cost before applying the saved session. The existing basic editor route remains available. For live production proof, follow the `DG` and `LG` matrices. Verify funded research and managed coding first, run one manual and one scheduled Autopilot job, then collect exact-hash approval and publication evidence with authorized test channels. The fixture benchmark documents the measured local comparison and its limits.

See the [implementation report](LANGGRAPH_IMPLEMENTATION_REPORT.md) for the integrated scope, verified behavior, remaining limitations and operating procedure.

## 2026-12-13 LangGraph Multi-Agent Architecture

- **Schema & Checkpointer:** Alembic head is now `0010_multi_agent_langgraph`. Tested upgrade/downgrade/`alembic check` and `PostgresSaver` checkpoint roundtrip on PostgreSQL 18 (`migrations/env.py` excludes LangGraph internal `checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, `checkpoint_migrations` tables).
- **Activation & Rollback:** New jobs default to `legacy` unless `execution.workflow_engine = "langgraph_v1"` or workspace `default_workflow_engine = "langgraph_v1"` is selected (`PATCH /api/v1/settings`). Toggling back to `"legacy"` reverts newly queued jobs immediately while active `langgraph_v1` jobs complete using their enqueue-time snapshot and existing `Version`/`Artifact`/approval records stay untouched.
- **Documentation & Verification:** See [../architecture/LANGGRAPH_MULTI_AGENT.md](../architecture/LANGGRAPH_MULTI_AGENT.md) and the top section of [VERIFICATION.md](VERIFICATION.md). External live-provider/OAuth/Docker gates remain as listed under Live Readiness.

## V3 checkpoint F

Start with [CEO_DEMO_GUIDE_V3.md](CEO_DEMO_GUIDE_V3.md), [V3_VERIFICATION.md](V3_VERIFICATION.md) and [V3_KNOWN_LIMITATIONS.md](V3_KNOWN_LIMITATIONS.md). The seeded demo is local. Live approvals and provider funding remain separate launch gates. Use the existing SQLite/PostgreSQL schema head and the pinned Linux inspector image.

## 2026-12-12 final completion & CEO delivery

The repository is **locally validated and CEO-demo ready** through Alembic head `0009_studio_completion`. See [CEO_DEMO_GUIDE.md](CEO_DEMO_GUIDE.md) for the executive walkthrough, [CEO_PRODUCT_OVERVIEW.md](CEO_PRODUCT_OVERVIEW.md) for architecture/cost/readiness, [REMAINING_GAPS.md](REMAINING_GAPS.md) for the closure matrix, and [VERIFICATION.md](VERIFICATION.md) for exact command evidence.

### Deployment and incident status

- Install locked dependencies and apply Alembic migrations (`0009_studio_completion`) before starting the API, worker, and publisher. Both disposable SQLite and PostgreSQL 18.0.3 passed upgrade, `alembic check`, downgrade, and re-upgrade.
- A read-only hash comparison previously matched the historical README password to one administrator account in the local SQLite installation. The owner must authorize resetting that account via `python -m studio rotate-admin-password --workspace <slug> --email <admin-email>`.
- Source exports (`python compress.py --check`) enforce tracked-file completeness by default; review untracked source additions and stage intended files with `git add` before producing a full handoff ZIP.
- Seed the repeatable local CEO demonstration with `python -m studio seed-ceo-demo --workspace studio`. Offline demonstration media uses clearly labeled deterministic fixtures (`demo_fixture`).

### Live readiness

| Capability | Current evidence | External dependency |
|---|---|---|
| OpenAI research | Historical live structured result, current fixtures | Current account and model access |
| OpenAI Managed Agents | Current fixtures, historical live session creation and billing failure | Billed authorized API project and real source-authorship proof |
| Anthropic Managed Agents and Gemini research | Current fixture coverage | Authorized keys and applicable production resources |
| OpenAI Realtime and other cloud speech | Current protocol and adapter fixtures | Authorized model access and live output/usage check |
| Local narration and web source rendering | Current local workflow tests | Installed renderer and speech dependencies per target |
| Isolated image ingestion | Fixture and local Linux Docker evidence in the ledger | Approved image on each deployment |
| YouTube and Instagram authorization and publishing | Current HTTP fixtures | Authorized OAuth applications and test accounts, exact-video approval, and verified returned platform ID |
| Direct generation | API investigation | Implementation, account entitlement, and approved spend |

Older reports mentioning `0006` as head or Realtime as unimplemented are historical. The launch gates still require authorized live evidence. Full paid end-to-end runs and real social publication require explicit authorization.

### Resume work

Follow the active milestone in [CURRENT_WORK.md](CURRENT_WORK.md). Keep provider charge evidence distinct from job reservations. Extend the established project, artifact and audio contracts. Preserve generated source and approval bindings when adding further provider or editing engines.

Project usage reports all filtered records with separate cash, estimate, unavailable and reservation fields. Managed-session reconciliation retains one ledger record and a history of changed charge observations. Reference observations and accepted interpretations are snapshotted in each job. Scene reference assignments are bound to the regenerated plan and reach the creative request. Live adherence, broader reservation settlement, provider execution, composition and editing remain open.

## V3 checkpoint A

Active V3 scope is in `AVS_V3_FINAL_BUILDER_PROMPT.md`. Baseline build and 15 browser fixtures passed. Use `uv run --no-sync python -m pytest -q` for repository imports. A disposable local workspace is being prepared for media verification.

## V3 checkpoint B

Create now uses the existing idempotent project route before reference upload. The upload still requires the isolated media inspector. Continue with production activity, notifications and the frame-synchronized editor.

## V3 checkpoints C–E

Use the isolated Linux runtime digest recorded in the verification ledger for uploads. The disposable studio at port 4184 demonstrated browser upload, private preview, creative guidance and queue admission. The editor demonstrated creating a new MP4 and comparing against its parent. Final browser, backend and release checks are underway.

## Production completion handoff

Start with the renderer build and health probes. The baseline showed missing Chromium, Node and Playwright in the worker and an unavailable Docker-based Python boundary. Keep the protected ZIP scripts at their initial hashes and use only disposable, provider-disabled validation deployments.

### Renderer integration checkpoint

Both namespace probes succeeded with seccomp enabled. The service stages one request at a time. Chromium needs the unprivileged chroot setup and Ubuntu dynamic-library aliases. Python uses its own post-mount seccomp filter to restrict further namespace creation. Continue with the final Compose build and worker media proof.

### Installed-contract checkpoint

The Compose worker successfully connected to the socket. The first media fixture exposed a packaging defect in source manifest validation. Finish the rebuilt wheel proof before recording deployed media readiness.

### Deployed source and audio checkpoint

Use the three copied videos, manifests, QA files, local speech sample and source ZIPs under the desktop evidence folder compose-media-proof. Both source engines passed in the normal Compose worker. The fixture authorship was local and the artifacts keep that provenance. Verify recovery with operations/compose_backup.py against a disposable PostgreSQL project.

### Recovery and deployed workflow checkpoint

Backup/restore passed for revision 0013_publication_snapshot, with a persisted fixture job awaiting review and verified media, project, original manifest and caption hashes. A pricing default correction followed the deployment fixture failure. Preserve strict pricing and confirm the rebuilt image with the default empty override.

### Release checkpoint

The regular provider-disabled proof stack is healthy. The separate restore environment retained the PostgreSQL and media evidence with dispatch stopped. Use FINAL_PRODUCTION_REPORT.md for the fixture matrix and launch gates, and operations/RUNBOOK.md for the supported deployment and restore commands. The remaining local implementation includes hybrid-editor and legacy speech transaction boundaries, provider invoice reconciliation, crash-safe orphan cleanup, and sustained load qualification. Live spending and remote publication require owner authorization.


## Final Core Completion — Checkpoint 1 (2026-12-14)
- **Checkpoint Status:** `LOCAL_VERIFIED` for Phase A (core speech TX boundaries, cumulative speech budget guards, crash-safe artifact quarantine/GC, isolated PG 18 LangGraph E2E, failure-injection matrix).
- **Passing Verification:**
  - `uv run --no-sync ruff check backend tests migrations`: `All checks passed!`
  - Disposable PG 18.3 (`127.0.0.1:55441`): `tests/test_phase_a_reliability.py tests/test_migrations.py tests/test_concurrency_and_finance.py tests/test_e2e_workflow.py tests/test_production_recovery_matrix.py tests/test_multiplatform_delivery.py` -> **18 passed in 110.35s**.
- **Environment Notes:** Local Docker Desktop Linux engine pipe unavailable; PostgreSQL 18.3 + Node/Playwright/FFmpeg verified locally; no live paid provider credits spent.
- **Resume From Next:** Checkpoint 2 (Phase B capability registry + durable coding operation lifecycle) -> Checkpoint 3 (full-length creative benchmarks & audio) -> Checkpoints 4–9.


## Final Core Completion — Checkpoint 2 (2026-12-14)
- **Checkpoint Status:** `LOCAL_VERIFIED` for Phase B local capability registry, model/effort enforcement, durable coding lifecycle & source validation; live cloud managed coding remains `BLOCKED_EXTERNAL` pending funded OpenAI credits or Anthropic Managed Agents credentials/agent IDs.
- **Verification:** `ruff check backend tests migrations` clean; `pytest tests/test_phase_b_coding_lifecycle.py tests/test_providers.py tests/test_self_managed_coding.py tests/test_studio.py` -> **36 passed in 23.26s**.
- **Next Unblocked Action:** Checkpoint 3 (Phases C & D) — full-length 45–60s benchmark outputs (Mascot, Doodle, Documentary), human reviewer scorecard persistence, scene-level provenance, and audio QA.


## Final Core Completion — Checkpoint 3 (2026-12-14)
- **Checkpoint Status:** `LOCAL_VERIFIED` for full-length (45–60s @ 30fps) Chromium/FFmpeg rendering, EBU R128 audio mixing & ducking, WebVTT caption alignment, 14-criterion `CreativeScorecard` review persistence, and scene-level provenance; live managed coding benchmark generation remains `BLOCKED_EXTERNAL`.
- **Verification:** `pytest tests/test_phase_c_d_benchmarks.py` -> **3 passed in 280.77s**; `0014_review_scorecard` migration verified on SQLite & PostgreSQL 18.
- **Next Unblocked Action:** Checkpoint 4 (Phase E Live Research & Autopilot).


## Final Core Completion — Checkpoint 4 (2026-12-14)
- **Checkpoint Status:** `LOCAL_VERIFIED` for Phase E research enrichment (`firecrawl_search`), 10-factor topic scoring, follow-up-aware windowed dedup, canonical quote-backed Autopilot admission, and review gate; live paid cloud Autopilot execution remains `BLOCKED_EXTERNAL`.
- **Verification:** `pytest tests/test_phase_e_autopilot.py tests/test_research_policy.py` -> **7 passed in 10.68s**.
- **Next Unblocked Action:** Checkpoint 5 (Phase F YouTube & Instagram Publishing & Reconciliation).


## Final Core Completion — Checkpoint 5 (2026-12-14)
- **Checkpoint Status:** `LOCAL_VERIFIED` for YouTube resumable upload, Instagram Option B scoped URL fetch + audit logging, delivery approval hash binding, and bidirectional partial-failure retry safety; live channel publishing remains `BLOCKED_EXTERNAL`.
- **Verification:** `pytest tests/test_phase_f_publishing.py tests/test_youtube.py tests/test_instagram.py tests/test_release_policy.py tests/test_multiplatform_delivery.py` -> **18 passed in 64.67s**.
- **Next Unblocked Action:** Checkpoint 6 (Phase G LangGraph qualification and new-job default evaluation).


## Final Core Completion — Checkpoint 6 (2026-12-14)
- **Checkpoint Status:** `LOCAL_VERIFIED` — `langgraph_v1` qualified and set as default for new jobs; historical legacy jobs and explicit legacy compatibility preserved.
- **Verification:** `pytest tests/test_phase_g_langgraph_default.py` on PG 18 -> **2 passed in 31.28s** (`PHASE_G_COMPARE`: legacy 13.547s vs langgraph_v1 10.468s).
- **Next Unblocked Action:** Checkpoint 7 (Phases H, I, J Invoice Reconciliation, In-Flight Restore, Load & Security Qualification).


## Final Core Completion — Checkpoint 7 (2026-12-14)
- **Checkpoint Status:** `LOCAL_VERIFIED` for delayed invoice reconciliation, PostgreSQL 18 restore with ambiguous/pending operations, concurrent render capacity, and host security controls.
- **Verification:** `pytest tests/test_phase_h_i_j_ops.py tests/test_usage_analytics.py` on PG 18 -> **5 passed in 24.51s**.
- **Next Unblocked Action:** Checkpoint 8 (Phase K real-backend browser creator E2E).

## Creative Intelligence V2 checkpoint

Apply migration `0017_intelligence_operations` before deploying the updated API and worker. No deployed environment was migrated. The operation table is additive. Existing code projects and publishing approval paths remain in place.

The shared discovery client polls the durable public-source worker. A selected candidate is checked against its requester, workspace, topic and immutable identity before copying sources into the job. Skill imports preserve the original package for review and export. Coding providers receive approved guidance and bounded UTF-8 resources as input data. New jobs pin storyboard contract 2.0 and may use manual-fiction evidence rules. Previously queued jobs continue to use the historical storyboard contract.

The live managed-provider benchmark and publication gates remain open. Review CURRENT_WORK.md for implementation gaps and VERIFICATION.md for commands and results.

### Continuation checkpoint

Apply migration 0018_intelligence_finance to add nullable standalone financial links. Existing video and reservation records keep their normal paths. The shared production worker handles paid intelligence and public GitHub imports. Administrators resolve ambiguous standalone charges through the existing invoice reconciliation endpoint.

No deployed stack was migrated. OpenAI credentials passed read-only research model and managed session checks. Live paid proof requires explicit spending scope. Publication still requires authorized test destinations and human approval of the exact final render.

### Live pilot outcome

The dedicated avs-creative-v2-pilot stack migrated successfully using PostgreSQL 18. The running API and renderer retain the trial state; its worker is stopped. Job 4575628b-bed3-4640-afa5-32eb81572387 was the only live video requested. OpenAI returned PAYMENT_REQUIRED before coding. The USD 0.95 reservation was fully released and the provider ledger recorded no charge. A funded OpenAI connection is required before restarting the worker and resuming the same job. No Autopilot, standalone evaluation or publication was dispatched live.

### Local-only continuation

The dedicated pilot worker remains stopped. No live job was resumed. The specialist context manifest is additive and requires no migration. Reference observations are optional for compatibility with historical uploads. The technical panel and project references display the new records when available.

Graph run identity now routes through the compatibility registry. No migration is required.

Managed project source assets use the authorized asset inventory. Inspiration-only media remains observation-only.

Scene-parallel Studio preview and source repair are integrated without a migration. The paid pilot worker remains stopped.

### GitHub skill import

Ship the web, API, and worker changes together. The v1.1 import response keeps existing operation statuses and adds a commit-pinned `choices` result for repositories with multiple skills. The existing database schema supports this response and queued imports. Watch and the sampled Three.js Fundamentals package import into the review queue with security flags and are blocked from use by the existing policy.

### Preinstalled recommended skills

Deploy the packaged backend and web updates together. The 17 adaptations load from the release bundle for existing and future workspaces without a migration. Built-in Watch uses authorized reference evidence supplied by AVS. Webapp Testing uses the project's available preview and sandbox surfaces. The separate third-party imports retain their recorded security decisions.

The running Windows development API has reload disabled. A job was actively generating in that workspace during verification, so the live process was left serving its current release. The packaged build and the separate verification workspace include the new catalog.

### Required skill routing

The API and generation worker must use the same release for the new routing and skill instructions to take effect. No database migration is required. Quotes for affected briefs created before this release must be recalculated because their approved plan lacks the required skill snapshots. Previously admitted jobs retain their saved skills and quote.

### Original upstream skill packages

Deploy the API, web, and generation worker from the release with bundled original archives. This supersedes the adaptation catalog. Keep older content-addressed archives in subsequent releases so pinned original packages remain available to existing jobs. Previously admitted adaptation-era jobs retain their inline snapshots. Native script execution requires the isolated, scoped runners in `operations/PRODUCT_GUIDE.md`.

### Complete user-installed skill packages

Deploy the API, web, and generation worker together. No migration or re-import is required for valid stored packages. New job snapshots opt into resource delivery 1.1. Existing snapshots retain their saved versions and resource formatting. Review and the instruction-only execution policy still apply. Git LFS packages can be uploaded with the real files in a ZIP or skill folder.

### Creative Production 2.0 initial handoff

Deploy the matching API, worker and web build for this increment. Migration head stays at `0018_intelligence_finance`. Recalculate quotes created before the new direction and critique versions for affected workflows. Admitted jobs retain their pinned behavior and stored reports remain readable. The new critic coverage is partial by construction. Keep the existing human publication gate.

| Part B requirement | Status at this checkpoint |
|---|---|
| Compatibility, migrations and polling | Local regression and disposable PostgreSQL restore evidence recorded. The new frontend reattaches to a discovery operation after a failed status request when its ID is known. |
| Creative direction, scene timing and audio levels | Locally verified through a fixture production run. Live creative improvement remains unmeasured. |
| Library, sandbox and tool transport | Workspace reference reuse is locally verified. Independent asset versions, hosted object storage, a mediated development sandbox and executable skills are still open. |
| Runtime execution | Existing Web Canvas and Python supported. Three.js and GSAP execute in an original local browser fixture. Managed input delivery, Remotion and Manim proofs remain open. |
| Creative evaluation and repair | Quote-priced partial frame evidence and budget refusal handling implemented. Independent full AV evaluation, pre-commit experiments and best-candidate recovery across failed repairs remain open. |
| Hosted production, publication and comparison | Authorized managed manual and Autopilot runs, hosted recovery, exact-version test publication and blind reviews remain blocked on their external prerequisites. |

The OpenAI managed GET preflight verified session-list and model read access. The last separately authorized pilot returned `PAYMENT_REQUIRED` at the director. Live execution requires a funded workspace connection and authorization for a new attempt. Claude Managed Agents needs `ANTHROPIC_API_KEY`, an approved agent and environment, or the equivalent encrypted Connections configuration. A hosted acceptance run needs authorized independent API and worker deployment and a test destination with exact-version human approval. No paid call, publishing action or deployment was made for this increment.

The references tab includes workspace reuse for normalized media in existing projects. The reuse API checks the target project, the exact content digest, and the recorded source permission. It applies existing quotas and keeps the target copy independent of the source attachment. This increment does not migrate historical reference rows or change their storage keys.

To reproduce the browser-library proof, obtain `three@0.180.0` and `gsap@3.13.0` with `npm pack --ignore-scripts` into a local directory. Pass that directory and a fresh output directory to `python quality/prove_browser_libraries.py`. The script verifies tarball hashes and extracts specific dependencies without executing install hooks. Production GSAP and Remotion eligibility remains subject to the owner's use and license terms. [GSAP standard license](https://gsap.com/community/standard-license/) · [Remotion licensing](https://www.remotion.dev/docs/license/pricing)

## Motion continuation
See contracts/CONTRACTS.md and backend/studio/motion_skill.py. The existing skills table holds the version policy. A local Three.js fixture applies the sampled curve. General development execution and live managed agent use remain open. No production data migration, billing, deployment or publication.

## Development and recovery boundaries
The development adapter accepts one motion program over stdin. Each run is disposable with no network, mounts, privileges, provider credentials or installer access. The image must be provisioned independently. This is not an interactive development workspace. Repair fallback is restricted to deterministic render and QA failures.

## Continuation verification
Migration 0019 was tested only on disposable databases. Upgrade the target database through normal coordinated backup and migration procedures before using library version endpoints. Local normalized media remains the storage substrate. Streaming files use the Claude route only. Independent script review and motion programs were exercised together with preview, film review, failed repair and final recovery. All model responses were fixtures. The matched comparison register contains no funded runs or reviewer data.

## Current proof
The local firefly proof under .studio-data/cont-mix-proof is the current end-to-end fixture. It has real preview, three mixed stems, evidence-bound critique, forced failure of the second render and recovery for human review. The synthetic speech track is not linguistic speech. Never cite this run as managed provider acceptance. The self-managed experiment tool requires explicit operator opt-in and remains unverified in an isolated guest. See project/CREATIVE_TRACEABILITY.md.

## Local result paths
.studio-data/cont-mix-proof/preview.mp4 and recovered.mp4 are copies verified against the fixture database. proof.json links the critique, skill receipts and recovery. wing-beat.zip is the original imported ZIP. The source archive is internal to the saved attempt. The production library schema must be migrated before using these changes against any existing installation. This workspace has not been deployed.

2026-12-18 | Baseline main c7d7263b96a3fc3b438e7b586a9660706bf31a3e, 173 prior status entries preserved in .studio-data/closure18/baseline.txt. See product/ACCEPTANCE.md. No paid authorization.

2026-12-18 | Graph 3 locked motion profiles, separate preview lock, diagnostic stillness and candidate-bound patches. .studio-data/closure18: npm run build, test:unit (24), test (22) exit 0. lake.json from validate_video 12 intervals 24.7084s, hash confirmed. motion1 failed unsupported settings, motion2 Manim passed, Remotion failed CSV parsing. JSON fix pending rerun. Controlled HTTP only.

2026-12-18 | .studio-data/closure18/runsc.log records two 24-frame renders in private WSL gVisor via verify_motion.py. Private daemon stopped. focus.log 40 passed, 2 opt-in skips. Fixed interrupted continuation replay. motion3 Remotion full-range QA rejected, motion4 both candidates passed after conversion but landscape assembly rejected by portrait schema. Timeline 1.1 added. motion5 and full database checks in progress.

2026-12-18 | motion5 2 passed in 199.70s. motion6 3 passed in 302.74s including worse_repair. Two controlled providers/critics cases with real AV renders in trusted runc, two previews and distinct candidate digests per engine. replay.log 180 frames each at 30fps opposite orientations. See product/ACCEPTANCE.md, quality/CREATIVE_BENCHMARK.md. No live work.

## 2026-12-21 Handoff — Multi-Account, Research, Split Schedules & Connections Split
- **Schema head:** `0022_multi_account_and_schedules` (additive on `0021_upload_cleanup`). Verified upgrade/check/downgrade/upgrade on SQLite. Run PostgreSQL 18 migration test and Playwright E2E once local PG/server are started.
- **Unchanged invariants:** `STUDIO_NO_SPEND=1`, `compress.py` untouched, exact-hash `publication_policy.py` binding preserved, all prior CP2 uncommitted work preserved.

## 2026-12-21 Follow-up Handoff
- All Targets 1–4 UI, E2E, SQLite, and PostgreSQL 18 verification gaps are closed locally with `STUDIO_NO_SPEND=1` and `compress.py` untouched.
- External live acceptance gates (real billable LLM runs, live YouTube/Instagram OAuth uploads, independent human ratings) remain unchanged (`BLOCKED_EXTERNAL`).
