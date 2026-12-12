# CURRENT_WORK

## Product upgrade checkpoint (2026-12-12)

The audit found that Stage 2 defaulted to Astra, lacked a per-job reasoning setting, and merged several account failures. Production settings were tied to connection credentials, and job output visibility depended on final version creation. The upgrade extends the existing durable queue, artifact storage, and review/publishing bindings.

1. Extend the v1 job and provider capability contracts. Make the OpenAI Agents model default explicit, validate effort against the model, store the requested and effective settings, and distinguish session limits from account billing failures.
2. Build workspace model policies and publishing setup on top of the existing connection records and OAuth routes.
3. Use persisted job events and artifacts for the production timeline, notifications, previews, and recovery. Preserve immutable review bindings and test publishing reconciliation.
4. Run local verification and retain the existing live launch gates. The cost-safe test requirement in the upgrade specification requires explicit authorization for live paid generation and publishing.

Workspace model preferences now use a separate authenticated endpoint and are snapshotted when a manual or Autopilot job is queued. The Connections form exposes provider/model choices without showing API keys. Claude Managed has its own model effort mapping and session-budget classification. Next are persisted stage outputs and notifications.

The workflow fixture now verifies range playback of stored narration and persistent notification read state. The browser builds with the job timeline and notification center. A security audit found inherited direct execution of generated Python and a disabled Chromium sandbox. Addressing these launch-gate failures takes precedence over live runs.

Chromium now requires its native sandbox and generated Python requires a disposable networkless container. The default web project contract bundles authored WAV files so that HTML/JS projects can still render locally. The publishing page now explains each OAuth setup and handles callbacks with safe outcome codes. Stage 1 validates model-specific effort before sending provider requests.

The Create Video and Autopilot forms can save and apply named production settings. The setup check probes selected model access without submitting a job. Job detail includes bounded source previews and renderer checkpoint recovery. OpenAI budget continuation updates the existing session after explicit authorization within the job's existing cap. Notification preferences, bulk read state, dismissal, and in-app toasts are wired to persisted events.

Remaining launch work requires a billed managed-agent account, authorization for paid proof runs, an authorized publishing test account, and a Docker worker for isolated Python execution proof. Product gaps include first-class selective regeneration of dependent assets, in-app Claude budget continuation, and full TTS cost accounting and migration. Live launch gates retain their blocked or partial status.

**Updated:** 2026-12-11
**Owner:** BUILDER AGENT / INTEGRATOR

## Completed Architectural Migration (v1 composition-only -> v2 dynamic codegen)
- Replaced `composition.json`-only Stage 2 contract with `contracts/VIDEO_PROJECT_ARTIFACT_CONTRACT.md` (`2.0.0`) validator in `backend/studio/manifest.py` (`validate_project_bundle`, archive traversal/symlink/zip-bomb/executable guards, source SHA-256 verification).
- Upgraded `backend/studio/story.py` and `backend/studio/research.py` so Stage 1 CREATIVE AGENT produces both schema-valid `video_spec.json` and unabridged director-quality `director_brief.md`, plus `genre_topic_candidates` for genre-only manual creation (Journey B).
- Added `backend/studio/media/tts_broker.py` (trusted backend OpenAI `gpt-4o-mini-tts` broker with explicit fallback to local speech engine; zero secrets exposed to Stage 2 sandbox).
- Updated `backend/studio/providers/production.py` and `http.py` to mount full Stage 2 `job-input/*` + `STARTER_RUNTIME.md`, require `project.zip` + `production-manifest.json` (`2.0.0`), support bounded repair/revision with `prior_project/`, and map `credit_balance_exhausted` / `usage_limit_exceeded` to `PAYMENT_REQUIRED` (`blocked_external`).
- Built isolated source-executing renderer in `backend/studio/media/sandbox_runner.py` + `web_render_runner.mjs` (Playwright Chromium with strict `page.route` egress blocking + FFmpeg H.264/AAC encoding + stem audio ducking/loudnorm + `rerender_authored_project`).
- Restored `backend/studio/instagram.py` and wired Instagram OAuth + Reels publishing into `routes.py`, `connections.py`, `workflow.py`, `worker.py`, and `web/src/operations.tsx`.
- Updated `web/src/api.ts`, `web/src/production.tsx`, `web/src/review.tsx`, `web/playwright.config.ts` (genre-only creation, advanced Stage 1/2 controls, `director_brief.md` & generated source provenance viewer).

## Active External Blockers
- Live `tests/prove_dynamic_e2e.py` run (`afbe299f`) succeeded through Stage 1 (`gpt-5.4-mini`), live research/Autopilot discovery, OpenAI TTS stems, and Stage 2 session creation (`gpt-6-astra`), then OpenAI exhausted organization billing credits (`429 type="insufficient_quota", code="credit_balance_exhausted"`).
- Anthropic, Gemini, YouTube OAuth, and Instagram OAuth credentials are not provisioned in this environment.
