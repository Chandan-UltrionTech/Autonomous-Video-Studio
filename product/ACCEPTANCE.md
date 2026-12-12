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
