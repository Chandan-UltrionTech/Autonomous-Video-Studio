# Autonomous Video Studio production guide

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
