# Start Autonomous Video Studio locally

See [Production guide](PRODUCT_GUIDE.md) for workspace model defaults, previews, notification controls, and the isolated Python runtime.

Run commands from the repository root unless a command changes directories. The Compose profile uses PostgreSQL and persistent media. The Windows profile uses a local SQLite file on loopback.

## PostgreSQL with Docker Compose

1. Start Docker Desktop or a Docker daemon with Compose v2 or later. Run `docker info` to confirm the engine is reachable.
2. Copy `.env.example` to `.env`. Set `STUDIO_DB_PASSWORD` to a randomly generated 64-character hex string and `STUDIO_ENCRYPTION_KEY` to a separate Fernet key. Use your secret manager to provision these values. Keep the same Fernet key when restarting or restoring the database.
3. Start services and create the first workspace. The bootstrap command reads the administrator password privately from the terminal. Use a password of at least 14 characters.

```powershell
docker compose config --quiet
docker compose up --build -d
docker compose run --rm migrate python -m studio bootstrap --name 'My Studio' --email 'operator@example.test'
curl.exe --fail http://127.0.0.1:5173/api/v1/health/ready
```

Sign in at [the studio](http://127.0.0.1:5173) with the workspace ID printed by the bootstrap command. The PostgreSQL service is reachable only through the internal Compose network. The web service is published on loopback. The migration service must complete before the API, generation worker, and publisher start. The worker writes artifacts to the persistent media volume. The API and publisher mount it read-only.

Use `docker compose logs api worker publisher migrate` to diagnose startup and `docker compose stop` to stop services while retaining the data. `docker compose ps` shows service health. Use `alembic current` to inspect the revision during a maintenance window. Back up the database, media volume, and encryption key together before applying updates.

## Windows development with SQLite

Install Python 3.12, uv, Node 24, FFmpeg with H.264/AAC encoders, FFprobe, and an installed Windows SAPI voice for the requested language. Use eSpeak NG and DejaVu fonts on Linux.

```powershell
uv sync --locked --python 3.12
```

The following block creates an ignored local `.env` from the example and generates separate secrets without printing them. An existing `.env` is reused.

```powershell
if (!(Test-Path -LiteralPath .env)) {
    $template = Get-Content -Raw -LiteralPath .env.example
    $databaseSecret = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32)).ToLowerInvariant()
    $encryptionSecret = uv run --no-sync python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    if ($LASTEXITCODE -ne 0 -or !$encryptionSecret) { throw 'Could not generate the local encryption key.' }
    $environmentFile = $template -replace '(?m)^STUDIO_DB_PASSWORD=\r?$', "STUDIO_DB_PASSWORD=$databaseSecret" `
                                 -replace '(?m)^STUDIO_ENCRYPTION_KEY=\r?$', "STUDIO_ENCRYPTION_KEY=$encryptionSecret"
    Set-Content -LiteralPath .env -Value $environmentFile -Encoding utf8NoBOM
    Remove-Variable databaseSecret, encryptionSecret, environmentFile
}
uv run --locked --env-file .env alembic upgrade head
uv run --locked --env-file .env python -m studio bootstrap --name 'My Studio' --email 'operator@example.test'
```

Run each command in its own terminal from the repository root. Bind both local servers to `127.0.0.1`.

```powershell
uv run --locked --env-file .env uvicorn studio.api:app --host 127.0.0.1 --port 8000 --no-access-log
```

```powershell
uv run --locked --env-file .env python -m studio.worker
```

```powershell
uv run --locked --env-file .env python -m studio.worker --publisher
```

```powershell
Set-Location web
npm ci
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open [the studio](http://127.0.0.1:5173). Vite proxies `/api/` to port 8000. If you choose a different web origin, update `PUBLIC_BASE_URL` to match the exact browser origin and restart the API. Local storage defaults to `.studio-data/`. Set `STUDIO_DATA_DIR` to keep multiple installations separate, or provide a PostgreSQL `DATABASE_URL` using `postgresql+psycopg://`.

## Connect authorized services

- Use Connections to provision scoped API credentials. Alternatively, provide backend keys through the secret manager and set `STUDIO_PROVIDER_WORKSPACE` to the exact workspace ID entitled to use them. OpenAI managed Agents and Claude Managed Agents require separate programmable entitlements. Claude Managed Agents also needs the configured agent and restricted cloud environment IDs.
- Set `GOOGLE_OAUTH_CLIENT_ID` and `GOOGLE_OAUTH_CLIENT_SECRET` in the API and publisher secret environments. In the authorized Google OAuth application, register the exact origin plus `/api/v1/publish-accounts/youtube/callback` as the redirect URI. Enable YouTube Data API and add the designated test account under the app’s OAuth access settings. Use a privately approved test upload. Live publication requires explicit human approval for the precise asset, metadata, destination, and release policy.
- For hosted use, provision an HTTPS origin, set `STUDIO_LOCAL_HTTP=0`, and mount a persistent and backed-up media store. The local Compose setup still needs an infrastructure-specific secrets and database role separation review before external deployment.

## Verification and recovery

```powershell
uv run --locked pytest -q
uv run --locked --env-file .env alembic check
npm --prefix web run build
```

For an existing SQLite database created in development, back it up and compare it with the first revision before stamping an equivalent schema. Run `alembic upgrade head` to apply subsequent revisions and install the database immutability triggers. Preserve the existing database and storage if inspection finds a mismatch.

Repeat a saved trusted render without recontacting the model or TTS engine using `python -m studio.media --project <project.zip> --output <new-directory>` in the configured Python environment. Keep the source archive, manifest, and QA output together when comparing checksums.
