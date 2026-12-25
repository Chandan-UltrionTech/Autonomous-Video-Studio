"""Transparent, source-cited speech pricing and cost estimation."""

from __future__ import annotations

import math
from typing import Any

# Pricing entries only use documented official rates; unverified or custom-tier
# models explicitly report basis="unavailable" rather than inventing prices.
SPEECH_PRICING: dict[tuple[str, str], dict[str, Any]] = {
    ("openai_realtime", "gpt-realtime-2.1-mini"): {
        "unit": "per_1m_audio_output_tokens",
        "output_token_rate_usd_per_1m": 20.00,
        "input_text_rate_usd_per_1m": 0.60,
        "approx_audio_tokens_per_second": 25.0,
        "approx_chars_per_second": 15.0,
        "source_url": "https://platform.openai.com/docs/pricing",
        "verified_at": "2026-12-12",
        "basis": "official_rate",
        "notes": "OpenAI Realtime mini audio output token pricing; text input tokens also apply.",
    },
    ("openai_realtime", "gpt-realtime-2.1"): {
        "unit": "per_1m_audio_output_tokens",
        "output_token_rate_usd_per_1m": 64.00,
        "input_text_rate_usd_per_1m": 4.00,
        "approx_audio_tokens_per_second": 25.0,
        "approx_chars_per_second": 15.0,
        "source_url": "https://platform.openai.com/docs/pricing",
        "verified_at": "2026-12-12",
        "basis": "official_rate",
        "notes": "OpenAI Realtime flagship audio output token pricing.",
    },
    ("elevenlabs", "eleven_multilingual_v2"): {
        "unit": "per_1k_chars",
        "rate_usd_per_1k_chars": None,
        "source_url": "https://elevenlabs.io/pricing/api",
        "verified_at": "2026-12-12",
        "basis": "unavailable",
        "notes": "ElevenLabs effective USD/character depends on workspace subscription plan; character count is recorded.",
    },
    ("elevenlabs", "eleven_flash_v2_5"): {
        "unit": "per_1k_chars",
        "rate_usd_per_1k_chars": None,
        "source_url": "https://elevenlabs.io/pricing/api",
        "verified_at": "2026-12-12",
        "basis": "unavailable",
        "notes": "ElevenLabs Flash uses 0.5 credits/character on metered plans; monetary USD varies by plan.",
    },
    ("elevenlabs", "eleven_v3"): {
        "unit": "per_1k_chars",
        "rate_usd_per_1k_chars": None,
        "source_url": "https://elevenlabs.io/pricing/api",
        "verified_at": "2026-12-12",
        "basis": "unavailable",
        "notes": "ElevenLabs v3 credit consumption varies by tier; character usage is recorded.",
    },
    ("gemini_tts", "gemini-2.5-flash-preview-tts"): {
        "unit": "per_1m_tokens",
        "input_text_rate_usd_per_1m": 0.50,
        "output_audio_rate_usd_per_1m": 10.00,
        "approx_audio_tokens_per_second": 25.0,
        "approx_chars_per_second": 15.0,
        "source_url": "https://ai.google.dev/gemini-api/docs/pricing",
        "verified_at": "2026-12-12",
        "basis": "official_rate",
        "notes": "Gemini 2.5 Flash TTS audio output token rate (~25 audio tokens/sec).",
    },
    ("gemini_tts", "gemini-2.5-pro-preview-tts"): {
        "unit": "per_1m_tokens",
        "input_text_rate_usd_per_1m": 1.00,
        "output_audio_rate_usd_per_1m": 20.00,
        "approx_audio_tokens_per_second": 25.0,
        "approx_chars_per_second": 15.0,
        "source_url": "https://ai.google.dev/gemini-api/docs/pricing",
        "verified_at": "2026-12-12",
        "basis": "official_rate",
        "notes": "Gemini 2.5 Pro TTS audio output token rate (~25 audio tokens/sec).",
    },
    ("azure_speech", "neural"): {
        "unit": "per_1m_chars",
        "rate_usd_per_1m_chars": 15.00,
        "source_url": "https://azure.microsoft.com/en-us/pricing/details/cognitive-services/speech-services/",
        "verified_at": "2026-12-12",
        "basis": "official_rate",
        "notes": "Azure AI Speech Neural TTS standard pay-as-you-go list rate ($15 / 1M characters).",
    },
    ("cartesia", "sonic-3.6"): {
        "unit": "per_1k_chars",
        "rate_usd_per_1k_chars": None,
        "source_url": "https://cartesia.ai/pricing",
        "verified_at": "2026-12-12",
        "basis": "unavailable",
        "notes": "Cartesia credit-to-USD rate depends on plan tier; character count is tracked.",
    },
    ("deepgram", "aura-2"): {
        "unit": "per_1k_chars",
        "rate_usd_per_1k_chars": 0.030,
        "source_url": "https://deepgram.com/pricing",
        "verified_at": "2026-12-12",
        "basis": "official_rate",
        "notes": "Deepgram Aura-2 pay-as-you-go list rate ($0.030 / 1,000 characters).",
    },
    ("self_hosted_kokoro", "kokoro"): {
        "unit": "self_hosted",
        "rate_usd_per_1k_chars": None,
        "source_url": "https://github.com/remsky/Kokoro-FastAPI",
        "verified_at": "2026-12-12",
        "basis": "unavailable",
        "notes": "No cloud API fee, but host CPU/GPU compute, memory, electricity, and operations costs still apply.",
    },
    ("edge_tts", "edge-tts"): {
        "unit": "local_os",
        "rate_usd_per_1k_chars": 0.0,
        "source_url": "https://github.com/rany2/edge-tts",
        "verified_at": "2026-12-24",
        "basis": "official_rate",
        "notes": "Microsoft Edge neural TTS via edge-tts; no provider API fee, verify service terms before commercial distribution.",
    },
    ("local_system", "system"): {
        "unit": "local_os",
        "rate_usd_per_1k_chars": 0.0,
        "source_url": "https://learn.microsoft.com/en-us/dotnet/api/system.speech.synthesis.speechsynthesizer",
        "verified_at": "2026-12-12",
        "basis": "official_rate",
        "notes": "Local OS speech synthesizer (SAPI/eSpeak NG); no provider API fee, local compute still applies.",
    },
}


def _lookup_rate(provider_id: str, model_id: str | None) -> dict[str, Any] | None:
    if model_id and (provider_id, model_id) in SPEECH_PRICING:
        return SPEECH_PRICING[(provider_id, model_id)]
    if provider_id == "deepgram" and model_id and model_id.startswith("aura-2"):
        return SPEECH_PRICING.get(("deepgram", "aura-2"))
    if provider_id == "cartesia" and model_id and model_id.startswith("sonic"):
        return SPEECH_PRICING.get(("cartesia", "sonic-3.6"))
    if provider_id == "azure_speech":
        return SPEECH_PRICING.get(("azure_speech", "neural"))
    if provider_id == "self_hosted_kokoro":
        return SPEECH_PRICING.get(("self_hosted_kokoro", "kokoro"))
    if provider_id == "edge_tts":
        return SPEECH_PRICING.get(("edge_tts", "edge-tts"))
    if provider_id == "local_system":
        return SPEECH_PRICING.get(("local_system", "system"))
    for (p, _), entry in SPEECH_PRICING.items():
        if p == provider_id:
            return entry
    return None


def estimate_speech_cost(
    provider_id: str,
    model_id: str | None,
    *,
    text: str = "",
    duration_seconds: float | None = None,
    is_preview: bool = False,
) -> dict[str, Any]:
    chars = len(text.strip()) if text else (round((duration_seconds or 30) * 15) if duration_seconds else 450)
    seconds = duration_seconds if duration_seconds and duration_seconds > 0 else max(1.0, chars / 15.0)
    entry = _lookup_rate(provider_id, model_id)
    if entry is None:
        return {
            "provider_id": provider_id,
            "model_id": model_id,
            "characters": chars,
            "estimated_seconds": round(seconds, 2),
            "estimated_usd": None,
            "basis": "unavailable",
            "pricing_source": None,
            "verified_at": None,
            "is_preview": is_preview,
            "notes": "No verified public pricing entry for this provider/model combination.",
        }

    estimated_usd: float | None = None
    basis = entry["basis"]
    if entry["unit"] == "per_1m_audio_output_tokens":
        in_tokens = max(20, math.ceil(chars / 4) + 40)
        out_tokens = math.ceil(seconds * entry["approx_audio_tokens_per_second"])
        estimated_usd = round(
            (in_tokens * entry["input_text_rate_usd_per_1m"] + out_tokens * entry["output_token_rate_usd_per_1m"])
            / 1_000_000,
            6,
        )
        basis = "estimated"
    elif entry["unit"] == "per_1m_tokens":
        in_tokens = max(10, math.ceil(chars / 4) + 16)
        out_tokens = math.ceil(seconds * entry["approx_audio_tokens_per_second"])
        estimated_usd = round(
            (in_tokens * entry["input_text_rate_usd_per_1m"] + out_tokens * entry["output_audio_rate_usd_per_1m"])
            / 1_000_000,
            6,
        )
        basis = "estimated"
    elif entry["unit"] == "per_1m_chars" and entry.get("rate_usd_per_1m_chars") is not None:
        estimated_usd = round((chars * entry["rate_usd_per_1m_chars"]) / 1_000_000, 6)
        basis = "estimated"
    elif entry["unit"] == "per_1k_chars" and entry.get("rate_usd_per_1k_chars") is not None:
        estimated_usd = round((chars * entry["rate_usd_per_1k_chars"]) / 1_000, 6)
        basis = "estimated"
    elif entry["unit"] == "local_os":
        estimated_usd = 0.0
        basis = "estimated"

    return {
        "provider_id": provider_id,
        "model_id": model_id,
        "characters": chars,
        "estimated_seconds": round(seconds, 2),
        "estimated_usd": estimated_usd,
        "basis": basis,
        "pricing_source": entry["source_url"],
        "verified_at": entry["verified_at"],
        "is_preview": is_preview,
        "notes": entry["notes"],
    }


def observed_speech_cost(
    provider_id: str,
    model_id: str | None,
    *,
    usage: dict[str, Any],
) -> tuple[float | None, str, str | None]:
    """Compute observed cost when verified rates and observed provider usage units are available."""
    if isinstance(usage.get("provider_cost_usd"), (int, float)):
        return round(float(usage["provider_cost_usd"]), 6), "observed", usage.get("pricing_source")

    entry = _lookup_rate(provider_id, model_id)
    if not entry:
        return None, "unavailable", None

    source = entry["source_url"]
    if entry["unit"] == "local_os":
        return 0.0, "observed", source

    in_tokens = usage.get("input_tokens")
    out_tokens = usage.get("output_tokens")
    chars = usage.get("characters")

    if entry["unit"] in {"per_1m_audio_output_tokens", "per_1m_tokens"}:
        if isinstance(in_tokens, int) and isinstance(out_tokens, int):
            in_rate = entry.get("input_text_rate_usd_per_1m", 0.0)
            out_rate = entry.get("output_token_rate_usd_per_1m") or entry.get("output_audio_rate_usd_per_1m") or 0.0
            amount = round((in_tokens * in_rate + out_tokens * out_rate) / 1_000_000, 6)
            return amount, "observed", source
        return None, "unavailable", source

    if entry["unit"] == "per_1m_chars" and entry.get("rate_usd_per_1m_chars") is not None and isinstance(chars, int):
        return round((chars * entry["rate_usd_per_1m_chars"]) / 1_000_000, 6), "observed", source

    if entry["unit"] == "per_1k_chars" and entry.get("rate_usd_per_1k_chars") is not None and isinstance(chars, int):
        return round((chars * entry["rate_usd_per_1k_chars"]) / 1_000, 6), "observed", source

    return None, "unavailable", source


def pricing_catalog() -> list[dict[str, Any]]:
    rows = []
    for (provider_id, model_id), entry in SPEECH_PRICING.items():
        rows.append({"provider_id": provider_id, "model_id": model_id} | entry)
    return rows
