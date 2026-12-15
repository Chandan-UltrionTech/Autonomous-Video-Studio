# Autonomous Video Studio LangGraph closure report

## 1. Final Implementation Summary

The existing AVS pipeline now isolates direct clip polling from cloud coding sessions, resumes eligible saved scene sessions with explicit budget authorization, and journals paid graph speech and edit operations before dispatch. The editor can finish a delayed clip replacement after the initial HTTP request returns. A LangGraph narration-only revision creates a new mix and captions from the current version while preserving its encoded video stream. Fixture-provider journeys produced executable source archives and playable local MP4s for manual production, scheduled Autopilot and scoped revisions. Funded cloud source authorship and live publication remain open launch gates.

## 2. Previous Claims Versus Actual Implementation

| Capability | Previously claimed | Independently observed | Final status | Evidence |
|---|---|---|---|---|
| Durable graph execution | Checkpoints prevent repeated specialist work | Interrupted storyboard resumed on the same thread. Earlier specialists and the saved model response ran once. SQLite and PostgreSQL checkpoint persistence were exercised. | PASS locally | Recovery and migration cases in the verification ledger |
| Direct generation and cloud coding | Operations can be polled and continued | Five reported IDs belonged to cloud scene coding. The direct endpoint accepted those IDs and attempted the wrong adapter. The updated path rejects them and surfaces saved scene continuation on the job. | PASS locally, live continuation pending | Read-only production record inspection, domain regression and browser test |
| Independent scenes | Scene-parallel production supports selective regeneration | A two-scene revision changed the requested source and frames. The other scene retained its source and render hashes. | PASS locally for Web Canvas | Original and revised scene evidence, full decode |
| Reference understanding | Authorized image bytes and video context reach specialists | Fixture transport observed still-image bytes. Opt-in MP4s supplied three timestamped samples decoded in the isolated runtime. Stage 2 uses descriptions and assignments. | PASS locally for stills and sampled frames, partial for broader video and coding use | Reference transport and Docker inspection tests |
| Agentic editing and audio | Edits apply through the cheapest supported route | Delayed clip edits could outlast the HTTP request without a durable timeline continuation. The new path resumes them and verifies their base. Audio-only graph revisions now reuse the video stream. | PASS locally for covered routes | Editor and voice tests, decoded outputs, stream hashes |
| Release | Approval and publishing flow through existing adapters | Exact-version approval and stale-version checks were exercised locally. The live managed source and OAuth journeys still need authorization and provider access. | BLOCKED_EXTERNAL | Release policy, publisher fixtures and launch gate ledger |

The first console 404 omitted its resource URL. Its origin is still unknown. Inspection of the reported operation and job records was read-only.

## 3. Changes Made

| Files | Reason |
|---|---|
| `video_gen_routes.py`, `video_gen_service.py`, `coding_continuation.py`, `worker.py`, `api.py`, `agents/specialists/video_coder.py` | Scope clip routes, persist direct dispatch intent, expose saved coding sessions and reconcile explicit scene continuation. |
| `agents/graphs/production.py`, `agents/runtime.py`, `agents/services/speech_checkpoint.py`, `media/tts_broker.py`, `speech_service.py`, `media/sandbox_runner.py` | Recover paid speech, preserve prior stems on visual repair, and publish a new local immutable version after audio-only remix and QA. |
| `editor_service.py`, `editor_routes.py`, `agents/graphs/editing.py`, `providers/self_managed.py`, `usage_analytics.py`, `web/src/editor.tsx` | Checkpoint model planning, recover asynchronous clip edits and source assembly, and surface persisted edit state and spend. |
| `reference_delivery.py`, `reference_media.py`, `media/inspect_reference_av.py`, `providers/research.py`, `agents/specialists/reference_continuity.py`, `contracts.py`, `web/src/production.tsx` | Add separately authorized MP4 frame samples, provider transport and honest analysis provenance. |
| `contracts/OPENAPI_ENDPOINTS.md`, project checkpoint files, runbook and the focused regression files named in the ledger | Record compatible HTTP behavior, operating procedures, implementation progress and command evidence. |

## 4. Specialist Verification

The skills below are role guidance gated by provider compatibility. A configured skill list does not prove that a provider followed the guidance. Tests inspected attached prompt or source context where captured and validated the downstream artifact.

| Specialist | Execution and skills | Input and output, validation and downstream use | Evidence |
|---|---|---|---|
| Creative director | Structured model with deterministic consistency checks. Storytelling and cinematic direction. | Creator brief and reference metadata become a CreativeBible. Schema and consistency checks precede screenplay, continuity and production choices. | Specialist run trace and recovery test |
| Researcher | Retrieval plus a structured model. Documentary storytelling. | Topic and retrieved sources become an EvidenceLedger. IDs, source origins and supporting excerpts feed fact checking and writing. | Documentary evidence and mock retrieval cases |
| Fact checker | Structured independent review plus deterministic excerpt and publisher rules. Documentary storytelling. | EvidenceLedger becomes verified or qualified claim records. Exact excerpt and corroboration checks affect screenplay and release blockers. | Documentary corroboration coverage |
| Reference and continuity specialist | Structured model with permitted image inputs and metadata. Scene continuity and compatible character guidance. | Authorized assets and creative direction become ReferenceSpec and ContinuityBible. Transport capability and media provenance are verified. The storyboard and coder receive the assignments. | Still image and sampled video fixture transport |
| Screenwriter | Structured model. Documentary and short-form storytelling. | Creative direction and evidence become a time-bounded Screenplay. Scene and claim IDs are checked before storyboarding. | Graph artifact flow and recovery trace |
| Storyboard artist | Structured model and deterministic compiler. Cinematic direction, visual composition and typography. | Screenplay and continuity become ShotPlan, VideoSpec and director brief. Scene coverage and timeline constraints are checked before coding. | Replay after saved storyboard and independent scene fixture |
| Audio director | Deterministic planning and speech broker. Audio direction. | Screenplay, timing and cast become AudioProductionPlan and WAV stems. WAV hashes, duration and mix QA support rendering and revisions. | Speech replay and audio-only MP4 regression |
| Video coding specialist | Coding-agent driver orchestration with motion, style and source guidance. | ShotPlan, VideoSpec, brief and assets yield executable sources and a production manifest. Archive, digest and local render validation gate assembly. | Web Canvas source fixtures and full FFmpeg decode |
| Film critic | Deterministic checks with optional structured vision review. Visual QA and scene continuity. | Rendered frames, technical QA and creative plan become CritiqueReport with measured and subjective findings. The scoped repair budget is enforced. | Bounded critic and scene revision tests |
| Revision coordinator | Deterministic routing, with model planning available in the editor. Scene continuity. | Critique or explicit edit intent produces dependency targets or a version-bound edit plan. Base identity and budget are checked before execution. | Scoped scene, narration and stale edit tests |

## 5. Graph and Recovery Verification

Graph 1.1.0 runs under the existing production worker lease. Intake, research, continuity, writing, plan review, production, critique and final assembly checkpoint synchronously. The worker resumes a stored creative review decision against its exact plan hash. Final assembly publishes its version and completes the run in a single transaction.

The SQLite restart test resumed the same thread after a controlled storyboard failure. PostgreSQL 18.3 migration and PostgresSaver reconnect tests passed. The production worker enforces the job lease, the scene scheduler bounds parallel coding, and workspace and attempt keys protect remote and usage records. Cancellation uses the job path to reconcile a saved coding operation and stops a pending local narration revision before version publication. If remote acceptance cannot be determined from a saved operation ID, operator reconciliation is required.

## 6. Video Generation Evidence

| Fixture case | Job | Production run | Output |
|---|---|---|---|
| Manual and audio-only revision | `de642894-1f8e-48b1-a38d-f7e27a77352f` | `3eaf5a51-3b92-4cad-a652-8a758b1b864b` | Two 6 s MP4s. Identical encoded video stream, changed narration and captions. |
| Scheduled Autopilot | `731cbbdb-f70c-481b-b7d3-1d16ed6348eb` | `e5c6bde4-79ac-46b5-93ae-cf48c10e78cb` | One 6 s MP4 ending in human review. A repeated scheduler tick did not queue a duplicate. |
| Selective scene revision | `9cc2c948-fbb9-4945-a534-65e13c87959a` | `19740b03-1390-4e39-97f9-1f6c24df00ec`, `4e49d401-2b80-44aa-b898-8abd70bcef80` | Two 12 s MP4s. Sampled frames changed in the targeted scene, and the untouched scene kept its source and render hashes. |

All five outputs are 720 × 1280 H.264 at 24 fps. FFprobe and full FFmpeg decoding passed. Sampled frames of the simple fixture animation were inspected, and the saved narration project rerendered and retained the revised captions. The local evidence index under `.studio-data/closure-evidence-2026-12-13/evidence.json` identifies each source archive, production manifest, local MP4, QA result, SHA-256, agent trace and job-level usage classification. Provider responses in these cases were fixtures. The managed production jobs and external publication await funded, authorized verification.

## 7. Reference, Continuity and Editing Evidence

The isolated inspector normalized private reference media. The exercised creative vision adapter received authorized still bytes and, with separate consent, a timestamped three-frame sample of a normalized MP4. Scene references, rights and creative context are carried into coding prompts. Continuous interpretation and direct binary inputs to managed coding remain incomplete.

Editor tests verified plan replay, explicit spend and expected-base checks, repeated HTTP 202 without resubmission, one final revision after worker resume, stale-base rejection with the generated clip retained in media, and source reuse following interrupted assembly. The narration-only test verified a changed target stem and timings, preserved other stems, updated captions and an encoded video stream matching the base.

## 8. Frontend Evidence

Playwright fixtures exercised producer setup, media assignment, model controls, job activity, notifications, scene continuation, editor processing and reopen, and exact-version review. A separate Edge run used the built frontend and real FastAPI application with a disposable fixture database. It signed in, loaded specialist activity, played the revised MP4, verified HTTP 206 range handling and the full download hash, and opened the prior version. The earlier real Edge and FastAPI run demonstrated reference upload and reload, durable job admission and deterministic editing of a seeded MP4. A live managed-generation-to-publication browser journey remains open.

## 9. Verification Results

| Status | Command or evidence | Result |
|---|---|---|
| PASS | `uv run --no-sync python -m pytest -q --tb=short` with Docker and disposable PostgreSQL 18.3 | 110 passed in 327.95 s on the final backend. |
| PASS | Focused recovery, legacy speech and renderer tests | Seven passed with the audio-only regression. |
| PASS | `npm --prefix web run build` and `npm --prefix web test` | Production build and 19 browser fixture tests passed. |
| PASS | `uv run --no-sync ruff check backend tests migrations`, `git diff --check`, `uv run --no-sync alembic heads` | Static checks passed. Schema head is `0010_multi_agent_langgraph`. |
| PASS | FFprobe, full decode and stream checks | Five fixture outputs fully decoded. The audio-only revision retained the encoded video stream. |
| BLOCKED_EXTERNAL | Funded managed authorship, live reference adherence and OAuth publication | Provider funding, authorized charges and owned test destinations are required. |
| NOT_RUN | Live creative and cost benchmark | No funded A/B run or independent human quality assessment was performed. |

Command timings and test filenames are in the [verification ledger](VERIFICATION.md).

## 10. Quality Comparison

One controlled sample per engine measured 9.65 s for legacy and 8.81 s for LangGraph from queue entry to an immutable rendered version. Both passed technical QA with fixture providers. The sample does not establish comparative creative quality, live latency or production cost. [Creative benchmark](../quality/CREATIVE_BENCHMARK.md)

## 11. Security and Operational Readiness

Tenant and authorization tests cover scoped jobs, assets, operations and review actions. Provider credentials remain in backend connections. Source archive checks and isolated Web Canvas and Python execution retain the existing validation boundaries. Approval binds the exact version hash, targets and metadata. Revisions require renewed review. The existing Alembic head remains compatible with the additive runtime changes. The workspace can select the legacy engine for newly admitted jobs while a graph-aware worker finishes previously queued jobs. [Runbook](../operations/RUNBOOK.md) · [Graph architecture](../architecture/LANGGRAPH_MULTI_AGENT.md)

## 12. Remaining Limitations

**A. External limitations**

Funded and authorized managed-model production is required for live manual and Autopilot proof, actual managed reference adherence and a meaningful quality and cost comparison. Live YouTube or Instagram publication needs owned test destinations, connected OAuth credentials and explicit approval of the exact version and metadata.

**B. Known implementation defects**

- High for reference-dependent production. Managed coding receives structured guidance and lacks verified direct binary reference delivery. Full continuous video and audio interpretation also remains open.
- Medium for legacy recovery. Standalone legacy speech has the earlier paid-request retry behavior. The new recovery covers LangGraph production and narration-only revision.
- Medium for edit provider scope. Managed-cloud or source-authored final mixes with inseparable narration need separately mixable stems before this revision path can apply. Unknown provider operations require manual reconciliation when the provider offers no reliable lookup.

**C. Optional future enhancements**

Expand human-rated benchmark samples, publisher coverage and style-specific comparison once the required live gates pass.

## 13. Final Release Verdict

**READY_FOR_INTERNAL_TESTING**

The local application exercises executable scene and project source, artifact playback, scoped revisions, persisted edit recovery and approval controls. The managed source-authorship and external publication gates remain open, and binary managed reference delivery requires further work.
