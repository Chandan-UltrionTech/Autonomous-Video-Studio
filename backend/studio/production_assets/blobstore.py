"""Content-addressed immutable blob storage with local and S3-compatible backends.

Lifecycle: ``stage`` streams bytes into a private staging location while hashing them, ``promote`` moves verified
bytes to an immutable final key without overwrite, ``open_verified`` re-hashes while reading, and
``delete_unreferenced`` removes a final object only when the caller (GC) holds a lease and has rechecked references.
PostgreSQL metadata and object storage are not atomic together, so callers persist blob rows in explicit
staged/verified/committed states and the reconciler repairs orphans.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import shutil
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO, Iterator, Protocol
from urllib.parse import quote, urlsplit
from uuid import uuid4

import httpx

from studio import spending

from ..contracts import Error

CHUNK = 1024 * 1024
SHA = re.compile(r"[a-f0-9]{64}\Z")
KEY = re.compile(r"[a-z0-9][a-z0-9/_.-]{0,400}\Z")
VARIANT = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}\Z")


@dataclass(frozen=True)
class StagedBlob:
    backend: str
    staging_key: str
    sha256: str
    size: int
    local_path: Path | None = None


@dataclass(frozen=True)
class BlobRef:
    backend: str
    object_key: str
    sha256: str
    size: int


def final_key(workspace_id: str, sha256: str, variant: str = "original") -> str:
    if not SHA.fullmatch(sha256) or not VARIANT.fullmatch(variant) or not re.fullmatch(r"[a-f0-9-]{36}", workspace_id):
        raise Error("ARTIFACT_INVALID", "Blob key components failed validation.", 422)
    return f"ws/{workspace_id}/{sha256[:2]}/{sha256}-{variant}"


def _check_key(key: str) -> str:
    if not KEY.fullmatch(key) or ".." in key.split("/") or "//" in key:
        raise Error("ARTIFACT_INVALID", "Object key failed validation.", 422)
    return key


class BlobStore(Protocol):
    backend: str

    def stage(self, stream: BinaryIO, *, expected_size: int | None, expected_sha256: str | None,
              max_bytes: int) -> StagedBlob: ...

    def promote(self, staged: StagedBlob, key: str) -> BlobRef: ...

    def discard(self, staged: StagedBlob) -> None: ...

    def open_verified(self, ref: BlobRef) -> Iterator[BinaryIO]: ...

    def exists(self, key: str) -> bool: ...

    def delete_unreferenced(self, ref: BlobRef) -> None: ...

    def list_staging(self, older_than_seconds: int) -> list[str]: ...


def _copy_hashing(stream: BinaryIO, out: BinaryIO, max_bytes: int) -> tuple[str, int]:
    digest, size = hashlib.sha256(), 0
    while block := stream.read(CHUNK):
        size += len(block)
        if size > max_bytes:
            raise Error("ARTIFACT_TOO_LARGE", "The asset exceeds its configured size limit.", 413)
        digest.update(block)
        out.write(block)
    return digest.hexdigest(), size


def _verify(sha: str, size: int, expected_sha256: str | None, expected_size: int | None) -> None:
    if (expected_sha256 is not None and sha != expected_sha256) or (expected_size is not None and size != expected_size):
        raise Error("ARTIFACT_INVALID", "Uploaded bytes failed digest or size verification.", 409)


def _require_content_key(staged: StagedBlob, key: str, store) -> None:
    if f"/{staged.sha256}-" not in f"/{key.rsplit('/', 1)[-1]}" and not key.endswith(staged.sha256):
        store.discard(staged)
        raise Error("ARTIFACT_IMMUTABLE", "Immutable keys must embed the content digest of their bytes.", 409)


class _VerifyingReader:
    """Yields bytes while hashing; raises at EOF if the stored object no longer matches its digest."""

    def __init__(self, raw: BinaryIO, ref: BlobRef):
        self._raw, self._ref, self._sha, self._size, self._done = raw, ref, hashlib.sha256(), 0, False

    def read(self, n: int = -1) -> bytes:
        data = self._raw.read(n)
        if data:
            self._sha.update(data)
            self._size += len(data)
            if self._size > self._ref.size:
                raise Error("ARTIFACT_INVALID", "Stored blob grew after verification.", 409)
        elif not self._done:
            self._done = True
            if self._size != self._ref.size or self._sha.hexdigest() != self._ref.sha256:
                raise Error("ARTIFACT_INVALID", "Stored blob failed integrity verification.", 409)
        return data


class LocalBlobStore:
    """Development backend. Staging and final directories share one filesystem for atomic promotion."""

    backend = "local"

    def __init__(self, root: Path):
        self.root = root.resolve()
        (self.root / "staging").mkdir(parents=True, exist_ok=True)
        (self.root / "final").mkdir(parents=True, exist_ok=True)

    def _final(self, key: str) -> Path:
        path = (self.root / "final" / _check_key(key)).resolve()
        if not path.is_relative_to(self.root / "final"):
            raise Error("ARTIFACT_INVALID", "Blob path escaped storage.", 500)
        return path

    def stage(self, stream, *, expected_size=None, expected_sha256=None, max_bytes=512 * 1024**2):
        name = f"{uuid4().hex}.part"
        path = self.root / "staging" / name
        try:
            with path.open("xb") as out:
                sha, size = _copy_hashing(stream, out, max_bytes)
                out.flush()
                os.fsync(out.fileno())
            _verify(sha, size, expected_sha256, expected_size)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return StagedBlob(self.backend, name, sha, size, path)

    def promote(self, staged: StagedBlob, key: str) -> BlobRef:
        _require_content_key(staged, key, self)
        target = self._final(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            # Idempotent promotion of identical content; never overwrite different bytes.
            with target.open("rb") as existing:
                digest = hashlib.file_digest(existing, "sha256").hexdigest()
            self.discard(staged)
            if digest != staged.sha256:
                raise Error("ARTIFACT_IMMUTABLE", "A different blob already occupies this immutable key.", 409)
            return BlobRef(self.backend, key, staged.sha256, staged.size)
        try:
            os.link(staged.local_path, target)  # fails if target appeared concurrently
        except FileExistsError:
            return self.promote(staged, key)
        except OSError:
            shutil.copyfile(staged.local_path, target)
        self.discard(staged)
        try:
            os.chmod(target, 0o444)
        except OSError:
            pass
        return BlobRef(self.backend, key, staged.sha256, staged.size)

    def discard(self, staged: StagedBlob) -> None:
        if staged.local_path is not None:
            staged.local_path.unlink(missing_ok=True)

    @contextmanager
    def open_verified(self, ref: BlobRef):
        path = self._final(ref.object_key)
        try:
            raw = path.open("rb")
        except FileNotFoundError:
            raise Error("ARTIFACT_MISSING", "The stored blob is missing.", 409) from None
        with raw:
            yield _VerifyingReader(raw, ref)

    def exists(self, key: str) -> bool:
        return self._final(key).is_file()

    def delete_unreferenced(self, ref: BlobRef) -> None:
        path = self._final(ref.object_key)
        if path.exists():
            os.chmod(path, 0o644)
            path.unlink()

    def list_staging(self, older_than_seconds: int) -> list[str]:
        cutoff = time.time() - older_than_seconds
        return [p.name for p in (self.root / "staging").glob("*.part") if p.stat().st_mtime < cutoff]

    def remove_staging(self, name: str) -> None:
        if re.fullmatch(r"[a-f0-9]{32}\.part", name):
            (self.root / "staging" / name).unlink(missing_ok=True)


# ---------------------------------------------------------------------------------------------------------------------
# S3-compatible backend (AWS Signature Version 4, path-style). No public ACLs, no credentials leave this process.
# ---------------------------------------------------------------------------------------------------------------------


def _hmac(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


class S3BlobStore:
    backend = "s3"
    PART = 16 * 1024**2

    def __init__(self, endpoint: str, bucket: str, access_key: str, secret_key: str, region: str = "us-east-1",
                 *, transport: httpx.BaseTransport | None = None, spool_dir: Path | None = None):
        parts = urlsplit(endpoint)
        if parts.scheme not in {"https", "http"} or not parts.hostname or parts.path not in {"", "/"}:
            raise Error("STORAGE_MISCONFIGURED", "Configure an S3 endpoint origin.", 503)
        if parts.scheme == "http" and parts.hostname not in {"127.0.0.1", "localhost"}:
            raise Error("STORAGE_MISCONFIGURED", "Plain HTTP object storage is allowed only on loopback.", 503)
        if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket):
            raise Error("STORAGE_MISCONFIGURED", "Invalid bucket name.", 503)
        self.origin = f"{parts.scheme}://{parts.netloc}"
        self.host = parts.netloc
        self.bucket, self.region = bucket, region
        self._access, self._secret = access_key, secret_key
        self.spool_dir = spool_dir
        self.http = spending.http_client(base_url=self.origin, timeout=httpx.Timeout(120, connect=10), follow_redirects=False,
                                 trust_env=False, transport=transport)

    # -- signing ---------------------------------------------------------------------------------------------------
    def _sign(self, method: str, key: str, *, query: dict[str, str] | None = None, headers: dict[str, str] | None = None,
              payload_sha: str = "UNSIGNED-PAYLOAD") -> tuple[str, dict[str, str]]:
        stamp = datetime.now(timezone.utc)
        amz_date, day = stamp.strftime("%Y%m%dT%H%M%SZ"), stamp.strftime("%Y%m%d")
        path = "/" + self.bucket + ("/" + quote(key, safe="/-_.~") if key else "")
        query = dict(sorted((query or {}).items()))
        canonical_query = "&".join(f"{quote(k, safe='-_.~')}={quote(v, safe='-_.~')}" for k, v in query.items())
        hdrs = {k.lower(): v.strip() for k, v in (headers or {}).items()}
        hdrs |= {"host": self.host, "x-amz-content-sha256": payload_sha, "x-amz-date": amz_date}
        signed = ";".join(sorted(hdrs))
        canonical = "\n".join([method, path, canonical_query,
                               "".join(f"{k}:{hdrs[k]}\n" for k in sorted(hdrs)), signed, payload_sha])
        scope = f"{day}/{self.region}/s3/aws4_request"
        to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope, hashlib.sha256(canonical.encode()).hexdigest()])
        k = _hmac(_hmac(_hmac(_hmac(("AWS4" + self._secret).encode(), day), self.region), "s3"), "aws4_request")
        signature = hmac.new(k, to_sign.encode(), hashlib.sha256).hexdigest()
        hdrs["authorization"] = (f"AWS4-HMAC-SHA256 Credential={self._access}/{scope}, SignedHeaders={signed}, "
                                 f"Signature={signature}")
        hdrs.pop("host")
        url = path + (f"?{canonical_query}" if canonical_query else "")
        return url, hdrs

    def _call(self, method, key, *, query=None, headers=None, content=None, payload_sha="UNSIGNED-PAYLOAD",
              ok=(200,), stream=False):
        url, hdrs = self._sign(method, key, query=query, headers=headers, payload_sha=payload_sha)
        try:
            if stream:
                return self.http.send(self.http.build_request(method, url, headers=hdrs), stream=True)
            response = self.http.request(method, url, headers=hdrs, content=content)
        except httpx.RequestError:
            raise Error("STORAGE_UNAVAILABLE", "Object storage did not respond.", 503, True) from None
        if response.status_code not in ok:
            code = "ARTIFACT_IMMUTABLE" if response.status_code == 412 else (
                "ARTIFACT_MISSING" if response.status_code == 404 else "STORAGE_UNAVAILABLE")
            raise Error(code, f"Object storage returned HTTP {response.status_code}.", 409 if code != "STORAGE_UNAVAILABLE" else 503)
        return response

    def presign_get(self, key: str, ttl_seconds: int = 300) -> str:
        if not 1 <= ttl_seconds <= 900:
            raise Error("INVALID_REQUEST", "Signed URLs must expire within 15 minutes.", 422)
        stamp = datetime.now(timezone.utc)
        amz_date, day = stamp.strftime("%Y%m%dT%H%M%SZ"), stamp.strftime("%Y%m%d")
        scope = f"{day}/{self.region}/s3/aws4_request"
        path = "/" + self.bucket + "/" + quote(_check_key(key), safe="/-_.~")
        query = {"X-Amz-Algorithm": "AWS4-HMAC-SHA256", "X-Amz-Credential": f"{self._access}/{scope}",
                 "X-Amz-Date": amz_date, "X-Amz-Expires": str(ttl_seconds), "X-Amz-SignedHeaders": "host"}
        cq = "&".join(f"{quote(k, safe='-_.~')}={quote(v, safe='-_.~')}" for k, v in sorted(query.items()))
        canonical = "\n".join(["GET", path, cq, f"host:{self.host}\n", "host", "UNSIGNED-PAYLOAD"])
        to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope, hashlib.sha256(canonical.encode()).hexdigest()])
        k = _hmac(_hmac(_hmac(_hmac(("AWS4" + self._secret).encode(), day), self.region), "s3"), "aws4_request")
        return f"{self.origin}{path}?{cq}&X-Amz-Signature={hmac.new(k, to_sign.encode(), hashlib.sha256).hexdigest()}"

    def ensure_bucket(self) -> None:
        try:
            self._call("HEAD", "", ok=(200,))
        except Error:
            self._call("PUT", "", ok=(200,))

    # -- lifecycle -------------------------------------------------------------------------------------------------
    def stage(self, stream, *, expected_size=None, expected_sha256=None, max_bytes=512 * 1024**2):
        staging_key = f"staging/{uuid4().hex}"
        with tempfile.TemporaryFile(dir=self.spool_dir) as spool:
            sha, size = _copy_hashing(stream, spool, max_bytes)
            _verify(sha, size, expected_sha256, expected_size)
            spool.seek(0)
            meta = {"x-amz-meta-sha256": sha}
            if size <= self.PART:
                body = spool.read()
                self._call("PUT", staging_key, headers=meta | {"content-length": str(size)}, content=body,
                           payload_sha=hashlib.sha256(body).hexdigest())
            else:
                self._multipart(staging_key, spool, meta)
        return StagedBlob(self.backend, staging_key, sha, size)

    def _multipart(self, key: str, spool: BinaryIO, meta: dict[str, str]) -> None:
        created = self._call("POST", key, query={"uploads": ""}, headers=meta)
        upload_id = re.search(rb"<UploadId>([^<]+)</UploadId>", created.content)
        if not upload_id:
            raise Error("STORAGE_UNAVAILABLE", "Object storage did not start a multipart upload.", 503)
        upload = upload_id.group(1).decode()
        parts = []
        try:
            number = 1
            while chunk := spool.read(self.PART):
                response = self._call("PUT", key, query={"partNumber": str(number), "uploadId": upload},
                                      headers={"content-length": str(len(chunk))}, content=chunk,
                                      payload_sha=hashlib.sha256(chunk).hexdigest())
                parts.append((number, response.headers.get("etag", "")))
                number += 1
            body = ("<CompleteMultipartUpload>" + "".join(
                f"<Part><PartNumber>{n}</PartNumber><ETag>{e}</ETag></Part>" for n, e in parts)
                + "</CompleteMultipartUpload>").encode()
            self._call("POST", key, query={"uploadId": upload}, content=body,
                       payload_sha=hashlib.sha256(body).hexdigest())
        except BaseException:
            try:
                self._call("DELETE", key, query={"uploadId": upload}, ok=(204, 200, 404))
            except Error:
                pass  # The reconciler aborts abandoned multipart uploads.
            raise

    def promote(self, staged: StagedBlob, key: str) -> BlobRef:
        # Keys embed the content digest, so any concurrent writer of the same key writes identical bytes.
        # CopyObject conditional headers are not uniformly supported (MinIO ignores If-None-Match on copy).
        _require_content_key(staged, _check_key(key), self)
        if not self.exists(key):
            source = quote(f"/{self.bucket}/{staged.staging_key}", safe="/-_.~")
            self._call("PUT", key, headers={"x-amz-copy-source": source, "x-amz-metadata-directive": "COPY"})
        head = self._call("HEAD", key)
        self.discard(staged)
        if head.headers.get("x-amz-meta-sha256") != staged.sha256 or int(head.headers.get("content-length", -1)) != staged.size:
            raise Error("ARTIFACT_IMMUTABLE", "The immutable key holds different bytes.", 409)
        return BlobRef(self.backend, key, staged.sha256, staged.size)

    def discard(self, staged: StagedBlob) -> None:
        self._call("DELETE", staged.staging_key, ok=(204, 200, 404))

    @contextmanager
    def open_verified(self, ref: BlobRef):
        response = self._call("GET", _check_key(ref.object_key), stream=True)
        try:
            if response.status_code != 200:
                raise Error("ARTIFACT_MISSING" if response.status_code == 404 else "STORAGE_UNAVAILABLE",
                            f"Object storage returned HTTP {response.status_code}.", 409)
            yield _VerifyingReader(_IterReader(response.iter_bytes(CHUNK)), ref)
        finally:
            response.close()

    def exists(self, key: str) -> bool:
        try:
            self._call("HEAD", _check_key(key))
            return True
        except Error as exc:
            if exc.code == "ARTIFACT_MISSING":
                return False
            raise

    def delete_unreferenced(self, ref: BlobRef) -> None:
        self._call("DELETE", _check_key(ref.object_key), ok=(204, 200, 404))

    def list_staging(self, older_than_seconds: int) -> list[str]:
        response = self._call("GET", "", query={"list-type": "2", "prefix": "staging/"})
        cutoff = time.time() - older_than_seconds
        stale = []
        for key, modified in re.findall(rb"<Key>([^<]+)</Key><LastModified>([^<]+)</LastModified>", response.content):
            ts = datetime.fromisoformat(modified.decode().replace("Z", "+00:00")).timestamp()
            if ts < cutoff:
                stale.append(key.decode())
        return stale

    def list_incomplete_uploads(self) -> list[tuple[str, str]]:
        response = self._call("GET", "", query={"uploads": ""})
        return [(k.decode(), u.decode()) for k, u in
                re.findall(rb"<Key>([^<]+)</Key>\s*<UploadId>([^<]+)</UploadId>", response.content)]

    def abort_upload(self, key: str, upload_id: str) -> None:
        self._call("DELETE", key, query={"uploadId": upload_id}, ok=(204, 200, 404))

    def remove_staging(self, key: str) -> None:
        if key.startswith("staging/"):
            self._call("DELETE", key, ok=(204, 200, 404))


class _IterReader:
    def __init__(self, chunks):
        self._chunks, self._buffer = iter(chunks), b""

    def read(self, n: int = -1) -> bytes:
        while n < 0 or len(self._buffer) < n:
            try:
                self._buffer += next(self._chunks)
            except StopIteration:
                break
        if n < 0:
            data, self._buffer = self._buffer, b""
        else:
            data, self._buffer = self._buffer[:n], self._buffer[n:]
        return data


# ---------------------------------------------------------------------------------------------------------------------
# Short-lived scoped download tokens for the local backend (S3 uses presigned URLs).
# ---------------------------------------------------------------------------------------------------------------------


def sign_download(secret: bytes, *, workspace_id: str, blob_id: str, ttl_seconds: int = 300, now: float | None = None) -> str:
    if not 1 <= ttl_seconds <= 900:
        raise Error("INVALID_REQUEST", "Download tokens must expire within 15 minutes.", 422)
    expires = int((now or time.time()) + ttl_seconds)
    message = f"{workspace_id}:{blob_id}:{expires}".encode()
    mac = base64.urlsafe_b64encode(hmac.new(secret, message, hashlib.sha256).digest()).decode().rstrip("=")
    return f"{expires}.{mac}"


def verify_download(secret: bytes, token: str, *, workspace_id: str, blob_id: str, now: float | None = None) -> None:
    try:
        expires_text, mac = token.split(".", 1)
        expires = int(expires_text)
    except ValueError:
        raise Error("FORBIDDEN", "Invalid download token.", 403) from None
    expected = sign_download(secret, workspace_id=workspace_id, blob_id=blob_id, ttl_seconds=1, now=expires - 1)
    if not hmac.compare_digest(expected.split(".", 1)[1], mac) or (now or time.time()) > expires:
        raise Error("FORBIDDEN", "The download token is invalid or expired.", 403)


def store_from_config(conf) -> BlobStore:
    backend = os.getenv("STUDIO_OBJECT_STORE", "local")
    if backend == "local":
        return LocalBlobStore(conf.data_dir / "blobs")
    if backend == "s3":
        values = {name: os.getenv(f"STUDIO_S3_{name.upper()}", "") for name in ("endpoint", "bucket", "access_key", "secret_key")}
        if not all(values.values()):
            raise Error("STORAGE_MISCONFIGURED", "Configure STUDIO_S3_ENDPOINT, _BUCKET, _ACCESS_KEY and _SECRET_KEY.", 503)
        return S3BlobStore(values["endpoint"], values["bucket"], values["access_key"], values["secret_key"],
                           os.getenv("STUDIO_S3_REGION", "us-east-1"))
    raise Error("STORAGE_MISCONFIGURED", "Unsupported STUDIO_OBJECT_STORE backend.", 503)
