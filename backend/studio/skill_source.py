"""Import bounded public GitHub skill packages as data for AVS security review."""

import io
import json
import re
import shlex
import zipfile
from datetime import timedelta
from hashlib import sha1
from pathlib import PurePosixPath
from time import monotonic
from urllib.parse import quote, unquote, urlsplit

import httpx
from sqlalchemy import func, select

from studio import spending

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
SHA = re.compile(r"[a-f0-9]{40}\Z")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
UNSAFE_PATH = re.compile(r"[\\:\x00-\x1f\x7f]")
MAX_TREE_BYTES = 8 * 1024 * 1024
MAX_DECLARATION_BYTES = 512_000
MAX_REF_PARTS = 8
NOTICES = {"license", "license.md", "license.txt", "copying", "notice", "notice.md", "notice.txt"}
TYPE = "skill_import"


def _safe_path(path):
    return not UNSAFE_PATH.search(path) and all(part not in {"", ".", ".."} for part in path.split("/"))


def parse_source(source: str) -> dict:
    try:
        words = shlex.split(source)
    except ValueError as exc:
        raise Error("SKILL_SOURCE_INVALID", "Enter a public GitHub URL or a supported skills command.", 422) from exc
    skill = None
    if words[:3] == ["npx", "skills", "add"] and len(words) in (4, 6):
        location = words[3]
        if len(words) == 6:
            if words[4] != "--skill" or len(words[5]) > 64 or not SLUG.fullmatch(words[5]):
                raise Error("SKILL_SOURCE_INVALID", "Enter a skill name after --skill.", 422)
            skill = words[5]
    elif len(words) == 1:
        location = words[0]
    else:
        raise Error("SKILL_SOURCE_INVALID", "Enter a public GitHub URL or a supported skills command.", 422)

    path = location.rstrip("/").split("/")
    if "://" in location:
        try:
            url = urlsplit(location)
            if url.scheme != "https" or url.netloc.lower() != "github.com":
                raise ValueError("Invalid GitHub origin")
            path = [unquote(part, errors="strict") for part in url.path.strip("/").split("/")]
        except ValueError as exc:
            raise Error("SKILL_SOURCE_INVALID", "Use a public HTTPS GitHub URL.", 422) from exc
    if len(path) >= 2:
        path[1] = path[1].removesuffix(".git")
    if len(path) < 2 or not all(REPOSITORY_PART.fullmatch(part) for part in path[:2]):
        raise Error("SKILL_SOURCE_INVALID", "Use a valid GitHub repository and skill path.", 422)

    parsed = {"repository": "/".join(path[:2]), "commit": None, "directory": None, "skill": skill}
    if len(path) == 2:
        return parsed
    kind = path[2]
    if (len(path) < 4 or kind not in {"tree", "blob"} or not _safe_path(path[3])
            or any("/" in part or not _safe_path(part) for part in path[4:])
            or (kind == "blob" and (len(path) < 5 or path[-1] != "SKILL.md"))):
        raise Error("SKILL_SOURCE_INVALID", "Paste a repository, skill folder, or SKILL.md link from GitHub.", 422)
    directory = path[4:-1] if kind == "blob" else path[4:]
    if kind == "blob":
        parsed["exact"] = True
    if SHA.fullmatch(path[3]):
        parsed.update(commit=path[3], directory="/".join(directory) or None)
    else:
        parsed["ref_path"] = [path[3], *directory]
    return parsed


def _fetch(client, url, limit, deadline):
    if monotonic() >= deadline:
        raise Error("SKILL_SOURCE_UNAVAILABLE", "The GitHub import timed out. Try again.", 503)
    try:
        with client.stream("GET", url) as response:
            if response.status_code == 404:
                raise Error("SKILL_SOURCE_NOT_FOUND", "Check that the GitHub repository, ref, and skill path are public.", 422)
            if response.status_code in (403, 429):
                raise Error("SKILL_SOURCE_UNAVAILABLE", "GitHub denied or rate-limited the request. Try again later.", 503)
            if response.status_code != 200:
                raise Error("SKILL_SOURCE_UNAVAILABLE", "GitHub could not provide the skill files. Try again.", 503)
            data = bytearray()
            for chunk in response.iter_bytes():
                if monotonic() >= deadline:
                    raise Error("SKILL_SOURCE_UNAVAILABLE", "The GitHub import timed out. Try again.", 503)
                if len(data) + len(chunk) > limit:
                    raise Error("SKILL_SOURCE_TOO_LARGE", "The GitHub response exceeded its download limit.", 422)
                data.extend(chunk)
            return bytes(data)
    except httpx.RequestError as exc:
        raise Error("SKILL_SOURCE_UNAVAILABLE", "GitHub could not be reached. Try again.", 503) from exc


def _resolve_commit(read, api, source):
    if source["commit"]:
        return source["commit"], source["directory"]
    parts = source.get("ref_path", [])
    # GitHub folder links can contain refs such as release/v2. Try longer refs
    # only if the shorter prefix does not resolve, within a bounded lookup budget.
    ref_lengths = range(1, min(len(parts), MAX_REF_PARTS) + 1) if parts else (0,)
    for end in ref_lengths:
        query = "?per_page=1"
        if end:
            query += "&sha=" + quote("/".join(parts[:end]), safe="")
        try:
            commit = json.loads(read(f"{api}/commits{query}", 256 * 1024))[0]["sha"]
        except Error as exc:
            if exc.code != "SKILL_SOURCE_NOT_FOUND" or not end:
                raise
            continue
        if not SHA.fullmatch(commit):
            raise ValueError("Invalid upstream commit")
        return commit, "/".join(parts[end:]) or None
    raise Error("SKILL_SOURCE_NOT_FOUND", "GitHub could not find that branch or tag. Check the link and try again.", 422)


def _read_blob(read, base, path, entry, limit):
    if entry["type"] != "blob" or entry["mode"] not in {"100644", "100755"} or not _safe_path(path):
        raise Error("SKILL_SOURCE_INVALID", "The selected skill contains an unsafe path or unsupported file type.", 422)
    size = entry["size"]
    if not isinstance(size, int) or not 0 <= size <= limit:
        raise Error("SKILL_SOURCE_TOO_LARGE", "The selected skill exceeds package limits.", 422)
    data = read(f"{base}/{quote(path)}", size)
    if len(data) != size or sha1(f"blob {size}\0".encode() + data).hexdigest() != entry["sha"]:
        raise Error("SKILL_SOURCE_INVALID", "A downloaded file did not match the pinned GitHub commit.", 422)
    return data


def _select_declarations(files, directory, exact):
    declaration = f"{directory}/SKILL.md" if directory else "SKILL.md"
    if exact or (directory is not None and declaration in files):
        return [declaration] if declaration in files else []
    prefix = f"{directory}/" if directory else ""
    return sorted(path for path in files if path.startswith(prefix) and PurePosixPath(path).name == "SKILL.md")


def _build_package(files, path, declarations, read_blob):
    parent = PurePosixPath(path).parent
    other_skills = {directory for other in declarations
                    if parent in (directory := PurePosixPath(other).parent).parents}
    members = {}
    for name, entry in files.items():
        upstream_path = PurePosixPath(name)
        if upstream_path.is_relative_to(parent) and not other_skills.intersection(upstream_path.parents):
            members[upstream_path.relative_to(parent).as_posix()] = name, entry
    existing = {name.casefold() for name in members}
    for name, entry in files.items():
        if name.casefold() in NOTICES and name.casefold() not in existing:
            members[name] = name, entry
    if any(entry["type"] != "blob" or entry["mode"] not in {"100644", "100755"} for _, entry in members.values()):
        raise Error("SKILL_SOURCE_INVALID", "The selected skill contains an unsupported file type.", 422)
    if (len(members) > MAX_SKILL_MEMBER_COUNT
            or sum(entry["size"] for _, entry in members.values()) > MAX_SKILL_ARCHIVE_BYTES):
        raise Error("SKILL_SOURCE_TOO_LARGE", "The selected skill exceeds package limits.", 422)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as package:
        for name, (upstream, entry) in sorted(members.items()):
            limit = MAX_DECLARATION_BYTES if name == "SKILL.md" else MAX_SKILL_ARCHIVE_BYTES
            data = read_blob(upstream, entry, limit)
            if data.startswith(b"version https://git-lfs.github.com/spec/v1\n"):
                raise Error(
                    "SKILL_SOURCE_LFS",
                    "This skill contains Git LFS files. Upload the skill folder or ZIP with the actual files included.",
                    422,
                )
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            info.external_attr = int(entry["mode"], 8) << 16
            package.writestr(info, data)
    return inspect_skill_zip(buffer.getvalue())


def load_source(source):
    repo = source["repository"]
    api = f"https://api.github.com/repos/{repo}"
    deadline = monotonic() + 55
    try:
        with spending.http_client(
            follow_redirects=False, trust_env=False, timeout=10,
            headers={"User-Agent": "Autonomous-Video-Studio", "X-GitHub-Api-Version": "2026-03-10"},
        ) as client:
            def read(url, limit):
                return _fetch(client, url, limit, deadline)

            commit, directory = _resolve_commit(read, api, source)
            tree = json.loads(read(f"{api}/git/trees/{commit}?recursive=1", MAX_TREE_BYTES))
            if tree["truncated"]:
                raise Error("SKILL_SOURCE_TOO_LARGE", "GitHub could not list this entire repository. Upload the skill folder instead.", 422)
            files = {}
            for entry in tree["tree"]:
                path = entry["path"]
                if entry["type"] != "tree":
                    if not _safe_path(path) or path in files:
                        raise ValueError("Invalid repository path")
                    files[path] = entry
            declarations = _select_declarations(files, directory, source.get("exact"))
            if len(declarations) > MAX_SKILL_MEMBER_COUNT:
                raise Error("SKILL_SOURCE_TOO_LARGE", "This search found too many skills. Paste a direct SKILL.md link.", 422)

            provenance = {"repository": f"https://github.com/{repo}", "commit": commit}
            raw_base = f"https://raw.githubusercontent.com/{repo}/{commit}"
            cached = {}

            def read_blob(path, entry, limit):
                if path in cached:
                    return cached[path]
                return _read_blob(read, raw_base, path, entry, limit)

            if source["skill"]:
                matches = []
                remaining = MAX_SKILL_ARCHIVE_BYTES
                for path in declarations:
                    entry = files[path]
                    size = entry.get("size", 0)
                    if entry["mode"] not in {"100644", "100755"} or not 0 < size <= MAX_DECLARATION_BYTES:
                        continue
                    remaining -= size
                    if remaining < 0:
                        raise Error("SKILL_SOURCE_TOO_LARGE", "This search is too large. Paste a direct SKILL.md link.", 422)
                    blob = read_blob(path, entry, MAX_DECLARATION_BYTES)
                    try:
                        slug = inspect_skill_markdown(blob)["frontmatter"]["name"]
                    except Error:
                        continue
                    if slug == source["skill"]:
                        matches.append(path)
                        cached[path] = blob
                declarations = matches
            if not declarations:
                raise Error("SKILL_SOURCE_SELECTION", "No matching SKILL.md was found. Check the link or skill name.", 422)
            if len(declarations) > 1:
                choices = [{"path": path, "source": f"{provenance['repository']}/blob/{commit}/{quote(path)}"}
                           for path in declarations]
                if any(len(choice["source"]) > 600 for choice in choices):
                    raise Error("SKILL_SOURCE_TOO_LARGE", "A skill path is too long to import. Upload its folder instead.", 422)
                return provenance | {"choices": choices}
            # Do not include a separate nested skill in the selected skill archive.
            nested = [path for path in files if PurePosixPath(path).name == "SKILL.md"]
            parsed = _build_package(files, declarations[0], nested, read_blob)
    except (ValueError, IndexError, KeyError, TypeError, zipfile.BadZipFile, RuntimeError) as exc:
        raise Error("SKILL_SOURCE_INVALID", "GitHub did not return a readable skill package.", 422) from exc
    parsed["frontmatter"] |= {"source_repository": provenance["repository"], "source_commit": commit}
    if not parsed["frontmatter"].get("license"):
        parsed["frontmatter"]["license"] = "Unspecified upstream license"
    return parsed


def enqueue_source(session, actor, body, key):
    spending.require_remote()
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
    return {"schema_version": "1.1", "id": row.id, "status": row.status, "result": row.result, "error": row.error}


def process_skill_source(conf):
    if spending.no_spend():
        return False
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
        if parsed is not None and "choices" in parsed:
            row.result = parsed
        elif parsed is not None:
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
