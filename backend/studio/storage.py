import hashlib
import json
import re
from pathlib import Path
from shutil import copyfile
from tempfile import NamedTemporaryFile

from cryptography.fernet import Fernet, InvalidToken

from .contracts import Error, canonical


def vault(config):
    if not config.encryption_key:
        raise Error("SECRET_STORE_REQUIRED", "Set STUDIO_ENCRYPTION_KEY in the backend secret store.", 503)
    try:
        return Fernet(config.encryption_key.encode())
    except (ValueError, TypeError) as exc:
        raise Error("SECRET_STORE_REQUIRED", "The configured backend encryption key is invalid.", 503) from exc


def encrypt(config, value):
    return vault(config).encrypt(canonical(value)).decode()


def decrypt(config, value):
    try:
        return json.loads(vault(config).decrypt(value.encode()))
    except InvalidToken as exc:
        raise Error("SECRET_STORE_REQUIRED", "Restore the backend key that encrypted this connection.", 503) from exc


def file_hash(path: Path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def artifact_path(config, key: str):
    if not re.fullmatch(r"[a-f0-9-]{36}/[a-f0-9-]{36}", key):
        raise Error("ARTIFACT_INVALID", "The artifact storage key failed validation.", 500)
    root = (config.data_dir / "objects").resolve()
    path = (root / key).resolve()
    if not path.is_relative_to(root):
        raise Error("ARTIFACT_INVALID", "The artifact is outside application storage.", 500)
    return path


def store_file(config, key, source, *, expected_sha256: str | None = None, expected_size: int | None = None):
    path = artifact_path(config, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise Error("ARTIFACT_IMMUTABLE", "An artifact with this key already exists.", 500)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
    try:
        copyfile(source, temp)
        digest, size = file_hash(temp), temp.stat().st_size
        if (expected_sha256 is not None and digest != expected_sha256) or (expected_size is not None and size != expected_size):
            raise Error("ARTIFACT_INVALID", "The staged bytes failed integrity verification.", 409)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    return digest, size
