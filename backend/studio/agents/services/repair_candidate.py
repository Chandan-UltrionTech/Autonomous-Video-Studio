"""Keep reviewed production attempts available across bounded creative repairs."""
import json
from pathlib import Path

from ...contracts import Error
from ...storage import file_hash


def candidate_files(conf, job, attempt, directory, artifacts):
    root = (conf.data_dir / "work" / job.id).resolve()
    work = root / attempt
    render = work / directory
    if (work.resolve().parent != root or render.resolve().parent != work or work.is_symlink()
            or render.is_symlink() or Path(attempt).name != attempt or Path(directory).name != directory):
        raise Error("ARTIFACT_INVALID", "Invalid candidate location.")
    files = {}
    for kind, (name, _) in artifacts.items():
        path = render / name if (render / name).exists() else work / name
        if path.is_symlink():
            raise Error("ARTIFACT_INVALID", "Candidate contains a symbolic link.")
        if path.is_file():
            files[kind] = file_hash(path)
    return work, render, files


def capture(conf, job, state, artifacts):
    if job.applied.get("repair_fallback_version") != "1.0":
        return None
    directory = job.applied["render_directory"]
    work, render, files = candidate_files(conf, job, job.attempt_ref, directory, artifacts)
    qa = json.loads((render / "review_qa.json").read_bytes())
    if not qa.get("passed") or not qa.get("authored_source_verified"):
        return None
    manifest = json.loads((work / "production-manifest.json").read_bytes())
    coverage = (qa.get("creative_qa") or {}).get("coverage") or {}
    if (not files.get("agent_project") or files["agent_project"] != manifest.get("source_artifact_sha256")
            or not files.get("video") or files["video"] != coverage.get("video_sha256")):
        raise Error("ARTIFACT_INVALID", "The reviewed candidate no longer matches its source or video.")
    return {"run": state["production_run_id"], "attempt": job.attempt_ref, "remote": job.remote_id,
            "directory": directory, "files": files, "report": state["critique_report_id"],
            "output": job.applied["langgraph_production_output"]}


def recover(conf, job, state, artifacts, failure):
    candidate = job.applied.get("repair_candidate") or {}
    if (not state.get("repair_cycle") or candidate.get("run") != state["production_run_id"]
            or candidate.get("report") != state.get("critique_report_id")
            or failure not in {"QA_FAILED", "RENDER_FAILED", "preview_failed"}):
        return False
    work, _, files = candidate_files(conf, job, candidate["attempt"], candidate["directory"], artifacts)
    if files != candidate["files"]:
        raise Error("ARTIFACT_INVALID", "The saved repair candidate changed. Recovery stopped.")
    job.applied = job.applied | {
        "render_directory": candidate["directory"], "langgraph_work_dir": str(work),
        "langgraph_production_output": candidate["output"],
        "repair_recovery": {"run": candidate["run"], "failure": failure, "failed_attempt": job.attempt_ref,
                            "restored_sha256": files["video"], "report": candidate["report"]},
    }
    job.attempt_ref, job.remote_id = candidate["attempt"], candidate["remote"]
    return True
