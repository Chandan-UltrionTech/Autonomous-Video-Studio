"""Built-in skill packages. Skill selections never grant tool permissions."""

import io
import json
import re
import zipfile
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from .contracts import Error
from .skill_policy import ROUTING_VERSION

_BUILTINS = Path(__file__).with_name("curated_skills")
_PACKAGE = re.compile(r"---\nname: ([a-z0-9]+(?:-[a-z0-9]+)*)\ndescription: ([^\n]+)\n---\n+(.+)", re.DOTALL)
_ID = "motion-hierarchy"
_CODING_PROVIDERS = ["self_managed_openai", "openai_agents", "claude_managed"]
_CREATIVE_PROVIDERS = ["openai", "anthropic", "gemini"]
_IDENTIFIER = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def skill_provenance(manifest):
    return manifest | {
        "skills": [{key: value for key, value in skill.items() if key != "guidance"} for skill in manifest.get("skills", [])],
    }


def coding_skill_manifest(manifest):
    skills = [
        skill for skill in manifest.get("skills", [])
        if skill.get("state") != "blocked_review" and "video_coder" in (skill.get("supported_roles") or ["video_coder"])
    ]
    return manifest | {"skills": skills} if skills else {}


def coding_resource_summary(resources):
    return {
        package_hash: {"read_only_files": len(entry["files"]), "withheld_files": len(entry["withheld"]),
                       **({"execution": entry["execution"]} if "execution" in entry else {})}
        for package_hash, entry in resources.items()
    }


def parse_curated_skill(content: bytes, expected_id: str) -> dict:
    """Accept the curated subset of SKILL.md: front matter and bounded prose only."""
    if len(content) > 8_192 or b"\x00" in content:
        raise ValueError("Invalid skill package size or encoding.")
    document = content.decode("utf-8").replace("\r\n", "\n")
    match = _PACKAGE.fullmatch(document)
    if not match or match[1] != expected_id or len(expected_id) > 64 or len(match[2]) > 1024:
        raise ValueError("Invalid SKILL.md name or description.")
    if any(token in match[3] for token in ("```", "../", "..\\", "<script", "](")):
        raise ValueError("Curated skills support prose only.")
    return {"id": expected_id, "description": match[2], "sha256": sha256(content).hexdigest(), "guidance": match[3].strip()}


def _load_curated_skill(metadata, include_guidance):
    identifier = metadata["id"]
    if not _IDENTIFIER.fullmatch(identifier) or len(identifier) > 64:
        raise ValueError("Invalid curated skill identifier.")
    directory = _BUILTINS / identifier
    path = directory / "SKILL.md"
    if (directory.is_symlink() or path.is_symlink() or not path.is_file()
            or {file.name for file in directory.iterdir()} != {"SKILL.md"}):
        raise ValueError("The curated skill must contain only a regular SKILL.md file.")
    skill = parse_curated_skill(path.read_bytes(), identifier) | metadata | {
        "publisher": "Autonomous Video Studio", "trust": "curated", "permissions": [],
    }
    if not include_guidance:
        skill.pop("guidance")
    return skill


@lru_cache(maxsize=64)
def read_bundled_package(identifier, digest):
    """Read only release-bundled bytes and verify the immutable package identity."""
    from .skills_service import MAX_SKILL_ARCHIVE_BYTES, inspect_skill_zip

    if not _IDENTIFIER.fullmatch(identifier) or len(identifier) > 64 or not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise Error("SKILL_BLOCKED", "The bundled skill identity is invalid.", 422)
    path = _BUILTINS / "packages" / f"{identifier}-{digest}.zip"
    try:
        with path.open("rb") as handle:
            raw = handle.read(MAX_SKILL_ARCHIVE_BYTES + 1)
    except OSError as exc:
        raise Error("SKILL_BLOCKED", "The pinned skill archive is missing from this AVS release.", 422) from exc
    if sha256(raw).hexdigest() != digest:
        raise Error("SKILL_BLOCKED", "The bundled skill failed its integrity check.", 422)
    parsed = inspect_skill_zip(raw)
    if parsed["frontmatter"]["name"] != identifier:
        raise Error("SKILL_BLOCKED", "The bundled skill name does not match its manifest.", 422)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        original = archive.read("SKILL.md").decode("utf-8")
    return parsed | {"markdown": original}


def _load_upstream_skill(release, metadata, include_guidance):
    identifier, archive_sha = metadata["id"], metadata["archive_sha256"]
    root = f"https://github.com/{release['repository']}/blob/{release['commit']}/skills"
    package = read_bundled_package(identifier, archive_sha)
    reviewed = set(metadata.get("reviewed_findings", ()))
    blocked = any(w["severity"] == "high" and w["code"] not in reviewed for w in package["security_warnings"])
    providers = _CODING_PROVIDERS.copy()
    if any(role != "video_coder" for role in metadata["supported_roles"]):
        providers.extend(_CREATIVE_PROVIDERS)
    skill = {
        "id": identifier, "name": metadata["name"], "version": metadata["version"],
        "supported_roles": metadata["supported_roles"], "sha256": archive_sha,
        "description": package["frontmatter"]["description"],
        "publisher": release["repository"].split("/")[0], "trust": "bundled", "permissions": [],
        "upstream": {"url": f"{root}/{identifier}/SKILL.md", "license": release["license"]},
        "execution_policy": "instruction_only", "compatible_providers": providers,
        "runtime_status": "blocked_review" if blocked else "guidance",
        "runtime_note": release["runtime_note"],
        "file_manifest": package["file_manifest"],
    }
    if include_guidance and not blocked:
        skill["guidance"] = package["markdown"]
    return skill


def curated_skills(include_guidance=False):
    catalog = [_load_curated_skill({
        "id": _ID,
        "name": "Motion hierarchy",
        "version": "1.0.0",
        "compatible_providers": ["self_managed_openai"],
    }, include_guidance)]
    for release in json.loads((_BUILTINS / "catalog.json").read_text(encoding="utf-8")):
        for metadata in release["skills"]:
            catalog.append(_load_upstream_skill(release, metadata, include_guidance))
    return catalog


def export_bundled_skill(identifier):
    skill = next((skill for skill in curated_skills()
                  if skill["id"] == identifier and skill["trust"] == "bundled"), None)
    if skill is None:
        raise Error("NOT_FOUND", "The bundled skill was not found.", 404)
    digest = skill["sha256"]
    return read_bundled_package(identifier, digest)["archive_bytes"], digest


def resolve_skills(identifiers, provider, *, session=None, workspace_id=None, actor_id=None, record_blocked=False):
    if not identifiers:
        return []
    if len(set(identifiers)) != len(identifiers):
        raise Error("SKILL_INVALID", "Select each skill only once.", 422)
    catalog = {skill["id"]: skill for skill in curated_skills(include_guidance=True)}
    resolved = []
    remaining = []
    for identifier in identifiers:
        skill = catalog.get(identifier)
        if skill:
            if skill.get("runtime_status") == "blocked_review":
                if not record_blocked:
                    raise Error("SKILL_BLOCKED", f"{skill['name']} is installed. Agent use is blocked by security review.", 422)
                resolved.append(skill | {"state": "blocked_review"})
                continue
            if provider != "auto" and provider not in skill["compatible_providers"]:
                if identifier == _ID:
                    raise Error("SKILL_INCOMPATIBLE", "Select Self-Managed OpenAI to use Motion hierarchy.", 422)
                raise Error("SKILL_INCOMPATIBLE", f"{skill['name']} is unavailable for the selected provider.", 422)
            resolved.append(skill)
        else:
            remaining.append(identifier)
    if remaining:
        if session is None or not workspace_id or not actor_id:
            raise Error("SKILL_NOT_FOUND", "A selected skill is not installed.", 422)
        from .skills_service import resolve_user_skills_for_job

        resolved.extend(
            resolve_user_skills_for_job(
                session,
                workspace_id=workspace_id,
                actor_id=actor_id,
                skill_ids=remaining,
                provider=provider,
            )
        )
    return resolved


def apply_required_skills(skills, identifiers, provider):
    required = {
        skill["id"]: skill | {"required": True, "routing_version": ROUTING_VERSION}
        for skill in resolve_skills(identifiers, provider, record_blocked=True)
    }
    # Replace matching built-in selections with their required snapshot. Preserve
    # separately approved workspace packages, even when they share a slug.
    return list(required.values()) + [
        skill for skill in skills if skill.get("package_id") or skill["id"] not in required
    ]
