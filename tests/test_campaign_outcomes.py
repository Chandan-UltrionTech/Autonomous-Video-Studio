"""P7 tests: 15-creative threshold, cross-post dedup, rescheduled booking dedup, keyword-only unknown, and IST SLA."""

from __future__ import annotations

from studio.campaign_outcomes import (
    compute_working_day_deadline,
    record_creative_release,
    record_enquiry,
    weekly_report,
)
from studio.campaigns import create_campaign
from studio.config import Config
from studio.db import Workspace, bootstrap, create_schema, db


def test_working_day_sla_weekend_holiday_and_midnight():
    # Friday 19:00 IST -> after hours -> next working day Monday 18:00 IST = 12:30 UTC
    due_fri = compute_working_day_deadline("2026-12-25T19:00:00+05:30", holidays=set())
    assert due_fri == "2026-12-28T12:30:00+00:00"

    # With Monday Dec 28 marked as holiday -> Tuesday Dec 29 18:00 IST = 12:30 UTC
    due_hol = compute_working_day_deadline("2026-12-25T19:00:00+05:30", holidays={"2026-12-28"})
    assert due_hol == "2026-12-29T12:30:00+00:00"

    # Midnight 00:15 IST on Saturday Dec 26 -> Monday Dec 28 18:00 IST = 12:30 UTC
    due_mid = compute_working_day_deadline("2026-12-26T00:15:00+05:30")
    assert due_mid == "2026-12-28T12:30:00+00:00"


def test_outcomes_acceptance_dataset_and_tenant_isolation(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_NO_SPEND", "1")
    conf = Config(data_dir=tmp_path, permit_http=True, database_url="")
    create_schema(conf)
    bootstrap(conf, "Ultrion Outcomes", "owner@ultrion.test", "correct-horse-battery-staple!")

    with db(conf, write=True) as session:
        ws = session.query(Workspace).first()
        camp = create_campaign(
            session,
            ws.id,
            campaign_key="ultrion-tech-v1",
            name="Ultrion Tech",
            audience="India SME owners",
            brand_name="Ultrion Tech",
        )

        # 14 distinct creatives + 1 cross-post of S1 -> still counts as 14!
        for n in range(1, 15):
            record_creative_release(
                session,
                workspace_id=ws.id,
                campaign_id=camp.id,
                creative_key=f"S{n}",
                released_at_utc="2026-12-19T12:00:00+00:00",
                bank_id=f"S{n}",
                pillar=1,
                platform_receipt={"platform": "youtube", "id": f"yt-{n}"},
            )
        # Cross-post S1 to Instagram -> SAME creative_key
        record_creative_release(
            session,
            workspace_id=ws.id,
            campaign_id=camp.id,
            creative_key="S1",
            bank_id="S1",
            pillar=1,
            platform_receipt={"platform": "instagram", "id": "ig-1"},
        )

        # Two enquiries: 1 attributed with booking (rescheduled shares booking_ref), 1 PROCESS-only unknown
        record_enquiry(
            session,
            workspace_id=ws.id,
            campaign_id=camp.id,
            contact_ref="lead-hash-001",
            received_at_iso="2026-12-22T10:00:00+05:30",
            primary_creative_key="S1",
            primary_pillar=1,
            attribution_confidence="direct",
            booking_ref="cal-booking-001",
            booking_status="rescheduled",
        )
        record_enquiry(
            session,
            workspace_id=ws.id,
            campaign_id=camp.id,
            contact_ref="lead-hash-002",
            received_at_iso="2026-12-23T11:00:00+05:30",
            primary_creative_key="S25",
            primary_pillar=3,
            keyword_only=True,  # PROCESS-only cannot be assigned to Pillar 1 vs 3!
        )

        rep14 = weekly_report(
            session,
            workspace_id=ws.id,
            campaign_id=camp.id,
            start_ist="2026-12-21T00:00:00",
            end_ist="2026-12-27T23:59:59",
            as_of_utc="2026-12-28T00:00:00+00:00",
        )
        assert rep14["inventory"]["distinct_released_creatives"] == 14
        assert rep14["decision_panel"]["unlocked"] is False
        assert rep14["enquiries"]["total"] == 2
        assert rep14["enquiries"]["unknown_source_count"] == 1
        assert rep14["enquiries"]["by_pillar"] == {1: 1}
        assert rep14["calls_booked"]["unique_count"] == 1
        assert rep14["reach"]["views"] is None  # Missing stays unknown!

        # Add 1 standalone cut from L1 -> unlocks the 15-creative panel!
        record_creative_release(
            session,
            workspace_id=ws.id,
            campaign_id=camp.id,
            creative_key="L1-cut-1",
            released_at_utc="2026-12-22T04:00:00+00:00",
            bank_id="L1",
            pillar=2,
            is_cut=True,
            parent_creative_key="L1",
            platform_receipt={"platform": "instagram", "id": "ig-cut-1"},
        )
        from studio.db import CampaignMetricSnapshot

        for month, total, views in [(11, False, 900), (12, False, 15), (12, True, 500)]:
            session.add(CampaignMetricSnapshot(workspace_id=ws.id, campaign_id=camp.id,
                platform="youtube", account_total=total, views=views,
                period_start_utc=f"2026-{month}-22T00:00:00+00:00",
                period_end_utc=f"2026-{month}-23T00:00:00+00:00"))
        session.flush()
        rep15 = weekly_report(
            session,
            workspace_id=ws.id,
            campaign_id=camp.id,
            start_ist="2026-12-21T00:00:00",
            end_ist="2026-12-27T23:59:59",
            as_of_utc="2026-12-28T00:00:00+00:00",
        )
        assert rep15["reach"]["views"] == 15
        assert rep15["reach"]["account_total_views"] == 500
        assert rep15["inventory"]["distinct_released_creatives"] == 15
        assert rep15["inventory"]["standalone_cuts"] == 1
        assert rep15["inventory"]["original_bank_creatives"] == 14
        assert rep15["decision_panel"]["unlocked"] is True
        assert rep15["decision_panel"]["auto_adjusts_schedule"] is False
        assert rep15["decision_panel"]["full_window_creatives"] == {1: 14}
        assert rep15["decision_panel"]["enquiries_per_creative_by_pillar"] == {1: 0.0714}
        past = weekly_report(session, workspace_id=ws.id, campaign_id=camp.id,
                             start_ist="2026-12-14", end_ist="2026-12-20T23:59:59",
                             as_of_utc="2026-12-28T00:00:00+00:00")
        assert past["inventory"]["distinct_released_creatives"] == 14
        assert past["decision_panel"]["unlocked"] is False


def test_history_cursor_preserves_ties_and_rejects_wrong_scope(tmp_path):
    import pytest
    from studio.campaign_routes import _history_page
    from studio.contracts import Error
    from studio.db import CampaignIncident

    conf = Config(data_dir=tmp_path, permit_http=True, database_url="")
    create_schema(conf)
    bootstrap(conf, "History", "history@example.test", "correct-horse-battery-staple!")
    with db(conf, write=True) as session:
        ws = session.query(Workspace).first()
        camp = create_campaign(session, ws.id, campaign_key="history", name="History",
                               audience="SMEs", brand_name="Studio")
        for i in range(201):
            session.add(CampaignIncident(id=f"event-{i:03}", workspace_id=ws.id, campaign_id=camp.id,
                                         issue_date="2026-12-22", platform="offline", symptom="fixture",
                                         created_at="2026-12-22T10:00:00+00:00"))
        session.flush()
        first, cursor = _history_page(session, CampaignIncident, ws.id, camp.id, "", "id")
        assert len(first) == 200 and cursor == "event-001"
        session.add(CampaignIncident(workspace_id=ws.id, campaign_id=camp.id, issue_date="2026-12-23",
                                     platform="offline", symptom="new", created_at="2026-12-23T10:00:00+00:00"))
        session.flush()
        assert _history_page(session, CampaignIncident, ws.id, camp.id, cursor, "id") == ([{"id": "event-000"}], "-")
        for workspace, campaign in [("other", camp.id), (ws.id, "other")]:
            with pytest.raises(Error) as caught:
                _history_page(session, CampaignIncident, workspace, campaign, cursor, "id")
            assert caught.value.code == "INVALID_CURSOR"
