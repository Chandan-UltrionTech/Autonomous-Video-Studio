# AVS production completion and deployment validation

14 December 2026

## Executive summary

The Compose deployment now has a dedicated authored-source renderer. Both
startup probes ran on the regular Compose stack and the worker connected to
the renderer. The first deployed media fixture found a missing schema in
the installed package. The packaging fix makes the video project, video
specification, timeline, and edit-plan validators use the same canonical
schemas in a checkout and in the installed wheel. An empty Compose pricing
override now uses the built-in model rate catalog under strict pricing.

The deployed worker produced three narrated source-authored fixtures, and a
coordinated PostgreSQL and media snapshot restored into a fresh Compose
project. The renderer and backup procedure reached `LOCAL_VERIFIED` for the
recorded fixtures. AVS is `READY_FOR_INTERNAL_TESTING`. Public production
remains `BLOCKED_EXTERNAL` and the open local work below remains in scope.

## Deployment and security

PostgreSQL remains the authority for jobs, budgets, approval and publication
intent. The API and production worker use the media volume and communicate
with the renderer through a Unix socket. The publisher retains a read-only
media mount. The renderer has no network, database connection, API keys,
application media volume, or Docker socket. Chromium runs with its sandbox
enabled. Python uses a separate seccomp filter after the namespace mounts.
CPU, memory, process count, temporary storage, transfer sizes and deadlines
are bounded. The Compose worker checks renderer readiness independently from
the API and database check. A dedicated deployment host and security review
are still required before accepting arbitrary third-party workloads.

- `compose.yaml`, `infra/render.Dockerfile`, `infra/render-seccomp.json` and
  `Dockerfile` package and provision the execution boundary.
- `render_service.py` and `render_socket.py` implement the disposable
  profiles and bounded exchange specified in [the sandbox protocol](../contracts/RENDER_SANDBOX.md).
- `sandbox_runner.py`, `project_python.py` and `web_render_runner.mjs`
  route source execution through the boundary. Python frame projects must
  produce the requested dimensions. Render manifests identify where the
  source executed.
- `contracts.py`, `manifest.py`, `story.py`, `timeline.py`,
  `editor_service.py` and `pyproject.toml` make schema loading independent
  of the source-tree layout.

The staging release retains the existing LangGraph checkpoints, quote
and reservation rules, immutable delivery versions, personal skill approval,
YouTube resumable uploads and Instagram publish intent. The creator's ZIP
scripts were preserved.

## External-provider and publication gates

| Capability | Status | Access required |
| --- | --- | --- |
| Managed source authorship, usage and billing | BLOCKED_EXTERNAL | An authorized OpenAI Agents or Claude Managed Agents project with confirmed entitlement, available funding, the exact approved model and reasoning setting, and owner-approved spending for each live test. Include a provider with usable operation IDs or usage exports. |
| Live sourced autopilot and speech | BLOCKED_EXTERNAL | Workspace research and speech credentials with a separate approved spending ceiling and test schedule. |
| Instagram Reels | BLOCKED_EXTERNAL | An owned professional test account, scoped Meta app OAuth, an HTTPS media URL reachable by Meta, and explicit permission to publish to the designated account. |
| YouTube Shorts | BLOCKED_EXTERNAL | An owned test channel, upload and inspection OAuth permissions, private visibility, and explicit authorization for the test upload. |
| Public launch | BLOCKED_EXTERNAL | Live source-to-MP4 and verified channel receipts, production isolation review, load qualification and operating procedures. |

The OpenAI session limit is best effort and recorded spending can lag.
Claude exposes per-session usage and list cost. Actual invoice reconciliation
still needs account-level evidence. [OpenAI session budgets](https://developers.openai.com/api/docs/guides/agents-api/sessions/manage) ·
[OpenAI usage](https://developers.openai.com/api/docs/guides/agents-api/observability) ·
[Claude session usage](https://platform.claude.com/docs/en/managed-agents/session-observability)

YouTube resumes the existing upload after checking its receipt and
acknowledged offset. Meta creates and checks a container before publication.
An ambiguous acceptance remains a reconciliation case. This run has no remote
post IDs or channel state changes. [YouTube resumable uploads](https://developers.google.com/youtube/data/guides/using_resumable_upload_protocol) ·
[YouTube upload endpoint](https://developers.google.com/youtube/data/reference/rest/v3/videos/insert) ·
[Meta publishing](https://developers.facebook.com/documentation/instagram-platform/content-publishing)

## Recovery, capacity and operations

`operations/compose_backup.py` takes a coordinated PostgreSQL and media
snapshot while application services are stopped, validates checksums and
archive paths, and restores only into an empty deployment. The restore leaves
workers stopped so operators can reconcile remote operations before enabling
dispatch. See the [operator runbook](../operations/RUNBOOK.md).

The restore drill matched the persisted video, project, manifest and caption
hashes to the restored database rows for job
`cc1a6fc1-6e0a-438f-b1f0-0cb549819998`, version
`c76a505b-f6a7-4839-89e5-e8974039983e`, at revision
`0013_publication_snapshot`. The small fixture snapshot took 2.9 seconds
to write and 4.4 seconds to restore after the new database was healthy.
These are fixture timings. The drill left production and publication
dispatch stopped in the restored project.

One renderer execution slot is configured. The bounded resource settings
describe the deployment policy. A production throughput or concurrency
limit requires measured load qualification.
Short 1920×1080 Python fixture batches completed at one, two, and four
concurrent submissions. Batch times were 8.04, 2.83, and 13.33 seconds while
the deployment fixture suite was active. One Docker resource observation
under fixture traffic showed 187.24% CPU, 263.8 MiB and 92 processes. The
tests captured queue behavior and a point-in-time sample.

## Media proof

The regular Compose worker ran `quality/prove_compose_renderer.py` with the
isolated service. The recorded outputs contain H.264/yuv420p at 12 fps and
AAC at 48 kHz. Audio and video each run for three seconds. FFmpeg decoded
every stream, found no black frames in its analysis, and measured a peak
of −1.3 dBFS. eSpeak completed the line before the silent tail. The source
repositioned the pulse diagram for widescreen. Representative frames showed
the heading and visual clear of the edges. The exported WebVTT text was
checked separately.

| Engine and size | Job identifier | MP4 SHA-256 |
| --- | --- | --- |
| Chromium 1080×1920 | `1bdb5800-594d-409e-9725-13b46d70030f` | `b54c19719ce3de38a8707bbe4ea61d15c5df5bef27b9c9f9bf8b55a7638e7583` |
| Chromium 1920×1080 | `74d3489f-2c12-4fbe-9c4d-2754373dca04` | `752f707d5ecdd552d3d2529fc61d27a7b492e1bff99051d7a4caf21c9399a528` |
| Python 1920×1080 | `e867c968-f150-4b76-a88f-8d799c38967a` | `53cb1d4c14c1add6597dfb0cd0b15fdbb9c30537d72ade866a17ec9f41a0781a` |

The desktop evidence directory `compose-media-proof` contains each MP4,
both source archives, the original production manifest, render provenance,
captions, thumbnail and structured QA. The original authored ZIP for the two
Chromium outputs uses identical source bytes.

## Local deployment and rollback

Configure a PostgreSQL password and Fernet key through the approved
deployment configuration. Run `docker compose up -d --build --wait`, confirm
`/api/v1/health/render` and `/api/v1/health/ready`, then follow the
[CEO walkthrough](CEO_DEMO_GUIDE.md). Pause scheduling and publishing before
rolling back an application deployment. Use the prior compatible image
against an unchanged schema, or restore the matching database and media
snapshot into a fresh project. Reconcile remote effects against the provider
before starting any restored dispatch service.

## Verification summary

| Suite or action | Observed result |
| --- | --- |
| Original backend suite with the Linux reference Docker image | 117 passed, 2 PostgreSQL skips |
| PostgreSQL finance/concurrency and migration suites in dedicated databases | 6 passed and 2 passed |
| Renderer protocol and selected source validation tests | 10 passed, 1 deselected |
| Renderer and default-pricing regressions | 8 passed |
| Browser suite and web build | 22 passed. Build succeeded with a 528.22 kB bundle advisory |
| Final Compose build, migration, renderer readiness and service restart | Passed |
| Deployed source and audio fixtures | 3 passed, 0 failed after fixture correction |
| Deployed manual, autopilot, checkpoint recovery, delivery and reference tests | 11 passed in 92.07 seconds with fixture providers and real media |
| Coordinated backup and restoration | Fixture job, version and all four registered artifacts matched |

The deployed workflow tests first found the blank pricing override. The
rerun used an explicit empty JSON object in its fixture process, with strict
pricing still enabled. The installed-package regression verifies the default
empty string produces the same result. The fixture workspaces used SQLite
inside the regular worker. PostgreSQL concurrency, migrations and recovery
were exercised separately.

## Acceptance matrix

| Journey | Result |
| --- | --- |
| A. Manual video production | Deployed LangGraph fixture passed with plan review, source rendering and output review. Live managed provider proof remains blocked. |
| B. Multiple social outputs | Deployed delivery fixture passed compatible-media reuse and independent target handling. Live publish remains blocked. |
| C. Different dimensions | Verified native-resolution output and source layout reflow across both ratios. |
| D. Audio | Local narration, AAC, WebVTT, duration match and full decode passed. Live speech and production-grade creative review remain open. |
| E. User skills | Original local backend suite covered personal skill ownership and approval. An authorized live scripted-skill run remains open. |
| F. Financial authorization | Original fixture and disposable PostgreSQL tests passed. Real invoices and billing corrections remain open. |
| G. LangGraph recovery | Deployed checkpoint fixture reused completed specialists. Renderer/worker service restart passed separately. A hard kill at every stage remains open. |
| H. Publishing partial failure | Original local suite covered partial failure and resumable protocol fixtures. Remote lost-response and reconciliation remain open. |
| I. Scheduled autopilot | Deployed fixture passed sourced topic, duplicate trigger and review status. Live research and remote authorship remain blocked. |
| J. Tenant security | Deployed reference and manual workflow tenant checks passed. Production-host security review remains open. |
| K. Deployment | Regular Compose renderer and worker passed both execution profiles. |
| L. Combined recovery | Disposable restore matched a job and four database-referenced artifacts. A restore of in-flight provider and publishing receipts remains open. |
| M. Concurrency | PostgreSQL concurrency and short render bursts passed. Sustained end-to-end load qualification remains open. |
| N. Frontend | The 22 browser fixture tests and build passed. That suite used fixture API responses. |
| O. Live providers | BLOCKED_EXTERNAL. See the access checklist above. |

Local evidence advances LG-05 and supports LG-06, LG-08, LG-11 through
LG-14. LG-01 through LG-04, LG-07, LG-09 and LG-10 still require the
authorized provider and channel conditions recorded above. The local
fixture results do not discharge live gates.

Both protected scripts were byte-identical to the start of the task.
`compress.py` retained SHA-256
`4E65AB90BFA76D5DA54D5B5CC54D6738111BD2D99F8F887E2D0FE212428CF70C`.
`compress.bat` retained SHA-256
`7A8B85282EB1CF4ECB8167B3ED4AD5F6C02C5A95B84692DCB4EB27E38917AD58`.

## Known unfinished local work

Full completion still requires sustained production load tests, provider
invoice ingestion, crash-safe orphan media cleanup, the remaining
hybrid-editor and legacy speech transaction changes, and the unverified
recovery and launch scenarios identified above. Exact fixture evidence
appears in [verification](VERIFICATION.md).
