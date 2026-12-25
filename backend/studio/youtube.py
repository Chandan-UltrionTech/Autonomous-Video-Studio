"""OAuth and restart-safe YouTube Data API publication of human-approved media."""

import os
import re
from base64 import urlsafe_b64encode
from datetime import timedelta
from hashlib import sha256
from hmac import compare_digest
from secrets import token_urlsafe
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
from sqlalchemy import or_, select

from studio import spending

from .contracts import Error, utcnow
from .db import (
    Account,
    DeliveryVariant,
    Job,
    OAuthPendingChannel,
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

CALLBACK_PATH = "/api/v1/publish-accounts/youtube/callback"
STATE_COOKIE = "avs_youtube_state"
OAUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://youtube.googleapis.com/youtube/v3"
UPLOAD_PATH = "/upload/youtube/v3/videos"
UPLOADER = f"https://www.googleapis.com{UPLOAD_PATH}"
SCOPES = {"https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly"}
PENDING = {"queued", "scheduled", "dispatching", "uploading", "processing"}
CHUNK_BYTES = 4 * 1024 * 1024
MAX_BYTES = 128 * 1024 * 1024
MAX_FAILURES = 8
_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}\Z")
_CHANNEL_ID = re.compile(r"UC[A-Za-z0-9_-]{22}\Z")
_STATE = re.compile(r"[A-Za-z0-9_-]{43}\Z")
_RANGE = re.compile(r"bytes=0-(\d{1,12})\Z")
_PUBLISHER_ROLES = {"admin", "publisher"}


def _configuration(config) -> tuple[str, str, str]:
    client_id = os.getenv("GOOGLE_OAUTH_CLIENT_ID", "")
    client_secret = os.getenv("GOOGLE_OAUTH_CLIENT_SECRET", "")
    if not client_id or not client_secret:
        raise Error(
            "YOUTUBE_OAUTH_REQUIRED", "Set GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET on the backend.", 503
        )
    redirect = os.getenv("GOOGLE_OAUTH_REDIRECT_URI") or f"{config.public_base_url}{CALLBACK_PATH}"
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
            "YOUTUBE_OAUTH_REQUIRED",
            "Configure the exact HTTPS YouTube callback URI, or an authorized local loopback URI.",
            503,
        )
    return client_id, client_secret, redirect


def _client() -> httpx.Client:
    return spending.http_client(timeout=httpx.Timeout(30, connect=8), follow_redirects=False, trust_env=False)


def _request(client, method, url, **kwargs):
    try:
        return client.request(method, url, **kwargs)
    except httpx.RequestError:
        raise Error(
            "YOUTUBE_NETWORK",
            "The request to Google did not complete. Its remote state may need reconciliation.",
            503,
            True,
        ) from None


def _json(response) -> dict:
    try:
        result = response.json()
    except ValueError:
        raise Error("YOUTUBE_RESPONSE", "Google returned an unreadable response.", 502) from None
    if not isinstance(result, dict):
        raise Error("YOUTUBE_RESPONSE", "Google returned an unexpected response.", 502)
    return result


def _check(response):
    status = response.status_code
    if response.is_success:
        return
    if status == 401:
        raise Error("YOUTUBE_RECONNECT", "Google rejected the current session. Reconnect the destination account.", 401)
    if status == 403:
        try:
            issues = (_json(response).get("error") or {}).get("errors", [])
        except (Error, AttributeError):
            issues = []
        if any(
            isinstance(item, dict)
            and item.get("reason")
            in {"rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded", "uploadLimitExceeded"}
            for item in issues
        ):
            raise Error("YOUTUBE_QUOTA", "YouTube reported an upload or API quota limit.", 429, True)
        raise Error(
            "YOUTUBE_PERMISSION_REQUIRED",
            "YouTube denied the operation. Check consent scopes, the channel and the project's YouTube upload access.",
            403,
        )
    if status == 429 or status == 408 or status >= 500:
        error = Error("YOUTUBE_TEMPORARY", f"YouTube reported a temporary error (HTTP {status}).", 503, True)
        retry_after = response.headers.get("retry-after", "")
        if retry_after.isascii() and retry_after.isdecimal() and len(retry_after) <= 6:
            error.retry_after = min(int(retry_after), 3600)
        raise error
    raise Error("YOUTUBE_REQUEST_REJECTED", f"YouTube rejected the operation (HTTP {status}).", 422)


def _headers(access_token: str) -> dict:
    if (
        not isinstance(access_token, str)
        or not access_token.isascii()
        or not access_token
        or any(ord(c) < 33 or ord(c) == 127 for c in access_token)
    ):
        raise Error(
            "YOUTUBE_RECONNECT", "The Google authorization could not be used. Reconnect the destination account.", 401
        )
    return {"Authorization": f"Bearer {access_token}"}


def authorize(config, actor) -> str:
    client_id, _, redirect = _configuration(config)
    state = token_urlsafe(32)
    verifier = token_urlsafe(64)
    challenge = urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
    expires = (utcnow() + timedelta(minutes=10)).isoformat()
    with db(config, write=True) as session:
        session.add(
            OAuthState(
                id=sha256(state.encode()).hexdigest(),
                user_id=actor.id,
                platform="youtube",
                encrypted=encrypt(config, {"verifier": verifier, "redirect": redirect}),
                expires_at=expires,
            )
        )
    return f"{OAUTH_URL}?{
        urlencode(
            {
                'client_id': client_id,
                'redirect_uri': redirect,
                'response_type': 'code',
                'access_type': 'offline',
                'scope': ' '.join(sorted(SCOPES)),
                'state': state,
                'code_challenge': challenge,
                'code_challenge_method': 'S256',
                'prompt': 'consent select_account',
            }
        )
    }"


def _exchange(client, client_id, client_secret, values: dict) -> dict:
    response = _request(
        client, "POST", TOKEN_URL, data={"client_id": client_id, "client_secret": client_secret, **values}
    )
    if response.status_code in {400, 401}:
        raise Error(
            "YOUTUBE_RECONNECT",
            "Google rejected the OAuth grant. Reconnect using the configured Google project and test channel.",
            401,
        )
    _check(response)
    result = _json(response)
    _headers(result.get("access_token"))
    lifetime = result.get("expires_in")
    if type(lifetime) is not int or not 1 <= lifetime <= 86400:
        raise Error("YOUTUBE_RESPONSE", "Google did not return a usable authorization expiration.", 502)
    return result | {"expires_at": (utcnow() + timedelta(seconds=lifetime)).isoformat()}


def _channels(client, access: str, max_results: int = 50) -> list[dict]:
    response = _request(
        client,
        "GET",
        f"{API}/channels",
        headers=_headers(access),
        params={"mine": "true", "part": "id,snippet", "maxResults": max(1, min(max_results, 50))},
    )
    _check(response)
    items = _json(response).get("items", [])
    if not isinstance(items, list):
        raise Error(
            "YOUTUBE_CHANNEL_REQUIRED", "Google did not return a usable list of YouTube channels.", 422
        )
    channels: list[dict] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        cid = item.get("id")
        if not isinstance(cid, str) or not _CHANNEL_ID.fullmatch(cid) or cid in seen:
            continue
        seen.add(cid)
        snippet = item.get("snippet") or {}
        title = str(snippet.get("title") or "YouTube channel")[:180]
        handle = str(snippet.get("customUrl") or "")[:100]
        thumb = ((snippet.get("thumbnails") or {}).get("default") or {}).get("url")
        channels.append(
            {
                "remote_account_id": cid,
                "name": title,
                "handle": handle,
                "thumbnail_url": str(thumb)[:400] if isinstance(thumb, str) and thumb.startswith("https://") else None,
                "eligible": True,
            }
        )
    return channels


def _channel(client, access: str) -> tuple[str, str]:
    channels = _channels(client, access, max_results=2)
    if len(channels) != 1:
        raise Error(
            "YOUTUBE_CHANNEL_REQUIRED", "Choose a Google account and authorize exactly one YouTube channel.", 422
        )
    return channels[0]["remote_account_id"], channels[0]["name"]


def _upsert_youtube_account(session, config, user, channel: dict, credentials: str, oauth_grant_id: str):
    channel_id = channel["remote_account_id"]
    account = session.scalar(
        select(Account).where(
            Account.workspace_id == user.workspace_id,
            Account.platform == "youtube",
            Account.remote_account_id == channel_id,
        )
    )
    if account is None:
        account = Account(workspace_id=user.workspace_id, platform="youtube", remote_account_id=channel_id)
        session.add(account)
    account.name = channel["name"]
    account.status = "ready"
    account.encrypted = credentials
    account.oauth_grant_id = oauth_grant_id
    account.account_metadata = {
        **(account.account_metadata or {}),
        "handle": channel.get("handle") or "",
        "thumbnail_url": channel.get("thumbnail_url"),
    }
    account.last_verified_at = now()
    session.flush()
    audit(session, user.workspace_id, user.id, "publish_account.connected", account.id, platform="youtube")
    return account


def list_pending_channels(config, actor, selection_id: str) -> dict:
    if not _STATE.fullmatch(selection_id or ""):
        raise Error("YOUTUBE_OAUTH_STATE", "Invalid channel selection token.", 400)
    identifier = sha256(selection_id.encode()).hexdigest()
    with db(config) as session:
        pending = session.get(OAuthPendingChannel, identifier)
        if (
            pending is None
            or pending.platform != "youtube"
            or pending.workspace_id != actor.workspace_id
            or pending.expires_at <= now()
        ):
            raise Error("YOUTUBE_OAUTH_STATE", "The YouTube channel selection session has expired.", 404)
        existing_ids = set(
            session.scalars(
                select(Account.remote_account_id).where(
                    Account.workspace_id == actor.workspace_id,
                    Account.platform == "youtube",
                    Account.status == "ready",
                )
            )
        )
        return {
            "platform": "youtube",
            "oauth_grant_id": pending.oauth_grant_id,
            "expires_at": pending.expires_at,
            "channels": [
                ch | {"already_connected": ch["remote_account_id"] in existing_ids}
                for ch in (pending.channels or [])
            ],
        }


def connect_selected_channels(config, actor, selection_id: str, channel_ids: list[str]) -> list[dict]:
    if not _STATE.fullmatch(selection_id or ""):
        raise Error("YOUTUBE_OAUTH_STATE", "Invalid channel selection token.", 400)
    identifier = sha256(selection_id.encode()).hexdigest()
    with db(config, write=True) as session:
        pending = session.get(OAuthPendingChannel, identifier)
        if (
            pending is None
            or pending.platform != "youtube"
            or pending.workspace_id != actor.workspace_id
            or pending.expires_at <= now()
        ):
            raise Error("YOUTUBE_OAUTH_STATE", "The YouTube channel selection session has expired.", 404)
        user = session.get(User, actor.id)
        if not user or user.workspace_id != actor.workspace_id or "admin" not in user.roles:
            raise Error("FORBIDDEN", "An active workspace administrator must connect YouTube.", 403)
        by_id = {ch["remote_account_id"]: ch for ch in (pending.channels or [])}
        chosen = [by_id[cid] for cid in channel_ids if cid in by_id]
        if not chosen:
            raise Error("YOUTUBE_CHANNEL_REQUIRED", "Select at least one authorized YouTube channel.", 422)
        connected = []
        for ch in chosen:
            account = _upsert_youtube_account(
                session, config, user, ch, pending.encrypted, pending.oauth_grant_id
            )
            connected.append(
                {
                    "id": account.id,
                    "platform": account.platform,
                    "name": account.name,
                    "status": account.status,
                    "remote_account_id": account.remote_account_id,
                    "oauth_grant_id": account.oauth_grant_id,
                    "last_verified_at": account.last_verified_at,
                }
            )
        session.delete(pending)
        return connected


def callback(config, state: str, code: str, *, browser_state: str | None = None):
    client_id, client_secret, redirect = _configuration(config)
    if (
        not _STATE.fullmatch(state)
        or not _STATE.fullmatch(browser_state or "")
        or not compare_digest(state, browser_state)
    ):
        raise Error("YOUTUBE_OAUTH_STATE", "Start the YouTube connection again in the same browser.", 400)
    identifier = sha256(state.encode()).hexdigest()
    with db(config, write=True) as session:
        item = session.get(OAuthState, identifier)
        if item is None or item.platform != "youtube" or item.expires_at <= now():
            raise Error("YOUTUBE_OAUTH_STATE", "The YouTube authorization has expired or was already used.", 400)
        actor = session.get(User, item.user_id)
        if not actor or "admin" not in actor.roles:
            raise Error("FORBIDDEN", "An active workspace administrator must connect YouTube.", 403)
        state_data = decrypt(config, item.encrypted)
        session.delete(item)
    if not code or len(code) > 2048 or state_data.get("redirect") != redirect:
        raise Error("YOUTUBE_OAUTH_STATE", "Google did not return a usable code for this connection.", 400)
    with _client() as client:
        token = _exchange(
            client,
            client_id,
            client_secret,
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect,
                "code_verifier": state_data["verifier"],
            },
        )
        scope = token.get("scope")
        refresh = token.get("refresh_token")
        if (
            not isinstance(scope, str)
            or not SCOPES.issubset(scope.split())
            or not isinstance(refresh, str)
            or not refresh
        ):
            raise Error(
                "YOUTUBE_PERMISSION_REQUIRED",
                "Grant both YouTube upload and read permissions with offline authorization.",
                403,
            )
        channels = _channels(client, token["access_token"])
    if not channels:
        raise Error(
            "YOUTUBE_CHANNEL_REQUIRED",
            "No YouTube channels were found for the authorized Google account.",
            422,
        )
    grant_id = sha256(refresh.encode()).hexdigest()[:32]
    credentials = encrypt(config, {name: token[name] for name in ("access_token", "refresh_token", "expires_at")})
    if len(channels) == 1:
        with db(config, write=True) as session:
            user = session.get(User, actor.id)
            if not user or user.workspace_id != actor.workspace_id or "admin" not in user.roles:
                raise Error("FORBIDDEN", "An active workspace administrator must connect YouTube.", 403)
            account = _upsert_youtube_account(session, config, user, channels[0], credentials, grant_id)
            return {"status": "connected", "account_id": account.id, "channels": channels}

    selection_token = token_urlsafe(32)
    expires = (utcnow() + timedelta(minutes=10)).isoformat()
    with db(config, write=True) as session:
        user = session.get(User, actor.id)
        if not user or user.workspace_id != actor.workspace_id or "admin" not in user.roles:
            raise Error("FORBIDDEN", "An active workspace administrator must connect YouTube.", 403)
        session.add(
            OAuthPendingChannel(
                id=sha256(selection_token.encode()).hexdigest(),
                workspace_id=user.workspace_id,
                user_id=user.id,
                platform="youtube",
                oauth_grant_id=grant_id,
                encrypted=credentials,
                channels=channels,
                expires_at=expires,
            )
        )
    return {"status": "selection_required", "selection_id": selection_token, "channels": channels}


def _claim(config):
    lease = uid()
    with db(config, write=True) as session:
        item = session.scalar(
            with_skip_locked(
                select(Publication)
                .join(Account, Account.id == Publication.account_id)
                .where(
                    Account.platform == "youtube",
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
            "APPROVAL_REQUIRED", "An authorized publisher and destination in the same workspace are required.", 403
        )
    _, review, path = authorize_release(session, config, job, account, item.scheduled_at, item)
    return job, account, review.release, path


def _authorized_channel(client, access, channel_id):
    channels = _channels(client, access)
    if not any(ch["remote_account_id"] == channel_id for ch in channels):
        raise Error(
            "YOUTUBE_CHANNEL_MISMATCH", "The authorization no longer belongs to the approved YouTube channel.", 403
        )


def _usable_token(config, client, account) -> tuple[str, str]:
    data = decrypt(config, account.encrypted)
    token_expiration = data.get("expires_at", "")
    if token_expiration >= (utcnow() + timedelta(minutes=2)).isoformat():
        return data["access_token"], account.encrypted
    if not data.get("refresh_token"):
        raise Error("YOUTUBE_RECONNECT", "The channel has no usable offline authorization.", 401)
    client_id, client_secret, _ = _configuration(config)
    refreshed = _exchange(
        client, client_id, client_secret, {"grant_type": "refresh_token", "refresh_token": data["refresh_token"]}
    )
    if "scope" in refreshed and not SCOPES.issubset(set(refreshed["scope"].split())):
        raise Error("YOUTUBE_RECONNECT", "The refreshed grant is missing YouTube upload or read permission.", 401)
    _authorized_channel(client, refreshed["access_token"], account.remote_account_id)
    encrypted = encrypt(
        config,
        {
            "access_token": refreshed["access_token"],
            "expires_at": refreshed["expires_at"],
            "refresh_token": refreshed.get("refresh_token") or data["refresh_token"],
        },
    )
    with db(config, write=True) as session:
        stored = session.get(Account, account.id)
        if not stored or stored.status != "ready" or stored.encrypted != account.encrypted:
            raise Error(
                "YOUTUBE_CONNECTION_CHANGED", "The YouTube authorization changed during the request.", 409, True
            )
        stored.encrypted, stored.last_verified_at = encrypted, now()
    return refreshed["access_token"], encrypted


def _session_uri(value):
    try:
        location = urlsplit(value)
        query = parse_qs(location.query, max_num_fields=12)
        if (
            location.scheme == "https"
            and location.netloc in {"www.googleapis.com", "youtube.googleapis.com"}
            and location.path == UPLOAD_PATH
            and not location.fragment
            and len(value) <= 4096
            and len(query.get("upload_id", [])) == 1
            and query["upload_id"][0]
        ):
            return value
    except (ValueError, TypeError, AttributeError):
        pass
    raise Error("YOUTUBE_UPLOAD_RECEIPT", "Google did not return a trusted resumable upload receipt.", 502)


def _begin(client, access, metadata, total):
    if total <= 0 or total > MAX_BYTES:
        raise Error("YOUTUBE_MEDIA_LIMIT", "The approved file exceeds the current YouTube worker size limit.", 422)
    if len(metadata["caption"].encode()) > 5000 or any(
        char in metadata["title"] + metadata["caption"] for char in "<>"
    ):
        raise Error(
            "YOUTUBE_METADATA_INVALID",
            "The approved title or description exceeds YouTube's metadata restrictions.",
            422,
        )
    try:
        response = _request(
            client,
            "POST",
            UPLOADER,
            params={"uploadType": "resumable", "part": "snippet,status"},
            headers={**_headers(access), "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(total)},
            json={
                "snippet": {"title": metadata["title"], "description": metadata["caption"], "categoryId": "22"},
                "status": {
                    "privacyStatus": metadata["privacy"],
                    "selfDeclaredMadeForKids": metadata["made_for_kids"],
                    "containsSyntheticMedia": metadata["contains_synthetic_media"],
                },
            },
        )
    except Error as error:
        if error.code == "YOUTUBE_NETWORK":
            raise Error(
                "YOUTUBE_UPLOAD_INIT_UNKNOWN",
                "The upload initialization may have succeeded without returning a receipt. Inspect the channel before retrying.",
                409,
            ) from None
        raise
    if response.status_code == 408 or response.status_code >= 500:
        raise Error(
            "YOUTUBE_UPLOAD_INIT_UNKNOWN",
            "The upload initialization may have succeeded without returning a receipt. Inspect the channel before retrying.",
            409,
        )
    _check(response)
    return _session_uri(response.headers.get("location"))


def _upload_state(response, total):
    if response.status_code in {404, 410}:
        raise Error(
            "YOUTUBE_RECONCILIATION_REQUIRED",
            "The resumable session is gone. Verify the destination channel before any further upload.",
            409,
        )
    if response.status_code == 308:
        acknowledged = response.headers.get("range")
        match = _RANGE.fullmatch(acknowledged) if acknowledged else None
        if acknowledged and not match:
            raise Error("YOUTUBE_RECONCILIATION_REQUIRED", "Google returned an invalid upload offset.", 502)
        offset = int(match.group(1)) + 1 if match else 0
        if offset >= total:
            raise Error(
                "YOUTUBE_RECONCILIATION_REQUIRED",
                "Google acknowledged all bytes without a video ID. Reconcile the destination.",
                409,
            )
        return offset, None
    _check(response)
    video_id = _json(response).get("id")
    if not isinstance(video_id, str) or not _VIDEO_ID.fullmatch(video_id):
        raise Error(
            "YOUTUBE_RECONCILIATION_REQUIRED",
            "YouTube did not return a verifiable video ID. Reconcile the destination.",
            409,
        )
    return total, video_id


def _status_upload(client, access, url, total):
    result = _request(
        client,
        "PUT",
        url,
        headers={**_headers(access), "Content-Length": "0", "Content-Range": f"bytes */{total}"},
        content=b"",
    )
    return _upload_state(result, total)


def _upload_chunk(client, access, url, chunk, offset, total):
    final_byte = offset + len(chunk) - 1
    result = _request(
        client,
        "PUT",
        url,
        headers={
            **_headers(access),
            "Content-Type": "video/mp4",
            "Content-Range": f"bytes {offset}-{final_byte}/{total}",
        },
        content=chunk,
    )
    received, video_id = _upload_state(result, total)
    if not video_id and received <= offset:
        raise Error(
            "YOUTUBE_TEMPORARY",
            "YouTube did not acknowledge further upload progress. The existing session will be checked.",
            503,
            True,
        )
    return video_id


def _approved_cover(session, config, item, metadata):
    from .campaign_cover import check_source, read_cover

    expected = metadata.get("campaign_cover_sha256")
    if not expected:
        return None
    variant = session.get(DeliveryVariant, item.delivery_variant_id)
    if not variant or not variant.cover_storage_key or expected != variant.cover_sha256:
        raise Error("APPROVAL_STALE", "Reapprove the current YouTube cover.", 409)
    check_source(session, variant, variant.metadata_json or {})
    return read_cover(config, variant.cover_storage_key, expected)


def _set_cover(client, access, post_id, data):
    spending.require_remote()
    if not _VIDEO_ID.fullmatch(post_id):
        raise Error("YOUTUBE_RECONCILIATION_REQUIRED", "Invalid video ID for thumbnail.", 409)
    mime = "image/png" if data.startswith(b"\x89PNG") else "image/jpeg"
    response = _request(client, "POST", "https://youtube.googleapis.com/upload/youtube/v3/thumbnails/set",
                        params={"videoId": post_id, "uploadType": "media"},
                        headers=_headers(access) | {"Content-Type": mime}, content=data)
    _check(response)
    if not _json(response).get("items"):
        raise Error("YOUTUBE_RECONCILIATION_REQUIRED", "Thumbnail not confirmed for existing video.", 409)


def _get_processed(client, access, post_id, channel, metadata):
    if not _VIDEO_ID.fullmatch(post_id):
        raise Error("YOUTUBE_RECONCILIATION_REQUIRED", "The saved YouTube video ID is invalid.", 409)
    response = _request(
        client,
        "GET",
        f"{API}/videos",
        headers=_headers(access),
        params={"id": post_id, "part": "status,processingDetails,snippet"},
    )
    _check(response)
    item = next((video for video in _json(response).get("items", []) if video.get("id") == post_id), None)
    if item is None:
        return False
    snippet, status = item.get("snippet") or {}, item.get("status") or {}
    if snippet.get("channelId") != channel:
        raise Error("YOUTUBE_CHANNEL_MISMATCH", "The returned YouTube video belongs to another channel.", 403)
    processing = (item.get("processingDetails") or {}).get("processingStatus")
    upload_status = status.get("uploadStatus")
    if processing in {"failed", "terminated"} or upload_status in {"failed", "rejected", "deleted"}:
        raise Error("YOUTUBE_PROCESSING_FAILED", "YouTube rejected or failed to process the uploaded video.", 422)
    if processing != "succeeded" or upload_status != "processed":
        return False
    if (
        status.get("privacyStatus") != metadata["privacy"]
        or snippet.get("title") != metadata["title"]
        or snippet.get("description", "") != metadata["caption"]
        or status.get("selfDeclaredMadeForKids", False) != metadata["made_for_kids"]
    ):
        mismatch = Error(
            "YOUTUBE_RELEASE_MISMATCH",
            "YouTube completed processing with different privacy or metadata. Inspect the channel before retrying.",
            409,
        )
        mismatch.observed_visibility = status.get("privacyStatus")
        raise mismatch
    return True


def _reschedule(item, delay=0):
    item.next_at = (utcnow() + timedelta(seconds=delay)).isoformat()
    item.lease_owner = item.lease_until = None


def _verify_connection(account, token_ref):
    if account.encrypted != token_ref:
        raise Error("YOUTUBE_CONNECTION_CHANGED", "The YouTube authorization changed during the request.", 409, True)


def _store_remote_id(config, item, receipt, video_id):
    item.remote_post_id, item.status = video_id, "processing"
    item.encrypted_upload = encrypt(config, receipt | {"received_at": now()})
    _reschedule(item, 10)


def _verified_chunk(path, expected_hash, offset, total):
    """Capture only the requested bytes while hashing the exact file stream."""
    checksum = sha256()
    stop = min(offset + CHUNK_BYTES, total)
    selected = bytearray()
    position = 0
    with path.open("rb") as stream:
        while block := stream.read(256 * 1024):
            block_end = position + len(block)
            if block_end > total:
                break
            checksum.update(block)
            if position < stop and block_end > offset:
                selected.extend(block[max(0, offset - position):stop - position])
            position = block_end
    if position != total or not compare_digest(checksum.hexdigest(), expected_hash):
        raise Error("APPROVAL_STALE", "The bytes no longer match the approved immutable video.", 403)
    if len(selected) != stop - offset:
        raise Error("APPROVAL_STALE", "The saved upload offset does not match the approved media.", 403)
    return bytes(selected)


def _process(config, client, item_id, lease, starts_upload):
    with db(config) as session:
        item = _owned(session, item_id, lease)
        if item.status == "dispatching" and not starts_upload:
            raise Error(
                "YOUTUBE_RECONCILIATION_REQUIRED",
                "The previous upload initialization did not save its receipt. Check the channel before retrying.",
                409,
            )
        _, account, _, _ = _guard(session, config, item)
    access, token_ref = _usable_token(config, client, account)
    _authorized_channel(client, access, account.remote_account_id)

    with db(config) as session:
        item = _owned(session, item_id, lease)
        _, account, metadata, path = _guard(session, config, item)
        _verify_connection(account, token_ref)
        cover = _approved_cover(session, config, item, metadata)
        post_id, asset_hash = item.remote_post_id, item.asset_hash
        receipt = decrypt(config, item.encrypted_upload) if item.encrypted_upload else {}

    # Perform provider calls outside transactions. Every result is committed by
    # the current claim only. A lost response is recovered against the receipt.
    uri = video_id = None
    processed = False
    total = path.stat().st_size
    if starts_upload:
        uri = _begin(client, access, metadata, total)
    elif post_id:
        processed = _get_processed(client, access, post_id, account.remote_account_id, metadata)
        if processed and cover:
            with db(config) as session:
                current = _owned(session, item_id, lease)
                _, account, current_meta, _ = _guard(session, config, current)
                _verify_connection(account, token_ref)
                if current.remote_post_id != post_id or _approved_cover(session, config, current, current_meta) != cover:
                    raise Error("APPROVAL_STALE", "Thumbnail target changed during processing.", 409)
            try:
                _set_cover(client, access, post_id, cover)
            except Error as error:
                error.thumbnail_failed = True
                error.observed_visibility = metadata["privacy"]
                raise
        if not processed and receipt.get("received_at", "") < (utcnow() - timedelta(hours=3)).isoformat():
            raise Error("YOUTUBE_RECONCILIATION_REQUIRED", "Processing remains unconfirmed. Inspect the known video ID.", 409)
    else:
        upload_uri, total = _session_uri(receipt.get("uri")), receipt.get("size")
        if type(total) is not int or not 0 < total <= MAX_BYTES:
            raise Error("YOUTUBE_RECONCILIATION_REQUIRED", "The saved upload receipt has an invalid media size.", 409)
        offset, video_id = _status_upload(client, access, upload_uri, total)
        if video_id is None:
            chunk = _verified_chunk(path, asset_hash, offset, total)
            with db(config) as session:
                _owned(session, item_id, lease)
            video_id = _upload_chunk(client, access, upload_uri, chunk, offset, total)

    with db(config, write=True) as session:
        item = _owned(session, item_id, lease, finalize=True)
        job = session.get(Job, item.job_id)
        account = session.get(Account, item.account_id)
        if account.encrypted == token_ref:
            account.last_verified_at = now()
        if starts_upload:
            item.encrypted_upload = encrypt(config, {"uri": uri, "size": total})
            item.status, item.error = "uploading", None
            _reschedule(item)
            job_event(session, job, "YouTube supplied a resumable upload receipt.", publication_id=item.id)
        elif processed:
            item.status, item.error = "published", None
            from .campaign_outcomes import record_verified_campaign_publication

            record_verified_campaign_publication(session, item, "youtube")
            receipt.update(observed_visibility=metadata["privacy"], thumbnail_failed=False)
            if cover:
                receipt["cover_applied"] = metadata["campaign_cover_sha256"]
            item.encrypted_upload = encrypt(config, receipt)
            item.remote_url = f"https://www.youtube.com/watch?v={post_id}"
            if item.delivery_variant_id and (variant := session.get(DeliveryVariant, item.delivery_variant_id)):
                variant.status, variant.updated_at = "published", now()
            if item.outbox_message_id and (outbox := session.get(OutboxMessage, item.outbox_message_id)):
                outbox.status, outbox.updated_at = "completed", now()
            _reschedule(item)
            audit(session, item.workspace_id, item.user_id, "publication.verified", item.id,
                  platform="youtube", post_id=post_id)
            job_event(session, job, "YouTube verified the processed video at the approved privacy level.",
                      publication_id=item.id, notification_kind="publication_verified")
        elif video_id:
            _store_remote_id(config, item, receipt, video_id)
            job_event(session, job, "YouTube accepted the upload and reported a video ID. Processing is pending.",
                      publication_id=item.id)
        else:
            item.error = None
            _reschedule(item, 15 if post_id else 0)


def _record_failure(config, item_id, lease, error):
    with db(config, write=True) as session:
        item = lock_row(session, Publication, item_id)
        if not item or item.lease_owner != lease or (item.lease_until or '') <= now():
            return
        job = session.get(Job, item.job_id)
        observed = getattr(error, "observed_visibility", None)
        if observed in ("private", "public", "unlisted") and item.remote_post_id:
            receipt = decrypt(config, item.encrypted_upload) if item.encrypted_upload else {}
            item.encrypted_upload = encrypt(config, receipt | {
                "observed_visibility": observed, "thumbnail_failed": getattr(error, "thumbnail_failed", False),
            })
            item.remote_url = None
        item.error = str(error)[:280]
        if error.code == "STUDIO_PAUSED":
            if item.status == "dispatching" and not item.encrypted_upload:
                item.status = "scheduled" if item.scheduled_at else "queued"
            _reschedule(item, 20)
            return
        if error.code == "YOUTUBE_RECONNECT":
            account = session.get(Account, item.account_id)
            if account and account.workspace_id == item.workspace_id:
                account.status = "permission_required"
        item.retries += 1
        if error.code in {
            "YOUTUBE_RECONCILIATION_REQUIRED",
            "YOUTUBE_UPLOAD_RECEIPT",
            "YOUTUBE_UPLOAD_INIT_UNKNOWN",
            "YOUTUBE_RELEASE_MISMATCH",
        } or (error.retriable and item.retries >= MAX_FAILURES and item.encrypted_upload):
            item.status = "needs_reconciliation"
        elif error.retriable and item.retries < MAX_FAILURES:
            if item.status == "dispatching" and not item.encrypted_upload:
                item.status = "scheduled" if item.scheduled_at else "queued"
            _reschedule(item, max(min(300, 2**item.retries), getattr(error, "retry_after", 0)))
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
                session, job, "YouTube publication needs attention.", publication_id=item.id, error_code=error.code,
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
