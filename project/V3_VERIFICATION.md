# V3 verification

## Browser and media evidence

All six routes were visited at 320, 390, 768, 1280 and 1920 px in Microsoft Edge against the actual FastAPI service and disposable SQLite workspace. The browser check reported no horizontal document overflow or unhandled browser exceptions. Captures at 390, 1280 and 1920 are under `.studio-data/v3-review/screenshots`. The screenshot set includes Home, Create, Activity, the dedicated project Editor, Connections and Review. Exact pre-change captures were unavailable.

- `node .studio-data/v3-review/creator-check.cjs` verified real project creation, PNG normalization in the configured Docker image, private image decode, accepted guidance, draft restoration, opted-in reference vision and selection of the installed skill. Setup returned `AUTH_REQUIRED`. Durable admission associated the exact project and reference asset. No paid worker was invoked in this run.
- `node .studio-data/v3-review/browser-check.cjs` verified the responsive views, real MP4 playback, click-to-seek, keyboard seek, basic planning, rendering a new revision and playable comparison against its parent.
- Original MP4 SHA-256 was `ec27e63c585fc9489fa73cc0adc94205bd1627a02773609c857c59898c231bdc`. Edited MP4 SHA-256 was `cc6a0c1e4ed0838c4cf914df7f9d6edee896c766a1e9880de31e3c6f10c5651d`. The run used timeline revisions `930cb700-dc5a-4957-9e5e-b59f80085116` and `29800e9a-3448-4eed-bf9d-7ceaa9eec851`.
- The unconnected disposable worker moved the admitted job to `blocked_external` with `AUTH_REQUIRED` and persisted a `job_blocked` notification before contacting a paid provider.
- `node .studio-data/v3-review/recovery-check.cjs` verified the blocked Activity page, retry control, and durable Inbox event. Restoring timeline v1 created a different revision ID with v1 as parent and the same canonical timeline SHA-256.
- Representative captures are [Home at 1280](../.studio-data/v3-review/screenshots/home-1280.png) and [Editor at 390](../.studio-data/v3-review/screenshots/editor-390.png).

## Automated and isolated runs

| Command or check | Result |
|---|---|
| `npm --prefix web run build` | TypeScript and production Vite build passed. |
| `npm --prefix web test` | 17 passed. Includes creator project/upload/draft/queue, mobile navigation, notifications, approval and editor browser fixtures. |
| `uv run --no-sync python -m pytest -q --tb=short` with `AVS_TEST_REFERENCE_CONTAINER=1` and pinned `STUDIO_PYTHON_SANDBOX_IMAGE` | 99 passed, 1 skipped, 1 Starlette TestClient deprecation warning. The skipped PostgreSQL case passed in the separate migration run. |
| `uv run --no-sync ruff check backend tests compress.py` | Passed. |
| `git -c core.safecrlf=false diff --check` | Passed. |
| `uv run --no-sync python -m pytest tests/test_migrations.py -q --tb=short` with a disposable PostgreSQL DSN | 2 passed. SQLite and PostgreSQL migrated and passed schema and history immutability checks. |
| `uv run --no-sync python compress.py --check --allow-incomplete` | 122 eligible tracked sources checked. Complete export remains gated on ordinary staging of intended files. |
| Docker-backed reference tests with `AVS_TEST_REFERENCE_CONTAINER=1` | 7 passed in the dedicated media run. |
| Hallmark `sloplint.mjs --scope app --genre modern-minimal --render` | 0 FAIL, 0 WARN, 2 waived auxiliary clips without stored posters. Five renders used a temporary Puppeteer install. Authenticated route evidence comes from the separate Playwright run. |

The full backend suite uses fixture transports for external providers and real local file/render paths where available. The live external DG and publication gates remain open. See [known limitations](V3_KNOWN_LIMITATIONS.md).
