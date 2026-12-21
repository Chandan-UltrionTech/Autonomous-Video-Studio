"""Trusted acquisition worker: policy-mediated HTTP(S) fetches with SSRF defenses and safe archive handling.

Defenses:
* Scheme/port/host policy per request; redirects disabled in transport and revalidated hop by hop.
* DNS is resolved once by this worker; every resolved address must be public. The TCP connection is made to the
  validated address itself (no second resolution), and the connected peer is checked again, which closes the
  DNS-rebinding/TOCTOU gap. TLS still verifies the original hostname via SNI.
* Deadline, byte, redirect and decompressed-size limits. Content type is sniffed, not trusted.
* Archives are extracted only after path, link, count, size and ratio checks.
Fetched content is data. Nothing here executes it.
"""

from __future__ import annotations

import hashlib
import ipaddress
import re
import shlex
import socket
import ssl
import stat
import tarfile
import tempfile
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Callable, Iterable
from urllib.parse import urljoin, urlsplit

import httpcore
import httpx

from studio import spending

from ..contracts import Error, utcnow

Resolver = Callable[[str, int], list[str]]
_METADATA = {ipaddress.ip_address("169.254.169.254"), ipaddress.ip_address("fd00:ec2::254"),
             ipaddress.ip_address("100.100.100.200")}
_CGNAT = ipaddress.ip_network("100.64.0.0/10")


def address_allowed(text: str) -> bool:
    try:
        ip = ipaddress.ip_address(text.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if isinstance(ip, ipaddress.IPv6Address) and ip.sixtofour is not None:
        ip = ip.sixtofour
    return not (ip in _METADATA or ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast
                or ip.is_reserved or ip.is_unspecified or (isinstance(ip, ipaddress.IPv4Address) and ip in _CGNAT)
                or (isinstance(ip, ipaddress.IPv6Address) and (ip.is_site_local or ip.teredo is not None)))


def system_resolver(host: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise Error("ACQUISITION_BLOCKED", "The destination host did not resolve.", 422) from None
    return list(dict.fromkeys(info[4][0] for info in infos))


@dataclass(frozen=True)
class FetchPolicy:
    allowed_hosts: frozenset[str] = frozenset()  # exact hostnames or ".suffix" entries; empty = any public host
    allowed_schemes: frozenset[str] = frozenset({"https"})
    allowed_ports: frozenset[int] = frozenset({443})
    allowed_mime: frozenset[str] = frozenset()  # sniffed types; empty = any
    max_bytes: int = 64 * 1024**2
    max_redirects: int = 3
    deadline_seconds: float = 60.0
    connect_timeout: float = 10.0

    def host_permitted(self, host: str) -> bool:
        host = host.lower().rstrip(".")
        if not self.allowed_hosts:
            return True
        return any(host == h or (h.startswith(".") and host.endswith(h)) for h in self.allowed_hosts)


@dataclass
class FetchResult:
    url_chain: list[str]
    final_url: str
    status: int
    content_type_declared: str
    mime: str
    sha256: str
    size: int
    path: Path
    retrieved_at: str
    peer_ip: str | None
    headers: dict[str, str] = field(default_factory=dict)


class _PinnedBackend(httpcore.NetworkBackend):
    """Resolve once, validate every address, connect to the validated address, verify the connected peer."""

    def __init__(self, resolver: Resolver, record: dict):
        self._inner = httpcore.SyncBackend()
        self._resolver, self._record = resolver, record

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        addresses = self._resolver(host, port)
        if not addresses or not all(address_allowed(a) for a in addresses):
            raise Error("ACQUISITION_BLOCKED", "The destination resolves to a non-public address.", 422)
        last: Exception | None = None
        for address in addresses:
            try:
                stream = self._inner.connect_tcp(address, port, timeout=timeout, local_address=local_address,
                                                 socket_options=socket_options)
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                last = exc
                continue
            sock = stream.get_extra_info("socket")
            peer = sock.getpeername()[0] if sock is not None else address
            if not address_allowed(peer) or peer.split("%", 1)[0] != address.split("%", 1)[0]:
                stream.close()
                raise Error("ACQUISITION_BLOCKED", "The connected peer differs from the validated address.", 422)
            self._record["peer_ip"] = peer
            return stream
        raise last or httpcore.ConnectError("no address")

    def connect_unix_socket(self, *args, **kwargs):  # pragma: no cover - never permitted
        raise Error("ACQUISITION_BLOCKED", "Unix sockets are not permitted.", 422)

    def sleep(self, seconds):
        self._inner.sleep(seconds)


def _pinned_client(policy: FetchPolicy, resolver: Resolver, record: dict) -> httpx.Client:
    transport = httpx.HTTPTransport(retries=0)
    transport._pool = httpcore.ConnectionPool(ssl_context=ssl.create_default_context(), max_connections=4,
                                              network_backend=_PinnedBackend(resolver, record))
    return spending.http_client(transport=transport, follow_redirects=False, trust_env=False,
                        timeout=httpx.Timeout(policy.deadline_seconds, connect=policy.connect_timeout),
                        headers={"user-agent": "AVS-acquisition/1.0", "accept-encoding": "gzip, deflate"})


def sniff_mime(head: bytes) -> str:
    table = [(b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF8", "image/gif"),
             (b"%PDF", "application/pdf"), (b"PK\x03\x04", "application/zip"), (b"\x1f\x8b", "application/gzip"),
             (b"glTF", "model/gltf-binary"), (b"OggS", "audio/ogg"), (b"fLaC", "audio/flac"), (b"ID3", "audio/mpeg"),
             (b"\x1a\x45\xdf\xa3", "video/webm"), (b"wOF2", "font/woff2")]
    for magic, mime in table:
        if head.startswith(magic):
            return mime
    if head[:4] == b"RIFF":
        return {b"WAVE": "audio/wav", b"WEBP": "image/webp", b"AVI ": "video/x-msvideo"}.get(head[8:12], "application/octet-stream")
    if head[4:8] == b"ftyp":
        return "video/mp4"
    stripped = head.lstrip()
    if stripped.startswith(b"<svg") or (stripped.startswith(b"<?xml") and b"<svg" in head):
        return "image/svg+xml"
    if stripped[:1] in {b"{", b"["}:
        return "application/json"
    if stripped[:15].lower().startswith((b"<!doctype html", b"<html")):
        return "text/html"
    try:
        head.decode("utf-8")
        return "text/plain"
    except UnicodeDecodeError:
        return "application/octet-stream"


def _check_url(url: str, policy: FetchPolicy) -> tuple[str, int]:
    parts = urlsplit(url)
    if parts.scheme not in policy.allowed_schemes or not parts.hostname or parts.username or parts.password:
        raise Error("ACQUISITION_BLOCKED", "The URL scheme, credentials or host are not permitted.", 422)
    port = parts.port or (443 if parts.scheme == "https" else 80)
    if port not in policy.allowed_ports or not policy.host_permitted(parts.hostname):
        raise Error("ACQUISITION_BLOCKED", "The destination host or port is outside the acquisition policy.", 422)
    if re.fullmatch(r"[0-9.]+|\[?[0-9a-fA-F:]+\]?", parts.hostname) and not address_allowed(parts.hostname.strip("[]")):
        raise Error("ACQUISITION_BLOCKED", "The destination is a non-public address literal.", 422)
    return parts.hostname, port


def fetch(url: str, policy: FetchPolicy, *, resolver: Resolver = system_resolver, spool_dir: Path | None = None,
          transport_factory: Callable[[FetchPolicy, Resolver, dict], httpx.Client] | None = None) -> FetchResult:
    """Fetch ``url`` under ``policy`` and spool the body to a private temporary file."""
    deadline = time.monotonic() + policy.deadline_seconds
    chain = [url]
    record: dict = {}
    factory = transport_factory or _pinned_client
    with factory(policy, resolver, record) as client:
        current = url
        for hop in range(policy.max_redirects + 1):
            _check_url(current, policy)
            with client.stream("GET", current) as response:
                if response.status_code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("location")
                    if not location or hop == policy.max_redirects:
                        raise Error("ACQUISITION_BLOCKED", "Too many or invalid redirects.", 422)
                    current = urljoin(current, location)
                    chain.append(current)
                    continue
                if response.status_code != 200:
                    raise Error("ACQUISITION_FAILED", f"The source returned HTTP {response.status_code}.", 502,
                                response.status_code >= 500 or response.status_code == 429)
                declared = int(response.headers.get("content-length", "0") or 0)
                if declared > policy.max_bytes:
                    raise Error("ARTIFACT_TOO_LARGE", "The source exceeds the acquisition size limit.", 413)
                handle = tempfile.NamedTemporaryFile(dir=spool_dir, delete=False, prefix="acq-")
                path, sha, size, head = Path(handle.name), hashlib.sha256(), 0, b""
                try:
                    with handle:
                        for chunk in response.iter_bytes(65536):  # decoded bytes: bounds decompression bombs
                            size += len(chunk)
                            if size > policy.max_bytes:
                                raise Error("ARTIFACT_TOO_LARGE", "The decoded source exceeds the size limit.", 413)
                            if time.monotonic() > deadline:
                                raise Error("ACQUISITION_FAILED", "The acquisition deadline elapsed.", 504, True)
                            if len(head) < 64:
                                head += chunk[: 64 - len(head)]
                            sha.update(chunk)
                            handle.write(chunk)
                    mime = sniff_mime(head)
                    if policy.allowed_mime and mime not in policy.allowed_mime:
                        raise Error("ACQUISITION_BLOCKED", f"Sniffed content type {mime} is not permitted.", 422)
                except BaseException:
                    path.unlink(missing_ok=True)
                    raise
                safe_headers = {k: v for k, v in response.headers.items()
                                if k.lower() in {"content-type", "etag", "last-modified", "content-length"}}
                return FetchResult(chain, current, 200, response.headers.get("content-type", ""), mime,
                                   sha.hexdigest(), size, path, utcnow().isoformat(), record.get("peer_ip"), safe_headers)
    raise Error("ACQUISITION_BLOCKED", "Too many redirects.", 422)


# ---------------------------------------------------------------------------------------------------------------------
# Archive safety
# ---------------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ArchiveLimits:
    max_entries: int = 2000
    max_total_bytes: int = 256 * 1024**2
    max_entry_bytes: int = 128 * 1024**2
    max_ratio: int = 100


def _safe_member(name: str) -> str:
    if (not name or "\\" in name or "\x00" in name or name.startswith("/") or re.match(r"^[A-Za-z]:", name)
            or any(part in {"..", ""} for part in name.rstrip("/").split("/")) or len(name) > 400):
        raise Error("ARCHIVE_UNSAFE", "Archive contains an unsafe path.", 422)
    return name


def safe_extract_zip(path: Path, dest: Path, limits: ArchiveLimits = ArchiveLimits(), *,
                     subdir: str | None = None) -> list[str]:
    dest = dest.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    extracted: list[str] = []
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        if len(infos) > limits.max_entries:
            raise Error("ARCHIVE_UNSAFE", "Archive has too many entries.", 422)
        total, seen = 0, set()
        for info in infos:
            name = _safe_member(info.filename)
            mode = (info.external_attr >> 16) & 0xFFFF
            if stat.S_ISLNK(mode) or info.flag_bits & 0x1:
                raise Error("ARCHIVE_UNSAFE", "Archive contains links or encrypted entries.", 422)
            if info.file_size > limits.max_entry_bytes or (
                    info.compress_size and info.file_size / max(info.compress_size, 1) > limits.max_ratio):
                raise Error("ARCHIVE_UNSAFE", "Archive entry exceeds size or compression limits.", 422)
            total += info.file_size
            if total > limits.max_total_bytes:
                raise Error("ARCHIVE_UNSAFE", "Archive expands beyond its limit.", 422)
            if name.lower() in seen:
                raise Error("ARCHIVE_UNSAFE", "Archive contains duplicate paths.", 422)
            seen.add(name.lower())
        for info in infos:
            name = info.filename
            if subdir is not None:
                if not name.startswith(subdir.rstrip("/") + "/"):
                    continue
                name = name[len(subdir.rstrip("/")) + 1:]
                if not name:
                    continue
            if info.is_dir():
                continue
            target = (dest / name).resolve()
            if not target.is_relative_to(dest):
                raise Error("ARCHIVE_UNSAFE", "Archive path escaped its destination.", 422)
            target.parent.mkdir(parents=True, exist_ok=True)
            written = 0
            with archive.open(info) as source, target.open("xb") as out:
                while block := source.read(65536):
                    written += len(block)
                    if written > info.file_size or written > limits.max_entry_bytes:
                        raise Error("ARCHIVE_UNSAFE", "Archive entry inflated beyond its declared size.", 422)
                    out.write(block)
            extracted.append(name)
    return extracted


def safe_extract_tar(path: Path, dest: Path, limits: ArchiveLimits = ArchiveLimits()) -> list[str]:
    dest = dest.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    names, total = [], 0
    with tarfile.open(path, "r:*") as archive:
        members = archive.getmembers()
        if len(members) > limits.max_entries:
            raise Error("ARCHIVE_UNSAFE", "Archive has too many entries.", 422)
        for member in members:
            _safe_member(member.name)
            if not (member.isfile() or member.isdir()):
                raise Error("ARCHIVE_UNSAFE", "Archive contains links or special files.", 422)
            total += member.size
            if member.size > limits.max_entry_bytes or total > limits.max_total_bytes:
                raise Error("ARCHIVE_UNSAFE", "Archive exceeds its size limit.", 422)
        archive.extractall(dest, members=[m for m in members if m.isfile() or m.isdir()], filter="data")
        names = [m.name for m in members if m.isfile()]
    return names


# ---------------------------------------------------------------------------------------------------------------------
# Skills CLI selectors: parse, never execute.
# ---------------------------------------------------------------------------------------------------------------------

_PART = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}\Z")
_REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9_./-]{0,199}\Z")
_SKILL = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")


@dataclass(frozen=True)
class SkillSelector:
    owner: str
    repo: str
    ref: str | None
    path: str | None
    skills: tuple[str, ...]

    @property
    def source(self) -> str:
        base = f"{self.owner}/{self.repo}"
        return base + (f"@{self.ref}" if self.ref else "")


def parse_skill_selector(text: str) -> SkillSelector:
    """Accept ``npx skills add owner/repo[@ref] [--skill name]...``, ``skills add ...``, ``owner/repo`` or a GitHub
    tree URL. Rejects anything else, including shell metacharacters. The string is data; it is never executed."""
    if not isinstance(text, str) or len(text) > 600 or any(c in text for c in ";|&`$<>(){}\n\r\\"):
        raise Error("SKILL_SOURCE_INVALID", "Enter a skills selector without shell syntax.", 422)
    try:
        tokens = shlex.split(text, posix=True)
    except ValueError:
        raise Error("SKILL_SOURCE_INVALID", "The skills selector could not be parsed.", 422) from None
    if tokens[:3] == ["npx", "skills", "add"]:
        tokens = tokens[3:]
    elif tokens[:2] == ["skills", "add"]:
        tokens = tokens[2:]
    if tokens and tokens[0] in {"-y", "--yes"}:
        tokens = tokens[1:]
    if not tokens:
        raise Error("SKILL_SOURCE_INVALID", "Name a repository to import.", 422)
    source, rest = tokens[0], tokens[1:]
    skills: list[str] = []
    allowed_flags = {"--skill", "-s"}
    while rest:
        flag = rest.pop(0)
        if flag in {"-y", "--yes", "-g", "--global"}:
            continue
        if flag not in allowed_flags or not rest:
            raise Error("SKILL_SOURCE_INVALID", f"Unsupported skills option: {flag[:40]}", 422)
        name = rest.pop(0)
        if not _SKILL.fullmatch(name):
            raise Error("SKILL_SOURCE_INVALID", "Skill names use lowercase letters, numbers and hyphens.", 422)
        skills.append(name)
    path = None
    ref = None
    match = re.fullmatch(r"https://github\.com/([^/]+)/([^/]+?)(?:\.git)?(?:/tree/([^/]+)(?:/(.+))?)?/?", source)
    if match:
        owner, repo, ref, path = match.groups()
    else:
        if "@" in source:
            source, ref = source.split("@", 1)
        parts = source.split("/")
        if len(parts) < 2:
            raise Error("SKILL_SOURCE_INVALID", "Use owner/repo or a GitHub URL.", 422)
        owner, repo, path = parts[0], parts[1], "/".join(parts[2:]) or None
    if not (_PART.fullmatch(owner or "") and _PART.fullmatch(repo or "")) or (ref and not _REF.fullmatch(ref)):
        raise Error("SKILL_SOURCE_INVALID", "The repository or reference is invalid.", 422)
    if path is not None and any(p in {"", ".", ".."} for p in PurePosixPath(path).parts):
        raise Error("SKILL_SOURCE_INVALID", "The skill path is invalid.", 422)
    return SkillSelector(owner, repo, ref, path, tuple(skills))


GITHUB_POLICY = FetchPolicy(allowed_hosts=frozenset({"codeload.github.com", "api.github.com"}),
                            allowed_mime=frozenset({"application/zip", "application/json", "text/plain"}),
                            max_bytes=64 * 1024**2, max_redirects=2)


def fetch_github_commit_archive(owner: str, repo: str, commit: str, *, resolver: Resolver = system_resolver,
                                spool_dir: Path | None = None, transport_factory=None) -> FetchResult:
    if not re.fullmatch(r"[a-f0-9]{40}", commit) or not (_PART.fullmatch(owner) and _PART.fullmatch(repo)):
        raise Error("SKILL_SOURCE_INVALID", "A full 40-character commit SHA is required.", 422)
    result = fetch(f"https://codeload.github.com/{owner}/{repo}/zip/{commit}", GITHUB_POLICY, resolver=resolver,
                   spool_dir=spool_dir, transport_factory=transport_factory)
    if result.mime != "application/zip":
        result.path.unlink(missing_ok=True)
        raise Error("SKILL_SOURCE_INVALID", "The repository archive is not a ZIP file.", 422)
    return result


def zip_root(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        roots = {info.filename.split("/", 1)[0] for info in archive.infolist()}
    if len(roots) != 1:
        raise Error("ARCHIVE_UNSAFE", "Repository archive has no single root.", 422)
    return roots.pop()


def iter_files(root: Path) -> Iterable[tuple[str, Path]]:
    for file in sorted(root.rglob("*")):
        if file.is_symlink():
            raise Error("ARCHIVE_UNSAFE", "Symlinks are not permitted.", 422)
        if file.is_file():
            yield file.relative_to(root).as_posix(), file
