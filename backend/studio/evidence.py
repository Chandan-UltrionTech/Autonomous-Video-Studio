"""Version-bound, workspace-scoped evidence downloads."""
import hashlib
import json
import tempfile
import zipfile

from sqlalchemy import select

from .contracts import Error
from .db import (
    Artifact,
    BillableEvent,
    ProductionCandidate,
    ProductionRun,
    Publication,
    Review,
    Version,
    WorkspaceCheckpoint,
    WorkspaceSession,
    WorkspaceTurn,
    now,
)
from .storage import artifact_path


def _execution_snapshot(session, job, version):
    def rows(model, *filters):
        return session.scalars(select(model).where(
            model.workspace_id == job.workspace_id, model.job_id == job.id, *filters,
        ).order_by(model.created_at, model.id))

    def fields(record, names):
        return {k: getattr(record, k) for k in names.split()}

    matching = select(ProductionCandidate.production_run_id).where(
        ProductionCandidate.workspace_id == job.workspace_id, ProductionCandidate.job_id == job.id,
        ProductionCandidate.video_sha256 == version.sha256, ProductionCandidate.disposition == "selected",
    )
    candidates = []
    for item in rows(ProductionCandidate, ProductionCandidate.production_run_id.in_(matching)):
        summary = fields(item, "id production_run_id iteration parent_candidate_id video_sha256 "
                         "source_manifest_sha256 runtime disposition created_at")
        summary["review_files"] = item.technical_qa.get("review_files", {})
        summary["scene_hashes"] = item.scene_hashes
        summary["selection_reason"] = item.technical_qa.get("selection_reason")
        summary["repair_targets"] = item.technical_qa.get("repair_targets", [])
        summary["evaluations"] = [{
            "scores": evaluation.get("scores", {}), "full_av_review": evaluation.get("full_av_review"),
            "rubric_version": evaluation.get("rubric_version"),
            "findings": [{k: f.get(k) for k in ("criterion", "severity", "start_seconds", "end_seconds", "repair_class")}
                         for f in evaluation.get("findings", [])],
        } for evaluation in item.evaluations]
        candidates.append(summary)
    sessions = list(rows(WorkspaceSession, WorkspaceSession.production_run_id.in_(matching)))
    session_ids = [s.id for s in sessions]

    def related(model, names):
        records = session.scalars(select(model).where(
            model.workspace_id == job.workspace_id, model.session_id.in_(session_ids)
        ).order_by(model.created_at, model.id))
        return [fields(r, names) for r in records]

    return {
        "runs": [fields(r, "id parent_run_id graph_version status created_at updated_at")
                 for r in rows(ProductionRun, ProductionRun.id.in_(matching))],
        "turns": related(WorkspaceTurn, "id session_id sequence purpose provider_turn_id task_sha256 state created_at updated_at"),
        "checkpoints": related(WorkspaceCheckpoint, "session_id turn_id sha256 created_at"),
        "candidates": candidates,
        "sessions": [fields(r, "id production_run_id provider_id provider_session_id state turns_used created_at")
                     for r in sessions],
        "reviews": [fields(r, "id asset_hash metadata_hash decision created_at revoked_at")
                    for r in rows(Review, Review.version_id == version.id)],
        "publications": [fields(r, "id review_id account_id asset_hash metadata_hash status remote_post_id created_at")
                         for r in rows(Publication, Publication.version_id == version.id)],
    }


def create_archive(session, conf, job, version_id):
    from .worker import ARTIFACTS

    version = session.scalar(select(Version).where(Version.id == version_id, Version.job_id == job.id))
    if not version:
        raise Error("NOT_FOUND", "Video version unavailable.", 404)
    records = session.scalars(select(Artifact).where(Artifact.version_id == version.id).order_by(Artifact.kind)).all()
    if not any(r.kind == "video" and r.sha256 == version.sha256 for r in records):
        raise Error("ARTIFACT_INVALID", "Version does not match its video.", 409)
    events = session.scalars(select(BillableEvent).where(
        BillableEvent.workspace_id == job.workspace_id, BillableEvent.job_id == job.id,
    ).order_by(BillableEvent.created_at, BillableEvent.id))
    keys = ("id", "provider", "model", "stage", "cost_micro_usd", "cost_basis", "tariff_version", "reconciliation_version", "state", "created_at", "updated_at")
    evidence = {"schema_version": "1.1.0", "job_id": job.id, "version_id": version.id,
                "version_number": version.number, "video_sha256": version.sha256, "files": [],
                "execution_snapshot": _execution_snapshot(session, job, version),
                "cost_snapshot": {"scope": "whole_job", "as_of": now(),
                                  "events": [{k: getattr(e, k) for k in keys} for e in events]}}
    output = tempfile.TemporaryFile()
    try:
        with zipfile.ZipFile(output, "w") as archive:
            for record in records:
                if record.kind not in ARTIFACTS or record.kind.endswith("_log"):
                    continue
                if record.storage_key != f"{job.workspace_id}/{record.id}":
                    raise Error("ARTIFACT_INVALID", "Invalid artifact binding.", 409)
                path = artifact_path(conf, record.storage_key)
                name = "artifacts/" + ARTIFACTS[record.kind][0]
                digest, size = hashlib.sha256(), 0
                if not path.is_file():
                    raise Error("ARTIFACT_MISSING", "An archived file is unavailable.", 404)
                with path.open("rb") as src, archive.open(name, "w", force_zip64=True) as dst:
                    while block := src.read(1024**2):
                        size += len(block)
                        if size > record.size:
                            raise Error("ARTIFACT_INVALID", "Artifact size changed.", 409)
                        digest.update(block)
                        dst.write(block)
                if digest.hexdigest() != record.sha256 or size != record.size:
                    raise Error("ARTIFACT_INVALID", "Artifact integrity verification failed.", 409)
                evidence["files"].append({"path": name, "sha256": record.sha256, "bytes": size})
            archive.writestr("evidence.json", json.dumps(evidence, indent=2))
        output.seek(0)
        return output
    except BaseException:
        output.close()
        raise


def chunks(archive):
    with archive:
        while block := archive.read(1024**2):
            yield block
