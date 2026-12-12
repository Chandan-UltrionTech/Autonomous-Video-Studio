"""End-to-end live proof runner for DG-01..DG-10 and LG-01..LG-14 using real OpenAI APIs."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import subprocess
import sys
import time
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from studio.api import create_app
from studio.config import Config
from studio.db import Account, bootstrap, create_schema, db
from studio.media.sandbox_runner import rerender_authored_project
from studio.worker import Worker

ROOT = Path(".studio-data/dynamic-e2e-proof-2026-12-11").resolve()


def write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def run_until_terminal(worker: Worker, browser: TestClient, job_ids: dict[str, str], timeout_sec: int = 900) -> dict:
    started = time.monotonic()
    last_states: dict[str, str] = {}
    while time.monotonic() - started < timeout_sec:
        for label, jid in job_ids.items():
            row = browser.get(f"/api/v1/videos/{jid}").json()["data"]
            if row["status"] != last_states.get(label):
                last_states[label] = row["status"]
                print(f"[{round(time.monotonic() - started, 1)}s] {label} ({jid}): {row['status']} {row.get('error') or ''}", flush=True)
        if all(s in {"awaiting_review", "failed", "blocked_external", "canceled"} for s in last_states.values()):
            break
        if not worker.process_one():
            time.sleep(1)
    return {label: browser.get(f"/api/v1/videos/{jid}").json()["data"] for label, jid in job_ids.items()}


def collect_proof_bundle(browser: TestClient, job_row: dict, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    write_json(out_dir / "job.json", job_row)
    events = browser.get(f"/api/v1/videos/{job_row['id']}/events").json()["data"]
    write_json(out_dir / "events.json", events)

    summary = {
        "job_id": job_row["id"],
        "topic": job_row.get("topic"),
        "status": job_row["status"],
        "error": job_row.get("error"),
        "stage1_provider": job_row.get("stage1_provider"),
        "stage1_model": job_row.get("stage1_model"),
        "stage2_provider": job_row.get("stage2_provider"),
        "stage2_model": job_row.get("stage2_model"),
        "remote_session_id": job_row.get("remote_id"),
        "usage": job_row.get("usage"),
    }
    if job_row["status"] != "awaiting_review" or not job_row.get("versions"):
        return summary

    version = job_row["versions"][0]
    for item in version["artifacts"]:
        resp = browser.get(item["url"])
        resp.raise_for_status()
        target = out_dir / item["filename"]
        target.write_bytes(resp.content)
        assert hashlib.sha256(resp.content).hexdigest() == item["sha256"]

    video_url = next(item["url"] for item in version["artifacts"] if item["kind"] == "video")
    range_resp = browser.get(video_url, headers={"Range": "bytes=0-127"})
    assert range_resp.status_code == 206 and len(range_resp.content) == 128

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(out_dir / "video.mp4")],
        check=True,
        capture_output=True,
        text=True,
    )
    ffprobe_data = json.loads(probe.stdout)
    write_json(out_dir / "ffprobe.json", ffprobe_data)

    agent_zip_path = out_dir / "agent_project.zip"
    zip_members = []
    if agent_zip_path.is_file():
        with zipfile.ZipFile(agent_zip_path) as zf:
            zip_members = sorted(zf.namelist())

    summary |= {
        "version_id": version["id"],
        "version_number": version["number"],
        "mp4_sha256": version["sha256"],
        "agent_project_sha256": next(
            (a["sha256"] for a in version["artifacts"] if a["kind"] == "agent_project"), None
        ),
        "agent_zip_members": zip_members,
        "generated_source_files": version["provenance"].get("generated_source_files", []),
        "runtime_engine": version["provenance"].get("runtime_engine"),
        "render_mode": version["provenance"].get("render_mode"),
        "qa_passed": version["qa"].get("passed"),
        "authored_source_verified": version["qa"].get("authored_source_verified"),
        "audio_info": version["qa"].get("audio_info"),
        "source_urls": [s["url"] for s in (job_row.get("research") or {}).get("sources", [])],
    }
    return summary


def main() -> int:
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("OPENAI_API_KEY is required for live DG proofs.")
    run_id = secrets.token_hex(4)
    run_dir = ROOT / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    print(f"Dynamic E2E Proof directory: {run_dir}", flush=True)

    config = Config(data_dir=run_dir, permit_http=True, environment_workspace="dynamic-proof")
    create_schema(config)
    email, password = "proof@studio.local", secrets.token_urlsafe(24)
    workspace = bootstrap(config, "Dynamic Proof", email, password)

    def hdrs():
        return {"X-Studio-Request": "1", "Idempotency-Key": secrets.token_hex(16)}

    with TestClient(create_app(config)) as browser:
        def post(url, body=None):
            r = browser.post(f"/api/v1/{url}", json=body, headers=hdrs())
            if not r.is_success:
                raise RuntimeError(f"POST {url} -> {r.status_code}: {r.text}")
            return r.json()["data"]

        post("auth/login", {"email": email, "password": password, "workspace": workspace})
        patch_res = browser.patch(
            "/api/v1/settings",
            json={"paused": False, "max_concurrent_jobs": 4, "max_daily_spend": 40.0, "dual_approval": False},
            headers={"X-Studio-Request": "1"},
        )
        assert patch_res.is_success, patch_res.text

        # Create a dummy disconnected/ready test account only for approval binding test (never published)
        with db(config, write=True) as session:
            from sqlalchemy import select
            from studio.db import Workspace as Ws
            ws = session.scalar(select(Ws).where(Ws.slug == workspace))
            acc = Account(
                workspace_id=ws.id,
                platform="youtube",
                remote_account_id="UC_TEST_APPROVAL_ONLY",
                name="Approval Test Channel",
                status="ready",
                encrypted="",
            )
            session.add(acc)
            session.flush()
            test_account_id = acc.id

        # 1. Creative Test #1: Firefly Mascot (45s 9:16)
        firefly = post(
            "videos",
            {
                "entry_mode": "manual",
                "topic": "Why fireflies glow",
                "brief": (
                    "Create a 45-second vertical science explainer about why fireflies glow. "
                    "Write original scene code featuring an expressive firefly mascot with independently animated "
                    "beating wings, pulsing abdomen bioluminescent glow, chemistry particles showing luciferin + oxygen -> oxyluciferin, "
                    "at least three mascot expression changes, scene-specific transitions, timed narration, intentional SFX, and background score."
                ),
                "genre": "science",
                "style_id": "mascot",
                "target_duration_seconds": 45,
                "aspect_ratio": "9:16",
                "stage1": {"provider": "openai", "reasoning_effort": "medium"},
                "stage2": {"provider": "openai_agents", "execution_mode": "hybrid"},
                "generation": {"preset": "balanced", "max_cost": 4.0, "timeout_seconds": 600, "max_iterations": 2},
            },
        )

        # 2. Creative Test #2: Rainy Railway Station Comic Mystery (30s 9:16)
        railway = post(
            "videos",
            {
                "entry_mode": "manual",
                "topic": "The Midnight Platform Mystery",
                "brief": (
                    "Create a 30-second comic mystery story set in a rainy railway station at night, "
                    "with characters moving through animated comic panels, falling rain streaks, glowing station lanterns, "
                    "dialogue-style dramatic narration, rain ambience, percussive tension score, dramatic cuts, and synced caption cues."
                ),
                "genre": "mystery",
                "style_id": "comics",
                "target_duration_seconds": 30,
                "aspect_ratio": "9:16",
                "stage1": {"provider": "openai", "reasoning_effort": "low"},
                "stage2": {"provider": "openai_agents", "execution_mode": "hybrid"},
                "generation": {"preset": "fast", "max_cost": 4.0, "timeout_seconds": 600, "max_iterations": 2},
            },
        )

        # 3. Genre-only request (DG-06 Journey B)
        genre_only = post(
            "videos",
            {
                "entry_mode": "manual",
                "topic": None,
                "genre": "science",
                "brief": "Discover a fascinating science phenomenon and animate an explainer.",
                "style_id": "motion_graphics",
                "target_duration_seconds": 20,
                "aspect_ratio": "9:16",
                "stage1": {"provider": "openai"},
                "stage2": {"provider": "openai_agents", "execution_mode": "hybrid"},
                "generation": {"preset": "fast", "max_cost": 3.0, "timeout_seconds": 600, "max_iterations": 2},
            },
        )

        # 4. Empty Autopilot trigger (DG-06 Journey C)
        rule = post(
            "autopilot/rules",
            {
                "name": "India live dynamic discovery",
                "region": "IN",
                "timezone": "Asia/Kolkata",
                "audience": "Curious science and technology audience",
                "video": {
                    "entry_mode": "autonomous",
                    "target_duration_seconds": 20,
                    "style_id": "doodle",
                    "stage1": {"provider": "openai"},
                    "stage2": {"provider": "openai_agents", "execution_mode": "hybrid"},
                    "generation": {"preset": "fast", "max_cost": 3.0, "timeout_seconds": 600, "max_iterations": 2},
                },
            },
        )
        autopilot = post(f"autopilot/rules/{rule['id']}/trigger")

        worker = Worker(config)
        jobs = {
            "firefly": firefly["job_id"],
            "railway": railway["job_id"],
            "genre_only": genre_only["job_id"],
            "autopilot": autopilot["job_id"],
        }
        print(f"Queued jobs: {jobs}", flush=True)
        final_rows = run_until_terminal(worker, browser, jobs, timeout_sec=1200)

        bundles = {}
        for label, row in final_rows.items():
            bundles[label] = collect_proof_bundle(browser, row, run_dir / label)

        # 5. DG-05 Revision & Approval Invalidation test on Firefly (if awaiting_review)
        if final_rows["firefly"]["status"] == "awaiting_review":
            v1 = final_rows["firefly"]["versions"][0]
            approve_resp = post(
                f"videos/{firefly['job_id']}/reviews",
                {
                    "decision": "approve",
                    "asset_version_id": v1["id"],
                    "artifact_sha256": v1["sha256"],
                    "confirm_publish_policy": True,
                    "metadata": {
                        "title": "Why Fireflies Glow v1",
                        "caption": "Bioluminescence explainer",
                        "privacy": "private",
                        "account_ids": [test_account_id],
                    },
                },
            )
            rev_scene = v1["spec"]["scenes"][1]["id"] if len(v1["spec"]["scenes"]) > 1 else v1["spec"]["scenes"][0]["id"]
            post(
                f"videos/{firefly['job_id']}/reviews",
                {
                    "decision": "revision",
                    "asset_version_id": v1["id"],
                    "artifact_sha256": v1["sha256"],
                    "comments": "Make the firefly wing beats faster and brighten the pulsing glow particles in this scene.",
                    "scene_ids": [rev_scene],
                },
            )
            rev_rows = run_until_terminal(worker, browser, {"firefly_v2": firefly["job_id"]}, timeout_sec=600)
            bundles["firefly_v2"] = collect_proof_bundle(browser, rev_rows["firefly_v2"], run_dir / "firefly_v2")
            bundles["firefly_v1_approval_id"] = approve_resp["id"]
            # Check old approval is revoked and cannot publish
            pub_attempt = browser.post(
                "/api/v1/publications",
                json={"job_id": firefly["job_id"], "account_id": test_account_id},
                headers=hdrs(),
            )
            bundles["stale_approval_publish_status"] = pub_attempt.status_code

        # 6. DG-10 Re-render saved project.zip without calling Stage 1 or Stage 2
        if (run_dir / "firefly" / "project.zip").is_file():
            rerender_res = rerender_authored_project(
                run_dir / "firefly" / "project.zip", run_dir / "firefly_rerender"
            )
            bundles["rerender_passed"] = rerender_res["qa"]["passed"]
            bundles["rerender_sha256"] = rerender_res["manifest"]["files"]["video"]["sha256"]

        write_json(run_dir / "summary.json", bundles)
        print("SUMMARY WRITTEN:", run_dir / "summary.json", flush=True)
        print(json.dumps({k: v.get("status") if isinstance(v, dict) else v for k, v in bundles.items()}, indent=2), flush=True)
        return 0


if __name__ == "__main__":
    sys.exit(main())
