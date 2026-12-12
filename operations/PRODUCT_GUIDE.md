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

- Run `alembic upgrade head` before starting the API and worker. Revision `0003_stage_outputs` adds narration artifact records and per-user notification receipts. Revision `0004_notification_settings` adds preference and dismissal fields with server defaults. Existing video version and artifact constraints remain in force. Back up the database and object storage before rollback. Downgrading these revisions removes the corresponding preview and notification records.
- `STUDIO_STRICT_PRICING` defaults to `1`. Configure verified standard text rates in `STUDIO_STAGE1_RATES_JSON` for additional models. Stage 1 reservations use estimated token counts. Managed session figures use the provider's reported cost or list cost. Narration usage records show generated preview duration with monetary cost marked unavailable. Provider execution can incur spend above a best-effort limit. Set the coding session warning threshold in **Settings** to receive a notice when a provider's recorded spend reaches that threshold.
- For local hybrid Python rendering, set `STUDIO_PYTHON_SANDBOX_IMAGE` to a trusted image ID or digest present in the local Linux Docker runtime. The image needs Python 3.12 or later and any audited project dependencies, such as Pillow or FFmpeg. Studio passes projects and approved output filenames through the container's streams. The container runs without network or host directory mounts. Use a dedicated render worker with access to that isolated runtime. Web Canvas uses native Chromium sandboxing and can mix authored WAV stems packaged by the cloud agent.
- Register backend redirect URLs and set server-side credentials for the YouTube or Instagram app. Use an eligible test channel or professional account for launch verification. The built-in Publishing guides provide the exact callback paths.
- The existing OpenAI Speech API broker still uses `gpt-4o-mini-tts`. OpenAI lists its shutdown for January 6, 2027, and directs integrations to the Realtime API. The broker supports workspace-scoped keys and a local speech engine with a distribution-rights gate. [OpenAI text-to-speech guide](https://developers.openai.com/api/docs/guides/text-to-speech)

Provider contracts for managed models, budget recovery, and channel setup. [OpenAI session configuration](https://developers.openai.com/api/docs/guides/agents-api/configuration) · [OpenAI session management](https://developers.openai.com/api/docs/guides/agents-api/sessions/manage) · [Claude effort controls](https://platform.claude.com/docs/en/build-with-claude/effort) · [YouTube authorization](https://developers.google.com/youtube/data/guides/authentication) · [Instagram API](https://www.postman.com/meta/instagram/collection/6yqw8pt/instagram-api)
