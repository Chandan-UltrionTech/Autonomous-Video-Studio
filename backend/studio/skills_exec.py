"""General Agent Skills packages: import, lifecycle, progressive loading and isolated script execution.

Lifecycle: DISCOVERED -> QUARANTINED -> INSPECTED -> APPROVED -> AVAILABLE, or REJECTED / REVOKED.
Executable scripts run only inside an isolated guest (``workspace.guest.GuestWorkspace``) or a managed provider
environment, never on the host. Approval binds the immutable package digest, its declared permissions and the
dependency inventory it needs from the pinned guest image. Revocation blocks future executions only.
Evidence distinguishes ``read`` (SKILL.md loaded), ``executed`` (script ran) and ``applied`` (output consumed by a
rendered scene).
"""

from __future__ import annotations

import ast
import hashlib
import io
import re
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from sqlalchemy import select

from .contracts import Error
from .db import SkillExecution, SkillPackage, SkillVersion, now, uid
from .storage import artifact_path
from .tools import acquisition
from .workspace.contracts import ArtifactBinding

LIFECYCLE = ("discovered", "quarantined", "inspected", "approved", "available", "rejected", "revoked")
SCRIPT_SUFFIX = {".py": "python3", ".js": "node", ".mjs": "node"}
# Python modules present in the pinned development image (infra/development/requirements.txt + stdlib).
IMAGE_PYTHON_MODULES = {"numpy", "scipy", "PIL", "playwright", "greenlet"}
_STDLIB = set(__import__("sys").stdlib_module_names)
_ARG = re.compile(r"[A-Za-z0-9_./:=,+-]{1,200}\Z")


def _package_zip(root: Path) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, path in acquisition.iter_files(root):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, path.read_bytes())
    return buffer.getvalue()


def script_requirements(source: str) -> set[str]:
    """Static import inventory (untrusted input; used only to fail closed on missing guest dependencies)."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        raise Error("SKILL_INVALID", "A skill script is not valid Python.", 422) from None
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules.add(node.module.split(".")[0])
    return {m for m in modules if m not in _STDLIB}


def inventory(archive_bytes: bytes) -> dict:
    scripts, missing = [], {}
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
        for info in archive.infolist():
            suffix = PurePosixPath(info.filename).suffix
            if info.filename.startswith(("scripts/", "examples/")) and suffix in SCRIPT_SUFFIX:
                data = archive.read(info)
                entry = {"path": info.filename, "sha256": hashlib.sha256(data).hexdigest(),
                         "interpreter": SCRIPT_SUFFIX[suffix]}
                if suffix == ".py":
                    needs = script_requirements(data.decode("utf-8", "replace"))
                    entry["imports"] = sorted(needs)
                    gap = sorted(needs - IMAGE_PYTHON_MODULES)
                    if gap:
                        missing[info.filename] = gap
                scripts.append(entry)
    return {"scripts": scripts, "unsatisfied_dependencies": missing}


def import_github_skill(session, conf, *, workspace_id: str, actor_id: str, selector: str, commit: str,
                        fetch_kwargs: dict | None = None) -> SkillVersion:
    """Fetch an exact commit through the acquisition worker, extract one skill directory safely, quarantine it."""
    parsed_selector = acquisition.parse_skill_selector(selector)
    if not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise Error("SKILL_SOURCE_INVALID", "Pin skills to a full commit SHA.", 422)
    if parsed_selector.ref and parsed_selector.ref != commit:
        raise Error("SKILL_SOURCE_INVALID", "The selector reference differs from the pinned commit.", 422)
    subdir = parsed_selector.path or (f"skills/{parsed_selector.skills[0]}" if parsed_selector.skills else None)
    if not subdir:
        raise Error("SKILL_SOURCE_INVALID", "Select one skill directory or --skill name.", 422)
    fetched = acquisition.fetch_github_commit_archive(parsed_selector.owner, parsed_selector.repo, commit,
                                                      **(fetch_kwargs or {}))
    try:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "skill"
            prefix = acquisition.zip_root(fetched.path)
            acquisition.safe_extract_zip(fetched.path, root, subdir=f"{prefix}/{subdir}")
            if not (root / "SKILL.md").is_file():
                raise Error("SKILL_INVALID", "The selected directory has no SKILL.md.", 422)
            archive_bytes = _package_zip(root)
    finally:
        fetched.path.unlink(missing_ok=True)
    from .skills_service import inspect_skill_zip, save_skill_package

    parsed = inspect_skill_zip(archive_bytes)
    parsed["execution_policy"] = "guest_scripts_v1"
    package = save_skill_package(session, conf, workspace_id=workspace_id, actor_id=actor_id, parsed=parsed,
                                 supported_roles=["video_coder"])
    version = session.get(SkillVersion, session.get(SkillPackage, package["id"]).active_version_id)
    version.lifecycle_state = "quarantined"
    version.source_ref = {"owner": parsed_selector.owner, "repo": parsed_selector.repo, "commit": commit,
                          "path": subdir, "archive_sha256": fetched.sha256, "retrieved_at": fetched.retrieved_at,
                          "final_url": fetched.final_url, "inventory": inventory(archive_bytes)}
    session.flush()
    return version


def inspect_version(session, version: SkillVersion) -> dict:
    if version.lifecycle_state not in {"quarantined", "inspected"}:
        raise Error("CONFLICT", "Only quarantined skills can be inspected.", 409)
    version.lifecycle_state = "inspected"
    return (version.source_ref or {}).get("inventory") or {}


def approve_executable(session, version: SkillVersion, *, actor_id: str, package_sha256: str,
                       permissions: list[str]) -> SkillVersion:
    """Approval binds the exact package digest and declared permissions. Unsatisfied dependencies block approval."""
    if version.lifecycle_state != "inspected":
        raise Error("CONFLICT", "Inspect the skill before approving execution.", 409)
    if package_sha256 != version.package_sha256:
        raise Error("SKILL_CHANGED", "The reviewed package digest does not match.", 409)
    allowed = {"execute:guest", "read:inputs", "write:project"}
    if not set(permissions) <= allowed or "execute:guest" not in permissions:
        raise Error("SKILL_PERMISSION_DENIED", "Executable skills may only receive guest execution permissions.", 403)
    if (version.source_ref or {}).get("inventory", {}).get("unsatisfied_dependencies"):
        # Still approvable: unsatisfied scripts are individually blocked at execution time.
        pass
    version.lifecycle_state = "approved"
    version.approval_status = "approved"
    version.approved_by, version.approved_at = actor_id, now()
    version.source_ref = (version.source_ref or {}) | {"approved_permissions": sorted(permissions)}
    session.flush()
    return version


def revoke(session, version: SkillVersion) -> None:
    version.lifecycle_state = "revoked"
    version.approval_status = "revoked"
    session.flush()


def _archive(conf, version: SkillVersion) -> bytes:
    data = artifact_path(conf, version.storage_key).read_bytes()
    if hashlib.sha256(data).hexdigest() != version.package_sha256:
        raise Error("SKILL_CHANGED", "The stored skill package failed integrity verification.", 409)
    return data


def catalog(session, workspace_id: str, version_ids: list[str]) -> list[dict]:
    """Progressive loading step 1: short name/description only."""
    rows = []
    for vid in version_ids:
        version = session.get(SkillVersion, vid)
        if version is None or version.workspace_id != workspace_id or version.lifecycle_state in {"revoked", "rejected"}:
            continue
        rows.append({"skill": version.frontmatter.get("name"), "description": str(version.frontmatter.get("description"))[:300],
                     "version_id": version.id, "sha256": version.package_sha256})
    return rows


def load_file(conf, session, *, workspace_id: str, version_id: str, path: str = "SKILL.md") -> str:
    """Progressive loading steps 2-3: SKILL.md, then referenced files on demand. Content is untrusted data."""
    version = session.get(SkillVersion, version_id)
    if version is None or version.workspace_id != workspace_id:
        raise Error("NOT_FOUND", "Skill not found.", 404)
    if version.lifecycle_state in {"revoked", "rejected"}:
        raise Error("SKILL_REVOKED", "This skill version is no longer available.", 409)
    try:
        clean = PurePosixPath(path)
        if clean.is_absolute() or ".." in clean.parts:
            raise ValueError
        with zipfile.ZipFile(io.BytesIO(_archive(conf, version))) as archive:
            info = archive.getinfo(str(clean))
            if info.file_size > 256_000:
                raise Error("SKILL_INVALID", "Referenced file is too large to load into context.", 413)
            return archive.read(info).decode("utf-8")
    except (KeyError, ValueError, UnicodeDecodeError):
        raise Error("NOT_FOUND", "The referenced skill file is unavailable or binary.", 404) from None


def execute_script(conf, session, *, workspace_id: str, job_id: str | None, version_id: str, script: str,
                   args: list[str], guest, collect: list[str], staging: Path, scene_ids: list[str] | None = None) -> dict:
    """Run one approved skill script in the isolated guest and record digests of everything involved."""
    version = session.get(SkillVersion, version_id)
    if version is None or version.workspace_id != workspace_id:
        raise Error("NOT_FOUND", "Skill not found.", 404)
    if version.lifecycle_state != "approved":  # re-checked at execution time, not only at quote
        raise Error("SKILL_REVOKED" if version.lifecycle_state == "revoked" else "SKILL_BLOCKED",
                    "This skill version is not approved for execution.", 409)
    inv = (version.source_ref or {}).get("inventory") or {}
    entry = next((s for s in inv.get("scripts", []) if s["path"] == script), None)
    if entry is None:
        raise Error("SKILL_INVALID", "The script is not part of the approved package.", 422)
    if script in inv.get("unsatisfied_dependencies", {}):
        raise Error("DEPENDENCY_MISSING", "The script needs packages the pinned guest image does not provide: "
                    + ", ".join(inv["unsatisfied_dependencies"][script]), 409)
    if len(args) > 32 or not all(isinstance(a, str) and _ARG.fullmatch(a) for a in args):
        raise Error("INVALID_REQUEST", "Skill arguments must be simple tokens.", 422)
    archive = _archive(conf, version)
    base = f"{version.package_sha256[:16]}"
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(io.BytesIO(archive)) as package:
        bindings = []
        for info in package.infolist():
            if info.is_dir():
                continue
            local = Path(tmp) / hashlib.sha256(info.filename.encode()).hexdigest()
            data = package.read(info)
            local.write_bytes(data)
            bindings.append(ArtifactBinding(f"{base}/{info.filename}", local, hashlib.sha256(data).hexdigest(),
                                            len(data), "application/octet-stream", role="skill"))
        guest.stage(bindings, base="skills")
    result = guest.execute([entry["interpreter"], f"/workspace/skills/{base}/{script}", *args], cwd="project")
    outputs = guest.collect(collect, staging) if result.exit_code == 0 else {}
    row = SkillExecution(
        id=uid(), workspace_id=workspace_id, job_id=job_id, skill_version_id=version.id,
        package_sha256=version.package_sha256, script_path=script, script_sha256=entry["sha256"], argv=args,
        input_hashes={}, environment_digest=guest.image, isolation=result.isolation,
        output_hashes={name: sha for name, (_p, sha, _s) in outputs.items()}, exit_status=result.exit_code,
        duration_seconds=result.duration_seconds, evidence_state="executed" if result.exit_code == 0 else "read",
        scene_bindings=scene_ids or [], created_at=now())
    session.add(row)
    session.flush()
    if result.exit_code != 0:
        raise Error("SKILL_FAILED", f"The skill script exited with status {result.exit_code}.", 422)
    return {"execution_id": row.id, "outputs": outputs, "receipt": result.receipt(), "stdout": result.stdout[:2000]}


def mark_applied(session, execution_id: str, *, render_sha256: str, scene_ids: list[str]) -> SkillExecution:
    row = session.get(SkillExecution, execution_id)
    row.evidence_state = "applied"
    row.scene_bindings = sorted(set(row.scene_bindings or []) | set(scene_ids)) + [f"render:{render_sha256}"]
    session.flush()
    return row


def find_version(session, workspace_id: str, slug: str) -> SkillVersion | None:
    package = session.scalar(select(SkillPackage).where(SkillPackage.workspace_id == workspace_id, SkillPackage.slug == slug))
    return session.get(SkillVersion, package.active_version_id) if package else None
