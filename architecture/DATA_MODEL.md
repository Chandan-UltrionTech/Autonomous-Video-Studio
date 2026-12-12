# Data model, lifecycle and transactional rules

## Source-project provenance is mandatory
For each asset version, save a **nonempty cloud-authored runnable project/source archive** with generated source file manifest and hash, source-derived scene trace, provider session, build/render command and logs. Optional storyboard composition metadata cannot substitute. See `contracts/VIDEO_PROJECT_ARTIFACT_CONTRACT.md`. Legacy fixed-motif videos remain historical but do not satisfy new Stage 2 acceptance.


## Relational entities
- `organizations(id, name, timezone, created_at)`; `users(id, external_auth_id, email, status)`; `memberships(org_id,user_id,role)`.
- `provider_connections(id,org_id,kind,provider,encrypted_secret_ref,scopes,health,capabilities,last_test_at,expires_at,created_by)`; never store plaintext credentials.
- `provider_models(id,provider,model_id,capabilities,pricing_snapshot,observed_at,enabled)`.
- `video_jobs(id,org_id,created_by,entry_mode,brief_json,autopilot_candidate_id,stage1_connection_id,stage2_connection_id,config_json,resolved_config_json,state,priority,deadline_at,cost_limit,spent_amount,active_version_id,created_at,updated_at,request_id UNIQUE)`.
- `job_steps(id,job_id,kind,state,attempt_no,provider,external_session_id,started_at,completed_at,last_heartbeat_at,lease_owner,error_code,error_detail,usage_json,applied_settings_json)`.
- `job_events(id,job_id,step_id,seq,ts,category,payload_json,redacted,trace_id)` append-only; event sequence monotonic per job.
- `research_sources(id,job_id,url,title,publisher,observed_at,published_at,source_kind,license,snapshot_hash)`; `claims(id,job_id,claim_text,source_ids,confidence,verification_state)`.
- `video_specs(id,job_id,schema_version,version_no,content_json,sha256,created_at)`.
- `asset_versions(id,job_id,video_spec_id,version_no,project_artifact_id,render_artifact_id,metadata_hash,sha256,created_at,created_by_step_id)`.
- `artifacts(id,org_id,job_id,asset_version_id,kind,sha256,storage_key,mime_type,bytes,provenance_json,license_json,created_at,expires_at)`.
- `qa_results(id,asset_version_id,technical_json,content_json,warnings_json,gate_state,created_at)`.
- `reviews(id,org_id,asset_version_id,artifact_sha256,metadata_sha256,reviewer_id,decision,comments,platform_account_ids,decided_at,revoked_at)`.
- `publish_accounts(id,org_id,provider,remote_account_id,encrypted_token_ref,scopes,status,connected_by,last_health_at)`.
- `publications(id,org_id,job_id,asset_version_id,review_id,publish_account_id,platform,status,idempotency_key UNIQUE,remote_upload_id,remote_post_id,remote_url,metadata_json,retries,next_attempt_at,requested_by,created_at,updated_at)`.
- `autopilot_rules(id,org_id,owner_id,enabled,time_zone,cadence,genres,regions,sources,provider_policy_json,quota_json,last_run_at,next_run_at)`; `topic_candidates(id,rule_id,topic,normalized_fingerprint,sources_json,scores_json,selected_at,observed_at)`.
- `usage_records(id,org_id,job_id,step_id,provider,model,metric,value,currency,estimated,observed_at)`; `audit_logs(id,org_id,actor_id,action,object_ref,ip,metadata_json,created_at)`; `outbox_events(id,aggregate_id,event_type,payload,created_at,dispatched_at)`.

## State machines
Main generation: `draft → queued → [discovering] → researching → scripting → validating_spec → generating → rendering → qa → awaiting_review`; terminal/side paths: `failed`, `blocked_external`, `cancellation_requested → canceled`, `revision_requested → generating`, `rejected`.
Publication separate: `not_requested → approved_ready → scheduled → publishing → processing → published` or `publish_failed` / `publish_blocked` / `canceled_before_send`.

## Constraints
- DB foreign keys with `org_id` scoping; use row-level authorization on queries and optionally Postgres RLS.
- Enforce `asset_versions(job_id,version_no)` uniqueness, `job_steps(job_id,kind,attempt_no)` uniqueness, autopilot `(rule_id,window_start,topic_fingerprint)` unique as applicable.
- Approvals immutable audit events; new `asset_versions` cannot inherit review. Any modified title, description, caption, privacy, account or asset hash requires new binding approval.
- Publication insert in same transaction as approval/eligibility check + outbox enqueue. Separate worker owns external API side effect and idempotency/reconciliation.
- Clock times UTC in DB, explicit timezone only in schedule rules, UI localized.
- Soft-delete user-facing records while retention/erasure policy and legal obligations control artifacts.

## Transaction boundaries
API creation inserts job + first step + outbox. Queue consumer obtains lease and checks expected state. Completion writes artifacts/version + step result + outbox. Publish API checks approval tuple and inserts publication request + outbox atomically. External publish retries first query remote upload/post status before risking duplicate action.

## Migrations and indexes
Alembic; index `video_jobs(org_id,created_at DESC)`, `video_jobs(org_id,state)`, `job_steps(job_id,state)`, `job_events(job_id,seq)`, `reviews(asset_version_id,decided_at DESC)`, `publications(org_id,status,next_attempt_at)`, `topic_candidates(rule_id,observed_at)`; paginate and avoid ORM N+1 with batched reads. Use DB constraints for critical invariant, not frontend rules.
