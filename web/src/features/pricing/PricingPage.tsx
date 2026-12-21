import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowLeft, Calculator, Check, Layers, ShieldCheck, Wallet } from "lucide-react";
import { cn } from "../../lib/cn";
import { Badge } from "../../design-system/components/Badge";
import { BrandLogo } from "../../design-system/components/BrandLogo";
import { Button } from "../../design-system/components/Button";
import { Surface } from "../../design-system/components/Surface";

type Currency = "USD" | "INR";
type ModelProfileKey = "economy" | "standard" | "studio" | "flagship";
type VoiceKey = "local" | "gemini" | "openai" | "elevenlabs";
type ClipKey = "none" | "veo_lite" | "omni" | "runway_turbo" | "veo_fast" | "runway_45" | "veo_gen";

const INR_RATE = 84;
const STUDIO_CREDIT_PRICE = 79 / 1800; // $0.04389/cr baseline
const CARD_FEE_RATE = 0.034; // Blended Stripe (2.9%+$0.30) & Razorpay (~2%+GST)

/** Exact rates from backend/studio/finance.py (BUILTIN_PRICE_CARDS, verified 2026-12-13) */
const MODEL_PROFILES: Record<
  ModelProfileKey,
  {
    name: string;
    label: string;
    s1In: number;
    s1Out: number;
    s1Cache: number;
    s2In: number;
    s2Out: number;
    s2Cache: number;
    s2Fixed: number;
    infra: number;
    markup: number;
  }
> = {
  economy: {
    name: "Economy",
    label: "Flash-Lite + GPT-5.4-mini",
    s1In: 0.3,
    s1Out: 2.5,
    s1Cache: 0.03,
    s2In: 0.75,
    s2Out: 4.5,
    s2Cache: 0.075,
    s2Fixed: 0,
    infra: 0.03,
    markup: 3.1,
  },
  standard: {
    name: "Standard",
    label: "GPT-5.4-mini + GPT-6-sol",
    s1In: 0.75,
    s1Out: 4.5,
    s1Cache: 0.075,
    s2In: 2.0,
    s2Out: 10.0,
    s2Cache: 0.2,
    s2Fixed: 0.03, // estimated_session in finance.py
    infra: 0.04,
    markup: 2.8,
  },
  studio: {
    name: "Studio Pro",
    label: "Claude Sonnet 5.5 Managed",
    s1In: 2.0,
    s1Out: 10.0,
    s1Cache: 0.1,
    s2In: 2.0,
    s2Out: 10.0,
    s2Cache: 0.1,
    s2Fixed: 0.05, // estimated_session in finance.py
    infra: 0.05,
    markup: 2.6,
  },
  flagship: {
    name: "Flagship",
    label: "GPT-5.4 + GPT-6-astra",
    s1In: 2.5,
    s1Out: 15.0,
    s1Cache: 0.25,
    s2In: 10.0,
    s2Out: 50.0,
    s2Cache: 1.0,
    s2Fixed: 0.03, // estimated_session in finance.py
    infra: 0.06,
    markup: 2.4,
  },
};

/** Exact rates from backend/studio/finance.py & providers/speech_pricing.py */
const VOICE_OPTIONS: Record<VoiceKey, { name: string; unitUsd: number; unitLabel: string; cost: (dur: number) => number }> = {
  local: { name: "Local / Mute", unitUsd: 0, unitLabel: "", cost: () => 0 },
  gemini: { name: "Gemini TTS", unitUsd: 0.012, unitLabel: "/min", cost: (d) => (d / 60) * 0.012 },
  openai: { name: "OpenAI TTS", unitUsd: 0.015, unitLabel: "/min", cost: (d) => (d / 60) * 0.015 },
  elevenlabs: { name: "ElevenLabs (est.)", unitUsd: 0.18, unitLabel: "/1k ch", cost: (d) => ((d * 14) / 1000) * 0.18 },
};

/** Exact per-second rates * 6s from backend/studio/providers/video_gen.py */
const CLIP_OPTIONS: Record<ClipKey, { name: string; cost: number }> = {
  none: { name: "None", cost: 0 },
  veo_lite: { name: "Veo 3.1 Lite (6s)", cost: 0.24 },
  omni: { name: "Gemini Omni (6s)", cost: 0.3 },
  runway_turbo: { name: "Runway Turbo (6s)", cost: 0.3 },
  veo_fast: { name: "Veo 3.1 Fast (6s)", cost: 0.6 },
  runway_45: { name: "Runway Gen-4.5 (6s)", cost: 0.72 },
  veo_gen: { name: "Veo 3.1 Gen (6s)", cost: 1.2 },
};

function tokCost(
  inTokens: number,
  outTokens: number,
  cachedTokens: number,
  inRate: number,
  outRate: number,
  cacheRate: number,
  fixed = 0
): number {
  const nonCached = Math.max(0, inTokens - cachedTokens);
  return (nonCached * inRate + cachedTokens * cacheRate + outTokens * outRate) / 1_000_000 + fixed;
}

/** Exact token/cost formula mirrored from backend/studio/finance.py build_quote_breakdown() */
function calcVideoMetrics(
  profileKey: ModelProfileKey,
  voiceKey: VoiceKey,
  duration: number,
  clipKey: ClipKey,
  buffer: number
) {
  const p = MODEL_PROFILES[profileKey];
  const sceneCount = Math.max(2, Math.round(duration / 6));
  const s1In = (3500 + 6 * 700) * 3;
  const s1Cached = Math.floor(s1In * 0.25);
  const s1Out = Math.floor((2400 + sceneCount * 450) * 2.2);
  const s2In = 45000 + sceneCount * 14000;
  const s2Cached = Math.floor(s2In * 0.4);
  const s2Out = 6500 + sceneCount * 2200;

  const s1 = tokCost(s1In, s1Out, s1Cached, p.s1In, p.s1Out, p.s1Cache);
  const s2 = tokCost(s2In, s2Out, s2Cached, p.s2In, p.s2Out, p.s2Cache, p.s2Fixed);
  const critic =
    tokCost(9500, 1600, 0, p.s1In, p.s1Out, p.s1Cache) +
    tokCost(6000, 1600, 0, p.s1In, p.s1Out, p.s1Cache);
  const tts = VOICE_OPTIONS[voiceKey].cost(duration);
  const render = 0.005 + duration * 0.0002;
  const clipCost = CLIP_OPTIONS[clipKey].cost;

  const baseNoClip = s1 + s2 + critic + tts + render + p.infra;
  const rawCogs = baseNoClip * buffer + clipCost;
  const targetRevenue = baseNoClip * 1.25 * p.markup + clipCost * 2.3;
  const credits = Math.max(10, Math.round(targetRevenue / STUDIO_CREDIT_PRICE));

  return { rawCogs, credits, priceAtStudio: credits * STUDIO_CREDIT_PRICE };
}

function fmt(usd: number, currency: Currency, decimals = 2): string {
  if (currency === "INR") {
    const val = usd * INR_RATE;
    return `₹${val < 10 && decimals > 2 ? val.toFixed(2) : Math.round(val).toLocaleString("en-IN")}`;
  }
  return `$${usd.toFixed(decimals)}`;
}

function fmtRange(lowUsd: number, highUsd: number, currency: Currency, decimals = 2): string {
  return `${fmt(lowUsd, currency, decimals)}–${fmt(highUsd, currency, decimals)}`;
}

const PLANS = [
  {
    id: "trial",
    name: "Trial",
    desc: "Test 1 video free.",
    usd: 0,
    creditsNum: 40,
    credits: "40 credits",
    cta: "Try Free",
    featured: false,
    features: ["No API keys", "720p MP4 + beta badge", "Free local voice tests"],
  },
  {
    id: "creator",
    name: "Creator",
    desc: "Weekly Shorts & Reels.",
    usd: 29,
    creditsNum: 600,
    credits: "600 credits / mo",
    cta: "Start Creator",
    featured: false,
    features: ["1080p, no watermark", "All AI models & voices", "1 social account · 2 Autopilot", "10 GB storage"],
  },
  {
    id: "studio",
    name: "Studio",
    desc: "Daily automated output.",
    usd: 79,
    creditsNum: 1800,
    credits: "1,800 credits / mo",
    cta: "Start Studio",
    featured: true,
    features: ["Unlimited Autopilot", "5 social accounts · Priority", "Veo / Omni / Runway clips", "50 GB · 1-mo rollover"],
  },
  {
    id: "agency",
    name: "Agency",
    desc: "Teams & client channels.",
    usd: 199,
    creditsNum: 5000,
    credits: "5,000 credits / mo",
    cta: "Start Agency",
    featured: false,
    features: ["5 seats · Approval roles", "20 social accounts", "Custom cloned voices", "200 GB · 2-mo rollover"],
  },
];

const TOPUPS = [
  { creditsNum: 250, label: "250 cr", approx: "~4 Std videos", usd: 15 },
  { creditsNum: 700, label: "700 cr", approx: "~11 Std videos", usd: 35 },
  { creditsNum: 2000, label: "2,000 cr", approx: "~33 Std videos", usd: 90 },
];

function SegmentedToggle<T extends string>({
  options,
  value,
  onChange,
  label,
}: {
  options: Array<{ value: T; label: string }>;
  value: T;
  onChange: (next: T) => void;
  label: string;
}) {
  return (
    <div
      role="group"
      aria-label={label}
      className="inline-flex rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-0.5"
    >
      {options.map((opt) => (
        <button
          key={opt.value}
          type="button"
          onClick={() => onChange(opt.value)}
          className={cn(
            "cursor-pointer rounded-[6px] px-3 py-1.5 text-[12px] font-semibold transition-colors",
            value === opt.value
              ? "bg-[var(--color-surface)] text-[var(--color-text)] shadow-[var(--shadow-xs)]"
              : "text-[var(--color-text-muted)] hover:text-[var(--color-text)]"
          )}
        >
          {opt.label}
        </button>
      ))}
    </div>
  );
}

export function PricingPage({ standalone = false }: { standalone?: boolean }) {
  const [founderMode, setFounderMode] = useState(false);
  const [annual, setAnnual] = useState(false);
  const [currency, setCurrency] = useState<Currency>("USD");

  const [profileKey, setProfileKey] = useState<ModelProfileKey>("standard");
  const [voiceKey, setVoiceKey] = useState<VoiceKey>("openai");
  const [duration, setDuration] = useState(45);
  const [clipKey, setClipKey] = useState<ClipKey>("none");
  const [buffer, setBuffer] = useState(1.25);
  const [monthlyVideos, setMonthlyVideos] = useState(15);

  const baseline = useMemo(
    () => ({
      eco: calcVideoMetrics("economy", "openai", 45, "none", 1.25),
      std: calcVideoMetrics("standard", "openai", 45, "none", 1.25),
      studio: calcVideoMetrics("studio", "elevenlabs", 45, "none", 1.25),
      flagship: calcVideoMetrics("flagship", "elevenlabs", 45, "none", 1.25),
    }),
    []
  );

  const estimate = useMemo(() => {
    const m = calcVideoMetrics(profileKey, voiceKey, duration, clipKey, buffer);
    const totalMonthlyCredits = m.credits * monthlyVideos;

    let planName = "Creator";
    let effRate = 29 / 600;
    if (totalMonthlyCredits > 600 && totalMonthlyCredits <= 1800) {
      planName = "Studio";
      effRate = 79 / 1800;
    } else if (totalMonthlyCredits > 1800) {
      planName = totalMonthlyCredits > 5000 ? "Agency + Top-Up" : "Agency";
      effRate = 199 / 5000;
    }

    const revPerVideo = m.credits * effRate;
    const fee = revPerVideo * CARD_FEE_RATE;
    const profit = revPerVideo - m.rawCogs - fee;
    const marginPct = revPerVideo > 0 ? Math.round((profit / revPerVideo) * 100) : 0;

    return { ...m, totalMonthlyCredits, planName, revPerVideo, fee, profit, marginPct };
  }, [profileKey, voiceKey, duration, clipKey, buffer, monthlyVideos]);

  const rateRows = useMemo(() => {
    const pct = (cogs: number, price: number) => `${Math.round(((price - cogs - price * CARD_FEE_RATE) / price) * 100)}%`;
    return [
      {
        action: "Economy (45s)",
        models: "Flash-Lite + GPT-5.4-mini + OpenAI TTS",
        cogs: fmt(baseline.eco.rawCogs, currency),
        credits: `${baseline.eco.credits} cr`,
        price: fmt(baseline.eco.priceAtStudio, currency),
        margin: pct(baseline.eco.rawCogs, baseline.eco.priceAtStudio),
      },
      {
        action: "Standard (45s)",
        models: "GPT-5.4-mini + GPT-6-sol + OpenAI TTS",
        cogs: fmt(baseline.std.rawCogs, currency),
        credits: `${baseline.std.credits} cr`,
        price: fmt(baseline.std.priceAtStudio, currency),
        margin: pct(baseline.std.rawCogs, baseline.std.priceAtStudio),
      },
      {
        action: "Studio Pro (45s)",
        models: "Claude Sonnet 5.5 + ElevenLabs (est.)",
        cogs: fmt(baseline.studio.rawCogs, currency),
        credits: `${baseline.studio.credits} cr`,
        price: fmt(baseline.studio.priceAtStudio, currency),
        margin: pct(baseline.studio.rawCogs, baseline.studio.priceAtStudio),
      },
      {
        action: "Flagship (45s)",
        models: "GPT-5.4 + GPT-6-astra + ElevenLabs (est.)",
        cogs: fmt(baseline.flagship.rawCogs, currency),
        credits: `${baseline.flagship.credits} cr`,
        price: fmt(baseline.flagship.priceAtStudio, currency),
        margin: pct(baseline.flagship.rawCogs, baseline.flagship.priceAtStudio),
      },
      {
        action: "Scene Revision",
        models: "1 scene only (est.)",
        cogs: fmtRange(0.12, 0.28, currency),
        credits: "12–20 cr",
        price: fmtRange(12 * STUDIO_CREDIT_PRICE, 20 * STUDIO_CREDIT_PRICE, currency),
        margin: "~68%",
      },
      {
        action: "AI B-Roll (6s)",
        models: "Veo 3.1 / Omni / Runway",
        cogs: fmtRange(0.24, 1.2, currency),
        credits: "18–63 cr",
        price: fmtRange(18 * STUDIO_CREDIT_PRICE, 63 * STUDIO_CREDIT_PRICE, currency),
        margin: "~55%",
      },
      {
        action: "Topic Discovery",
        models: "Daily Autopilot scan (est.)",
        cogs: fmtRange(0.02, 0.05, currency),
        credits: "4 cr",
        price: fmt(4 * STUDIO_CREDIT_PRICE, currency),
        margin: "~75%",
      },
      {
        action: "Voice Test / Publish",
        models: "Local TTS · YT / IG",
        cogs: fmt(0, currency),
        credits: "Free",
        price: fmt(0, currency),
        margin: "—",
      },
    ];
  }, [baseline, currency]);

  return (
    <div className={cn("space-y-6", standalone ? "mx-auto max-w-[1160px] px-4 py-6 sm:px-6" : "pb-8")}>
      {standalone ? (
        <div className="flex items-center justify-between border-b border-[var(--color-border)] pb-4">
          <div className="flex items-center gap-3">
            <BrandLogo size={32} label="Autonomous Video Studio" />
            <Badge intent="brand">Beta Pricing</Badge>
          </div>
          <Link to="/login" className="inline-flex items-center gap-1.5 text-[13px] font-medium text-[var(--color-primary-ink)] hover:underline">
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            Sign in
          </Link>
        </div>
      ) : null}

      {/* Header */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <Badge intent="success">No API Keys Needed</Badge>
            <Badge intent="brand">55 to 72% Margin Target</Badge>
          </div>
          <h1 className="text-[28px] font-bold tracking-[-0.025em] text-[var(--color-text)] sm:text-[32px]">
            Simple credits. Built-in profit.
          </h1>
          <p className="text-[14px] text-[var(--color-text-muted)]">
            We pay the APIs. Users buy credits.{" "}
            <strong className="text-[var(--color-text)]">
              1 credit ≈ {fmt(STUDIO_CREDIT_PRICE, currency, 3)}
            </strong>{" "}
            (2.4 to 3.1× API cost).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <SegmentedToggle
            label="View mode"
            value={founderMode ? "founder" : "customer"}
            onChange={(v) => setFounderMode(v === "founder")}
            options={[
              { value: "customer", label: "Customer" },
              { value: "founder", label: "Margin View" },
            ]}
          />
          <SegmentedToggle
            label="Billing cycle"
            value={annual ? "annual" : "monthly"}
            onChange={(v) => setAnnual(v === "annual")}
            options={[
              { value: "monthly", label: "Monthly" },
              { value: "annual", label: "Annual -20%" },
            ]}
          />
          <SegmentedToggle
            label="Currency"
            value={currency}
            onChange={setCurrency}
            options={[
              { value: "USD", label: "USD $" },
              { value: "INR", label: "INR ₹" },
            ]}
          />
        </div>
      </div>

      {/* Plans */}
      <section className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
        {PLANS.map((plan) => {
          const mult = annual && plan.usd > 0 ? 0.8 : 1;
          const planUsd = plan.usd * mult;
          const unit = plan.usd === 0 ? "once" : annual ? "/mo (yr)" : "/mo";

          const ecoCount = Math.floor(plan.creditsNum / baseline.eco.credits);
          const stdCount = Math.floor(plan.creditsNum / baseline.std.credits);
          const stuCount = Math.floor(plan.creditsNum / baseline.studio.credits);
          const note =
            plan.usd === 0
              ? `${ecoCount} Economy video (45s)`
              : `~${ecoCount} Eco · ~${stdCount} Std · ~${stuCount} Studio`;

          const effCogsStd = (plan.creditsNum / baseline.std.credits) * baseline.std.rawCogs;
          const cardFee = planUsd > 0 ? planUsd * 0.029 + 0.3 : 0;
          const estProfit = planUsd - effCogsStd - cardFee;
          const estMargin = planUsd > 0 ? Math.round((estProfit / planUsd) * 100) : 0;

          return (
            <Surface
              key={plan.id}
              padded="md"
              className={cn(
                "relative flex flex-col",
                plan.featured && "border-2 border-[var(--color-primary)] bg-white shadow-[var(--shadow-sm)]"
              )}
            >
              {plan.featured ? (
                <span className="absolute -top-3 left-4 rounded-[6px] bg-[var(--color-primary)] px-2 py-0.5 text-[12px] font-medium text-[var(--color-on-primary)]">
                  Popular
                </span>
              ) : null}
              <h2 className="text-[18px] font-bold text-[var(--color-text)]">{plan.name}</h2>
              <p className="text-[13px] text-[var(--color-text-muted)]">{plan.desc}</p>

              <div className="mt-4 flex items-baseline gap-1">
                <span className="font-mono text-[32px] font-bold tracking-[-0.03em] text-[var(--color-text)]">
                  {fmt(planUsd, currency, 0)}
                </span>
                <span className="text-[12px] text-[var(--color-text-muted)]">{unit}</span>
              </div>

              <div className="mt-3 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-3 py-2">
                <div className="font-mono text-[13px] font-semibold text-[var(--color-primary-ink)]">{plan.credits}</div>
                <div className="text-[11px] text-[var(--color-text-muted)]">{note}</div>
              </div>

              <Button variant={plan.featured ? "primary" : "outline"} className="mt-4 w-full" disabled>
                {plan.cta}
              </Button>

              <ul className="mt-4 space-y-1.5 text-[13px] text-[var(--color-text)]">
                {plan.features.map((f) => (
                  <li key={f} className="flex items-center gap-2">
                    <Check className="h-4 w-4 shrink-0 text-[var(--color-primary)]" aria-hidden="true" />
                    <span>{f}</span>
                  </li>
                ))}
              </ul>

              {founderMode ? (
                <div className="mt-auto border-t border-dashed border-[var(--color-border)] pt-3 font-mono text-[12px] font-medium text-[var(--color-success-ink)]">
                  {plan.usd === 0
                    ? `CAC ~${fmt(baseline.eco.rawCogs, currency)} · Economy only`
                    : `Profit ~${fmt(estProfit, currency, 2)}/mo (${estMargin}%)`}
                </div>
              ) : null}
            </Surface>
          );
        })}
      </section>

      {/* Top-ups */}
      <section className="grid grid-cols-1 gap-3 md:grid-cols-3">
        {TOPUPS.map((pack) => (
          <Surface key={pack.label} padded="sm" className="flex items-center justify-between gap-3">
            <div>
              <div className="text-[14px] font-semibold text-[var(--color-text)]">Top-up, {pack.label}</div>
              <div className="text-[12px] text-[var(--color-text-muted)]">
                {pack.approx}, {fmt(pack.usd / pack.creditsNum, currency, 3)}/cr
              </div>
            </div>
            <div className="font-mono text-[18px] font-bold text-[var(--color-primary-ink)]">
              {fmt(pack.usd, currency, 0)}
            </div>
          </Surface>
        ))}
      </section>

      {/* Calculator */}
      <section className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-[17px] font-semibold text-[var(--color-text)]">
            <Calculator className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
            Credit &amp; Margin Calculator
          </h2>
          <Badge intent="success">Live</Badge>
        </div>

        <Surface padded="md">
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1.2fr_0.8fr]">
            <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
              <label className="space-y-1 text-[12px] font-medium text-[var(--color-text-muted)]">
                <span>Model tier</span>
                <select
                  value={profileKey}
                  onChange={(e) => setProfileKey(e.target.value as ModelProfileKey)}
                  className="w-full rounded-[8px] border border-[var(--color-border-strong)] bg-[var(--color-surface)] px-3 py-2 text-[13px] font-normal text-[var(--color-text)]"
                >
                  {(Object.keys(MODEL_PROFILES) as ModelProfileKey[]).map((key) => (
                    <option key={key} value={key}>
                      {MODEL_PROFILES[key].name} ({MODEL_PROFILES[key].label})
                    </option>
                  ))}
                </select>
              </label>

              <label className="space-y-1 text-[12px] font-medium text-[var(--color-text-muted)]">
                <span>Voice</span>
                <select
                  value={voiceKey}
                  onChange={(e) => setVoiceKey(e.target.value as VoiceKey)}
                  className="w-full rounded-[8px] border border-[var(--color-border-strong)] bg-[var(--color-surface)] px-3 py-2 text-[13px] font-normal text-[var(--color-text)]"
                >
                  {(Object.keys(VOICE_OPTIONS) as VoiceKey[]).map((key) => {
                    const v = VOICE_OPTIONS[key];
                    const priceText = v.unitUsd === 0 ? fmt(0, currency, 0) : `${fmt(v.unitUsd, currency, 3)}${v.unitLabel}`;
                    return (
                      <option key={key} value={key}>
                        {v.name} ({priceText})
                      </option>
                    );
                  })}
                </select>
              </label>

              <label className="space-y-1 text-[12px] font-medium text-[var(--color-text-muted)]">
                <span>Duration: <strong className="tabular-nums text-[var(--color-text)]">{duration}s</strong></span>
                <input
                  type="range"
                  min={15}
                  max={90}
                  step={15}
                  value={duration}
                  onChange={(e) => setDuration(Number(e.target.value))}
                  className="w-full accent-[var(--color-primary)]"
                />
              </label>

              <label className="space-y-1 text-[12px] font-medium text-[var(--color-text-muted)]">
                <span>AI B-roll (6s)</span>
                <select
                  value={clipKey}
                  onChange={(e) => setClipKey(e.target.value as ClipKey)}
                  className="w-full rounded-[8px] border border-[var(--color-border-strong)] bg-[var(--color-surface)] px-3 py-2 text-[13px] font-normal text-[var(--color-text)]"
                >
                  {(Object.keys(CLIP_OPTIONS) as ClipKey[]).map((key) => {
                    const c = CLIP_OPTIONS[key];
                    return (
                      <option key={key} value={key}>
                        {c.cost === 0 ? c.name : `${c.name} (${fmt(c.cost, currency)})`}
                      </option>
                    );
                  })}
                </select>
              </label>

              <label className="space-y-1 text-[12px] font-medium text-[var(--color-text-muted)]">
                <span>Retry buffer</span>
                <select
                  value={buffer}
                  onChange={(e) => setBuffer(Number(e.target.value))}
                  className="w-full rounded-[8px] border border-[var(--color-border-strong)] bg-[var(--color-surface)] px-3 py-2 text-[13px] font-normal text-[var(--color-text)]"
                >
                  <option value={1}>0 retries (1.0×)</option>
                  <option value={1.25}>Normal (+25%)</option>
                  <option value={1.5}>Heavy (+50%)</option>
                </select>
              </label>

              <label className="space-y-1 text-[12px] font-medium text-[var(--color-text-muted)]">
                <span>Videos / month</span>
                <select
                  value={monthlyVideos}
                  onChange={(e) => setMonthlyVideos(Number(e.target.value))}
                  className="w-full rounded-[8px] border border-[var(--color-border-strong)] bg-[var(--color-surface)] px-3 py-2 text-[13px] font-normal text-[var(--color-text)]"
                >
                  <option value={5}>5 / mo</option>
                  <option value={15}>15 / mo</option>
                  <option value={30}>30 / mo</option>
                  <option value={60}>60 / mo</option>
                </select>
              </label>
            </div>

            <div className="flex flex-col justify-between gap-3 rounded-[12px] bg-[var(--color-stage-panel)] p-5 text-[var(--color-stage-light)]">
              <div>
                <div className="text-[12px] font-medium text-[var(--color-stage-muted)]">Per video</div>
                <div className="mt-1 tabular-nums text-[36px] font-bold leading-none text-[var(--color-stage-accent)]">{estimate.credits} cr</div>
                <div className="mt-1.5 text-[13px] text-[var(--color-stage-muted)]">
                  {fmt(estimate.revPerVideo, currency)} on {estimate.planName}
                </div>
              </div>

              <div className="space-y-1.5 border-t border-white/15 pt-3 text-[13px]">
                <div className="flex justify-between">
                  <span className="text-[var(--color-stage-muted)]">Monthly total</span>
                  <span className="tabular-nums font-semibold">{estimate.totalMonthlyCredits.toLocaleString()} cr</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--color-stage-muted)]">API + render cost</span>
                  <span className="tabular-nums font-semibold">{fmt(estimate.rawCogs, currency)}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--color-stage-muted)]">Card fee (~3.4%)</span>
                  <span className="tabular-nums font-semibold">{fmt(estimate.fee, currency)}</span>
                </div>
                <div className="flex justify-between border-t border-white/10 pt-2">
                  <span className="text-[var(--color-stage-muted)]">Profit / video</span>
                  <span className={cn("tabular-nums font-bold", estimate.profit >= 0 ? "text-[var(--color-stage-success)]" : "text-[var(--color-stage-danger)]")}>
                    {estimate.profit >= 0 ? "+" : ""}
                    {fmt(estimate.profit, currency)} ({estimate.marginPct}%)
                  </span>
                </div>
              </div>
            </div>
          </div>
        </Surface>
      </section>

      {/* Rate Card */}
      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="flex items-center gap-2 text-[17px] font-semibold text-[var(--color-text)]">
            <Layers className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
            Credit Rate Card
          </h2>
          <span className="text-[12px] text-[var(--color-text-muted)]">
            Source: <code className="font-mono">finance.py</code>, <code className="font-mono">speech_pricing.py</code>, <code className="font-mono">video_gen.py</code>
          </span>
        </div>
        <Surface padded="none" className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-[13px]">
              <thead className="border-b border-[var(--color-border)] bg-[var(--color-surface-muted)] text-[12px] text-[var(--color-text-muted)]">
                <tr>
                  <th className="px-4 py-2.5 font-semibold">Item</th>
                  <th className="px-4 py-2.5 font-semibold">Models</th>
                  <th className="px-4 py-2.5 font-semibold">COGS</th>
                  <th className="px-4 py-2.5 font-semibold">Credits</th>
                  <th className="px-4 py-2.5 font-semibold">Price</th>
                  <th className="px-4 py-2.5 font-semibold">Margin</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--color-border)]">
                {rateRows.map((row) => (
                  <tr key={row.action} className="hover:bg-[var(--color-surface-subtle)]">
                    <td className="px-4 py-2.5 font-semibold text-[var(--color-text)]">{row.action}</td>
                    <td className="px-4 py-2.5 text-[var(--color-text-muted)]">{row.models}</td>
                    <td className="px-4 py-2.5 font-mono">{row.cogs}</td>
                    <td className="px-4 py-2.5 font-mono font-bold text-[var(--color-text)]">{row.credits}</td>
                    <td className="px-4 py-2.5 font-mono">{row.price}</td>
                    <td className="px-4 py-2.5 font-mono text-[var(--color-success-ink)]">{row.margin}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Surface>
      </section>

      {/* Bottom 2 cards: Break-even + Credit Flow */}
      <section className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Surface padded="md" className="space-y-3">
          <h2 className="flex items-center gap-2 text-[16px] font-semibold text-[var(--color-text)]">
            <Wallet className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
            Beta Break-Even
          </h2>
          <div className="grid grid-cols-2 gap-3">
            <div className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-3">
              <div className="text-[12px] font-medium text-[var(--color-text-muted)]">Infra / mo (est.)</div>
              <div className="mt-1 tabular-nums text-[20px] font-bold text-[var(--color-text)]">
                {fmtRange(95, 180, currency, 0)}
              </div>
            </div>
            <div className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-3">
              <div className="text-[12px] font-medium text-[var(--color-text-muted)]">Break-even</div>
              <div className="mt-1 tabular-nums text-[20px] font-bold text-[var(--color-success-ink)]">4 Studio</div>
            </div>
          </div>
          <p className="text-[13px] text-[var(--color-text-muted)]">
            Stripe 2.9% + {fmt(0.3, currency)}, Razorpay ~2% + GST, R2 {fmt(0, currency, 0)} egress.
          </p>
        </Surface>

        <Surface padded="md" className="space-y-3">
          <h2 className="flex items-center gap-2 text-[16px] font-semibold text-[var(--color-text)]">
            <ShieldCheck className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
            How Credits Flow
          </h2>
          <div className="grid grid-cols-2 gap-2 text-[13px]">
            <div className="rounded-[8px] bg-[var(--color-surface-muted)] px-3 py-2">
              <span className="font-mono font-bold text-[var(--color-primary)]">1.</span> Quote cost
            </div>
            <div className="rounded-[8px] bg-[var(--color-surface-muted)] px-3 py-2">
              <span className="font-mono font-bold text-[var(--color-primary)]">2.</span> Hold credits
            </div>
            <div className="rounded-[8px] bg-[var(--color-surface-muted)] px-3 py-2">
              <span className="font-mono font-bold text-[var(--color-primary)]">3.</span> Run w/ our keys
            </div>
            <div className="rounded-[8px] bg-[var(--color-surface-muted)] px-3 py-2">
              <span className="font-mono font-bold text-[var(--color-primary)]">4.</span> Refund unused
            </div>
          </div>
          <p className="text-[12px] text-[var(--color-text-muted)]">
            API rates are real (verified 2026-12-13); FX is 1 USD = ₹{INR_RATE}. Items marked (est.) depend on hosting/plan tier.
          </p>
        </Surface>
      </section>
    </div>
  );
}
