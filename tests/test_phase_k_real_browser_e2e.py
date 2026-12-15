"""Phase K tests: full creator journey through built React UI -> Vite proxy -> FastAPI -> PG/SQLite with real MP4."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
from pathlib import Path
from uuid import uuid4

import pytest
import uvicorn
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select
from studio.api import create_app
from studio.config import Config
from studio.db import Job, Review, bootstrap, create_schema, db
from studio.delivery import process_pending_delivery
from studio.media.sandbox_runner import dynamic_renderer_status
from studio.worker import Worker

from tests.test_langgraph_multi_agent import _install_fixture_providers


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _isolated_pg_url(base_dsn: str) -> tuple[str, str, str]:
    import psycopg
    from sqlalchemy.engine import make_url

    base_url = make_url(base_dsn)
    temp_db = f"avs_phasek_{uuid4().hex[:8]}"
    admin_dsn = base_url.set(database="postgres", drivername="postgresql").render_as_string(hide_password=False)
    iso_dsn = base_url.set(database=temp_db).render_as_string(hide_password=False)
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{temp_db}"')
    return temp_db, admin_dsn, iso_dsn


def _drop_pg_db(temp_db: str, admin_dsn: str) -> None:
    import psycopg

    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
            (temp_db,),
        )
        conn.execute(f'DROP DATABASE IF EXISTS "{temp_db}"')


def _wait_http(url: str, timeout_s: float = 15.0) -> None:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.monotonic() + timeout_s
    last_err: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with opener.open(url, timeout=2.0) as resp:
                if 200 <= resp.status < 400:
                    return
        except Exception as exc:  # noqa: BLE001
            last_err = exc
        time.sleep(0.2)
    raise AssertionError(f"Server at {url} did not become ready within {timeout_s}s: {last_err}")


def test_real_backend_creator_browser_e2e(tmp_path, monkeypatch):
    if not dynamic_renderer_status()["web_canvas_ready"]:
        pytest.skip("Node + Playwright + FFmpeg required for real MP4 creator E2E")
    repo_root = Path(__file__).resolve().parent.parent
    web_dir = repo_root / "web"
    if not (web_dir / "dist" / "index.html").exists():
        pytest.skip("Built frontend bundle web/dist/index.html is required")
    node_bin = shutil.which("node")
    vite_bin = web_dir / "node_modules" / "vite" / "bin" / "vite.js"
    if not node_bin or not vite_bin.exists():
        pytest.skip("Node and local Vite package required for live preview browser test")

    api_port = _free_port()
    web_port = _free_port()
    pg_dsn = os.getenv("STUDIO_TEST_POSTGRES_DSN")
    pg_handle: tuple[str, str, str] | None = None
    if pg_dsn:
        pg_handle = _isolated_pg_url(pg_dsn)
        db_url = pg_handle[2]
    else:
        db_url = f"sqlite:///{tmp_path / 'phase_k.db'}"

    try:
        conf = Config(
            database_url=db_url,
            data_dir=tmp_path,
            permit_http=True,
            public_base_url=f"http://127.0.0.1:{web_port}",
            encryption_key=Fernet.generate_key().decode(),
            environment_workspace="phase-k-browser",
        )
        create_schema(conf)
        email = "creator@phasek.test"
        password = "A very secure Phase K password 123"
        slug = bootstrap(conf, "Phase K Creator Studio", email, password)
        _install_fixture_providers(monkeypatch)
        app = create_app(conf)

        # Produce one complete 1080x1920 30fps narrated MP4 job using the real renderer + delivery pipeline.
        h = {"X-Studio-Request": "1"}
        with TestClient(app) as client:
            assert client.post(
                "/api/v1/auth/login",
                headers=h,
                json={"email": email, "password": password, "workspace": slug},
            ).status_code == 200
            client.post("/api/v1/connections", headers=h, json={"provider_id": "openai", "credentials": {"api_key": "k1"}})
            client.post("/api/v1/connections", headers=h, json={"provider_id": "openai_agents", "credentials": {"api_key": "k2"}})
            created = client.post(
                "/api/v1/videos",
                headers=h | {"Idempotency-Key": uuid4().hex},
                json={
                    "topic": "Why do fireflies glow?",
                    "target_duration_seconds": 6,
                    "stage1": {"provider": "openai", "model": "gpt-5.4-mini"},
                    "stage2": {"provider": "openai_agents", "model": "gpt-6-sol"},
                    "execution": {"workflow_engine": "langgraph_v1", "creative_critic": False},
                    "targets": [{"platform": "youtube", "surface": "shorts", "export_only": True}],
                    "generation": {
                        "preset": "studio",
                        "max_cost": 3.0,
                        "render": {"width": 1080, "height": 1920, "fps": 30, "codec": "h264"},
                    },
                },
            )
            assert created.status_code == 202, created.text
            done_job_id = created.json()["data"]["job_id"]

        for _ in range(16):
            with db(conf, write=True) as s:
                row = s.get(Job, done_job_id)
                if row.status in {"awaiting_review", "failed", "blocked_external"}:
                    break
                row.next_at = "2000-01-01T00:00:00+00:00"
            Worker(conf).process_one()
        # Drain delivery outbox so DeliveryVariant cards render in the real browser
        while process_pending_delivery(conf):
            pass

        with db(conf) as s:
            done_row = s.get(Job, done_job_id)
            assert done_row.status == "awaiting_review", done_row.error

        # Start live FastAPI Uvicorn server in thread
        uv_server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=api_port, log_level="warning")
        )
        uv_thread = threading.Thread(target=uv_server.run, daemon=True)
        uv_thread.start()

        preview_env = os.environ.copy()
        preview_env["STUDIO_API_ORIGIN"] = f"http://127.0.0.1:{api_port}"
        preview_env["STUDIO_WEB_PORT"] = str(web_port)
        preview_env["NO_PROXY"] = "127.0.0.1,localhost"
        preview_proc = subprocess.Popen(
            [node_bin, str(vite_bin), "preview", "--host", "127.0.0.1", "--port", str(web_port), "--strictPort"],
            cwd=str(web_dir),
            env=preview_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        try:
            _wait_http(f"http://127.0.0.1:{api_port}/api/v1/health/ready", timeout_s=15.0)
            _wait_http(f"http://127.0.0.1:{web_port}/", timeout_s=15.0)

            runner_env = preview_env | {
                "AVS_WEB_URL": f"http://127.0.0.1:{web_port}",
                "AVS_LOGIN_EMAIL": email,
                "AVS_LOGIN_PASSWORD": password,
                "AVS_LOGIN_WORKSPACE": slug,
                "AVS_DONE_JOB_ID": done_job_id,
                "AVS_SCREENSHOT_DIR": str(tmp_path / "screenshots"),
            }
            res = subprocess.run(
                [node_bin, "tests/real_backend_runner.mjs"],
                cwd=str(web_dir),
                env=runner_env,
                capture_output=True,
                text=True,
                timeout=120,
            )
            assert res.returncode == 0, f"Browser runner failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
            payload = json.loads(res.stdout.strip().splitlines()[-1])
            print("PHASE_K_BROWSER:", payload)
            assert payload["status"] == "REAL_BROWSER_E2E_OK"
            assert payload["videoDims"]["width"] == 1080
            assert payload["videoDims"]["height"] == 1920
            created_job_id = payload["createdUrl"].rstrip("/").split("/")[-1]
        finally:
            preview_proc.terminate()
            try:
                preview_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                preview_proc.kill()
            uv_server.should_exit = True
            uv_thread.join(timeout=5)

        with db(conf) as s:
            ui_job = s.get(Job, created_job_id)
            assert ui_job is not None
            assert ui_job.topic == "Real Backend Firefly Creator E2E"
            assert ui_job.applied["execution"]["workflow_engine"] == "langgraph_v1"
            approved_job = s.get(Job, done_job_id)
            assert approved_job.status == "approved"
            rev = s.scalar(select(Review).where(Review.job_id == done_job_id))
            assert rev is not None and rev.decision == "approve"
    finally:
        if pg_handle is not None:
            _drop_pg_db(pg_handle[0], pg_handle[1])
