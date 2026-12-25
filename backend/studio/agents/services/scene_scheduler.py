"""Dependency-aware scene task scheduler, bounded parallel scene execution, and selective regeneration."""

from __future__ import annotations

import hashlib
import json
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from sqlalchemy import select

from ...contracts import Error, canonical, digest
from ...db import CreativeArtifact, SceneTask, db, now, uid
from ...manifest import validate_project_bundle
from ...media.qa import validate_video
from ...media.sandbox_runner import _render_web_canvas, dynamic_renderer_status
from ...storage import artifact_path, file_hash, store_file
from ..contracts import SceneProductionContract


def compute_scene_fingerprint(
    *,
    scene_id: str,
    shot_payload: dict[str, Any] | list[dict[str, Any]],
    screenplay_scene: dict[str, Any],
    continuity_payload: dict[str, Any],
    render_options: dict[str, Any],
    reference_hashes: list[str],
) -> str:
    """Compute a deterministic fingerprint so unchanged scenes are never unnecessarily regenerated."""
    relevant_entities = [
        entity
        for entity in continuity_payload.get("entities", [])
        if not entity.get("scene_states") or scene_id in entity.get("scene_states", {})
    ]
    return digest(
        {
            "scene_id": scene_id,
            "shot": shot_payload,
            "screenplay": screenplay_scene,
            "continuity": relevant_entities,
            "global_invariants": continuity_payload.get("global_invariants", []),
            "render": {k: render_options.get(k) for k in ("width", "height", "fps", "crf")},
            "refs": sorted(reference_hashes),
        }
    )


def group_scene_shots(shots: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped = defaultdict(list)
    for shot in sorted(shots, key=lambda item: item["start_frame"]):
        grouped[shot["scene_id"]].append(shot)
    return dict(grouped)


def plan_scene_tasks(
    conf,
    *,
    workspace_id: str,
    project_id: str,
    job_id: str,
    production_run_id: str,
    shot_plan: dict[str, Any],
    screenplay: dict[str, Any],
    continuity_bible: dict[str, Any],
    render_options: dict[str, Any],
    coding_policy: dict[str, Any],
    reference_hashes_by_id: dict[str, str],
    regeneration_keys: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Persist one coding, render, and QA task per narrative scene."""
    screenplay_by_id = {s["id"]: s for s in screenplay.get("scenes", [])}
    screenplay_hash = digest(screenplay)
    shot_plan_hash = digest(shot_plan)
    contracts: list[dict[str, Any]] = []

    with db(conf, write=True) as session:
        existing_rows = {
            (row.scene_id, row.stage): row
            for row in session.scalars(
                select(SceneTask).where(
                    SceneTask.production_run_id == production_run_id,
                    SceneTask.workspace_id == workspace_id,
                )
            )
        }
        for sid, shots in group_scene_shots(shot_plan.get("shots", [])).items():
            first, last = shots[0], shots[-1]
            sc_scene = screenplay_by_id.get(sid, {})
            bindings = list(dict.fromkeys(rid for shot in shots for rid in shot.get("reference_asset_ids", [])))
            ref_hashes = [reference_hashes_by_id[rid] for rid in bindings if rid in reference_hashes_by_id]
            fp = compute_scene_fingerprint(
                scene_id=sid,
                shot_payload=first if len(shots) == 1 else shots,
                screenplay_scene=sc_scene,
                continuity_payload=continuity_bible,
                render_options=render_options,
                reference_hashes=ref_hashes,
            )
            fp = digest({"inputs": fp, "coding_policy": coding_policy, "regeneration_key": (regeneration_keys or {}).get(sid)})
            contract = SceneProductionContract(
                project_id=project_id,
                job_id=job_id,
                production_run_id=production_run_id,
                scene_id=sid,
                start_frame=int(first["start_frame"]),
                duration_frames=int(last["start_frame"]) + int(last["duration_frames"]) - int(first["start_frame"]),
                width=int(shot_plan["width"]),
                height=int(shot_plan["height"]),
                fps=int(shot_plan["fps"]),
                screenplay_hash=screenplay_hash,
                shot_plan_hash=shot_plan_hash,
                reference_bindings=bindings,
                continuity_state={
                    "global_invariants": continuity_bible.get("global_invariants", []),
                    "entities": continuity_bible.get("entities", []),
                },
                coding_model_policy=coding_policy,
                dependency_fingerprint=fp,
            )
            contracts.append(contract.model_dump(mode="json"))
            for stage in ("coding", "render", "qa"):
                task_key = f"{production_run_id}:{sid}:{stage}"
                row = existing_rows.get((sid, stage))
                if row is None:
                    session.add(
                        SceneTask(
                            id=uid(),
                            workspace_id=workspace_id,
                            production_run_id=production_run_id,
                            job_id=job_id,
                            scene_id=sid,
                            stage=stage,
                            task_key=task_key,
                            dependency_fingerprint=fp,
                            status="pending",
                            attempts=0,
                        )
                    )
                elif row.dependency_fingerprint != fp:
                    row.dependency_fingerprint = fp
                    row.status = "pending"
                    row.output_artifact_id = None
                    row.render_storage_key = row.render_sha256 = None
                    row.error = None
                    row.updated_at = now()
    return contracts


def mark_scene_task(
    conf,
    *,
    production_run_id: str,
    scene_id: str,
    stage: str,
    status: str,
    output_artifact_id: str | None = None,
    render_storage_key: str | None = None,
    render_sha256: str | None = None,
    error: dict[str, Any] | None = None,
    increment_attempt: bool = False,
) -> None:
    with db(conf, write=True) as session:
        row = session.scalar(
            select(SceneTask).where(
                SceneTask.production_run_id == production_run_id,
                SceneTask.scene_id == scene_id,
                SceneTask.stage == stage,
            )
        )
        if row is None:
            return
        row.status = status
        if increment_attempt:
            row.attempts += 1
        if output_artifact_id is not None:
            row.output_artifact_id = output_artifact_id
        if render_storage_key is not None:
            row.render_storage_key = render_storage_key
        if render_sha256 is not None:
            row.render_sha256 = render_sha256
        if error is not None:
            row.error = error
        elif status == "completed":
            row.error = None
        row.updated_at = now()


def render_scene_bundle(
    conf,
    *,
    workspace_id: str,
    production_run_id: str,
    scene_id: str,
    archive_bytes: bytes,
    manifest_dict: dict[str, Any],
    duration_seconds: float,
    render_options: dict[str, Any],
) -> dict[str, Any]:
    """Execute an isolated web_canvas scene bundle, run FFprobe QA, and store immutable scene MP4."""
    if not dynamic_renderer_status()["web_canvas_ready"]:
        raise Error("RUNTIME_NOT_READY", "Playwright and FFmpeg are required for scene-level rendering.", 503)

    _, entries = validate_project_bundle(manifest_dict, archive_bytes)

    with TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        project_dir = tmp_path / "scene_src"
        project_dir.mkdir(parents=True, exist_ok=True)
        for rel, content in entries.items():
            dest = (project_dir / rel).resolve()
            if dest.is_relative_to(project_dir.resolve()):
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(content)

        out_dir = tmp_path / "scene_out"
        out_dir.mkdir(parents=True, exist_ok=True)
        mark_scene_task(conf, production_run_id=production_run_id, scene_id=scene_id, stage="render", status="running", increment_attempt=True)
        video_path = _render_web_canvas(
            project_dir,
            manifest_dict,
            render_options,
            duration_seconds,
            None,
            out_dir,
        )
        scene_qa_settings = {
            "width": int(render_options["width"]),
            "height": int(render_options["height"]),
            "fps": int(render_options["fps"]),
            "codec": str(render_options.get("codec") or "h264"),
            "narration": False,
            "music": "off",
        }
        qa = validate_video(
            video_path,
            scene_qa_settings,
            duration_seconds,
            speech_expected=False,
        )
        if not qa.get("passed"):
            mark_scene_task(
                conf,
                production_run_id=production_run_id,
                scene_id=scene_id,
                stage="qa",
                status="failed",
                error={"code": "QA_FAILED", "message": "Scene render failed technical QA.", "qa": qa},
            )
            raise Error("QA_FAILED", f"Scene '{scene_id}' failed technical QA.", 422)

        storage_key = f"{workspace_id}/{uid()}"
        sha, size = store_file(conf, storage_key, video_path)
        mark_scene_task(
            conf,
            production_run_id=production_run_id,
            scene_id=scene_id,
            stage="render",
            status="completed",
            render_storage_key=storage_key,
            render_sha256=sha,
        )
        mark_scene_task(
            conf,
            production_run_id=production_run_id,
            scene_id=scene_id,
            stage="qa",
            status="completed",
            render_storage_key=storage_key,
            render_sha256=sha,
        )
        return {
            "scene_id": scene_id,
            "storage_key": storage_key,
            "sha256": sha,
            "size": size,
            "qa": qa,
        }


def execute_scenes_bounded_parallel(
    conf,
    *,
    workspace_id: str,
    job_id: str,
    production_run_id: str,
    scene_jobs: list[dict[str, Any]],
    max_workers: int = 2,
    failed_scenes_out: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Run independent scene coding/render tasks in bounded parallelism while reusing valid cached renders."""
    results: list[dict[str, Any]] = []
    pending_jobs: list[dict[str, Any]] = []

    with db(conf) as session:
        existing_renders = {
            (row.scene_id, row.dependency_fingerprint): row
            for row in session.scalars(
                select(SceneTask).where(
                    SceneTask.workspace_id == workspace_id,
                    SceneTask.job_id == job_id,
                    SceneTask.stage == "render",
                    SceneTask.status == "completed",
                ).order_by(SceneTask.updated_at)
            )
        }

    for item in scene_jobs:
        sid = item["scene_id"]
        prev = existing_renders.get((sid, item["dependency_fingerprint"]))
        if (
            prev is not None
            and prev.render_storage_key
            and prev.render_sha256
            and artifact_path(conf, prev.render_storage_key).is_file()
            and file_hash(artifact_path(conf, prev.render_storage_key)) == prev.render_sha256
        ):
            for stage in ("render", "qa"):
                mark_scene_task(conf, production_run_id=production_run_id, scene_id=sid, stage=stage,
                                status="completed", render_storage_key=prev.render_storage_key,
                                render_sha256=prev.render_sha256)
            results.append(
                {
                    "scene_id": sid,
                    "storage_key": prev.render_storage_key,
                    "sha256": prev.render_sha256,
                    "reused": True,
                }
            )
        else:
            pending_jobs.append(item)

    if not pending_jobs:
        return results

    if max_workers == 1:
        # Stop immediately at an interrupted chapter. Do not submit later work under its lease.
        for item in pending_jobs:
            try:
                result = render_scene_bundle(
                    conf, workspace_id=workspace_id, production_run_id=production_run_id,
                    scene_id=item["scene_id"], archive_bytes=item["archive_bytes"], manifest_dict=item["manifest"],
                    duration_seconds=item["duration_seconds"], render_options=item["render_options"],
                )
            except Error as exc:
                if exc.code != "QA_FAILED" or failed_scenes_out is None:
                    raise
                failed_scenes_out.append({"scene_id": item["scene_id"], "message": str(exc)})
                continue
            results.append(result | {"reused": False})
        by_scene = {r["scene_id"]: r for r in results}
        return [by_scene[item["scene_id"]] for item in scene_jobs if item["scene_id"] in by_scene]

    worker_count = max(1, min(max_workers, len(pending_jobs), 3))
    with ThreadPoolExecutor(max_workers=worker_count) as pool:
        future_map = {
            pool.submit(
                render_scene_bundle,
                conf,
                workspace_id=workspace_id,
                production_run_id=production_run_id,
                scene_id=item["scene_id"],
                archive_bytes=item["archive_bytes"],
                manifest_dict=item["manifest"],
                duration_seconds=item["duration_seconds"],
                render_options=item["render_options"],
            ): item["scene_id"]
            for item in pending_jobs
        }
        qa_failures: list[dict[str, Any]] = []
        first_fatal: Exception | None = None
        for fut in as_completed(future_map):
            sid = future_map[fut]
            try:
                res = fut.result()
                res["reused"] = False
                results.append(res)
            except Error as exc:
                if exc.code == "QA_FAILED" and failed_scenes_out is not None:
                    qa_failures.append({"scene_id": sid, "message": str(exc)})
                elif first_fatal is None:
                    first_fatal = exc
            except Exception as exc:
                if first_fatal is None:
                    first_fatal = exc
        if first_fatal is not None:
            raise first_fatal
        if qa_failures:
            failed_scenes_out.extend(qa_failures)

    by_scene = {r["scene_id"]: r for r in results}
    return [by_scene[item["scene_id"]] for item in scene_jobs if item["scene_id"] in by_scene]


def build_combined_scene_project_archive(
    *,
    job_id: str,
    attempt_id: str,
    provider_id: str,
    provider_model_id: str,
    remote_session_id: str,
    spec: dict[str, Any],
    brief: str,
    scene_sources: dict[str, dict[str, bytes]],
    render_options: dict[str, Any],
    scene_assets: dict[str, list[dict[str, Any]]] | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """Combine independently authored scene scripts into a single reproducible web_canvas project.zip."""
    scene_imports = []
    scene_branches = []
    combined_files: dict[str, bytes] = {}
    combined_assets = []
    for idx, scene in enumerate(spec.get("scenes", [])):
        sid = scene["id"]
        files = scene_sources.get(sid) or {}
        mod_name = f"scene_{idx + 1:02d}"
        entry = "src/scenes/scene.js"
        if entry not in files:
            raise Error("SOURCE_UNVERIFIED", f"Scene '{sid}' did not provide its authored scene module.", 422)
        prefix = f"src/scenes/{mod_name}"
        combined_files.update({f"{prefix}/{path}": content for path, content in files.items()})
        combined_assets.extend(
            asset | {"path": f"{prefix}/{asset['path']}"}
            for asset in (scene_assets or {}).get(sid, [])
        )
        scene_imports.append(f"import {{ renderScene as render_{mod_name} }} from './scenes/{mod_name}/{entry}';")
        scene_branches.append(
            f"  if (t >= {scene['start_seconds']} && (t < {scene['end_seconds']} || {str(idx == len(spec['scenes']) - 1).lower()})) {{\n"
            f"    return render_{mod_name}(ctx, t - {scene['start_seconds']}, {max(0.1, scene['end_seconds'] - scene['start_seconds'])}, w, h);\n"
            f"  }}"
        )

    combined_files["index.html"] = (
        "<!doctype html><html><body style=\"margin:0;background:#142236\">\n"
        f"<canvas id=\"c\" width=\"{render_options['width']}\" height=\"{render_options['height']}\"></canvas>\n"
        "<script type=\"module\" src=\"./src/main.js\"></script>\n"
        "</body></html>"
    ).encode("utf-8")
    combined_files["src/main.js"] = (
        "\n".join(scene_imports)
        + "\nconst canvas = document.getElementById('c');\n"
        "const ctx = canvas.getContext('2d');\n"
        "window.__AVS_RENDER_FRAME__ = (frame, t, dur, w, h) => {\n"
        "  if (canvas.width !== w) canvas.width = w;\n"
        "  if (canvas.height !== h) canvas.height = h;\n"
        + "\n".join(scene_branches)
        + "\n};\nwindow.__AVS_READY__ = true;\n"
    ).encode("utf-8")
    combined_files["video_spec.json"] = json.dumps(spec, ensure_ascii=False, indent=2).encode("utf-8")
    combined_files["settings.json"] = json.dumps(render_options, ensure_ascii=False, indent=2).encode("utf-8")

    import io

    buf = io.BytesIO()
    source_entries: list[dict[str, str]] = []
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel, raw in sorted(combined_files.items()):
            zf.writestr(zipfile.ZipInfo(rel), raw, compress_type=zipfile.ZIP_DEFLATED)
            if rel.endswith((".html", ".js", ".mjs", ".css", ".py")):
                source_entries.append(
                    {"path": rel, "sha256": hashlib.sha256(raw).hexdigest(), "purpose": f"authored source ({rel})"}
                )
    archive_bytes = buf.getvalue()
    manifest = {
        "schema_version": "2.0.0",
        "job_id": job_id,
        "attempt_id": attempt_id,
        "video_spec_sha256": hashlib.sha256(canonical(spec)).hexdigest(),
        "director_brief_sha256": hashlib.sha256(brief.encode("utf-8")).hexdigest(),
        "provider_id": provider_id,
        "provider_model_id": provider_model_id,
        "remote_session_id": remote_session_id,
        "runtime": {
            "engine": "web_canvas",
            "version": "1.0.0",
            "render_command": "avs-web-render --entry index.html",
            "working_directory": ".",
            "output": "video.mp4",
        },
        "generated_source_files": source_entries,
        "assets": combined_assets,
        "requested_settings": {},
        "applied_settings": {},
        "render_mode": "hybrid",
        "status": "project_ready",
        "rendered_mp4_sha256": None,
        "source_artifact_sha256": hashlib.sha256(archive_bytes).hexdigest(),
    }
    validated, _ = validate_project_bundle(
        manifest,
        archive_bytes,
        expected_job_id=job_id,
        expected_attempt_id=attempt_id,
        expected_provider_id=provider_id,
    )
    return archive_bytes, validated


def get_latest_artifact_payload(conf, workspace_id: str, artifact_id: str | None) -> dict[str, Any]:
    if not artifact_id:
        return {}
    with db(conf) as session:
        row = session.get(CreativeArtifact, artifact_id)
        if row is None or row.workspace_id != workspace_id:
            return {}
        return dict(row.payload or {})
