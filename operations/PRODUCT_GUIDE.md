# Autonomous Video Studio production guide

## Build and rehearse locally

AVS starts with **no-spend mode on**. Keep it on for a free meeting demo. On a single-workspace local installation, an admin can select **Turn off no-spend mode** above the page content and then **Allow charges for 15 minutes**. Cancel with **Keep protection on**. Once allowed, the banner shows when protection resumes. **Turn on no-spend mode** restores the guard immediately for new operations. Calls in progress may finish and incur charges. Queued jobs, autopilot and previously approved publishing can resume during the window. Signing out does not shorten it.

The local control requires the same updated code, database, loopback HTTP configuration and policy across API and workers. The default local Compose setting is `STUDIO_NO_SPEND=local-ui`. An unset value also allows the control on a local single-workspace installation. Set `STUDIO_NO_SPEND=1` to lock protection on. The legacy operator override `0` forces protection off. Other values fail closed. Explicit locks take precedence over the UI. Existing services need to load the new build and configuration. Window changes are recorded in the workspace audit log. Stored credentials and approvals alone cannot switch modes.

Run `.venv\Scripts\python -m studio local-status` from the repository root. It checks the current process and local tool files without opening a workspace database. Check the API process separately at `/api/v1/health/live` for `data.no_spend`. Existing processes and containers must be running the updated code to enforce the policy. Older services, prior remote jobs, database hosting, unrelated programs and costs already incurred remain outside this guard.

1. Open **Create video** and choose **I have an idea**.
2. Expand **Rehearse narration locally**. Type up to five English lines, or select **Use topic**. Keep the total under 321 characters and the recording within 30 seconds.
3. Choose **Rehearse lines**. The server uses Windows system speech or eSpeak NG and FFmpeg. An unavailable engine produces an error and no online fallback.
4. Play the take and compare its duration to the target. Lines highlight at their measured start and end times. The measurements use audio energy and can miss very soft sounds.
5. Select a line to seek. Choose **Try with local video** to preview a muted MP4 or WebM in portrait, landscape, square or 4:5. The clip stays in the browser. Short footage holds its last frame and long footage ends with the narration.
6. In a supported browser choose **Export timing video**, keep the tab visible and select **Download WebM** when ready. This real-time recording includes the rehearsal voice and embedded caption text. It excludes the original soundtrack. Changing the clip or aspect clears the export. This preview cannot approve or publish a video.
7. Download **WAV**, **Download WebVTT** and **Download captions** before editing or leaving the step. Each line becomes one SRT cue. The rehearsal is temporary and creates no production job. Draft text sent to this tool goes to the AVS server, so use a local server for local-only work.

In this mode provider-based creation, discovery, spending authorization, remote tool access, remote object storage, autopilot execution and publishing are paused. Use local object storage with a local database. Existing saved reviews and drafts remain accessible. The following sections describe workflows with authorized integrations.

## Connect providers and choose models

Open **Connections** to add or rotate a workspace credential and test provider access. A managed provider's read probe can confirm model visibility and session access. Write access and project export require a real approved cloud run. Environment credentials are available only to the workspace selected by `STUDIO_PROVIDER_WORKSPACE` as configured in the deployment.

Set workspace defaults for research and video coding under **Workspace model defaults**. An explicit job choice takes precedence. A preset fills editable form settings for Create Video or Autopilot. The values you submit apply to that job or rule, with workspace defaults filling gaps when each job is queued. Older connection-level model settings remain usable. OpenAI Agents defaults to `gpt-6-sol` where no model is set. A provider rejection surfaces an error and preserves the original selection.

The effort selector appears for verified model and provider combinations. OpenAI Responses and Agents have separate mappings. Claude Messages and Managed Agents use different payload fields. Gemini 3 uses thinking levels, and the supported Gemini 2.5 Flash model uses token budgets for the displayed choices. For a new model, omit effort until the adapter has verified support.

Choose **Check setup** to probe model visibility, check the workspace budget, and validate any selected publishing destinations. A check creates no job and starts no provider session. Render readiness is based on the worker's installed tools. Model visibility does not verify billing capacity or managed session creation entitlement.

## Follow, review, and recover a job

Open **Jobs** to see stages, completed outputs, and worker activity. An authenticated job opens its saved script, director brief, narration checkpoints, current and past video versions, and bounded text previews of source files in the actual authored archive. Narration previews are AI-generated. The artifact download panel provides the original objects.

Use **Notifications** to adjust personal categories and toasts, mark updates read, or dismiss them. Narration notifications open the exact saved audio checkpoint. Review and publication notifications open the job that produced them.

Select **Retry job** after a render failure to retry the stored project from its render checkpoint. An OpenAI session paused by its provider budget can continue through **Authorize continuation**. Enter an additional amount within the already approved job budget. Studio updates the existing session's absolute limit and follows it without sending another turn. Claude budget interruptions preserve the managed session reference for operator recovery. Provider account credit and usage limits show separate failure categories.

Approve the exact video version, destination accounts, and release metadata in Review. A targeted revision creates a new version and revokes previous approval eligibility. Schedule or request publishing only after the current version is approved. Verified destination post links appear in **Publishing**.

## Deploy and configure

Back up the database and object store together before changing the deployed schema. Use SQLite's consistent backup facility for an active local database or use a PostgreSQL backup against the deployed database. Record the current revision with `alembic current`, run `alembic upgrade head`, and verify the head and application readiness before resuming workers. Revision `0009_studio_completion` adds `provider_operations`, `timeline_revisions`, `edit_sessions`, and usage project/operation lineage on top of `0008_usage_reporting`. Downgrade removes schema additions introduced by the down-migrated revisions. Restore the paired database and object-store backup for full recovery.

### Rotate the historically exposed local administrator password

The prior README password still matched one administrator in the audited local SQLite database. With the database owner's authorization, configure the target installation's normal database environment and run `python -m studio rotate-admin-password --workspace <slug> --email <admin-email>` from an interactive terminal using the app's environment. Enter a new password of at least 14 characters twice at the hidden prompts. Confirm the reported number of revoked sessions, verify the new login in a fresh browser session, and check the audit log for `member.password_rotated`. Review retained archives and history before distributing them.

- Run `alembic upgrade head` before starting the API and worker. Revision `0003_stage_outputs` adds narration artifact records and per-user notification receipts. Revision `0004_notification_settings` adds preference and dismissal fields with server defaults. Existing video version and artifact constraints remain in force. Back up the database and object storage before rollback. Downgrading these revisions removes the corresponding preview and notification records.
- Revisions `0005_creative_projects` and `0006_reference_media` add creative projects, backfill existing jobs, and enable project reference records. Back up the database and object storage before downgrading. Downgrading removes project and reference metadata while stored object bytes remain on disk.
- Revision `0007_voice_audio_platform` adds speech provider/model/voice/QA metadata to `stage_artifacts` and creates the `custom_voices` table for workspace-scoped synthetic and consent-verified custom voices.

## Speech providers, voice browser, and targeted regeneration

Open **Connections** under **Speech & voice models** to configure OpenAI Realtime (`openai_realtime`), ElevenLabs (`elevenlabs`), Google Gemini TTS (`gemini_tts`), Azure Speech (`azure_speech` with `region`), Cartesia (`cartesia`), Deepgram (`deepgram`), or a self-hosted Kokoro-FastAPI server (`self_hosted_kokoro`).

- For `self_hosted_kokoro`, operators must explicitly set `STUDIO_SELF_HOSTED_TTS_ALLOWLIST` (comma-separated base origins, e.g., `http://127.0.0.1:8880`). Non-allowlisted URLs, embedded credentials, and cloud metadata IPs are blocked. Cloud API keys are never forwarded to self-hosted endpoints. Self-hosted inference avoids per-character cloud API charges, but host CPU/GPU, memory, electricity, and operations costs still apply.
- Google Gemini TTS (`gemini_tts`) is validated separately from Gemini research access (`gemini`) because API keys may have different model entitlements.
- Optional speech adapters can be disabled via `STUDIO_DISABLED_SPEECH_PROVIDERS` (comma-separated provider IDs).
- Open **Create video**, **Autopilot**, or a **Project** to browse discovered voices, filter by language/favorites, audition samples (paid dynamic previews require explicit confirmation), assign multi-speaker character casts, configure capability-gated performance settings and pronunciations, and preview estimated narration costs.
- Voice replication (`POST /api/v1/speech/custom-voices/clone`) is disabled unless `allow_voice_cloning` is enabled in **Settings** and explicit verifiable consent and rights declarations are recorded. Revoking a custom voice fails active productions safely without silent substitution.
- On **Job detail**, use **Regenerate scene audio** to re-synthesize individual scene stems into new immutable `StageArtifact` records and re-render the audio mix and captions without re-running Stage 1 or Stage 2.

## Original packages in Skills

Every account can open **Skills** and download the original upstream packages for Three.js, Watch, REA Video, Shot Director, and Webapp Testing. AVS pins the package archive hash when a job selects one. Watch appears in the catalog with agent use blocked because its original workflow requests host setup and direct credential handling. AVS can still analyze authorized uploaded reference media through its existing reference pipeline.

To enable the upstream workflows natively, deploy isolated runners with pinned dependencies and expose reviewed operations through AVS. Use a per-job work directory, capped resources, scoped input and output paths, and denied network access by default. Provision any provider access through the AVS broker, and validate each runner using authorized clips or project previews before making it available to workspaces.

| Package | Native runtime requirement |
|---|---|
| Three.js | Bundle pinned Three.js modules and any approved loaders or decoders with the project. Verify local module resolution and deterministic frame capture in the renderer. |
| Watch | Provision a media runner with pinned Python, yt-dlp, and FFmpeg/FFprobe. Route authorized URL downloads through an allowlisted fetcher and transcription or vision through the provider broker. Review the exact scripts and their input/output boundaries before enabling execution. |
| REA Video | Install the pinned REA CLI and its media dependencies in the analysis runner. Give it only staged, authorized media and route optional model calls through the broker. |
| Shot Director | The original package is Markdown guidance and references. Its shot-planning workflow needs no separate tool runner. |
| Webapp Testing | Provide pinned Playwright and Chromium in a test runner that can reach only the specific job preview or local server within its isolation boundary. Expose structured test results and screenshots to AVS. |

## Projects, references, and plan review

Open **Projects** to create a project with a brief, audience, style, language, and optional reservation limit. Queue a video from the project to prefill its creative settings. Open a job's **Project videos** link to return to its project.

References accept still PNG, JPEG, WebP, H.264 MP4, WAV and MP3 up to 8 MiB. Video and audio are limited to 30 seconds. Set `STUDIO_PYTHON_SANDBOX_IMAGE` to an approved local Linux image with Python, Pillow, FFmpeg and FFprobe, and provide the API with access to the isolated launcher. The launcher runs without an internet connection, host mounts, or provider credentials. The application serves preview media only to authorized workspace users.

### Reference deployment smoke test

Use an approved Linux image with Python 3.12+, Pillow, FFmpeg, FFprobe, and PNG/JPEG/WebP support. Verify it with disposable SQLite databases and generated reference media.

```powershell
docker build --target runtime --tag avs-continuation-runtime:local .
$env:STUDIO_PYTHON_SANDBOX_IMAGE = docker image inspect --format '{{index .RepoDigests 0}}' avs-continuation-runtime:local
$env:AVS_TEST_REFERENCE_CONTAINER = '1'
python -m pytest tests/test_references.py -q
```

For deployment validation, point to the deployed approved image digest. Tests upload through the authenticated API, exercise the real container launcher for still images, video and audio, verify registered checksums and facts, and check private range access and cross-workspace denial.

Select references on **Create video** to give the creative agent measured image, audio or video observations. Project users can append an accepted or rejected interpretation. Each queued job keeps its original interpretation snapshot. During creative-plan review, assign selected references to scenes and regenerate the plan to preserve those scene IDs and cuts while applying the observations. Available production use is creative inspiration from measured facts and operator notes. Direct reuse of the original bytes remains pending.

### Project cost and usage

Workspace administrators can open **View project usage** from a project's detail page. Filters and CSV export use the same server-side ledger query. Provider reports, observed amounts, estimates, unpriced records and reservations have separate totals. The project budget uses cumulative authorized job reservations and accounts for measured overruns. Revisions go through the same admission check. Managed-session accounting preserves charge observations and reconciles an authoritative completed session without adding a second charge for the same session. Broader reservation settlement is conservative while charges remain unknown.

### Owner-authorized provider metadata probe

Run `python -m studio verify-provider-metadata --workspace <slug> --provider <id> --model <model-id>` to inspect the plan without contacting a provider. With owner authorization, append `--execute` to read provider metadata using the named workspace's configured credential. The command writes a redacted JSON result to stdout. It can confirm read access and model visibility but performs zero generation and no publication. Use separate explicit authorization for paid live generation and verified public posting.

Enable **Review the creative plan before generating source code** to pause after scripting. The job's **Creative plan** shows scene timing, visuals, motion, transitions, and audio cues. Producers can approve the current draft or request another draft within the job's existing iteration and budget limits. Review of the final video and publication binding remains mandatory.

Open **Compare style previews** for original four-second catalog clips. Hover or focus a style to preview it silently. Select its preview button to start playback explicitly, including with reduced motion enabled. The demos play locally from the web build and do not create production jobs. Regenerate them with `python quality/render_style_previews.py`.

Choose an English local system voice to hear a fixed sample generated with the same speech engine used for narration. Cloud voice auditions are unavailable. OpenAI narration uses Realtime for new stems while existing stored narration remains playable.
- `STUDIO_STRICT_PRICING` defaults to `1`. Configure verified standard text rates in `STUDIO_STAGE1_RATES_JSON` for additional models. Stage 1 reservations use estimated token counts. Managed session figures use the provider's reported cost or list cost. Narration usage records show generated preview duration with monetary cost marked unavailable. Provider execution can incur spend above a best-effort limit. Set the coding session warning threshold in **Settings** to receive a notice when a provider's recorded spend reaches that threshold.
- For local hybrid Python rendering, set `STUDIO_PYTHON_SANDBOX_IMAGE` to a trusted image ID or digest present in the local Linux Docker runtime. The image needs Python 3.12 or later and any audited project dependencies, such as Pillow or FFmpeg. Studio passes projects and approved output filenames through the container's streams. The container runs without network or host directory mounts. Use a dedicated render worker with access to that isolated runtime. Web Canvas uses native Chromium sandboxing and can mix authored WAV stems packaged by the cloud agent.
- Register backend redirect URLs and set server-side credentials for the YouTube or Instagram app. Use an eligible test channel or professional account for launch verification. The built-in Publishing guides provide the exact callback paths.
- The existing OpenAI Speech API broker still uses `gpt-4o-mini-tts`. OpenAI lists its shutdown for January 6, 2027, and directs integrations to the Realtime API. The broker supports workspace-scoped keys and a local speech engine with a distribution-rights gate. [OpenAI text-to-speech guide](https://developers.openai.com/api/docs/guides/text-to-speech)

Provider contracts for managed models, budget recovery, and channel setup. [OpenAI session configuration](https://developers.openai.com/api/docs/guides/agents-api/configuration) · [OpenAI session management](https://developers.openai.com/api/docs/guides/agents-api/sessions/manage) · [Claude effort controls](https://platform.claude.com/docs/en/build-with-claude/effort) · [YouTube authorization](https://developers.google.com/youtube/data/guides/authentication) · [Instagram API](https://www.postman.com/meta/instagram/collection/6yqw8pt/instagram-api)

## Development runtime operation

Build the dedicated Linux guest from the infra/development context on an authorized isolated worker. The production database and provider configuration must never enter this image. The local Docker engine must be configured for the runsc runtime. Provision only a reviewed immutable image with no inherited secrets, volumes or application code. Do not mount the host Docker socket into the application or guest. Leave STUDIO_DEV_PREVIEWS unset on deployments without this capability.

    docker build -t avs-development-local infra/development
    docker image inspect avs-development-local --format "{{.Id}}"

Set STUDIO_DEV_IMAGE to the resulting sha256 ID on the isolated executor. For reviewed Python or Node motion skills, separately allow the exact ZIP SHA-256 in STUDIO_DEV_APPROVED_PACKAGES. The approval queue must also approve the same package. A Python skill uses avs-development: python and scripts/motion.py. Node uses avs-development: node and scripts/motion.js. Emit 61 JSON numbers on stdout. Additional files are not mounted for this motion-only mode. To test the optional self-managed full-project workspace, explicitly enable STUDIO_DEV_PREVIEWS=1 on the dedicated worker and run python -m pytest -q tests/test_development.py. Keep this capability disabled until the isolation and preview checks pass. No Docker guest execution was verified during this continuation.

The Skills panel can also import a numeric motion ZIP without Docker. Place motion.avs next to SKILL.md, include avs-motion: 1.0 in the frontmatter, and assign the reviewed version to the video coder. An example damped landing program is `1 t -6 * exp t 12 * cos * -`. Read the coding operation receipt for the actual generated track. Its presence establishes input delivery only.

The project References tab supports saving a reusable upload under a library name. To retain a later revision, choose Add a new version, search for the changed upload with matching role and media type, choose it and confirm reuse rights. Retention prevents deletion of the stored object. Existing production versions continue to point to their original media. New Claude Managed jobs can stage up to 24 MiB of normalized source files across PNG, WAV and MP4. Live Claude uploads remain unverified.

Choose Customize everything, Workflow & skills, Independent script review for a separate metered review per draft before shot planning. Select the plan approval gate to act on the notes before coding. A revision can incur another critic charge within the authorized job budget.

## Graph 3 production controls

In Create, choose the custom workflow and enable Creative Production 2.0. Leave the production renderer on Automatic for normal use. To require a specific engine, choose it before quoting. Manim, Remotion and Three.js require a managed hybrid coding provider. Turn off parallel scenes for Manim and Remotion. The worker checks the selected renderer before starting a queued graph and stops on missing dependencies. The available options describe supported formats. Listing an engine does not confirm a particular worker has its image.

Review rendered video and audio sends the selected candidate and its decoded mix to the configured evaluator when authorized. The control is disabled under the spending lock. Check the quote and project ceiling before starting a paid job. A forecast is an estimate. Resolve pending charges and cleanup limitations before retrying. Provider uploads can remain until expiry if a worker is killed or a deletion fails.

In Final Review select a version and use Evidence ZIP. The file includes executable source and potentially private media. Treat the code as untrusted and use only the isolated worker for replay. Compare evidence.json video_sha256 with the reviewed version. Session references and scores describe the recorded run. They do not authenticate a provider or a human. The cost snapshot covers the entire job including revisions. Only submit approved, rights-cleared media to independent reviewers through the blinding procedure in quality/CREATIVE_BENCHMARK.md.

## Selective Manim and Remotion repairs

For independent scene repair, use the ordered `avs-scenes.json` profile in the [artifact contract](../contracts/VIDEO_PROJECT_ARTIFACT_CONTRACT.md). Each numbered directory supplies a complete entry point. Keep scene-specific dependencies there. Editing a shared asset invalidates all dependent cuts. A change to narration alone can reuse silent visuals when timing and render settings stay the same. AVS still assembles, mixes and checks the complete new video. Review the new version before publishing.

The QA report's `motion_render.scenes` lists frame boundaries, fingerprints, visual digests and cache hits. Preview and delivery may have different sizes, so compare revisions at matching settings. Older single-entry projects still render as a whole. Repair does not require parallel coding.
