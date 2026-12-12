# DYNAMIC_VIDEO_E2E_PROOF — Non-negotiable tests for the corrected product

## Why these tests exist
A previous in-progress application obtained real hosted agent session IDs and generated valid 12-second MP4s, yet Stage 2 merely created a restricted `composition.json` consumed by fixed Python rendering functions. **Real MP4 + cloud session alone does not prove our product requirement.** Every acceptance gate below verifies code authorship as well as rendering.

## DG-01: Cloud agent authors scene-specific executable source
Select Stage 1 OpenAI and Stage 2 OpenAI managed agent, submit: "Firefly mascot animated explainer with beating wings, glowing abdomen, three expression changes and synchronized narration." Retrieve full project and inspect generated source. Must contain actual executable implementation of these requested behaviors, not just motif selections. Record source file list and hash.

## DG-02: Distinct prompt changes actual implementation
Create a second video with materially different direction, e.g. "Comic-style detective walking through a rainy station with panel transitions, dialogue and percussive music." Compare generated source trees and render results; meaningful code and scene behavior must differ. Different colors/headlines in the same hardcoded layout do **not** pass.

## DG-03: Real render of exact cloud-generated source
Render in managed cloud or extract and build project in isolated hybrid worker. Log executable command, pinned dependencies, runtime image ID and final MP4 hash. Prove renderer consumes generated files. FFprobe-check dimensions, fps, duration, video/audio streams; decode representative/full frames; ensure website playback works. Do not substitute stock/dummy MP4.

## DG-04: Creative audio preserved
Stage 1 specifies spoken narration, voice characteristics, 2+ scene-specific effects and music mood. Stage 2 code/assets implement those; audio helper may mix. Verify audible result and saved source/stems. Fixed eSpeak + chime/swoosh/click as the *only* sound vocabulary fails unless explicitly requested as a fallback and labeled accordingly.

## DG-05: Revision edits generated code and invalidates approval
Submit timestamped change to existing job. Verify cloud session consumes previous project; actual source changes, output MP4 hash changes and old approval cannot publish new version. Record diff/source hash, review record and new QA result.

## DG-06: Genre-only request and empty Autopilot
With only genre, discover a matching source-backed topic then run identical dynamic Stage 2. With empty manual prompt/topic/genre and explicitly enabled Autopilot, trend discovery must succeed using actual sources or report no verified topic. Neither may silently generate a canned video.

## DG-07: Provider choice is real
With credentials, verify genuine OpenAI Agents API and Claude Managed Agents sessions (or report `BLOCKED_EXTERNAL` with exact entitlement/key reason). Store provider-specific session ID and download project artifacts. Selecting Claude cannot silently execute OpenAI and still say Claude.

## DG-08: Speed, quality, cost control
Change Fast/Balanced/Studio and advanced settings. Observe applied provider settings, render width/fps, worker concurrency, codegen iteration caps and spending policy. Unsupported speed features must be accurately disabled, not fabricated ETA/performance.

## DG-09: Human approval and real publishing
Attempt upload before review: denied before provider API call. Approve exact MP4 digest and metadata/target accounts, publish to test account using official authorized API, store actual remote ID/URL and processing confirmation. If platform approval unavailable mark `BLOCKED_EXTERNAL`, not PASS.

## DG-10: Security and reproducibility
Cloud-created project never receives OAuth tokens; malicious generated source is isolated, no host mounts/Docker socket, no sensitive env, bounded time/disk/network. Saved project, assets and lockfile can rerender to a valid output with no new creative-agent call. Validate archive traversal/zip bombs, rights data, and recovery after worker crash.

## Evidence format
For each DG gate include date/time, job ID, Stage 1 provider, Stage 2 provider, agent session ID, source bundle hash, generated scene files, render command + log, MP4 hash + FFprobe summary, screenshot/video playback check, QA report, revisions/publish references. Status must be PASS, FAIL, BLOCKED_EXTERNAL or NOT_RUN. A fake provider, test fixture, or canned legacy render is never sufficient.

## Blocking rule
**Do not call the product complete** unless DG-01, DG-02 and DG-03 pass at least for one available real Stage 2 cloud provider and all launch-gate conditions are met. A provider requiring permission may be BLOCKED_EXTERNAL individually, but provider selection/UI must state it accurately. The owner wants the full product; report incomplete integrations precisely rather than hiding them.
