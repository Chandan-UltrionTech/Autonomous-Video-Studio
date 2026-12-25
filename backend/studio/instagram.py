"""OAuth and restart-safe Instagram Reels API publication of human-approved media."""

import os
import re
from datetime import timedelta
from hashlib import sha256
from hmac import compare_digest
from pathlib import Path
from secrets import token_urlsafe
from urllib.parse import urlencode, urlsplit

import httpx
from sqlalchemy import or_, select

from studio import spending

from .contracts import Error, utcnow
from .db import (
    Account,
    DeliveryVariant,
    Job,
    OAuthState,
    OutboxMessage,
    Publication,
    User,
    db,
    lock_row,
    now,
    uid,
    with_skip_locked,
)
from .storage import decrypt, encrypt
from .workflow import audit, authorize_release, job_event

CALLBACK_PATH = "/api/v1/publish-accounts/instagram/callback"
MEDIA_PATH_PREFIX = "/api/v1/publications"
STATE_COOKIE = "avs_instagram_state"
OAUTH_URL = "https://www.instagram.com/oauth/authorize"
TOKEN_URL = "https://api.instagram.com/oauth/access_token"
GRAPH_URL = "https://graph.instagram.com"
GRAPH_API = f"{GRAPH_URL}/v22.0"
SCOPES = {"instagram_business_basic", "instagram_business_content_publish"}
PENDING = {"queued", "scheduled", "dispatching", "uploading", "processing"}
MAX_BYTES = 128 * 1024 * 1024
MAX_FAILURES = 8
_STATE = re.compile(r"[A-Za-z0-9_-]{43}\Z")
_ID = re.compile(r"[A-Za-z0-9_.-]{1,128}\Z")
_PUBLISHER_ROLES = {"admin", "publisher"}


def _configuration(config) -> tuple[str, str, str]:
    app_id = os.getenv("INSTAGRAM_APP_ID", "")
    app_secret = os.getenv("INSTAGRAM_APP_SECRET", "")
    if not app_id or not app_secret:
        raise Error(
            "INSTAGRAM_OAUTH_REQUIRED",
            "Set INSTAGRAM_APP_ID and INSTAGRAM_APP_SECRET on the backend.",
            503,
        )
    redirect = os.getenv("INSTAGRAM_REDIRECT_URI") or f"{config.public_base_url}{CALLBACK_PATH}"
    target = urlsplit(redirect)
    is_loopback = target.hostname in {"127.0.0.1", "localhost"} and config.permit_http
    if (
        not target.hostname
        or target.username
        or target.password
        or target.query
        or target.fragment
        or target.path != CALLBACK_PATH
        or (target.scheme != "https" and not (target.scheme == "http" and is_loopback))
    ):
        raise Error(
            "INSTAGRAM_OAUTH_REQUIRED",
            "Configure the exact HTTPS Instagram callback URI, or an authorized local loopback URI.",
            503,
        )
    return app_id, app_secret, redirect


def _client() -> httpx.Client:
    return spending.http_client(timeout=httpx.Timeout(30, connect=8), follow_redirects=False, trust_env=False)


def _request(client, method, url, **kwargs):
    try:
        return client.request(method, url, **kwargs)
    except httpx.RequestError:
        raise Error(
            "INSTAGRAM_NETWORK",
            "The request to Instagram did not complete. Its remote state may need reconciliation.",
            503,
            True,
        ) from None


def _json(response) -> dict:
    try:
        result = response.json()
    except ValueError:
        raise Error("INSTAGRAM_RESPONSE", "Instagram returned an unreadable response.", 502) from None
    if not isinstance(result, dict):
        raise Error("INSTAGRAM_RESPONSE", "Instagram returned an unexpected response.", 502)
    return result


def _check(response):
    status = response.status_code
    if response.is_success:
        return
    if status == 401:
        raise Error(
            "INSTAGRAM_RECONNECT",
            "Instagram rejected the current session. Reconnect the destination account.",
            401,
        )
    if status == 403:
        raise Error(
            "INSTAGRAM_PERMISSION_REQUIRED",
            "Instagram denied the operation. Check professional account eligibility and publishing permissions.",
            403,
        )
    if status in {408, 429} or status >= 500:
        raise Error("INSTAGRAM_TEMPORARY", f"Instagram reported a temporary error (HTTP {status}).", 503, True)
    raise Error("INSTAGRAM_REQUEST_REJECTED", f"Instagram rejected the operation (HTTP {status}).", 422)


def _headers(access_token: str) -> dict:
    if (
        not isinstance(access_token, str)
        or not access_token.isascii()
        or not access_token
        or any(ord(c) < 33 or ord(c) == 127 for c in access_token)
    ):
        raise Error(
            "INSTAGRAM_RECONNECT",
            "The Instagram authorization could not be used. Reconnect the destination account.",
            401,
        )
    return {"Authorization": f"Bearer {access_token}"}


def authorize(config, actor) -> str:
    app_id, _, redirect = _configuration(config)
    state = token_urlsafe(32)
    expires = (utcnow() + timedelta(minutes=10)).isoformat()
    with db(config, write=True) as session:
        session.add(
            OAuthState(
                id=sha256(state.encode()).hexdigest(),
                user_id=actor.id,
                platform="instagram",
                encrypted=encrypt(config, {"redirect": redirect}),
                expires_at=expires,
            )
        )
    return f"{OAUTH_URL}?{
        urlencode(
            {
                'client_id': app_id,
                'redirect_uri': redirect,
                'response_type': 'code',
                'scope': ','.join(sorted(SCOPES)),
                'state': state,
            }
        )
    }"


def _profile(client, access_token: str) -> tuple[str, str]:
    response = _request(
        client,
        "GET",
        f"{GRAPH_API}/me",
        headers=_headers(access_token),
        params={"fields": "user_id,username,account_type"},
    )
    _check(response)
    body = _json(response)
    account_id = str(body.get("user_id") or body.get("id") or "")
    account_type = body.get("account_type")
    if not _ID.fullmatch(account_id) or account_type not in {"BUSINESS", "MEDIA_CREATOR"}:
        raise Error(
            "INSTAGRAM_ACCOUNT_INELIGIBLE",
            "Connect an eligible Instagram Business or Creator professional account.",
            422,
        )
    username = str(body.get("username") or account_id)[:180]
    return account_id, username


def callback(config, state: str, code: str, *, browser_state: str | None = None):
    app_id, app_secret, redirect = _configuration(config)
    if (
        not _STATE.fullmatch(state)
        or not _STATE.fullmatch(browser_state or "")
        or not compare_digest(state, browser_state)
    ):
        raise Error("INSTAGRAM_OAUTH_STATE", "Start the Instagram connection again in the same browser.", 400)
    identifier = sha256(state.encode()).hexdigest()
    with db(config, write=True) as session:
        item = session.get(OAuthState, identifier)
        if item is None or item.platform != "instagram" or item.expires_at <= now():
            raise Error("INSTAGRAM_OAUTH_STATE", "The Instagram authorization has expired or was already used.", 400)
        actor = session.get(User, item.user_id)
        if not actor or "admin" not in actor.roles:
            raise Error("FORBIDDEN", "An active workspace administrator must connect Instagram.", 403)
        state_data = decrypt(config, item.encrypted)
        session.delete(item)
    if not code or len(code) > 2048 or state_data.get("redirect") != redirect:
        raise Error("INSTAGRAM_OAUTH_STATE", "Instagram did not return a usable code for this connection.", 400)
    with _client() as client:
        short_res = _request(
            client,
            "POST",
            TOKEN_URL,
            data={
                "client_id": app_id,
                "client_secret": app_secret,
                "grant_type": "authorization_code",
                "redirect_uri": redirect,
                "code": code,
            },
        )
        _check(short_res)
        short_body = _json(short_res)
        entry = (short_body.get("data") or [short_body])[0] if isinstance(short_body.get("data"), list) else short_body
        short_token = entry.get("access_token")
        perms_raw = entry.get("permissions", "")
        perms = set(perms_raw.split(",")) if isinstance(perms_raw, str) else set(perms_raw or [])
        if not short_token or (perms and not SCOPES.issubset(perms)):
            raise Error(
                "INSTAGRAM_PERMISSION_REQUIRED",
                "Grant both Instagram basic and content publishing permissions.",
                403,
            )
        long_res = _request(
            client,
            "GET",
            f"{GRAPH_URL}/access_token",
            params={
                "grant_type": "ig_exchange_token",
                "client_secret": app_secret,
                "access_token": short_token,
            },
        )
        _check(long_res)
        long_body = _json(long_res)
        access_token = long_body.get("access_token")
        expires_in = long_body.get("expires_in", 5_184_000)
        _headers(access_token)
        account_id, username = _profile(client, access_token)
    expires_at = (utcnow() + timedelta(seconds=int(expires_in))).isoformat()
    credentials = encrypt(config, {"access_token": access_token, "expires_at": expires_at})
    with db(config, write=True) as session:
        user = session.get(User, actor.id)
        if not user or user.workspace_id != actor.workspace_id or "admin" not in user.roles:
            raise Error("FORBIDDEN", "An active workspace administrator must connect Instagram.", 403)
        account = session.scalar(
            select(Account).where(
                Account.workspace_id == user.workspace_id,
                Account.platform == "instagram",
                Account.remote_account_id == account_id,
            )
        )
        if account is None:
            account = Account(workspace_id=user.workspace_id, platform="instagram", remote_account_id=account_id)
            session.add(account)
        account.name, account.status, account.encrypted = username, "ready", credentials
        account.oauth_grant_id = sha256(f"ig:{actor.workspace_id}:{account_id}".encode()).hexdigest()[:32]
        account.account_metadata = {**(account.account_metadata or {}), "username": username}
        account.last_verified_at = now()
        session.flush()
        audit(session, user.workspace_id, user.id, "publish_account.connected", account.id, platform="instagram")


def publication_media(config, publication_id: str, token: str) -> Path:
    if not token or len(token) > 256:
        raise Error("FORBIDDEN", "A valid media fetch token is required.", 403)
    token_digest = sha256(token.encode()).hexdigest()
    with db(config, write=True) as session:
        item = session.get(Publication, publication_id)
        if not item or item.status not in {"dispatching", "uploading"} or not item.encrypted_upload:
            raise Error("NOT_FOUND", "Scoped publication media is not active.", 404)
        state = decrypt(config, item.encrypted_upload)
        saved_digest = state.get("media_token_hash") or ""
        expires_at = state.get("media_token_expires_at") or ""
        if not saved_digest or not compare_digest(saved_digest, token_digest) or expires_at <= now():
            raise Error("FORBIDDEN", "The scoped publication media token is invalid or expired.", 403)
        _, _, _, path = _guard(session, config, item)
        audit(
            session,
            item.workspace_id,
            item.user_id,
            "publication_media.retrieved",
            item.id,
            platform="instagram",
            asset_hash=item.asset_hash,
        )
        return path


def _claim(config):
    lease = uid()
    with db(config, write=True) as session:
        item = session.scalar(
            with_skip_locked(
                select(Publication)
                .join(Account, Account.id == Publication.account_id)
                .where(
                    Account.platform == "instagram",
                    Publication.status.in_(PENDING),
                    Publication.next_at <= now(),
                    or_(Publication.lease_until.is_(None), Publication.lease_until <= now()),
                )
                .order_by(Publication.next_at, Publication.created_at)
                .limit(1),
                session,
            )
        )
        if item is None:
            return None
        starts_upload = item.status in {"queued", "scheduled"} and not (item.encrypted_upload or item.remote_post_id)
        if starts_upload:
            item.status = "dispatching"
        item.lease_owner = lease
        item.lease_until = (utcnow() + timedelta(seconds=max(config.lease_seconds, 180))).isoformat()
        return item.id, lease, starts_upload


def _owned(session, item_id, lease, *, finalize=False):
    item = lock_row(session, Publication, item_id) if finalize else session.get(Publication, item_id)
    if item is None or item.lease_owner != lease or (item.lease_until or "") <= now():
        raise Error("PUBLICATION_LEASE_LOST", "Another worker owns this publication.")
    return item


def _guard(session, config, item):
    job = session.get(Job, item.job_id)
    account = session.get(Account, item.account_id)
    publisher = session.get(User, item.user_id)
    if (
        not job
        or not account
        or job.workspace_id != item.workspace_id
        or account.workspace_id != item.workspace_id
        or not publisher
        or publisher.workspace_id != item.workspace_id
        or not _PUBLISHER_ROLES.intersection(publisher.roles)
    ):
        raise Error(
            "APPROVAL_REQUIRED",
            "An authorized publisher and destination in the same workspace are required.",
            403,
        )
    _, review, path = authorize_release(session, config, job, account, item.scheduled_at, item)
    return job, account, review.release, path


def _usable_token(config, account) -> tuple[str, str]:
    data = decrypt(config, account.encrypted)
    if data.get("expires_at", "") <= now():
        raise Error("INSTAGRAM_RECONNECT", "The Instagram authorization has expired. Reconnect the account.", 401)
    return data["access_token"], account.encrypted


def _reschedule(item, delay=0):
    item.next_at = (utcnow() + timedelta(seconds=delay)).isoformat()
    item.lease_owner = item.lease_until = None


def _process(config, client, item_id, lease, starts_upload):
    with db(config) as session:
        item = _owned(session, item_id, lease)
        if item.status == "dispatching" and not starts_upload:
            raise Error(
                "INSTAGRAM_RECONCILIATION_REQUIRED",
                "The previous Instagram container creation did not save its receipt. Check the account before retrying.",
                409,
            )
        _, account, metadata, path = _guard(session, config, item)
        if metadata.get("privacy") == "private":
            raise Error(
                "INSTAGRAM_PRIVACY_INVALID",
                "Instagram Reels cannot be published with private visibility.",
                422,
            )
        if path.stat().st_size <= 0 or path.stat().st_size > MAX_BYTES:
            raise Error("INSTAGRAM_MEDIA_LIMIT", "The approved file exceeds the Instagram worker size limit.", 422)
    access, token_ref = _usable_token(config, account)
    found_id, _ = _profile(client, access)
    if found_id != account.remote_account_id:
        raise Error("INSTAGRAM_ACCOUNT_MISMATCH", "The authorization no longer matches the approved Instagram account.", 403)

    if starts_upload:
        media_token = token_urlsafe(32)
        media_token_hash = sha256(media_token.encode()).hexdigest()
        media_expires = (utcnow() + timedelta(minutes=30)).isoformat()
        with db(config, write=True) as session:
            item = _owned(session, item_id, lease, finalize=True)
            job, account, metadata, _ = _guard(session, config, item)
            if account.encrypted != token_ref:
                raise Error("INSTAGRAM_CONNECTION_CHANGED", "The Instagram authorization changed.", 409, True)
            item.encrypted_upload = encrypt(
                config,
                {"media_token_hash": media_token_hash, "media_token_expires_at": media_expires},
            )
        video_url = f"{config.public_base_url}{MEDIA_PATH_PREFIX}/{item_id}/media?token={media_token}"
        caption = (metadata.get("caption") or metadata.get("title") or "")[:2200]
        container_res = _request(
            client,
            "POST",
            f"{GRAPH_API}/{account.remote_account_id}/media",
            headers=_headers(access),
            json={
                "media_type": "REELS",
                "video_url": video_url,
                "caption": caption,
                "is_ai_generated": bool(metadata.get("contains_synthetic_media", True)),
            },
        )
        _check(container_res)
        container_id = str(_json(container_res).get("id") or "")
        if not _ID.fullmatch(container_id):
            raise Error("INSTAGRAM_RECONCILIATION_REQUIRED", "Instagram did not return a valid container ID.", 409)
        with db(config, write=True) as session:
            item = _owned(session, item_id, lease, finalize=True)
            job = session.get(Job, item.job_id)
            account = session.get(Account, item.account_id)
            item.encrypted_upload = encrypt(
                config,
                {
                    "container_id": container_id,
                    "media_token_hash": media_token_hash,
                    "media_token_expires_at": media_expires,
                },
            )
            item.status, item.error = "uploading", None
            if account.encrypted == token_ref:
                account.last_verified_at = now()
            _reschedule(item)
            job_event(session, job, "Instagram accepted the Reel media container.", publication_id=item.id)
        return

    with db(config) as session:
        item = _owned(session, item_id, lease)
        if not item.encrypted_upload:
            raise Error("INSTAGRAM_RECONCILIATION_REQUIRED", "Instagram upload state is missing.", 409)
        receipt = decrypt(config, item.encrypted_upload)

    if item.remote_post_id:
        post_res = _request(
            client,
            "GET",
            f"{GRAPH_API}/{item.remote_post_id}",
            headers=_headers(access),
            params={"fields": "id,caption,owner,media_type,permalink"},
        )
        _check(post_res)
        post_body = _json(post_res)
        owner = (post_body.get("owner") or {}).get("id")
        if owner and str(owner) != account.remote_account_id:
            raise Error("INSTAGRAM_ACCOUNT_MISMATCH", "The published Reel belongs to another account.", 403)
        permalink = post_body.get("permalink")
        if isinstance(permalink, str) and permalink.startswith("https://"):
            with db(config, write=True) as session:
                item = _owned(session, item_id, lease, finalize=True)
                job, account, _, _ = _guard(session, config, item)
                item.status, item.error = "published", None
                from .campaign_outcomes import record_verified_campaign_publication

                record_verified_campaign_publication(session, item, "instagram")
                item.remote_url = permalink
                item.encrypted_upload = encrypt(config, {"container_id": receipt.get("container_id"), "published": True})
                account.last_verified_at = now()
                if item.delivery_variant_id:
                    dv = session.get(DeliveryVariant, item.delivery_variant_id)
                    if dv:
                        dv.status, dv.updated_at = "published", now()
                if item.outbox_message_id:
                    ob = session.get(OutboxMessage, item.outbox_message_id)
                    if ob:
                        ob.status, ob.updated_at = "completed", now()
                _reschedule(item)
                audit(
                    session,
                    item.workspace_id,
                    item.user_id,
                    "publication.verified",
                    item.id,
                    platform="instagram",
                    post_id=item.remote_post_id,
                )
                job_event(
                    session,
                    job,
                    "Instagram verified the published Reel permalink.",
                    publication_id=item.id,
                    notification_kind="publication_verified",
                )
        else:
            with db(config, write=True) as session:
                item = _owned(session, item_id, lease, finalize=True)
                _reschedule(item, 15)
        return

    container_id = receipt.get("container_id")
    if not _ID.fullmatch(str(container_id or "")):
        raise Error("INSTAGRAM_RECONCILIATION_REQUIRED", "Instagram container ID is invalid.", 409)
    status_res = _request(
        client,
        "GET",
        f"{GRAPH_API}/{container_id}",
        headers=_headers(access),
        params={"fields": "status_code"},
    )
    _check(status_res)
    status_code = _json(status_res).get("status_code")
    if receipt.get("publish_dispatched_at") or status_code == "PUBLISHED":
        raise Error("INSTAGRAM_RECONCILIATION_REQUIRED",
                    "The container may already have been published. Verify the Reel on the destination account.", 409)
    if status_code in {"ERROR", "EXPIRED"}:
        raise Error("INSTAGRAM_PROCESSING_FAILED", f"Instagram failed container processing ({status_code}).", 422)
    if status_code != "FINISHED":
        with db(config, write=True) as session:
            item = _owned(session, item_id, lease, finalize=True)
            _reschedule(item, 10)
        return
    with db(config, write=True) as session:
        item = _owned(session, item_id, lease, finalize=True)
        _, account, _, _ = _guard(session, config, item)
        if account.encrypted != token_ref:
            raise Error("INSTAGRAM_CONNECTION_CHANGED", "The Instagram authorization changed.", 409, True)
        item.encrypted_upload = encrypt(config, receipt | {"publish_dispatched_at": now()})
    try:
        publish_res = _request(
            client,
            "POST",
            f"{GRAPH_API}/{account.remote_account_id}/media_publish",
            headers=_headers(access),
            json={"creation_id": container_id},
        )
        _check(publish_res)
    except Error:
        raise Error("INSTAGRAM_RECONCILIATION_REQUIRED",
                    "Instagram did not confirm the publish request. Verify the Reel on the destination account.", 409) from None
    post_id = str(_json(publish_res).get("id") or "")
    if not _ID.fullmatch(post_id):
        raise Error("INSTAGRAM_RECONCILIATION_REQUIRED", "Instagram did not return a published media ID.", 409)
    with db(config, write=True) as session:
        item = _owned(session, item_id, lease, finalize=True)
        job = session.get(Job, item.job_id)
        item.remote_post_id, item.status, item.error = post_id, "processing", None
        item.encrypted_upload = encrypt(config, {"container_id": container_id, "received_at": now()})
        _reschedule(item, 10)
        job_event(session, job, "Instagram published the Reel container. Confirming permalink.", publication_id=item.id)


def _record_failure(config, item_id, lease, error):
    with db(config, write=True) as session:
        item = lock_row(session, Publication, item_id)
        if not item or item.lease_owner != lease or (item.lease_until or '') <= now():
            return
        job = session.get(Job, item.job_id)
        item.error = str(error)[:280]
        if error.code == "STUDIO_PAUSED":
            if item.status == "dispatching" and not item.encrypted_upload:
                item.status = "scheduled" if item.scheduled_at else "queued"
            _reschedule(item, 20)
            return
        if error.code in {"INSTAGRAM_RECONNECT", "PUBLISH_ACCOUNT_INVALID"}:
            account = session.get(Account, item.account_id)
            if account and account.workspace_id == item.workspace_id and account.platform == "instagram":
                # The media token is persisted before container creation. Only
                # a proven preflight failure can restart without a remote ID.
                if item.status == "dispatching" and not item.encrypted_upload and not item.remote_post_id:
                    item.encrypted_upload = encrypt(config, {"instagram_preflight_failed": True})
                if error.code == "INSTAGRAM_RECONNECT" and account.status != "disconnected":
                    account.status = "permission_required"
        item.retries += 1
        if error.code in {"INSTAGRAM_RECONCILIATION_REQUIRED"} or (
            error.retriable and item.retries >= MAX_FAILURES and item.encrypted_upload
        ):
            item.status = "needs_reconciliation"
        elif error.retriable and item.retries < MAX_FAILURES:
            if item.status == "dispatching" and not item.encrypted_upload:
                item.status = "scheduled" if item.scheduled_at else "queued"
            _reschedule(item, min(300, 2**item.retries))
            return
        else:
            item.status = "failed"
        if item.delivery_variant_id and item.status in {"failed", "needs_reconciliation"}:
            dv = session.get(DeliveryVariant, item.delivery_variant_id)
            if dv:
                dv.status, dv.updated_at = ("failed" if item.status == "failed" else "blocked"), now()
        if item.outbox_message_id and item.status in {"failed", "needs_reconciliation"}:
            ob = session.get(OutboxMessage, item.outbox_message_id)
            if ob:
                ob.status, ob.error, ob.updated_at = item.status, {"code": error.code, "message": str(error)[:240]}, now()
        _reschedule(item)
        if job:
            audit(session, item.workspace_id, item.user_id, "publication.worker_failed", item.id, error_code=error.code)
            job_event(
                session, job, "Instagram publication needs attention.", publication_id=item.id, error_code=error.code,
                notification_kind="publication_failed",
            )


def process_one(config) -> bool:
    if spending.no_spend():
        return False
    claim = _claim(config)
    if claim is None:
        return False
    item_id, lease, starts_upload = claim
    try:
        with _client() as client:
            _process(config, client, item_id, lease, starts_upload)
    except Error as error:
        _record_failure(config, item_id, lease, error)
    except OSError:
        _record_failure(
            config, item_id, lease, Error("ARTIFACT_INVALID", "The approved video file could not be read.", 409)
        )
    return True
