"""Discovery and bounded acquisition from verifiable licensed image catalogs."""

from __future__ import annotations

import ipaddress
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid5

import httpx

from studio import spending

from .contracts import Error
from .db import MediaAsset, Project, db, lock_workspace, now
from .media.project_python import python_sandbox_ready
from .reference_media import MAX_UPLOAD, check_capacity, inspect_image
from .storage import artifact_path, file_hash, store_file
from .workflow import audit, scoped

SUPPORTED_CATALOGS: dict[str, dict[str, Any]] = {
    "wikimedia_commons": {
        "label": "Wikimedia Commons",
        "api_url": "https://commons.wikimedia.org/w/api.php",
        "hosts": {"commons.wikimedia.org", "upload.wikimedia.org"},
    },
    "openverse": {
        "label": "Openverse",
        "api_url": "https://api.openverse.org/v1/images/",
        "hosts": {"api.openverse.org", "upload.wikimedia.org", "commons.wikimedia.org", "live.staticflickr.com"},
    },
}

PERMITTED_LICENSES: dict[str, dict[str, Any]] = {
    "CC0-1.0": {"allowed_uses": ["commercial", "derivative", "attribution_optional"], "attribution_required": False},
    "PDM-1.0": {"allowed_uses": ["commercial", "derivative", "attribution_optional"], "attribution_required": False},
    "PUBLIC-DOMAIN": {"allowed_uses": ["commercial", "derivative", "attribution_optional"], "attribution_required": False},
    "CC-BY-4.0": {"allowed_uses": ["commercial", "derivative", "attribution_required"], "attribution_required": True},
    "CC-BY-3.0": {"allowed_uses": ["commercial", "derivative", "attribution_required"], "attribution_required": True},
    "CC-BY-SA-4.0": {"allowed_uses": ["commercial", "derivative", "share_alike", "attribution_required"], "attribution_required": True},
    "CC-BY-SA-3.0": {"allowed_uses": ["commercial", "derivative", "share_alike", "attribution_required"], "attribution_required": True},
}

_LICENSE_ALIASES = {
    "cc0": "CC0-1.0",
    "cc0 1.0": "CC0-1.0",
    "cc0-1.0": "CC0-1.0",
    "pdm": "PDM-1.0",
    "pdm-1.0": "PDM-1.0",
    "public domain": "PUBLIC-DOMAIN",
    "public-domain": "PUBLIC-DOMAIN",
    "pd": "PUBLIC-DOMAIN",
    "cc by 4.0": "CC-BY-4.0",
    "cc-by-4.0": "CC-BY-4.0",
    "by-4.0": "CC-BY-4.0",
    "cc by 3.0": "CC-BY-3.0",
    "cc-by-3.0": "CC-BY-3.0",
    "by-3.0": "CC-BY-3.0",
    "cc by-sa 4.0": "CC-BY-SA-4.0",
    "cc-by-sa-4.0": "CC-BY-SA-4.0",
    "by-sa-4.0": "CC-BY-SA-4.0",
    "cc by-sa 3.0": "CC-BY-SA-3.0",
    "cc-by-sa-3.0": "CC-BY-SA-3.0",
    "by-sa-3.0": "CC-BY-SA-3.0",
}

_EXCLUDED_TOKENS = (
    "nc",
    "nd",
    "noncommercial",
    "non-commercial",
    "noderivatives",
    "no-derivatives",
    "all rights reserved",
    "all_rights_reserved",
    "editorial",
    "restricted",
    "proprietary",
    "unknown",
    "copyright",
)


def normalize_license_id(raw: str | None) -> str:
    text = re.sub(r"\s+", " ", str(raw or "").strip())
    lowered = text.casefold()
    if lowered in _LICENSE_ALIASES:
        return _LICENSE_ALIASES[lowered]
    return text.upper()


def validate_catalog_license(raw_license: str | None, *, require_commercial: bool = True, require_derivative: bool = True) -> dict[str, Any]:
    text = str(raw_license or "").strip()
    if not text:
        raise Error("LICENSE_EXCLUDED", "Catalog asset is missing a verifiable license.", 422)
    lowered = text.casefold()
    normalized = normalize_license_id(text)
    tokens = set(re.split(r"[\s\-_/]+", lowered))
    if (
        (require_commercial and ("nc" in tokens or "noncommercial" in lowered or "non-commercial" in lowered))
        or (require_derivative and ("nd" in tokens or "noderivatives" in lowered or "no-derivatives" in lowered))
        or any(bad in lowered for bad in ("all rights reserved", "all_rights_reserved", "editorial", "restricted", "proprietary", "unknown", "copyright"))
    ):
        raise Error("LICENSE_EXCLUDED", f"License '{text}' is excluded from commercial/derivative video production.", 422)
    info = PERMITTED_LICENSES.get(normalized)
    if info is None:
        raise Error("LICENSE_EXCLUDED", f"License '{text}' is not on the verified permissive catalog allowlist.", 422)
    return {
        "license": normalized,
        "allowed_uses": list(info["allowed_uses"]),
        "attribution_required": bool(info["attribution_required"]),
    }


def validate_catalog_url(catalog_id: str, url: str, *, allow_landing: bool = False) -> str:
    spec = SUPPORTED_CATALOGS.get(catalog_id)
    if spec is None:
        raise Error("CATALOG_UNSUPPORTED", f"Unsupported licensed catalog '{catalog_id}'.", 422)
    raw = str(url or "").strip()
    parsed = urlsplit(raw)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise Error("CATALOG_URL_BLOCKED", "Catalog URLs must use clean HTTPS without embedded credentials.", 422)
    host = parsed.hostname.lower()
    if host == "localhost" or host.endswith(".local") or host.endswith(".internal"):
        raise Error("CATALOG_URL_BLOCKED", "Local or internal hosts are rejected for licensed catalogs.", 422)
    try:
        ipaddress.ip_address(host)
        raise Error("CATALOG_URL_BLOCKED", "Direct IP literal URLs are rejected for licensed catalogs.", 422)
    except ValueError:
        pass
    if not allow_landing and host not in spec["hosts"]:
        raise Error("CATALOG_URL_BLOCKED", f"Host '{host}' is not allowlisted for catalog '{catalog_id}'.", 422)
    return raw


def _fetch_catalog_json(url: str, params: dict[str, Any]) -> dict[str, Any]:
    try:
        with spending.http_client(follow_redirects=False, trust_env=False, timeout=15) as client:
            resp = client.get(url, params=params, headers={"User-Agent": "Autonomous-Video-Studio/2.0"})
            if resp.status_code != 200:
                raise Error("CATALOG_UNAVAILABLE", f"Catalog returned HTTP {resp.status_code}.", 503, True)
            payload = resp.json()
            if not isinstance(payload, dict):
                raise Error("CATALOG_UNAVAILABLE", "Catalog returned malformed JSON.", 503, True)
            return payload
    except httpx.RequestError as exc:
        raise Error("CATALOG_UNAVAILABLE", "The licensed catalog could not be reached.", 503, True) from exc


def _fetch_catalog_bytes(url: str, max_bytes: int) -> bytes:
    try:
        with spending.http_client(follow_redirects=False, trust_env=False, timeout=20) as client:
            with client.stream("GET", url, headers={"User-Agent": "Autonomous-Video-Studio/2.0"}) as resp:
                if resp.status_code != 200:
                    raise Error("CATALOG_UNAVAILABLE", f"Catalog media fetch returned HTTP {resp.status_code}.", 503, True)
                buf = bytearray()
                for chunk in resp.iter_bytes(chunk_size=65536):
                    if len(buf) + len(chunk) > max_bytes:
                        raise Error("REFERENCE_TOO_LARGE", "Catalog asset exceeds the 8 MiB limit.", 413)
                    buf.extend(chunk)
                return bytes(buf)
    except httpx.RequestError as exc:
        raise Error("CATALOG_UNAVAILABLE", "Catalog media could not be downloaded.", 503, True) from exc


def _parse_openverse_results(payload: dict[str, Any]) -> list[dict[str, Any]]:
    raw_items = payload.get("results") or []
    out: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        license_raw = str(item.get("license") or "").strip().lower()
        version = str(item.get("license_version") or "").strip()
        if license_raw.startswith("by"):
            license_raw = f"cc-{license_raw}"
        if license_raw and version and version not in license_raw:
            license_raw = f"{license_raw}-{version}"
        out.append({
            "external_id": str(item.get("id") or ""),
            "title": str(item.get("title") or "Untitled asset")[:160],
            "source_url": str(item.get("foreign_landing_url") or item.get("url") or ""),
            "download_url": str(item.get("url") or ""),
            "mime": "image/png" if str(item.get("url") or "").lower().endswith(".png") else "image/jpeg",
            "license": license_raw,
            "attribution": str(item.get("attribution") or item.get("creator") or "").strip()[:300],
        })
    return out


def _parse_wikimedia_results(payload: dict[str, Any]) -> list[dict[str, Any]]:
    pages = ((payload.get("query") or {}).get("pages") or {}).values()
    out: list[dict[str, Any]] = []
    for page in pages:
        if not isinstance(page, dict):
            continue
        info = (page.get("imageinfo") or [None])[0]
        if not isinstance(info, dict):
            continue
        meta = info.get("extmetadata") or {}
        lic = str(((meta.get("LicenseShortName") or {}).get("value") or "")).strip()
        artist = re.sub(r"<[^>]+>", "", str(((meta.get("Artist") or {}).get("value") or ""))).strip()
        out.append({
            "external_id": str(page.get("pageid") or page.get("title") or ""),
            "title": str(page.get("title") or "Wikimedia asset")[:160],
            "source_url": str(info.get("descriptionurl") or info.get("url") or ""),
            "download_url": str(info.get("url") or ""),
            "mime": str(info.get("mime") or "image/png"),
            "license": lic,
            "attribution": artist[:300],
        })
    return out


def search_licensed_catalog(catalog_id: str, query: str, *, limit: int = 8) -> dict[str, Any]:
    spec = SUPPORTED_CATALOGS.get(catalog_id)
    if spec is None:
        raise Error("CATALOG_UNSUPPORTED", f"Unsupported licensed catalog '{catalog_id}'.", 422)
    clean_query = str(query or "").strip()
    if not clean_query:
        raise Error("INVALID_REQUEST", "Provide a search query for the licensed catalog.", 422)
    bounded = max(1, min(20, int(limit)))
    if catalog_id == "openverse":
        payload = _fetch_catalog_json(
            spec["api_url"],
            {"q": clean_query, "page_size": bounded, "license_type": "commercial,modification"},
        )
        candidates = _parse_openverse_results(payload)
    else:
        payload = _fetch_catalog_json(
            spec["api_url"],
            {
                "action": "query",
                "format": "json",
                "generator": "search",
                "gsrsearch": clean_query,
                "gsrnamespace": 6,
                "gsrlimit": bounded,
                "prop": "imageinfo",
                "iiprop": "url|mime|extmetadata",
            },
        )
        candidates = _parse_wikimedia_results(payload)

    items: list[dict[str, Any]] = []
    excluded_reasons: list[dict[str, str]] = []
    for raw in candidates:
        try:
            lic = validate_catalog_license(raw.get("license"))
            source_url = validate_catalog_url(catalog_id, raw.get("source_url") or "", allow_landing=True)
            download_url = validate_catalog_url(catalog_id, raw.get("download_url") or "")
        except Error as exc:
            excluded_reasons.append({"external_id": str(raw.get("external_id") or ""), "reason": exc.code})
            continue
        if lic["attribution_required"] and not str(raw.get("attribution") or "").strip():
            excluded_reasons.append({"external_id": str(raw.get("external_id") or ""), "reason": "ATTRIBUTION_MISSING"})
            continue
        items.append({
            "catalog_id": catalog_id,
            "external_id": raw["external_id"],
            "title": raw["title"],
            "source_url": source_url,
            "download_url": download_url,
            "mime": raw.get("mime") or "image/png",
            "license": lic["license"],
            "attribution": raw["attribution"],
            "allowed_uses": lic["allowed_uses"],
        })
    return {
        "catalog_id": catalog_id,
        "query": clean_query,
        "items": items[:bounded],
        "excluded_count": len(excluded_reasons),
        "excluded_reasons": excluded_reasons,
    }


def _catalog_record(catalog_id, external_id):
    spec = SUPPORTED_CATALOGS.get(catalog_id)
    if spec is None:
        raise Error("CATALOG_UNSUPPORTED", "Unsupported licensed catalog.", 422)
    if catalog_id == "openverse" and re.fullmatch(r"[0-9a-fA-F-]{36}", external_id):
        payload = _fetch_catalog_json(f"{spec['api_url'].rstrip('/')}/{external_id}/", {})
        records = _parse_openverse_results({"results": [payload]})
    elif catalog_id == "wikimedia_commons" and re.fullmatch(r"[0-9]{1,18}", external_id):
        records = _parse_wikimedia_results(_fetch_catalog_json(spec["api_url"], {
            "action": "query", "format": "json", "pageids": external_id,
            "prop": "imageinfo", "iiprop": "url|mime|extmetadata",
        }))
    else:
        raise Error("CATALOG_ID_INVALID", "Select a valid catalog asset identifier.", 422)
    if len(records) != 1 or records[0]["external_id"] != external_id:
        raise Error("CATALOG_ASSET_UNVERIFIED", "The catalog did not confirm the selected asset.", 409)
    return records[0]


def acquire_catalog_asset(
    conf,
    actor,
    project_id: str,
    *,
    catalog_id: str,
    external_id: str,
    label: str,
    source_url: str,
    download_url: str,
    license_id: str,
    attribution: str,
    expected_sha256: str | None = None,
) -> MediaAsset:
    with db(conf) as session:
        scoped(session, Project, project_id, actor.workspace_id)
    lic = validate_catalog_license(license_id)
    record = _catalog_record(catalog_id, external_id)
    upstream_license = validate_catalog_license(record["license"])
    if (lic["license"] != upstream_license["license"] or source_url != record["source_url"]
            or download_url != record["download_url"] or attribution.strip() != record["attribution"]):
        raise Error("CATALOG_ASSET_CHANGED", "The selected asset details differ from the current catalog record. Search again.", 409)
    clean_attribution = record["attribution"]
    if lic["attribution_required"] and not clean_attribution:
        raise Error("ATTRIBUTION_REQUIRED", "This license requires retaining attribution metadata.", 422)
    clean_source_url = validate_catalog_url(catalog_id, source_url, allow_landing=True)
    clean_download_url = validate_catalog_url(catalog_id, download_url)
    if not python_sandbox_ready():
        raise Error("RUNTIME_NOT_READY", "The isolated reference inspector is unavailable.", 503)

    raw_bytes = _fetch_catalog_bytes(clean_download_url, MAX_UPLOAD)
    if not raw_bytes:
        raise Error("INVALID_REFERENCE_MEDIA", "Downloaded catalog asset is empty.", 422)

    with TemporaryDirectory(prefix="avs-catalog-") as staging:
        stage_dir = Path(staging)
        input_dir = stage_dir / "input"
        input_dir.mkdir()
        source = input_dir / "catalog.bin"
        source.write_bytes(raw_bytes)
        source_sha = file_hash(source)
        if expected_sha256 and source_sha != expected_sha256:
            raise Error("ASSET_CHECKSUM_MISMATCH", "Downloaded asset hash did not match the expected checksum.", 409)
        identity = json.dumps([
            project_id, catalog_id, external_id, clean_source_url, clean_download_url,
            upstream_license["license"], clean_attribution, source_sha,
        ])
        identifier = str(uuid5(NAMESPACE_URL, f"avs:verified-catalog:{identity}"))

        with db(conf) as session:
            scoped(session, Project, project_id, actor.workspace_id)
            existing = session.get(MediaAsset, identifier)
            if existing is not None:
                return existing

        normalized, facts = inspect_image(stage_dir, source)
        norm_sha, norm_size = file_hash(normalized), normalized.stat().st_size
        provenance = {
            "catalog_id": catalog_id,
            "verified_upstream": True,
            "external_id": str(external_id),
            "source_url": clean_source_url,
            "download_url": clean_download_url,
            "source_sha256": source_sha,
            "normalized_sha256": norm_sha,
            "license": lic["license"],
            "attribution": clean_attribution or "Public domain / CC0",
            "allowed_uses": lic["allowed_uses"],
            "acquired_at": now(),
        }
        details = facts.model_dump() | {"catalog_provenance": provenance}

        with db(conf, write=True) as session:
            lock_workspace(session, actor.workspace_id)
            scoped(session, Project, project_id, actor.workspace_id)
            existing = session.get(MediaAsset, identifier)
            if existing is not None:
                return existing
            check_capacity(session, actor.workspace_id, project_id, norm_size)
            key = f"{actor.workspace_id}/{identifier}"
            path = artifact_path(conf, key)
            if path.exists():
                if not path.is_file() or file_hash(path) != norm_sha:
                    raise Error("ARTIFACT_INVALID", "Existing catalog asset bytes failed verification.", 500)
            else:
                store_file(conf, key, normalized)
            row = MediaAsset(
                id=identifier,
                project_id=project_id,
                user_id=actor.id,
                label=label.strip()[:160],
                source_type="licensed_catalog",
                role="source",
                rights="authorized_reuse",
                source_sha256=source_sha,
                sha256=norm_sha,
                size=norm_size,
                mime="image/png",
                details=details,
            )
            session.add(row)
            session.flush()
            audit(
                session,
                actor.workspace_id,
                actor.id,
                "reference.catalog_acquired",
                row.id,
                project_id=project_id,
                catalog_id=catalog_id,
                license=lic["license"],
            )
            return row
