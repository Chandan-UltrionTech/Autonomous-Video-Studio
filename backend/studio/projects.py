"""Project settings, draft lifecycle, and queue admission checks shared by production entry points."""

from sqlalchemy import case, delete, func, select

from .contracts import CreateProject, Error
from .db import Job, MediaAsset, Project, Usage, now
from .naming import derive_project_name


def project_settings(project: Project) -> CreateProject:
    return CreateProject.model_validate({"name": project.name, **project.settings})


def apply_project_defaults(request, project):
    if project is None or getattr(project, "is_draft", False):
        return request
    settings = project_settings(project)
    defaults = {
        key: getattr(settings, key)
        for key in ("brief", "audience", "language", "style_id", "voice_config", "speaker_cast")
        if key not in request.model_fields_set and getattr(settings, key) is not None
    }
    return request.model_copy(update=defaults)


def observed_details(asset):
    return {key: value for key, value in asset.details.items() if key != "interpretation_revisions"}


def interpretation_history(asset):
    return asset.details.get("interpretation_revisions", [])


def reference_snapshot(asset):
    history = interpretation_history(asset)
    current = history[-1] if history else None
    if current and current.get("decision") == "accepted":
        bound_sha = (current.get("semantic") or {}).get("asset_sha256")
        if bound_sha and bound_sha != asset.sha256:
            current = None
    details = observed_details(asset)
    catalog_prov = details.get("catalog_provenance") if isinstance(details, dict) else None
    return {
        "asset_id": asset.id,
        "role": asset.role,
        "sha256": asset.sha256,
        "mime": asset.mime,
        "bytes": asset.size,
        "rights": asset.rights,
        "observed": details,
        "use": "audio_inspiration" if asset.mime == "audio/wav" else "visual_inspiration",
        **({"provenance": catalog_prov} if isinstance(catalog_prov, dict) else {}),
        **({"interpretation": current} if current and current["decision"] == "accepted" else {}),
    }


def reference_observations(session, project, identifiers, *, draft=None):
    if not identifiers:
        return []
    allowed_projects = [p.id for p in (project, draft) if p is not None]
    if not allowed_projects:
        raise Error("NOT_FOUND", "A selected reference was not found in this project or draft.", 404)
    rows = session.scalars(
        select(MediaAsset).where(MediaAsset.project_id.in_(allowed_projects), MediaAsset.id.in_(identifiers))
    )
    found = {asset.id: asset for asset in rows}
    if len(found) != len(identifiers):
        raise Error("NOT_FOUND", "A selected reference was not found in this project.", 404)
    return [reference_snapshot(found[identifier]) for identifier in identifiers]


def require_project_budget(session, project, cost):
    if project is None or (limit := project.settings.get("budget_cents")) is None:
        return
    jobs = select(Job.id).where(Job.project_id == project.id, Job.workspace_id == project.workspace_id)
    costs = (
        select(Usage.job_id, func.sum(Usage.amount).label("amount"))
        .where(
            Usage.workspace_id == project.workspace_id,
            Usage.job_id.in_(jobs),
            Usage.basis.in_(("observed", "provider_reported")),
        )
        .group_by(Usage.job_id)
        .subquery()
    )
    exposure = case((costs.c.amount > Job.reserved, costs.c.amount), else_=Job.reserved)
    committed = session.scalar(
        select(func.coalesce(func.sum(exposure), 0))
        .outerjoin(costs, Job.id == costs.c.job_id)
        .where(Job.project_id == project.id, Job.workspace_id == project.workspace_id)
    )
    if round((committed + cost) * 100, 8) > limit:
        raise Error("PROJECT_BUDGET_EXCEEDED", "The requested budget exceeds this project's remaining reservation.")


def _standalone_settings(request) -> dict:
    settings = {
        "brief": request.brief,
        "audience": request.audience,
        "language": request.language or "en",
        "style_id": request.style_id,
    }
    if getattr(request, "voice_config", None) is not None:
        settings["voice_config"] = request.voice_config.model_dump(mode="json")
    if getattr(request, "speaker_cast", None) is not None:
        settings["speaker_cast"] = {k: v.model_dump(mode="json") for k, v in request.speaker_cast.items()}
    return settings


def standalone_project(workspace, user, request):
    name, manual = derive_project_name(
        explicit_name=None,
        topic=request.topic,
        brief=request.brief,
    )
    ts = now()
    return Project(
        workspace_id=workspace,
        user_id=user,
        name=name,
        name_manual=manual,
        is_draft=False,
        settings=_standalone_settings(request),
        created_at=ts,
        updated_at=ts,
    )


def promote_or_attach_draft(session, *, workspace: str, user: str, request, project: Project | None, draft: Project):
    """Promote a user's draft project or atomically move its selected assets to an existing project."""
    if draft.workspace_id != workspace or draft.user_id != user or not draft.is_draft:
        raise Error("NOT_FOUND", "That draft session was not found.", 404)
    if draft.draft_expires_at and draft.draft_expires_at <= now():
        raise Error("DRAFT_EXPIRED", "Your reference draft session expired. Upload references again.", 410)

    if project is None or project.id == draft.id:
        name, manual = derive_project_name(
            explicit_name=getattr(request, "title", None),
            topic=request.topic,
            brief=request.brief,
            created_at=draft.created_at,
        )
        draft.name = name
        draft.name_manual = manual
        draft.is_draft = False
        draft.draft_expires_at = None
        draft.settings = _standalone_settings(request)
        draft.updated_at = now()
        session.flush()
        return draft, list(request.reference_asset_ids)

    resolved_ids: list[str] = []
    for asset_id in request.reference_asset_ids:
        asset = session.get(MediaAsset, asset_id)
        if asset is None:
            raise Error("NOT_FOUND", "A selected reference was not found.", 404)
        if asset.project_id == project.id:
            resolved_ids.append(asset.id)
            continue
        if asset.project_id != draft.id:
            raise Error("NOT_FOUND", "A selected reference was not found in this draft.", 404)
        existing = session.scalar(
            select(MediaAsset).where(
                MediaAsset.project_id == project.id,
                MediaAsset.source_sha256 == asset.source_sha256,
                MediaAsset.role == asset.role,
            )
        )
        if existing is not None:
            resolved_ids.append(existing.id)
        else:
            asset.project_id = project.id
            resolved_ids.append(asset.id)
    project.updated_at = now()
    session.flush()
    return project, resolved_ids


def cleanup_expired_drafts(session, *, current_ts: str | None = None) -> int:
    """Delete unreferenced expired draft projects and their unattached MediaAsset rows."""
    ts = current_ts or now()
    expired = list(
        session.scalars(
            select(Project).where(
                Project.is_draft.is_(True),
                Project.draft_expires_at.is_not(None),
                Project.draft_expires_at <= ts,
            )
        )
    )
    removed = 0
    for draft in expired:
        has_job = session.scalar(select(Job.id).where(Job.project_id == draft.id).limit(1))
        if has_job is not None:
            continue
        session.execute(delete(MediaAsset).where(MediaAsset.project_id == draft.id))
        session.delete(draft)
        removed += 1
    return removed
