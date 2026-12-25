"""Durable deletion of AVS-owned transient uploads. Never creates a provider session."""
import base64
import logging
import re
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta
from pathlib import PurePosixPath

from sqlalchemy import select

from . import spending
from .connections import resolve
from .contracts import Error, digest, utcnow
from .db import Job, UploadCleanup, db, lock_row, now, uid
from .providers.http import ProviderError, client, path_segment, request

_scope = ContextVar("avs_upload_scope", default=None)
LOG = logging.getLogger(__name__)
CODERS = {"openai_agents", "claude_managed"}
FINISHED = {"awaiting_review", "approved", "rejected", "canceled", "published", "completed", "failed"}


def _later(seconds):
    return (utcnow() + timedelta(seconds=seconds)).isoformat()


@contextmanager
def tracking(conf, job_id, provider, credentials, connection_id=None, *, staging=False):
    tickets = [] if staging else None
    token = _scope.set((conf, job_id, provider, digest(credentials), connection_id, tickets))
    try:
        yield tickets
    finally:
        _scope.reset(token)


def begin(filename, sha, size, mime):
    scope = _scope.get()
    if not scope:
        return filename, None
    conf, job_id, provider, fingerprint, connection, tickets = scope
    ticket = uid()
    suffix = PurePosixPath(filename).suffix
    marker = "avs-" + ticket.replace("-", "") + (suffix if re.fullmatch(r"[.][a-zA-Z0-9]{1,10}", suffix) else "")
    with db(conf, write=True) as session:
        job = session.get(Job, job_id)
        if job is None or provider not in CODERS | {"gemini"}:
            raise Error("ARTIFACT_INVALID", "Missing upload owner.", 409)
        session.add(UploadCleanup(
            id=ticket, workspace_id=job.workspace_id, job_id=job.id, provider=provider,
            connection_id=job.stage2_connection if provider in CODERS else connection,
            credential_hash=fingerprint, marker=marker, media_hash=sha, size=size, mime=mime,
            state="staging" if tickets is not None else "pending", due_at=_later(300)))
    if tickets is not None:
        tickets.append(ticket)
    return marker, (conf, ticket)


def _resource(provider, name):
    if provider == "gemini":
        if not isinstance(name, str) or not re.fullmatch(r"files/[a-zA-Z0-9_-]{1,114}", name):
            raise ProviderError("Invalid evaluator file resource.")
        return name
    return "files/" + path_segment(name, "upload ID")


def recorded(ticket, name):
    if not ticket:
        return
    conf, identifier = ticket
    with db(conf, write=True) as session:
        row = lock_row(session, UploadCleanup, identifier)
        if row.state not in ("pending", "staging") or row.claim:
            raise Error("LEASE_LOST", "Upload cleanup already started.", 409)
        row.resource = _resource(row.provider, name)
        row.updated_at = now()
        row.due_at = _later(300)


def adopt(session, tickets, job_id):
    """Fence late upload responses against orphan cleanup before publishing receipts."""
    for identifier in sorted(tickets):
        row = lock_row(session, UploadCleanup, identifier)
        if row.job_id != job_id or row.state != "staging" or not row.resource:
            raise Error("LEASE_LOST", "Workspace upload is no longer available.", 409)
        row.state, row.updated_at = "pending", now()


def confirmed(ticket):
    if not ticket:
        return
    conf, identifier = ticket
    with db(conf, write=True) as session:
        row = lock_row(session, UploadCleanup, identifier)
        row.state, row.claim, row.updated_at = "deleted", None, now()


def _discover(http, row):
    gemini = row.provider == "gemini"
    param = {"gemini": "pageToken", "openai_agents": "after", "claude_managed": "page"}[row.provider]
    params = {"pageSize" if gemini else "limit": 100}
    if row.cursor:
        params[param] = row.cursor
    listing, _ = request(http, "GET", "files", params=params, timeout=15)
    files = listing.get("files" if gemini else "data", [])
    if not isinstance(files, list):
        raise ProviderError("Invalid file page.")
    matches = [item for item in files if item.get("displayName" if gemini else "filename") == row.marker]
    if matches:
        if len(matches) != 1:
            raise ProviderError("Ambiguous upload ownership.")
        item = matches[0]
        if int(item.get("sizeBytes", item.get("size_bytes", item.get("bytes", -1)))) != row.size:
            raise ProviderError("Upload size mismatch.")
        if gemini:
            if (item.get("mimeType") != row.mime or
                    base64.b64decode(item.get("sha256Hash", ""), validate=True).hex() != row.media_hash):
                raise ProviderError("Upload content mismatch.")
        return _resource(row.provider, item["name" if gemini else "id"]), None
    cursor = (listing.get("nextPageToken") if gemini else listing.get("next_page")
              if row.provider == "claude_managed" else listing.get("last_id") if listing.get("has_more") else None)
    if cursor and (not isinstance(cursor, str) or len(cursor) > 4096 or cursor == row.cursor):
        raise ProviderError("Invalid cleanup cursor.")
    return None, cursor


def _claim(conf):
    with db(conf, write=True) as session:
        row = session.scalar(select(UploadCleanup).where(
            UploadCleanup.state.in_(("pending", "claimed", "retry", "staging", "orphan")), UploadCleanup.due_at <= now()
        ).order_by(UploadCleanup.due_at, UploadCleanup.id).limit(1).with_for_update(skip_locked=True))
        if not row:
            return None
        job = session.get(Job, row.job_id)
        if not job or job.workspace_id != row.workspace_id:
            row.state = "needs_review"
            return None
        orphan = row.state in ("staging", "orphan")
        timeout_grace = (
            row.provider in CODERS
            and job.status == "failed"
            and bool(job.remote_id)
            and (job.error or {}).get("code") == "TIMEOUT"
            and bool(job.updated_at)
            and utcnow() - datetime.fromisoformat(job.updated_at) < timedelta(hours=2)
        )
        if ((job.lease_until and job.lease_until > now()) or
                timeout_grace or
                (not orphan and row.provider in CODERS and (job.status not in FINISHED or
                 (job.status == "failed" and job.dispatch_attempted and not job.remote_id)))):
            row.due_at = _later(120)
            return None
        row.claim, row.state, row.due_at, row.updated_at = uid(), "orphan" if orphan else "claimed", _later(120), now()
        row.attempts += 1
        return row


def recover_one(conf):
    """At most one page and one idempotent deletion. Never keep a DB transaction across HTTP."""
    if spending.no_spend():
        return False
    row = _claim(conf)
    if row is None:
        return False
    state = "orphan" if row.state == "orphan" else "retry"
    cursor, resource = row.cursor, row.resource
    try:
        with db(conf) as session:
            provider, _, creds = resolve(session, conf, row.workspace_id,
                                         {"provider": row.provider, "connection_id": row.connection_id},
                                         "research" if row.provider == "gemini" else "production")
            if provider != row.provider or digest(creds) != row.credential_hash:
                raise ProviderError("Original credential required.")
        with client(provider, creds) as http:
            if not resource:
                resource, cursor = _discover(http, row)
            if resource:
                if not resource.startswith("files/") or _resource(provider, resource if provider == "gemini"
                                                                  else resource[6:]) != resource:
                    raise ProviderError("Malformed cleanup handle.")
                # A lost DELETE response must not require rediscovery of an already deleted file.
                with db(conf, write=True) as session:
                    current = lock_row(session, UploadCleanup, row.id)
                    if current.claim != row.claim:
                        return False
                    current.resource = resource
                try:
                    request(http, "DELETE", resource, timeout=15)
                except ProviderError as exc:
                    if exc.code != "REMOTE_SESSION_LOST":
                        raise
                state = "deleted"
            elif not cursor and utcnow() - datetime.fromisoformat(row.created_at) > timedelta(hours=48):
                state = "needs_review"
    except (Error, ProviderError, ValueError, TypeError, KeyError, AttributeError):
        LOG.warning("Provider file cleanup deferred for ticket %s", row.id)
    with db(conf, write=True) as session:
        current = lock_row(session, UploadCleanup, row.id)
        if current.claim == row.claim:
            current.state, current.claim, current.cursor = state, None, cursor
            current.updated_at = now()
            current.due_at = _later(10 if cursor and cursor != row.cursor else min(3600, 30 * 2 ** min(row.attempts, 7)))
    return True
