# Complete Product Acceptance and Traceability

## Cloud-authored code acceptance (highest priority)
`quality/DYNAMIC_VIDEO_E2E_PROOF.md` defines additional **DG-01 through DG-10** gates. Valid MP4s alone do **not** prove Stage 2 if the VIDEO CODING AGENT authored only JSON composition. Require genuine provider session + agent-authored scene-specific executable source + actual rendering of that source + preview + revision. Missing actual credentials mean `BLOCKED_EXTERNAL`, not PASS.


## Release gate: do not declare complete unless each applicable row has evidence
| ID | Scenario | Concrete verification |
|---|---|---|
| AC-01 | Manual generation real | Enter topic; selected VIDEO CODING AGENT writes actual prompt-specific executable source and audio implementation; generated project renders playable 9:16 MP4 from **that code** without manual IDE use. Store verified source and logs. |
| AC-02 | Autonomous no prompt | Scheduled/triggered discovery with blank topic creates a source-backed video job and approval-ready video. |
| AC-03 | Stage 1 switch | Select two authorized LLM providers; both produce schema-valid independent research/spec outputs; errors surfaced, no silent fallback. |
| AC-04 | Stage 2 switch | OpenAI Agents and Claude Managed adapter both pass sandbox session/file retrieval tests if accounts support them; unavailable access displayed honestly. |
| AC-05 | End-to-end continuity | Spec → agent → project → render → QA → preview without manual copy/paste. |
| AC-06 | Speed/quality | Preset and advanced settings persist; provider capability mapping, render FPS/resolution/concurrency applied and recorded; unsupported settings rejected or warned. |
| AC-07 | Job observability | Logs, real steps, attempts, costs, remote IDs and render frame progress visible; refresh/restart doesn't erase state. |
| AC-08 | Review revisions | Targeted feedback creates new artifact/version and revokes approval; source history preserved. |
| AC-09 | Approval integrity | API refuses publish without current-version approval, after changed metadata, on unapproved account, and after rejection. |
| AC-10 | Platform publishing | With authorized OAuth, publish to one connected test destination, poll processing and store actual remote ID/URL; not-ready platforms display blocking reason. |
| AC-11 | Auto schedule safety | Timezone/DST correct, quota and manual pause honored, no duplicates, no publishing before review. |
| AC-12 | Security | RBAC, cross-tenant access denied, secrets redacted, sandbox cannot read OAuth tokens, malicious URLs/paths rejected. |
| AC-13 | Recovery | Kill API/worker during each long stage, restart, resume/reconcile remote session without duplicate generation/upload. |
| AC-14 | QA | Invalid/corrupt/silent video fails or flags, valid video gets report and playable preview. |
| AC-15 | Library and audit | Every video exposes sources, spec, prompt, provider/version, attempts, revision hashes, spend, approval actor and publication status. |
| AC-16 | Cost control | Exceed quota/budget -> do not start new payable work; existing jobs handled by configured policy; alerts recorded. |
| AC-17 | Licensing/policy | Asset rights, renderer licensing and platform upload requirements documented and applicable checks enforced. |
| AC-18 | Usability | Keyboard navigation, responsive review player, clear errors, no inactive controls. |

## Evidence manifest per acceptance ID
Each row needs code commit, command/test ID, observed result, log/screenshot/reference, credential-dependent note and date in `project/VERIFICATION.md`. Mark PASS / FAIL / BLOCKED_EXTERNAL; a BLOCKED_EXTERNAL is **not** a pass. All required test data and generated videos must be inspectable.

## Formal invariants
- Publishing requires immutable approval tuple `(workspace_id, artifact_sha256, metadata_sha256, platform_account_ids, reviewer_id, status=approved)`.
- Render version changes, metadata changes or target account changes invalidate previous approval.
- Only publishing service has publishing OAuth secrets; agent containers must never hold them.
- Every job has persistent idempotency key; every publication has `(artifact_sha256, destination_account, destination_platform)` uniqueness within intended release/version.
- A job never reaches `awaiting_review` without a verified playable artifact and stored QA report.
- 'Auto' selections are recorded as **actual** provider IDs/model versions, not just label Auto.

## Mandatory cloud execution launch evidence
`CLOUD_INTEGRATION_AND_LAUNCH_GATE.md` in the repository root is binding. LG-01 through LG-14 must be executed and recorded with actual outputs. In particular, signed-in consumer Codex Cloud or Claude Code web access is **not** evidence of managed API entitlement; a generated source project is **not** evidence of playable MP4; successful API configuration is **not** evidence of authorized social publishing. Report `BLOCKED_EXTERNAL` and `PARTIALLY_WORKING` honestly.

## Mandatory non-regression for clarified purpose
Run DG-01…DG-10. No acceptance row marked PASS for legacy `composition.json`-only output; prior 12-second sample videos are historical progress, not proof of corrected code-driven Stage 2. Presence of `video.mp4` and a cloud session ID is necessary but insufficient.

## 2026-12-18 pre-change audit (relative to backend/studio)

- LG-01–03,10,12. Connections and workspace/managed.py, workspace/production.py and WorkspaceSession in db.py already handle staged managed turns. Exercise tests/test_cp2_workspace_managed.py and process recovery with controlled HTTP. Entitlement, metering, real interruption and source authorship remain external.
- LG-04–07,13. POST /api/v1/videos → agents/graphs/production.py graph 3 → cp2_nodes.technical_consult → specialists/video_coder.py → manifest.py → media/sandbox_runner.render_authored_project. Legacy graphs remain registered. runtime_adapters standalone probes exist but graph excludes both engines, manifest excludes Manim, dispatch supports neither. Add locked hybrid profiles, preview and repaired graph tests with pinned local images. Check canonical validate_timeline, asset lineage, audio and output hashes. Blank Autopilot and library export still need live evidence.
- LG-08,09,14. Review and publication persistence in db.py, worker.py and API, browser control-room tests. Exercise stale approvals and reconciliation locally. Remote receipt needs authorized destination.
- LG-11. CP2_RUNTIME_VERIFICATION_2026-12-17.md documents local guest runsc only. New engine isolation needs its own proof. Hosted restore, concurrency, budget ledger and controls remain open. Migration head 0020_cp2_foundations.
- evaluation/av_provider.py and selection.py feed ProductionCandidate. Recheck historical measurements, failed repairs and coverage. quality/CREATIVE_BENCHMARK.md retained, 30 records in offline runs.json pending human evaluation. No live acceptance inferred.

### 18 December 2026 closure evidence

All evidence paths below are relative to .studio-data/closure18. The test modules are in tests. Scope labels apply only to the named component. All production launch gates remain open.

| Gate | Binding requirement | Evidence and remaining proof |
|---|---|---|
| LG-01 | API endpoint tests OpenAI key and really creates a session; store remote session ID/event trace | MOCK_VERIFIED · test_cp2_workspace_managed, focus.log. Requires authorized OpenAI session and trace. |
| LG-02 | API endpoint tests Claude Managed Agents entitlement, real session, events and output file if authorized | MOCK_VERIFIED · Claude adapter contract in focus.log. Requires entitlement, real environment and file. |
| LG-03 | Cloud agent given spec/template generates a **real project** and downloads a non-empty output file; no manually pasted prompts | MOCK_VERIFIED · wsl2.log and both engine evidence.json files. Source came from controlled fixtures. Requires distinct live authored projects and source inspection. |
| LG-04 | End-to-end Stage 1 → Stage 2 → actual portrait MP4 → storage → browser playback works; `ffprobe` report attached | LOCAL_VERIFIED for MP4 and preview, MOCK_VERIFIED upstream. manim/evidence.json. Live browser delivery unverified. |
| LG-05 | Hybrid render fallback works when managed sandbox lacks renderer dependencies; resulting project is repeatably renderable without agent | LOCAL_VERIFIED · replay.log, 30 fps opposite aspect ratios. Repeat with cloud-authored archives. |
| LG-06 | Fast/Balanced/Studio and overrides result in observable changes to configured renderer and provider payload (when supported) | OPEN · preset controls exist. Need applied setting comparison and provider receipts across presets. |
| LG-07 | Autopilot, with blank user topic, retrieves sourced candidates and delivers a genuine video for review | OPEN · test_phase_e_autopilot covers fixtures. Needs live sourced discovery through delivery. |
| LG-08 | Reviewer approves exact immutable version; revised or tampered metadata/file cannot publish; unauthorized reviewer blocked | OPEN for live acceptance · test_release_policy covers stale hash, roles, changed metadata, schedules and revision. |
| LG-09 | An authorized test-channel publish succeeds and actual platform post ID/URL is returned; if platform authorization is missing mark external blocker | BLOCKED_EXTERNAL · no authorized exact upload, account or platform receipt. |
| LG-10 | Restart worker during remote work; system reconciles remote session and resumes or marks recoverable failure without duplicate billable work | MOCK_VERIFIED · test_workspace_process_recovery and test_cp2_workspace_managed in focus.log. Need remote restart and metering proof. |
| LG-11 | Confirm isolated agent cannot access publishing secrets, host root, other tenants, or unapproved destinations | LOCAL_VERIFIED for motion and guest containers · dev3.log, wsl2.log, runsc.log and CP2_RUNTIME_VERIFICATION_2026-12-17.md. Hosted worker and cloud agent isolation open. |
| LG-12 | Connection list shows truthful provider readiness and unsupported controls; no mock providers presented as active | OPEN · final-test.log for browser controls and fixture capability checks. Live connection and unsupported-control audit outstanding. |
| LG-13 | Source code, media assets, versioned script, render settings, QA output and costs can be downloaded from library | OPEN · local archives and receipts in manim and remotion directories. Verify library download with live costs. |
| LG-14 | Publishing attempts have idempotency/reconciliation tests; no publication without an approved version | OPEN for live acceptance · test_phase_f_publishing and test_release_policy cover fixtures. Actual publication prohibited. |

### Product acceptance crosswalk on 18 December 2026

The AC identifiers above retain their original criteria. Test names below reference the Windows suite logs or the isolated WSL reruns in .studio-data/closure18. A local check provides partial evidence for its row. No row has hosted or live certification from this campaign.

| ID | Observed scope | Required evidence still missing |
|---|---|---|
| AC-01 | MOCK_VERIFIED wsl2.log and both selected-project.zip files | Authenticated cloud source generation from a real request |
| AC-02 | MOCK_VERIFIED test_phase_e_autopilot and graph autonomous fixture | Blank live discovery, source audit and final cut |
| AC-03 | OPEN Stage 1 fixtures in test_e2e_workflow | Two real independent research responses |
| AC-04 | MOCK_VERIFIED test_cp2_workspace_managed | OpenAI and Claude session, file transfer and usage receipts |
| AC-05 | LOCAL_VERIFIED rendering in wsl2.log with simulated upstream | Same uninterrupted flow with live services |
| AC-06 | LOCAL_VERIFIED replay.log and selected-qa.json settings | Live provider settings and cross-preset comparison |
| AC-07 | MOCK_VERIFIED final-test.log, stored preview digests | Live trace, progress and reconciled charges |
| AC-08 | MOCK_VERIFIED candidate lineage in both evidence.json files and test_release_policy | Real timestamped source revision and preservation assessment |
| AC-09 | LOCAL_VERIFIED test_release_policy, test_phase_f_publishing | Confirm enforcement on hosted destinations |
| AC-10 | BLOCKED_EXTERNAL no upload | Authorized OAuth destination and verified receipt |
| AC-11 | MOCK_VERIFIED test_phase_e_autopilot | Hosted schedule boundaries and overlapping triggers |
| AC-12 | LOCAL_VERIFIED dev3.log, wsl2.log, interrupt.log | Hosted adversarial checks and cloud tenant boundaries |
| AC-13 | MOCK_VERIFIED test_workspace_process_recovery and graph kill case | Live stage-by-stage interruption with billing reconciliation |
| AC-14 | LOCAL_VERIFIED selected-qa.json, rejected-qa.json and duration.log | Independent review of live AV outputs |
| AC-15 | OPEN local engine archives and evidence.json | Complete library export against live records |
| AC-16 | MOCK_VERIFIED duration.log, test_concurrency_and_finance | Metered invoice reconciliation and late usage |
| AC-17 | OPEN remotion probe and license switch | Deployment eligibility, content rights and platform review |
| AC-18 | LOCAL_VERIFIED final-test.log for covered browser flows | Full accessibility and hosted user journey audit |

Motion profiles operate on a complete timeline. A targeted source repair still renders the full composition. The fixture change alters color. A scripted worse assessment retains the first version. This does not demonstrate independent diagnosis or improvement. No new database migration was needed. Existing candidate records, job settings and billing ledger persist the additions. The timeline contract adds 1.1 for nonportrait outputs. Historical 1.0 remains supported.

Final local database evidence on 18 December 2026 is stable18.log (362 passed, 13 skipped) and sqlite.log (355 passed, 18 skipped). See project/VERIFICATION.md for environment and earlier failures. The 30 benchmark slots remain PENDING_HUMAN_EVALUATION. No launch gate is certified by these test totals.

AC-16 follow-up. caps.log verifies daily exposure across native review dispatch, midnight and invoice reconciliation using synthetic events. Live billing remains open.

AC-15 and LG-13 follow-up. LOCAL_VERIFIED evidence2.log and evidence-test.log cover the version export, source file integrity, version persistence, wrong-job rejection and mobile navigation. Actual invoice receipts remain external.

AC-14 offline human review tooling. ballot.log covers synthetic browser behavior only. No reviewers participated.

AC-12 follow-up. lifetime.log exercises mismatched file IDs, off-origin URIs, evaluator failure and unsuccessful deletion with simulated HTTP. Hosted evidence is pending.

AC-01, AC-05, AC-06, AC-14 and LG-03 through LG-06 follow-up. pinrun2.log and pin-proof/{manim,remotion}/evidence.json cover required runtimes on the graph under runsc. snapshot.log covers WebGL candidate and session export. native-flow2.log covers separate audio from the final mux, video windows and cleanup via simulated HTTP. All live experiments and independent assessments remain pending.

AC-12/13 gateway follow-up. wrapper.log verifies classification of nested timeout and transport failures offline. No remote tool was invoked.

### Latest zero-spend status, 18 December 2026

Superseding local test totals are closed-pg.log 372 passed and 13 skips, verified-sq.log 364 passed and 18 skips, both exit 0. See project/VERIFICATION.md for exact scope, regressions and reruns. The required-engine evidence ZIP and pin-proof directories preserve the two controlled graph fixtures. Native HTTP routing was exercised independently with the native Web Canvas fixture. No human rating, cloud execution, hosted deployment or live publishing result is inferred. LG-01 through LG-14 remain open for live acceptance.

### 2026-12-20 · Independent scene repair and crash cleanup verified locally

AC-05, AC-08, AC-12, AC-13 and LG-05, LG-10, LG-11. Windows Python 3.12 with STUDIO_NO_SPEND=1 and private WSL Ubuntu runsc. PYTHONPATH=backend;tests python .studio-data/closure18/wsl_pinned.py scn1 exited 0 with two passes in 314.60s (10 deselected). See .studio-data/scene-cleanup/scn1.log. Scripted agent repairs changed the first scene while both engines retained the second segment hash. Independent manifests permit visual reuse across preview and final revisions at matching settings. Old root-entry archives retain whole-project rendering. No cloud creative claim.

Alembic 0021_upload_cleanup adds the cleanup journal. Apply migrations before deploying the new worker. python -m pytest -q -ra --tb=short tests/test_upload_cleanup.py passed 5 in 9.07s (crash.log). Two real process exits used controlled HTTP. focus.log 62 passed and 3 skipped including PostgreSQL and standalone image checks. Provider retention and actual authenticated list/delete remain live gates. No provider calls or publication.

### 2026-12-20 · Fenced managed upload adoption and tested database upgrades

A worker crash before workspace receipts commit now leaves provisional tickets eligible for recovery after lease expiry. Committed tickets stay protected. See backend/studio/upload_cleanup.py and tests/test_upload_cleanup.py. No-spend suite target.log passed 115 with 3 skips before this refinement. Disposable PostgreSQL 18 and SQLite migration, restore, concurrency, scene and cleanup checks passed 26 in pg.log. The second isolated graph trial scn2 stopped at Remotion runtime discovery. Increased Docker runtime discovery timeout from five to fifteen seconds without bypassing runsc. Repeat verification in progress. Local only, no provider calls, deployment, or publication.

### 2026-12-20 · Crash recovery and integrated offline regression passed

In STUDIO_NO_SPEND=1 the SQLite and disposable PostgreSQL 18 suite passed 128 with 2 standalone runtime skips (139.67s, .studio-data/scene-cleanup/last.log). It ran python -m pytest -v -ra --tb=short tests/test_upload_cleanup.py tests/test_scene_motion.py tests/test_cp2_workspace_service.py tests/test_migrations.py tests/test_phase_h_i_j_ops.py tests/test_concurrency_and_finance.py tests/test_providers.py tests/test_multiplatform_delivery.py tests/test_hybrid_timeline.py tests/test_phase_b_coding_lifecycle.py tests/test_cp2_workspace_managed.py tests/test_cp2_evaluation.py tests/test_workspace_process_recovery.py tests/test_cp2_graph.py::test_cp2_graph_end_to_end[native] tests/test_cp2_runtimes.py tests/test_licensed_coding_assets.py tests/test_no_spend.py. After adding paginated OpenAI and Claude discovery cases, python -m pytest -q --tb=short tests/test_upload_cleanup.py passed 10 in 10.91s (recovery.log). HTTP was simulated. Manim project replay reused both clips and passed full decode (first.log). See operations/RUNBOOK.md for migration, worker and retention instructions. Live provider verification remains outstanding.

### 2026-12-20 · Both scene repair graphs and saved archives verified under runsc

The isolated rerun supersedes the discovery timeout in scn2. STUDIO_NO_SPEND=1, PYTHONPATH=backend;tests. From .studio-data/closure18 scripts, python wsl_pinned.py scn3 ran both managed motion graph cases (2 passed, 10 deselected in 322.67s). python standalone-scenes.py standalone ran the two standalone image checks skipped in last.log (2 passed, 9 deselected in 18.12s). python extract-scenes.py scn3 verified all four MP4 digests and full decodes. python replay-scenes.py scn3 verified two cache hits per selected project and full decode. Sample sheets inspected. .studio-data/scene-cleanup/verification.zip passed CRC and byte comparison for all 23 entries. The agents, critics and provider endpoints were test fixtures. Production credentials, independent human evaluation, hosted deployment and approved publication remain unverified. No remote submission, merge or production migration performed.

### 2026-12-20 · Final acceptance audit baseline

Review started from c7d7263 plus 195 pre-existing workspace changes. Preserve all work. Original campaign sections 1–12, LG-01 through LG-14 and AC-01 through AC-18 apply. Audit found retained candidate validation covered MP4 and agent source but omitted the replay ZIP and review report. Evidence lacked turn and checkpoint lineage. Offline benchmark accepted arbitrary bytes if their hashes matched. STUDIO_NO_SPEND=1. Web build passed with existing chunk warning and Vitest passed 24. Full regression and browser verification in progress.

### 2026-12-20 · Validated retained output bindings and paired review protocol

Evidence 1.1 adds version-scoped run, session, turn and checkpoint records and scene hashes. Candidate restoration checks replay ZIP, captions, QA, thumbnail and render manifest against review-time hashes. A tamper test rejected a modified replay ZIP. Benchmark verification decodes both streams, checks profile and source, rechecks the private register and computes the preregistered majority per pair. No real votes. .studio-data/final-audit/changed.log passed 4 with python -m pytest -v --tb=short tests/test_matched_benchmark.py tests/test_cp2_graph.py::test_cp2_graph_end_to_end[worse_repair] tests/test_cp2_graph.py::test_cp2_graph_end_to_end[native]. pg.log passed 32 on the targeted database, concurrency, cleanup, motion, worse_repair and WebGL run. Docker Desktop needed a restart after WSL startup timed out. Web npm run build, npm run test:unit and npm run test passed (24 unit and 22 browser cases). Full SQLite run continues.

### 2026-12-20 · Scoped speech regeneration and renderer crash recovery

Graph 3 checkpoints separate paid speech targets from all scene targets. Linux broker entry points use studio.socket_owner to guard against stale sockets, live duplicates and unrelated files. wsl -d Ubuntu --exec env PYTHONPATH=backend PYTHONDONTWRITEBYTECODE=1 python3 tests/test_socket_owner.py passed a real hard-exit and restart (socket.log). Initial WSL import needed Pillow, resolved by placing the dependency-free helper at studio package level. extra.log passed 19 with real local MinIO, isolated timed media uploads, repair targeting and voice tests. pg2.log had one connection failure on first database startup. Waiting for pg_isready on TCP before both PostgreSQL phase A and G tests passed 2 in pg3.log. docker compose config -q and docker compose -f compose.yaml -f infra/compose.motion.yaml config -q passed with AVS_MOTION_SOCKET_DIRECTORY=/run/avs-motion for the overlay. No hosted deployment. Fresh collection has 406 cases including three added after the full run began. Supplemental runs must cover these and environment skips.

### 2026-12-20 · Recovered synchronized browser exports after cancellation

Full-suite local rehearsal export failed. Three original retries reproduced the WebM failure under concurrent rendering. Decoder recovery alone still left two exports outside the existing 400 ms end-time tolerance. Priming a silent audio source and waiting for the actual Web Audio clock before recording passed three consecutive python -m pytest -q --tb=short tests/test_local_rehearsal_browser.py runs (warm1–3.log). FFprobe observed first audio PTS 40, 31 and 34 ms. Added a start PTS assertion for both streams. Recheck pending. Pinned runsc audit20.log passed both real graphs with scene hash assertions in 397.55s. replay.log shows both project ZIPs reused all cuts and fully decoded. Linux dev.log passed 25 covering guest containment, development, runtime adapters and real offline renderers. No live cloud testing.

### 2026-12-20 · Verified bounded repair decisions and the rebuilt client

Graph 3 defaults now skip findings below confidence 0.5 and require full A/V review, a serious finding and confidence 0.8 for full restructuring guidance. These are uncalibrated defaults. A higher score cannot promote an overlapping unresolved targeted serious finding. Archive snapshots include selection reasons and targeted criteria. python -m pytest -v --tb=short tests/test_cp2_evaluation.py tests/test_cp2_graph.py::test_cp2_graph_end_to_end[worse_repair] tests/test_cp2_graph.py::test_cp2_graph_end_to_end[native] passed 26 (selector.log). Fresh collection now 407. Client build, strengthened local rehearsal, 24 unit and 22 Playwright checks passed in rebuild, rehearsal-final, last-test-unit and last-test logs. Full run reconciliation pending.

### 2026-12-21 · Final offline audit reconciled 407 Python cases across environments

See project/FINAL_OFFLINE_AUDIT.md and .studio-data/final-audit/coverage.json for AC-01–18 and LG-01–14. Base c7d7263 plus existing uncommitted work. No merge or deployment. Long run 384 passed, 18 skipped, 1 local rehearsal failure. All skips, the fixed failure and four added cases have passing supplemental results. Fresh 21 December repeat passed 47 in 49.46s (confirm.log). Web build, 24 unit and 22 Playwright tests, Ruff, git diff --check and both Compose validations passed. No paid requests or approval to publish. Live authoring, autonomous repair quality, authenticated cleanup, independent reviewers, licensing, hosted operation and approved publication remain external gates. Retain the no-spend lock until authorized. Apply Alembic 0021_upload_cleanup on deployment.

### 2026-12-21 · Motion deadline survived hard supervisor exits for both engines

AC-12/13 and LG-10/11. Motion attempt leases and a guest PID 1 timeout now guard Manim and Remotion. STUDIO_NO_SPEND=1, AVS_TEST_MOTION_GUARD=1, reviewed local images, private WSL gVisor. python -u -m pytest -v --tb=short tests/test_motion_guard.py passed both test_deadline_survives_hard_exit cases in .studio-data/guard/real.log. A Windows test harness import conflict was resolved before running the cases. Concurrent cleanup and workflow checks in progress. No production deployment, credentials or paid calls.

### 2026-12-21 · Both motion safeguards implemented and verified locally. Hosted checks pending

AC-12/13, LG-10/11. Updated project/SANDBOX_AND_PRODUCTION_READINESS.md Sections 6–7 and operations/RUNBOOK.md. No database migration for these safeguards. Keep broker leases private and persistent per engine. STUDIO_NO_SPEND=1 and AVS_TEST_MOTION_GUARD=1 with reviewed local images on private WSL runsc. python -u -m pytest -v -ra --tb=short tests/test_motion_guard.py tests/test_cp2_runtimes.py tests/test_scene_motion.py tests/test_render_service.py tests/test_workspace_process_recovery.py tests/test_no_spend.py passed 51, skipped Unix directory permissions on Windows. Native Linux python3 .studio-data/guard/linux.py verified permission refusal, live locks, abandoned recovery and wrong-label protection for both images. Separate 10-case guard run passed. Four independent deadline trials exited at 12.09–12.21s. python .studio-data/closure18/guard_wsl.py guard1 passed both graph cases, 10 deselected, in 300.08s. Ruff and git diff --check passed. Evidence .studio-data/guard/sandbox-verification.zip. No remaining test containers or active motion leases. No merge, hosting, live provider calls or publication. Actual host and cloud-authored job verification remain open.
