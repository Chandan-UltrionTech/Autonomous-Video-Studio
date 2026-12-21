"""AVS-owned compound asset manifest contract (schema 1.0.0) and component content validation."""

from __future__ import annotations

import json
import re
from pathlib import PurePosixPath
from typing import Literal

from defusedxml import ElementTree
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..contracts import Error, digest

KINDS = ("media", "image", "vector", "footage", "music", "sound_effect", "ambience", "voice_config", "model",
         "texture", "material", "shader", "rig", "animation", "character", "environment", "reusable_code")
ROLES = ("geometry", "rig", "expression", "pose", "animation", "texture", "material", "shader", "audio", "voice",
         "model", "image", "footage", "code", "data", "thumbnail", "documentation", "font")
FORMATS = ("png", "jpeg", "webp", "svg", "json", "gltf", "glb", "wav", "mp3", "ogg", "flac", "mp4", "webm",
           "glsl", "js", "mjs", "ts", "py", "md", "txt", "woff2", "ttf", "otf")
EXECUTABLE_FORMATS = {"js", "mjs", "ts", "py", "glsl"}
RUNTIMES = ("web_canvas", "webgl_three_gsap", "python_frame", "manim", "remotion", "any")
_PATH = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.\-/]{0,199}\Z")
_SVG_UNSAFE = re.compile(rb"(<\s*script\b|javascript:|<\s*foreignObject\b|\bon[a-z]+\s*=|xlink:href\s*=\s*[\"']https?:|"
                         rb"href\s*=\s*[\"']https?:|<!ENTITY)", re.I)

# Minimum component roles that make a compound asset usable for its declared kind.
REQUIRED_ROLES: dict[str, set[str]] = {
    "character": {"geometry"},
    "rig": {"rig"},
    "animation": {"animation"},
    "model": {"model"},
    "music": {"audio"}, "sound_effect": {"audio"}, "ambience": {"audio"},
    "texture": {"texture"}, "material": {"material"}, "shader": {"shader"},
    "reusable_code": {"code"}, "voice_config": {"voice"},
    "environment": {"geometry"},
}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Component(_Strict):
    path: str
    role: Literal[ROLES]  # type: ignore[valid-type]
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    format: Literal[FORMATS]  # type: ignore[valid-type]
    metadata: dict = Field(default_factory=dict)

    @field_validator("path")
    @classmethod
    def _safe(cls, value: str) -> str:
        return safe_relative_path(value)


class Dependency(_Strict):
    version_id: str = Field(min_length=36, max_length=36)
    relationship: Literal["material", "texture", "rig", "animation", "voice", "code", "environment", "derived_from",
                          "audio", "character", "shader", "font"]
    required: bool = True


class Compatibility(_Strict):
    runtimes: list[Literal[RUNTIMES]] = Field(min_length=1)  # type: ignore[valid-type]
    packages: list[str] = Field(default_factory=list, max_length=32)
    coordinate_system: str | None = Field(default=None, max_length=120)
    units: str | None = Field(default=None, max_length=40)
    joints: list[str] = Field(default_factory=list, max_length=256)
    actions: list[str] = Field(default_factory=list, max_length=256)


class Rights(_Strict):
    license: str = Field(min_length=1, max_length=160)
    license_evidence_id: str | None = Field(default=None, max_length=64)
    allowed_uses: list[Literal["production", "derivative", "commercial", "editorial", "internal_review"]] = Field(min_length=1)
    attribution_required: bool = False
    attribution: str = Field(default="", max_length=400)
    expires_at: str | None = None


class Provenance(_Strict):
    origin: Literal["agent_created", "user_upload", "licensed_catalog", "generated_provider", "procedural", "derived",
                    "skill_output", "legacy_media"]
    production_id: str | None = None
    source_url: str | None = Field(default=None, max_length=600)
    creator: str | None = Field(default=None, max_length=200)
    tool: str | None = Field(default=None, max_length=200)


class AssetManifest(_Strict):
    schema_version: Literal["1.0.0"] = "1.0.0"
    kind: Literal[KINDS]  # type: ignore[valid-type]
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    components: list[Component] = Field(min_length=1, max_length=400)
    dependencies: list[Dependency] = Field(default_factory=list, max_length=64)
    compatibility: Compatibility
    rights: Rights
    provenance: Provenance
    tags: list[str] = Field(default_factory=list, max_length=32)

    @model_validator(mode="after")
    def _consistent(self):
        paths = [c.path for c in self.components]
        lowered = [p.lower() for p in paths]
        if len(set(lowered)) != len(lowered):
            raise ValueError("Component paths must be unique (case-insensitive).")
        missing = REQUIRED_ROLES.get(self.kind, set()) - {c.role for c in self.components}
        if missing:
            raise ValueError(f"A {self.kind} asset requires components with roles: {sorted(missing)}.")
        if self.kind == "rig" or any(c.role == "rig" for c in self.components):
            if not self.compatibility.coordinate_system:
                raise ValueError("Rigged assets must declare their coordinate system.")
        if len({(d.version_id, d.relationship) for d in self.dependencies}) != len(self.dependencies):
            raise ValueError("Duplicate dependency entries.")
        if any(re.search(r"[^a-z0-9_-]", t) for t in self.tags):
            raise ValueError("Tags use lowercase letters, numbers, '-' or '_'.")
        return self

    @property
    def executable(self) -> bool:
        return any(c.format in EXECUTABLE_FORMATS for c in self.components)

    def manifest_digest(self) -> str:
        return digest(self.model_dump(mode="json"))


def safe_relative_path(value: str) -> str:
    if (not isinstance(value, str) or not _PATH.fullmatch(value) or value.endswith("/")
            or any(part in {"", ".", ".."} for part in value.split("/"))):
        raise ValueError("Component paths must be safe relative POSIX paths.")
    if PurePosixPath(value).is_absolute() or ":" in value or "\\" in value:
        raise ValueError("Component paths must be relative.")
    return value


def parse_manifest(data: dict) -> AssetManifest:
    try:
        return AssetManifest.model_validate(data)
    except ValueError as exc:
        raise Error("ASSET_MANIFEST_INVALID", f"Asset manifest failed validation: {exc}"[:600], 422) from None


def sniff(head: bytes, fmt: str) -> bool:
    """Magic-byte validation for binary formats; text formats are validated by ``validate_text``."""
    checks = {
        "png": head.startswith(b"\x89PNG\r\n\x1a\n"),
        "jpeg": head.startswith(b"\xff\xd8\xff"),
        "webp": head[:4] == b"RIFF" and head[8:12] == b"WEBP",
        "glb": head[:4] == b"glTF",
        "wav": head[:4] == b"RIFF" and head[8:12] == b"WAVE",
        "mp3": head[:3] == b"ID3" or head[:2] in {b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"},
        "ogg": head[:4] == b"OggS",
        "flac": head[:4] == b"fLaC",
        "mp4": head[4:8] == b"ftyp",
        "webm": head[:4] == b"\x1a\x45\xdf\xa3",
        "woff2": head[:4] == b"wOF2",
        "ttf": head[:4] in {b"\x00\x01\x00\x00", b"true"},
        "otf": head[:4] == b"OTTO",
    }
    return checks.get(fmt, True)


TEXT_FORMATS = {"svg", "json", "gltf", "glsl", "js", "mjs", "ts", "py", "md", "txt"}


def validate_component_bytes(fmt: str, head: bytes, text: bytes | None) -> None:
    """Reject content that does not match its declared format. ``text`` is the full body for text formats."""
    if fmt in TEXT_FORMATS:
        if text is None:
            raise Error("ASSET_COMPONENT_INVALID", f"{fmt} component exceeds the inspectable text limit.", 422)
        try:
            decoded = text.decode("utf-8")
        except UnicodeDecodeError:
            raise Error("ASSET_COMPONENT_INVALID", f"{fmt} component is not UTF-8 text.", 422) from None
        if fmt in {"json", "gltf"}:
            try:
                value = json.loads(decoded)
            except ValueError:
                raise Error("ASSET_COMPONENT_INVALID", f"{fmt} component is not valid JSON.", 422) from None
            if fmt == "gltf":
                if not isinstance(value, dict) or "asset" not in value:
                    raise Error("ASSET_COMPONENT_INVALID", "glTF JSON lacks an asset header.", 422)
                for buffer in value.get("buffers", []) + value.get("images", []):
                    uri = (buffer or {}).get("uri", "")
                    if re.match(r"^[a-z][a-z0-9+.-]*:", uri) and not uri.startswith("data:"):
                        raise Error("ASSET_COMPONENT_INVALID", "glTF buffers must be bundled, not remote.", 422)
        if fmt == "svg":
            if _SVG_UNSAFE.search(text):
                raise Error("ASSET_COMPONENT_INVALID", "SVG contains scripts, handlers, entities or remote references.", 422)
            try:
                root = ElementTree.fromstring(text)
            except Exception:
                raise Error("ASSET_COMPONENT_INVALID", "SVG is not well-formed XML.", 422) from None
            if not root.tag.endswith("svg"):
                raise Error("ASSET_COMPONENT_INVALID", "SVG root element is missing.", 422)
        return
    if not sniff(head, fmt):
        raise Error("ASSET_COMPONENT_INVALID", f"Component bytes do not match declared format {fmt}.", 422)
