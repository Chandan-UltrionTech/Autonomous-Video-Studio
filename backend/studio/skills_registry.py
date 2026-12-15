"""AVS-owned instruction-only packages. Skill selections never grant tool permissions."""

import re
from hashlib import sha256
from pathlib import Path

from .contracts import Error

_BUILTINS = Path(__file__).with_name("curated_skills")
_PACKAGE = re.compile(r"---\nname: ([a-z0-9]+(?:-[a-z0-9]+)*)\ndescription: ([^\n]+)\n---\n+(.+)", re.DOTALL)
_ID = "motion-hierarchy"


def skill_provenance(manifest):
    return manifest | {
        "skills": [{key: value for key, value in skill.items() if key != "guidance"} for skill in manifest.get("skills", [])],
    }


def coding_skill_manifest(manifest):
    skills = [
        skill for skill in manifest.get("skills", [])
        if "video_coder" in (skill.get("supported_roles") or ["video_coder"])
    ]
    return manifest | {"skills": skills} if skills else {}


def coding_resource_summary(resources):
    return {
        package_hash: {"read_only_files": len(entry["files"]), "withheld_files": len(entry["withheld"])}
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


def curated_skills(include_guidance=False):
    directory = _BUILTINS / _ID
    if {file.name for file in directory.iterdir()} != {"SKILL.md"} or (directory / "SKILL.md").is_symlink():
        raise ValueError("The curated skill must contain only SKILL.md.")
    content = (directory / "SKILL.md").read_bytes()
    skill = parse_curated_skill(content, _ID) | {
        "name": "Motion hierarchy", "version": "1.0.0", "publisher": "Autonomous Video Studio",
        "trust": "curated", "compatible_providers": ["self_managed_openai"], "permissions": [],
    }
    if not include_guidance:
        skill.pop("guidance")
    return [skill]


def resolve_skills(identifiers, provider, *, session=None, workspace_id=None, actor_id=None):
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
            if provider != "auto" and provider not in skill["compatible_providers"]:
                raise Error("SKILL_INCOMPATIBLE", "Select Self-Managed OpenAI to use Motion hierarchy.", 422)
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
