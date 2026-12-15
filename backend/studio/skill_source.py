"""Read public GitHub skill packages without running third-party installers."""

import io
import re
import shlex
import stat
import zipfile
from datetime import timedelta
from pathlib import PurePosixPath
from time import monotonic
from urllib.parse import urlsplit

import httpx
from sqlalchemy import func, select

from .contracts import Error, digest, utcnow
from .db import IntelligenceOperation, db, lock_row, lock_workspace, now, uid
from .skills_service import (
    MAX_SKILL_ARCHIVE_BYTES,
    MAX_SKILL_MEMBER_COUNT,
    inspect_skill_markdown,
    inspect_skill_zip,
    save_skill_package,
)
from .workflow import audit

REPOSITORY_PART = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}\Z")
DIRECTORY_PART = re.compile(r"[A-Za-z0-9_.-]{1,100}\Z")
SHA = re.compile(r"[a-f0-9]{40}\Z")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
MAX_REPOSITORY = 8 * 1024 * 1024
TYPE = "skill_import"


def parse_source(source: str) -> dict:
    try:
        words = shlex.split(source)
    except ValueError as exc:
        raise Error("SKILL_SOURCE_INVALID", "Enter a public GitHub URL or a supported skills command.", 422) from exc
    skill = None
    if words[:3] == ["npx", "skills", "add"] and len(words) in (4, 6):
        location = words[3]
        if len(words) == 6:
            if words[4] != "--skill" or not SLUG.fullmatch(words[5]):
                raise Error("SKILL_SOURCE_INVALID", "Only the --skill selector is supported.", 422)
            skill = words[5]
    elif len(words) == 1:
        location = words[0]
    else:
        raise Error("SKILL_SOURCE_INVALID", "Enter a public GitHub URL or a supported skills command.", 422)
    path = location.split("/")
    if "://" in location:
        url = urlsplit(location)
        if url.scheme != "https" or url.netloc.lower() != "github.com" or url.query or url.fragment:
            raise Error("SKILL_SOURCE_INVALID", "Use a public HTTPS GitHub repository URL.", 422)
        path = url.path.strip("/").split("/")
    if len(path) < 2 or not all(REPOSITORY_PART.fullmatch(part) for part in path[:2]):
        raise Error("SKILL_SOURCE_INVALID", "Use a valid GitHub repository and skill path.", 422)
    commit, directory = None, None
    if len(path) > 2:
        if (len(path) < 5 or path[2] != "tree" or not SHA.fullmatch(path[3])
                or any(part in {".", ".."} or not DIRECTORY_PART.fullmatch(part) for part in path[4:])):
            raise Error("SKILL_SOURCE_INVALID", "Folder URLs must include the full Git commit hash.", 422)
        commit, directory = path[3], "/".join(path[4:])
    return {"repository": "/".join(path[:2]), "commit": commit, "directory": directory, "skill": skill}


def _fetch(url, limit):
    deadline = monotonic() + 40
    try:
        with httpx.Client(follow_redirects=False, trust_env=False, timeout=15) as client:
            with client.stream("GET", url, headers={"User-Agent": "Autonomous-Video-Studio"}) as response:
                if response.status_code != 200:
                    raise Error("SKILL_SOURCE_UNAVAILABLE", f"GitHub returned HTTP {response.status_code}.", 422)
                data = bytearray()
                for chunk in response.iter_bytes(chunk_size=65536):
                    if monotonic() > deadline:
                        raise Error("SKILL_SOURCE_UNAVAILABLE", "The repository download timed out.", 503)
                    if len(data) + len(chunk) > limit:
                        raise Error("SKILL_SOURCE_TOO_LARGE", "The GitHub package exceeds its download limit.", 422)
                    data.extend(chunk)
                return bytes(data)
    except httpx.RequestError as exc:
        raise Error("SKILL_SOURCE_UNAVAILABLE", "GitHub could not be reached.", 503) from exc


def _package(raw, source):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        files = {}
        for member in archive.infolist():
            if member.is_dir():
                continue
            name = member.filename
            parts = PurePosixPath(name).parts
            if name.startswith("/") or "\\" in name or len(parts) < 2 or ".." in parts or ":" in name:
                raise Error("SKILL_SOURCE_INVALID", "The repository contains an unsafe file path.", 422)
            relative = "/".join(parts[1:])
            if relative in files:
                raise Error("SKILL_SOURCE_INVALID", "The repository contains duplicate paths.", 422)
            files[relative] = member
        candidates = [path for path in files if PurePosixPath(path).name == "SKILL.md"]
        if len(candidates) > 250:
            raise Error("SKILL_SOURCE_TOO_LARGE", "The repository has too many skill declarations.", 422)
        if source["directory"]:
            candidates = [path for path in candidates if PurePosixPath(path).parent.as_posix() == source["directory"]]
        if source["skill"]:
            matching = []
            for path in candidates:
                member = files[path]
                if member.file_size > 128_000:
                    continue
                try:
                    name = inspect_skill_markdown(archive.read(member))["frontmatter"]["name"]
                except Error:
                    continue
                if name == source["skill"]:
                    matching.append(path)
            candidates = matching
        if len(candidates) != 1:
            raise Error("SKILL_SOURCE_SELECTION", "Choose a repository folder or --skill value matching one SKILL.md.", 422)
        directory = PurePosixPath(candidates[0]).parent
        members = [(PurePosixPath(name).relative_to(directory).as_posix(), member)
                   for name, member in files.items() if PurePosixPath(name).is_relative_to(directory)]
        upstream_notices = {"license", "license.md", "license.txt", "copying", "notice", "notice.md", "notice.txt"}
        existing_names = {name.casefold() for name, _ in members}
        if directory != PurePosixPath("."):
            members.extend((name, member) for name, member in files.items()
                           if name.casefold() in upstream_notices and name.casefold() not in existing_names)
        if len(members) > MAX_SKILL_MEMBER_COUNT or sum(member.file_size for _, member in members) > MAX_SKILL_ARCHIVE_BYTES:
            raise Error("SKILL_SOURCE_TOO_LARGE", "The selected skill exceeds package limits.", 422)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as package:
            for name, member in sorted(members):
                mode = stat.S_IFMT(member.external_attr >> 16)
                if mode not in (0, stat.S_IFREG) or member.flag_bits & 1:
                    raise Error("SKILL_SOURCE_INVALID", "The selected skill contains unsupported file types.", 422)
                package.writestr(zipfile.ZipInfo(name), archive.read(member))
    parsed = inspect_skill_zip(buffer.getvalue())
    if source["skill"] and parsed["frontmatter"]["name"] != source["skill"]:
        raise Error("SKILL_SOURCE_SELECTION", "The selected SKILL.md name does not match the requested skill.", 422)
    return parsed


def load_source(source):
    import json

    repo = source["repository"]
    try:
        if not (commit := source["commit"]):
            commits = json.loads(_fetch(f"https://api.github.com/repos/{repo}/commits?per_page=1", 256 * 1024))
            commit = commits[0]["sha"]
        if not isinstance(commit, str) or not SHA.fullmatch(commit):
            raise ValueError("Invalid upstream commit.")
        raw = _fetch(f"https://codeload.github.com/{repo}/zip/{commit}", MAX_REPOSITORY)
        parsed = _package(raw, source)
    except (ValueError, IndexError, KeyError, TypeError, zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
        raise Error("SKILL_SOURCE_INVALID", "GitHub did not return a readable skill package.", 422) from exc
    parsed["frontmatter"] = parsed["frontmatter"] | {
        "source_repository": f"https://github.com/{repo}", "source_commit": commit,
    }
    if not parsed["frontmatter"].get("license"):
        parsed["frontmatter"]["license"] = "Unspecified upstream license"
    return parsed


def enqueue_source(session, actor, body, key):
    lock_workspace(session, actor.workspace_id)
    source = parse_source(body.source)
    payload = source | {"scope": body.scope}
    existing = session.scalar(select(IntelligenceOperation).where(
        IntelligenceOperation.workspace_id == actor.workspace_id, IntelligenceOperation.requested_by == actor.id,
        IntelligenceOperation.idempotency_key == key,
    ))
    fingerprint = digest(payload)
    if existing:
        if existing.operation_type != TYPE or existing.request_hash != fingerprint:
            raise Error("IDEMPOTENCY_CONFLICT", "This key was used for another intelligence request.", 409)
        return existing
    pending = session.scalar(select(func.count(IntelligenceOperation.id)).where(
        IntelligenceOperation.workspace_id == actor.workspace_id, IntelligenceOperation.operation_type == TYPE,
        IntelligenceOperation.status.in_(("queued", "running")),
    ))
    if pending >= 4:
        raise Error("SKILL_IMPORT_BUSY", "Wait for the queued skill imports to finish.", 429, True)
    row = IntelligenceOperation(
        workspace_id=actor.workspace_id, requested_by=actor.id, operation_type=TYPE, status="queued",
        idempotency_key=key, request_hash=fingerprint, payload=payload,
    )
    session.add(row)
    session.flush()
    audit(session, actor.workspace_id, actor.id, "skill.import_queued", row.id)
    return row


def source_view(row):
    return {"schema_version": "1.0", "id": row.id, "status": row.status, "result": row.result, "error": row.error}


def process_skill_source(conf):
    with db(conf) as session:
        candidate = session.execute(select(IntelligenceOperation.id, IntelligenceOperation.workspace_id).where(
            IntelligenceOperation.operation_type == TYPE, IntelligenceOperation.status.in_(("queued", "running")),
            IntelligenceOperation.next_at <= now(),
        ).order_by(IntelligenceOperation.next_at, IntelligenceOperation.created_at).limit(1)).first()
    if not candidate:
        return False
    identifier, workspace_id = candidate
    with db(conf, write=True) as session:
        lock_workspace(session, workspace_id)
        row = lock_row(session, IntelligenceOperation, identifier)
        if not row or row.status not in ("queued", "running") or row.next_at > now():
            return False
        if row.attempts >= 3:
            row.status = "failed"
            row.error = {"code": "SKILL_IMPORT_INTERRUPTED", "message": "Import was interrupted repeatedly."}
            row.updated_at = now()
            return True
        token, payload = uid(), row.payload
        row.status, row.lease_token, row.attempts = "running", token, row.attempts + 1
        row.next_at = (utcnow() + timedelta(minutes=3)).isoformat()
    parsed, error = None, None
    try:
        parsed = load_source(payload)
    except Error as exc:
        error = {"code": exc.code, "message": str(exc)}
    with db(conf, write=True) as session:
        lock_workspace(session, workspace_id)
        row = lock_row(session, IntelligenceOperation, identifier)
        if not row or row.lease_token != token:
            return True
        if parsed is not None:
            try:
                with session.begin_nested():
                    saved = save_skill_package(session, conf, workspace_id=workspace_id, actor_id=row.requested_by,
                                               parsed=parsed, scope=payload["scope"])
                row.result = {
                    "package_id": saved["id"], "version_id": saved["active_version"]["id"], "name": saved["name"],
                    "commit": parsed["frontmatter"]["source_commit"], "repository": parsed["frontmatter"]["source_repository"],
                    "approval_status": saved["active_version"]["approval_status"],
                }
            except Error as exc:
                error = {"code": exc.code, "message": str(exc)}
        row.status, row.error, row.updated_at, row.lease_token = "failed" if error else "completed", error, now(), None
        audit(session, workspace_id, row.requested_by, f"skill.import_{row.status}", row.id)
    return True
