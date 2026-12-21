# AVS Creative Production 2.0 | Local build report | 17 December 2026

**Current budget is INR 0.** No external providers were charged by this work. Nothing was published or deployed. The current local process reports no-spend enabled. No changes were made to real credentials. This report covers the local working tree.

## What works today

Follow the [local guide](../operations/PRODUCT_GUIDE.md) to rehearse an idea, attach footage, seek by line and save a captioned preview. A local server receives the text. The selected video stays in the browser. The test used Windows SAPI and FFmpeg, two lines, a one-second generated clip and a 390-pixel viewport. It exercised cancel and retry, downloaded the recording and discarded the link after an aspect change. The recording decoded at 1280 by 720 with VP8 and Opus. Both tracks ended within 0.4 seconds of the WAV duration. The database had zero production jobs and zero budget reservations. A timing preview excludes the original audio. It has no production approval or publication path.

- [Recorded browser test](../.studio-data/zero-budget-1217/timing.webm) and [sample frames](../.studio-data/zero-budget-1217/export.jpg)
- [Mobile controls](../.studio-data/zero-budget-1217/timing-mobile.png)
- [Six-second narrated firefly MP4](../.studio-data/zero-budget-1217/local-take/firefly.mp4) and [captions](../.studio-data/zero-budget-1217/local-take/captions.srt). This separate controlled render combines local speech, animated artwork and chimes at 720 by 1280, 24 fps. Measured loudness was -18 LUFS with a -1.5 dBTP true peak.
- [Earlier evidence ZIP](../.studio-data/zero-budget-1217/AVS-local-evidence.zip) contains 19 verified files. Browser export evidence and final suite logs are separate.

## How spending is controlled

The backend defaults to blocking external execution. Only the exact environment value STUDIO_NO_SPEND=0 opts a process out. The sample configuration and Compose default to protection. Leave the setting enabled. Requests and saved provider keys cannot turn it off. The guard covers provider clients, remote storage, realtime speech, discovery, coding workspaces, budget reservations, generation, paid editing, autopilot and publication. Health and readiness surfaces report the policy. The creation and scheduling screens explain why actions are unavailable.

This is an application control. It cannot stop previous builds, unrelated services or requests already in flight. Check each running service before relying on it. Existing deployments were left untouched.

## Engineering and recovery

- Direct measurements cover silent or clipped speech, black frames, static holds, repeated motion and isolated effect timing. Ambiguous audio is excluded from precise onset claims. Static holds still need creative review.
- The existing Lake Magadi artifact measured about 24.71 seconds of near-static imagery across 45 seconds. Review selection now includes the opening and final six seconds. This diagnoses the existing render. It does not establish a quality improvement in a new production run.
- Runtime selection respects supported engines and explicit locks. The WebGL path stages pinned dependencies and licenses and checks actual script use. The compound fixture consumed a character rig and mixed the supplied audio. A negative control covered unused assets. [WebGL frames](../.studio-data/zero-budget-1217/webgl/frames.png)
- Local process termination tests covered submission, collection and final assembly. Checks included lease expiry, reconciliation and avoiding duplicate delivery. Cloud responses were isolated test fixtures.
- A disposable PostgreSQL backup restored four byte-verified objects including source ZIP, WAV, SRT and MP4. The restored video decoded. SQLite and PostgreSQL migration checks passed.
- Benchmark validation checks matching assets and budgets, attempts, outcome variation and time-specific reviewer notes. Thirty slots remain empty pending real paired runs and independent reviews.

## Evidence and remaining work

| Check | Result |
|---|---|
| Full backend with PostgreSQL before the final UI change | 342 passed, 10 skipped |
| Full backend with SQLite before the final UI change | 337 passed, 15 skipped |
| Final browser rehearsal and no-spend tests | 12 passed |
| Final client build, Vitest and Playwright | Build passed with a bundle size warning, 24 unit and 21 browser tests passed |
| Ruff and Git whitespace checks | Passed |

[Command history and results](VERIFICATION.md) and [local logs](../.studio-data/zero-budget-1217/). The full suites overlap. Their counts should not be added.

The later [runtime verification](CP2_RUNTIME_VERIFICATION_2026-12-17.md) covers MinIO, guest isolation, reference inspection and standalone Manim and Remotion renders. Managed production integration remains open. Live manual and autopilot runs still require the managed video coding agent to return video-specific executable source, a project and a validated MP4. Live provider recovery, fresh matched comparisons, human review, approved publication and deployed behavior remain unproven. Keep launch gates open.
