from typing import Annotated
from urllib.parse import parse_qs, urlencode, urlsplit

from fastapi import Header, Query, Request, Response
from fastapi.responses import RedirectResponse, StreamingResponse
from sqlalchemy import func, insert, literal, or_, select, text

from .contracts import (
    AccountSettingsInput,
    AutopilotInput,
    ConnectionInput,
    CreateProject,
    CreateVideo,
    Error,
    IdeaDiscoveryInput,
    LocalRehearsalInput,
    MemberInput,
    ModelPreferences,
    NotificationPreferences,
    OAuthChannelSelectionInput,
    PaidIntelligenceInput,
    ProductionPresetInput,
    ProjectRenameInput,
    PublicationInput,
    Settings,
    digest,
)
from .db import (
    Account,
    Audit,
    Connection,
    IntelligenceOperation,
    Job,
    JobEvent,
    NotificationRead,
    Project,
    Publication,
    Rule,
    User,
    Workspace,
    db,
    now,
    passwords,
    uid,
)
from .media.voice_audition import voice_audition
from .naming import sanitize_name
from .projections import project_summaries, resolved_display_title
from .projects import apply_project_defaults, project_settings, reference_observations, require_project_budget
from .providers import (
    ProviderError,
    get_coding_driver,
    probe_research_model,
    research_model,
)
from .reference_delivery import reference_delivery_plan
from .skills_registry import curated_skills, resolve_skills
from .storage import decrypt, encrypt
from .usage_analytics import (
    UsageQuery,
    filtered_usage,
    ordered_usage,
    project_settlement_summary,
    reservation_summary,
    usage_csv,
    usage_summary,
)
from .workflow import SENDING, audit, enqueue_publication, model_selection, require_budget, scoped


def register(app, conf, Actor):
    from .api import BASE, ROLES, claims, data, fields, identity, key_required, usage_data

    def rule_data(row):
        return fields(row, "id last_run_at last_result created_at") | row.config

    def project_data(row):
        return project_settings(row).model_dump() | fields(row, "id created_at")

    @app.get(f"{BASE}/projects")
    def list_projects(
        request: Request,
        actor: Actor,
        q: str = "",
        sort: str = "updated_desc",
        limit: int = 60,
        offset: int = 0,
    ):
        with db(conf) as session:
            query = select(Project).where(Project.workspace_id == actor.workspace_id, Project.is_draft.is_(False))
            if q:
                query = query.where(Project.name.icontains(q[:160], autoescape=True))
            total = int(session.scalar(select(func.count()).select_from(query.with_only_columns(Project.id).subquery())) or 0)
            order_map = {
                "updated_desc": (func.coalesce(Project.updated_at, Project.created_at).desc(), Project.id.desc()),
                "created_desc": (Project.created_at.desc(), Project.id),
                "name_asc": (Project.name.asc(), Project.created_at.desc()),
                "name_desc": (Project.name.desc(), Project.created_at.desc()),
            }
            ordering = order_map.get(sort, order_map["updated_desc"])
            eff_offset = max(0, offset)
            eff_limit = max(1, min(limit, 100))
            rows = list(session.scalars(query.order_by(*ordering).offset(eff_offset).limit(eff_limit)))
            return data(
                request,
                project_summaries(session, rows),
                meta={
                    "total": total,
                    "limit": eff_limit,
                    "offset": eff_offset,
                    "has_more": eff_offset + len(rows) < total,
                },
            )

    @app.post(f"{BASE}/voices/local-rehearsal")
    def local_rehearsal(request: Request, actor: Actor, body: LocalRehearsalInput, response: Response):
        from .media.rehearsal import rehearse

        claims(actor, "produce")
        response.headers["Cache-Control"] = "private, no-store"
        return data(request, rehearse(body))

    @app.get(f"{BASE}/voices/{{voice_id}}/preview")
    def audition_voice(actor: Actor, voice_id: str, language: str = "en"):
        return Response(
            voice_audition(voice_id, language),
            media_type="audio/wav",
            headers={"Cache-Control": "private, max-age=3600"},
        )

    @app.get(f"{BASE}/projects/{{identifier}}")
    def get_project(request: Request, actor: Actor, identifier: str):
        with db(conf) as session:
            row = scoped(session, Project, identifier, actor.workspace_id)
            if row.is_draft:
                raise Error("NOT_FOUND", "That item was not found in this workspace.", 404)
            return data(request, project_summaries(session, [row])[0])

    @app.patch(f"{BASE}/projects/{{identifier}}/name")
    def rename_project(request: Request, actor: Actor, identifier: str, body: ProjectRenameInput):
        claims(actor, "produce")
        clean_name = sanitize_name(body.name, max_len=160, field_label="project name")
        with db(conf, write=True) as session:
            row = scoped(session, Project, identifier, actor.workspace_id)
            if row.is_draft:
                raise Error("NOT_FOUND", "That item was not found in this workspace.", 404)
            row.name = clean_name
            row.name_manual = True
            row.updated_at = now()
            audit(session, actor.workspace_id, actor.id, "project.renamed", row.id, name=clean_name)
            return data(request, project_summaries(session, [row])[0])

    @app.patch(f"{BASE}/projects/{{identifier}}")
    def update_project(request: Request, actor: Actor, identifier: str, body: CreateProject):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            row = scoped(session, Project, identifier, actor.workspace_id)
            row.name = body.name
            row.name_manual = True
            row.updated_at = now()
            row.settings = body.model_dump(mode="json", exclude={"name"})
            audit(session, actor.workspace_id, actor.id, "project.updated", row.id)
            return data(request, project_summaries(session, [row])[0])

    @app.post(f"{BASE}/projects", status_code=201)
    def create_project(
        request: Request, actor: Actor, body: CreateProject, idempotency_key: str | None = Header(default=None)
    ):
        claims(actor, "produce")
        key = key_required(idempotency_key)
        fingerprint = digest(body.model_dump(mode="json"))
        with db(conf, write=True) as session:
            row = session.scalar(select(Project).where(Project.workspace_id == actor.workspace_id, Project.creation_key == key))
            if row is None:
                ts = now()
                row = Project(
                    workspace_id=actor.workspace_id, user_id=actor.id, name=body.name, name_manual=True,
                    is_draft=False, settings=body.model_dump(exclude={"name"}),
                    creation_key=key, creation_hash=fingerprint, created_at=ts, updated_at=ts,
                )
                session.add(row)
                session.flush()
                audit(session, actor.workspace_id, actor.id, "project.created", row.id)
            elif row.creation_hash != fingerprint or row.user_id != actor.id:
                raise Error("IDEMPOTENCY_CONFLICT", "This request key has already been used.")
            return data(request, project_summaries(session, [row])[0])

    def pub_data(session, row):
        from .distribution import publication_projection

        account = session.get(Account, row.account_id)
        return fields(
            row,
            "id job_id version_id review_id account_id status scheduled_at remote_post_id remote_url error created_at",
        ) | {
            "platform": account.platform,
            "account_name": account.name,
            "last_error": row.error,
            **(publication_projection(session, conf, row, account) if account else {}),
        }

    def finish_publishing_oauth(request, callback, state, code, cookie, path, platform):
        destination = {"oauth_platform": platform}
        try:
            result = callback(conf, state, code, browser_state=request.cookies.get(cookie))
        except Error as error:
            destination["oauth_error"] = error.code
        else:
            if isinstance(result, dict) and result.get("status") == "selection_required":
                destination["oauth_result"] = "select_channels"
                destination["selection_id"] = result["selection_id"]
            else:
                destination["oauth_result"] = "authorized"
        response = RedirectResponse(
            f"{conf.public_base_url}/connections/social?{urlencode(destination)}", status_code=303,
            headers={"Referrer-Policy": "no-referrer"},
        )
        response.delete_cookie(cookie, path=path)
        return response

    notice_groups = {
        "failures": {"job_failed", "job_blocked", "job_canceled"},
        "approvals": {"ready_for_review"},
        "deliverables": {"narration_ready", "script_ready"},
        "publishing": {"publication_verified", "publication_failed"},
        "budgeting": {"budget_interrupted", "budget_warning"},
    }

    def workspace_notices(workspace):
        return (
            select(JobEvent, Job)
            .join(Job)
            .where(Job.workspace_id == workspace, JobEvent.details["notification_kind"].as_string().is_not(None))
        )

    @app.get(f"{BASE}/notifications")
    def notifications(request: Request, actor: Actor, before: int | None = None):
        with db(conf) as session:
            preferences = NotificationPreferences.model_validate(session.get(User, actor.id).notification_preferences)
            enabled = [kind for group, kinds in notice_groups.items() if getattr(preferences, group) for kind in kinds]
            query = workspace_notices(actor.workspace_id).outerjoin(
                NotificationRead, (NotificationRead.event_id == JobEvent.id) & (NotificationRead.user_id == actor.id),
            ).where(
                or_(NotificationRead.event_id.is_(None), NotificationRead.dismissed.is_(False)),
                JobEvent.details["notification_kind"].as_string().in_(enabled),
            ).add_columns(NotificationRead.event_id)
            if before is not None:
                query = query.where(JobEvent.id < before)
            rows = session.execute(query.order_by(JobEvent.id.desc()).limit(100))
            action_kinds = {"ready_for_review", "job_failed", "job_blocked", "budget_interrupted", "publication_failed"}
            deduped = []
            seen_keys: dict[tuple[str, str, str], int] = {}
            for event, job, seen in rows:
                kind = str(event.details["notification_kind"])
                dedup_key = (job.id, kind, event.message)
                if dedup_key in seen_keys:
                    idx = seen_keys[dedup_key]
                    deduped[idx]["grouped_count"] += 1
                    continue
                v_title = resolved_display_title(job)
                seen_keys[dedup_key] = len(deduped)
                deduped.append(
                    fields(event, "id job_id message created_at")
                    | {
                        "kind": kind,
                        "category": "needs_action" if kind in action_kinds else "updates",
                        "title": v_title,
                        "video_title": v_title,
                        "artifact_id": event.details.get("artifact_id"),
                        "read": seen is not None,
                        "grouped_count": 1,
                    }
                )
                if len(deduped) >= 50:
                    break
            return data(request, deduped)

    @app.put(f"{BASE}/notifications/{{identifier}}/read")
    @app.put(f"{BASE}/notifications/{{identifier}}/dismiss")
    def mark_notification_read(request: Request, actor: Actor, identifier: int):
        with db(conf, write=True) as session:
            if session.scalar(workspace_notices(actor.workspace_id).where(JobEvent.id == identifier)) is None:
                raise Error("NOT_FOUND", "Notification unavailable.", 404)
            receipt = session.get(NotificationRead, (actor.id, identifier))
            if receipt is None:
                receipt = NotificationRead(user_id=actor.id, event_id=identifier)
                session.add(receipt)
            if request.url.path.endswith("/dismiss"):
                receipt.dismissed = True
            return data(request, {"read": True})

    @app.put(f"{BASE}/notifications/read-all")
    def mark_all_notifications_read(request: Request, actor: Actor):
        with db(conf, write=True) as session:
            pending = workspace_notices(actor.workspace_id).with_only_columns(literal(actor.id), JobEvent.id).where(
                ~select(NotificationRead.event_id).where(
                    NotificationRead.user_id == actor.id, NotificationRead.event_id == JobEvent.id,
                ).exists()
            )
            session.execute(insert(NotificationRead).from_select(["user_id", "event_id"], pending))
            return data(request, {"read": True})

    @app.get(f"{BASE}/notification-preferences")
    def notification_preferences(request: Request, actor: Actor):
        with db(conf) as session:
            settings = NotificationPreferences.model_validate(session.get(User, actor.id).notification_preferences)
            return data(request, settings.model_dump())

    @app.put(f"{BASE}/notification-preferences")
    def save_notification_preferences(request: Request, actor: Actor, body: NotificationPreferences):
        with db(conf, write=True) as session:
            payload = body.model_dump()
            session.get(User, actor.id).notification_preferences = payload
            return data(request, payload)

    @app.get(f"{BASE}/providers")
    def providers(request: Request, actor: Actor):
        from .connections import capability_list

        with db(conf) as session:
            return data(request, capability_list(session, conf, actor.workspace_id))

    @app.get(f"{BASE}/skills")
    def list_skills(request: Request, actor: Actor):
        if not any("produce" in ROLES.get(role, ()) for role in actor.roles):
            from .agents.registry import list_registered_skills

            return data(request, list_registered_skills())
        with db(conf) as session:
            from .skills_service import list_workspace_skills

            lib = list_workspace_skills(session, workspace_id=actor.workspace_id, user_id=actor.id)
        merged = list(curated_skills())
        for pkg in lib["my_skills"] + lib["team_skills"]:
            if pkg["status"] != "active" or not pkg.get("active_version"):
                continue
            ver = pkg["active_version"]
            if ver["approval_status"] != "approved":
                continue
            merged.append(
                {
                    "id": pkg["id"],
                    "slug": pkg["slug"],
                    "name": pkg["name"],
                    "description": pkg["description"],
                    "version": ver["version_label"],
                    "sha256": ver["package_sha256"],
                    "publisher": "Team Library" if pkg["scope"] == "team" else "Personal Skill",
                    "trust": pkg["scope"],
                    "compatible_providers": ver["compatible_providers"],
                    "permissions": [],
                }
            )
        return data(request, merged)

    @app.post(f"{BASE}/videos/preflight")
    def video_preflight(request: Request, actor: Actor, body: CreateVideo):
        from .agents.model_policy import resolve_agent_model_policy
        from .connections import resolve, styles
        from .spending import require_remote
        from .story import rate

        claims(actor, "produce")
        require_remote()
        with db(conf) as session:
            project = scoped(session, Project, body.project_id, actor.workspace_id) if body.project_id else None
            draft = scoped(session, Project, body.draft_id, actor.workspace_id) if body.draft_id else None
            if draft is not None and (not draft.is_draft or draft.user_id != actor.id):
                raise Error("NOT_FOUND", "That draft session was not found.", 404)
            references = reference_observations(session, project, body.reference_asset_ids, draft=draft)
            body = apply_project_defaults(body, project)
            require_budget(session, actor.workspace_id, body.generation.max_cost)
            require_project_budget(session, project, body.generation.max_cost)
            selected = model_selection(session, actor.workspace_id, body.model_dump(mode="json"))
            settings = Settings.model_validate(session.get(Workspace, actor.workspace_id).settings)
            engine = body.execution.workflow_engine if body.execution else settings.default_workflow_engine
            resolve_skills(body.skill_ids, selected["stage2"]["provider"], session=session, workspace_id=actor.workspace_id, actor_id=actor.id)
            for identifier in body.stage3.destination_account_ids:
                if scoped(session, Account, identifier, actor.workspace_id).status != "ready":
                    raise Error("ACCOUNT_NOT_READY", "Reconnect the selected publishing destination before continuing.", 422)
            creative, _, creative_credentials = resolve(
                session, conf, actor.workspace_id, selected["stage1"], "research",
            )
            coding, _, coding_credentials = resolve(
                session, conf, actor.workspace_id, selected["stage2"], "production",
            )
            reference_choice = None
            if references and engine == "langgraph_v1":
                try:
                    reference_choice = resolve_agent_model_policy(
                        stage1_selection=selected["stage1"], stage2_selection=selected["stage2"],
                        workspace_policy=settings.agent_model_policy.model_dump(mode="json") if settings.agent_model_policy else None,
                        job_policy=body.agent_model_policy.model_dump(mode="json") if body.agent_model_policy else None,
                    )["reference_continuity"]
                except ProviderError as error:
                    raise Error(error.code, str(error), 422) from None
        try:
            model = research_model(
                creative, creative_credentials, selected["stage1"]["model"], selected["stage1"]["reasoning_effort"],
            )
            prices = rate(model)
            probe_research_model(creative, creative_credentials, model)
            if selected["stage2"]["model"]:
                coding_credentials = coding_credentials | {"model": selected["stage2"]["model"]}
            driver = get_coding_driver(coding)
            managed_model = driver.probe(coding_credentials)["models"][0]
            driver.validate_model(managed_model, selected["stage2"].get("reasoning_effort"))
            delivery_provider, delivery_model = creative, model
            if reference_choice:
                with db(conf) as session:
                    delivery_provider, _, credentials = resolve(
                        session, conf, actor.workspace_id, reference_choice, "research",
                    )
                delivery_model = research_model(
                    delivery_provider, credentials, reference_choice["model"], reference_choice["reasoning_effort"],
                )
        except ProviderError as error:
            missing_model = error.code == "REMOTE_SESSION_LOST"
            message = "The managed model or a configured provider resource is unavailable." if missing_model else str(error)
            raise Error("MODEL_OR_RESOURCE_UNAVAILABLE" if missing_model else error.code, message, 422) from None
        if not any(style["id"] == body.style_id and style["status"] == "ready" for style in styles()):
            raise Error("RUNTIME_NOT_READY", "The selected style requires a ready source-executing renderer.", 503)
        return data(request, {
            "stage1": {"provider": creative, "model": model, "reasoning_effort": selected["stage1"]["reasoning_effort"]},
            "stage2": {"provider": coding, "model": managed_model, "reasoning_effort": selected["stage2"].get("reasoning_effort")},
            "job_budget_usd": body.generation.max_cost,
            "reference_delivery": reference_delivery_plan(
                references, delivery_provider, delivery_model,
                body.reference_vision or bool(engine == "langgraph_v1" and body.execution and body.execution.reference_vision),
                video_frame_consent=bool(body.execution and body.execution.workflow_engine == "langgraph_v1"
                                         and body.execution.reference_video_frames),
            ),
            "research_standard_rates_usd_per_million": {"input": prices[0], "output": prices[1]} if prices else None,
        })

    @app.get(f"{BASE}/model-preferences")
    def model_preferences(request: Request, actor: Actor):
        with db(conf) as session:
            settings = session.get(Workspace, actor.workspace_id).settings
            return data(request, ModelPreferences.model_validate(settings.get("model_preferences", {})).model_dump())

    @app.put(f"{BASE}/model-preferences")
    def save_model_preferences(request: Request, actor: Actor, body: ModelPreferences):
        claims(actor, "admin")
        try:
            if body.stage1:
                research_model(body.stage1.provider, {}, body.stage1.model, body.stage1.reasoning_effort)
            if body.stage2 and body.stage2.reasoning_effort is not None:
                get_coding_driver(body.stage2.provider).validate_model(body.stage2.model, body.stage2.reasoning_effort)
        except ProviderError as error:
            raise Error(error.code, str(error), 422) from None
        payload = body.model_dump()
        with db(conf, write=True) as session:
            workspace = session.get(Workspace, actor.workspace_id)
            workspace.settings = workspace.settings | {"model_preferences": payload}
            audit(session, workspace.id, actor.id, "model_preferences.updated", workspace.id)
            return data(request, payload)

    @app.get(f"{BASE}/production-presets")
    def production_presets(request: Request, actor: Actor):
        claims(actor, "produce")
        with db(conf) as session:
            presets = session.get(Workspace, actor.workspace_id).settings.get("production_presets", {})
            return data(request, [{"id": identifier} | preset for identifier, preset in presets.items()])

    @app.post(f"{BASE}/production-presets", status_code=201)
    def save_production_preset(request: Request, actor: Actor, body: ProductionPresetInput):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            workspace = session.get(Workspace, actor.workspace_id)
            presets = workspace.settings.get("production_presets", {})
            if any(preset["name"].casefold() == body.name.casefold() for preset in presets.values()):
                raise Error("PRESET_NAME_IN_USE", "A production preset already uses this name.")
            video = body.video.model_dump(mode="json") | {
                "topic": None, "brief": "", "auto_rule_id": None, "entry_mode": "manual",
            }
            video["stage1"]["connection_id"] = None
            video["stage2"]["connection_id"] = None
            video["stage3"]["destination_account_ids"] = []
            identifier = uid()
            preset = {"name": body.name, "video": video}
            workspace.settings = workspace.settings | {"production_presets": presets | {identifier: preset}}
            audit(session, workspace.id, actor.id, "production_preset.saved", identifier)
            return data(request, {"id": identifier} | preset)

    @app.get(f"{BASE}/connections")
    def connections(request: Request, actor: Actor):
        claims(actor, "admin")
        with db(conf) as session:
            items = session.scalars(select(Connection).where(Connection.workspace_id == actor.workspace_id))
            return data(request, [fields(row, "id provider_id") | row.capabilities for row in items])

    @app.post(f"{BASE}/connections")
    def connection(request: Request, actor: Actor, body: ConnectionInput):
        claims(actor, "admin")
        with db(conf, write=True) as session:
            row = session.scalar(
                select(Connection).where(
                    Connection.workspace_id == actor.workspace_id, Connection.provider_id == body.provider_id
                )
            )
            if not row:
                row = Connection(workspace_id=actor.workspace_id, provider_id=body.provider_id)
                session.add(row)
            credentials = body.credentials.copy()
            if row.encrypted and "model" not in credentials:
                previous_model = decrypt(conf, row.encrypted).get("model")
                if previous_model:
                    credentials["model"] = previous_model
            row.encrypted = encrypt(conf, credentials)
            row.capabilities = {"status": "untested", "reason": "Run the connection test."}
            session.flush()
            audit(session, actor.workspace_id, actor.id, "connection.saved", row.id)
            return data(request, fields(row, "id provider_id") | row.capabilities)

    @app.post(f"{BASE}/connections/{{identifier}}/test")
    def test_connection(request: Request, actor: Actor, identifier: str):
        from .connections import probe_connection

        claims(actor, "admin")
        return data(request, probe_connection(conf, actor.workspace_id, actor.id, identifier))

    @app.delete(f"{BASE}/connections/{{identifier}}")
    def remove_connection(request: Request, actor: Actor, identifier: str):
        claims(actor, "admin")
        with db(conf, write=True) as session:
            row = scoped(session, Connection, identifier, actor.workspace_id)
            session.delete(row)
            audit(session, actor.workspace_id, actor.id, "connection.removed", row.id)
            return data(request, {"disconnected": True})

    @app.get(f"{BASE}/templates")
    def templates(request: Request, actor: Actor):
        from .connections import styles

        return data(request, styles())

    @app.post(f"{BASE}/intelligence/operations", status_code=202)
    def start_paid_intelligence(
        request: Request, actor: Actor, body: PaidIntelligenceInput, idempotency_key: str | None = Header(default=None),
    ):
        from .paid_intelligence import enqueue as enqueue_intelligence
        from .paid_intelligence import view

        claims(actor, "produce")
        with db(conf, write=True) as session:
            operation = enqueue_intelligence(session, conf, actor, body, key_required(idempotency_key))
            return data(request, view(session, operation))

    @app.get(f"{BASE}/intelligence/operations/{{identifier}}")
    def get_paid_intelligence(request: Request, actor: Actor, identifier: str):
        from .paid_intelligence import owned, view

        claims(actor, "produce")
        with db(conf) as session:
            return data(request, view(session, owned(session, actor, identifier)))

    @app.post(f"{BASE}/intelligence/operations/{{identifier}}/cancel")
    def cancel_paid_intelligence(request: Request, actor: Actor, identifier: str):
        from .paid_intelligence import cancel, view

        claims(actor, "produce")
        with db(conf, write=True) as session:
            return data(request, view(session, cancel(session, actor, identifier)))

    @app.post(f"{BASE}/intelligence/operations/{{identifier}}/apply-reference")
    def apply_reference_intelligence(request: Request, actor: Actor, identifier: str):
        from .paid_intelligence import owned
        from .reference_intelligence import apply_analysis

        claims(actor, "produce")
        with db(conf, write=True) as session:
            operation = owned(session, actor, identifier, lock=True)
            return data(request, apply_analysis(session, actor, operation))

    @app.post(f"{BASE}/autopilot/discover", status_code=202)
    def discover(request: Request, actor: Actor, body: IdeaDiscoveryInput, idempotency_key: str | None = Header(default=None)):
        from .intelligence import discovery_view, enqueue_discovery

        claims(actor, "produce")
        with db(conf, write=True) as session:
            row = enqueue_discovery(session, actor, body, key_required(idempotency_key))
            return data(request, discovery_view(row))

    @app.get(f"{BASE}/autopilot/discover/{{identifier}}")
    def get_discovery(request: Request, actor: Actor, identifier: str):
        from .intelligence import discovery_view

        claims(actor, "produce")
        with db(conf) as session:
            row = scoped(session, IntelligenceOperation, identifier, actor.workspace_id)
            if row.requested_by != actor.id or row.operation_type != "idea_discovery":
                raise Error("NOT_FOUND", "Discovery request not found.", 404)
            return data(request, discovery_view(row))

    @app.post(f"{BASE}/autopilot/discover/{{identifier}}/cancel")
    def cancel_discovery_request(request: Request, actor: Actor, identifier: str):
        from .intelligence import cancel_discovery, discovery_view

        claims(actor, "produce")
        with db(conf, write=True) as session:
            return data(request, discovery_view(cancel_discovery(session, actor, identifier)))

    @app.get(f"{BASE}/autopilot/rules")
    def rules(request: Request, actor: Actor):
        claims(actor, "produce")
        with db(conf) as session:
            rows = session.scalars(select(Rule).where(Rule.workspace_id == actor.workspace_id))
            return data(request, [rule_data(row) for row in rows])

    @app.post(f"{BASE}/autopilot/rules", status_code=201)
    @app.patch(f"{BASE}/autopilot/rules/{{identifier}}")
    def save_rule(request: Request, actor: Actor, body: AutopilotInput, identifier: str | None = None):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            row = (
                scoped(session, Rule, identifier, actor.workspace_id)
                if identifier
                else Rule(workspace_id=actor.workspace_id, user_id=actor.id)
            )
            row.config = body.model_dump(mode="json")
            session.add(row)
            session.flush()
            audit(session, actor.workspace_id, actor.id, "rule.saved", row.id)
            return data(request, rule_data(row))

    @app.post(f"{BASE}/autopilot/rules/{{identifier}}/pause")
    def pause(request: Request, actor: Actor, identifier: str):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            row = scoped(session, Rule, identifier, actor.workspace_id)
            row.config = row.config | {"enabled": False}
            audit(session, actor.workspace_id, actor.id, "rule.paused", row.id)
            return data(request, rule_data(row))

    @app.post(f"{BASE}/autopilot/rules/{{identifier}}/trigger", status_code=202)
    def trigger(request: Request, actor: Actor, identifier: str, idempotency_key: str | None = Header(default=None)):
        from .autopilot import enqueue_rule

        claims(actor, "produce")
        with db(conf, write=True) as session:
            row = scoped(session, Rule, identifier, actor.workspace_id)
            item = enqueue_rule(session, row, actor.id, key_required(idempotency_key), conf=conf)
            return data(request, {"job_id": item.id})

    @app.post(f"{BASE}/autopilot/rules/{{identifier}}/dry-run")
    def dry_run(request: Request, actor: Actor, identifier: str):
        from .autopilot import ranked_topics

        claims(actor, "produce")
        with db(conf) as session:
            row = scoped(session, Rule, identifier, actor.workspace_id)
            config = AutopilotInput.model_validate(row.config)
        return data(request, ranked_topics(config))

    @app.get(f"{BASE}/publish-accounts")
    def accounts(request: Request, actor: Actor):
        from .scheduling import get_global_schedules

        with db(conf) as session:
            schedules = get_global_schedules(session, actor.workspace_id)
            rows = session.scalars(select(Account).where(Account.workspace_id == actor.workspace_id))
            return data(
                request,
                [
                    fields(
                        row,
                        "id platform name status remote_account_id oauth_grant_id daily_publish_cap default_format account_metadata last_verified_at",
                    )
                    | {
                        "assigned_schedules": {
                            "shorts": schedules["shorts"],
                            "long_form": schedules["long_form"],
                        }
                    }
                    for row in rows
                ],
            )

    @app.patch(f"{BASE}/publish-accounts/{{identifier}}")
    def update_publish_account(request: Request, actor: Actor, identifier: str, body: AccountSettingsInput):
        claims(actor, "admin")
        with db(conf, write=True) as session:
            row = scoped(session, Account, identifier, actor.workspace_id)
            if "daily_publish_cap" in body.model_fields_set:
                row.daily_publish_cap = body.daily_publish_cap
            if "default_format" in body.model_fields_set:
                row.default_format = body.default_format
            audit(session, actor.workspace_id, actor.id, "publish_account.updated", row.id)
            return data(
                request,
                fields(
                    row,
                    "id platform name status remote_account_id oauth_grant_id daily_publish_cap default_format account_metadata last_verified_at",
                ),
            )

    @app.get(f"{BASE}/publish-accounts/youtube/pending")
    def youtube_pending_channels(request: Request, actor: Actor, selection_id: str = ""):
        from .youtube import list_pending_channels

        claims(actor, "admin")
        return data(request, list_pending_channels(conf, actor, selection_id))

    @app.post(f"{BASE}/publish-accounts/youtube/select")
    def youtube_select_channels(request: Request, actor: Actor, body: OAuthChannelSelectionInput):
        from .youtube import connect_selected_channels

        claims(actor, "admin")
        return data(request, connect_selected_channels(conf, actor, body.selection_id, body.channel_ids))

    @app.post(f"{BASE}/publish-accounts/youtube/connect")
    def youtube_connect(request: Request, actor: Actor, response: Response):
        from .youtube import CALLBACK_PATH, STATE_COOKIE, authorize

        claims(actor, "admin")
        url = authorize(conf, actor)
        nonce = parse_qs(urlsplit(url).query)["state"][0]
        response.set_cookie(
            STATE_COOKIE,
            nonce,
            max_age=600,
            path=CALLBACK_PATH,
            secure=conf.secure_cookie,
            httponly=True,
            samesite="lax",
        )
        return data(request, {"authorization_url": url})

    @app.get(f"{BASE}/publish-accounts/youtube/callback")
    def youtube_callback(request: Request, state: str = "", code: str = ""):
        from .youtube import CALLBACK_PATH, STATE_COOKIE, callback

        return finish_publishing_oauth(request, callback, state, code, STATE_COOKIE, CALLBACK_PATH, "youtube")

    @app.post(f"{BASE}/publish-accounts/instagram/connect")
    def instagram_connect(request: Request, actor: Actor, response: Response):
        from .instagram import CALLBACK_PATH, STATE_COOKIE, authorize

        claims(actor, "admin")
        url = authorize(conf, actor)
        nonce = parse_qs(urlsplit(url).query)["state"][0]
        response.set_cookie(
            STATE_COOKIE,
            nonce,
            max_age=600,
            path=CALLBACK_PATH,
            secure=conf.secure_cookie,
            httponly=True,
            samesite="lax",
        )
        return data(request, {"authorization_url": url})

    @app.get(f"{BASE}/publish-accounts/instagram/callback")
    def instagram_callback(request: Request, state: str = "", code: str = ""):
        from .instagram import CALLBACK_PATH, STATE_COOKIE, callback

        return finish_publishing_oauth(request, callback, state, code, STATE_COOKIE, CALLBACK_PATH, "instagram")

    @app.get(f"{BASE}/publications/{{identifier}}/media")
    def instagram_publication_media(identifier: str, token: str):
        from fastapi.responses import FileResponse

        from .instagram import publication_media

        path = publication_media(conf, identifier, token)
        return FileResponse(path, media_type="video/mp4", filename="video.mp4")

    @app.delete(f"{BASE}/publish-accounts/{{identifier}}")
    def disconnect(request: Request, actor: Actor, identifier: str):
        claims(actor, "admin")
        with db(conf, write=True) as session:
            row = scoped(session, Account, identifier, actor.workspace_id)
            if session.scalar(
                select(Publication.id).where(Publication.account_id == row.id, Publication.status.in_(SENDING)).limit(1)
            ):
                raise Error("RELEASE_IN_PROGRESS", "Reconcile the active release before disconnecting its account.")
            row.status, row.encrypted = "disconnected", ""
            audit(session, actor.workspace_id, actor.id, "publish_account.disconnected", row.id)
            return data(request, {"disconnected": True})

    @app.get(f"{BASE}/publications")
    def publications(request: Request, actor: Actor, limit: int = 60):
        with db(conf) as session:
            query = (
                select(Publication)
                .where(Publication.workspace_id == actor.workspace_id)
                .order_by(Publication.created_at.desc())
                .limit(max(1, min(limit, 100)))
            )
            return data(request, [pub_data(session, row) for row in session.scalars(query)])

    @app.post(f"{BASE}/publications", status_code=202)
    def publish(
        request: Request, actor: Actor, body: PublicationInput, idempotency_key: str | None = Header(default=None)
    ):
        claims(actor, "publish")
        with db(conf, write=True) as session:
            item = enqueue_publication(session, conf, actor, body, key_required(idempotency_key))
            return data(request, pub_data(session, item))

    @app.post(f"{BASE}/publications/{{identifier}}/retry")
    def retry_publication(request: Request, actor: Actor, identifier: str):
        from .publication_policy import retry_publication as resume_release

        claims(actor, "publish")
        with db(conf, write=True) as session:
            row = scoped(session, Publication, identifier, actor.workspace_id)
            account = scoped(session, Account, row.account_id, actor.workspace_id)
            row = resume_release(session, conf, row, account.platform)
            return data(request, pub_data(session, row))

    @app.get(f"{BASE}/settings")
    def settings(request: Request, actor: Actor):
        claims(actor, "admin")
        with db(conf) as session:
            return data(request, session.get(Workspace, actor.workspace_id).settings)

    @app.patch(f"{BASE}/settings")
    def update_settings(request: Request, actor: Actor, body: Settings):
        claims(actor, "admin")
        with db(conf, write=True) as session:
            workspace = session.get(Workspace, actor.workspace_id)
            workspace.settings = workspace.settings | body.model_dump(
                exclude={
                    "model_preferences",
                    "production_presets",
                    "speech_defaults",
                    "speaker_cast_defaults",
                    "favorite_voices",
                    *({"rollout_controls"} if "rollout_controls" not in body.model_fields_set else set()),
                }
            )
            audit(session, workspace.id, actor.id, "settings.updated", workspace.id)
            return data(request, workspace.settings)

    @app.get(f"{BASE}/settings/members")
    def list_members(request: Request, actor: Actor):
        claims(actor, "admin")
        with db(conf) as session:
            rows = session.scalars(
                select(User).where(User.workspace_id == actor.workspace_id).order_by(User.email.asc())
            )
            return data(request, [identity(session, row) for row in rows])

    @app.post(f"{BASE}/settings/members", status_code=201)
    def add_member(request: Request, actor: Actor, body: MemberInput):
        claims(actor, "admin")
        with db(conf, write=True) as session:
            email = body.email.lower()
            if session.scalar(select(User).where(User.workspace_id == actor.workspace_id, User.email == email)):
                raise Error("MEMBER_EXISTS", "This person already belongs to the workspace.")
            row = User(
                workspace_id=actor.workspace_id,
                email=email,
                password_hash=passwords.hash(body.password),
                roles=sorted(set(body.roles)),
            )
            session.add(row)
            session.flush()
            audit(session, actor.workspace_id, actor.id, "member.added", row.id)
            return data(request, identity(session, row))

    @app.get(f"{BASE}/usage")
    def usage(request: Request, actor: Actor, filters: Annotated[UsageQuery, Query()]):
        claims(actor, "admin")
        scope = filtered_usage(actor.workspace_id, filters)
        ordered = ordered_usage(scope, filters.sort)
        with db(conf) as session:
            if session.bind.dialect.name == "postgresql":
                session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            else:
                session.execute(text("BEGIN"))
            project = scoped(session, Project, filters.project_id, actor.workspace_id) if filters.project_id else None
            if filters.job_id:
                job = scoped(session, Job, filters.job_id, actor.workspace_id)
                if project is not None and job.project_id != project.id:
                    raise Error("NOT_FOUND", "That job does not belong to this project.", 404)
            if filters.format == "csv":
                def export_rows():
                    with db(conf) as export_session:
                        yield from usage_csv(export_session.execute(ordered.execution_options(yield_per=200)))

                return StreamingResponse(
                    export_rows(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="avs-usage.csv"'}
                )
            summary = usage_summary(session, scope, filters.group_by)
            rows = session.execute(ordered.offset(filters.offset).limit(filters.limit))
            return data(
                request,
                {
                    "records": [
                        usage_data(row) | {"project_id": project_id, "job_status": status, "topic": topic,
                                           "project_name": project_name}
                        for row, project_id, status, topic, project_name in rows
                    ],
                    "summary": summary,
                    "page": {"offset": filters.offset, "limit": filters.limit, "total": summary["records"]},
                    "reservation": reservation_summary(session, actor.workspace_id, project),
                    "settlement": project_settlement_summary(session, actor.workspace_id, project),
                    "currency": "USD",
                    "limits": session.get(Workspace, actor.workspace_id).settings,
                },
            )

    @app.get(f"{BASE}/audit")
    def logs(request: Request, actor: Actor):
        claims(actor, "admin")
        with db(conf) as session:
            rows = session.scalars(
                select(Audit).where(Audit.workspace_id == actor.workspace_id).order_by(Audit.id.desc()).limit(100)
            )
            return data(request, [fields(row, "id actor_id action subject details created_at") for row in rows])
