"""Tests for multi-channel YouTube OAuth, enhanced research format angles, and split global schedules."""

from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from backend.studio import autopilot, research, scheduling, youtube
from backend.studio.config import Config
from backend.studio.contracts import AutopilotInput, Error, GlobalScheduleInput, utcnow
from backend.studio.db import Account, Job, Publication, Review, User, Version, Workspace, create_schema, db
from backend.studio.storage import encrypt

CH1 = "UCaaaaaaaaaaaaaaaaaaaaaa"
CH2 = "UCbbbbbbbbbbbbbbbbbbbbbb"


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "fixture-client")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "fixture-secret")
    monkeypatch.setenv("STUDIO_NO_SPEND", "0")
    cfg = Config(
        data_dir=tmp_path,
        database_url="",
        encryption_key=Fernet.generate_key().decode(),
        public_base_url="https://studio.example.test",
    )
    create_schema(cfg)
    with db(cfg, write=True) as session:
        ws = Workspace(slug="multi-test", name="Multi Test")
        session.add(ws)
        session.flush()
        user = User(workspace_id=ws.id, email="admin@example.test", password_hash="x", roles=["admin"])
        session.add(user)
        session.flush()
        return cfg, user


def test_youtube_multi_channel_selection_and_authorized_check(ctx, monkeypatch):
    cfg, user = ctx
    real_client = httpx.Client

    def handler(request):
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(
                200,
                json={
                    "access_token": "tok-multi",
                    "refresh_token": "ref-multi",
                    "expires_in": 3600,
                    "scope": "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly",
                },
            )
        return httpx.Response(
            200,
            json={
                "items": [
                    {"id": CH1, "snippet": {"title": "Channel One", "customUrl": "@one"}},
                    {"id": CH2, "snippet": {"title": "Channel Two", "customUrl": "@two"}},
                ]
            },
        )

    monkeypatch.setattr(httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))

    auth_url = youtube.authorize(cfg, user)
    state = parse_qs(urlsplit(auth_url).query)["state"][0]
    result = youtube.callback(cfg, state, "auth-code", browser_state=state)
    assert result["status"] == "selection_required"
    assert len(result["channels"]) == 2
    sel_id = result["selection_id"]

    pending = youtube.list_pending_channels(cfg, user, sel_id)
    assert len(pending["channels"]) == 2

    connected = youtube.connect_selected_channels(cfg, user, sel_id, [CH1, CH2])
    assert len(connected) == 2
    assert connected[0]["oauth_grant_id"] == connected[1]["oauth_grant_id"]

    with db(cfg) as session:
        rows = list(session.scalars(select(Account).where(Account.workspace_id == user.workspace_id)))
        assert {r.remote_account_id for r in rows} == {CH1, CH2}

    # Publish-time channel check succeeds for BOTH channels on the multi-channel grant
    with real_client(transport=httpx.MockTransport(handler)) as client:
        youtube._authorized_channel(client, "tok-multi", CH1)
        youtube._authorized_channel(client, "tok-multi", CH2)
        with pytest.raises(Error):
            youtube._authorized_channel(client, "tok-multi", "UCcccccccccccccccccccccc")


def test_enhanced_research_format_angles_and_ranking():
    now_iso = utcnow().isoformat()
    sources = [
        {
            "url": "https://www.nasa.gov/mission/example-1",
            "title": "Deep ocean hydrothermal vents discovery",
            "excerpt": "Researchers mapped hydrothermal vent ecosystems thriving in total darkness.",
            "publisher": "NASA",
            "published_at": now_iso,
        },
        {
            "url": "https://doi.org/10.1000/ocean-vents-2026",
            "title": "Hydrothermal vent biology survey",
            "excerpt": "New mineral plumes support diverse chemosynthetic life along ocean ridges.",
            "publisher": "Science Press",
            "published_at": now_iso,
        },
    ]
    angles = research.extract_format_angles("Hydrothermal ocean vents", sources, audience="Curious adults", genre="science")
    assert angles["short_form"]["aspect_ratio"] == "9:16"
    assert angles["long_form"]["aspect_ratio"] == "16:9"
    assert angles["short_form"]["grounded_source_url"] in {s["url"] for s in sources}
    assert len(angles["long_form"]["chapter_arc"]) == 4

    rule = AutopilotInput(name="Science rule", audience="Curious adults", categories=["ocean", "hydrothermal"])
    output = []
    autopilot.rank_candidate(
        {"topic": "Hydrothermal ocean vents", "sources": sources, "published_at": now_iso},
        rule,
        research.words("ocean hydrothermal"),
        output,
    )
    assert len(output) == 1
    item = output[0]
    assert item["source_diversity_count"] == 2
    assert item["freshness_tier"] == "breaking_24h"
    assert "format_angles" in item
    assert item["format_angles"]["short_form"]["aspect_ratio"] == "9:16"
    assert item["format_angles"]["long_form"]["aspect_ratio"] == "16:9"


def test_split_global_schedules_dst_and_spacing(ctx):
    cfg, user = ctx
    with db(cfg, write=True) as session:
        acc = Account(
            workspace_id=user.workspace_id,
            platform="youtube",
            remote_account_id=CH1,
            name="Main YT",
            status="ready",
            daily_publish_cap=1,
            encrypted=encrypt(cfg, {"access_token": "x", "refresh_token": "y", "expires_at": "2099-01-01T00:00:00+00:00"}),
        )
        session.add(acc)
        session.flush()

        scheduling.upsert_global_schedule(
            session,
            user.workspace_id,
            user.id,
            "shorts",
            GlobalScheduleInput(
                enabled=True,
                timezone="America/New_York",
                release_windows=["09:00", "12:00", "18:00"],
                daily_cap=3,
                min_spacing_minutes=180,
            ),
        )
        scheduling.upsert_global_schedule(
            session,
            user.workspace_id,
            user.id,
            "long_form",
            GlobalScheduleInput(
                enabled=True,
                timezone="America/New_York",
                release_windows=["20:00"],
                daily_cap=1,
                min_spacing_minutes=720,
            ),
        )

        # Before spring-forward / during EST (UTC-5): 2026-01-10 13:00Z = 08:00 EST -> next shorts slot is 09:00 EST = 14:00Z
        est_ref = datetime(2026, 1, 10, 13, 0, tzinfo=timezone.utc)
        s_slot = scheduling.next_open_slot(session, user.workspace_id, acc.id, "shorts", after=est_ref)
        l_slot = scheduling.next_open_slot(session, user.workspace_id, acc.id, "long_form", after=est_ref)
        assert s_slot == "2026-01-10T14:00:00+00:00"
        assert l_slot == "2026-01-11T01:00:00+00:00"  # 20:00 EST = 01:00Z next day

        # During EDT (UTC-4): 2026-07-10 12:00Z = 08:00 EDT -> next shorts slot is 09:00 EDT = 13:00Z
        edt_ref = datetime(2026, 7, 10, 12, 0, tzinfo=timezone.utc)
        s_slot_edt = scheduling.next_open_slot(session, user.workspace_id, acc.id, "shorts", after=edt_ref)
        assert s_slot_edt == "2026-07-10T13:00:00+00:00"

        # Occupy a slot on 2026-01-10; because account.daily_publish_cap=1, next shorts slot must roll to 2026-01-11
        job = Job(
            workspace_id=user.workspace_id,
            user_id=user.id,
            idempotency_key="job-slot-1",
            request_hash="j" * 64,
            status="approved",
            config={},
            applied={},
        )
        session.add(job)
        session.flush()
        ver = Version(
            job_id=job.id,
            number=1,
            sha256="a" * 64,
            spec={},
            research={},
            qa={"passed": True},
            metadata_={},
            provenance={},
        )
        session.add(ver)
        session.flush()
        rev = Review(
            job_id=job.id,
            version_id=ver.id,
            workspace_id=user.workspace_id,
            reviewer_id=user.id,
            decision="approve",
            asset_hash="a" * 64,
            metadata_hash="b" * 64,
            release={},
            comments="",
            idempotency_key="rev-slot-1",
            request_hash="r" * 64,
        )
        session.add(rev)
        session.flush()
        session.add(
            Publication(
                workspace_id=user.workspace_id,
                job_id=job.id,
                version_id=ver.id,
                review_id=rev.id,
                account_id=acc.id,
                user_id=user.id,
                asset_hash="a" * 64,
                metadata_hash="b" * 64,
                idempotency_key="slot-1",
                request_hash="c" * 64,
                status="scheduled",
                scheduled_at=s_slot,
                next_at=(est_ref + timedelta(hours=1)).isoformat(),
            )
        )
        session.flush()
        rolled_slot = scheduling.next_open_slot(session, user.workspace_id, acc.id, "shorts", after=est_ref)
        assert rolled_slot == "2026-01-11T14:00:00+00:00"
