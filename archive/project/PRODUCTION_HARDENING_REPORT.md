# AVS production hardening engineering report

## 1. Executive summary

The remediation binds quoted production to an effective configuration and a single reservation, requires ownership and explicit approval for user skills, and limits publication retries to recoverable remote state. Delivery preparation now runs through a durable worker operation. The local stack can start and serve the UI and API. Public production remains **not ready**. The Compose worker has neither isolated rendering capability available, and live provider and publishing gates require approved accounts and spending.

## 2. Initial findings and remediation matrix

| Finding | Root cause | Affected implementation | Severity | Verified failure path or defensive check | Fix and evidence status |
|---|---|---|---|---|---|
| Quote and job could disagree | Admission compared the supplied hash to the quote without hashing the effective job inputs | `workflow.py`, `finance.py`, quote and video routes | Critical | Admission code review and rejection assertions for changed topic, duration, provider models, reasoning, targets, voice and ceiling | Versioned shared resolver and consumed quote. Local regression suite exercises ownership, matching hold and replay |
| Job and reservation could disagree | Existing quote holds were attached before verifying amount and scope | `finance.py`, `workflow.py` | Critical | Reservation invariant, mismatch and PostgreSQL capacity tests | Integer micro-USD hold validation, workspace locking and authorized ledger changes |
| Private skill namespace was shared | Workspace slug lookup did not prove object ownership | `skills_service.py`, `skills_registry.py`, `skills_routes.py`, `0012_skill_security.py` | Critical | Same-workspace owner and producer regression | Owner-aware personal namespace and explicit team permission |
| Flagged skills were eligible | Health of the archive was conflated with approval of the instructions | Skills service, registry, job admission and agent runtime | Critical | Pending and revoked versions refused and the immutable pinned hash retained | Explicit hash-specific reviews, quarantined flagged versions and runtime eligibility checks |
| Missing publication receipt could trigger a fresh upload | Variant retry had a generic queued fallback and Instagram did not persist publish intent | `publication_policy.py`, release routes, `instagram.py`, `youtube.py` | Critical | Lost Instagram response and missing YouTube receipt regressions | Common retry policy and durable Instagram intent. YouTube resumes the existing URI or checks a known ID |
| Active delivery could accept changed metadata | Generic PATCH skipped the active dispatch check and workers consumed current variant fields | Delivery routes and release guards | Critical | Active metadata mutation returns conflict while the same release finishes in the fixture | Frozen release identity and durable revision conflict |
| External work held transactions open | Delivery adaptation and YouTube calls were inside write sessions. Direct clip poll, download and media validation shared a write session | Delivery worker, YouTube worker, `video_gen_service.py` | High | Real media fixture and mocked vendor-boundary tests with transaction scope reviewed | Claim, execute, fenced finalization. Remaining lock-scope items below |
| Delivery GET created records and incomplete sets could remain stuck | Reads materialized a set and existence of a set short-circuited all preparation | Delivery routes and worker | High | Empty GET returns zero sets, explicit recovery prepares three separately traceable variants | Read-only GET, durable recovery, reuse by render fingerprint |
| Late charges and confidence were misleading | Cap attribution used reservation creation. Confidence was inferred from arbitrary job counts | `finance.py`, usage UI | High | Midnight, late invoice, duplicate settlement and quote history checks | UTC charging periods, open commitments, observational forecast evaluation |
| YouTube occupied memory proportional to video size | Each chunk loaded the complete immutable MP4 | `youtube.py` | High | Exact chunk, tampered bytes, and final-response-loss assertions | Full hash with bounded buffers, then stream the bounded selected chunk to the existing session |
| Protected exporter tests were stale | Five tests called a historical tracked-only API | `tests/test_source_export.py`, README | Baseline test failure | Independent baseline had five signature failures | Fixture tests the supplied owner's ZIP behavior without touching either protected script |

## 3. Final architecture

A new quote uses `avs.production-plan/1`. The plan includes owner and scope, resolved inputs, model policy, voice configuration, reference and skill hashes, target profiles and account identity, execution settings, and ceiling. The quote binds that digest and the effective price snapshot. Submit and re-resolve within the workspace transaction before reserving or queueing. Identical idempotent replay returns the existing job. Explicitly authorized preflight holds are consumed once, and unused expired holds are released on the next reservation transaction. The direct job and scheduled-rule entry points retain their existing inline ceiling authorization.

Publication dispatch retains the original approved asset, version, account and remote identity, metadata digest, and schedule in `avs.publication-release/1` for new releases. A delivery set records the immutable media per target. An outbox operation holds delivery preparation intent while the renderer and media probe work outside database writes.

## 4. Changed files

- Financial admission and contracts. `backend/studio/workflow.py`, `finance.py`, `api.py`, `contracts.py`, `routes.py`, `platform_routes.py`, and `contracts/OPENAPI_ENDPOINTS.md`.
- Skills and LangGraph. `skills_service.py`, `skills_registry.py`, `skills_routes.py`, `agents/runtime.py`, `agents/graphs/production.py`, `agents/services/run_manager.py`, and `agents/specialists/video_coder.py`.
- Release, clips and delivery. `publication_policy.py`, `delivery.py`, `youtube.py`, `instagram.py`, `video_gen_service.py`, `worker.py`, and `timeline.py`.
- Packaging and persistence. `media/sandbox_runner.py`, `pyproject.toml`, `db.py`, `migrations/env.py`, and revisions 0012 and 0013.
- Frontend and regressions. `web/src/{api,app,production,review,skills,usage}`, `web/tests/control-room.spec.ts`, and backend finance, skill, publication, delivery, recovery and source-export tests.

These changes are in the existing dirty `main` checkout. Existing user changes and untracked source remain in place.

## 5. Database changes

`0012_skill_security` adds separate unique indexes for personal owner/slug and team workspace/slug. Former automatic approvals require review. Its downgrade refuses ambiguous duplicate slugs before altering indexes. It does not automatically restore trust to old packages. SQLite batch changes validate foreign keys before committing. `0013_publication_snapshot` adds a nullable release snapshot compatible with historical publications. New code validates snapshot fields at use. Existing version and artifact immutability triggers remain in force. Prefer a code rollback with a compatibility assessment over a destructive schema downgrade.

## 6. Security fixes

Producers can use their own active, approved personal skills. Team changes are administrator-only. Administrators have an explicit audited security-review capability for private submissions. That capability grants no general personal package mutation or download. The checks follow OWASP object-level authorization and retain the Agent Skills package format. Flags require a corrected version before approval. Existing jobs retain pinned provenance, and new specialist work checks role, compatible provider, immutable hash, and current approval. Script files remain inventory and export data. Normal workspace job and provenance responses omit raw skill instructions. [OWASP object-level authorization](https://api-security.owasp.org/editions/2023/en/0xa1-broken-object-level-authorization/) · [Agent Skills specification](https://agentskills.io/specification)

## 7. Financial fixes

Admission and hold consumption are serialized using PostgreSQL workspace locks. Workspace day-level exposure includes canonical billable events for the UTC usage day and open reservation balances, including commitments dating from prior days. Settlement updates the existing event and appends a movement for a changed amount. An unchanged invoice replay leaves the reconciliation version unchanged. Existing uncertain external operations can keep the hold open after a terminal job state. Retry recommits released headroom under current budgets. Quoted revisions require explicit additional authorization. Older revision requests retain compatibility with their configured revision amount.

Forecast ranges are heuristic or disclose unknown tariff components. Recent quotes with eligible reconciled provider events can be compared with recorded costs. The usage dashboard exposes sample count, range coverage and mean absolute error where available. Observational comparisons do not change quote confidence.

## 8. Publishing reliability

Both retry APIs share one policy. A confirmed remote ID is checked for processing. A YouTube resumable receipt is queried for the acknowledged offset. An Instagram container can continue before publish intent has been saved. With an unresolved publish intent or an unusable receipt the publication requires channel reconciliation. Instagram saves intent before `media_publish`. YouTube initializes and uploads outside write sessions and uses a claim token at finalization. The verified provider behavior uses fixture HTTP responses. These paths do not claim exactly-once remote publishing. [YouTube resumable protocol](https://developers.google.com/youtube/data/guides/using_resumable_upload_protocol) · [Instagram media publishing reference](https://developers.facebook.com/docs/graph-api/reference/shadow-ig-user/media_publish/)

## 9. Video delivery and recovery

In the local authored-source fixture, Instagram Reels and YouTube Shorts share the SHA-256 of a 1080×1920 H.264 MP4. Standard YouTube has a different SHA-256 and a 1920×1080 H.264 MP4, reflowed from the source rather than stretched. The fixtures passed faststart, full FFmpeg decode, and independent FFprobe inspection. The portrait fixture has SHA-256 `f27f43b36ff89b90e0450df92df6800fe5a7b72eb2d9fcfb347a9b034a145514`. The landscape fixture has SHA-256 `09c3a324e42a4f5b156186570ce2b260f5947400958de1ae7b055ba102cc2c62`. These fixtures deliberately omit narration. Separate local media tests exercise audio QA.

Delivery GET is read-only. Recovery queues the active version and reuses existing passing render hashes when filling missing outputs. Recovered variants get independent approval. A failed platform QA result is still blocked, and a corrected video version remains necessary for unfixable QA failures.

## 10. LangGraph recovery

Existing production and editing graphs remain the entry points. Completed specialist operations use their saved response. Dispatching or unknown operations require reconciliation, and quote-specific budget and skill checks gate new work. Prior unversioned jobs retain their specialist prompt identity for checkpoint replay. Local manual and scheduled-autopilot graph tests use injected provider responses and real media rendering. No external agent session, source download, or ingestion was authorized for this remediation.

## 11. Frontend

The creator must recalculate a stale quote after a previously quoted configuration changes. The skill library shows review and quarantine state. The job review screen exposes delivery preparation or recovery, and a revision shows an additional budget input. The responsive browser suite covers the existing mobile review and delivery flows. The web build reports a bundle-size advisory.

## 12. Verification

- Baseline `.venv\Scripts\python.exe -m pytest -q -ra` returned 106 passed, 5 failed and 6 skipped in 430.38 seconds. The five failures were stale ZIP API assumptions. Two skips required PostgreSQL and four required Docker isolation.
- Baseline `npm.cmd exec -- playwright test` from `web` returned 22 passed in 35.1 seconds.
- `uv lock --check --offline`, Ruff on changed implementation files, and `git diff --check` passed. The built Python wheel contains `studio/media/web_render_runner.mjs`. Including the protected `compress.py` in Ruff reports its pre-existing unused local variable (F841).
- Full backend command `.venv\Scripts\python.exe -m pytest -q -ra --tb=short` with `STUDIO_TEST_POSTGRES_DSN=postgresql+psycopg://avs_test@127.0.0.1:55439/avs_final`, `AVS_TEST_REFERENCE_CONTAINER=1` and `STUDIO_PYTHON_SANDBOX_IMAGE=sha256:290949d026aef1532aeed08a6312ec9cdf8e10354b765f14593ce1abcaf50f6c` returned 119 passed in 492.21 seconds with zero skips. Focused runs for changes made while the full suite was running returned finance 6 passed in 6.39 seconds, publication workers 12 passed in 28.73 seconds, and paid-review permission and budget 2 passed in 13.73 seconds.
- A full backend run after the initial remediation, with PostgreSQL configured, returned 113 passed and 4 Docker skips in 479.80 seconds. Two later combined runs exposed specific regressions in scene regeneration's reservation and the project-budget error response. Both regressions passed after correction in the final combined suite.
- `pytest -q tests/test_references.py --tb=short` with the installed pinned Linux sandbox image and `AVS_TEST_REFERENCE_CONTAINER=1` returned 7 passed in 18.64 seconds.
- `pytest -q tests/test_multiplatform_delivery.py --tb=short` returned 1 passed in 21.31 seconds, using queued delivery preparation and testing active metadata protection.
- A later two-test run performed independent SQLite writes inside the mocked YouTube initialization and upload and inside the real source-reflow render. Both tests passed in 25.65 seconds.
- `pytest -q tests/test_video_generation.py tests/test_ai_editor.py --tb=short` after fenced direct clip I/O returned 4 passed in 73.06 seconds.
- The web build passed TypeScript and Vite. `npm.cmd exec -- playwright test` returned 22 passed in 35.5 seconds, including stale-quote recalculation. After requiring production permission for paid review revisions, the build passed again and the focused mobile-review and multi-platform quote tests returned 2 passed in 8.0 seconds. Typecheck and the quote test also passed after showing the exact authorization amount.
- Compose `config --quiet`, `up -d --build --wait`, API readiness through the web proxy and a restart of the local worker and publisher passed with credentials disabled. Migration reached 0013. Worker renderer probe returned FFmpeg available, Node and Playwright absent, and both isolated renderer capabilities false. Compose health alone is insufficient for production readiness.
- `pg_dump --format=custom` and `pg_restore --exit-on-error` restored a disposable PostgreSQL snapshot to a new test database at revision 0013. In a follow-up restore seeded by the PostgreSQL concurrency suite, the source and restore both reported three jobs, three reservations totaling 3,000,000 micro-USD, and three movements at revision 0013. That finance suite returned six passed in 7.79 seconds. Combined database/media recovery and point-in-time recovery remain open.

## 13. External gates

| Gate | Status | Evidence or requirement |
|---|---|---|
| LG-01 and LG-02 | BLOCKED_EXTERNAL | Authorized OpenAI Agents and Anthropic Managed Agents entitlement checks, session IDs and provider event traces are required |
| LG-03 and LG-04 | BLOCKED_EXTERNAL | Live source authoring, project download and inspected MP4 in one job are required |
| LG-05 | PARTIAL | Local authored-source reflow and isolated reference ingestion passed. The shipped Compose worker reports both isolated renderers unavailable |
| LG-06 | PARTIAL | Local preset tests ran. Live selected provider settings remain unverified |
| LG-07 | PARTIAL | Scheduled workflow fixture exists and uses real local media. Live sourced autopilot and remote authorship remain unverified |
| LG-08 | LOCAL_VERIFIED | Asset, metadata and account approval checks, revision revocation and active delivery protection have local coverage |
| LG-09 | BLOCKED_EXTERNAL | Approved OAuth test accounts, app scopes and actual Instagram/YouTube publication are required |
| LG-10 | PARTIAL | Fixture recovery and operation replay. Live provider acceptance and restart reconciliation remain unverified |
| LG-11 | PARTIAL | Isolated reference decoder checks and local tenant isolation. Production renderer and external sandbox isolation require validation |
| LG-12 | PARTIAL | API exposes runtime readiness locally. Provider connection entitlements require live verification |
| LG-13 | PARTIAL | Local source and MP4 artifacts match. Full live library export evidence remains open |
| LG-14 | LOCAL_VERIFIED | Isolated publication receipt, replay and approval checks |
| Stock Compose isolated renderer | FAILED | The worker has FFmpeg but no sandboxed renderer configured |
| Live proof | BLOCKED_EXTERNAL | Live paid operations, channel mutation, and public deployment require separate authorization |

No gate reached LIVE_VERIFIED during this run.

## 14. Remaining limitations

- The Python wheel packages the JS runner but still needs an approved Chromium/Playwright or Python isolation runtime to process generated source. The existing sandbox is required for untrusted code. [Playwright container isolation guidance](https://playwright.dev/docs/docker)
- A remote publish without a usable receipt may need manual channel verification. AVS does not automatically discover or attach an uncertain post.
- Remaining non-production-wide transaction and accounting coverage includes the hybrid editor, some legacy rendering and speech paths, and invoice-driven reconciliation of provider operations. The late-charge test verifies first-recorded usage-day behavior, not arbitrary historical backdating or invoice correction workflows.
- Delivery failures during a hard process termination can leave unreferenced stored files. The claim expires and retry can recover the logical set. General object-store garbage collection and combined backup validation remain open.
- Quoted LangGraph overrides, provider billing variances, and service-tier cost precision retain forecast uncertainty. Public throughput and concurrency settings have not been load-qualified.

## 15. Deployment recommendation

**Ready for local development and internal fixture testing. Not ready for public production.** The next release gate is a provider-authorized, isolated deployment with a qualified render worker, approved spending, and disposable publishing destinations. Run manual and autopilot source-authored jobs and inspect each artifact and charge before enabling unattended operation.

## 16. Protected files

| File | Original SHA-256 | Final SHA-256 |
|---|---|---|
| `compress.py` | `4E65AB90BFA76D5DA54D5B5CC54D6738111BD2D99F8F887E2D0FE212428CF70C` | `4E65AB90BFA76D5DA54D5B5CC54D6738111BD2D99F8F887E2D0FE212428CF70C` |
| `compress.bat` | `7A8B85282EB1CF4ECB8167B3ED4AD5F6C02C5A95B84692DCB4EB27E38917AD58` | `7A8B85282EB1CF4ECB8167B3ED4AD5F6C02C5A95B84692DCB4EB27E38917AD58` |
