# Approval and publishing specification

> **Status (2026-12-21):** Local approval-hash enforcement, multi-account delivery variants, global scheduling (`use_global_schedule`), and interrupted-upload recovery are verified offline (`STUDIO_NO_SPEND=1`). Real authorized OAuth uploads to YouTube/Instagram test accounts and confirmed post receipts remain part of the live pilot gate.

## Approval model
Reviewer sees actual MP4, spec, script, claims/sources, QA, metadata and destination accounts. Approve action records actor, exact artifact SHA256, exact metadata SHA256 (title/caption/description/privacy/target account list), expiration if configured. Revision or metadata modification invalidates previous approval. API/database checks mandatory. A reviewer cannot approve one version and publish another. Organization may require second approver.

## YouTube
Use OAuth 2.0 with necessary scopes, correct current platform requirements, resumable upload via YouTube Data API `videos.insert`; allow selection/edit of mandatory title, description, tags, privacy and applicable audience/disclosure flags. Detect upload session final state and store true ID/URL; policy/quota restrictions are external blockers, not success. Official: https://developers.google.com/youtube/data/guides/uploading_a_video and https://developers.google.com/youtube/terms/required-minimum-functionality .

## Instagram
Use Instagram API authorized for eligible professional accounts with content publishing permissions. Common flow: validate media hosted at accessible HTTPS URL, create appropriate reel media container, poll status, publish container, reconcile remote media ID/permalink. Verify current API version/auth flow/permissions in Meta docs before coding. Do not promise personal-account publishing or bypass app review.

## Postiz
Optional third-party publication abstraction if connected account/API access is real and terms are acceptable. Map platform capability and target selection, scheduling and idempotency; don't infer that connecting Postiz automatically grants Meta/YouTube API permissions.

## Workflow
`ready` only after approval; `publish_requested` validates approval/actor/targets/metadata and inserts transactional outbox+idempotency record; worker obtains target-specific lock and rechecks approval, uploads/schedules, polls for remote completion, stores remote ID and URL, handles rate limits and quota. If remote response times out, reconcile remote post before retrying upload to avoid duplicates.

## Publishing QA
Use expected portrait format, correct upload codec/size/duration, captions/title length/privacy, target account permission, disclosure/commercial content flags and rights. Reviewer must know target account and post timing. Publication is never inferred from API request acceptance alone; distinguish queued/uploading/processing/visible/public.

## Scheduling
Post approval immediately or schedule by timezone; duplicate safe; if approved data changes, cancel old scheduled job and require reapproval. Manual pause and revoke consent honored until actual external publication.
