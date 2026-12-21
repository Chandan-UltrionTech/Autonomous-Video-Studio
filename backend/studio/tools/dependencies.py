"""Pinned dependency resolution and verification for development guests and offline final renders.

Package acquisition happens in the trusted acquisition worker; installation happens only inside the isolated guest
from a verified, read-only cache. This module never runs package managers on the host.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from ..contracts import Error, digest
from .acquisition import FetchPolicy, fetch

NPM_POLICY = FetchPolicy(allowed_hosts=frozenset({"registry.npmjs.org"}), allowed_mime=frozenset({"application/gzip"}),
                         max_bytes=64 * 1024**2, max_redirects=0)
PYPI_POLICY = FetchPolicy(allowed_hosts=frozenset({"files.pythonhosted.org"}), allowed_mime=frozenset({"application/zip"}),
                          max_bytes=256 * 1024**2, max_redirects=0)
_NPM_NAME = re.compile(r"(@[a-z0-9][a-z0-9._-]*/)?[a-z0-9][a-z0-9._-]{0,213}\Z")
_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?\Z")
_REQ = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)(\[[A-Za-z0-9,._-]+\])?==([A-Za-z0-9.+!_-]+)\s*(.*)$")


@dataclass(frozen=True)
class NpmPackage:
    name: str
    version: str
    resolved: str
    integrity: str
    license: str | None
    dev: bool
    has_install_script: bool


def parse_npm_lock(lock_bytes: bytes) -> list[NpmPackage]:
    try:
        lock = json.loads(lock_bytes)
    except ValueError:
        raise Error("DEPENDENCY_LOCK_INVALID", "package-lock.json is not valid JSON.", 422) from None
    if lock.get("lockfileVersion") not in {2, 3} or not isinstance(lock.get("packages"), dict):
        raise Error("DEPENDENCY_LOCK_INVALID", "Use npm lockfile version 2 or 3.", 422)
    packages = []
    for key, entry in lock["packages"].items():
        if key == "":
            continue
        if not key.startswith("node_modules/") or entry.get("link"):
            raise Error("DEPENDENCY_LOCK_INVALID", "Workspace links and non-registry entries are not permitted.", 422)
        name = key.rsplit("node_modules/", 1)[1]
        resolved, integrity, version = entry.get("resolved", ""), entry.get("integrity", ""), entry.get("version", "")
        if not _NPM_NAME.fullmatch(name) or not _VERSION.fullmatch(version):
            raise Error("DEPENDENCY_LOCK_INVALID", f"Invalid package entry {name[:60]}.", 422)
        if not resolved.startswith("https://registry.npmjs.org/") or not integrity.startswith("sha512-"):
            raise Error("DEPENDENCY_LOCK_INVALID", f"{name} must resolve from registry.npmjs.org with sha512 integrity.", 422)
        packages.append(NpmPackage(name, version, resolved, integrity, entry.get("license"), bool(entry.get("dev")),
                                   bool(entry.get("hasInstallScript"))))
    return packages


def npm_integrity(data: bytes) -> str:
    return "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()


def tarball_name(package: NpmPackage) -> str:
    return package.name.replace("/", "__").replace("@", "") + f"-{package.version}.tgz"


def verify_npm_cache(lock_bytes: bytes, cache_dir: Path) -> dict:
    packages = parse_npm_lock(lock_bytes)
    inventory = []
    for package in packages:
        path = cache_dir / tarball_name(package)
        if not path.is_file():
            raise Error("DEPENDENCY_MISSING", f"{package.name}@{package.version} is not in the verified cache.", 409)
        if npm_integrity(path.read_bytes()) != package.integrity:
            raise Error("DEPENDENCY_TAMPERED", f"{package.name}@{package.version} failed its integrity check.", 409)
        inventory.append({"name": package.name, "version": package.version, "integrity": package.integrity,
                          "license": package.license, "install_script": package.has_install_script})
    return {"ecosystem": "npm", "lock_sha256": hashlib.sha256(lock_bytes).hexdigest(), "packages": inventory,
            "requires_lifecycle_scripts": any(p["install_script"] for p in inventory),
            "inventory_sha256": digest(inventory)}


def acquire_npm_cache(lock_bytes: bytes, cache_dir: Path, **fetch_options) -> dict:
    """Download every locked tarball through the acquisition worker into a verified cache."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    for package in parse_npm_lock(lock_bytes):
        target = cache_dir / tarball_name(package)
        if target.is_file() and npm_integrity(target.read_bytes()) == package.integrity:
            continue
        result = fetch(package.resolved, NPM_POLICY, **fetch_options)
        try:
            if npm_integrity(result.path.read_bytes()) != package.integrity:
                raise Error("DEPENDENCY_TAMPERED", f"{package.name} did not match its lockfile integrity.", 409)
            result.path.replace(target)
        finally:
            result.path.unlink(missing_ok=True)
    return verify_npm_cache(lock_bytes, cache_dir)


@dataclass(frozen=True)
class PythonRequirement:
    name: str
    version: str
    hashes: tuple[str, ...]


def parse_hashed_requirements(text: str) -> list[PythonRequirement]:
    joined = re.sub(r"\\\s*\n", " ", text)
    requirements = []
    for raw in joined.splitlines():
        line = raw.split(" #", 1)[0].strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("-"):
            raise Error("DEPENDENCY_LOCK_INVALID", "Requirement options and indexes are not permitted.", 422)
        match = _REQ.match(line)
        if not match:
            raise Error("DEPENDENCY_LOCK_INVALID", f"Pin every requirement with == and hashes: {line[:60]}", 422)
        name, _extras, version, rest = match.groups()
        hashes = tuple(re.findall(r"--hash=sha256:([a-f0-9]{64})", rest))
        if not hashes or re.sub(r"--hash=sha256:[a-f0-9]{64}", "", rest).strip(" ;"):
            if not hashes:
                raise Error("DEPENDENCY_LOCK_INVALID", f"{name} has no sha256 hash.", 422)
            marker = re.sub(r"--hash=sha256:[a-f0-9]{64}", "", rest).strip()
            if not marker.startswith(";"):
                raise Error("DEPENDENCY_LOCK_INVALID", f"{name} has unsupported options.", 422)
        requirements.append(PythonRequirement(name.lower().replace("_", "-"), version, hashes))
    return requirements


_WHEEL = re.compile(r"(?P<name>[A-Za-z0-9_.]+)-(?P<version>[^-]+)(-\d[^-]*)?-(?P<py>[^-]+)-(?P<abi>[^-]+)-(?P<plat>[^-]+)\.whl\Z")


def wheel_compatible(filename: str, *, python_tag: str = "cp312", platform_prefix: str = "manylinux") -> bool:
    match = _WHEEL.fullmatch(filename)
    if not match:
        return False
    py_ok = any(t in {python_tag, "py3", "py2.py3"} or t.startswith("abi3") for t in match["py"].split("."))
    abi_ok = match["abi"] in {python_tag, "abi3", "none"}
    plat_ok = match["plat"] == "any" or all(
        p.startswith(platform_prefix) and p.endswith("x86_64") for p in match["plat"].split("."))
    return py_ok and abi_ok and plat_ok


def verify_wheel_cache(requirements_text: str, wheel_dir: Path, *, python_tag="cp312") -> dict:
    requirements = parse_hashed_requirements(requirements_text)
    by_name: dict[str, list[Path]] = {}
    for wheel in wheel_dir.glob("*.whl"):
        match = _WHEEL.fullmatch(wheel.name)
        if match:
            by_name.setdefault(match["name"].lower().replace("_", "-"), []).append(wheel)
    inventory = []
    for req in requirements:
        candidates = [w for w in by_name.get(req.name, []) if _WHEEL.fullmatch(w.name)["version"] == req.version]
        verified = [w for w in candidates if hashlib.sha256(w.read_bytes()).hexdigest() in req.hashes
                    and wheel_compatible(w.name, python_tag=python_tag)]
        if not candidates:
            raise Error("DEPENDENCY_MISSING", f"{req.name}=={req.version} wheel is not cached.", 409)
        if not verified:
            raise Error("DEPENDENCY_TAMPERED", f"{req.name}=={req.version} wheel failed hash or platform checks.", 409)
        inventory.append({"name": req.name, "version": req.version, "wheel": verified[0].name,
                          "sha256": hashlib.sha256(verified[0].read_bytes()).hexdigest()})
    return {"ecosystem": "pypi", "requirements_sha256": hashlib.sha256(requirements_text.encode()).hexdigest(),
            "packages": inventory, "inventory_sha256": digest(inventory)}


def guest_install_argv(ecosystem: str, *, allow_lifecycle_scripts: bool = False) -> list[str]:
    """Offline install commands executed only inside the isolated guest against the read-only verified cache."""
    if ecosystem == "npm":
        argv = ["npm", "ci", "--offline", "--cache", "/deps/npm-cache", "--no-audit", "--no-fund"]
        return argv if allow_lifecycle_scripts else argv + ["--ignore-scripts"]
    if ecosystem == "pypi":
        return ["python3", "-m", "pip", "install", "--no-index", "--find-links", "/deps/wheels", "--require-hashes",
                "--only-binary=:all:", "--target", "/workspace/.deps/python", "-r", "/workspace/requirements.txt"]
    raise Error("UNSUPPORTED_CAPABILITY", "Unsupported package ecosystem.", 422)
