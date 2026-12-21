"""Remote access gate shared by API and worker processes."""

import os
import re
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from .config import Config

ACTION = "local.no_spend_changed"
WINDOW = timedelta(minutes=15)


def utcnow():
    return datetime.now(UTC)


def local_control(conf):
    # Explicit operator locks always win. Only the default local installation shares this DB with workers.
    return (os.getenv("STUDIO_NO_SPEND") in (None, "local-ui") and conf.permit_http
            and re.fullmatch(r"http://(?:localhost|127[.]0[.]0[.]1):[0-9]+", conf.public_base_url)
            and conf.dsn == Config().dsn and Config().permit_http
            and conf.public_base_url == Config().public_base_url)


def policy(session):
    from .db import Audit, Workspace

    tenants = session.scalars(select(Workspace.id).limit(2)).all()
    if len(tenants) != 1:
        return None
    last = session.scalar(select(Audit).where(Audit.workspace_id == tenants[0], Audit.action == ACTION)
                          .order_by(Audit.id.desc()).limit(1))
    expires = None
    if last and last.details.get("no_spend") is False:
        start = datetime.fromisoformat(last.created_at)
        if start <= utcnow() < start + WINDOW:
            expires = (start + WINDOW).isoformat()
    return {"revision": last.id if last else 0, "expires_at": expires}


def no_spend() -> bool:
    if os.environ.get("STUDIO_NO_SPEND") == "0":
        return False
    try:
        conf = Config()
        if local_control(conf):
            from .db import db

            with db(conf) as session:
                current = policy(session)
                return not current or not current["expires_at"]
    except (SQLAlchemyError, RuntimeError, ValueError, TypeError, OSError):
        return True
    return True


def require_remote() -> None:
    if no_spend():
        from .contracts import Error

        raise Error("NO_SPEND_MODE", "No-spend mode is active. Remote operations are paused.", 409)


def http_client(*args, **kwargs) -> httpx.Client:
    require_remote()
    return httpx.Client(*args, **kwargs)


def async_http_client(*args, **kwargs) -> httpx.AsyncClient:
    require_remote()
    return httpx.AsyncClient(*args, **kwargs)
