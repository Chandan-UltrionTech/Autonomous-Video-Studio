"""Opt-in smoke against real OpenAI and live sources. Never submits a publication."""

import argparse
import hashlib
import json
import os
import secrets
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from studio.api import COOKIE, create_app, text_hash
from studio.config import Config
from studio.contracts import utcnow
from studio.db import AuthSession, User, bootstrap, create_schema, db
from studio.worker import Worker

ROOT = Path(".studio-data/live-journeys-2026-12-11").resolve()


def write(directory, name, payload):
    (directory / name).write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--resume", help="Resume the two failed checkpoints in an existing proof directory.")
    options = args.parse_args()
    if os.getenv("RUN_REAL_STUDIO_SMOKE") != "1" or not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set RUN_REAL_STUDIO_SMOKE=1 and provision an authorized OpenAI key first.")
    run = ROOT / (options.resume or secrets.token_hex(4))
    if run.resolve().parent != ROOT:
        raise SystemExit("Choose a proof directory directly inside the live-journey evidence folder.")
    run.mkdir(parents=True, exist_ok=bool(options.resume))
    config = Config(data_dir=run, permit_http=True, environment_workspace="studio-verification")
    create_schema(config)
    email, password = "verification@studio.local", secrets.token_urlsafe(24)
    workspace = None if options.resume else bootstrap(config, "Studio Verification", email, password)

    def new_key():
        return {"X-Studio-Request": "1", "Idempotency-Key": secrets.token_hex(16)}

    with TestClient(create_app(config)) as browser:

        def post(url, body=None):
            resp = browser.post(f"/api/v1/{url}", json=body, headers=new_key())
            if not resp.is_success:
                raise RuntimeError(f"{url} returned {resp.status_code}: {resp.text}")
            return resp.json()["data"]

        def get(url):
            resp = browser.get(f"/api/v1/{url}")
            resp.raise_for_status()
            return resp.json()["data"]

        if options.resume:
            prior = json.loads((run / "result.json").read_text(encoding="utf-8"))
            write(run, f"result-before-retry-{secrets.token_hex(3)}.json", prior)
            jobs = {mode: info["job_id"] for mode, info in prior.items()}
            token = secrets.token_urlsafe(32)
            with db(config, write=True) as session:
                actor = session.scalar(select(User).where(User.email == email))
                session.add(
                    AuthSession(
                        id=text_hash(token), user_id=actor.id, expires_at=(utcnow() + timedelta(hours=1)).isoformat()
                    )
                )
            browser.cookies.set(COOKIE, token)
            for job_id in jobs.values():
                if get(f"videos/{job_id}")["status"] in {"failed", "blocked_external"}:
                    post(f"videos/{job_id}/retry")
        else:
            post("auth/login", {"email": email, "password": password, "workspace": workspace})
            setup = {
                "target_duration_seconds": 12,
                "style_id": "motion_graphics",
                "stage1": {"provider": "openai"},
                "stage2": {"provider": "openai_agents"},
                "generation": {"max_cost": 0.80, "preset": "fast", "timeout_seconds": 300},
            }
            manual = post(
                "videos",
                setup
                | {
                    "topic": "Firefly bioluminescence",
                    "brief": "Explain the source of the glow with a specific visual detail.",
                },
            )
            rule = post(
                "autopilot/rules",
                {
                    "name": "India live discovery",
                    "region": "IN",
                    "timezone": "Asia/Kolkata",
                    "audience": "Curious sports and science audience",
                    "video": setup | {"entry_mode": "autonomous"},
                },
            )
            auto = post(f"autopilot/rules/{rule['id']}/trigger")
            jobs = {"manual": manual["job_id"], "autopilot": auto["job_id"]}
        print(f"Proof directory: {run}", flush=True)
        print(f"Queued real jobs: {jobs}", flush=True)
        started = time.monotonic()
        worker = Worker(config)
        previous = {}
        while time.monotonic() - started < 540:
            for mode, identifier in jobs.items():
                job = get(f"videos/{identifier}")
                if job["status"] != previous.get(mode):
                    previous[mode] = job["status"]
                    print(f"{mode}: {job['status']} {job.get('error') or ''}", flush=True)
            if all(
                state in {"awaiting_review", "failed", "blocked_external", "canceled"} for state in previous.values()
            ):
                break
            if not worker.process_one():
                time.sleep(1)
        results = {}
        for mode, identifier in jobs.items():
            row = get(f"videos/{identifier}")
            evidence = run / mode
            evidence.mkdir(exist_ok=True)
            write(evidence, "job.json", row)
            events = get(f"videos/{identifier}/events")
            write(evidence, "events.json", events)
            results[mode] = {
                "job_id": identifier,
                "status": row["status"],
                "error": row.get("error"),
                "remote_id": row.get("remote_id"),
                "elapsed_seconds": round(time.monotonic() - started, 3),
            }
            if row["status"] != "awaiting_review":
                continue
            version = row["versions"][0]
            for item in version["artifacts"]:
                resp = browser.get(item["url"])
                resp.raise_for_status()
                target = evidence / item["filename"]
                if item["kind"] == "agent_project":
                    target = evidence / "agent_project.zip"
                target.write_bytes(resp.content)
                assert hashlib.sha256(resp.content).hexdigest() == item["sha256"]
            media_url = next(item["url"] for item in version["artifacts"] if item["kind"] == "video")
            range_response = browser.get(media_url, headers={"Range": "bytes=0-127"})
            assert range_response.status_code == 206 and len(range_response.content) == 128
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(evidence / "video.mp4")],
                check=True,
                capture_output=True,
                text=True,
            )
            write(evidence, "ffprobe.json", json.loads(probe.stdout))
            results[mode] |= {
                "sha256": version["sha256"],
                "version_id": version["id"],
                "preview_bytes": 128,
                "source_count": len(row["research"]["sources"]),
                "usage": row["usage"],
            }
        write(run, "result.json", results)
        print(json.dumps(results, ensure_ascii=True), flush=True)
        return 0 if all(x["status"] == "awaiting_review" for x in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
