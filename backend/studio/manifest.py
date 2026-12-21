"""Validation and safe extraction for v2.0.0 cloud-authored video project manifests."""

from __future__ import annotations

import hashlib
import io
import json
import stat
import zipfile
from pathlib import Path, PurePosixPath

from jsonschema import Draft202012Validator, FormatChecker, ValidationError

from .contracts import Error, read_contract_schema

SUPPORTED_ENGINES = {"web_canvas", "python_frame", "remotion", "manim"}
EXECUTABLE_SOURCE_SUFFIXES = {".js", ".mjs", ".ts", ".tsx", ".jsx", ".html", ".css", ".py"}
FORBIDDEN_SUFFIXES = {
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".msi",
    ".bat",
    ".cmd",
    ".ps1",
    ".vbs",
    ".com",
    ".scr",
    ".pif",
}
MAX_ARCHIVE_ENTRIES = 2000
MAX_ARCHIVE_DEPTH = 12
MAX_UNCOMPRESSED_BYTES = 128 * 1024 * 1024
MAX_COMPRESSION_RATIO = 50


def manifest_schema() -> dict:
    return read_contract_schema("VIDEO_PROJECT_MANIFEST.schema.json")


def _safe_member_path(name: str) -> str:
    if not name or "\\" in name or name.startswith("/") or "\x00" in name:
        raise Error("SOURCE_UNVERIFIED", f"Unsafe archive entry path: {name!r}", 422)
    if len(name) >= 2 and name[1] == ":" and name[0].isalpha():
        raise Error("SOURCE_UNVERIFIED", f"Drive-qualified archive entry path rejected: {name!r}", 422)
    parts = PurePosixPath(name).parts
    if not parts or any(part in {"", ".", ".."} for part in parts) or len(parts) > MAX_ARCHIVE_DEPTH:
        raise Error("SOURCE_UNVERIFIED", f"Invalid or excessively nested archive path: {name!r}", 422)
    return "/".join(parts)


def inspect_archive(archive_bytes: bytes) -> dict[str, bytes]:
    """Read and security-scan every entry of a project ZIP without touching the host filesystem."""
    if not archive_bytes:
        raise Error("ARTIFACT_MISSING", "The generated project archive is empty.", 422)
    try:
        zf = zipfile.ZipFile(io.BytesIO(archive_bytes), "r")
    except zipfile.BadZipFile as exc:
        raise Error("SOURCE_UNVERIFIED", "The generated project.zip is not a valid ZIP archive.", 422) from exc

    entries: dict[str, bytes] = {}
    total_uncompressed = 0
    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_ARCHIVE_ENTRIES:
            raise Error("SOURCE_UNVERIFIED", "The project archive exceeds the maximum file count.", 422)
        for info in infos:
            if info.is_dir():
                if info.filename:
                    _safe_member_path(info.filename.rstrip("/"))
                continue
            unix_mode = (info.external_attr >> 16) & 0o170000
            if unix_mode and unix_mode != stat.S_IFREG:
                raise Error("SOURCE_UNVERIFIED", f"Archive contains non-regular file or symlink: {info.filename}", 422)
            clean_path = _safe_member_path(info.filename)
            suffix = PurePosixPath(clean_path).suffix.lower()
            if suffix in FORBIDDEN_SUFFIXES:
                raise Error("SOURCE_UNVERIFIED", f"Forbidden executable file type in archive: {clean_path}", 422)
            if info.file_size > MAX_UNCOMPRESSED_BYTES:
                raise Error("SOURCE_UNVERIFIED", f"Archive entry {clean_path} exceeds maximum size.", 422)
            if info.compress_size > 0 and info.file_size / info.compress_size > MAX_COMPRESSION_RATIO and info.file_size > 1_048_576:
                raise Error("SOURCE_UNVERIFIED", f"Suspicious compression ratio (zip-bomb guard) on {clean_path}.", 422)
            total_uncompressed += info.file_size
            if total_uncompressed > MAX_UNCOMPRESSED_BYTES:
                raise Error("SOURCE_UNVERIFIED", "Total uncompressed project archive exceeds 128 MiB limit.", 422)
            data = zf.read(info)
            if len(data) != info.file_size:
                raise Error("SOURCE_UNVERIFIED", f"Archive entry {clean_path} size mismatch.", 422)
            if clean_path in entries:
                raise Error("SOURCE_UNVERIFIED", f"Duplicate archive entry: {clean_path}", 422)
            entries[clean_path] = data
    return entries


def _strip_single_root(entries: dict[str, bytes], manifest: dict) -> tuple[dict[str, bytes], str]:
    """Allow either archive-root paths (`src/...`) or a single top-level project folder (`video-project/src/...`)."""
    first_source = manifest["generated_source_files"][0]["path"]
    if first_source in entries:
        return entries, ""
    prefixes = {path.split("/", 1)[0] for path in entries if "/" in path}
    if len(prefixes) == 1:
        root = next(iter(prefixes))
        candidate = f"{root}/{first_source}"
        if candidate in entries:
            stripped = {}
            for path, content in entries.items():
                rel = path[len(root) + 1 :] if path.startswith(root + "/") else path
                stripped[rel] = content
            return stripped, root
    return entries, ""


def validate_project_bundle(
    manifest_raw: bytes | dict,
    archive_bytes: bytes,
    *,
    expected_job_id: str | None = None,
    expected_attempt_id: str | None = None,
    expected_spec_sha256: str | None = None,
    expected_brief_sha256: str | None = None,
    expected_provider_id: str | None = None,
) -> tuple[dict, dict[str, bytes]]:
    """Validate production-manifest.json (v2.0.0) and cross-check every generated source file in project.zip."""
    try:
        manifest = json.loads(manifest_raw) if isinstance(manifest_raw, (bytes, bytearray, str)) else manifest_raw
    except (ValueError, UnicodeError) as exc:
        raise Error("SOURCE_UNVERIFIED", "production-manifest.json is not valid JSON.", 422) from exc
    if not isinstance(manifest, dict):
        raise Error("SOURCE_UNVERIFIED", "production-manifest.json must be a JSON object.", 422)

    try:
        Draft202012Validator(manifest_schema(), format_checker=FormatChecker()).validate(manifest)
    except ValidationError as exc:
        raise Error(
            "SOURCE_UNVERIFIED",
            f"production-manifest.json failed v2.0.0 schema validation: {exc.message}",
            422,
        ) from exc

    if expected_job_id and manifest["job_id"] != expected_job_id:
        raise Error("SOURCE_UNVERIFIED", "Manifest job_id does not match the active job.", 422)
    if expected_attempt_id and manifest["attempt_id"] != expected_attempt_id:
        raise Error("SOURCE_UNVERIFIED", "Manifest attempt_id does not match the active attempt.", 422)
    if expected_spec_sha256 and manifest["video_spec_sha256"] != expected_spec_sha256:
        raise Error("SOURCE_UNVERIFIED", "Manifest video_spec_sha256 does not match the immutable VideoSpec.", 422)
    if expected_brief_sha256 and manifest["director_brief_sha256"] != expected_brief_sha256:
        raise Error("SOURCE_UNVERIFIED", "Manifest director_brief_sha256 does not match director_brief.md.", 422)
    if expected_provider_id and manifest["provider_id"] != expected_provider_id:
        raise Error("SOURCE_UNVERIFIED", "Manifest provider_id does not match the selected provider.", 422)

    engine = manifest["runtime"]["engine"]
    if engine not in SUPPORTED_ENGINES:
        raise Error("UNSUPPORTED_CAPABILITY", f"Unsupported project runtime engine: {engine}", 422)

    archive_sha = hashlib.sha256(archive_bytes).hexdigest()
    if manifest["source_artifact_sha256"] != archive_sha:
        raise Error(
            "SOURCE_UNVERIFIED",
            "Manifest source_artifact_sha256 does not match project.zip bytes.",
            422,
        )

    entries = inspect_archive(archive_bytes)
    entries, _ = _strip_single_root(entries, manifest)

    executable_count = 0
    for item in manifest["generated_source_files"]:
        rel_path = _safe_member_path(item["path"])
        if rel_path not in entries:
            raise Error("SOURCE_UNVERIFIED", f"Manifested generated source file missing from project.zip: {rel_path}", 422)
        content = entries[rel_path]
        if not content.strip():
            raise Error("SOURCE_UNVERIFIED", f"Generated source file is empty: {rel_path}", 422)
        actual_sha = hashlib.sha256(content).hexdigest()
        if actual_sha != item["sha256"]:
            raise Error("SOURCE_UNVERIFIED", f"Generated source file hash mismatch for {rel_path}.", 422)
        if PurePosixPath(rel_path).suffix.lower() in EXECUTABLE_SOURCE_SUFFIXES:
            executable_count += 1

    if executable_count == 0:
        raise Error(
            "SOURCE_UNVERIFIED",
            "Stage 2 must author executable video source files (.js/.ts/.tsx/.html/.py), not JSON metadata alone.",
            422,
        )

    for asset in manifest["assets"]:
        rel_path = _safe_member_path(asset["path"])
        if rel_path in entries:
            actual_sha = hashlib.sha256(entries[rel_path]).hexdigest()
            if actual_sha != asset["sha256"]:
                raise Error("SOURCE_UNVERIFIED", f"Asset hash mismatch for {rel_path}.", 422)

    return manifest, entries


def extract_entries(entries: dict[str, bytes], destination: Path) -> Path:
    """Write pre-validated archive entries into an isolated destination directory."""
    root = destination.resolve()
    root.mkdir(parents=True, exist_ok=True)
    for rel_path, content in entries.items():
        clean = _safe_member_path(rel_path)
        target = (root / clean).resolve()
        if not target.is_relative_to(root):
            raise Error("SOURCE_UNVERIFIED", f"Path escapes sandbox directory: {rel_path}", 422)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    return root


TEXT_SOURCE_SUFFIXES = {".html", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".css", ".py", ".json", ".md", ".sh", ".txt"}


def prior_text_sources(entries: dict[str, bytes], *, max_total_bytes: int = 350_000) -> dict[str, str]:
    """Select bounded text files from a previously validated project."""
    sources: dict[str, str] = {}
    used = 0
    for rel_path, raw in sorted(entries.items()):
        suffix = Path(rel_path).suffix.lower()
        if suffix not in TEXT_SOURCE_SUFFIXES or rel_path.startswith("assets/"):
            continue
        if len(raw) > 80_000 or used + len(raw) > max_total_bytes:
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
        sources[rel_path] = text
        used += len(raw)
    return sources


def read_prior_text_sources(zip_path: Path) -> dict[str, str]:
    if not zip_path.is_file():
        return {}
    try:
        return prior_text_sources(inspect_archive(zip_path.read_bytes()))
    except Error:
        return {}
