"""Crash-safe artifact lifecycle, quarantine, and operator-reportable orphan garbage collection."""

from __future__ import annotations

import json
import shutil
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select

from .contracts import Error, canonical, utcnow
from .db import (
    Artifact,
    CreativeArtifact,
    DeliveryVariant,
    Job,
    MediaAsset,
    Project,
    ProviderOperation,
    ResourceLease,
    SceneTask,
    SkillVersion,
    StageArtifact,
    TimelineRevision,
    db,
    now,
)
from .projects import cleanup_expired_drafts
from .storage import file_hash
from .workflow import ACTIVE, PLAN_REVIEW

_IN_FLIGHT_OP_STATES = {
    "prepared",
    "awaiting_budget_authorization",
    "dispatching",
    "submitted",
    "queued_externally",
    "running",
    "completed_externally",
    "downloading",
    "validating",
    "unknown",
    "reconciliation_required",
}


def _collect_referenced_keys(session) -> set[str]:
    """Collect every object storage key referenced anywhere in committed database state."""
    refs: set[str] = set()

    for key in session.scalars(select(Artifact.storage_key)):
        if key:
            refs.add(key)

    for ws_id, sa_id in session.execute(
        select(Job.workspace_id, StageArtifact.id).join(Job, Job.id == StageArtifact.job_id)
    ):
        refs.add(f"{ws_id}/{sa_id}")

    for ws_id, ma_id in session.execute(
        select(Project.workspace_id, MediaAsset.id).join(Project, Project.id == MediaAsset.project_id)
    ):
        refs.add(f"{ws_id}/{ma_id}")

    for s_key, c_key, cap_key in session.execute(
        select(
            DeliveryVariant.storage_key,
            DeliveryVariant.cover_storage_key,
            DeliveryVariant.captions_storage_key,
        )
    ):
        for k in (s_key, c_key, cap_key):
            if k:
                refs.add(k)

    for key in session.scalars(select(SkillVersion.storage_key)):
        if key:
            refs.add(key)

    for key in session.scalars(select(CreativeArtifact.storage_key)):
        if key:
            refs.add(key)

    for key in session.scalars(select(SceneTask.render_storage_key)):
        if key:
            refs.add(key)

    for ws_id, res_meta in session.execute(select(ProviderOperation.workspace_id, ProviderOperation.result_metadata)):
        if isinstance(res_meta, dict):
            sk = res_meta.get("storage_key")
            if isinstance(sk, str) and sk:
                refs.add(sk)
            for val in res_meta.values():
                if isinstance(val, dict) and isinstance(val.get("storage_key"), str):
                    refs.add(val["storage_key"])

    for ws_id, tl_json in session.execute(select(TimelineRevision.workspace_id, TimelineRevision.timeline_json)):
        if isinstance(tl_json, dict):
            for track in tl_json.get("tracks") or []:
                for clip in (track or {}).get("clips") or []:
                    sref = (clip or {}).get("source_ref") or {}
                    if isinstance(sref.get("storage_key"), str):
                        refs.add(sref["storage_key"])
                    if isinstance(sref.get("artifact_id"), str) and sref.get("kind") in {"stage_artifact", "media_asset"}:
                        refs.add(f"{ws_id}/{sref['artifact_id']}")

    return refs


def _active_workspaces(session) -> set[str]:
    """Identify workspaces with active leases, active jobs, or in-flight provider operations."""
    ts = now()
    active_ws: set[str] = set()
    for ws_id in session.scalars(select(ResourceLease.workspace_id).where(ResourceLease.lease_until > ts)):
        if ws_id:
            active_ws.add(ws_id)
    for ws_id in session.scalars(
        select(Job.workspace_id).where(Job.status.in_(ACTIVE | {PLAN_REVIEW}))
    ):
        if ws_id:
            active_ws.add(ws_id)
    for ws_id in session.scalars(
        select(ProviderOperation.workspace_id).where(ProviderOperation.state.in_(_IN_FLIGHT_OP_STATES))
    ):
        if ws_id:
            active_ws.add(ws_id)
    return active_ws


def _safe_move(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    src.replace(dst)


def run_artifact_gc(
    conf,
    *,
    dry_run: bool = True,
    grace_seconds: int = 3600,
    quarantine_seconds: int = 86400,
    now_epoch: float | None = None,
) -> dict[str, Any]:
    """Scan object storage and quarantine/delete verified orphan artifacts safely."""
    if grace_seconds < 0 or quarantine_seconds < 0:
        raise Error("INVALID_REQUEST", "GC grace and quarantine windows must be non-negative.", 422)

    current_epoch = float(now_epoch) if now_epoch is not None else time.time()
    objects_root = (conf.data_dir / "objects").resolve()
    quarantine_root = (conf.data_dir / "quarantine").resolve()

    expired_drafts_cleaned = 0
    if not dry_run:
        with db(conf, write=True) as session:
            expired_drafts_cleaned = cleanup_expired_drafts(session)

    with db(conf) as session:
        referenced = _collect_referenced_keys(session)
        active_ws = _active_workspaces(session)

    scanned_objects = 0
    referenced_count = 0
    protected_recent_count = 0
    protected_active_count = 0
    orphan_candidates: list[dict[str, Any]] = []
    quarantined: list[dict[str, Any]] = []
    deleted: list[dict[str, Any]] = []
    restored: list[dict[str, Any]] = []
    errors: list[str] = []
    reclaimed_bytes = 0

    # Pass 1: Scan objects_root for unreferenced files past grace_seconds in non-active workspaces
    if objects_root.is_dir():
        for ws_dir in sorted(objects_root.iterdir()):
            if not ws_dir.is_dir():
                continue
            ws_id = ws_dir.name
            for obj_file in sorted(ws_dir.iterdir()):
                if not obj_file.is_file():
                    continue
                scanned_objects += 1
                key = f"{ws_id}/{obj_file.name}"
                if key in referenced:
                    referenced_count += 1
                    continue
                stat_res = obj_file.stat()
                age_s = current_epoch - stat_res.st_mtime
                if age_s < grace_seconds:
                    protected_recent_count += 1
                    continue
                if ws_id in active_ws:
                    protected_active_count += 1
                    continue

                entry = {
                    "storage_key": key,
                    "bytes": stat_res.st_size,
                    "age_seconds": round(age_s, 2),
                    "sha256": file_hash(obj_file),
                }
                orphan_candidates.append(entry)
                if not dry_run:
                    q_dir = quarantine_root / ws_id / obj_file.name
                    q_blob = q_dir / "blob"
                    q_meta = q_dir / "quarantine.json"
                    try:
                        if q_blob.exists():
                            continue
                        _safe_move(obj_file, q_blob)
                        eligible_at = (
                            datetime.fromtimestamp(current_epoch, tz=timezone.utc)
                            + timedelta(seconds=quarantine_seconds)
                        ).isoformat()
                        q_meta.write_bytes(
                            canonical(
                                entry
                                | {
                                    "quarantined_at": utcnow().isoformat(),
                                    "quarantined_epoch": current_epoch,
                                    "eligible_delete_epoch": current_epoch + quarantine_seconds,
                                    "eligible_delete_at": eligible_at,
                                    "reason": "unreferenced_past_grace",
                                }
                            )
                        )
                        quarantined.append(entry)
                    except OSError as exc:
                        errors.append(f"quarantine:{key}:{exc}")

    # Pass 2: Second eligibility verification on quarantined items before permanent deletion
    if quarantine_root.is_dir():
        with db(conf) as session:
            fresh_refs = _collect_referenced_keys(session)
            fresh_active_ws = _active_workspaces(session)

        for ws_dir in sorted(quarantine_root.iterdir()):
            if not ws_dir.is_dir():
                continue
            ws_id = ws_dir.name
            for item_dir in sorted(ws_dir.iterdir()):
                if not item_dir.is_dir():
                    continue
                q_blob = item_dir / "blob"
                q_meta = item_dir / "quarantine.json"
                if not q_meta.is_file():
                    continue
                try:
                    meta = json.loads(q_meta.read_text("utf-8"))
                except (OSError, ValueError):
                    continue
                key = meta.get("storage_key") or f"{ws_id}/{item_dir.name}"
                if key in fresh_refs:
                    # Became referenced again! Restore to objects_root instead of deleting
                    if not dry_run and q_blob.is_file():
                        restore_path = objects_root / key
                        if not restore_path.exists():
                            _safe_move(q_blob, restore_path)
                        shutil.rmtree(item_dir, ignore_errors=True)
                    restored.append({"storage_key": key, "reason": "referenced_on_second_check"})
                    continue

                if ws_id in fresh_active_ws:
                    continue

                eligible_epoch = float(meta.get("eligible_delete_epoch") or 0.0)
                if current_epoch >= eligible_epoch:
                    size = int(meta.get("bytes") or (q_blob.stat().st_size if q_blob.is_file() else 0))
                    del_entry = {"storage_key": key, "bytes": size, "sha256": meta.get("sha256")}
                    if not dry_run:
                        try:
                            shutil.rmtree(item_dir)
                            deleted.append(del_entry)
                            reclaimed_bytes += size
                        except OSError as exc:
                            errors.append(f"delete:{key}:{exc}")
                    else:
                        deleted.append(del_entry | {"would_delete": True})
                        reclaimed_bytes += size

    # Pass 3: Identify/clean stale temporary work directories for terminal jobs past grace_seconds
    work_root = (conf.data_dir / "work").resolve()
    work_candidates: list[dict[str, Any]] = []
    work_cleaned: list[dict[str, Any]] = []
    if work_root.is_dir():
        with db(conf) as session:
            terminal_jobs = {
                j.id: j.status
                for j in session.scalars(select(Job))
                if j.status in {"awaiting_review", "approved", "rejected", "canceled", "failed"}
            }
            active_jobs = {
                j.id
                for j in session.scalars(select(Job).where(Job.status.in_(ACTIVE | {PLAN_REVIEW})))
            }
            inflight_job_ids = {
                op.job_id
                for op in session.scalars(select(ProviderOperation).where(ProviderOperation.state.in_(_IN_FLIGHT_OP_STATES)))
                if op.job_id
            }

        for job_dir in sorted(work_root.iterdir()):
            if not job_dir.is_dir():
                continue
            jid = job_dir.name
            if jid in active_jobs or jid in inflight_job_ids:
                continue
            if jid not in terminal_jobs:
                continue
            dir_mtime = job_dir.stat().st_mtime
            if current_epoch - dir_mtime < grace_seconds:
                continue
            total_sz = sum(f.stat().st_size for f in job_dir.rglob("*") if f.is_file())
            w_entry = {"job_id": jid, "status": terminal_jobs[jid], "bytes": total_sz}
            work_candidates.append(w_entry)
            if not dry_run:
                try:
                    shutil.rmtree(job_dir)
                    work_cleaned.append(w_entry)
                    reclaimed_bytes += total_sz
                except OSError as exc:
                    errors.append(f"work_clean:{jid}:{exc}")

    return {
        "schema_version": "1.0.0",
        "dry_run": dry_run,
        "grace_seconds": grace_seconds,
        "quarantine_seconds": quarantine_seconds,
        "scanned_objects": scanned_objects,
        "referenced_count": referenced_count,
        "protected_recent_count": protected_recent_count,
        "protected_active_count": protected_active_count,
        "orphan_candidates": orphan_candidates,
        "quarantined": quarantined,
        "deleted": deleted,
        "restored": restored,
        "work_dirs_candidates": work_candidates,
        "work_dirs_cleaned": work_cleaned,
        "expired_drafts_cleaned": expired_drafts_cleaned,
        "reclaimed_bytes": reclaimed_bytes,
        "errors": errors,
        "checked_at": utcnow().isoformat(),
    }
