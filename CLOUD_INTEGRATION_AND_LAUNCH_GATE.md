# CLOUD INTEGRATION & LAUNCH GATE — MANDATORY

## Crucial correction — cloud agent code AUTHORSHIP must be proven
A cloud session ID and MP4 can exist even if the cloud agent only wrote `composition.json` and a backend hardcoded renderer drew the video. That is NOT this product. For every cloud execution gate require **source ZIP with job-specific executable video code authored/modified by VIDEO CODING AGENT**, plus observed execution of this very project (in-cloud or isolated renderer) and real MP4. `quality/DYNAMIC_VIDEO_E2E_PROOF.md` DG-01…DG-10 adds mandatory verification. See `ROLE_GLOSSARY.md`. This section supersedes older “template primitives” or JSON-only interpretations.


**Project:** Autonomous Video Studio  
**Document status:** Binding implementation and acceptance requirements  
**Checked against official platform documentation:** 2026-12-11  
**Read order:** `AGENTS.md` → `GOAL.md` → `START_HERE.md` → **this file** → remaining PRD/architecture/contracts.  
**Scope policy:** Build the full product. The *order of validation* below is not permission to shrink, split, or postpone the required product.

## 0. Why this file exists

The sponsor expects a working system **by the following morning**. The preceding spec pack described the components correctly, but successful API calls and actual playable/publishable videos are not guaranteed by documentation alone. This file closes the critical implementation ambiguities raised during design:

1. Can our own website genuinely connect to Codex Cloud / Claude Code cloud, and by what authenticated mechanism?
2. Do the consumer web services and subscriptions provide the same access or billing as programmable APIs?
3. Can either managed agent receive the full screenplay/project, execute code, return project artifacts and an actual MP4?
4. What happens when a cloud sandbox cannot render or its environment expires?
5. Can users control **real** generation speed, render quality, cost and concurrency from the UI?
6. What verifies that a video is complete, reproducible and safe to put in the review queue?
7. Can manual and autonomous creation run without IDE interaction or prompt copy/paste?
8. Can publication occur only after an authorized human approves the exact artifact and metadata?
9. What evidence must exist before anyone calls the product working tomorrow morning?

**Binding rule:** The complete website, visually convincing UI, code generation success message, or mock connector **never substitutes** for real acceptance evidence.

## 1. Product identity and consumer-vs-API separation

The words *Codex Cloud* and *Claude Code cloud* are easy to confuse with the programmatic backends required by this application.

| User-facing capability | Primary programmable connector | Additional supported execution mode | Do not assume |
|---|---|---|---|
| Codex-class remote coding | **OpenAI Agents API** (managed Codex harness) | Codex SDK / headless CLI on a **separate restricted worker** | Access to the Codex web product grants the same API entitlement, credits or usage cap. |
| Claude-class remote coding | **Anthropic Claude Managed Agents API** | Claude Agent SDK / headless CLI on a **separate restricted worker** | Claude Code web subscription equals Managed Agents API authorization/billing. |
| Research/creative writing | OpenAI Responses API, Anthropic Messages API, Gemini API through schema-safe adapters | Human brief; automated research pipeline | The coding-agent API should be used for every research request. |
| Rendering | Validated renderer project, Remotion/FFmpeg or the supplied working project | Managed agent renders **if tested** | Agent code generation guarantees that Chromium/FFmpeg, GPU, codec, fonts or memory are sufficient in a sandbox. |
| Publishing | YouTube/Meta APIs or a connected publishing provider such as Postiz | Platform-specific schedulers where supported | An API key replaces platform OAuth, professional-account eligibility or app review. |

Every connector must be real, separately testable and capability-gated. Display **Disconnected**, **Permission required**, **Unsupported**, **Connected but unverified**, **Ready** or **Temporarily failing**, not an undifferentiated green check.

**Mandatory first action:** Run genuine capability/access probes *using authorized credentials supplied through a secure secret mechanism*. If remote API entitlement is unavailable, record `BLOCKED_EXTERNAL` with actionable details; use an authorized local/owned worker adapter where available, but **never claim the unavailable managed provider works**.

## 2. Required cloud session lifecycle: OpenAI Agents API

Official starting points:
- https://developers.openai.com/api/docs/guides/agents-api/overview
- https://developers.openai.com/api/docs/guides/agents-api/quickstart
- https://developers.openai.com/api/docs/guides/agents-api/sessions
- https://developers.openai.com/api/docs/guides/agents-api/environments/openai-hosted

Implement a backend adapter with the following workflow (derive exact request/SDK syntax from the installed current SDK and official reference; do not treat this as copy/paste code):

1. Validate OpenAI Platform API key, project entitlement, the model ID actually accessible to the account, and scopes `api.agents.read`, `api.agents.write`, `api.responses.write`. Official REST requests use `OpenAI-Beta: agents=v1`; the supported SDK handles this.
2. Prepare a suitable `openai_hosted` sandbox or authorized self-hosted equivalent. Confirm CPU/memory, Node/Python/toolchain, any required Chromium/FFmpeg/system fonts, network policy and permitted dependencies. Do not send publishing OAuth secrets into the sandbox.
3. Supply an immutable `VideoSpec`, `director_brief.md`, assets and a pinned version of the previously successful video template (via supported session file APIs). Set a correlation ID in application-owned state.
4. Create a managed agent session and start work. Persist `provider=openai_agents_api`, remote `session_id`, environment ID when available, job/version IDs, sanitized input hash and creation timestamps **before** treating the job as underway.
5. Stream session events; reconnect/reconcile after worker or network restart. The API runs asynchronously; losing a stream is not proof the job stopped. Use server-side progress based on actual events, not fabricated percentages.
6. Require output manifest, source project archive and either a rendered MP4 or declared **render-required** result. Published outputs should be written under `/workspace/outputs/`; retrieve them with the supported artifact/file APIs when the turn completes.
7. Validate bytes, checksums, media properties and artifact versions; copy all required assets to app-owned durable storage. Do not depend on the live sandbox remaining available.
8. Support revision by creating a new immutable video version and continuing/resuming a session only when supported, otherwise a new session with previous artifacts as inputs.
9. Apply bounded timeouts/cost limits. Cancellation, session deletion and stopping a stream have distinct semantics; implement and test them individually.

**Watch-outs:** Managed sandbox resources are finite. The official hosted environment currently documents separate `small`, `medium`, `large` sizes and sandbox expiry conditions. A cloud environment is not a guaranteed production video-render server; route output code to your isolated renderer if needed. Verify per-artifact size limits and handle oversized output through app-owned storage/render worker rather than pretending it uploaded.

## 3. Required cloud session lifecycle: Claude Managed Agents

Official starting points:
- https://platform.claude.com/docs/en/managed-agents/overview
- https://platform.claude.com/docs/en/managed-agents/quickstart
- https://platform.claude.com/docs/en/managed-agents/sessions
- https://platform.claude.com/docs/en/managed-agents/files
- https://platform.claude.com/docs/en/managed-agents/session-operations

Implement a second adapter with the **same local interface and results**, but honor Anthropic-specific semantics:

1. Validate Anthropic Console API key and **Managed Agents** entitlement/region; official Managed Agents documentation uses the beta header `managed-agents-2026-04-01` for relevant requests.
2. Create or select authorized **agent configuration** and **environment**; persist their IDs and versions.
3. Upload immutable input files via Files API; mount them as session resources at documented paths. Session input files are located beneath `/mnt/session/uploads/`.
4. Create a session with agent ID and environment ID; send a `user.message` event (or use documented `initial_events`). Capture remote session ID before processing asynchronous events.
5. Process the event stream with reconnect/reconciliation. **A session becoming `idle` alone is not necessarily proof that a workflow has finished.** Use final outcome, run status and required artifact checks.
6. Have the agent place new final outputs under `/mnt/session/outputs/`. Use session-scoped Files API listing and file downloads; allow short eventual-consistency retries for newly written outputs.
7. Validate complete files, project archives, manifests and MP4 exactly as with OpenAI. Persist them to application storage; never rely on the remote sandbox as permanent storage.
8. Expose only genuine capabilities (for instance session cancellation/revision/speed controls may differ), and record what is unsupported.

**Watch-outs:** Managed Agents beta eligibility, session resources, output timing and billing can differ from Claude Code web. Never implement the Claude connector by secretly driving a user’s Claude web UI through browser clicks.

## 4. Mandatory backend provider contract

All Stage 2 adapters implement these logical operations; exact method names can differ internally:

```python
class ProductionProvider(Protocol):
    async def probe(self, connection) -> CapabilityReport: ...
    async def prepare(self, job, spec, template, assets) -> PreparedJob: ...
    async def submit(self, prepared) -> RemoteExecution: ...
    async def reconcile(self, remote_id) -> ExecutionSnapshot: ...
    async def events(self, remote_id, cursor=None): ...
    async def collect_artifacts(self, remote_id) -> ArtifactManifest: ...
    async def request_revision(self, remote_id, revision_spec) -> RemoteExecution: ...
    async def cancel(self, remote_id) -> OperationResult: ...
```

`CapabilityReport` must declare which operations are actually supported, including shell, filesystem, artifact export, streaming, resume, revision, cancellation, cost accounting, model/reasoning controls, sandbox sizes and render availability. `RemoteExecution` must expose an immutable app job ID plus provider session ID. `ArtifactManifest` must include filename, logical type, bytes, SHA256, source/version provenance and storage URI. The app uses typed failures; do not swallow exceptions and mark success.

**Provider switch policy:** A user-selected provider must execute for real or show an explicit blockage. `Auto` may choose another permitted provider based on tested readiness, cost and capability, but must record the **resolved provider**. Never silently route an explicitly selected Claude job through OpenAI or vice versa. Failed session retries must not automatically trigger duplicate billable remote jobs.

## 5. Video generation must prove the MP4 is genuine

Cloud coding produces **code/assets**; video rendering produces the **final video**. The orchestrator must treat them as separate measurable outputs even when they happen in one managed sandbox.

**Two valid execution arrangements:**
- **Cloud complete:** cloud agent writes code and renders video, publishes `video.mp4` plus project and manifest artifacts. Enable only after that provider/template combination passes a real render smoke test.
- **Hybrid (recommended reliability baseline):** agent generates code/assets, isolated deterministic renderer processes the files on our worker with pinned Node/Remotion/Chromium/FFmpeg/fonts and returns `video.mp4`. This is not a downgrade: it allows consistent presets, concurrency, repair and repro.

**Store for every video version:** validated spec JSON; research sources and claim notes; final creative brief; generation provider/model; remote session IDs; source code; `package-lock.json`/dependency versions; templates version; all image/audio/font assets or licensed references; timeline; render config; video checksum; QA report; approval record; publication metadata. `Re-render` must work from these assets **without calling the coding model again** when no creative change is required.

**Technical QA before review:** file is nonempty and `ffprobe` succeeds; video stream is present; expected portrait orientation, resolution, FPS and codec are verified; audio stream is present if specified; duration is within configured tolerance; no severe corruption, unacceptable black frames, large silent intervals, cropped safe-zone captions or missing assets. Content-quality and factual checks provide warnings; a human still reviews the final video.

**Sandbox isolation:** generated code is untrusted even if produced by a trusted model. No host filesystem mount with secrets, no production OAuth tokens, no shared cloud credentials, no unrestricted network by default, no sibling-job filesystem visibility. Enforce compute quota, process duration, disk quota and download limits. License music, images, fonts and character assets; preserve attribution if required.

## 6. Real speed, quality and cost controls

A single decorative "faster" slider does not meet requirements. UI and API must expose, persist, apply and verify these *separate* dimensions:

| Control | Applies to | Verification |
|---|---|---|
| Queue priority / max parallel jobs | Orchestrator | Actual worker scheduling records and concurrency logs |
| Research depth / source budget | Stage 1 | Number and quality of retrieved/verifiable sources; usage logs |
| Model selection / supported reasoning / service tier | Stage 1 or Stage 2 | Provider request payload, response metadata, capability report |
| Agent attempts / time budget / spending limit | Stage 2 | Attempts, wall time, vendor usage and total job costs |
| Scene count / complexity / visual style | VideoSpec and templates | Actual authored scene spec and known-good template version |
| Output duration / aspect / resolution / FPS | Renderer | `ffprobe` output matches requested settings |
| Renderer concurrency / output codec / bitrate or CRF | Render worker | Render logs and resulting media properties |
| Per-provider availability and Auto routing | Connection registry | Selected **resolved** provider ID and failover decision evidence |

Provide **Fast**, **Balanced**, **Studio** presets as policy bundles, plus advanced overrides. A preset cannot guarantee an absolute generation time. If a setting is unsupported by the chosen provider, disable it or explain the alternative. Estimate time only from observed history and label it an estimate. Distinguish agent elapsed time from render elapsed time.

## 7. Manual and autonomous operation use exactly the same pipeline

Manual request: topic/genre/style/duration/provider selection → research dossier → `VideoSpec` + director brief → Stage 2 → rendering → QA → review.

Autopilot: scheduled discovery → real trends/news/YouTube or eligible data sources → freshness/deduplication/source validation → selected topic with evidence → **same** research/`VideoSpec`/Stage 2/rendering/QA/review pipeline.

**Autopilot does not bypass approval.** Support schedule/timezone, trigger now, pause, number of videos/day, subject exclusions, audience, language, source diversity, cost and quota caps. Show what made a topic trend, why it was selected and what was actually verified. A source's existence is not evidence that every claim in a generated script is true.

## 8. Approval and publishing: irreversible actions require strict authorization

- Reviewers must see actual MP4 playback, facts/sources, subtitles/caption, title, destination accounts and an accurate cost summary.
- `Approve` binds `(workspace_id, artifact_sha256, metadata_sha256, destination_account_ids, reviewer_id)`; changing any of these invalidates the approval. Require an authenticated, authorized reviewer.
- `Request revision` creates a new version; old approval never carries over. Allow timestamp/scene feedback and preserve revision history.
- Publishing service operates in a separate credential boundary; coding agents cannot call publishing providers.
- YouTube uses authorized OAuth and official upload API; Instagram requires eligible professional account/permissions and a suitable hosting/publicly retrievable video URL per selected API; Postiz needs a real configured connection.
- `Publish` happens only after a version-specific approval. Use persistent outbox, unique publish idempotency keys, upstream reconciliation after ambiguous network failures, and real remote post IDs/URLs. Never fake public post URLs.
- When OAuth/app review prevents testing, label that connector `BLOCKED_EXTERNAL` rather than `PASS` or `Ready`.

## 9. Connection/installation preflight (for implementers)

Record actual status in `project/PROJECT_STATE.yaml` and `project/VERIFICATION.md`:

| Check | Required result/evidence |
|---|---|
| OpenAI Platform access | API key loaded from secure backend; permission and tiny session test |
| Anthropic Managed Agents access | Separate Anthropic key/entitlement, agent/environment, tiny session test |
| Working code-to-video baseline | A previously successful source project from user if supplied, otherwise a generated original template; command to render it |
| Runtime | Docker or equivalent isolation, pinned Node/Python, FFmpeg/ffprobe, Chromium and fonts |
| Storage | Persistent file/object store, download, checksum and preview endpoint |
| Research API | Verified provider, source URL capture and schema validation |
| Publishing | OAuth app registrations, callback URLs and authorized **test** accounts |
| Cost/license | Model API billing, agent/container rate, media rights and Remotion commercial-license eligibility checked |
| Secrets | Backend secret store; no secrets in repo, app frontend or agent sandbox |

If any item is absent, do not ask for credentials in public chat, logs or source control. Tell the owner **which secret/scope/approval** is missing and how to provision it securely. Continue independent unblocked work, but never claim untested external integration complete.

## 10. Non-negotiable launch tests — executable evidence, not claims

Run these against the actual deployed application or named local test environment and link concrete results in `project/VERIFICATION.md`. Use `PASS`, `FAIL`, or `BLOCKED_EXTERNAL`; mock-only tests are separately marked `MOCK_ONLY` and are never acceptance proof.

| Gate | Pass evidence |
|---|---|
| LG-01 | API endpoint tests OpenAI key and really creates a session; store remote session ID/event trace |
| LG-02 | API endpoint tests Claude Managed Agents entitlement, real session, events and output file if authorized |
| LG-03 | Cloud agent given spec/template generates a **real project** and downloads a non-empty output file; no manually pasted prompts |
| LG-04 | End-to-end Stage 1 → Stage 2 → actual portrait MP4 → storage → browser playback works; `ffprobe` report attached |
| LG-05 | Hybrid render fallback works when managed sandbox lacks renderer dependencies; resulting project is repeatably renderable without agent |
| LG-06 | Fast/Balanced/Studio and overrides result in observable changes to configured renderer and provider payload (when supported) |
| LG-07 | Autopilot, with blank user topic, retrieves sourced candidates and delivers a genuine video for review |
| LG-08 | Reviewer approves exact immutable version; revised or tampered metadata/file cannot publish; unauthorized reviewer blocked |
| LG-09 | An authorized test-channel publish succeeds and actual platform post ID/URL is returned; if platform authorization is missing mark external blocker |
| LG-10 | Restart worker during remote work; system reconciles remote session and resumes or marks recoverable failure without duplicate billable work |
| LG-11 | Confirm isolated agent cannot access publishing secrets, host root, other tenants, or unapproved destinations |
| LG-12 | Connection list shows truthful provider readiness and unsupported controls; no mock providers presented as active |
| LG-13 | Source code, media assets, versioned script, render settings, QA output and costs can be downloaded from library |
| LG-14 | Publishing attempts have idempotency/reconciliation tests; no publication without an approved version |

**Launch declaration:**
- `WORKING_END_TO_END` is permissible only when LG-04, LG-07, LG-08, LG-09 and LG-14 pass with real evidence and at least one real cloud-production connector passes LG-01 or LG-02 plus LG-03. Security must pass LG-11.
- `PARTIALLY_WORKING` must state exactly what works, which connector is unavailable, and whether publication has been verified.
- `SPEC_COMPLETE` means documents exist; `IMPLEMENTED_UNVERIFIED` means code exists. Neither means the product works.
- The full requested scope remains the target regardless of current status. Never conceal an external account blocker or substitute fake data to meet the deadline.

## 11. Diagnostic decision table for the overnight build

| Symptom | Required diagnosis/action |
|---|---|
| OpenAI session returns 401/403/unknown endpoint | Check Platform key/project, API scopes, beta entitlement and current official SDK/version; do not switch to browser automation |
| Claude session returns 400/401/403 | Check Anthropic key, beta header, agent/environment IDs, version, entitlement and region |
| Agent says "done" but no video | Inspect remote output directory/files and manifest, retrieve code project, run hybrid renderer; do not mark rendered |
| MP4 exists but won't play | Run `ffprobe`, inspect streams/codecs, regenerate and record failure; do not put in review queue |
| Agent runs slowly | Check provisioning, package installs, model/tool time, unnecessary code rewrites, render concurrency and output duration independently |
| Cannot download cloud artifact | Check documented output path, turn/session completion, eventual consistency, artifact size/lifetime, permission and storage quota |
| Video looks poor | Use known-good templates, director brief, reusable animation library, visual QA and versioned scene revisions; not simply higher resolution |
| Autopilot produces weak/unreliable topics | Fix ranking and source provenance; enforce deduplication and verification before script completion |
| Publish fails | Confirm OAuth, target-account type/permissions, container readiness/public URL, platform quotas and processing state; preserve approval and job for retry |
| Worker/API restart loses job | Use database-backed job state, remote IDs, durable queue and reconciliation; never rely on an in-memory task |

## 12. Agent operating order to meet the deadline without compromising scope

This is a *dependency/verification order*, not product phases, a staged roadmap or permission to deliver fewer features.

- Start from the **existing repository code**, not documentation assumptions. Check whether credentials, video templates or infrastructure are already present.
- Freeze shared interfaces before parallel workers diverge. Assign separate code ownership to API/orchestrator, cloud adapters, render engine, frontend, autopilot/research, publishing/QA; integrate continuously.
- Prove authenticated cloud session → returned artifact and code-to-real-MP4 path immediately **while the other full-product workstreams proceed concurrently**.
- Implement genuine application states, errors, connection testing, progress telemetry, cost and speed controls before presenting the dashboard as usable.
- Checkpoint frequently in `project/PROJECT_STATE.yaml`, `project/CURRENT_WORK.md`, `project/CURRENT_HANDOFF.md`, and `project/VERIFICATION.md`. After a crash or context limit, the next agent must resume from these rather than replan the entire project.
- Execute LG-01…LG-14 as integrations arrive. Replace empty gates with links to commands, logs, media probes, SHA256 hashes and platform IDs; report failures without euphemism.
- Never promise overnight readiness without measured proof. Deliver the **maximum real working integrated capability** possible, and accurately enumerate remaining defects and external account prerequisites.

## 13. Official references checked (2026-12-11)

- OpenAI Agents API overview — https://developers.openai.com/api/docs/guides/agents-api/overview
- OpenAI Agents API quickstart/permissions — https://developers.openai.com/api/docs/guides/agents-api/quickstart
- OpenAI cloud sandbox output path & limitations — https://developers.openai.com/api/docs/guides/agents-api/environments/openai-hosted
- OpenAI session execution and streaming — https://developers.openai.com/api/docs/guides/agents-api/sessions
- Anthropic Managed Agents — https://platform.claude.com/docs/en/managed-agents/overview
- Anthropic sessions — https://platform.claude.com/docs/en/managed-agents/sessions
- Anthropic session-scoped file exchange — https://platform.claude.com/docs/en/managed-agents/files
- Anthropic session statuses — https://platform.claude.com/docs/en/managed-agents/session-operations
- Remotion commercial use/license — https://www.remotion.dev/docs/license/pricing
- YouTube video uploads — https://developers.google.com/youtube/data/guides/uploading_a_video
- Meta Instagram content publishing — https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/content-publishing/

**If a platform changes a beta API, its documentation takes precedence over code samples from earlier chat messages.** A session-create example is not proof of entitlement, code execution, video rendering, artifact availability or public publishing.
