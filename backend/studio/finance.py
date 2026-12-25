"""Cost Intelligence Engine: versioned price catalog, quotes, atomic micro-USD reservations, reconciliation, and forecasts."""

from __future__ import annotations

import calendar
import json
import os
from datetime import datetime, timedelta, timezone
from hmac import compare_digest
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select

from .contracts import (
    CRITIQUE_EVIDENCE_VERSION,
    CRITIQUE_MAX_OUTPUT_TOKENS,
    CRITIQUE_MAX_SAMPLES,
    PRODUCTION_PLAN_VERSION,
    CreateVideo,
    Error,
    Settings,
    digest,
    utcnow,
)
from .db import (
    BillableEvent,
    BudgetMovement,
    BudgetReservation,
    IntelligenceOperation,
    Job,
    PriceCard,
    ProductionQuote,
    Project,
    ProviderOperation,
    Usage,
    Workspace,
    WorkspaceBudget,
    lock_workspace,
    now,
    uid,
)
from .platform_profiles import (
    build_render_fingerprint,
    determine_adaptation_strategy,
    resolve_profile,
    resolve_target_dimensions,
    validate_duration_for_profile,
)
from .reference_delivery import VISION_TOKENS_PER_IMAGE
from .story import RATES as LEGACY_STAGE1_RATES

ACTIVE_RESERVATION_JOB_STATUSES = {
    "queued",
    "discovering",
    "researching",
    "scripting",
    "generating",
    "rendering",
    "qa",
    "revision_requested",
    "cancellation_requested",
    "awaiting_plan_review",
}

MICRO = 1_000_000
VERIFIED_DATE = "2026-12-13"

BUILTIN_PRICE_CARDS: list[dict[str, Any]] = [
    # OpenAI LLMs (per 1M tokens)
    {
        "id": "openai:gpt-5.4-mini:2026-03-17",
        "provider": "openai",
        "model": "gpt-5.4-mini",
        "capability": "llm",
        "tariff_unit": "per_1m_tokens",
        "input_micro_usd": 750_000,
        "output_micro_usd": 4_500_000,
        "cached_read_micro_usd": 75_000,
        "cached_write_micro_usd": None,
        "fixed_micro_usd": 0,
        "source_url": "https://developers.openai.com/api/docs/pricing",
        "verified_status": "official_verified",
    },
    {
        "id": "openai:gpt-5.4-mini-2026-03-17:2026-03-17",
        "provider": "openai",
        "model": "gpt-5.4-mini-2026-03-17",
        "capability": "llm",
        "tariff_unit": "per_1m_tokens",
        "input_micro_usd": 750_000,
        "output_micro_usd": 4_500_000,
        "cached_read_micro_usd": 75_000,
        "cached_write_micro_usd": None,
        "fixed_micro_usd": 0,
        "source_url": "https://developers.openai.com/api/docs/pricing",
        "verified_status": "official_verified",
    },
    {
        "id": "openai:gpt-5.4:2026-03-05",
        "provider": "openai",
        "model": "gpt-5.4",
        "capability": "llm",
        "tariff_unit": "per_1m_tokens",
        "input_micro_usd": 2_500_000,
        "output_micro_usd": 15_000_000,
        "cached_read_micro_usd": 250_000,
        "cached_write_micro_usd": None,
        "fixed_micro_usd": 0,
        "source_url": "https://developers.openai.com/api/docs/pricing",
        "verified_status": "official_verified",
    },
    {
        "id": "openai:gpt-4o-mini:2025-01-01",
        "provider": "openai",
        "model": "gpt-4o-mini",
        "capability": "llm",
        "tariff_unit": "per_1m_tokens",
        "input_micro_usd": 150_000,
        "output_micro_usd": 600_000,
        "cached_read_micro_usd": 75_000,
        "cached_write_micro_usd": None,
        "fixed_micro_usd": 0,
        "source_url": "https://developers.openai.com/api/docs/pricing",
        "verified_status": "official_verified",
    },
    {
        "id": "openai:gpt-4o:2025-01-01",
        "provider": "openai",
        "model": "gpt-4o",
        "capability": "llm",
        "tariff_unit": "per_1m_tokens",
        "input_micro_usd": 2_500_000,
        "output_micro_usd": 10_000_000,
        "cached_read_micro_usd": 1_250_000,
        "cached_write_micro_usd": None,
        "fixed_micro_usd": 0,
        "source_url": "https://developers.openai.com/api/docs/pricing",
        "verified_status": "official_verified",
    },
    {
        "id": "openai:gpt-5-mini:2025-08-01",
        "provider": "openai",
        "model": "gpt-5-mini",
        "capability": "llm",
        "tariff_unit": "per_1m_tokens",
        "input_micro_usd": 250_000,
        "output_micro_usd": 2_000_000,
        "cached_read_micro_usd": 25_000,
        "cached_write_micro_usd": None,
        "fixed_micro_usd": 0,
        "source_url": "https://developers.openai.com/api/docs/pricing",
        "verified_status": "official_verified",
    },
    {
        "id": "openai:gpt-6-sol:2026-10-01",
        "provider": "openai",
        "model": "gpt-6-sol",
        "capability": "llm",
        "tariff_unit": "per_1m_tokens",
        "input_micro_usd": 2_000_000,
        "output_micro_usd": 10_000_000,
        "cached_read_micro_usd": 200_000,
        "cached_write_micro_usd": None,
        "fixed_micro_usd": 0,
        "source_url": "https://developers.openai.com/api/docs/pricing",
        "verified_status": "official_verified",
    },
    {
        "id": "openai:gpt-6-astra:2026-10-01",
        "provider": "openai",
        "model": "gpt-6-astra",
        "capability": "llm",
        "tariff_unit": "per_1m_tokens",
        "input_micro_usd": 10_000_000,
        "output_micro_usd": 50_000_000,
        "cached_read_micro_usd": 1_000_000,
        "cached_write_micro_usd": None,
        "fixed_micro_usd": 0,
        "source_url": "https://developers.openai.com/api/docs/pricing",
        "verified_status": "official_verified",
    },
    # Coding agents (token rates + container/session tariff awareness)
    {
        "id": "openai_agents:gpt-6-sol:2026-10-01",
        "provider": "openai_agents",
        "model": "gpt-6-sol",
        "capability": "coding_session",
        "tariff_unit": "per_1m_tokens_plus_session",
        "input_micro_usd": 2_000_000,
        "output_micro_usd": 10_000_000,
        "cached_read_micro_usd": 200_000,
        "cached_write_micro_usd": None,
        "fixed_micro_usd": 30_000,  # Hosted sandbox container estimate ($0.03/session)
        "source_url": "https://developers.openai.com/api/docs/pricing",
        "verified_status": "estimated_session",
    },
    {
        "id": "openai_agents:gpt-6-astra:2026-10-01",
        "provider": "openai_agents",
        "model": "gpt-6-astra",
        "capability": "coding_session",
        "tariff_unit": "per_1m_tokens_plus_session",
        "input_micro_usd": 10_000_000,
        "output_micro_usd": 50_000_000,
        "cached_read_micro_usd": 1_000_000,
        "cached_write_micro_usd": None,
        "fixed_micro_usd": 30_000,
        "source_url": "https://developers.openai.com/api/docs/pricing",
        "verified_status": "estimated_session",
    },
    {
        "id": "self_managed_openai:gpt-5.4-mini:2026-03-17",
        "provider": "self_managed_openai",
        "model": "gpt-5.4-mini",
        "capability": "coding_session",
        "tariff_unit": "per_1m_tokens",
        "input_micro_usd": 750_000,
        "output_micro_usd": 4_500_000,
        "cached_read_micro_usd": 75_000,
        "cached_write_micro_usd": None,
        "fixed_micro_usd": 0,
        "source_url": "https://developers.openai.com/api/docs/pricing",
        "verified_status": "official_verified",
    },
    {
        "id": "self_managed_openai:gpt-5.4:2026-03-05",
        "provider": "self_managed_openai",
        "model": "gpt-5.4",
        "capability": "coding_session",
        "tariff_unit": "per_1m_tokens",
        "input_micro_usd": 2_500_000,
        "output_micro_usd": 15_000_000,
        "cached_read_micro_usd": 250_000,
        "cached_write_micro_usd": None,
        "fixed_micro_usd": 0,
        "source_url": "https://developers.openai.com/api/docs/pricing",
        "verified_status": "official_verified",
    },
    {
        "id": "self_managed_openai:gpt-4o-mini:2025-01-01",
        "provider": "self_managed_openai",
        "model": "gpt-4o-mini",
        "capability": "coding_session",
        "tariff_unit": "per_1m_tokens",
        "input_micro_usd": 150_000,
        "output_micro_usd": 600_000,
        "cached_read_micro_usd": 75_000,
        "cached_write_micro_usd": None,
        "fixed_micro_usd": 0,
        "source_url": "https://developers.openai.com/api/docs/pricing",
        "verified_status": "official_verified",
    },
    {
        "id": "self_managed_openai:gpt-6-sol:2026-10-01",
        "provider": "self_managed_openai",
        "model": "gpt-6-sol",
        "capability": "coding_session",
        "tariff_unit": "per_1m_tokens",
        "input_micro_usd": 2_000_000,
        "output_micro_usd": 10_000_000,
        "cached_read_micro_usd": 200_000,
        "cached_write_micro_usd": None,
        "fixed_micro_usd": 0,
        "source_url": "https://developers.openai.com/api/docs/pricing",
        "verified_status": "official_verified",
    },
    # Anthropic LLMs & Managed Agents
    {
        "id": "anthropic:claude-sonnet-5-5:2026-04-01",
        "provider": "anthropic",
        "model": "claude-sonnet-5-5",
        "capability": "llm",
        "tariff_unit": "per_1m_tokens",
        "input_micro_usd": 2_000_000,
        "output_micro_usd": 10_000_000,
        "cached_read_micro_usd": 100_000,
        "cached_write_micro_usd": 2_500_000,
        "fixed_micro_usd": 0,
        "source_url": "https://platform.claude.com/docs/en/about-claude/pricing",
        "verified_status": "official_verified",
    },
    {
        "id": "anthropic:claude-sonnet-4-5:2025-10-01",
        "provider": "anthropic",
        "model": "claude-sonnet-4-5",
        "capability": "llm",
        "tariff_unit": "per_1m_tokens",
        "input_micro_usd": 3_000_000,
        "output_micro_usd": 15_000_000,
        "cached_read_micro_usd": 300_000,
        "cached_write_micro_usd": 3_750_000,
        "fixed_micro_usd": 0,
        "source_url": "https://platform.claude.com/docs/en/about-claude/pricing",
        "verified_status": "official_verified",
    },
    {
        "id": "claude_managed:claude-sonnet-5-5:2026-04-01",
        "provider": "claude_managed",
        "model": "claude-sonnet-5-5",
        "capability": "coding_session",
        "tariff_unit": "per_1m_tokens_plus_session",
        "input_micro_usd": 2_000_000,
        "output_micro_usd": 10_000_000,
        "cached_read_micro_usd": 100_000,
        "cached_write_micro_usd": 2_500_000,
        "fixed_micro_usd": 50_000,
        "source_url": "https://platform.claude.com/docs/en/about-claude/pricing",
        "verified_status": "estimated_session",
    },
    # Gemini LLMs
    {
        "id": "gemini:gemini-3.5-flash-lite:2026-06-01",
        "provider": "gemini",
        "model": "gemini-3.5-flash-lite",
        "capability": "llm",
        "tariff_unit": "per_1m_tokens",
        "input_micro_usd": 300_000,
        "output_micro_usd": 2_500_000,
        "cached_read_micro_usd": 30_000,
        "cached_write_micro_usd": None,
        "fixed_micro_usd": 0,
        "source_url": "https://ai.google.dev/gemini-api/docs/pricing",
        "verified_status": "official_verified",
    },
    {
        "id": "gemini:gemini-2.5-flash:2025-06-01",
        "provider": "gemini",
        "model": "gemini-2.5-flash",
        "capability": "llm",
        "tariff_unit": "per_1m_tokens",
        "input_micro_usd": 150_000,
        "output_micro_usd": 600_000,
        "cached_read_micro_usd": 15_000,
        "cached_write_micro_usd": None,
        "fixed_micro_usd": 0,
        "source_url": "https://ai.google.dev/gemini-api/docs/pricing",
        "verified_status": "official_verified",
    },
    # Speech / TTS
    {
        "id": "openai_realtime:gpt-4o-mini-tts:2025-03-20",
        "provider": "openai_realtime",
        "model": "gpt-4o-mini-tts",
        "capability": "tts",
        "tariff_unit": "per_minute",
        "input_micro_usd": 15_000,
        "output_micro_usd": 0,
        "cached_read_micro_usd": None,
        "cached_write_micro_usd": None,
        "fixed_micro_usd": 0,
        "source_url": "https://developers.openai.com/api/docs/pricing",
        "verified_status": "official_verified",
    },
    {
        "id": "elevenlabs:eleven_multilingual_v2:2026-01-01",
        "provider": "elevenlabs",
        "model": "eleven_multilingual_v2",
        "capability": "tts",
        "tariff_unit": "per_1k_chars",
        "input_micro_usd": 180_000,
        "output_micro_usd": 0,
        "cached_read_micro_usd": None,
        "cached_write_micro_usd": None,
        "fixed_micro_usd": 0,
        "source_url": "https://elevenlabs.io/pricing",
        "verified_status": "estimated_infra",
    },
    {
        "id": "gemini_tts:gemini-2.5-flash-preview-tts:2026-01-01",
        "provider": "gemini_tts",
        "model": "gemini-2.5-flash-preview-tts",
        "capability": "tts",
        "tariff_unit": "per_minute",
        "input_micro_usd": 12_000,
        "output_micro_usd": 0,
        "cached_read_micro_usd": None,
        "cached_write_micro_usd": None,
        "fixed_micro_usd": 0,
        "source_url": "https://ai.google.dev/gemini-api/docs/pricing",
        "verified_status": "estimated_infra",
    },
    {
        "id": "edge_tts:edge-tts:2026-01-01",
        "provider": "edge_tts",
        "model": "edge-tts",
        "capability": "tts",
        "tariff_unit": "per_minute",
        "input_micro_usd": 0,
        "output_micro_usd": 0,
        "cached_read_micro_usd": None,
        "cached_write_micro_usd": None,
        "fixed_micro_usd": 0,
        "source_url": "https://github.com/rany2/edge-tts",
        "verified_status": "official_verified",
    },
    {
        "id": "local_system:system:2026-01-01",
        "provider": "local_system",
        "model": "system",
        "capability": "tts",
        "tariff_unit": "per_minute",
        "input_micro_usd": 0,
        "output_micro_usd": 0,
        "cached_read_micro_usd": None,
        "cached_write_micro_usd": None,
        "fixed_micro_usd": 0,
        "source_url": "local://system-tts",
        "verified_status": "official_verified",
    },
    # Local rendering & publishing infrastructure
    {
        "id": "local_worker:web_canvas:2026-12-13",
        "provider": "local_worker",
        "model": "web_canvas",
        "capability": "render",
        "tariff_unit": "per_render",
        "input_micro_usd": 200,  # ~200 micro-USD per video second local compute estimate
        "output_micro_usd": 0,
        "cached_read_micro_usd": None,
        "cached_write_micro_usd": None,
        "fixed_micro_usd": 5_000,
        "source_url": "local://worker-compute-estimate",
        "verified_status": "estimated_infra",
    },
    {
        "id": "youtube:data_api_v3:2026-12-13",
        "provider": "youtube",
        "model": "videos.insert",
        "capability": "publish",
        "tariff_unit": "per_upload",
        "input_micro_usd": 0,
        "output_micro_usd": 0,
        "cached_read_micro_usd": None,
        "cached_write_micro_usd": None,
        "fixed_micro_usd": 0,
        "source_url": "https://developers.google.com/youtube/v3/determine_quota_cost",
        "verified_status": "official_verified",
    },
    {
        "id": "instagram:graph_api:2026-12-13",
        "provider": "instagram",
        "model": "ig_user_media",
        "capability": "publish",
        "tariff_unit": "per_upload",
        "input_micro_usd": 0,
        "output_micro_usd": 0,
        "cached_read_micro_usd": None,
        "cached_write_micro_usd": None,
        "fixed_micro_usd": 0,
        "source_url": "https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/media",
        "verified_status": "official_verified",
    },
]

_REASONING_MULTIPLIERS = {
    None: 1.0,
    "none": 1.0,
    "minimal": 1.05,
    "low": 1.15,
    "medium": 1.35,
    "high": 1.75,
    "xhigh": 2.25,
    "max": 2.6,
}


def micro_to_usd(micro: int | None) -> float | None:
    if micro is None:
        return None
    return round(micro / MICRO, 6)


def usd_to_micro(usd: float | int) -> int:
    return int(round(float(usd) * MICRO))


def ensure_price_cards(session) -> dict[str, PriceCard]:
    existing = {row.id: row for row in session.scalars(select(PriceCard))}
    for item in BUILTIN_PRICE_CARDS:
        if item["id"] in existing:
            continue
        effective = item["id"].rsplit(":", 1)[-1]
        row = PriceCard(
            id=item["id"],
            provider=item["provider"],
            model=item["model"],
            capability=item["capability"],
            tariff_unit=item["tariff_unit"],
            input_micro_usd=item["input_micro_usd"],
            output_micro_usd=item["output_micro_usd"],
            cached_read_micro_usd=item["cached_read_micro_usd"],
            cached_write_micro_usd=item["cached_write_micro_usd"],
            fixed_micro_usd=item["fixed_micro_usd"],
            region="global",
            tier="standard",
            effective_from=effective,
            effective_until=None,
            source_url=item["source_url"],
            verified_at=VERIFIED_DATE,
            verified_status=item["verified_status"],
            metadata_json={},
        )
        session.add(row)
        existing[row.id] = row
    session.flush()
    return existing


def lookup_price_card(
    session,
    *,
    provider: str,
    model: str,
    capability: str | None = None,
    as_of: str | None = None,
) -> PriceCard | None:
    ensure_price_cards(session)
    cutoff = as_of or now()[:10]
    query = select(PriceCard).where(
        PriceCard.provider == provider,
        PriceCard.model == model,
        PriceCard.effective_from <= cutoff,
    )
    if capability:
        query = query.where(PriceCard.capability == capability)
    rows = list(session.scalars(query.order_by(PriceCard.effective_from.desc())))
    for row in rows:
        if row.effective_until is None or row.effective_until > cutoff:
            return row
    # Check env override STUDIO_STAGE1_RATES_JSON if present
    try:
        override = json.loads(os.getenv("STUDIO_STAGE1_RATES_JSON", "{}"))
        pair = override.get(model)
        if isinstance(pair, list) and len(pair) == 2:
            return PriceCard(
                id=f"env:{provider}:{model}",
                provider=provider,
                model=model,
                capability=capability or "llm",
                tariff_unit="per_1m_tokens",
                input_micro_usd=usd_to_micro(float(pair[0])),
                output_micro_usd=usd_to_micro(float(pair[1])),
                cached_read_micro_usd=None,
                cached_write_micro_usd=None,
                fixed_micro_usd=0,
                region="global",
                tier="override",
                effective_from=cutoff,
                source_url="env://STUDIO_STAGE1_RATES_JSON",
                verified_at=VERIFIED_DATE,
                verified_status="override",
            )
    except (TypeError, ValueError):
        pass
    # Fallback to legacy rates table if model is registered there
    if model in LEGACY_STAGE1_RATES and capability in (None, "llm", "coding_session"):
        in_usd, out_usd = LEGACY_STAGE1_RATES[model]
        return PriceCard(
            id=f"legacy:{provider}:{model}",
            provider=provider,
            model=model,
            capability=capability or "llm",
            tariff_unit="per_1m_tokens",
            input_micro_usd=usd_to_micro(in_usd),
            output_micro_usd=usd_to_micro(out_usd),
            cached_read_micro_usd=None,
            cached_write_micro_usd=None,
            fixed_micro_usd=0,
            region="global",
            tier="legacy",
            effective_from="2026-01-01",
            source_url="internal://story.RATES",
            verified_at=VERIFIED_DATE,
            verified_status="official_verified",
        )
    return None


def compute_token_cost_micro(
    card: PriceCard,
    *,
    input_tokens: int,
    output_tokens: int,
    cached_read_tokens: int = 0,
    cached_write_tokens: int = 0,
    include_fixed: bool = False,
) -> int:
    in_rate = int(card.input_micro_usd or 0)
    out_rate = int(card.output_micro_usd or 0)
    cache_r = int(card.cached_read_micro_usd) if card.cached_read_micro_usd is not None else in_rate
    cache_w = int(card.cached_write_micro_usd) if card.cached_write_micro_usd is not None else in_rate
    non_cached_in = max(0, int(input_tokens) - int(cached_read_tokens) - int(cached_write_tokens))
    total = (
        non_cached_in * in_rate
        + int(cached_read_tokens) * cache_r
        + int(cached_write_tokens) * cache_w
        + int(output_tokens) * out_rate
    ) // 1_000_000
    if include_fixed:
        total += int(card.fixed_micro_usd or 0)
    return int(total)


def _resolve_stage_defaults(session, workspace_id: str, request: CreateVideo) -> tuple[dict[str, str], dict[str, str]]:
    ws = session.get(Workspace, workspace_id)
    settings = Settings.model_validate(ws.settings if ws else {})
    pref1 = settings.model_preferences.stage1
    pref2 = settings.model_preferences.stage2
    s1_prov = request.stage1.provider
    s1_model = request.stage1.model
    if s1_prov == "auto":
        s1_prov = pref1.provider if pref1 else "openai"
    if not s1_model:
        s1_model = (
            pref1.model
            if pref1 and pref1.provider == s1_prov
            else {"openai": "gpt-5.4-mini", "anthropic": "claude-sonnet-5-5", "gemini": "gemini-3.5-flash-lite"}.get(
                s1_prov, "gpt-5.4-mini"
            )
        )
    s2_prov = request.stage2.provider
    s2_model = request.stage2.model
    if s2_prov == "auto":
        s2_prov = pref2.provider if pref2 else (
            "self_managed_openai" if request.stage2.execution_mode == "self_hosted" else "openai_agents"
        )
    if not s2_model:
        s2_model = (
            pref2.model
            if pref2 and pref2.provider == s2_prov
            else {
                "openai_agents": "gpt-6-sol",
                "claude_managed": "claude-sonnet-5-5",
                "self_managed_openai": "gpt-5.4-mini",
            }.get(s2_prov, "gpt-6-sol")
        )
    return (
        {"provider": s1_prov, "model": s1_model, "effort": request.stage1.reasoning_effort or (pref1.reasoning_effort if pref1 else None)},
        {"provider": s2_prov, "model": s2_model, "effort": request.stage2.reasoning_effort or (pref2.reasoning_effort if pref2 else None)},
    )


def build_quote_breakdown(
    session,
    *,
    workspace_id: str,
    request: CreateVideo,
    as_of: str | None = None,
    plan: dict | None = None,
) -> dict[str, Any]:
    ensure_price_cards(session)
    if plan:
        selections = plan["applied"]["model_selection"]
        role_policy = plan["applied"].get("agent_model_policy") or {}
        coding = role_policy.get("video_coder") if plan["execution"]["workflow_engine"] == "langgraph_v1" else None
        s1, s2 = (
            {"provider": selection["provider"], "model": selection["model"], "effort": selection["reasoning_effort"]}
            for selection in (selections["stage1"], coding or selections["stage2"])
        )
    else:
        s1, s2 = _resolve_stage_defaults(session, workspace_id, request)
    applied = request.applied()
    render = applied["render"]
    duration = float(request.target_duration_seconds)
    langgraph = bool(
        (request.execution and request.execution.workflow_engine == "langgraph_v1")
        or Settings.model_validate(session.get(Workspace, workspace_id).settings).default_workflow_engine == "langgraph_v1"
    )
    if plan:
        langgraph = plan["execution"]["workflow_engine"] == "langgraph_v1"
    scene_count = max(2, round(duration / 6.0))
    max_screenplay_scenes = int(plan["applied"].get("max_screenplay_scenes", scene_count)) if plan else scene_count
    source_budget = int(applied.get("source_budget", 6))
    quote_critic = bool(plan and plan["applied"].get("critique_evidence_version") == CRITIQUE_EVIDENCE_VERSION)

    unknown_components: list[dict[str, str]] = []
    if plan and langgraph:
        for role, specialist in role_policy.items():
            if role == "critic" and quote_critic:
                continue
            if role != "video_coder" and (
                specialist["provider"], specialist["model"], specialist["reasoning_effort"]
            ) != (s1["provider"], s1["model"], s1["effort"]):
                unknown_components.append({
                    "stage": role, "provider": specialist["provider"], "model": specialist["model"],
                    "reason": "This specialist override is not modeled in the aggregate research estimate.",
                })
    tariff_snapshot: dict[str, Any] = {}
    line_items: list[dict[str, Any]] = []
    critic_expected = critic_high = 0
    if quote_critic:
        critic = role_policy.get("critic") or {}
        if critic.get("capabilities", {}).get("vision"):
            provider, model = critic["provider"], critic["model"]
            card = lookup_price_card(session, provider=provider, model=model, capability="llm", as_of=as_of)
            if card:
                tariff_snapshot[f"creative_critique:{provider}:{model}"] = {
                    "id": card.id, "input_micro_usd": card.input_micro_usd, "output_micro_usd": card.output_micro_usd,
                    "source_url": card.source_url, "verified_status": card.verified_status,
                }
                critic_expected = compute_token_cost_micro(
                    card, input_tokens=CRITIQUE_MAX_SAMPLES * VISION_TOKENS_PER_IMAGE + 3500,
                    output_tokens=CRITIQUE_MAX_OUTPUT_TOKENS,
                )
                critic_high = int(critic_expected * 1.55) * (1 + int(plan["execution"]["max_repair_cycles"]))
            else:
                unknown_components.append({"stage": "creative_critique", "provider": provider, "model": model,
                                           "reason": "No verified price card for the frame-based creative review."})
            line_items.append({
                "category": "creative_critique", "scope": "shared", "provider": provider, "model": model,
                "low_micro_usd": 0, "expected_micro_usd": critic_expected,
                "conservative_micro_usd": critic_high, "known": card is not None,
            })

    if plan and plan["applied"].get("script_review_version"):
        reviewer = role_policy["critic"]
        provider, model = reviewer["provider"], reviewer["model"]
        card = lookup_price_card(session, provider=provider, model=model, capability="llm", as_of=as_of)
        expected = compute_token_cost_micro(card, input_tokens=6000, output_tokens=1600) if card else 0
        if card:
            tariff_snapshot[f"script_review:{provider}:{model}"] = {
                "id": card.id, "input_micro_usd": card.input_micro_usd, "output_micro_usd": card.output_micro_usd,
                "source_url": card.source_url, "verified_status": card.verified_status,
            }
        else:
            unknown_components.append({"stage": "script_review", "provider": provider, "model": model,
                                       "reason": "No verified price card for screenplay review."})
        line_items.append({"category": "script_review", "scope": "shared", "provider": provider, "model": model,
                           "low_micro_usd": 0, "expected_micro_usd": expected,
                           "conservative_micro_usd": 2 * expected, "known": card is not None})
        critic_expected += expected
        critic_high += 2 * expected

    native = request.execution.av_evaluator if request.execution else None
    if native and native.authorized:
        from .evaluation.dispatch import estimate

        if not langgraph or request.execution.graph_version != "3.0.0":
            raise Error("UNSUPPORTED_CAPABILITY", "Native review requires production graph 3.", 422)
        forecast, tariff = estimate(session, native.model, duration)
        if native.max_cost_usd is not None and forecast > usd_to_micro(native.max_cost_usd):
            raise Error("QUOTA_EXCEEDED", "Native review forecast exceeds the selected per-cut limit.", 402)
        cycles = plan["execution"]["max_repair_cycles"] if plan else request.execution.max_repair_cycles
        maximum = forecast * (1 + cycles)
        tariff_snapshot[f"av_evaluation:gemini:{native.model}"] = {"id": tariff}
        line_items.append({"category": "av_evaluation", "scope": "shared", "provider": "gemini", "model": native.model,
                           "low_micro_usd": 0, "expected_micro_usd": forecast,
                           "conservative_micro_usd": maximum, "known": True})
        critic_expected += forecast
        critic_high += maximum

    # 1. Stage 1 Research + Creative Agents
    tier = request.stage1.service_tier
    if tier in {"flex", "priority", "auto"}:
        unknown_components.append({
            "stage": "stage1_creative", "provider": s1["provider"], "model": s1["model"],
            "reason": f"The selected {tier} service tier is not independently priced. The known estimate uses standard rates.",
        })
    s1_card = lookup_price_card(session, provider=s1["provider"], model=s1["model"], capability="llm", as_of=as_of)
    s1_mult = _REASONING_MULTIPLIERS.get(s1["effort"], 1.0)
    s1_in = (3500 + source_budget * 700 + len(request.reference_asset_ids) * (1200 if request.reference_vision else 200)) * (
        3 if langgraph else 1
    )
    s1_out = int((2400 + scene_count * 450) * (2.2 if langgraph else 1.0) * s1_mult)
    s1_cached = int(s1_in * 0.25) if langgraph else 0
    if s1_card:
        tariff_snapshot[f"stage1:{s1['provider']}:{s1['model']}"] = {
            "id": s1_card.id,
            "input_micro_usd": s1_card.input_micro_usd,
            "output_micro_usd": s1_card.output_micro_usd,
            "cached_read_micro_usd": s1_card.cached_read_micro_usd,
            "source_url": s1_card.source_url,
            "verified_status": s1_card.verified_status,
        }
        s1_expected = compute_token_cost_micro(
            s1_card, input_tokens=s1_in, output_tokens=s1_out, cached_read_tokens=s1_cached
        )
        s1_low = int(s1_expected * 0.7)
        s1_high = int(s1_expected * 1.55)
    else:
        s1_low = s1_expected = s1_high = 0
        unknown_components.append(
            {
                "stage": "stage1_creative",
                "provider": s1["provider"],
                "model": s1["model"],
                "reason": "No verified price card found for Stage 1 model.",
            }
        )
    line_items.append(
        {
            "category": "stage1_creative",
            "scope": "shared",
            "provider": s1["provider"],
            "model": s1["model"],
            "low_micro_usd": s1_low,
            "expected_micro_usd": s1_expected,
            "conservative_micro_usd": s1_high,
            "known": s1_card is not None,
        }
    )

    # 2. Voice / Speech Synthesis
    voice_config = (plan["applied"].get("voice_selection", {}).get("voice_config") or {}) if plan else (
        request.voice_config.model_dump(mode="json") if request.voice_config else {}
    )
    speech_prov = voice_config.get("provider_id") or "openai_realtime"
    speech_model = voice_config.get("model_id") or {
        "openai_realtime": "gpt-4o-mini-tts",
        "elevenlabs": "eleven_multilingual_v2",
        "gemini_tts": "gemini-2.5-flash-preview-tts",
        "edge_tts": "edge-tts",
        "local_system": "system",
    }.get(speech_prov, "system")
    if not render.get("narration", True):
        tts_low = tts_exp = tts_high = 0
        tts_known = True
    else:
        tts_card = lookup_price_card(session, provider=speech_prov, model=speech_model, capability="tts", as_of=as_of)
        if tts_card:
            tariff_snapshot[f"tts:{speech_prov}:{speech_model}"] = {
                "id": tts_card.id,
                "unit": tts_card.tariff_unit,
                "rate_micro_usd": tts_card.input_micro_usd,
                "source_url": tts_card.source_url,
                "verified_status": tts_card.verified_status,
            }
            if tts_card.tariff_unit == "per_1k_chars":
                est_chars = max(120, int(duration * 14))
                tts_exp = (est_chars * int(tts_card.input_micro_usd or 0)) // 1000
            else:
                tts_exp = int((duration / 60.0) * int(tts_card.input_micro_usd or 0))
            tts_low = int(tts_exp * 0.85)
            tts_high = int(tts_exp * 1.25)
            tts_known = True
        else:
            tts_low = tts_exp = tts_high = 0
            tts_known = False
            unknown_components.append(
                {
                    "stage": "audio_tts",
                    "provider": speech_prov,
                    "model": speech_model,
                    "reason": "Speech provider tariff is unavailable.",
                }
            )
    line_items.append(
        {
            "category": "audio_tts",
            "scope": "shared",
            "provider": speech_prov,
            "model": speech_model,
            "low_micro_usd": tts_low,
            "expected_micro_usd": tts_exp,
            "conservative_micro_usd": tts_high,
            "known": tts_known,
        }
    )

    # 3. Stage 2 Video Coding Agent (shared canonical source)
    s2_card = lookup_price_card(session, provider=s2["provider"], model=s2["model"], capability="coding_session", as_of=as_of)
    if s2_card is None:
        s2_card = lookup_price_card(session, provider="openai", model=s2["model"], capability="llm", as_of=as_of)
    s2_mult = _REASONING_MULTIPLIERS.get(s2["effort"], 1.0)
    s2_in = 45_000 + scene_count * 14_000
    s2_out = int((6_500 + scene_count * 2_200) * s2_mult)
    s2_cached = int(s2_in * 0.40)
    if s2_card:
        tariff_snapshot[f"stage2:{s2['provider']}:{s2['model']}"] = {
            "id": s2_card.id,
            "input_micro_usd": s2_card.input_micro_usd,
            "output_micro_usd": s2_card.output_micro_usd,
            "cached_read_micro_usd": s2_card.cached_read_micro_usd,
            "fixed_micro_usd": s2_card.fixed_micro_usd,
            "source_url": s2_card.source_url,
            "verified_status": s2_card.verified_status,
        }
        s2_exp = compute_token_cost_micro(
            s2_card,
            input_tokens=s2_in,
            output_tokens=s2_out,
            cached_read_tokens=s2_cached,
            include_fixed=True,
        )
        s2_low = int(s2_exp * 0.65)
        s2_upper_inputs = 45_000 + max(scene_count, max_screenplay_scenes) * 14_000
        s2_upper_outputs = int((6_500 + max(scene_count, max_screenplay_scenes) * 2_200) * s2_mult)
        s2_high = int(compute_token_cost_micro(
            s2_card, input_tokens=s2_upper_inputs, output_tokens=s2_upper_outputs,
            cached_read_tokens=int(s2_upper_inputs * 0.40), include_fixed=True,
        ) * 1.90)
        if s2_card.verified_status == "estimated_session":
            unknown_components.append(
                {
                    "stage": "stage2_coding",
                    "provider": s2["provider"],
                    "model": s2["model"],
                    "reason": "Managed coding session container/tool surcharge is an estimate; provider invoice determines final settlement.",
                }
            )
    else:
        s2_low = s2_exp = s2_high = 0
        unknown_components.append(
            {
                "stage": "stage2_coding",
                "provider": s2["provider"],
                "model": s2["model"],
                "reason": "No verified price card found for Stage 2 coding model.",
            }
        )
    line_items.append(
        {
            "category": "stage2_coding",
            "scope": "shared",
            "provider": s2["provider"],
            "model": s2["model"],
            "low_micro_usd": s2_low,
            "expected_micro_usd": s2_exp,
            "conservative_micro_usd": s2_high,
            "known": s2_card is not None,
        }
    )

    # 4. Canonical render + QA infrastructure
    render_card = lookup_price_card(session, provider="local_worker", model="web_canvas", capability="render", as_of=as_of)
    canon_render_exp = int(render_card.fixed_micro_usd + duration * (render_card.input_micro_usd or 0)) if render_card else 10_000
    line_items.append(
        {
            "category": "canonical_render_qa",
            "scope": "shared",
            "provider": "local_worker",
            "model": "web_canvas",
            "low_micro_usd": int(canon_render_exp * 0.8),
            "expected_micro_usd": canon_render_exp,
            "conservative_micro_usd": int(canon_render_exp * 1.4),
            "known": True,
        }
    )

    profile_snap = request.production_profile.model_dump(mode="json") if request.production_profile else None
    assembly_exp = 0
    assembly_high = 0
    if duration > 180 or (profile_snap and profile_snap.get("kind") == "long"):
        assembly_exp = max(15_000, int(duration * 60))
        assembly_high = int(assembly_exp * 1.5)
        line_items.append(
            {
                "category": "program_assembly",
                "scope": "shared",
                "provider": "local_worker",
                "model": "trusted_ffmpeg_assembly",
                "low_micro_usd": int(assembly_exp * 0.8),
                "expected_micro_usd": assembly_exp,
                "conservative_micro_usd": assembly_high,
                "known": True,
            }
        )

    # 5. Multi-platform targets & incremental adaptation costs
    targets_payload = plan["targets"] if plan else [t.model_dump(mode="json") for t in request.targets]
    if not targets_payload:
        # Default logical target from aspect_ratio / stage3
        targets_payload = [
            {
                "platform": "youtube" if request.aspect_ratio == "16:9" else "instagram",
                "surface": "standard" if request.aspect_ratio == "16:9" else "reels",
                "export_only": not bool(request.stage3.destination_account_ids),
            }
        ]
    canon_w, canon_h = int(render["width"]), int(render["height"])
    seen_fps: set[str] = set()
    target_summaries: list[dict[str, Any]] = []
    inc_low = inc_exp = inc_high = 0
    for t in targets_payload:
        profile = resolve_profile(session, platform=t["platform"], surface=t["surface"], profile_id=t.get("profile_id"))
        validate_duration_for_profile(duration, profile)
        tw, th, taspect = resolve_target_dimensions(profile, render)
        strategy = determine_adaptation_strategy(
            canonical_width=canon_w,
            canonical_height=canon_h,
            target_width=tw,
            target_height=th,
        )
        fp = build_render_fingerprint(
            source_version_sha="quote_preview",
            width=tw,
            height=th,
            fps=int(render["fps"]),
            codec=str(render.get("codec", "h264")),
            crf=int(render.get("crf", 22)),
            narration=bool(render.get("narration", True)),
            caption=bool(render.get("caption", True)),
            music=str(render.get("music", "auto")),
            aspect_ratio=taspect,
        )
        reused = fp in seen_fps or strategy == "reuse_encode"
        seen_fps.add(fp)
        if strategy == "reuse_encode" or reused:
            # Byte reuse: only per-target cover/caption/QA metadata verification overhead
            t_exp = 1_500
        elif strategy == "transcode":
            t_exp = max(4_000, int(canon_render_exp * 0.5))
        else:
            # source_reflow: coding agent adapts layout for divergent aspect ratio + new render + QA
            reflow_coding = int(s2_exp * 0.35) if s2_exp else 25_000
            t_exp = reflow_coding + canon_render_exp + 2_000
        t_low = int(t_exp * 0.8)
        t_high = int(t_exp * 1.45)
        inc_low += t_low
        inc_exp += t_exp
        inc_high += t_high
        target_summaries.append(
            {
                "platform": profile.platform,
                "surface": profile.surface,
                "profile_id": profile.id,
                "width": tw,
                "height": th,
                "aspect_ratio": taspect,
                "adaptation_strategy": strategy,
                "reuses_canonical_bytes": strategy == "reuse_encode",
                "render_fingerprint": fp,
                "expected_micro_usd": t_exp,
            }
        )

    line_items.append(
        {
            "category": "platform_adaptation_and_qa",
            "scope": "incremental",
            "provider": "multi_target",
            "model": f"{len(target_summaries)}_targets_{len(seen_fps)}_unique_renders",
            "low_micro_usd": inc_low,
            "expected_micro_usd": inc_exp,
            "conservative_micro_usd": inc_high,
            "known": True,
        }
    )

    # 6. Expected retry/repair allowance (heuristic until sufficient real runs)
    repair_cycles = int(request.execution.max_repair_cycles if request.execution else 1)
    retry_prob = 0.15 if repair_cycles > 0 else 0.0
    retry_exp = int((s2_exp * 0.30 + canon_render_exp) * retry_prob)
    retry_high = int((s2_exp * 0.65 + canon_render_exp) * max(0.35, retry_prob * 2))
    line_items.append(
        {
            "category": "expected_repairs_and_retries",
            "scope": "shared",
            "provider": s2["provider"],
            "model": s2["model"],
            "low_micro_usd": 0,
            "expected_micro_usd": retry_exp,
            "conservative_micro_usd": retry_high,
            "known": True,
        }
    )

    shared_expected = s1_expected + tts_exp + s2_exp + canon_render_exp + assembly_exp + retry_exp + critic_expected
    low_total = s1_low + tts_low + s2_low + int(canon_render_exp * 0.8) + int(assembly_exp * 0.8) + inc_low
    exp_total = shared_expected + inc_exp
    high_total = s1_high + tts_high + s2_high + int(canon_render_exp * 1.4) + assembly_high + inc_high + retry_high + critic_high

    confidence = "contains_unknowns" if unknown_components else "heuristic"

    # Lower-cost model alternative comparison (transparent, never auto-switched)
    cheap_s1_card = lookup_price_card(session, provider="openai", model="gpt-4o-mini", capability="llm", as_of=as_of)
    cheap_s2_card = lookup_price_card(session, provider="self_managed_openai", model="gpt-5.4-mini", capability="coding_session", as_of=as_of)
    alt_expected = None
    if cheap_s1_card and cheap_s2_card:
        alt_s1 = compute_token_cost_micro(cheap_s1_card, input_tokens=s1_in, output_tokens=int(s1_out / max(1.0, s1_mult)))
        alt_s2 = compute_token_cost_micro(cheap_s2_card, input_tokens=s2_in, output_tokens=int(s2_out / max(1.0, s2_mult)), cached_read_tokens=s2_cached)
        alt_expected = alt_s1 + tts_exp + alt_s2 + canon_render_exp + inc_exp + critic_expected

    return {
        "stage1": s1,
        "stage2": s2,
        "targets": target_summaries,
        "unique_renders_count": len(seen_fps),
        "target_count": len(target_summaries),
        "shared_expected_micro_usd": shared_expected,
        "incremental_expected_micro_usd": inc_exp,
        "low_micro_usd": low_total,
        "expected_micro_usd": exp_total,
        "conservative_micro_usd": high_total,
        "low_usd": micro_to_usd(low_total),
        "expected_usd": micro_to_usd(exp_total),
        "conservative_usd": micro_to_usd(high_total),
        "shared_expected_usd": micro_to_usd(shared_expected),
        "incremental_expected_usd": micro_to_usd(inc_exp),
        "line_items": line_items,
        "unknown_components": unknown_components,
        "tariff_snapshot": tariff_snapshot,
        "confidence": confidence,
        "assumptions": {
            "duration_seconds": duration,
            "production_profile": profile_snap,
            "scene_count": scene_count,
            "max_screenplay_scenes": max_screenplay_scenes,
            "langgraph_multi_agent": langgraph,
            "stage1_reasoning_effort": s1["effort"],
            "stage2_reasoning_effort": s2["effort"],
            "retry_probability": retry_prob,
            "calibration_sample_count": 0,
            "calibration_note": "Tariff-based estimate. AVS has not calibrated this range against matched settled jobs.",
            "cap_disclosure": (
                "A spending ceiling blocks new unauthorized paid dispatches. Previously accepted external coding "
                "or video sessions may finish incurring provider charges beyond AVS immediate abort control."
            ),
        },
        "lower_cost_comparison": {
            "stage1_model": "openai/gpt-4o-mini",
            "stage2_model": "self_managed_openai/gpt-5.4-mini",
            "expected_usd": micro_to_usd(alt_expected),
            "savings_usd": micro_to_usd(max(0, exp_total - alt_expected)) if alt_expected is not None else None,
        }
        if alt_expected is not None
        else None,
    }


def create_production_quote(
    session,
    *,
    workspace_id: str,
    user_id: str,
    project_id: str | None,
    request: CreateVideo,
    ceiling_usd: float | None = None,
    conf=None,
) -> ProductionQuote:
    from .workflow import resolve_production_plan

    lock_workspace(session, workspace_id)
    if project_id != request.project_id:
        raise Error("QUOTE_PLAN_MISMATCH", "The quote project does not match the production request.", 409)
    if ceiling_usd is not None and usd_to_micro(ceiling_usd) != usd_to_micro(request.generation.max_cost):
        raise Error("QUOTE_AMOUNT_MISMATCH", "The quote ceiling must match generation.max_cost.", 422)
    request, _, _, _, req_snapshot = resolve_production_plan(
        session, workspace_id, user_id, request, conf=conf, allow_gated_profile=True
    )
    breakdown = build_quote_breakdown(session, workspace_id=workspace_id, request=request, plan=req_snapshot)
    req_hash = digest(req_snapshot)
    ceiling_micro = req_snapshot["ceiling_micro_usd"]
    expires = (utcnow() + timedelta(minutes=30)).isoformat()
    row = ProductionQuote(
        id=uid(),
        workspace_id=workspace_id,
        project_id=project_id,
        user_id=user_id,
        quote_hash="",
        request_hash=req_hash,
        request_snapshot=req_snapshot,
        targets_snapshot=breakdown["targets"],
        model_policy_snapshot={"stage1": breakdown["stage1"], "stage2": breakdown["stage2"]},
        tariff_snapshot=breakdown["tariff_snapshot"],
        low_micro_usd=breakdown["low_micro_usd"],
        expected_micro_usd=breakdown["expected_micro_usd"],
        conservative_micro_usd=breakdown["conservative_micro_usd"],
        shared_expected_micro_usd=breakdown["shared_expected_micro_usd"],
        incremental_expected_micro_usd=breakdown["incremental_expected_micro_usd"],
        unknown_components=breakdown["unknown_components"],
        assumptions=breakdown["assumptions"]
        | {"line_items": breakdown["line_items"], "lower_cost_comparison": breakdown["lower_cost_comparison"]},
        confidence=breakdown["confidence"],
        ceiling_micro_usd=ceiling_micro,
        authorization_status="pending",
        expires_at=expires,
        created_at=now(),
    )
    row.quote_hash = _quote_digest(row)
    session.add(row)
    session.flush()
    return row


def _quote_digest(row: ProductionQuote) -> str:
    return digest({
        "request_hash": row.request_hash,
        "targets": row.targets_snapshot,
        "model_policy": row.model_policy_snapshot,
        "tariffs": row.tariff_snapshot,
        "low_micro_usd": row.low_micro_usd,
        "expected_micro_usd": row.expected_micro_usd,
        "conservative_micro_usd": row.conservative_micro_usd,
        "ceiling_micro_usd": row.ceiling_micro_usd,
        "expires_at": row.expires_at,
    })


def require_current_quote(session, *, workspace_id: str, actor_id: str, quote_id: str) -> ProductionQuote:
    row = session.get(ProductionQuote, quote_id)
    if row is None or row.workspace_id != workspace_id or row.user_id != actor_id:
        raise Error("NOT_FOUND", "Production quote not found.", 404)
    if row.expires_at <= now():
        raise Error("QUOTE_EXPIRED", "This cost quote has expired. Calculate a fresh quote.", 409)
    if row.authorization_status == "consumed":
        raise Error("QUOTE_CONSUMED", "This quote was already used. Calculate a fresh quote.", 409)
    if (
        row.authorization_status not in {"pending", "authorized"}
        or (row.authorization_status == "authorized" and row.authorized_by != actor_id)
        or row.request_snapshot.get("schema_version") != PRODUCTION_PLAN_VERSION
        or not compare_digest(row.request_hash, digest(row.request_snapshot))
        or not compare_digest(row.quote_hash, _quote_digest(row))
    ):
        raise Error("QUOTE_STALE", "This quote must be recalculated before authorization.", 409)
    return row


def quote_dict(row: ProductionQuote) -> dict[str, Any]:
    return {
        "id": row.id,
        "workspace_id": row.workspace_id,
        "project_id": row.project_id,
        "quote_hash": row.quote_hash,
        "request_hash": row.request_hash,
        "plan_schema_version": row.request_snapshot.get("schema_version"),
        "targets": row.targets_snapshot,
        "model_policy": row.model_policy_snapshot,
        "tariff_snapshot": row.tariff_snapshot,
        "low_usd": micro_to_usd(row.low_micro_usd),
        "expected_usd": micro_to_usd(row.expected_micro_usd),
        "conservative_usd": micro_to_usd(row.conservative_micro_usd),
        "shared_expected_usd": micro_to_usd(row.shared_expected_micro_usd),
        "incremental_expected_usd": micro_to_usd(row.incremental_expected_micro_usd),
        "ceiling_usd": micro_to_usd(row.ceiling_micro_usd),
        "unknown_components": row.unknown_components,
        "assumptions": row.assumptions,
        "confidence": "heuristic" if row.confidence == "calibrated" else row.confidence,
        "authorization_status": row.authorization_status,
        "authorized_at": row.authorized_at,
        "expires_at": row.expires_at,
        "created_at": row.created_at,
    }


def _ensure_workspace_budget(session, workspace_id: str) -> WorkspaceBudget:
    ws = lock_workspace(session, workspace_id)
    settings = Settings.model_validate(ws.settings if ws else {})
    cap_micro = usd_to_micro(settings.max_daily_spend)
    wb = session.get(WorkspaceBudget, workspace_id)
    if wb is None:
        wb = WorkspaceBudget(workspace_id=workspace_id, daily_cap_micro_usd=cap_micro, updated_at=now())
        session.add(wb)
        session.flush()
    elif wb.daily_cap_micro_usd != cap_micro:
        wb.daily_cap_micro_usd = cap_micro
        wb.updated_at = now()
    return wb


def _release_expired_quote_holds(session, workspace_id: str) -> None:
    holds = session.execute(
        select(BudgetReservation, ProductionQuote)
        .join(ProductionQuote, ProductionQuote.id == BudgetReservation.quote_id)
        .where(
            BudgetReservation.workspace_id == workspace_id,
            BudgetReservation.job_id.is_(None),
            BudgetReservation.status == "active",
            ProductionQuote.expires_at <= now(),
        )
    )
    for hold, quote in holds:
        hold.status, hold.released_micro_usd, hold.updated_at = "released", hold.reserved_micro_usd, now()
        quote.authorization_status = "expired"
        session.add(BudgetMovement(
            workspace_id=workspace_id,
            reservation_id=hold.id,
            movement_type="release",
            amount_micro_usd=hold.reserved_micro_usd,
            idempotency_key=f"expire-quote:{hold.id}",
            details={"quote_id": quote.id, "reason": "quote_expired"},
        ))
    session.flush()


def workspace_budget_exposure(session, workspace_id: str) -> int:
    """UTC usage-day charges plus the remaining exposure of all open commitments."""
    start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    today_charges = session.scalar(select(func.coalesce(func.sum(BillableEvent.cost_micro_usd), 0)).where(
        BillableEvent.workspace_id == workspace_id,
        # Forecast events consume their reservation when recorded. Keep uncertain
        # dispatches counted across midnight until actual usage replaces them.
        ((BillableEvent.created_at >= start) & BillableEvent.cost_basis.in_((
            "forecast", "estimated", "observed_estimate", "provider_reported", "settled_actual", "settled",
            "invoice_reconciled",
        ))) | ((BillableEvent.cost_basis == "forecast")
               & BillableEvent.state.in_(("pending", "reconciliation_required"))),
    ))
    reservations = list(session.scalars(select(BudgetReservation).where(BudgetReservation.workspace_id == workspace_id)))
    remaining = sum(
        max(0, row.reserved_micro_usd - row.released_micro_usd - row.settled_micro_usd)
        for row in reservations if row.status == "active"
    )
    ledger_jobs = {row.job_id for row in reservations if row.job_id}
    legacy_jobs = session.scalars(select(Job).where(
        Job.workspace_id == workspace_id,
        (Job.created_at >= start) | Job.status.in_(ACTIVE_RESERVATION_JOB_STATUSES),
    ))
    return today_charges + remaining + sum(
        usd_to_micro(job.reserved) for job in legacy_jobs if job.id not in ledger_jobs
    )


def _project_budget_exposure(session, workspace_id, project_id, current_job_id=None):
    reservations = list(session.scalars(select(BudgetReservation).where(
        BudgetReservation.workspace_id == workspace_id, BudgetReservation.project_id == project_id,
    )))
    ledger_jobs = {row.job_id for row in reservations if row.job_id} | {current_job_id}
    return sum(
        max(row.settled_micro_usd, row.reserved_micro_usd - row.released_micro_usd)
        if row.status == "active" else row.settled_micro_usd
        for row in reservations
    ) + sum(
        usd_to_micro(job.reserved) for job in session.scalars(select(Job).where(
            Job.workspace_id == workspace_id, Job.project_id == project_id
        )) if job.id not in ledger_jobs
    )


def require_incremental_budget(session, workspace_id, project_id, amount, *, already_counted=0, exclude_job_id=None):
    budget = _ensure_workspace_budget(session, workspace_id)
    workspace = session.get(Workspace, workspace_id)
    if workspace.settings.get("paused"):
        raise Error("STUDIO_PAUSED", "New work is paused by the workspace administrator.")
    if workspace_budget_exposure(session, workspace_id) - already_counted + amount > budget.daily_cap_micro_usd:
        raise Error("QUOTA_EXCEEDED", "The requested budget exceeds the workspace daily limit.")
    if project_id:
        project = session.get(Project, project_id)
        if project is None or project.workspace_id != workspace_id:
            raise Error("NOT_FOUND", "Project not found.", 404)
        project_cap = project.settings.get("budget_cents")
        if project_cap is not None and _project_budget_exposure(session, workspace_id, project_id, exclude_job_id) + amount > project_cap * 10_000:
            raise Error("PROJECT_BUDGET_EXCEEDED", "The project budget ceiling cannot cover this reservation.", 402)


def authorize_job_budget_change(session, job, *, actor_id, reason, additional_micro=0):
    """Reserve the retained ceiling again, plus any explicitly authorized increase."""
    lock_workspace(session, job.workspace_id)
    reservation = session.scalar(select(BudgetReservation).where(
        BudgetReservation.workspace_id == job.workspace_id, BudgetReservation.job_id == job.id,
    ))
    if reservation is None and not job.applied.get("production_plan"):
        if additional_micro:
            from .projects import require_project_budget

            require_project_budget(session, session.get(Project, job.project_id) if job.project_id else None,
                                   micro_to_usd(additional_micro))
            require_incremental_budget(session, job.workspace_id, None, additional_micro)
            job.reserved = micro_to_usd(usd_to_micro(job.reserved) + additional_micro)
        return
    if reservation is None:
        raise Error("BUDGET_RESERVATION_REQUIRED", "This job lacks its authorized budget reservation.", 409)
    ceiling = usd_to_micro(job.reserved) + additional_micro
    current_commitment = max(0, reservation.reserved_micro_usd - reservation.released_micro_usd - reservation.settled_micro_usd)
    needed = max(0, ceiling - reservation.settled_micro_usd) - current_commitment
    if needed > 0:
        require_incremental_budget(session, job.workspace_id, job.project_id, needed)
        movement_id = uid()
        session.add(BudgetMovement(
            id=movement_id, workspace_id=job.workspace_id, reservation_id=reservation.id, job_id=job.id,
            movement_type="top_up" if additional_micro else "recommit",
            amount_micro_usd=needed, details={"reason": reason, "actor_id": actor_id},
            idempotency_key=f"authorization:{movement_id}",
        ))
    reservation.reserved_micro_usd = ceiling + reservation.released_micro_usd
    reservation.status, reservation.updated_at = "active", now()
    job.reserved = micro_to_usd(ceiling)


def production_headroom_usd(session, job, already_committed_usd=0):
    """Apply the stricter of runtime commitments and observed ledger consumption."""
    already_committed_usd += float(job.applied.get("native_review_reserved_usd", 0))
    if not job.applied.get("production_plan"):
        return job.reserved - already_committed_usd
    reservation = session.scalar(select(BudgetReservation).where(
        BudgetReservation.job_id == job.id, BudgetReservation.workspace_id == job.workspace_id,
    ))
    authorized = usd_to_micro(job.reserved)
    if (
        reservation is None or reservation.status != "active"
        or reservation.reserved_micro_usd - reservation.released_micro_usd != authorized
    ):
        raise Error("BUDGET_RESERVATION_REQUIRED", "The job has no matching active spending reservation.", 409)
    return micro_to_usd(max(0, authorized - max(usd_to_micro(already_committed_usd), reservation.settled_micro_usd)))


def authorize_budget_reservation(
    session,
    *,
    workspace_id: str,
    project_id: str | None,
    job_id: str | None,
    quote_id: str | None,
    amount_micro_usd: int,
    idempotency_key: str,
    actor_id: str,
    exclude_job_id: str | None = None,
) -> BudgetReservation:
    """Atomically reserve workspace + project budget under a narrow workspace row lock."""
    lock_workspace(session, workspace_id)
    if session.get(Workspace, workspace_id).settings.get("paused"):
        raise Error("STUDIO_PAUSED", "New work is paused by the workspace administrator.")

    if amount_micro_usd <= 0:
        raise Error("INVALID_BUDGET_AMOUNT", "A reservation requires a positive amount.", 422)
    quote = require_current_quote(
        session, workspace_id=workspace_id, actor_id=actor_id, quote_id=quote_id
    ) if quote_id else None
    if quote:
        if quote.ceiling_micro_usd != amount_micro_usd:
            raise Error("QUOTE_AMOUNT_MISMATCH", "The reservation amount must match the quote ceiling.", 409)
        if quote.project_id != project_id:
            job = session.get(Job, job_id) if job_id else None
            if not (quote.project_id is None and job and job.user_id == actor_id and job.project_id == project_id
                    and job.applied.get("production_plan", {}).get("project_id") is None):
                raise Error("QUOTE_PLAN_MISMATCH", "The reservation project must match the quote.", 409)

    existing = session.scalar(
        select(BudgetReservation).where(
            BudgetReservation.workspace_id == workspace_id,
            BudgetReservation.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        if (existing.reserved_micro_usd, existing.quote_id, existing.project_id, existing.job_id, existing.status) != (
            amount_micro_usd, quote_id, project_id, job_id, "active",
        ):
            raise Error("IDEMPOTENCY_CONFLICT", "This reservation key was already used for a different authorization.")
        return existing

    if quote:
        prior = session.scalar(
            select(BudgetReservation).where(
                BudgetReservation.workspace_id == workspace_id,
                BudgetReservation.quote_id == quote.id,
            ).order_by(BudgetReservation.created_at).limit(1)
        )
        if prior is not None:
            if prior.job_id is not None or prior.status != "active" or quote.authorization_status != "authorized":
                raise Error("QUOTE_CONSUMED", "This quote cannot fund another job.", 409)
            if prior.reserved_micro_usd != amount_micro_usd or prior.project_id != quote.project_id:
                raise Error("QUOTE_AMOUNT_MISMATCH", "The existing reservation does not match the quote.", 409)
            if job_id:
                prior.job_id, prior.project_id, prior.updated_at = job_id, project_id, now()
                quote.authorization_status = "consumed"
            return prior
        if quote.authorization_status != "pending":
            raise Error("QUOTE_STALE", "The quote authorization has no active reservation.", 409)

    if amount_micro_usd > 0:
        from .spending import require_remote

        require_remote()
    _release_expired_quote_holds(session, workspace_id)
    require_incremental_budget(
        session, workspace_id, project_id, amount_micro_usd, exclude_job_id=exclude_job_id,
        already_counted=amount_micro_usd if exclude_job_id else 0,
    )

    if quote:
        quote.authorization_status = "consumed" if job_id else "authorized"
        quote.authorized_by = actor_id
        quote.authorized_at = now()

    res = BudgetReservation(
        id=uid(),
        workspace_id=workspace_id,
        project_id=project_id,
        job_id=job_id,
        quote_id=quote_id,
        idempotency_key=idempotency_key,
        reserved_micro_usd=amount_micro_usd,
        status="active",
        created_at=now(),
        updated_at=now(),
    )
    session.add(res)
    session.flush()
    session.add(
        BudgetMovement(
            id=uid(),
            workspace_id=workspace_id,
            reservation_id=res.id,
            job_id=job_id,
            movement_type="reserve",
            amount_micro_usd=amount_micro_usd,
            idempotency_key=f"reserve:{idempotency_key}",
            details={"actor_id": actor_id, "quote_id": quote_id},
            created_at=now(),
        )
    )
    session.flush()
    return res


def reserve_intelligence_budget(session, operation, *, project_id, ceiling_micro):
    from .spending import require_remote

    require_remote()
    lock_workspace(session, operation.workspace_id)
    _release_expired_quote_holds(session, operation.workspace_id)
    require_incremental_budget(session, operation.workspace_id, project_id, ceiling_micro)
    reservation = BudgetReservation(
        workspace_id=operation.workspace_id, project_id=project_id,
        intelligence_operation_id=operation.id, idempotency_key=f"intelligence:{operation.id}",
        reserved_micro_usd=ceiling_micro,
    )
    session.add(reservation)
    session.flush()
    session.add(BudgetMovement(
        workspace_id=operation.workspace_id, reservation_id=reservation.id,
        movement_type="reserve", amount_micro_usd=ceiling_micro,
        idempotency_key=f"reserve:{reservation.id}", details={"intelligence_operation_id": operation.id},
    ))
    return reservation


def _billable_reservation(session, workspace_id, job_id, operation_id):
    if operation_id:
        operation = session.get(ProviderOperation, operation_id)
        if operation and operation.workspace_id == workspace_id and operation.reservation_id:
            reservation = session.get(BudgetReservation, operation.reservation_id)
            if reservation and reservation.workspace_id == workspace_id and reservation.job_id == job_id:
                return reservation
    if job_id:
        return session.scalar(select(BudgetReservation).where(
            BudgetReservation.workspace_id == workspace_id, BudgetReservation.job_id == job_id,
        ).limit(1))
    return None


def record_or_reconcile_billable_event(
    session,
    *,
    workspace_id: str,
    project_id: str | None,
    job_id: str | None,
    operation_id: str | None,
    target_id: str | None,
    provider: str,
    model: str | None,
    stage: str,
    event_key: str,
    provider_request_id: str | None = None,
    usage_metrics: dict[str, Any] | None = None,
    cost_micro_usd: int | None = None,
    cost_basis: str = "unavailable",
    tariff_version: str | None = None,
    allocation_scope: str = "shared",
    state: str = "completed",
) -> BillableEvent:
    """Idempotently record or reconcile a billable provider event without double counting."""
    lock_workspace(session, workspace_id)
    existing = session.scalar(
        select(BillableEvent).where(
            BillableEvent.workspace_id == workspace_id,
            BillableEvent.event_key == event_key,
        )
    )
    if existing is None:
        row = BillableEvent(
            id=uid(),
            workspace_id=workspace_id,
            project_id=project_id,
            job_id=job_id,
            operation_id=operation_id,
            target_id=target_id,
            provider=provider,
            model=model,
            stage=stage,
            provider_request_id=provider_request_id,
            event_key=event_key,
            usage_metrics=usage_metrics or {},
            cost_micro_usd=cost_micro_usd,
            cost_basis=cost_basis if cost_micro_usd is not None else "unavailable",
            tariff_version=tariff_version,
            reconciliation_version=1,
            allocation_scope=allocation_scope,
            state=state,
            created_at=now(),
            updated_at=now(),
        )
        session.add(row)
        session.flush()
        if cost_micro_usd is not None and cost_micro_usd > 0:
            res = _billable_reservation(session, workspace_id, job_id, operation_id)
            if res is not None:
                res.settled_micro_usd = max(0, int(res.settled_micro_usd) + int(cost_micro_usd))
                res.updated_at = now()
                session.add(
                    BudgetMovement(
                        id=uid(),
                        workspace_id=workspace_id,
                        reservation_id=res.id,
                        job_id=job_id,
                        movement_type="settle",
                        amount_micro_usd=int(cost_micro_usd),
                        idempotency_key=f"settle:{row.id}:v1",
                        details={"event_key": event_key, "cost_basis": row.cost_basis},
                        created_at=now(),
                    )
                )
                session.flush()
        return row

    # Reconcile existing event cleanly: provider_reported/settled_actual supersedes observed/estimated without duplicating rows
    basis_rank = {
        "unavailable": 0,
        "forecast": 1,
        "observed_estimate": 2,
        "estimated": 2,
        "provider_reported": 3,
        "settled_actual": 4,
        "settled": 4,
        "invoice_reconciled": 5,
    }
    old_rank = basis_rank.get(existing.cost_basis, 0)
    new_rank = basis_rank.get(cost_basis, 0)
    if provider_request_id:
        existing.provider_request_id = provider_request_id
    if usage_metrics:
        existing.usage_metrics = (existing.usage_metrics or {}) | usage_metrics
    if (
        cost_micro_usd is not None and (new_rank >= old_rank or existing.cost_micro_usd is None)
        and (existing.cost_micro_usd != cost_micro_usd or existing.cost_basis != cost_basis)
    ):
        delta = cost_micro_usd - int(existing.cost_micro_usd or 0)
        existing.cost_micro_usd = cost_micro_usd
        existing.cost_basis = cost_basis
        existing.reconciliation_version += 1
        if delta != 0:
            res = _billable_reservation(session, workspace_id, job_id, operation_id)
            if res is not None:
                res.settled_micro_usd = max(0, int(res.settled_micro_usd) + delta)
                res.updated_at = now()
                session.add(
                    BudgetMovement(
                        id=uid(),
                        workspace_id=workspace_id,
                        reservation_id=res.id,
                        job_id=job_id,
                        movement_type="adjust" if existing.reconciliation_version > 1 else "settle",
                        amount_micro_usd=delta,
                        idempotency_key=f"reconcile:{existing.id}:v{existing.reconciliation_version}",
                        details={"event_key": event_key, "cost_basis": cost_basis},
                        created_at=now(),
                    )
                )
    existing.state = state
    existing.updated_at = now()
    session.flush()
    return existing


def classify_financial_precision(cost_basis: str | None, cost_micro_usd: int | None) -> str:
    """Classify financial precision without ever coercing unknown cost to zero."""
    if cost_micro_usd is None or cost_basis in {None, "", "unavailable"}:
        return "unknown"
    mapping = {
        "quoted": "quoted",
        "reserved": "reserved",
        "committed": "committed",
        "forecast": "estimated",
        "estimated": "estimated",
        "observed": "estimated",
        "observed_estimate": "estimated",
        "provider_reported": "provider_reported",
        "settled": "provider_reported",
        "settled_actual": "provider_reported",
        "invoice_reconciled": "invoice_reconciled",
    }
    return mapping.get(cost_basis, "estimated")


def reconcile_invoice_adjustment(
    session,
    *,
    workspace_id: str,
    event_id: str,
    invoice_ref: str,
    actual_cost_usd: float,
    currency: str = "USD",
    fx_rate: float = 1.0,
    provider_units: dict[str, Any] | None = None,
) -> BillableEvent:
    """Apply an idempotent delayed usage/invoice adjustment without double-counting."""
    lock_workspace(session, workspace_id)
    row = session.get(BillableEvent, event_id)
    if row is None or row.workspace_id != workspace_id:
        raise Error("NOT_FOUND", "Billable event not found.", 404)
    if not invoice_ref.strip():
        raise Error("INVALID_REQUEST", "Provide a non-empty invoice reference.", 422)
    usd_value = round(float(actual_cost_usd) * float(fx_rate), 6)
    target_micro = usd_to_micro(usd_value)
    metrics_update = {
        "invoice_ref": invoice_ref.strip(),
        "currency": currency,
        "fx_rate": float(fx_rate),
        "raw_invoice_amount": float(actual_cost_usd),
        "precision": "invoice_reconciled",
        **({"provider_reported_units": provider_units} if provider_units else {}),
    }
    updated = record_or_reconcile_billable_event(
        session,
        workspace_id=workspace_id,
        project_id=row.project_id,
        job_id=row.job_id,
        operation_id=row.operation_id,
        target_id=row.target_id,
        provider=row.provider,
        model=row.model,
        stage=row.stage,
        event_key=row.event_key,
        provider_request_id=row.provider_request_id,
        usage_metrics=metrics_update,
        cost_micro_usd=target_micro,
        cost_basis="invoice_reconciled",
        tariff_version=row.tariff_version,
        allocation_scope=row.allocation_scope,
        state="reconciled",
    )
    if row.operation_id:
        op = session.get(ProviderOperation, row.operation_id)
        if op is not None:
            op.observed_cost_usd = usd_value
            op.cost_basis = "invoice_reconciled"
            if op.state in {"unknown", "reconciliation_required"}:
                op.state = "completed"
            op.updated_at = now()
            if op.reservation_id:
                reservation = _billable_reservation(session, workspace_id, row.job_id, op.id)
                intelligence = session.get(IntelligenceOperation, reservation.intelligence_operation_id) if reservation else None
                if intelligence and intelligence.status == "reconciliation_required":
                    if (intelligence.error or {}).get("cancel_requested"):
                        intelligence.status = "cancelled"
                        intelligence.result = None
                    else:
                        intelligence.status = "completed" if intelligence.result is not None else "failed"
                    if intelligence.status != "failed":
                        intelligence.error = None
                    intelligence.updated_at = now()
                    close_reservation(session, reservation, reason="invoice_reconciled")
    return updated


def release_unused_reservation(session, *, workspace_id: str, job_id: str, reason: str = "job_finished") -> None:
    lock_workspace(session, workspace_id)
    res = session.scalar(
        select(BudgetReservation).where(
            BudgetReservation.workspace_id == workspace_id,
            BudgetReservation.job_id == job_id,
            BudgetReservation.status == "active",
        )
    )
    if res is None:
        return
    open_operation = session.scalar(select(ProviderOperation.id).where(
        ProviderOperation.workspace_id == workspace_id, ProviderOperation.job_id == job_id,
        ProviderOperation.dispatch_attempted.is_(True),
        ProviderOperation.state.in_(("dispatching", "unknown", "reconciliation_required", "running", "submitted", "queued", "processing")),
    ).limit(1))
    job = session.get(Job, job_id)
    # A lost legacy managed-coding receipt remains a financial commitment.
    if open_operation or (job and job.dispatch_attempted and not job.remote_id):
        return
    close_reservation(session, res, reason=reason)


def close_reservation(session, res, *, reason):
    """Release unused exposure after the caller has established a terminal billing outcome."""
    if res.status != "active":
        return
    unused = max(0, int(res.reserved_micro_usd) - int(res.settled_micro_usd) - int(res.released_micro_usd))
    if unused > 0:
        res.released_micro_usd += unused
        session.add(
            BudgetMovement(
                id=uid(),
                workspace_id=res.workspace_id,
                reservation_id=res.id,
                job_id=res.job_id,
                movement_type="release",
                amount_micro_usd=unused,
                idempotency_key=f"release:{res.id}:{res.released_micro_usd}",
                details={"reason": reason},
                created_at=now(),
            )
        )
    res.status = "settled" if res.settled_micro_usd > 0 else "released"
    res.updated_at = now()


def _zone(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def evaluate_quote_history(session, workspace_id, quotes, billable_rows):
    """Compare forecasts to reconciled events and disclose their coverage."""
    by_job = {}
    for event in billable_rows:
        by_job.setdefault(event.job_id, []).append(event)
    by_quote = {quote.id: quote for quote in quotes if quote.authorization_status == "consumed"}
    if not by_quote:
        return {"sample_count": 0, "status": "insufficient_data", "comparisons": []}
    rows = session.execute(select(BudgetReservation, Job).join(Job, Job.id == BudgetReservation.job_id).where(
        BudgetReservation.workspace_id == workspace_id,
        BudgetReservation.quote_id.in_(by_quote),
        BudgetReservation.status != "active",
        Job.active_version_id.is_not(None),
    ))
    comparisons = []
    for reservation, job in rows:
        events = by_job.get(job.id, [])
        if not events or any(
            event.cost_micro_usd is None or event.cost_basis not in {"provider_reported", "settled_actual", "settled"}
            for event in events
        ):
            continue
        quote = by_quote[reservation.quote_id]
        plan = quote.request_snapshot
        actual = sum(event.cost_micro_usd for event in events)
        comparisons.append({
            "quote_id": quote.id, "job_id": job.id, "actual_usd": micro_to_usd(actual),
            "low_usd": micro_to_usd(quote.low_micro_usd), "expected_usd": micro_to_usd(quote.expected_micro_usd),
            "conservative_usd": micro_to_usd(quote.conservative_micro_usd),
            "signed_error_usd": micro_to_usd(quote.expected_micro_usd - actual),
            "within_range": quote.low_micro_usd <= actual <= quote.conservative_micro_usd,
            "model_policy": quote.model_policy_snapshot, "duration_seconds": quote.assumptions.get("duration_seconds"),
            "execution": plan.get("execution"), "targets": len(quote.targets_snapshot), "retry_count": job.attempt,
            "render": plan.get("applied", {}).get("render"),
            "voice": plan.get("applied", {}).get("voice_selection"),
        })
    count = len(comparisons)
    return {
        "status": "observational" if count else "insufficient_data",
        "sample_count": count,
        "coverage": sum(row["within_range"] for row in comparisons) / count if count else None,
        "mean_absolute_error_usd": round(sum(abs(row["signed_error_usd"]) for row in comparisons) / count, 6) if count else None,
        "mean_signed_error_usd": round(sum(row["signed_error_usd"] for row in comparisons) / count, 6) if count else None,
        "comparisons": comparisons,
    }


def usage_forecast_summary(
    session,
    *,
    workspace_id: str,
    project_id: str | None = None,
    tz_name: str = "UTC",
) -> dict[str, Any]:
    """Build real historical spend, period totals, forecast-vs-actual, reuse savings, and rolling/calendar projections."""
    tz = _zone(tz_name)
    now_local = utcnow().astimezone(tz)
    today_start_utc = now_local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc).isoformat()
    week_start_local = (now_local - timedelta(days=now_local.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    week_start_utc = week_start_local.astimezone(timezone.utc).isoformat()
    month_start_utc = now_local.replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc).isoformat()
    rolling_7d_utc = (utcnow() - timedelta(days=7)).isoformat()
    rolling_30d_utc = (utcnow() - timedelta(days=30)).isoformat()

    usage_q = select(Usage).where(Usage.workspace_id == workspace_id)
    if project_id:
        usage_q = usage_q.where(Usage.project_id == project_id)
    usage_rows = list(session.scalars(usage_q.order_by(Usage.created_at)))

    be_q = select(BillableEvent).where(BillableEvent.workspace_id == workspace_id)
    if project_id:
        be_q = be_q.where(BillableEvent.project_id == project_id)
    billable_rows = list(session.scalars(be_q))
    linked_op_ids = {b.operation_id for b in billable_rows if b.operation_id}
    failed_job_ids = set(
        session.scalars(
            select(Job.id).where(
                Job.workspace_id == workspace_id,
                Job.status.in_({"failed", "canceled", "blocked_external"}),
            )
        )
    )

    today_micro = week_micro = month_micro = rolling7_micro = rolling30_micro = 0
    failed_waste_micro = unpriced_count = 0
    by_day: dict[str, dict[str, int]] = {}
    by_stage: dict[str, int] = {}
    by_provider: dict[str, int] = {}

    def _accumulate(ts: str, amount_micro: int | None, basis: str, stage: str, provider: str, outcome: str | None) -> None:
        nonlocal today_micro, week_micro, month_micro, rolling7_micro, rolling30_micro, failed_waste_micro, unpriced_count
        if amount_micro is None or basis == "unavailable":
            unpriced_count += 1
            return
        if ts >= today_start_utc:
            today_micro += amount_micro
        if ts >= week_start_utc:
            week_micro += amount_micro
        if ts >= month_start_utc:
            month_micro += amount_micro
        if ts >= rolling_7d_utc:
            rolling7_micro += amount_micro
        if ts >= rolling_30d_utc:
            rolling30_micro += amount_micro
        if outcome == "failed":
            failed_waste_micro += amount_micro
        try:
            local_day = datetime.fromisoformat(ts).astimezone(tz).date().isoformat()
        except ValueError:
            local_day = ts[:10]
        bucket = by_day.setdefault(local_day, {"actual_micro_usd": 0, "estimated_micro_usd": 0})
        if basis in {"provider_reported", "settled_actual", "settled"}:
            bucket["actual_micro_usd"] += amount_micro
        else:
            bucket["estimated_micro_usd"] += amount_micro
        by_stage[stage] = by_stage.get(stage, 0) + amount_micro
        by_provider[provider] = by_provider.get(provider, 0) + amount_micro

    for b in billable_rows:
        _accumulate(
            b.created_at,
            b.cost_micro_usd,
            b.cost_basis,
            b.stage,
            b.provider,
            "failed" if ("failed" in b.state or (b.job_id and b.job_id in failed_job_ids)) else "completed",
        )
    for u in usage_rows:
        if u.operation_id and u.operation_id in linked_op_ids:
            continue
        _accumulate(
            u.created_at,
            usd_to_micro(u.amount) if u.amount is not None else None,
            u.basis,
            u.stage,
            u.provider,
            (u.metrics or {}).get("outcome"),
        )

    res_q = select(BudgetReservation).where(
        BudgetReservation.workspace_id == workspace_id,
        BudgetReservation.status == "active",
    )
    if project_id:
        res_q = res_q.where(BudgetReservation.project_id == project_id)
    active_holds_micro = sum(
        max(0, int(r.reserved_micro_usd) - int(r.settled_micro_usd) - int(r.released_micro_usd))
        for r in session.scalars(res_q)
    )

    # Quote vs actual comparison
    quote_q = select(ProductionQuote).where(ProductionQuote.workspace_id == workspace_id)
    if project_id:
        quote_q = quote_q.where(ProductionQuote.project_id == project_id)
    quotes = list(session.scalars(quote_q.order_by(ProductionQuote.created_at.desc()).limit(25)))

    completed_jobs = int(
        session.scalar(
            select(func.count(Job.id)).where(
                Job.workspace_id == workspace_id,
                *([] if not project_id else [Job.project_id == project_id]),
                Job.active_version_id.is_not(None),
            )
        )
        or 0
    )
    total_known_micro = sum(by_stage.values())
    cpv_micro = (total_known_micro // completed_jobs) if completed_jobs > 0 and unpriced_count == 0 else None

    # Reuse savings from OutputPlans
    from .db import OutputPlan

    plans = list(session.scalars(select(OutputPlan).where(OutputPlan.workspace_id == workspace_id)))
    reused_renders = sum(int((p.plan_json or {}).get("reused_renders_count", 0)) for p in plans)

    # Projections
    avg_daily_micro = rolling7_micro // 7 if rolling7_micro > 0 else (cpv_micro or 0)
    days_in_month = calendar.monthrange(now_local.year, now_local.month)[1]
    ws = session.get(Workspace, workspace_id)
    daily_cap_usd = float(Settings.model_validate(ws.settings if ws else {}).max_daily_spend)

    pending_ops_count = int(
        session.scalar(
            select(func.count(ProviderOperation.id)).where(
                ProviderOperation.workspace_id == workspace_id,
                ProviderOperation.state.in_({"dispatching", "submitted", "running", "reconciliation_required", "unknown"}),
            )
        )
        or 0
    )

    alerts = []
    if workspace_budget_exposure(session, workspace_id) >= usd_to_micro(daily_cap_usd * 0.8):
        alerts.append({"level": "warning", "code": "DAILY_CAP_APPROACHING", "message": "Today's spend exceeds 80% of workspace daily cap."})
    if unpriced_count > 0:
        alerts.append({"level": "info", "code": "UNKNOWN_TARIFFS_PRESENT", "message": f"{unpriced_count} usage records have unavailable pricing and are excluded from totals."})
    if pending_ops_count > 0:
        alerts.append({"level": "warning", "code": "PENDING_RECONCILIATION", "message": f"{pending_ops_count} provider operations are pending settlement or reconciliation."})

    return {
        "currency": "USD",
        "timezone": str(tz),
        "budget_timezone": "UTC",
        "quote_evaluation": evaluate_quote_history(session, workspace_id, quotes, billable_rows),
        "kpis": {
            "spent_today_usd": micro_to_usd(today_micro),
            "spent_calendar_week_usd": micro_to_usd(week_micro),
            "spent_calendar_month_usd": micro_to_usd(month_micro),
            "spent_rolling_7d_usd": micro_to_usd(rolling7_micro),
            "spent_rolling_30d_usd": micro_to_usd(rolling30_micro),
            "committed_active_reservations_usd": micro_to_usd(active_holds_micro),
            "failed_chargeable_waste_usd": micro_to_usd(failed_waste_micro),
            "unpriced_records_count": unpriced_count,
            "completed_videos_count": completed_jobs,
            "cost_per_successful_video_usd": micro_to_usd(cpv_micro),
            "reused_renders_count": reused_renders,
            "daily_cap_usd": daily_cap_usd,
        },
        "projections": {
            "projected_rolling_7d_usd": micro_to_usd(avg_daily_micro * 7),
            "projected_rolling_30d_usd": micro_to_usd(avg_daily_micro * 30),
            "projected_calendar_month_usd": micro_to_usd(month_micro + avg_daily_micro * max(0, days_in_month - now_local.day)),
            "basis": "rolling_7d_average" if rolling7_micro > 0 else "single_video_heuristic",
        },
        "daily_series": [
            {
                "date": day,
                "actual_usd": micro_to_usd(vals["actual_micro_usd"]),
                "estimated_usd": micro_to_usd(vals["estimated_micro_usd"]),
                "total_usd": micro_to_usd(vals["actual_micro_usd"] + vals["estimated_micro_usd"]),
            }
            for day, vals in sorted(by_day.items())
        ],
        "by_stage": [{"stage": k, "amount_usd": micro_to_usd(v)} for k, v in sorted(by_stage.items())],
        "by_provider": [{"provider": k, "amount_usd": micro_to_usd(v)} for k, v in sorted(by_provider.items())],
        "recent_quotes": [quote_dict(q) for q in quotes[:10]],
        "alerts": alerts,
    }


def simulate_usage_scenario(
    session,
    *,
    workspace_id: str,
    videos_per_day: int,
    duration_seconds: int,
    targets: list[dict[str, Any]],
    stage1_provider: str,
    stage1_model: str,
    stage2_provider: str,
    stage2_model: str,
    reasoning_effort: str | None = None,
    retry_rate: float = 0.15,
    voice_provider: str = "openai_realtime",
    aspect_ratio: str | None = None,
    production_profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from pydantic import ValidationError

    cv_kwargs: dict[str, Any] = {
        "topic": "Scenario simulation",
        "target_duration_seconds": duration_seconds,
        "targets": targets,
        "stage1": {"provider": stage1_provider, "model": stage1_model, "reasoning_effort": reasoning_effort},
        "stage2": {"provider": stage2_provider, "model": stage2_model, "reasoning_effort": reasoning_effort if reasoning_effort != "minimal" else "low"},
        "voice_config": {"provider_id": voice_provider, "voice_id": "alloy", "language": "en"},
    }
    if aspect_ratio is not None:
        cv_kwargs["aspect_ratio"] = aspect_ratio
    if production_profile is not None:
        cv_kwargs["production_profile"] = production_profile
    try:
        req = CreateVideo(**cv_kwargs)
    except ValidationError as exc:
        msg = exc.errors()[0].get("msg", "Invalid scenario request.") if exc.errors() else str(exc)
        raise Error("VALIDATION_ERROR", msg, 422) from None
    quote = build_quote_breakdown(session, workspace_id=workspace_id, request=req)
    base_per_job = quote["shared_expected_micro_usd"] + quote["incremental_expected_micro_usd"]
    per_job_with_retry = int(base_per_job * (1.0 + max(0.0, min(2.0, retry_rate)) * 0.45))
    low_per_job = quote["low_micro_usd"]
    high_per_job = int(quote["conservative_micro_usd"] * (1.0 + max(0.0, min(2.0, retry_rate)) * 0.5))

    # Compare against unshared naive pipelines (N full Stage 1 + Stage 2 runs)
    target_cnt = max(1, len(quote["targets"]))
    unshared_per_job = quote["shared_expected_micro_usd"] * target_cnt
    reuse_savings_per_job = max(0, unshared_per_job - quote["expected_micro_usd"])

    return {
        "videos_per_day": videos_per_day,
        "target_count": target_cnt,
        "unique_renders_count": quote["unique_renders_count"],
        "per_video": {
            "low_usd": micro_to_usd(low_per_job),
            "expected_usd": micro_to_usd(per_job_with_retry),
            "conservative_usd": micro_to_usd(high_per_job),
            "shared_usd": quote["shared_expected_usd"],
            "incremental_usd": quote["incremental_expected_usd"],
            "reuse_savings_usd": micro_to_usd(reuse_savings_per_job),
        },
        "periods": {
            "daily_expected_usd": micro_to_usd(per_job_with_retry * videos_per_day),
            "weekly_expected_usd": micro_to_usd(per_job_with_retry * videos_per_day * 7),
            "rolling_30d_expected_usd": micro_to_usd(per_job_with_retry * videos_per_day * 30),
            "calendar_month_31d_expected_usd": micro_to_usd(per_job_with_retry * videos_per_day * 31),
            "yearly_expected_usd": micro_to_usd(per_job_with_retry * videos_per_day * 365),
            "daily_conservative_usd": micro_to_usd(high_per_job * videos_per_day),
            "rolling_30d_conservative_usd": micro_to_usd(high_per_job * videos_per_day * 30),
        },
        "unknown_components": quote["unknown_components"],
        "assumptions": quote["assumptions"] | {"simulated_retry_frequency": retry_rate},
    }
