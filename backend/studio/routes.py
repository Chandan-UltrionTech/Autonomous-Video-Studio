from urllib.parse import parse_qs, urlencode, urlsplit

from fastapi import Header, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import insert, literal, or_, select

from .contracts import (
    AutopilotInput,
    ConnectionInput,
    CreateVideo,
    Error,
    MemberInput,
    ModelPreferences,
    NotificationPreferences,
    ProductionPresetInput,
    PublicationInput,
    Settings,
)
from .db import (
    Account,
    Audit,
    Connection,
    Job,
    JobEvent,
    NotificationRead,
    Publication,
    Rule,
    Usage,
    User,
    Workspace,
    db,
    now,
    passwords,
    uid,
)
from .providers import ProviderError, probe_access, probe_research_model, research_model, validate_managed_effort
from .storage import decrypt, encrypt
from .workflow import SENDING, audit, enqueue_publication, model_selection, require_budget, scoped


def register(app, conf, Actor):
    from .api import BASE, claims, data, fields, identity, key_required, usage_data

    def rule_data(row):
        return fields(row, "id last_run_at last_result created_at") | row.config

    def pub_data(session, row):
        account = session.get(Account, row.account_id)
        return fields(
            row,
            "id job_id version_id review_id account_id status scheduled_at remote_post_id remote_url error created_at",
        ) | {
            "platform": account.platform,
            "account_name": account.name,
            "last_error": row.error,
        }

    def finish_publishing_oauth(request, callback, state, code, cookie, path, platform):
        destination = {"oauth_platform": platform}
        try:
            callback(conf, state, code, browser_state=request.cookies.get(cookie))
        except Error as error:
            destination["oauth_error"] = error.code
        else:
            destination["oauth_result"] = "authorized"
        response = RedirectResponse(
            f"{conf.public_base_url}/publishing?{urlencode(destination)}", status_code=303,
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
            rows = session.execute(query.order_by(JobEvent.id.desc()).limit(50))
            return data(request, [
                fields(event, "id job_id message created_at") | {
                    "kind": event.details["notification_kind"], "title": job.topic or "Video job",
                    "artifact_id": event.details.get("artifact_id"), "read": seen is not None,
                }
                for event, job, seen in rows
            ])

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

    @app.post(f"{BASE}/videos/preflight")
    def video_preflight(request: Request, actor: Actor, body: CreateVideo):
        from .connections import resolve, styles
        from .story import rate

        claims(actor, "produce")
        with db(conf) as session:
            require_budget(session, actor.workspace_id, body.generation.max_cost)
            selected = model_selection(session, actor.workspace_id, body.model_dump(mode="json"))
            for identifier in body.stage3.destination_account_ids:
                if scoped(session, Account, identifier, actor.workspace_id).status != "ready":
                    raise Error("ACCOUNT_NOT_READY", "Reconnect the selected publishing destination before continuing.", 422)
            creative, _, creative_credentials = resolve(
                session, conf, actor.workspace_id, selected["stage1"], "research",
            )
            coding, _, coding_credentials = resolve(
                session, conf, actor.workspace_id, selected["stage2"], "production",
            )
        try:
            model = research_model(
                creative, creative_credentials, selected["stage1"]["model"], selected["stage1"]["reasoning_effort"],
            )
            prices = rate(model)
            probe_research_model(creative, creative_credentials, model)
            if selected["stage2"]["model"]:
                coding_credentials = coding_credentials | {"model": selected["stage2"]["model"]}
            managed_model = probe_access(coding, coding_credentials)["models"][0]
            validate_managed_effort(coding, managed_model, selected["stage2"].get("reasoning_effort"))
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
                validate_managed_effort(body.stage2.provider, body.stage2.model, body.stage2.reasoning_effort)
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
            item = enqueue_rule(session, row, actor.id, key_required(idempotency_key))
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
        with db(conf) as session:
            rows = session.scalars(select(Account).where(Account.workspace_id == actor.workspace_id))
            return data(
                request, [fields(row, "id platform name status remote_account_id last_verified_at") for row in rows]
            )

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
        claims(actor, "publish")
        with db(conf, write=True) as session:
            row = scoped(session, Publication, identifier, actor.workspace_id)
            if row.status not in {"failed", "needs_reconciliation"} or row.retries >= 8:
                raise Error("RETRY_UNAVAILABLE", "No safe retry is available for this publication.")
            if row.remote_post_id:
                row.status = "processing"
            elif row.encrypted_upload:
                row.status = "uploading"
            else:
                raise Error(
                    "RECONCILIATION_REQUIRED", "A missing upload receipt requires manual channel reconciliation."
                )
            row.next_at = now()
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
            workspace.settings = workspace.settings | body.model_dump(exclude={"model_preferences", "production_presets"})
            audit(session, workspace.id, actor.id, "settings.updated", workspace.id)
            return data(request, workspace.settings)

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
    def usage(request: Request, actor: Actor):
        claims(actor, "admin")
        with db(conf) as session:
            query = (
                select(Usage)
                .where(Usage.workspace_id == actor.workspace_id)
                .order_by(Usage.created_at.desc())
                .limit(200)
            )
            return data(
                request,
                {
                    "records": [usage_data(row) for row in session.scalars(query)],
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
