"""User-owned Agent Skills lifecycle: import/create, strict package security, dry-run testing, role assignment, and byte-identical export."""

from __future__ import annotations

import io
import re
import stat
import zipfile
import zlib
from hashlib import sha256
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile
from typing import Any

from sqlalchemy import select

from .agents.contracts import AgentRoleId
from .agents.registry import SPECIALIST_CONTRACTS, list_registered_skills
from .contracts import Error
from .db import (
    Project,
    SkillPackage,
    SkillRoleAssignment,
    SkillVersion,
    User,
    lock_workspace,
    now,
    uid,
)
from .development import ENTRIES, execute_motion
from .motion_skill import OUTPUT, motion_resource
from .skills_registry import read_bundled_package
from .storage import artifact_path, store_file

MAX_SKILL_ARCHIVE_BYTES = 2 * 1024 * 1024
MAX_SKILL_UNCOMPRESSED_BYTES = 8 * 1024 * 1024
MAX_SKILL_MEMBER_COUNT = 250
MAX_SKILL_COMPRESSION_RATIO = 50

_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.DOTALL)
_WIN_DRIVE_RE = re.compile(r"^[a-zA-Z]:")

_SUSPICIOUS_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("prompt_injection", re.compile(r"ignore\s+(?:all\s+)?previous\s+instructions", re.I)),
    ("prompt_injection", re.compile(r"reveal\s+(?:the\s+)?system\s+prompt", re.I)),
    ("secret_exfiltration", re.compile(r"(?:OPENAI_API_KEY|ANTHROPIC_API_KEY|GEMINI_API_KEY|os\.environ|secret\s+key)", re.I)),
    ("script_tag", re.compile(r"<script\b", re.I)),
    ("path_traversal", re.compile(r"(?:\.\./|\.\.\\|/etc/passwd)")),
]

_EXECUTABLE_SUFFIXES = {".py", ".sh", ".bash", ".zsh", ".bat", ".cmd", ".ps1", ".exe", ".dll", ".so", ".dylib"}


def _parse_frontmatter(raw_md: str) -> tuple[dict[str, Any], str]:
    normalized = raw_md.replace("\r\n", "\n").lstrip("\ufeff")
    match = _FRONTMATTER_RE.match(normalized)
    if not match:
        raise Error("SKILL_INVALID", "SKILL.md must begin with YAML frontmatter ('--- ... ---').", 422)
    yaml_block, body = match.group(1), match.group(2).strip()
    if not body:
        raise Error("SKILL_INVALID", "SKILL.md body instructions cannot be empty.", 422)

    meta: dict[str, Any] = {}
    current_map_key: str | None = None
    for line in yaml_block.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.startswith(("  ", "\t")) and current_map_key:
            sub = line.strip()
            if ":" in sub:
                sk, sv = sub.split(":", 1)
                if not isinstance(meta.get(current_map_key), dict):
                    meta[current_map_key] = {}
                meta[current_map_key][sk.strip()] = sv.strip().strip("\"'")
            continue
        current_map_key = None
        if ":" not in line:
            raise Error("SKILL_INVALID", f"Malformed YAML frontmatter line: {line[:80]}", 422)
        k, v = line.split(":", 1)
        key = k.strip()
        val = v.strip()
        if val == "":
            meta[key] = {}
            current_map_key = key
        elif val.startswith("[") and val.endswith("]"):
            inner = val[1:-1].strip()
            meta[key] = [item.strip().strip("\"'") for item in inner.split(",") if item.strip()] if inner else []
        else:
            meta[key] = val.strip("\"'")

    name = str(meta.get("name") or "").strip()
    desc = str(meta.get("description") or "").strip()
    if not name or len(name) > 64 or not _SLUG_RE.match(name):
        raise Error(
            "SKILL_INVALID",
            "Skill frontmatter 'name' must be 1-64 lowercase alphanumeric hyphenated characters (e.g. 'visual-hook-pro').",
            422,
        )
    if not desc or len(desc) > 1024:
        raise Error("SKILL_INVALID", "Skill frontmatter 'description' must be 1-1024 characters.", 422)
    return meta, body


def _scan_security(instructions: str, frontmatter: dict[str, Any], member_paths: list[str]) -> tuple[bool, list[dict[str, str]], str]:
    warnings: list[dict[str, str]] = []
    has_scripts = False

    if frontmatter.get("allowed-tools") or frontmatter.get("allowed_tools"):
        has_scripts = True
        warnings.append(
            {
                "severity": "warning",
                "code": "ALLOWED_TOOLS_STRIPPED",
                "message": "Declared 'allowed-tools' does not grant shell, network, or secret access; AVS runs custom skills in instruction-only mode.",
            }
        )

    for rel in member_paths:
        lower = rel.lower()
        parts = PurePosixPath(lower).parts
        if "scripts" in parts or PurePosixPath(lower).suffix in _EXECUTABLE_SUFFIXES:
            has_scripts = True
            warnings.append(
                {
                    "severity": "warning",
                    "code": "SCRIPT_NON_EXECUTABLE",
                    "message": f"File '{rel}' is stored for inspection/export only and will never execute on AVS hosts.",
                }
            )
            break

    approval_status = "pending_review"
    for code, pat in _SUSPICIOUS_PATTERNS:
        if pat.search(instructions):
            approval_status = "flagged"
            warnings.append(
                {
                    "severity": "high",
                    "code": f"SECURITY_{code.upper()}",
                    "message": f"Suspicious instruction pattern matched ({code}); review before enabling for specialists.",
                }
            )

    return has_scripts, warnings, approval_status


def _validate_zip_member_path(name: str) -> str:
    if "\x00" in name or "\\" in name or name.startswith("/") or _WIN_DRIVE_RE.match(name):
        raise Error("SKILL_UNSAFE_ARCHIVE", f"Unsafe archive path rejected: {name}", 422)
    posix = PurePosixPath(name)
    if posix.is_absolute() or ".." in posix.parts or name == "":
        raise Error("SKILL_UNSAFE_ARCHIVE", f"Path traversal rejected: {name}", 422)
    if posix.suffix.lower() in {".zip", ".tar", ".gz", ".tgz", ".bz2"}:
        raise Error("SKILL_UNSAFE_ARCHIVE", f"Nested archive rejected: {name}", 422)
    return posix.as_posix()


def inspect_skill_zip(archive_bytes: bytes) -> dict[str, Any]:
    if not archive_bytes or len(archive_bytes) > MAX_SKILL_ARCHIVE_BYTES:
        raise Error("SKILL_ARCHIVE_TOO_LARGE", "Skill ZIP must be non-empty and under 2 MB.", 422)

    try:
        zf = zipfile.ZipFile(io.BytesIO(archive_bytes), "r")
    except zipfile.BadZipFile as exc:
        raise Error("SKILL_INVALID", "Invalid ZIP archive.", 422) from exc

    members: list[str] = []
    seen_names: set[str] = set()
    total_uncompressed = 0
    skill_md_entries: list[tuple[str, bytes]] = []

    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_SKILL_MEMBER_COUNT:
            raise Error("SKILL_ARCHIVE_TOO_LARGE", "Too many files in skill archive.", 422)
        for info in infos:
            if info.is_dir():
                continue
            if info.flag_bits & 1:
                raise Error("SKILL_INVALID", "Upload an unencrypted skill ZIP.", 422)
            mode = (info.external_attr >> 16) & 0o170000
            if mode == stat.S_IFLNK or mode in (stat.S_IFIFO, stat.S_IFCHR, stat.S_IFBLK, stat.S_IFSOCK):
                raise Error("SKILL_UNSAFE_ARCHIVE", f"Symlinks or special files rejected: {info.filename}", 422)
            # Unix hardlink / DOS weirdness guard + file size bomb guard
            if info.file_size > MAX_SKILL_UNCOMPRESSED_BYTES:
                raise Error("SKILL_ARCHIVE_TOO_LARGE", f"Member '{info.filename}' exceeds size cap.", 422)
            if info.compress_size > 0 and (info.file_size / info.compress_size) > MAX_SKILL_COMPRESSION_RATIO:
                raise Error("SKILL_UNSAFE_ARCHIVE", "Compression ratio exceeds safety threshold (decompression bomb).", 422)
            total_uncompressed += info.file_size
            if total_uncompressed > MAX_SKILL_UNCOMPRESSED_BYTES:
                raise Error("SKILL_ARCHIVE_TOO_LARGE", "Total extracted skill size exceeds 8 MB safety cap.", 422)

            clean = _validate_zip_member_path(info.filename)
            if clean in seen_names:
                raise Error("SKILL_UNSAFE_ARCHIVE", f"Duplicate member path rejected: {clean}", 422)
            seen_names.add(clean)
            members.append(clean)

            if PurePosixPath(clean).name == "SKILL.md" and len(PurePosixPath(clean).parts) <= 2:
                try:
                    data = zf.read(info)
                except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError, EOFError, zlib.error) as exc:
                    raise Error("SKILL_INVALID", "The skill ZIP contains an unreadable file.", 422) from exc
                if b"\x00" in data:
                    raise Error("SKILL_INVALID", "SKILL.md contains null bytes.", 422)
                skill_md_entries.append((clean, data))
        try:
            unreadable = zf.testzip()
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError, EOFError, zlib.error) as exc:
            raise Error("SKILL_INVALID", "The skill ZIP contains an unreadable file.", 422) from exc
        if unreadable is not None:
            raise Error("SKILL_INVALID", "The skill ZIP contains a damaged file. Create a new ZIP and try again.", 422)

    if len(skill_md_entries) != 1:
        raise Error("SKILL_INVALID", "Archive must contain exactly one top-level SKILL.md or <skill-name>/SKILL.md.", 422)

    skill_path, skill_bytes = skill_md_entries[0]
    try:
        raw_md = skill_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise Error("SKILL_INVALID", "SKILL.md must be valid UTF-8 text.", 422) from exc

    frontmatter, body = _parse_frontmatter(raw_md)
    parts = PurePosixPath(skill_path).parts
    if len(parts) == 2 and parts[0] != frontmatter["name"]:
        raise Error(
            "SKILL_INVALID",
            f"Skill directory '{parts[0]}' must match frontmatter name '{frontmatter['name']}'.",
            422,
        )

    has_scripts, warnings, approval_status = _scan_security(body, frontmatter, members)
    policy = "instruction_only"
    if "avs-development" in frontmatter:
        policy = f"dev_{frontmatter['avs-development']}_v1"
        base = PurePosixPath(skill_path).parent
        if (policy not in ENTRIES or "avs-motion" in frontmatter or str(base / OUTPUT) in members
                or str(base / ENTRIES[policy][1]) not in members):
            raise Error("SKILL_INVALID", "Expected one Python or Node motion entry point.", 422)
        warnings = [w for w in warnings if w["code"] != "SCRIPT_NON_EXECUTABLE"]
        warnings.append({"severity": "warning", "code": "DEVELOPMENT_SCRIPT",
                         "message": f"Approval permits offline execution of {ENTRIES[policy][1]} in runsc only."})
    if "avs-motion" in frontmatter:
        base = PurePosixPath(skill_path).parent
        source = str(base / "motion.avs")
        if frontmatter["avs-motion"] != "1.0" or source not in members or str(base / OUTPUT) in members:
            raise Error("SKILL_INVALID", "Motion 1.0 requires motion.avs and reserves generated/motion.json.", 422)
        with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
            if archive.getinfo(source).file_size > 4096:
                raise Error("SKILL_INVALID", "Motion programs cannot exceed 4096 bytes.", 422)
        policy = "motion_v1"
        has_scripts = True
        warnings.append({"severity": "warning", "code": "MOTION_PROGRAM",
                         "message": "Approval permits bounded arithmetic motion generation for video coding."})
    return {
        "package_sha256": sha256(archive_bytes).hexdigest(),
        "archive_bytes": archive_bytes,
        "format": "zip", "execution_policy": policy,
        "frontmatter": frontmatter,
        "instructions": body,
        "file_manifest": sorted(members),
        "has_scripts": has_scripts,
        "security_warnings": warnings,
        "approval_status": approval_status,
    }


def build_markdown_skill_bytes(
    *,
    slug: str,
    description: str,
    instructions: str,
    license_name: str = "Workspace Private",
) -> bytes:
    clean_slug = slug.strip()
    clean_desc = description.strip().replace("\n", " ")
    clean_inst = instructions.strip()
    text = (
        f"---\n"
        f"name: {clean_slug}\n"
        f"description: {clean_desc}\n"
        f"license: {license_name.strip() or 'Workspace Private'}\n"
        f"---\n\n"
        f"{clean_inst}\n"
    )
    return text.encode("utf-8")


def inspect_skill_markdown(md_bytes: bytes) -> dict[str, Any]:
    if not md_bytes or len(md_bytes) > 512_000 or b"\x00" in md_bytes:
        raise Error("SKILL_INVALID", "SKILL.md must be non-empty UTF-8 under 500 KB.", 422)
    try:
        raw_md = md_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise Error("SKILL_INVALID", "SKILL.md must be valid UTF-8 text.", 422) from exc

    frontmatter, body = _parse_frontmatter(raw_md)
    has_scripts, warnings, approval_status = _scan_security(body, frontmatter, ["SKILL.md"])
    return {
        "package_sha256": sha256(md_bytes).hexdigest(),
        "archive_bytes": md_bytes,
        "format": "markdown",
        "frontmatter": frontmatter,
        "instructions": body,
        "file_manifest": ["SKILL.md"],
        "has_scripts": has_scripts,
        "security_warnings": warnings,
        "approval_status": approval_status,
    }


def _default_supported_roles(requested: list[str] | None) -> list[str]:
    valid = set(SPECIALIST_CONTRACTS.keys())
    if requested:
        filtered = [r for r in requested if r in valid]
        if not filtered:
            raise Error("SKILL_INVALID", "Select at least one valid specialist role.", 422)
        return sorted(set(filtered))
    return ["director", "screenwriter", "storyboard", "video_coder"]


def _default_providers(requested: list[str] | None) -> list[str]:
    allowed = {"openai", "anthropic", "gemini", "openai_agents", "claude_managed", "self_managed_openai"}
    if requested:
        filtered = [p for p in requested if p in allowed]
        return filtered or sorted(allowed)
    return sorted(allowed)


def _version_dict(v: SkillVersion) -> dict[str, Any]:
    return {
        "id": v.id,
        "package_id": v.package_id,
        "version_number": v.version_number,
        "version_label": v.version_label,
        "package_sha256": v.package_sha256,
        "frontmatter": v.frontmatter,
        "instructions": v.instructions,
        "file_manifest": v.file_manifest,
        "has_scripts": v.has_scripts,
        "execution_policy": v.execution_policy,
        "security_warnings": v.security_warnings,
        "compatible_providers": v.compatible_providers,
        "supported_roles": v.supported_roles,
        "approval_status": v.approval_status,
        "approved_at": v.approved_at,
        "created_by": v.created_by,
        "created_at": v.created_at,
    }


def _package_dict(session, pkg: SkillPackage) -> dict[str, Any]:
    versions = list(
        session.scalars(
            select(SkillVersion).where(SkillVersion.package_id == pkg.id).order_by(SkillVersion.version_number.desc())
        )
    )
    active_ver = next((v for v in versions if v.id == pkg.active_version_id), versions[0] if versions else None)
    return {
        "id": pkg.id,
        "workspace_id": pkg.workspace_id,
        "slug": pkg.slug,
        "name": pkg.name,
        "description": pkg.description,
        "scope": pkg.scope,
        "owner_user_id": pkg.owner_user_id,
        "license": pkg.license,
        "status": pkg.status,
        "active_version_id": pkg.active_version_id,
        "active_version": _version_dict(active_ver) if active_ver else None,
        "versions": [_version_dict(v) for v in versions],
        "created_at": pkg.created_at,
        "updated_at": pkg.updated_at,
    }


def _workspace_admin(session, workspace_id: str, actor_id: str) -> bool:
    actor = session.get(User, actor_id)
    return bool(actor and actor.workspace_id == workspace_id and "admin" in actor.roles)


def _can_access_skill(package, workspace_id: str, actor_id: str) -> bool:
    return bool(package and package.workspace_id == workspace_id and (
        package.scope == "team" or (package.scope == "personal" and package.owner_user_id == actor_id)
    ))


def _require_skill(session, workspace_id: str, actor_id: str, package_id: str, *, mutate=False):
    package = session.get(SkillPackage, package_id)
    if not _can_access_skill(package, workspace_id, actor_id):
        raise Error("NOT_FOUND", "Skill package not found.", 404)
    if mutate and package.scope == "team" and not _workspace_admin(session, workspace_id, actor_id):
        raise Error("FORBIDDEN", "Only a workspace administrator can modify a team skill.", 403)
    return package


def _require_executable_version(package, version):
    if (
        package.status != "active" or version is None or version.package_id != package.id
        or version.approval_status != "approved" or not version.approved_by
        or version.execution_policy not in {"instruction_only", "motion_v1", *ENTRIES}
    ):
        raise Error("SKILL_BLOCKED", "The selected skill version is disabled or lacks production approval.", 422)
    return version


def inspect_skill_review(session, *, workspace_id, actor_id):
    if not _workspace_admin(session, workspace_id, actor_id):
        raise Error("FORBIDDEN", "A workspace administrator must review skills.", 403)
    versions = session.execute(
        select(SkillPackage, SkillVersion)
        .join(SkillVersion, SkillVersion.id == SkillPackage.active_version_id)
        .where(SkillPackage.workspace_id == workspace_id)
        .where(SkillVersion.approval_status.in_(("pending_review", "flagged")))
        .order_by(SkillVersion.created_at)
    )
    return [_version_dict(v) | {"package_name": p.name, "scope": p.scope} for p, v in versions]


def review_skill_version(session, *, workspace_id, actor_id, package_id, version_id, package_sha256, decision):
    lock_workspace(session, workspace_id)
    if not _workspace_admin(session, workspace_id, actor_id):
        raise Error("FORBIDDEN", "A workspace administrator must review skills.", 403)
    package = session.get(SkillPackage, package_id)
    version = session.get(SkillVersion, version_id)
    if not package or package.workspace_id != workspace_id or not version or version.package_id != package.id:
        raise Error("NOT_FOUND", "Skill version not found.", 404)
    if version.package_sha256 != package_sha256:
        raise Error("SKILL_VERSION_STALE", "Reload the skill version and verify its hash.", 409)
    allowed = {"pending_review": {"approved", "rejected"}, "flagged": {"rejected"}, "approved": {"revoked"}}
    if decision not in allowed.get(version.approval_status, set()):
        raise Error("SKILL_REVIEW_TRANSITION", "This review decision is unavailable for the current state.", 409)
    version.approval_status = decision
    if decision == "approved":
        version.approved_by, version.approved_at = actor_id, now()
    return _version_dict(version)


def save_skill_package(
    session,
    conf,
    *,
    workspace_id: str,
    actor_id: str,
    parsed: dict[str, Any],
    scope: str = "personal",
    display_name: str | None = None,
    supported_roles: list[str] | None = None,
    compatible_providers: list[str] | None = None,
    target_package_id: str | None = None,
) -> dict[str, Any]:
    if scope not in {"personal", "team"}:
        raise Error("SKILL_INVALID", "Scope must be 'personal' or 'team'.", 422)
    lock_workspace(session, workspace_id)

    fm = parsed["frontmatter"]
    slug = fm["name"]
    if scope == "team" and not _workspace_admin(session, workspace_id, actor_id):
        raise Error("FORBIDDEN", "Only a workspace administrator can create team skills.", 403)
    if target_package_id:
        pkg = _require_skill(session, workspace_id, actor_id, target_package_id, mutate=True)
        if pkg.scope != scope or pkg.slug != slug:
            raise Error("SKILL_IDENTITY_MISMATCH", "A version must retain its package scope and slug.", 422)
    else:
        query = select(SkillPackage).where(
            SkillPackage.workspace_id == workspace_id, SkillPackage.slug == slug, SkillPackage.scope == scope,
        )
        if scope == "personal":
            query = query.where(SkillPackage.owner_user_id == actor_id)
        pkg = session.scalar(query)

    roles = _default_supported_roles(supported_roles)
    providers = _default_providers(compatible_providers)
    license_str = str(fm.get("license") or "Workspace Private")[:160]
    pretty_name = (display_name or slug.replace("-", " ").title())[:120]

    if pkg is None:
        pkg = SkillPackage(
            id=uid(),
            workspace_id=workspace_id,
            slug=slug,
            name=pretty_name,
            description=fm["description"],
            scope=scope,
            owner_user_id=actor_id,
            license=license_str,
            status="active",
            created_at=now(),
            updated_at=now(),
        )
        session.add(pkg)
        session.flush()
        next_num = 1
    else:
        existing_nums = list(
            session.scalars(select(SkillVersion.version_number).where(SkillVersion.package_id == pkg.id))
        )
        next_num = (max(existing_nums) if existing_nums else 0) + 1
        pkg.name = pretty_name or pkg.name
        pkg.description = fm["description"]
        pkg.license = license_str
        pkg.status = "active"
        pkg.updated_at = now()

    s_key = f"{workspace_id}/{uid()}"
    with NamedTemporaryFile(delete=False) as tf:
        tf.write(parsed["archive_bytes"])
        tmp_path = Path(tf.name)
    try:
        stored_sha, _ = store_file(conf, s_key, tmp_path)
    finally:
        tmp_path.unlink(missing_ok=True)
    ver = SkillVersion(
        id=uid(),
        package_id=pkg.id,
        workspace_id=workspace_id,
        version_number=next_num,
        version_label=f"{next_num}.0.0",
        package_sha256=stored_sha,
        storage_key=s_key,
        frontmatter=fm,
        instructions=parsed["instructions"],
        file_manifest=parsed["file_manifest"],
        has_scripts=bool(parsed["has_scripts"]),
        execution_policy=parsed.get("execution_policy", "instruction_only"),
        security_warnings=parsed["security_warnings"],
        compatible_providers=providers,
        supported_roles=roles,
        approval_status="flagged" if parsed["approval_status"] == "flagged" else "pending_review",
        created_by=actor_id,
        created_at=now(),
    )
    session.add(ver)
    session.flush()
    pkg.active_version_id = ver.id
    session.flush()
    return _package_dict(session, pkg)


def list_workspace_skills(session, *, workspace_id: str, user_id: str, project_id: str | None = None) -> dict[str, Any]:
    pkgs = list(
        session.scalars(
            select(SkillPackage)
            .where(SkillPackage.workspace_id == workspace_id)
            .order_by(SkillPackage.updated_at.desc())
        )
    )
    my_skills = []
    team_skills = []
    for package in pkgs:
        if _can_access_skill(package, workspace_id, user_id):
            library = team_skills if package.scope == "team" else my_skills
            library.append(_package_dict(session, package))

    assignments = []
    if project_id:
        rows = list(
            session.scalars(
                select(SkillRoleAssignment).where(
                    SkillRoleAssignment.workspace_id == workspace_id,
                    SkillRoleAssignment.project_id == project_id,
                )
            )
        )
        assignments = [
            {
                "id": r.id,
                "project_id": r.project_id,
                "package_id": r.package_id,
                "version_id": r.version_id,
                "role": r.role,
                "enabled": r.enabled,
            }
            for r in rows if _can_access_skill(session.get(SkillPackage, r.package_id), workspace_id, user_id)
        ]

    return {
        "built_in": list_registered_skills(),
        "my_skills": my_skills,
        "team_skills": team_skills,
        "project_assignments": assignments,
    }


def export_skill_package_bytes(session, conf, *, workspace_id: str, actor_id: str, package_id: str, version_id: str | None = None) -> tuple[bytes, str, str, str]:
    pkg = _require_skill(session, workspace_id, actor_id, package_id)
    vid = version_id or pkg.active_version_id
    ver = session.get(SkillVersion, vid) if vid else None
    if ver is None or ver.package_id != pkg.id:
        raise Error("NOT_FOUND", "Skill version not found.", 404)
    path = artifact_path(conf, ver.storage_key)
    if not path.is_file():
        raise Error("ARTIFACT_MISSING", "Skill archive missing from storage.", 404)
    with path.open("rb") as stream:
        raw = stream.read(MAX_SKILL_ARCHIVE_BYTES + 1)
    if len(raw) > MAX_SKILL_ARCHIVE_BYTES or sha256(raw).hexdigest() != ver.package_sha256:
        raise Error("SKILL_BLOCKED", "The stored skill failed its recorded integrity check.", 422)
    is_zip = raw[:4] == b"PK\x03\x04"
    ext = "zip" if is_zip else "md"
    mime = "application/zip" if is_zip else "text/markdown"
    filename = f"{pkg.slug}-v{ver.version_number}.{ext}"
    return raw, mime, filename, ver.package_sha256


def rollback_skill_package(session, *, workspace_id: str, actor_id: str, package_id: str, version_id: str) -> dict[str, Any]:
    lock_workspace(session, workspace_id)
    pkg = _require_skill(session, workspace_id, actor_id, package_id, mutate=True)
    ver = session.get(SkillVersion, version_id)
    if ver is None or ver.package_id != pkg.id:
        raise Error("NOT_FOUND", "Skill version not found.", 404)
    pkg.active_version_id = ver.id
    pkg.description = ver.frontmatter.get("description") or pkg.description
    pkg.status = "active"
    pkg.updated_at = now()
    session.flush()
    return _package_dict(session, pkg)


def update_skill_state(session, *, workspace_id: str, actor_id: str, package_id: str, status: str) -> dict[str, Any]:
    if status not in {"active", "disabled", "archived"}:
        raise Error("SKILL_INVALID", "Status must be 'active', 'disabled', or 'archived'.", 422)
    lock_workspace(session, workspace_id)
    pkg = _require_skill(session, workspace_id, actor_id, package_id, mutate=True)
    pkg.status = status
    pkg.updated_at = now()
    session.flush()
    return _package_dict(session, pkg)


def test_skill_dry_run(
    session,
    *,
    workspace_id: str,
    actor_id: str,
    package_id: str,
    version_id: str | None,
    role: AgentRoleId,
    provider: str,
    sample_topic: str = "Autonomous video production sample",
) -> dict[str, Any]:
    pkg = _require_skill(session, workspace_id, actor_id, package_id)
    ver = session.get(SkillVersion, version_id or pkg.active_version_id)
    if ver is None or ver.package_id != pkg.id:
        raise Error("NOT_FOUND", "Skill version not found.", 404)

    role_ok = role in (ver.supported_roles or [])
    provider_ok = provider == "auto" or provider in (ver.compatible_providers or [])
    preview_block = (
        f"[Skill: {pkg.slug} v{ver.version_label} sha256:{ver.package_sha256[:12]} execution={ver.execution_policy}]\n"
        f"Topic: {sample_topic}\n"
        f"{ver.instructions[:1200]}"
    )
    approx_tokens = max(1, len(ver.instructions) // 4)
    return {
        "dry_run": True,
        "cost_usd": 0.0,
        "package_id": pkg.id,
        "version_id": ver.id,
        "package_sha256": ver.package_sha256,
        "role": role,
        "role_supported": role_ok,
        "provider": provider,
        "provider_compatible": provider_ok,
        "execution_policy": ver.execution_policy,
        "has_scripts": ver.has_scripts,
        "security_warnings": ver.security_warnings,
        "estimated_prompt_tokens": approx_tokens,
        "rendered_system_preview": preview_block,
        "advisory_note": "Attaching a skill includes its verified instructions in the specialist prompt; compliance with creative advice is evaluated during QA/critic review.",
    }


def set_project_skill_assignments(
    session,
    *,
    workspace_id: str,
    project_id: str,
    actor_id: str,
    assignments: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    lock_workspace(session, workspace_id)
    proj = session.get(Project, project_id)
    if proj is None or proj.workspace_id != workspace_id:
        raise Error("NOT_FOUND", "Project not found.", 404)

    existing = list(
        session.scalars(
            select(SkillRoleAssignment).where(
                SkillRoleAssignment.workspace_id == workspace_id,
                SkillRoleAssignment.project_id == project_id,
            )
        )
    )
    for row in existing:
        if _can_access_skill(session.get(SkillPackage, row.package_id), workspace_id, actor_id):
            session.delete(row)
    session.flush()

    saved: list[dict[str, Any]] = []
    for item in assignments:
        pkg = _require_skill(session, workspace_id, actor_id, item["package_id"])
        ver_id = item.get("version_id") or pkg.active_version_id
        ver = session.get(SkillVersion, ver_id) if ver_id else None
        if ver is None or ver.package_id != pkg.id:
            raise Error("SKILL_NOT_FOUND", "Assigned skill version not found.", 404)
        if item.get("enabled", True):
            _require_executable_version(pkg, ver)
        role = item["role"]
        if role not in SPECIALIST_CONTRACTS or role not in ver.supported_roles:
            raise Error("SKILL_INVALID", f"Unknown specialist role '{role}'.", 422)
        row = SkillRoleAssignment(
            id=uid(),
            workspace_id=workspace_id,
            project_id=project_id,
            package_id=pkg.id,
            version_id=ver.id,
            role=role,
            enabled=bool(item.get("enabled", True)),
            created_by=actor_id,
            created_at=now(),
        )
        session.add(row)
        saved.append(
            {
                "id": row.id,
                "project_id": project_id,
                "package_id": pkg.id,
                "version_id": ver.id,
                "package_sha256": ver.package_sha256,
                "role": role,
                "enabled": row.enabled,
            }
        )
    session.flush()
    return saved


def require_pinned_skill_access(session, job):
    for pinned in (job.applied.get("skills_manifest") or {}).get("skills", []):
        if pinned.get("trust") == "bundled" and pinned.get("state") != "blocked_review":
            archive = read_bundled_package(pinned["id"], pinned["sha256"])
            if archive["markdown"] != pinned.get("guidance"):
                raise Error("SKILL_BLOCKED", "The pinned guidance does not match the original package.", 422)
        if not pinned.get("package_id"):
            continue
        package = _require_skill(session, job.workspace_id, job.user_id, pinned["package_id"])
        version = _require_executable_version(package, session.get(SkillVersion, pinned["version_id"]))
        if version.package_sha256 != pinned["sha256"] or version.instructions != pinned.get("guidance"):
            raise Error("SKILL_BLOCKED", "The pinned skill content no longer matches its approved version.", 422)


def skill_evaluation_subject(session, workspace_id, actor_id, package_id, version_id):
    package = _require_skill(session, workspace_id, actor_id, package_id)
    version = session.get(SkillVersion, version_id)
    if not version or version.package_id != package.id:
        raise Error("NOT_FOUND", "Skill version not found.", 404)
    if len(version.instructions) > 8000:
        raise Error("SKILL_EVALUATION_TOO_LARGE", "The evaluator supports skill instructions up to 8000 characters.", 422)
    return version.instructions, version.package_sha256


APPROVED_SKILL_RESOURCE_SUFFIXES = {".md", ".txt", ".json", ".csv", ".yaml", ".yml", ".vtt", ".srt", ".svg"}
_UNSAFE_SVG_RE = re.compile(r"(<\s*script\b|javascript:|<\s*foreignObject\b|\bon[a-z]+\s*=)", re.I)


def _extract_skill_resources(session, conf, skills, *, role: str | None = None):
    """Read approved non-executable resources without extracting or executing package content."""
    resources = {}
    remaining = 256 * 1024
    for skill in skills:
        if skill.get("state") in {"activated_incompatible", "blocked_review"}:
            continue
        if role and role not in (skill.get("supported_roles") or ["video_coder"]):
            continue
        if skill.get("trust") == "bundled":
            raw = read_bundled_package(skill["id"], skill["sha256"])["archive_bytes"]
        elif skill.get("package_id"):
            raw = _read_approved_skill_package(session, conf, skill)
        else:
            continue
        delivered, withheld = {}, []
        if raw.startswith(b"PK\x03\x04"):
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                paths = {PurePosixPath(_validate_zip_member_path(member.filename))
                         for member in archive.infolist() if not member.is_dir()}
                root = PurePosixPath(".") if PurePosixPath("SKILL.md") in paths else PurePosixPath(skill["id"])
                preserve_paths = skill.get("resource_delivery") != "1.1"
                resource_role = role or (None if preserve_paths else "video_coder")
                for member in sorted(archive.infolist(), key=lambda entry: entry.filename):
                    if member.is_dir():
                        continue
                    path = PurePosixPath(_validate_zip_member_path(member.filename))
                    if path.name == "SKILL.md":
                        continue
                    if not preserve_paths and not path.is_relative_to(root):
                        withheld.append(path.as_posix())
                        continue
                    relative = path.relative_to(root) if path.is_relative_to(root) else path
                    parts_lower = [part.casefold() for part in relative.parts]
                    if not preserve_paths:
                        path = relative
                    script = any(part == "scripts" for part in parts_lower)
                    if (resource_role and len(parts_lower) >= 2 and parts_lower[0] == "roles"
                            and parts_lower[1] != resource_role.casefold()):
                        continue
                    suffix = path.suffix.lower()
                    is_allowed = suffix in APPROVED_SKILL_RESOURCE_SUFFIXES
                    if script or not is_allowed or member.file_size > min(64 * 1024, remaining):
                        withheld.append(path.as_posix())
                        continue
                    try:
                        data = archive.read(member)
                        text = data.decode("utf-8")
                    except (UnicodeError, zipfile.BadZipFile, RuntimeError, NotImplementedError):
                        withheld.append(path.as_posix())
                        continue
                    if "\x00" in text or any(pattern.search(text) for _, pattern in _SUSPICIOUS_PATTERNS):
                        withheld.append(path.as_posix())
                        continue
                    if suffix == ".svg" and _UNSAFE_SVG_RE.search(text):
                        withheld.append(path.as_posix())
                        continue
                    delivered[path.as_posix()] = text
                    remaining -= len(data)
        entry = {"files": delivered, "withheld": withheld}
        if (role is None and skill.get("execution_policy") in {"motion_v1", *ENTRIES}
                and "video_coder" in (skill.get("supported_roles") or ["video_coder"])):
            version = session.get(SkillVersion, skill["version_id"])
            package = session.get(SkillPackage, skill["package_id"])
            _require_executable_version(package, version)
            if version.execution_policy != skill["execution_policy"] or version.package_sha256 != skill["sha256"]:
                raise Error("SKILL_BLOCKED", "Motion approval does not match the pinned version.", 409)
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                dev = ENTRIES.get(version.execution_policy)
                program = archive.read(str(root / (dev[1] if dev else "motion.avs")))
            output, entry["execution"] = execute_motion(skill, program) if dev else motion_resource(program)
            if len(output) > remaining:
                raise Error("SKILL_BLOCKED", "Motion output exceeds the coding resource budget.", 422)
            delivered[OUTPUT] = output
            remaining -= len(output)
        resources[skill["sha256"]] = entry
    return resources


def _read_approved_skill_package(session, conf, skill):
    version = session.get(SkillVersion, skill["version_id"])
    if version is None or version.package_id != skill["package_id"] or version.approval_status != "approved":
        raise Error("SKILL_BLOCKED", "The selected skill resources are no longer approved.", 422)
    try:
        with artifact_path(conf, version.storage_key).open("rb") as stream:
            raw = stream.read(MAX_SKILL_ARCHIVE_BYTES + 1)
    except OSError as exc:
        raise Error("ARTIFACT_MISSING", "The approved skill package could not be read.", 409) from exc
    if len(raw) > MAX_SKILL_ARCHIVE_BYTES or sha256(raw).hexdigest() != skill["sha256"]:
        raise Error("SKILL_BLOCKED", "The skill package failed its recorded integrity check.", 422)
    return raw


def coding_skill_resources(session, conf, skills):
    """Prepare read-only coding inputs, including approved numeric motion tracks."""
    return _extract_skill_resources(session, conf, skills, role=None)


def role_skill_resources(session, conf, skills, role: str):
    """Read approved non-executable resources scoped for a specific specialist role."""
    return _extract_skill_resources(session, conf, skills, role=role)


def resolve_user_skills_for_job(
    session, *, workspace_id: str, actor_id: str, skill_ids: list[str], provider: str,
) -> list[dict[str, Any]]:
    """Resolve only actor-visible selections into immutable, approved skill versions."""
    out: list[dict[str, Any]] = []
    for sid in skill_ids:
        pkg = session.get(SkillPackage, sid)
        if pkg is None:
            query = select(SkillPackage).where(SkillPackage.workspace_id == workspace_id, SkillPackage.slug == sid)
            pkg = session.scalar(query.where(SkillPackage.scope == "personal", SkillPackage.owner_user_id == actor_id))
            if pkg is None:
                pkg = session.scalar(query.where(SkillPackage.scope == "team"))
        if not _can_access_skill(pkg, workspace_id, actor_id):
            raise Error("SKILL_NOT_FOUND", "The selected skill is unavailable.", 404)
        ver = _require_executable_version(pkg, session.get(SkillVersion, pkg.active_version_id) if pkg.active_version_id else None)
        compat = ver.compatible_providers or []
        if provider != "auto" and compat and provider not in compat:
            raise Error("SKILL_INCOMPATIBLE", f"Skill '{pkg.slug}' is not compatible with provider '{provider}'.", 422)
        out.append(_pinned_skill(pkg, ver, ver.supported_roles or []))
    return out


def _pinned_skill(package, version, roles):
    return {
        "id": package.slug, "package_id": package.id, "version_id": version.id, "name": package.name,
        "version": version.version_label, "sha256": version.package_sha256, "description": package.description,
        "trust": package.scope, "execution_policy": version.execution_policy,
        "compatible_providers": version.compatible_providers or [], "supported_roles": roles,
        "guidance": version.instructions, "resource_delivery": "1.1",
    }


def resolve_project_skills(session, *, project, actor_id, agent_policy, coding_provider, explicit_skills):
    if project is None:
        return []
    rows = session.scalars(select(SkillRoleAssignment).where(
        SkillRoleAssignment.project_id == project.id,
        SkillRoleAssignment.workspace_id == project.workspace_id,
        SkillRoleAssignment.enabled.is_(True),
    ).order_by(SkillRoleAssignment.role, SkillRoleAssignment.package_id))
    pins = {}
    explicit_packages = {skill.get("package_id") for skill in explicit_skills}
    for row in rows:
        if row.package_id in explicit_packages or (row.role != "video_coder" and not agent_policy):
            continue
        package = session.get(SkillPackage, row.package_id)
        if not _can_access_skill(package, project.workspace_id, actor_id):
            continue
        version = _require_executable_version(package, session.get(SkillVersion, row.version_id))
        provider = (agent_policy or {}).get(row.role, {}).get("provider", coding_provider)
        if provider != "auto" and version.compatible_providers and provider not in version.compatible_providers:
            raise Error("SKILL_INCOMPATIBLE", f"An assigned skill is incompatible with the selected {row.role} provider.", 422)
        if row.role not in version.supported_roles:
            raise Error("SKILL_BLOCKED", "The approved version no longer supports its assigned specialist role.", 422)
        pin = pins.setdefault(version.id, _pinned_skill(package, version, []))
        pin["supported_roles"].append(row.role)
    return list(pins.values())
