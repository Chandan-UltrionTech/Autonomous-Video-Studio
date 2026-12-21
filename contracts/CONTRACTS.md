# Cross-Stage Contracts (canonical contract definitions)

### Local no-spend policy v1

STUDIO_NO_SPEND defaults to on. Only the exact value 0 opts a server process into remote operations. A user request cannot change it. New remote work fails with NO_SPEND_MODE (409) before reservations. Hold background provider and publisher queues. Keep local reads, drafts, storage and offline tools available. External HTTP, including S3, and realtime speech are blocked. Existing in-flight operations require separate reconciliation.

Graph 3.0.0 managed coding protocol v1 binds verified inputs to the job and collects project.zip and production-manifest.json under outputs/turn-N. A preview turn also requires preview.jpg. Only collected and hashed outputs are completed checkpoints.

## Stage 2 contract precedence
`contracts/VIDEO_PROJECT_ARTIFACT_CONTRACT.md` and `contracts/VIDEO_PROJECT_MANIFEST.schema.json` v2 define mandatory actual executable video source. `composition.json` is optional metadata, never the sufficient cloud-agent output. The `ProductionProvider` adapter creates **separate VIDEO CODING AGENT** sessions invoked by the application; the BUILDER AGENT is never the runtime video producer. `contracts/RUNTIME_CONTRACT.md` supersedes builder-authored `contracts/IMPLEMENTATION_V1.md`.


## Common rules
All API payloads: JSON, versioned `schema_version`, UUID IDs, UTC ISO timestamps, Pydantic validation, no raw provider-specific objects exposed to clients. Record `provider_id`, `model_id`, `remote_session_id`, `attempt_id`, applied settings, costs and observed events. Every artifact has immutable URI, MIME, SHA256 and provenance.

## Adapter interfaces

Stage 1 structured responses are validated against the original application or specialist schema after
provider-specific translation. For OpenAI strict output, string length limits are also sent to the
provider. On invalid output, the existing `SPEC_INVALID` code carries a safe message distinguishing
malformed JSON from a schema violation. Schema violations identify the field path and failed
constraint without including response values or model-supplied map keys.

OpenAI fact-check wire contract 2 uses a distinct specialist request identity. Checkpoint
recovery reuses completed previous-contract work and blocks ambiguous previous dispatches.
A recorded previous-contract `SPEC_INVALID` can use the new request identity. A failure
recorded under the new identity remains final for that request.

Specialist prompt bundle `2.0.0` sends role instructions in the provider's system
instruction field. Previously recorded request identities take precedence on
recovery. New request identities include the full system prompt via its SHA-256.
Budget estimates include resolved skill guidance, the translated response schema,
system instructions and the existing per-image token allowance.

New production jobs pin storyboard wire contract `2.0`. Each narrative scene
may contain up to four ordered shots that partition its integer-frame interval.
The canonical VideoSpec continues to carry scene-level narration and evidence.
The director brief carries the full shot direction and cut timings. Scene
production contracts bind every shot in the scene to the dependency fingerprint.
First-draft screenplays for those jobs may retime suggested beats within the
exact video duration. Revisions retain the existing scene order and timings.

Reference video observations support three to six chronological sample times.
New observations retain full-clip coverage and add strong visual-change samples
when distinct. Existing three-sample observations remain readable. The
consent, workspace and integrity checks for pixel delivery still apply.
New normalized clips also record detected cut intervals and coarse between-cut
motion. These are proxy measurements derived from sampled pixels, with their
sampling rate recorded. Older references may omit them.

Standalone paid operations use an explicit actor-authorized ceiling in integer
USD micros. A reservation links to the intelligence operation and the provider
call links to that reservation. Both contribute to workspace and project budget
exposure. A committed call with missing billing evidence keeps its hold and
cannot be resubmitted automatically. Invoice reconciliation settles the held
reservation through the shared billable-event ledger.

Structured specialist context manifests version 1.0 record hashes of the
system instructions, resolved prompt and provider schema, plus media count
and token-estimate inputs. Production-run responses expose the manifest only
when recorded. Raw prompt text, reference pixels and credentials are excluded.

Production runs created for storyboard contract 2.0 record graph version
2.0.0. Recovery resolves the stored engine and version through the graph
registry and preserves the existing checkpoint thread. Supported historical
versions share the checkpoint-compatible topology. Unknown versions fail closed.

Creative critique report 1.1.0 binds visual findings to actual QA frame
sample IDs. Timestamps and shot IDs are derived from the renderer's sampling
metadata. Only grounded source or scene repair findings can trigger automatic
creative source repair for a new storyboard contract.
The repair plan filters targets to the current screenplay and records whether
scene-parallel production can reuse unaffected sources. Unscoped findings use
the full scene set. Whole-project coding continues through its own input contract.

New LangGraph jobs using storyboard 2.0 pin `creative_direction_version` in
the quoted production plan and bound first-draft scene count with `max_screenplay_scenes`.
References with scene bindings and revisions keep their scene identities.
Unspoken scenes can omit speech and speech captions under this version of direction.
An enabled narration track requires at least one spoken scene. New LangGraph jobs with creative criticism enabled
also pin `critique_evidence_version` 1.2.0. Critique reports at that version may
contain up to twelve chronological frame samples around selected shot boundaries.
Coverage includes the reviewed video SHA-256 and the audio measurement status.
Sample-grounded findings store the criterion and the model's reported confidence.
The review reports `full_av_review: false` because the critic sees sampled frames
and can use technical audio measurements. Full-stream decode remains mandatory.
An exhausted repair budget or an unassessed creative criterion can require human
review. Historical critique reports without coverage remain readable.

When a new production has an explicit speech cast, the screenwriter can
author ordered dialogue turns using only pinned speaker IDs. The canonical
VideoSpec carries the turns and their spoken transcript. The broker uses
the existing cast configuration and the same scene timing and budget gates.

For new LangGraph jobs, an explicitly selected fictional genre with a manual
premise can use the `fiction` evidence policy. Its evidence ledger and scene
claim lists are empty. Source-driven and factual jobs keep the mandatory
evidence path. The creative prompt identifies the story as fictional.

```python
class ResearchProvider(Protocol):
    async def test_connection(self, connection): ...
    async def capabilities(self, connection): ...
    async def produce_research(self, brief, config): ...
    async def produce_video_spec(self, research, brief, config): ...

class ProductionProvider(Protocol):
    async def test_connection(self, connection): ...
    async def capabilities(self, connection): ...
    async def create_session(self, video_spec, director_brief, input_assets, optional_starter, settings): ...
    async def get_status(self, remote_session_id): ...
    async def read_events(self, remote_session_id, cursor=None): ...
    async def retrieve_artifacts(self, remote_session_id): ...
    async def request_revision(self, remote_session_id, feedback): ...
    async def request_cancel(self, remote_session_id): ...

class RenderProvider(Protocol):
    async def validate_project(self, project_manifest): ...
    async def render(self, agent_authored_project_archive, validated_project_manifest, settings): ...
    async def get_progress(self, render_id): ...
    async def cancel(self, render_id): ...

class PublishingProvider(Protocol):
    async def authorize_account(self, auth_code): ...
    async def validate_account(self, account): ...
    async def validate_media(self, artifact, metadata): ...
    async def publish(self, approved_manifest, idempotency_key): ...
    async def check_status(self, remote_upload_id): ...
```
Protocol names are internal application abstractions, not claims about vendor SDK signatures. For unsupported operations, return typed `UnsupportedCapability` without pretending success.

## Base payloads
`CreateVideoRequest`: `{entry_mode: manual|autonomous, topic?, genre?, style_id, audience?, language, target_duration_seconds, aspect_ratio, stage1:{provider,model,connection_id}, stage2:{provider,model,connection_id,execution_mode}, stage3:{qa_provider?,destination_account_ids,approval_required:true}, generation:{preset,priority,timeout_seconds,max_iterations,max_cost,render:{width,height,fps,codec,concurrency}}, brand_profile_id?,auto_rule_id?}`.
`VideoSpec`: machine-validated `VIDEO_SPEC.schema.json`; separate detailed human-readable `director_brief.md` generated from same data.
`ProductionManifest`: validated `VIDEO_PROJECT_MANIFEST.schema.json` version 2.0.0. Requires provider session, video_spec hash, full director_brief hash, **nonempty generated_source_files**, buildable source archive, runtime/command, assets/provenance, applied settings and render result; `composition.json` is optional, never a source-code substitute.
`ArtifactRecord`: `{id,job_id,version,kind,uri,sha256,mime,bytes,origin,created_at}`.
`QAReport`: `{asset_version_id,technical_pass,decode_pass,audio_present,duration_seconds,width,height,fps,black_frames,silence_segments,caption_safezone_warnings,source_claim_warnings,rights_warnings,gate:pass|needs_review|fail}`.
`ApprovalRequest`: `{asset_version_id,artifact_sha256,metadata_sha256,targets:[{account_id,platform}],title,caption,privacy,scheduled_at?,confirm_publish_policy:true}`.
`Publication`: `{id,asset_version_id,review_id,account_id,platform,status,remote_upload_id?,remote_post_id?,remote_url?,last_error?}`.

## Error taxonomy
`AUTH_REQUIRED`, `API_PERMISSION_DENIED`, `PROVIDER_UNAVAILABLE`, `RATE_LIMITED`, `QUOTA_EXCEEDED`, `PAYMENT_REQUIRED`, `UNSUPPORTED_CAPABILITY`, `REMOTE_SESSION_LOST`, `ARTIFACT_MISSING`, `SPEC_INVALID`, `SOURCE_UNVERIFIED`, `ASSET_RIGHTS_UNVERIFIED`, `RENDER_FAILED`, `VIDEO_INVALID`, `QA_FAILED`, `APPROVAL_REQUIRED`, `APPROVAL_STALE`, `PUBLISH_ACCOUNT_INVALID`, `PUBLISH_PROCESSING_FAILED`, `RETRY_EXHAUSTED`, `CANCELLED`, `INTERNAL_ERROR`. Include retriable boolean, provider request ID, redacted message and user action.

## Remote async lifecycle
`create` → persist pending remote session correlation → remote status/events → collect/download immutable artifacts → validate → checkpoint. On create timeout, use idempotency/correlation metadata and reconcile remote sessions before re-creating. On artifact download, checksum and verify file MIME, sizes and paths. Use queue-delivered events plus polling fallback.

## State invariant
Publishing authorization must be checked transactionally immediately before side effect. Approval must bind `asset_sha256`, `publication_metadata_sha256`, and `target_account_ids`. Editing any field produces a new approval request.

Production finalization inserts a video version with its complete provenance, including its production timeline identifier when one is generated. The version, its artifact records, timeline record, and review-ready transition commit together. The version and artifact rows are immutable from their first insert.

### Motion skill 1.0
New ZIP versions can opt in with `avs-motion: 1.0` in SKILL.md and an adjacent `motion.avs`. The motion_v1 policy runs only after administrator approval and selection for video_coder. Existing instruction_only versions never opt in retroactively. The ASCII postfix program maps normalized t to a scalar. At most 128 tokens, 4096 bytes, finite intermediate values within +/-10000 and outputs within +/-8. Operators are + - * sin cos abs exp. No imports, branches, I/O or external dependencies. The coding agent receives generated/motion.json with 61 evenly spaced samples, plus program and output digests. An execution record proves generation, not use by authored source.

### Development skill 1.0
New ZIP packages can request avs-development: python or node. The entry point scripts/motion.py or scripts/motion.js receives no external permissions and emits a JSON array of 61 finite normalized motion samples on stdout. The worker requires STUDIO_DEV_IMAGE (immutable local Linux image ID) and STUDIO_DEV_APPROVED_PACKAGES (comma-separated SHA256 allowlist) plus active admin approval. Admission pins the exact image. Revocation, missing tooling, a changed image or invalid output blocks delivery. Each execution gets a disposable offline container. The pinned input ZIP is its restoration source. The final renderer never installs the skill.

### Repair fallback 1.0
New LangGraph jobs with creative criticism can pin a reviewed technically valid candidate before a repair. The snapshot binds the production run, attempt, audio plan, source, review, inventory and rendered deliverables. On a failed repair preview, QA failure or render failure, verify the snapshot again and return the prior candidate for human review. Never restore a reservation, charge, approval or external dispatch state from the snapshot. Unknown provider outcomes, security failures, cancellations and lost leases still propagate.

### Claude source delivery 1.0
For newly admitted LangGraph jobs, authorized source PNG, WAV and MP4 objects above the legacy inline capability or requiring timed media must have an explicit Claude Managed coding route. A 24 MiB aggregate production policy leaves archive headroom. Stage verified files in bounded temporary streams and upload with individual file IDs. Preserve old snapshots and keep the legacy inline limit on other routes. This transport does not guarantee that a particular output runtime can embed every input type.

### Script review 1.0
execution.script_review is an optional LangGraph-only critic call per screenplay draft. It uses the configured critic model, metering and separate operation identity. The screenplay digest and explicit scene IDs bind its advisory findings. Script notes are visible on creative_plan and supplied to storyboarding. They cannot authorize publication or alter evidence eligibility.

### Timeline measurements 1.0
Technical QA analysis.near_static_intervals records FFmpeg freeze detections after scaling to 360px width at -50 dB noise threshold and 0.75 s minimum. quiet_overlap_seconds measures overlap with silencedetect when audio exists. Intentional holds and silence are valid. These measurements alone never fail QA or award creative scores.

### Stem mix 1.1
New storyboard 2.0 LangGraph admissions pin stem_mix_version 1.1. Authored separate music and effects respond to narration with an 8 ms attack, 80 ms hold and 180 ms release. Simultaneous loud stems share a smooth peak ceiling before final normalization. The raw direct-mix and legacy 1.0 paths retain their previous behavior. The mix reports decoded sample counts and source hashes for each used stem.

### Self-managed development workspace 1.0
Only a newly pinned full-project LangGraph self_managed_openai run with administrator-enabled STUDIO_DEV_PREVIEWS=1 and a successful isolated toolchain probe gets the development_preview tool. The worker takes an immutable snapshot of the attempt project, excluding inputs and parent directories. Four calls per coding loop at most. Guest actions are python, node, typescript (type checking), media (FFprobe) and preview (one Web Canvas frame). The worker runs only a pinned container entrypoint. Captured output is untrusted. Snapshots and previews are internal to the attempt and never grant approval. An image change blocks further execution.

CP2 audio v1 accepts execution.music_catalog_sha256 and execution.sfx_catalog_sha256 as optional immutable selectors for reviewed public WAV records in the workspace's operator-configured STUDIO_AUDIO_CATALOG. The selector hashes the entire canonical record including rights and content hash. No prompt or client URL is fetched.

CP2 execution bindings v1. Graph 3.0.0 accepts execution.mcp_tools (up to 12 read-only names mapped to exact approved schema digests) and execution.library_version_ids (up to 24 immutable workspace version IDs). Both enter the quote. Required dependencies must be reviewed, production-licensed and unexpired at bind and materialization time. No endpoint, password, provider header or tool definition can be supplied by a production request.

### Graph 3 repair evidence v1
Each planned patch binds job, production run, candidate ID and SHA-256, canonical scene IDs and window.
Record modality, observation, severity, confidence, priority, instruction, cost estimate, constraints and comparison.
Static intervals alone are diagnostic. Do not schedule unsupported or zero-confidence changes.

### Optional native critic v1
execution.av_evaluator accepts provider gemini, exact model, optional connection_id, authorized (default false)
and optional max_cost_usd per candidate. Authorization never overrides no-spend. Reserve a tariff-based forecast
inside the job ceiling before a native call. Save intent keyed to run, model and MP4 hash. Ambiguous dispatch
requires reconciliation. A forecast is not provider-confirmed cost. Failure or insufficient headroom leaves review partial.
