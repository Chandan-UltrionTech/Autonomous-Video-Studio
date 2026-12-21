# Production platform implementation report

This records the foundation milestone. The [production continuation report](CONTINUATION_REPORT.md) and [current handoff](CURRENT_HANDOFF.md) cover the newer implementation and verified schema head.

## A. Initial audit

The existing application had a durable FastAPI worker, React control room, SQLite and PostgreSQL migrations, cloud coding-agent adapters, isolated source rendering, artifact versions, and approval-bound publishing. Manual and Autopilot fixture workflows already produced playable MP4s. The source ZIP walked the whole working directory. The README contained a local setup password. Narration depended on the retiring OpenAI Speech endpoint. Video jobs had workspace ownership and no creative project parent.

## B. Architecture

The updates extend the existing queue, storage abstraction, and VideoSpec contract. Projects group jobs and inherit their versions and outputs. Job admission snapshots the project defaults and the selected, measured reference properties. The script worker persists an optional review checkpoint bound to the draft ID and hash. Producers approve or regenerate that exact draft before source generation. Final release continues through the existing review and publication authorization.

Reference ingestion runs image decoding in the same disposable, networkless runtime used for isolated Python rendering. The API stores canonical PNGs, checksums, provenance, rights, and observations. The local voice audition uses the production speech engine. Original style demos ship as ordinary local web assets.

## C. Working and pending features

| Area | Result |
|---|---|
| Source ZIP | Source allowlist, fail-closed credential checks, exclusion of local data and private media, atomic output, and a narrow allowlist for the public demos. New source and demo files must be tracked before export. |
| Projects | Create and browse workspace projects, group multiple video jobs, apply scoped defaults, cap cumulative job reservations, and backfill legacy jobs. |
| Reference images | Bounded PNG, JPEG, and WebP ingestion, normalized private previews, reuse declarations, and analyzed color and size. API and decoder passed fixture tests. A production container run remains unverified. |
| Creative planning | Selected image facts reach the creative request. Inspect scene direction and timings, approve an exact draft, or request budgeted regeneration. Autopilot can proceed under the default policy. |
| Previews | Six playable style demonstrations with keyboard, pointer, explicit playback, and reduced-motion behavior. Local English system voice auditions use a fixed sample. |
| Existing production | A manual fixture traversed plan review, source validation, isolated rendering, revision, and final review. Autopilot produced an independently queued review item. |
| Remaining implementation | Broader reference media, editable interpretations and per-scene assignments, direct generation and semantic editing providers, self-managed coding and measured comparisons, hybrid timelines, richer project cost reporting, notification queue and sound, advanced QA, and full release acceptance. |

## D. Provider evidence

| Provider or runtime | Operations present | Verification and requirements |
|---|---|---|
| OpenAI research and Managed Agents | Research and VideoSpec generation, managed source project generation and continuation | Local provider fixtures. Live managed proof requires a billed API project with access to the configured models and authorization for paid runs. The prior billing failure is recorded in the verification ledger. |
| OpenAI Realtime | Scene narration with `gpt-realtime-2.1-mini` | Tested with WebSocket event fixtures and actual WAV normalization. Live deployment requires an authorized OpenAI key with Realtime access and usable billing. [Official speech migration](https://developers.openai.com/api/docs/guides/text-to-speech) |
| Anthropic and Google Gemini | Existing research adapters and Anthropic Managed Agents | Existing local fixture tests. Live verification needs provider keys and appropriate managed-agent deployment identifiers. Direct Gemini/Veo operations remain pending. |
| Windows SAPI and eSpeak NG | Local narration and English system voice auditions | Windows produced English default and female samples. Male English voice was unavailable on the machine. eSpeak NG remains an existing runtime path. |
| YouTube and Instagram | Existing approved publication workflows | Local HTTP fixture tests. Confirmed live publication requires configured OAuth applications, test accounts, and explicit release authorization. |

The next provider investigation confirmed that Gemini Omni 1.2 Flash uses Google's Interactions API for asynchronous generation and retrieval. Text research access and video entitlement need separate validation. Veo uses its own model API and supported duration and output combinations. Runway documents task polling and expiring output URLs that need durable ingest. These are documented integration routes. Account access and direct video execution remain unverified. [Gemini Omni model](https://docs.cloud.google.com/gemini/platform/models/gemini/omni-1-2-flash) · [Google asynchronous video generation](https://docs.cloud.google.com/gemini/platform/models/video/generate-videos-from-text) · [Veo model](https://docs.cloud.google.com/gemini/platform/models/veo/3-1-generate) · [Runway output handling](https://docs.dev.runwayml.com/assets/outputs/)

## E. Agent cost benchmark

The [creative benchmark](../quality/CREATIVE_BENCHMARK.md) defines eight repeatable cases, separate quality observations, and a cost protocol. Two six-second local workflow artifacts decoded successfully. They use the same controlled mascot scenario. Managed-versus-self-managed live measurements and the other case results are unavailable. No savings estimate is claimed.

## F. Database and storage

`0005_creative_projects` creates project ownership and assigns each existing job a dedicated project. `0006_reference_media` creates project image references. Video version, review, and publication IDs retain their original semantics. The existing object store holds normalized images under workspace-scoped keys. References have project and workspace capacity limits. Downgrading drops project and reference metadata. Back up the database and object storage before rollback.

## G. Creator workflows

The control room now has a Projects page. A creator can open a project, upload a reference when the inspector is ready, review the resulting image and palette, select images on Create Video, and request a review pause. The job view exposes creative draft review and a link back to its project. The create form includes local style demos and eligible English voice samples.

## H. Verification

See the [verification ledger](VERIFICATION.md) for commands, test counts, and caveats. The regression suite uses provider fixtures and real Chromium and FFmpeg. SQLite and PostgreSQL migration checks ran against disposable databases. All six style clips were probed and fully decoded. The baseline renderer launch failures were resolved by running the browser tests with permission to launch the native sandboxed browser.

## I. Deployment

Install the locked dependencies and run `alembic upgrade head` to apply the project and media revisions. Configure `STUDIO_PYTHON_SANDBOX_IMAGE` to an approved local image digest with Python and Pillow and make the existing isolated launcher available to the API for image uploads. The frontend proxy allows the larger body only on the project media route. See the [product guide](../operations/PRODUCT_GUIDE.md).

Rotate the local admin password formerly present in the README before sharing an older archive or checkout. The credential was removed from the working copy. Prior Git history and previously generated archives are separate copies.

## J. Release status

The local implementation covers the workflows listed above. Live cloud Video Coding Agent output, cloud speech, actual isolated image-container execution, and approved publication still need authorized external runs. The broader multi-engine production and editing requirements remain open as implementation work. [Current handoff](CURRENT_HANDOFF.md)
