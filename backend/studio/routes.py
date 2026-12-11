from urllib.parse import parse_qs, urlsplit

from fastapi import Header, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from .contracts import AutopilotInput, ConnectionInput, Error, MemberInput, PublicationInput, Settings
from .db import Account, Audit, Connection, Publication, Rule, Usage, User, Workspace, db, now, passwords
from .storage import encrypt
from .workflow import SENDING, audit, enqueue_publication, scoped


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

    @app.get(f"{BASE}/providers")
    def providers(request: Request, actor: Actor):
        from .connections import capability_list

        with db(conf) as session:
            return data(request, capability_list(session, conf, actor.workspace_id))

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
            row.encrypted = encrypt(conf, body.credentials)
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
    def youtube_callback(request: Request, state: str, code: str = ""):
        from .youtube import CALLBACK_PATH, STATE_COOKIE, callback

        callback(conf, state, code, browser_state=request.cookies.get(STATE_COOKIE))
        response = RedirectResponse(f"{conf.public_base_url}/connections", status_code=303)
        response.delete_cookie(STATE_COOKIE, path=CALLBACK_PATH)
        return response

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
            workspace.settings = body.model_dump()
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
