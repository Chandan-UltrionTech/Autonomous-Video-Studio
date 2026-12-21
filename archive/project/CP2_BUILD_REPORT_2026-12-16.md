# AVS Creative Production 2.0 | Engineering report

**16 December 2026 · Local Windows workspace · Graph 3.0.0 · Schema 0020_cp2_foundations**

**Current development budget is USD 0.** The owner is building the product before funding live services. No paid probe is pending. Continue with local engineering and isolated tests. Revisit paid work only when the owner explicitly reopens funding and authorizes a specific scope. This is a project instruction. It does not change runtime billing settings or prevent a separately configured application from spending money.

## 1. What works today

AVS can take a controlled test job through concept selection, a coding session, executable source collection, local rendering, review and delivery to the human review queue. Director mode can pause for a concept choice and resume. A repair can produce a valid but inferior video and AVS can retain the stronger original. The tests exercise real storage, database transactions, browser rendering and media decoding. Controlled provider responses supply the creative decisions and source in these runs.

The most important unresolved question is whether a real remote video coding agent can use the supplied files and skills effectively, make a good creative decision after previewing its work, and deliver a better film after critique at an acceptable cost. The current evidence cannot answer that question.

| Area | Evidence available | Decision |
|---|---|---|
| Implementation | Graph 3 integrates managed sessions, approved assets and tools, experiments, audio, review and repair | Continue building locally |
| Local verification | Both database suites passed, plus focused regressions, browser tests and a restore rehearsal | Suitable for continued development |
| Live providers | Controlled HTTP responses and an in-process MCP server | Provider behavior and actual charges unverified |
| Hosted operation | Local Docker, PostgreSQL and MinIO | No hosted deployment or production isolation proof |
| Creative acceptance | Test media, defect fixtures and controlled reviewer responses | No eligible live comparisons or human ballots |
| Publication | Simulated ambiguous receipt handled without a second publish | No live publication or channel verification |

## 2. Where this cycle began

The checkout already contained uncommitted work. It included schema 0020, graph registration, workspace drivers, storage and compound manifests, skill execution, review contracts, an audio timeline, runtime adapters and development images. A prior local skill demonstration and Manim tests were already documented. This report separates that foundation from the integration, fixes and tests performed during this cycle. Git's overall diff also contains earlier work and screenshots, so its file and line counts cannot be attributed to this cycle.

The original failures and gaps determined the order of work. PostgreSQL blocked a destructive operation earlier than the test expected. Graph 3 still used the legacy inline coding transport. A successful upload could be mistaken for asset use. The product also needed a governed remote tool path, recoverable experiments, audio and repair integration, visible creative decisions and better failure evidence.

## 3. Implementation by workstream

### Database regression and migration safety

PostgreSQL rejected TRUNCATE on library_versions because asset_version_components references it. That check runs before the immutability trigger in this case. I adjusted tests/test_migrations.py to recognize the specific foreign-key rejection as well as the existing trigger rejection. An arbitrary database error does not satisfy the test. The database guard stayed in place. No migration was needed for this fix.

The first PostgreSQL-enabled rerun passed 305 tests with six skips. The expanded runs appear below. I replaced the pending result in [VERIFICATION.md](VERIFICATION.md).

### W01 and W04 · Isolation and general skills

The existing guest and skill modules provide isolated execution, approved skill versions, dependency checks, revocation and evidence of generated files. I exercised these through the local test configuration and tracked their limits. The inherited skill demonstration used a pinned starfield script and fixture scene source. The revoked or incompatible skill test permitted zero guest calls.

The available Docker environment supports trusted test code under runc. Production isolation still needs a Linux engine with runsc registered. Do not run untrusted generated projects under the trusted test override. A live coding agent choosing a general skill and using its output remains unverified.

### W02 and W06 · Managed coding, recovery and evidence of use

1. Graph 3 managed OpenAI and Claude jobs enter workspace/production.py from the video coding specialist. Older graphs retain their earlier route. The managed route currently handles a full project, with scene-specific repair instructions. It does not parallelize separate managed scene sessions.
2. AVS prepares authorized source files and exact library versions with their dependency closure. The provider receives file IDs or resource mounts and a manifest. Large files can travel outside the inline prompt.
3. The normal two-turn path requests a source archive, production manifest and preview JPEG, followed by a refined deliverable. Each turn has a separate output directory. A one-turn policy requests a final package directly. Collecting a preview file alone cannot establish that a model understood it.
4. Tool requests pass through the gateway. The service checks the active job, attempt and lease before accepting work. An uncertain remote submission requires reconciliation before another potentially billable create.
5. The service records collection separately from completion. Portable output checkpoints persist in blob storage. Replay verifies content hashes and can recover after local turn files disappear.
6. If a session expires during refinement, one replacement can restore the source archive when the policy permits a third turn and prior spend is known and affordable. Used tool calls and spend are carried forward. Unknown costs or insufficient allowance stop this recovery path.
7. A trusted browser runner records hashes of resources it served successfully. The mixer supplies evidence for stems with samples. AVS joins these hashes to transfers only after successful source and render checks. A receipt shows a resource read or a mixed stem. It cannot establish artistic relevance, visibility throughout the film or the model's reasoning.

**Compound test.** A character version referenced SVG geometry, a JSON rig and a dependent WAV larger than 384 KiB. Only the SVG was read by the browser. The rig and WAV stayed uncredited. This is positive evidence for matching a resource and negative evidence against counting attachment alone. A separate mixer test covers audio evidence. The live large-WAV requirement remains open.

Key files under backend/studio include agents/specialists/video_coder.py, agents/services/licensed_assets.py, workspace/production.py, workspace/service.py, workspace/managed.py, production_assets/library.py, media/web_render_runner.mjs and media/sandbox_runner.py.

### W03 · MCP and the tool gateway

I pinned the official MCP Python SDK at 1.30.0 in pyproject.toml and uv.lock. The read-only client uses Streamable HTTP over the acquisition transport with destination checks, IP pinning, time limits, a 1 MiB response bound, and rejection of redirects and encoded responses. The gateway retains credentials. Returned tool text is marked untrusted and known token values are redacted.

The job pins approved definitions for its workspace. Discovery fingerprints the endpoint and tool definition. A changed or missing tool returns to review. External schema references are rejected to prevent separate network fetches during validation. The gateway checks current authorization before replaying a cached call ID.

An in-process FastMCP server exercised changed definitions, hostile text, cross-workspace access, timeout, revocation and duplicate calls. The tool suite passed 29 tests. Approval and provisioning remain operator responsibilities. No live third-party MCP service was certified.

Key files include tools/mcp_client.py, tools/gateway.py, workflow.py and tests/test_cp2_tools.py.

### W05 · Compound library

The existing versioned library gained stronger production integration. Job creation records specific version IDs. Dependency checks cover workspace ownership, rights, expiry and quarantine before use. The production page exposes version, rights and compatibility information. The local storage tests include an S3-compatible MinIO service. Actual hosted bucket permissions and recovery remain untested.

### W07 and W08 · Concepts, director mode and experiments

Graph 3 can present alternatives, record a selection, consult on runtime feasibility and pass the chosen concept onward. Director mode ties a choice to the current set of alternatives and resumes the waiting graph. The controlled test demonstrates that an independent assessment can change the selection.

The new optional experiment tests whether a long opening caption fits a two-line layout. The local Pillow check uses one experiment at most. Fast mode, openings under 28 characters, a disabled parallel allowance or insufficient budget headroom skip it. Each transition commits independently so a restart can resume the existing experiment.

PLANNED → RESERVED → RUNNING → VERIFIED → EVALUATED → SELECTED or REJECTED

The test proves durable execution and a consistent rejected result after restart. The current prototype measures text fit. It does not compare full animated treatments or establish audience preference.

### W09 · Audio and rendering runtimes

I connected measured speech spans and cue fingerprints to audio planning and mixing. Targeted narration repair can preserve unaffected stems. The mixer checks speech hashes, records mixed audio evidence and compares measured music onsets with scene starts. Timing measurements can flag problems. They cannot judge expressiveness.

The catalog worker acquires reviewed, hash-pinned WAV recordings via the protected acquisition path. The catalog is scoped by workspace and records role, source, rights and provenance. It accepts licensed recordings and already-generated recordings. It does not call a paid generation service. The fixture exercised music and effects acquisition and reuse. An actual reviewed catalog is still needed for real productions.

I assembled the pinned Three.js and GSAP files from available archives and set the Windows user variable STUDIO_WEBGL_VENDOR_DIR to the repository's .studio-data/avs-cp2-runtime-libraries/vendor directory. Existing worker shells need a restart to inherit it. The configured probe verified the lock and file hashes. Local Manim rendering passed. Remotion remains gated pending licensing.

Key files include agents/specialists/audio_director.py, media/audio_timeline.py, media/catalog_audio.py, media/sandbox_runner.py and runtime_adapters.py.

### W10 · Review, repairs and candidate selection

The evaluation node uses available budget and preserves a final-render reserve before planning repairs. Findings guide scene selection and repair type. AVS verifies the retained candidate's identity and hashes before final delivery. A two-candidate test rendered a worse valid revision and confirmed that the original video hash survived.

The technical layer covers a black opening, an intentional static hold, an off-time cue, clipping, expected speech during silence and a repeated scene. These are controlled measurement fixtures. Detection of every defect directly from arbitrary footage remains unproven, especially repeated-frame sequences and actual cue offsets. Frame-only review carries a coverage limitation. Native audiovisual evaluation still needs a funded provider run.

Key files include agents/graphs/cp2_nodes.py, agents/graphs/production.py, evaluation/technical.py and evaluation/selection.py.

### W11 · Product interface and retry behavior

The production page now shows concept choices, runtime plan, candidate evidence, review coverage and limitations, plus compound asset information. The API exposes selected CP2 fields through an allowlist. The director choice is scoped to the workspace and the current concept digest. The browser stores a discovery request key before sending the first POST and reuses it for one retry after a lost response.

Key files include backend/studio/agent_routes.py, backend/studio/projections.py, web/src/features/production/CreativeDecisions.tsx, VideoProductionPage.tsx, web/src/lib/api-client.ts and web/tests/control-room.spec.ts. Shared behavior is documented in contracts/CONTRACTS.md, OPENAPI_ENDPOINTS.md and RENDER_SANDBOX.md.

### W12 and W13 · Hosting, publication and creative acceptance

No deployment, platform publication, paid call, reset, commit or push was performed. No human ratings were generated. Hosted operation, live publication, a fresh Lake Magadi run, the five-category pilot and the matched 30-generation blind benchmark remain separate future decisions.

## 4. Failure and recovery evidence

The following tests injected failures at application boundaries. Counts are per test. Dollar amounts represented by test budgets are simulated. Publication was exercised through a controlled provider. No platform received a post.

| Failure | Regression | Expected evidence |
|---|---|---|
| Lost initial discovery POST response | web/tests/control-room.spec.ts, lost discovery POST | 2 HTTP attempts with 1 pre-saved key. The API enforces per-actor idempotency. |
| Lost managed create response | test_cp2_workspace_managed.py, test_openai_lost_create_response_reconciles_by_metadata | 1 POST, recover the session by metadata. No match pauses for reconciliation. |
| Poll disconnect, interrupted collection, object storage outage | test_cp2_workspace_service.py, test_managed_production_checkpoint_and_replay | 1 interruption at each boundary, 1 session create, 2 turns, 1 WAV upload. COLLECTING persists through failed storage. |
| Interrupted file upload, lease fence changes | test_interrupted_upload_and_lease_loss_never_submit | 2 upload attempts, 0 saved receipts, 0 turns. |
| Expired sandbox | test_expired_workspace_restores_checkpoint_once | 2 sessions, 3 submissions including expired refinement, 5 retained output checkpoints, restored allowance 80 of 100 cents after 20 cents used. |
| Missing dependency and revoked skill | test_cp2_guest_skills.py, test_skill_dependency_mismatch_and_revocation_block_execution | 0 guest calls allowed. |
| Interrupted renderer, critic and final assembly | test_cp2_graph.py, faults | 2 attempts at each injected function, 1 coding session, 2 turns, 1 delivered version, settlement within reservation. |
| Worse valid repair | test_cp2_graph.py, worse_repair | 2 reviews, 2 candidates, original video SHA-256 retained. |
| Interrupted experiment | test_prototype_restarts_at_durable_state_and_respects_reserve | 0 experiments without headroom, 1 after restart, stable rejected result. |
| Ambiguous publication | test_instagram.py, test_lost_instagram_publish_receipt_requires_channel_reconciliation | 1 publish call, no blind repost. |
| Database restore | backup-41889d60 | One quiescent PostgreSQL snapshot and matching object tree. Restored 920-byte source archive matched SHA-256 a099c058984e6bc2ac3679157af89361aadf4a995f15cb94873c655c6e5d6825. |

The renderer interruption test raises a controlled error. It does not kill a worker process. A poll disconnect does not reproduce every possible live network failure. The storage rehearsal used a quiescent snapshot. An active failover or a restore while writes are in flight still needs separate testing.

## 5. Verification record

| Run | Result | Evidence under .studio-data/cp2-final |
|---|---|---|
| PostgreSQL-enabled full suite | 319 passed, 6 skipped in 27m 10s | [final-pg.log](../.studio-data/cp2-final/final-pg.log) |
| SQLite full suite | 314 passed, 11 skipped in 25m 49s | [final-sqlite.log](../.studio-data/cp2-final/final-sqlite.log) |
| Focused tests after final edits | 69 passed in 2m 55s | [latest.log](../.studio-data/cp2-final/latest.log) |
| Compound graph regression | 1 passed, 5 deselected in 21.74s | [compound.log](../.studio-data/cp2-final/compound.log) |
| Ruff and Node syntax | Passed | Commands below |
| TypeScript and Vite | Passed with a chunk-size warning | [recheck-build.log](../.studio-data/cp2-final/recheck-build.log) |
| Vitest | 11 files, 24 tests passed | [final-vitest.log](../.studio-data/cp2-final/final-vitest.log) |
| Playwright | 20 passed in 1.3 minutes | [final-playwright.log](../.studio-data/cp2-final/final-playwright.log) |
| Alembic | Clean on SQLite, PostgreSQL and restored PostgreSQL | [Verification record](VERIFICATION.md) |
| PostgreSQL plus object files | Restored the matching 920-byte archive and verified its digest | [Backup directory](../.studio-data/cp2-final/backup-41889d60/) |

The suites overlap. Adding their pass counts would overstate coverage. Both full runs started before the last job-binding, browser receipt and schema edits. The 69-test run covers those areas. A full rerun on a frozen final tree is still useful before release.

Six skips in the PostgreSQL-enabled run concern the runsc development environment, an approved development toolchain and four approved reference-container cases. SQLite additionally skips five PostgreSQL-dependent cases covering concurrency, migration, reliability, comparison and restore.

The coordinated restore used disposable databases avs_canary_41889d60 and avs_verified_41889d60. I took a pg_dump custom-format snapshot, copied the matching object directory, restored into a fresh database with pg_restore --exit-on-error, ran Alembic checks and compared the restored object against the original bytes and SHA-256. The local PostgreSQL service was left available on loopback port 55471. Retained artifacts and databases use local disk space.

[Exact PowerShell commands, environment variables, image digests and restore script](VERIFICATION.md#reproduction-commands-for-the-december-16-run) are recorded together. The opt-in trusted runc variables are for isolated test fixtures only. Repeating the backup script creates new disposable databases. Evidence files under .studio-data are local and may be absent in another checkout.

## 6. What the sample video demonstrates

[Play the MP4](../.studio-data/cp2-final/fixture-inspection/video.mp4) or [inspect sampled frames](../.studio-data/cp2-final/fixture-inspection/samples.png). A controlled source project renders a yellow pulsing circle on a dark background. The file contains six seconds of H.264 video at 720 by 1280, 144 frames at 24 fps, with a six-second AAC track. The QA file records passed and authored_source_verified as true. The source came from a fixture. The retained clip and the later compound regression are separate runs.

The QA record also flags three issues. Narration lasts one second in a six-second scene. Speech is estimated at ten words per second. Extended silence follows. Those warnings make this a useful engineering sample and a poor creative showcase.

| Retained local artifact | SHA-256 |
|---|---|
| [agent_project.zip](../.studio-data/cp2-final/fixture-inspection/agent_project.zip) | `a099c058984e6bc2ac3679157af89361aadf4a995f15cb94873c655c6e5d6825` |
| [production-manifest.json](../.studio-data/cp2-final/fixture-inspection/production-manifest.json) | `19b0953cc1018f8fd814d4770368c19cbc71bd1ee467bdaa087274bebac70c4d` |
| [project.zip](../.studio-data/cp2-final/fixture-inspection/project.zip) | `7d7ca0b6c26da095cdee8cf7cb843650e9a6ce563859723881c322cf9baee2e8` |
| [review_qa.json](../.studio-data/cp2-final/fixture-inspection/review_qa.json) | `25d9258249b056ab40eb0092332ec40069f0628dcfa90b66540158f8639ce518` |
| [samples.png](../.studio-data/cp2-final/fixture-inspection/samples.png) | `0348b72c8022c504d2bc65de3f39bb28e9af34f04c0b194bfd9572a3c59d5132` |
| [video.mp4](../.studio-data/cp2-final/fixture-inspection/video.mp4) | `6a2a522dc1baf905bd1ee59ee93ae5382d9347d3169a914b0fcdf39a1edde8ff` |

## 7. Recommended work while the budget is zero

These are proposed next steps. They have not been implemented in this reporting pass.

| Priority | Work on existing local resources | Evidence that would close the task |
|---|---|---|
| 1 | Add an explicit local no-spend mode that denies billable dispatch before a request leaves AVS | Test every provider entry point, including retries and autopilot, with a network trap and assert zero outgoing paid requests |
| 2 | Expand the compound fixture to use a rig for animation and a large WAV in the final mix | Match source hashes with browser reads and mixed samples, verify a deliberate change in output, retain an unused control |
| 3 | Generate small, original offline clips with known defects and measure them from decoded media | Detect repeat sequences and misplaced cues, avoid flagging deliberate holds, show exact time ranges and scene IDs |
| 4 | Improve audio pacing on a local sample using existing approved recordings | Review actual speech duration, quiet intervals, onset offsets and an audible before-and-after export |
| 5 | Exercise worker termination and recovery on disposable local jobs | Kill an isolated test worker at named boundaries, restart it and verify one final version with no duplicate submissions |
| 6 | Run the full suites on a stable checkout and test local user journeys | Archive results for manual and autopilot flows with transparent fixture labels and no external delivery |
| 7 | Prepare the future creative evaluation without generating paid videos | Freeze prompts, matching rules and anonymous review forms. Keep ballot tables empty until real reviewers participate |

If an existing Linux host becomes available at no cost, verify runsc separately. Keep the isolation check open until then. There is no reason to rent infrastructure to continue the local tasks above.

## 8. Deferred work and handoff

There is no active request for funding, credentials or purchasing. If the owner later chooses to reopen live testing, first obtain a fresh price estimate, establish an enforceable spend limit and confirm provider access and isolation. The first live probe should trace a large WAV and a compound asset, general skill use, preview and continuation, executable source, offline final render, native critique, targeted repair and cost receipts. A future probe would have its own scope. It would not authorize a pilot, benchmark, deployment or publication.

Project records are [current work](CURRENT_WORK.md), [handoff](CURRENT_HANDOFF.md), [machine-readable state](PROJECT_STATE.yaml), [verification](VERIFICATION.md) and [W01-W13 traceability](CREATIVE_TRACEABILITY.md). This report and the funding instruction are documentation updates. No application code or runtime billing controls changed during this reporting pass.
