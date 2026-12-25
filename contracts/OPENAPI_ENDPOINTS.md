# REST and stream endpoint blueprint

Additive policy v1. GET /me, /health/live, /providers/readiness and the home readiness projection include no_spend (boolean). During no-spend operation can_create_videos is false. NO_SPEND_MODE (409) requires an operator configuration change. Clients must avoid automatic retries.
Base `/api/v1`; JWT or secure session + RBAC for all. Return envelope `{data, request_id}` or `{error:{code,message,retriable,details},request_id}`. Pagination cursor or offset+limit, stable sort. **Generate an actual OpenAPI document from FastAPI models**, then export typed TS client; this markdown is semantic contract.

| Verb | Endpoint | Permission | Meaning |
|---|---|---|---|
| POST | `/auth/login` | public/SSO | authenticate |
| GET | `/me` | logged-in | identity/workspace/roles |
| GET | `/providers` | viewer | capabilities and availability by stage |
| GET/PUT | `/model-preferences` | viewer/admin | read or replace the workspace's separate Stage 1 and Stage 2 defaults |
| GET/POST | `/production-presets` | producer | retrieve or save named production setup for manual and Autopilot forms |
| POST | `/connections` | admin | store encrypted provider connector |
| POST | `/connections/{id}/test` | admin | real health/permissions smoke test |
| GET | `/connections` | admin | masked connection list |
| DELETE | `/connections/{id}` | admin | revoke/disconnect |
| POST | `/videos` | producer | durable creation request; returns `202 {job_id}` |
| POST | `/videos/preflight` | producer | check workspace policy, selected provider model visibility, and destinations without creating a job or session |
| GET | `/videos` | viewer | paginated jobs |
| GET | `/videos/{id}` | viewer | job, stages, applied config, artifacts |
| GET | `/videos/{id}/events` | viewer | SSE authorized event stream with resume sequence |
| GET | `/stage-artifacts/{id}` | viewer | stream a checkpointed WAV from the caller's workspace |
| GET | `/artifacts/{id}/text` | viewer | read a bounded text artifact or a validated source archive member as plain text |
| GET | `/notifications` | viewer | newest workspace job milestones and the caller's read state |
| PUT | `/notifications/{id}/read` | viewer | idempotently mark a milestone read for the caller |
| PUT | `/notifications/{id}/dismiss` | viewer | dismiss a milestone for the caller |
| PUT | `/notifications/read-all` | viewer | mark the workspace milestones read for the caller |
| GET/PUT | `/notification-preferences` | viewer | read or replace personal milestone categories and toast settings |
| POST | `/videos/{id}/cancel` | producer | request cancellation |
| POST | `/videos/{id}/retry` | producer | safe stage retry with version/attempt semantics |
| POST | `/videos/{id}/continue` | producer | authorize additional cents from the remaining budget for the existing paused OpenAI session |
| GET | `/videos/{id}/specs` | viewer | source/spec version history |
| PATCH | `/videos/{id}/draft` | producer | edit unapproved draft, new version |
| GET | `/videos/{id}/artifacts` | viewer | signed URLs for authorized artifacts |
| GET | `/videos/{id}/qa` | viewer | QA results, sources and flags |
| POST | `/videos/{id}/reviews` | reviewer | approval/reject/revision request |
| GET | `/reviews/queue` | reviewer | awaiting-review items |
| POST | `/publications` | publisher | request approved target/account publication |
| GET | `/publications` | viewer | paginated outcomes |
| POST | `/publications/{id}/retry` | publisher | reconcile then retry |
| GET/POST/PATCH | `/autopilot/rules[/{id}]` | admin/producer | configure rules |
| POST | `/autopilot/rules/{id}/dry-run` | producer | rank topics, do not submit render |
| POST | `/autopilot/rules/{id}/trigger` | producer | create autonomous job |
| POST | `/autopilot/rules/{id}/pause` | producer | pause schedule |
| GET | `/library` | viewer | search videos and versions |
| GET | `/usage` | admin | provider/stage costs and caps |
| GET | `/audit` | admin | audit events |
| POST | `/webhooks/{provider}` | signed provider | remote events, verified signature/replay defense |
| GET | `/health/live` | probe | process alive |
| GET | `/health/ready` | probe | DB, storage, queue, basic dependencies |

All mutating create/approve/publish requests use `Idempotency-Key` and actor trace; enforce org isolation. Webhook handlers verify signatures where vendor supports them and never trust arbitrary payload job IDs. OAuth begin/callback endpoints require `state` nonce + PKCE where applicable; exact paths implementation-defined and in OpenAPI.

## Additive v1 Stage 2 model controls (2026-12-12)

`stage2.reasoning_effort` is optional. Select a managed provider and model explicitly to override it per job. The supported values for a known model appear in `GET /providers` under `limits.model_reasoning_efforts`. Omission delegates reasoning to the provider and keeps existing v1 request fingerprints compatible.

OpenAI Agents selects the per-job model, then a model configured on the connection, then the published application default (`gpt-6-sol`). There is no model substitution on rejection. `config.stage2` contains the request, `stage2_model` contains the effective model, and `applied.managed_reasoning_effort` records provider-reported effort or the submitted effort when the response omits it.

Workspace defaults are snapshotted into `applied.model_selection` at enqueue for manual and Autopilot jobs. A per-job provider or model takes precedence. A workspace effort applies only to the matching model. Explicit credential pins retain their existing selection semantics. The encrypted connection's legacy model and the adapter default are used when no job or workspace model applies.

Stage 1 also advertises per-model effort choices. OpenAI Responses receives `reasoning.effort`, Claude Messages receives `output_config.effort`, and Gemini uses `thinkingLevel` for supported Gemini 3 models or a token budget for Gemini 2.5 Flash. For Gemini 2.5 Flash, Studio maps none/low/medium/high to 0/1024/4096/8192 thinking tokens. Unknown model capabilities leave the provider default available.

Stage 2 failures distinguish `REMOTE_SESSION_BUDGET_EXCEEDED`, `PROVIDER_SPEND_LIMIT_EXCEEDED`, `PROVIDER_USAGE_LIMIT_EXCEEDED`, and `PAYMENT_REQUIRED`. The job retains its remote session reference and available provider-reported usage under `applied.managed_terminal_usage`. No budget is raised automatically.
## Creative projects

The additive v1 project contract supports authenticated `GET /api/v1/projects`, `GET /api/v1/projects/{id}`, and producer-authorized `POST /api/v1/projects`. Create requests use `schema_version: "1.0.0"` and an `Idempotency-Key`. A project stores its name, brief, audience, language, style, supported output formats, and optional USD budget in cents.

`POST /api/v1/videos` accepts an optional `project_id`. Explicit video settings take precedence over project defaults. Omitting the project creates a dedicated one in the same transaction as the job. `GET /api/v1/videos?project_id={id}` lists the project's jobs. Other workspace IDs return the same missing-resource error as an unknown ID.

The optional project limit caps cumulative admitted job reservations. Provider usage and actual charges are tracked by the existing job usage records. Legacy jobs are assigned one project each. Their IDs, version IDs, approval bindings, and publication records retain their original meaning.

### Project reference images

`GET /api/v1/projects/{id}/media` returns references and upload availability. Producers can `POST` raw PNG, JPEG or WebP bytes (up to 8 MiB) to the same URL with `role` and `rights` query fields and a percent-encoded UTF-8 label in `X-Studio-Reference-Label`. Rights are `inspiration_only` or `authorized_reuse`. Direct reuse requires the latter. Upload requires the configured isolated media inspector and accepts still images up to 12 megapixels. It stores an oriented PNG with metadata removed and retains the original SHA-256 in provenance. The asset checksum describes the served bytes.

Repeating the same source and role returns the existing reference when the original authorization matches. New media uses an opaque ID and authorization-bound preview URL at `GET /api/v1/projects/{id}/media/{asset_id}`. Preview supports ranges and requires signed-in workspace membership.

Producers can `POST /api/v1/projects/{id}/media/catalog/search` with `catalog_id`, `query`, and optional `limit`. The supported catalogs are `wikimedia_commons` and `openverse`. To import a result, `POST /api/v1/projects/{id}/media/catalog/acquire` with its catalog ID, external ID, source URL, download URL, license, attribution, and a project label. An optional `expected_sha256` pins the original download. AVS re-fetches the exact catalog record before downloading and returns HTTP 409 when the submitted license, URLs, or attribution differ. The acquired reference retains both original and normalized hashes and the verified catalog provenance.

Catalog references acquired before upstream verification must be reimported and selected again for new coding runs. Existing reference IDs and completed video versions remain available as historical records.

With a project selected, a video request may include up to eight unique `reference_asset_ids` from that project. Queue admission snapshots measured dimensions and colors. The creative agent receives those observations for visual inspiration with its existing scene and director brief request. Image bytes and asset labels stay out of that request. Direct image reuse is reserved for a separate production workflow.

### Creative plan review

Set `generation.review_creative_plan` to pause after a validated scene plan and director brief. The job exposes `creative_plan` and its current ID and SHA-256. Producers send `POST /api/v1/videos/{id}/creative-plan/review` with `plan_id`, `plan_sha256`, and an `approve` or `regenerate` decision. A regeneration can include feedback and consumes the existing job budget. Stale decisions return a conflict. Plan approval schedules creation of source code. Publication still requires approval of an exact final video and release binding.
### Voice auditions

The template catalog's `voice_previews` lists local system voices eligible for English audition. Authenticated `GET /api/v1/voices/{voice_id}/preview?language=en` returns a short cached WAV using the configured local speech engine and a fixed sample. It accepts the existing system voice IDs and English language variants. Cloud speech voices are selectable where configured and do not trigger paid audition calls.

## Multi-provider speech & audio production (2026-12-12)

| Verb | Endpoint | Permission | Meaning |
|---|---|---|---|
| GET | `/speech/providers` | viewer | speech providers, capability declarations, and layered verification status |
| GET | `/speech/providers/{id}/models` | viewer | accessible or documented speech models for a provider |
| GET | `/speech/voices` | viewer | search/filter discovered voices across connected providers and local engine |
| POST | `/speech/validate` | viewer | validate `(provider_id, model_id, voice_id, voice_config)` compatibility |
| POST | `/speech/audition` | viewer | generate/fetch voice audition (`confirm_paid_preview: true` required for paid dynamic samples) |
| GET | `/speech/pricing` | viewer | verified speech pricing catalog and source links |
| POST | `/speech/estimate` | viewer | pre-job narration cost preview |
| GET/PUT | `/speech/defaults` | viewer/admin | workspace default narrator `voice_config` and `speaker_cast` |
| GET/PUT | `/speech/favorites` | viewer/producer | workspace saved favorite voices |
| GET | `/speech/custom-voices` | viewer | workspace custom voices (voice design & consent-verified clones) |
| POST | `/speech/custom-voices/design` | producer | create a synthetic voice via provider voice design |
| POST | `/speech/custom-voices/clone` | admin | create a consent-verified voice clone (requires `allow_voice_cloning: true`) |
| POST | `/speech/custom-voices/{id}/revoke` | admin | revoke consent and block future synthesis with the custom voice |
| DELETE | `/speech/custom-voices/{id}` | admin | mark custom voice deleted and attempt remote provider deletion |
| PATCH | `/projects/{id}` | producer | update project settings including default narrator `voice_config` and `speaker_cast` |
| POST | `/videos/{id}/narration/regenerate` | producer | targeted scene/speaker/full narration regeneration with immutable `StageArtifact` versioning and render-only downstream update |

For a LangGraph version with separate audio stems, narration regeneration preserves the current video stream and schedules an audio mix and caption update. The next version identifies its base version and requires human review. Versions whose source supplies an inseparable final mix return `UNSUPPORTED_CAPABILITY`.

### Usage ledger

`GET /api/v1/usage` retains its administrator scope and paginated `records` response. Filter by `project_id`, `job_id`, `stage`, `provider`, `model`, `attempt_ref`, `job_status`, `basis`, UTC calendar dates `from_date` and `before_date` (exclusive), and `q`. `offset`, `limit`, and `sort` control the page. `group_by` supports stage, provider, model, day, outcome and current job status.

`summary` covers every filtered row independent of pagination. Provider reports, observed usage-derived amounts, estimates, and unavailable charges are shown separately. Missing amounts stay null and count toward unavailable records. `reservation` covers the full selected project or workspace, independent of the usage date and provider filters. `format=csv` downloads all filtered rows with no raw provider metadata. Legacy records without attempt lineage remain unassigned.
### Time-based references

Producers can request a temporary speech draft with `POST /api/v1/projects/{id}/media/{asset_id}/speech-draft` for normalized WAV references. The API host needs FFmpeg, the Whisper CLI and a cached checkpoint at `STUDIO_WHISPER_MODEL` (default `~/.cache/whisper/medium.en.pt`, English). A missing runtime returns 503. The draft includes the asset digest, model name, transcript, estimated words per minute and gaps between recognized segments. Saving reviewed guidance is a separate action.

The same upload endpoint accepts `kind=video` for H.264 MP4 and `kind=audio` for WAV or MP3. Uploads are capped at 8 MiB and 30 seconds for time-based media. The approved Linux sandbox image needs FFmpeg and FFprobe in addition to the existing image codecs. AVS publishes normalized MP4 or WAV previews through the project media endpoint. The recorded observations distinguish measured properties from approximate visual-change detections. Audio references are inspiration or authorized source assets. They do not grant voice-cloning consent.
### Reference interpretation and scene targeting

`GET /api/v1/projects/{id}/media/{asset_id}/interpretations` lists the saved revisions of a reference interpretation. A producer can append one with `POST`, supplying the `expected_revision`, a note and an accepted or rejected decision. Queued jobs preserve their selected interpretation version.

During creative-plan review, `regenerate` accepts optional `reference_assignments` containing existing `scene_id` and `asset_ids` from the job's selected references. Regeneration preserves scene IDs and cuts when assignments are present. The provider receives the assigned observed data and accepted notes for those scenes. Approval applies to the resulting draft ID and checksum.

## Self-managed coding, direct video generation, hybrid timelines & AI editor (2026-12-12)

| Verb | Endpoint | Permission | Meaning |
|---|---|---|---|
| POST | `/projects/{id}/media/{asset_id}/interpretations/auto` | producer | generate conservative semantic analysis draft separated from measured facts |
| GET | `/video-generation/providers` | viewer | direct video generation providers (`gemini_omni`, `veo`, `runway`) and model capabilities |
| GET | `/video-generation/operations` | viewer | list durable direct video generation operations |
| POST | `/video-generation/operations` | producer | prepare/submit a capability-validated direct video generation operation |
| POST | `/video-generation/operations/{id}/authorize` | producer | authorize estimated budget and submit operation |
| POST | `/video-generation/operations/{id}/poll` | viewer | poll external operation, ingest output to durable storage, validate MP4, reconcile usage |
| POST | `/video-generation/operations/{id}/cancel` | producer | cancel an in-flight video generation operation |
| GET | `/video-generation/operations/{id}/media` | viewer | stream validated MP4 generated by the operation |
| GET | `/projects/{id}/timelines` | viewer | list immutable canonical hybrid timeline revisions (`1.0.0`) |
| GET | `/timelines/{id}` | viewer | inspect timeline revision JSON, dependencies, and render status |
| POST | `/timelines` | producer | create a timeline revision from a document or source `job_id` |
| POST | `/timelines/{id}/render` | producer | deterministically compile timeline (Playwright + FFmpeg) into validated MP4 & VTT |
| POST | `/timelines/{id}/restore` | producer | create and render a new immutable version restoring an earlier timeline revision |
| GET | `/timelines/{id}/video` | viewer | stream or download compiled timeline MP4 |
| GET | `/timelines/{id}/captions` | viewer | serve compiled WebVTT captions |
| GET | `/projects/{id}/edits` | viewer | list AI agent edit sessions and execution logs |
| POST | `/timelines/{id}/edit/plan` | producer | translate natural-language edit instruction into a validated, costed edit plan |
| POST | `/edit-sessions/{id}/execute` | producer | execute edit plan with optimistic concurrency and render a new immutable timeline version |
## V3 additive creator contracts

Video creation and preflight accept optional `reference_vision` and `skill_ids` in the v1 request. Omitted values retain the prior request fingerprint. Preflight describes each selected reference's eligible representation. Completed creative and coding dispatches expose `applied.reference_delivery` (version 1.0.0) with media hashes, roles, rights, scene assignments and representation. Normalized image bytes never appear in job responses or dispatch manifests.

- `GET /skills` lists AVS-installed skills for authenticated users. Producers see their selectable built-ins and approved workspace packages. Other roles see the built-in catalog. `applied.skills_manifest` (version 1.0.0) snapshots selected packages at admission and records when guidance was supplied. It records delivery evidence, with no assertion of model adherence.
- Original upstream skill packages appear in `GET /skills` and `GET /skills/library` for every workspace. Bundled entries include `upstream: { url, license }`, the archive SHA-256, file manifest, and AVS runtime status. Authenticated users may download the byte-verified archive at `GET /skills/built-in/{id}/download`. Available agent guidance is read-only and supplied from the pinned original package. A package can be present in the catalog while its agent guidance is blocked by security review.
- AVS also selects required built-ins from the effective genre, style, user brief and authorized reference types during quote and job admission. These snapshot entries carry `required: true` and `routing_version: "1.0.0"`. The four-skill limit applies to user attachments. The job delivers required guidance only to compatible specialists and includes it in the quote-bound plan. Required packages whose guidance is blocked remain visible in provenance with `state: "blocked_review"`.
- Edit-session responses expose `planner_mode` (`basic`, `model`, or `unknown` for older records) and optional `planner_model`. The edit-plan schema remains at 1.0.0. Provider errors for explicitly requested model plans are reported to the operator. Basic planning uses `use_llm: false`.
- Timeline responses expose `thumbnail_url` when a rendered JPEG exists. The authorized `GET /timelines/{id}/thumbnail` route uses the same workspace scope as video and captions.

### LangGraph creative plan resumption

`POST /api/v1/videos/{id}/production-run/resume` accepts the same `CreativePlanReview` body as `/creative-plan/review`, including the current `plan_id` and `plan_sha256`. It persists a decision and returns `{job, production_run}`. The queue worker claims the job and resumes the checkpoint.

`POST /api/v1/videos/{id}/scenes/{scene_id}/regenerate` accepts a `reason` and an optional `expected_base_version_id`. A mismatched base returns `VERSION_STALE`. Only a current version produced by the completed scene run is eligible. A submitted revision revokes existing approvals and creates a new version after rendering and QA.

`POST /api/v1/timelines/{id}/edit/graph` accepts `preview_only` to return the validated `edit`, `execution_route` and `invalidated_nodes` with `revision: null`. Apply the saved plan with `/edit-sessions/{id}/execute`, the expected base revision ID and explicit confirmation for paid execution. Direct graph execution also requires explicit confirmation when the edit has a cost.

When generative edit execution is still in progress, the execute endpoint returns HTTP 202 with `edit.status: "executing"` and `revision: null`. The production worker resumes the saved edit and polls its existing video operation. The editor's project edit list reflects progress. Final application checks the base again and returns the same immutable version on replay.

Direct video-generation operations are scoped to the `video_generation` domain. Other operation IDs are absent from its list and return `NOT_FOUND` on its item routes. Job details expose `coding_continuation` when a paused managed session is eligible. For scene coding, send the selected `operation_id` with `additional_cents` to `POST /videos/{id}/continue`. The lease-owning worker checks the saved remote scene before applying the operator's budget authorization.

LangGraph reference artifacts at schema version 1.1.0 may use the `sampled_video_frames` analysis basis for MP4 references on supported creative vision models. Selection requires `execution.reference_video_frames: true`. Existing still-image consent does not imply video-frame consent. Delivery records list the timestamps and identify a contact sheet of sampled frames. The coding path continues to receive text and assignment context.

## Multi-Platform Delivery, Cost Intelligence, User Skills & Concurrency (2026-12-13)

| Verb | Endpoint | Permission | Meaning |
|---|---|---|---|
| GET | `/production-profiles` | viewer | versioned server-owned editorial production profiles (short 30–60s 9:16, long 300–420s 16:9, cut 30–60s 9:16, legacy 3–180s) with execution availability |
| GET | `/platform-profiles` | viewer | versioned server-owned official platform profiles (IG Reels, YT Shorts up to 3m, YT Standard 16:9, TikTok/LinkedIn export-only) |
| POST | `/production-quotes` | producer | create immutable pre-generation `ProductionQuote` (low/expected/conservative + shared vs incremental + unknown tariff disclosure) |
| POST | `/production-quotes/{id}/authorize` | producer | atomically reserve workspace & project budget against a valid quote under narrow row lock |

Production quotes issued with `plan_schema_version: avs.production-plan/1` bind
the effective production inputs and the integer micro-USD ceiling. The optional
`ceiling_usd` must agree with `generation.max_cost`. Submit both `quote_id` and
`quote_hash` with the same production inputs. The authenticated quote owner may
authorize inline during job creation or place a hold first using the authorize
endpoint. Each authorization funds one job. An identical video idempotency key
returns that job. A new key cannot reuse a consumed quote. Expired, changed, and
historical unversioned quotes require recalculation. Direct video requests and
scheduled rules continue to reserve their submitted spending ceiling atomically.
Review requests that trigger paid revision work require production permission.
Quoted jobs require an explicit `additional_budget_usd` on a review revision.

Personal skill packages use owner-scoped slugs. Team packages use workspace
slugs and require an administrator for writes. The audited administrator
`GET /skills/security-review` exposes the pending and flagged versions for
security review, including personal submissions. It confers review access only.
`POST /skills/{package_id}/versions/{version_id}/security-review` requires the
exact package SHA-256, a reason, and an `approved`, `rejected`, or `revoked`
decision. Flagged versions must be corrected in a new version before approval.
Only approved, active, instruction-only versions can enter production.

Uploaded ZIPs are stored byte for byte. Folder and GitHub imports retain
each file in the selected skill and offer a downloadable archive.
New job snapshots carry `resource_delivery: "1.1"` for imported skills.
Agents receive the full Markdown instructions and eligible text references
within the existing limits of 64 KiB per resource and 256 KiB per call.
Resource paths are relative to the selected skill directory. Scripts and
other ineligible resources stay in the stored package for download.

`GET /jobs/{id}/deliveries` and its video alias only read the current plan,
variants, and materialization status. `POST /jobs/{id}/deliveries/recover`
queues preparation of missing outputs for the active immutable source version.
The production worker claims the operation and finalizes it after rendering
outside the database write transaction.

Publication retry checks and resumes an existing provider receipt or verifies
a known remote post. An ambiguous operation without a usable receipt requires
channel reconciliation. Metadata and target changes are blocked while a
release can still affect the remote account.
| GET | `/jobs/{id}/deliveries`, `/videos/{id}/deliveries` | viewer | inspect `OutputPlan`, `DeliverySet` manifests, and per-target `DeliveryVariant` items |
| GET | `/deliveries/{id}/media`, `/cover`, `/captions` | viewer | stream or download validated variant MP4 (`video/mp4`), JPEG cover, or WebVTT captions |
| PATCH | `/deliveries/{id}/metadata` | producer | edit target title/caption/privacy and automatically revoke only stale target approvals |
| POST | `/deliveries/{id}/approve` | reviewer | bind exact `media_sha256`, `metadata_sha256`, `account_id`, and `scheduled_at` to a single target |
| POST | `/delivery-sets/{id}/approve` | reviewer | batch-approve all QA-passed eligible targets in a `DeliverySet` |
| POST | `/deliveries/{id}/publish` | publisher | queue idempotent per-account `Publication` + `OutboxMessage` |
| POST | `/deliveries/{id}/retry-publish` | publisher | safely retry a failed target without duplicating already-published destinations |
| GET | `/usage/forecast` | viewer | historical spend, timezone-aware period KPIs, active holds, cost/video, reuse savings, and projections |
| POST | `/usage/scenarios` | viewer | interactive monthly/daily cost scenario simulation across targets, duration, models, reasoning, and retries |
| GET | `/skills/library` | producer | unified view of built-in skills, personal `My Skills`, shared `Team Library`, and project assignments |
| POST | `/skills` | producer | author or version an instruction-only Markdown skill |
| POST | `/skills/import` | producer | import raw `.zip` or `SKILL.md` (strict ZIP-slip/symlink/bomb/injection scanner; `instruction_only` default) |
| GET | `/skills/{id}/download` | producer | export byte-identical stored archive/markdown matching `package_sha256` |
| POST | `/skills/{id}/test` | producer | $0 dry-run role/provider compatibility and rendered prompt preview |
| POST | `/skills/{id}/rollback`, PATCH `/skills/{id}` | producer | roll back active version or enable/disable/archive while keeping pinned job hashes intact |
| PUT | `/projects/{id}/skill-assignments` | producer | bind workspace/personal skills to specialist roles on a project |
| GET | `/operations/capacity` | viewer | live workspace/global active job concurrency, queue positions, render slots, provider sessions, and budget exposure |

## Creative Control Room UX Redesign Contracts (2026-12-15)

| Verb | Endpoint | Permission | Meaning |
|---|---|---|---|
| GET | `/home/summary` | viewer | workspace counts (`creating`, `needs_review`, `needs_attention`, `ready`, `published`), active work, urgency-sorted `needs_action`, recent videos/projects, selected-workflow readiness summary, Autopilot status, and admin-only today spend |
| GET | `/providers/readiness` | viewer | selected research AI, video coding engine, optional voice, and optional publishing channel readiness without failing creation on unconfigured optional channels |
| PATCH | `/projects/{id}/name` | producer | non-destructive project rename preserving brief, style defaults, references, and budget cap (`name_manual: true`) |
| PATCH | `/videos/{id}/title` | producer | independent video `display_title` rename (`display_title_manual: true`) preserving original creative `topic`, spec, versions, and SHA-256 approval locks |
| GET | `/videos/{id}/progress` | viewer | durable `JobProgressView` separating `worker.healthy` heartbeat, `stream` connectivity, `last_meaningful_event`, honest `units`, server `elapsed_seconds`, empirical `estimate` (null until `>=5` comparable completed workspace runs), and `action_required` |
| POST | `/drafts`, GET `/drafts/{id}` | producer | workspace- and user-scoped temporary draft container (with TTL expiration) for attaching Create-flow references without manual pre-project setup |
| POST/DELETE | `/drafts/{id}/media[/{asset_id}]` | producer | upload/delete inspected image, video, or audio draft references before atomic promotion/binding at `POST /videos` enqueue |
| GET/POST | `/settings/members` | admin | list workspace members safely (no secrets/hashes) or invite/create workspace accounts with RBAC roles |

Extended list projections on `GET /videos`, `/library`, `/reviews/queue`, and `GET /projects` accept `q` across `display_title`, `topic`, and authorized `Project.name`, `status_group`, `review_type` (`plan` / `final`), `sort`, `limit`, and `offset`, returning batch-loaded `thumbnail_url` / counts and envelope `meta` pagination (`{total, limit, offset, has_more}`) without per-card detail N+1 queries.
# Standalone idea discovery (schema 1.0)

`POST /api/v1/autopilot/discover` requires producer access and an `Idempotency-Key`.
The JSON request supports `rule_id` for a saved rule, or `region`, `audience`,
`categories`, `exclusions`, `max_age_hours`, and `min_sources` for a standalone search.
A rule request uses the saved configuration snapshot. The response is HTTP 202.
`GET /api/v1/autopilot/discover/{id}` returns the same operation shape to its requester.
The response contains `schema_version`, `id`, `status`, `candidates`, `generated_at`,
and `error`. Status is queued, running, completed, failed, or cancelled.
`POST /api/v1/autopilot/discover/{id}/cancel` cancels an active operation for
its requester. An in-flight public read can finish, but its result is discarded.
An empty completed
list means no source-backed candidates met the constraints. The worker uses the
existing public sources and ranking pipeline. This operation creates no video or paid model request.
Each candidate has a content-derived `candidate_id`. A manual `POST /videos`
or production quote may carry `discovery_selection: {operation_id, candidate_id}`.
The requester and topic must match the recorded discovery result. AVS snapshots
its source records into the video job and verifies them during normal research.

### Skill folder transport (schema 1.0)

`POST /api/v1/skills/import` also accepts a JSON `folder_files` array of
`{path, content_base64}` entries, with paths relative to the selected skill
folder. Supply exactly one representation per request. Folder imports are
limited to 250 files and a 2 MB ZIP-equivalent payload. The normalized package
uses the same immutable hash and administrator review as uploaded archives.

### Standalone paid prompt evaluation

`POST /api/v1/intelligence/operations` accepts `schema_version: "1.0"`, `operation_type: "prompt_evaluation"`, `prompt`, `expected_behavior`, optional `project_id`, `ceiling_micro_usd`, and `authorize_spend: true`. The producer must supply an `Idempotency-Key`. The server reserves the explicit ceiling against tenant and project limits before queuing. The initial adapter uses a pinned OpenAI model with a fixed output limit.

`GET /api/v1/intelligence/operations/{id}` returns the actor-scoped result, reservation, estimate, observed cost basis and billable event. `POST /api/v1/intelligence/operations/{id}/cancel` releases undispatched holds. A dispatched request can still incur cost after cancellation. An ambiguous or unmetered result remains reserved until an administrator reconciles the billable event through the invoice endpoint.

The same paid contract accepts `operation_type: "skill_evaluation"` with
`skill_package_id` and `skill_version_id` instead of `prompt`. Evaluation
uses the exact saved instructions and grants no execution or approval.
`operation_type: "reference_analysis"` requires `project_id`, `reference_asset_id`
and `authorize_reference_pixels: true`. The uploader or a workspace administrator
can authorize supported image or sampled video delivery. The result distinguishes
pixel observations from measured audio characteristics and inference. Explicit
`POST /intelligence/operations/{id}/apply-reference` attaches a completed result
as accepted interpretation for future jobs. Application is idempotent.
`operation_type: "idea_development"` consumes `idea_selection` from a completed
source-backed discovery operation, with `idea_genre`, `idea_language`, and
`idea_audience`. The authorized synthesis returns a locally verified citation
list, hook and director brief. It does not create a video job.

### Public repository skill import

`POST /api/v1/skills/import-source` queues `{source, scope}` with an
`Idempotency-Key`. Supported sources are public GitHub repository URLs,
`tree` links to folders, `blob` links to `SKILL.md`, and
`npx skills add <owner>/<repository> --skill <slug>` commands. Folder and
file links accept a branch, tag, or full commit SHA. The worker resolves
the ref to an immutable commit and reads bounded files from the selected
skill folder and repository license notices. Installer commands are parsed
as text. Package activation follows the existing security review policy.

`GET /api/v1/skills/import-source/{id}` returns the requester-scoped
operation. Version 1.1 retains the v1.0 status values and imported-package
result fields. When more than one skill matches, `status: "completed"`
returns `result: { repository, commit, choices: [{ path, source }] }`
without creating a skill version. Each choice identifies a `SKILL.md`
at the resolved commit. Submit its `source` to the same POST endpoint
with the intended scope and a new idempotency key to import that skill.

## Workspace reference reuse

`GET /api/v1/production-library/assets` lists normalized reusable project references
in the current workspace. Producers and admins can filter by `q` and paginate with
`limit` and `offset`. The `1.0` response contains `items` and `has_more`. Draft and
inspiration-only references are excluded.

`POST /api/v1/production-library/assets/{asset_id}/reuse` takes `project_id`,
`expected_sha256`, and `confirm_reuse_rights: true` under schema `1.0`. The server
checks both project scopes and exact asset bytes, applies existing quotas, and creates
a separate immutable reference with preserved source provenance. Retrying that version
returns the same target reference. The source and target each retain their own object.

POST /api/v1/production-library/assets/{asset_id}/versions (1.0) pins an authorized normalized object in an immutable workspace sequence. Send expected_sha256, confirm_reuse_rights=true, name and optional parent_id (latest version ID). A stale parent is a conflict. GET /api/v1/production-library/assets returns additive version metadata. Reuse continues to address exact asset ID and digest. Pinned objects cannot be deleted.

CP2 v1. POST /api/v1/videos/{id}/concept-choice accepts concept_id and choices_sha256 from the pending decision. Requires produce. GET /api/v1/compound-assets returns reviewed workspace versions with rights and runtime compatibility.
### Local rehearsal v1

POST /api/v1/voices/local-rehearsal requires produce permission. Input schema_version 1.0.0 and text (up to five plain English lines and 320 characters). The response includes a local voice label, base64 mono PCM WAV at 48 kHz, duration_seconds, measured line cues in seconds, warnings and SRT text. Private no-store. No job, cloud fallback, reservation or stored user media. Concurrent requests return 429. An unavailable system voice returns 503.

### Campaign workflow under /api/v1

The following routes require an authenticated workspace. Mutating calls require the standard request header. Supply Idempotency-Key for campaign creation, import apply, editorial revision, recording span, child cut, slot reservation and enquiry creation. Migration 0027 records the normalized request hash and result within the same transaction. The key is scoped by workspace, actor, HTTP method and path. Reuse with a different body returns 409. A replay describes the original command outcome. Refresh current resources before acting.

| Method and path | Behaviour |
|---|---|
| GET or POST /campaigns | List workspace campaigns or create an explicit campaign with name, brand, key and audience. |
| GET /campaigns/{id}/ideas | Filter bank entries. GET /ideas/{id} includes revision details. PATCH /ideas/{id} checks expected_revision. |
| POST /campaigns/{id}/ideas/import | Preview first. Applying requires the corresponding preview_digest. Locally edited rows are protected. |
| POST /ideas/{id}/prepare | Return quote_inputs with production_profile.editorial_revision, copy, timing, blockers and cost estimate. No production job. |
| POST /campaigns/{id}/ideas/prepare-batch | Prepare up to five draft briefs. No approval or publication. |
| PATCH /ideas/{id}/evidence-status | Clearance requires verified spans. Product demonstrations cannot opt out. Source-to-final comparison is still required before generation. |
| GET /ideas/{id}/recordings | Producers can select up to 100 recent authorised video references from saved workspace projects. Draft projects are excluded. |
| POST /ideas/{id}/evidence-spans | Require source_artifact_id, source_sha256, source_duration_ms and half-open [in_ms, out_ms). Record feature_name, claim and event_tags. Clearance also requires review permission. Client exceptions require a written permission reference. |
| POST /ideas/{id}/verify-evidence | Optional JSON array of additional required events. S25 always requires invoice input, extracted fields, uncertain field and human check. Both verification and clearance recheck the reviewer, rights, duration and bytes. This does not enable demo generation. |
| POST /versions/{id}/cuts | Save a draft child identifier, parent_sha256, ordered source_ranges, crop, caption and narration choices. Require current parent and validated duration. No child video is rendered here. |
| PATCH /campaigns/{id}/policy | Administrators choose a designated reviewer, allowed account IDs, default reply owner and backup. Explicit null clears a reply assignment. Optional business_calendar contains workdays (Monday 0 to Sunday 6), start_hour, end_hour and ISO holiday dates in IST. Optional profile_readiness contains five manual booleans (bio, website, contact_path, free_call, pinned_post). A changed approval policy invalidates prior authorization. |
| GET /deliveries/{id}/cover-options | Producer-only list of up to 100 JPEG or PNG candidates from authorised saved projects, restricted to the current workspace and YouTube standard campaign variants. |
| PATCH /deliveries/{id}/cover | Send asset_id, asset_sha256 and previous_sha256. The previous hash may be null for a missing cover. Selecting a cover rechecks the 2 MB application limit and decoded image, revokes approval and advances held reservation revisions. Scheduled, active or published releases cannot be edited here. |
| POST /deliveries/{id}/reserve | Hold an account slot. Send campaign_id, account_id and scheduled_at. Retain canonical scheduled_at_utc for variant approval and enqueue. |
| PATCH or DELETE /release-reservations/{id} | Supply expected_revision and scheduled_at when editing. DELETE takes expected_revision in the query string. An unsent scheduled or queued publication can be recalled before lease acquisition. A change revokes prior approval and cancels pending dispatch. A lease, receipt or remote ID blocks recall. |
| GET /campaigns/{id}/operations | Producer view of the workspace team, released creative IDs, contact references, due times, incidents and reply policy. Destination account details are returned only for administrators. Enquiries, releases and incidents each return up to 200 rows ordered by descending creation time and ID. When next_page is non-null, send its enquiries, releases and incidents values together as query parameters. Each value is the last returned ID or a dash for an exhausted list. An unknown or out-of-scope anchor returns 422 INVALID_CURSOR. Reload the first page after a stale cursor. Team and account selectors retain their 200-entry cap. |
| POST /campaigns/{id}/enquiries | Record a pseudonymous contact_ref and received_at_iso, optional attribution and booking. Known source IDs must be released in the same campaign at receipt. PATCH /enquiries/{id} requires expected_revision and changes. The first reply timestamp must include an offset and cannot precede receipt. |
| GET /campaigns/{id}/weekly | Supply start_ist and end_ist. Only fully contained metric periods contribute. Per-creative and aggregate account observations stay separate. Inventory excludes later releases. The comparison panel uses only creatives available for the full window and never changes scheduling. |
| POST /campaigns/{id}/incidents | Record the failure, affected item and time lost. |

Approval of a campaign YouTube standard variant requires cover_sha256 matching the displayed image. The bulk action cannot authorize this variant without an individual cover check. A campaign job requires its stored revision link. Campaign approval and publication must use the per-destination variant flow. Revalidation at dispatch requires a consumed reservation, current reviewer and policy, the same remote account and an unchanged approved payload. The global no-spend lock remains independent of these checks.

### Campaign cut render v1
POST /api/v1/versions/{version_id}/cuts/{cut_id}/render renders a saved single center-crop draft with sidecar captions. Requires produce access and an unchanged active parent. Replays return the existing child job_id and version_id. Child delivery starts export-only with fresh QA and no inherited approval.

### Account delivery projection v1
Publication list entries include distribution (avs.account-card/1) for account-specific upload, processing, thumbnail, metadata, visibility, blocking reason and recovery hints. Only confirmed published links and allowlisted receipt fields are exposed by the projection. Hints never authorize dispatch.

### S25 comparison v1
Timeline versions bind evidence_pairs to the original uploaded recording and final video. GET /api/v1/versions/{version_id}/comparison/{span_id}/{side} returns a reviewer-only PNG for source or final at the bound midpoint after renewed clearance checks.

### Portrait cuts v1.1
One original-audio span supports center_crop or reflow_table (stack left then right half of a two-panel table).
Caption modes srt_only and burn_in both retain WebVTT. CTA occupies the last four seconds.
Only the server may populate crop_spec.logo_png from the approved Ultrion Tech campaign logo.

### Campaign capability extension v1.1
Long profiles expose chapter_runtime. An incompatible explicit required_runtime is rejected at validation.
Account card next_safe_action retry_preflight is restricted to an Instagram authorization failure before dispatch.

### Campaign logo v1
Admin PATCH /campaigns/{campaign_id}/policy accepts logo_png as raw base64 (transparent black PNG up to 96 KiB).
A new logo invalidates pending policy approvals. Future campaign jobs and cut drafts pin the validated image.
Existing version bytes remain immutable. Operations returns logo_sha256 and the campaign brand name.

Long chapter_runtimes lists supported source formats. chapter_runtime is the default.
Manim and Remotion require managed hybrid Graph 3, verified runsc images, and ordered independent
avs-scenes.json entries. Each chapter must fit the existing 180-second sandbox limit.
