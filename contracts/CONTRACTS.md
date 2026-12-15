# Cross-Stage Contracts (canonical contract definitions)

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
