"""Worker-only acquisition of explicitly pinned, reviewed audio stems."""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import select

from ..contracts import Error, digest
from ..db import ProductionAssetBinding, db, lock_row
from ..licensed_catalog import validate_catalog_license
from ..production_assets import library
from ..production_assets.blobstore import store_from_config
from ..tools import acquisition


def acquire_stems(conf, job, root):
    execution = job.config.get("execution") or {}
    records = []
    for role in ("music", "sfx"):
        pin = execution.get(f"{role}_catalog_sha256")
        if not pin or (role == "music" and job.applied.get("render", {}).get("music") == "off"):
            continue
        config = os.getenv("STUDIO_AUDIO_CATALOG")
        if not config or not Path(config).is_file():
            raise Error("ASSET_UNAVAILABLE", "No reviewed audio catalog is configured.", 409)
        catalog = json.loads(Path(config).read_text("utf-8")).get(job.workspace_id, [])
        entry = next((item for item in catalog if digest(item) == pin and item.get("role") == role), None)
        if not entry or entry.get("origin") not in {"licensed_catalog", "generated_provider"}:
            raise Error("ASSET_UNAVAILABLE", "Audio catalog entry changed or was withdrawn.", 409)
        rights = validate_catalog_license(entry.get("license"))
        url = urlsplit(entry["url"])
        if rights["attribution_required"] or not url.hostname or url.query or url.fragment or url.username or url.password:
            raise Error("LICENSE_EXCLUDED", "Only public, attribution-free audio records are enabled.", 422)
        rights = {"license": rights["license"], "license_evidence_id": pin,
                  "allowed_uses": ["production", "derivative", "commercial"]}
        name = f"{role}.wav"
        destination = f"audio/{pin}/{name}"
        store = store_from_config(conf)
        query = select(ProductionAssetBinding.library_version_id).where(
            ProductionAssetBinding.job_id == job.id, ProductionAssetBinding.workspace_id == job.workspace_id,
            ProductionAssetBinding.destination == destination)
        with db(conf) as session:
            version = session.scalar(query)
        if not version:
            result = acquisition.fetch(entry["url"], acquisition.FetchPolicy(
                allowed_hosts=frozenset({url.hostname}), allowed_mime=frozenset({"audio/wav"}),
                max_redirects=0, max_bytes=24 * 1024**2))
            try:
                if result.sha256 != entry["sha256"]:
                    raise Error("ARTIFACT_INVALID", "Audio differs from the reviewed recording.", 409)
                manifest = {"kind": "music" if role == "music" else "sound_effect", "name": entry["name"],
                            "components": [{"path": name, "role": "audio", "format": "wav", "sha256": result.sha256}],
                            "rights": rights, "compatibility": {"runtimes": ["any"]},
                            "provenance": {"origin": entry["origin"], "source_url": entry["url"]}}
                with db(conf, write=True) as session, result.path.open("rb") as stream:
                    from ..db import Job

                    lock_row(session, Job, job.id)
                    version = session.scalar(query)
                    if not version:
                        version = library.register_version(session, store, workspace_id=job.workspace_id,
                            owner_id=job.user_id, manifest=manifest, files={name: stream}).id
                        library.bind(session, workspace_id=job.workspace_id, job_id=job.id, version_id=version,
                                     purpose=role, destination=destination)
            finally:
                result.path.unlink(missing_ok=True)
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory, db(conf) as session:
            files = library.materialize(session, store, workspace_id=job.workspace_id, version_ids=[version],
                                        dest=Path(directory))
            if len(files) != 1 or files[0].sha256 != entry["sha256"]:
                raise Error("ARTIFACT_INVALID", "Unexpected audio binding.", 409)
            target = root / "assets" / "audio" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((Path(directory) / files[0].path).read_bytes())
        records.append({"role": role, "sha256": entry["sha256"], "version_id": version, "rights": rights})
    return records
