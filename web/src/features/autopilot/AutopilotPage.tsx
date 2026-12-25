import { useMemo, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  AlertTriangle,
  CalendarClock,
  CheckCircle2,
  Compass,
  ExternalLink,
  Pause,
  Pencil,
  Play,
  Plus,
  Search,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { useSession } from "../../app/providers";
import { Badge } from "../../design-system/components/Badge";
import { Button } from "../../design-system/components/Button";
import { Input, SelectNative, Textarea } from "../../design-system/components/Input";
import { StatusBadge } from "../../design-system/components/StatusBadge";
import { Surface } from "../../design-system/components/Surface";
import { EmptyState } from "../../design-system/patterns/EmptyState";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { FormField } from "../../design-system/patterns/FormField";
import { LoadingState } from "../../design-system/patterns/LoadingState";
import { PageHeader } from "../../design-system/patterns/PageHeader";
import { SectionHeader } from "../../design-system/patterns/SectionHeader";
import {
  ApiError,
  cancelIdeaDiscovery,
  discoverIdeas,
  type DiscoveryCandidate,
  createIdempotencyKey,
  getWorkflowReadiness,
  request,
  safeExternal,
  type CreateVideo,
  type EnrichedPublishAccount,
  type Preset,
  type ProductionPreset,
  type ProductionTargetInput,
  type Provider,
  type Rule,
} from "../../lib/api-client";
import { hasCapability } from "../../lib/permissions";
import { queryKeys } from "../../lib/query-keys";
import { STYLE_LABELS } from "../../lib/status-presentation";
import { formatDateTime, formatUsd, localTimezoneLabel } from "../../lib/time";

type AutopilotRulePayload = Omit<Rule, "id" | "next_run_at" | "last_run_at" | "last_result">;

const PRESET_RENDER_DIMENSIONS: Record<Preset, { width: number; height: number; fps: number; crf: number; concurrency: number }> = {
  fast: { width: 720, height: 1280, fps: 24, crf: 25, concurrency: 2 },
  balanced: { width: 720, height: 1280, fps: 30, crf: 22, concurrency: 2 },
  studio: { width: 1080, height: 1920, fps: 30, crf: 19, concurrency: 4 },
};

const RESEARCH_PROVIDERS = [
  ["auto", "Auto (workspace default)"],
  ["openai", "OpenAI"],
  ["anthropic", "Anthropic"],
  ["gemini", "Gemini"],
] as const;

const PRODUCTION_PROVIDERS = [
  ["auto", "Auto (workspace default)"],
  ["openai_agents", "OpenAI Agents"],
  ["claude_managed", "Claude Managed Agents"],
  ["self_managed_openai", "Self-Managed OpenAI"],
] as const;

function words(value: string): string {
  return value.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
}

function parseCommaList(raw: string): string[] {
  return raw
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

function toRulePayload(rule: Rule, overrides?: Partial<AutopilotRulePayload>): AutopilotRulePayload {
  return {
    name: rule.name,
    enabled: rule.enabled,
    timezone: rule.timezone,
    local_time: rule.local_time,
    region: rule.region,
    audience: rule.audience,
    language: rule.language,
    categories: rule.categories,
    exclusions: rule.exclusions,
    max_daily_jobs: rule.max_daily_jobs,
    max_daily_spend: rule.max_daily_spend,
    max_age_hours: rule.max_age_hours,
    min_sources: rule.min_sources,
    target_account_ids: rule.target_account_ids ?? [],
    per_account_daily_cap: rule.per_account_daily_cap ?? {},
    format_class: rule.format_class ?? "auto",
    video: rule.video,
    ...overrides,
  };
}

function describeRulePlainEnglish(params: {
  localTime: string;
  timezone: string;
  categories: string[];
  genre: string;
  region: string;
  maxDailyJobs: number;
  maxDailySpend: number;
  maxCostPerVideo: number;
  reviewPlan: boolean;
}): string {
  const topics =
    params.categories.length > 0
      ? params.categories.join(", ")
      : params.genre
        ? `${params.genre} topics`
        : "eligible trending topics";
  const reviewNote = params.reviewPlan
    ? "require script/plan review and final human approval before publishing"
    : "require human approval before publishing";
  return `Every day at ${params.localTime || "09:00"} (${params.timezone || "UTC"}) watch ${topics} in ${
    params.region || "US"
  } → create at most ${params.maxDailyJobs} video(s)/day, cap ${formatUsd(params.maxDailySpend)}/day (${formatUsd(
    params.maxCostPerVideo
  )}/video), ${reviewNote}.`;
}

function CandidateCard({ candidate, operationId }: { candidate: DiscoveryCandidate; operationId: string }) {
  const title = candidate.topic ?? candidate.title ?? "Discovered topic";
  const primaryLink = safeExternal(candidate.url);
  const sources = candidate.sources ?? [];

  return (
    <Surface padded="md" className="space-y-3 border-[var(--color-border)] bg-[var(--color-surface)]">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h4 className="text-[15px] font-semibold text-[var(--color-text)]">{title}</h4>
          {candidate.selection_reason ? (
            <p className="mt-1 text-[13px] text-[var(--color-text-muted)]">{candidate.selection_reason}</p>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {candidate.signal ? <Badge intent="info">{words(candidate.signal)}</Badge> : null}
          {candidate.region ? <Badge intent="neutral">Region: {candidate.region}</Badge> : null}
          {typeof candidate.score === "number" ? (
            <Badge intent="brand">Evidence rank: {candidate.score}</Badge>
          ) : null}
        </div>
      </div>

      <div className="flex flex-wrap gap-x-4 gap-y-1 text-[12px] text-[var(--color-text-muted)]">
        <span>Published: {formatDateTime(candidate.published_at)}</span>
        <span>Fetched / observed: {formatDateTime(candidate.observed_at)}</span>
        {candidate.freshness_tier ? <span>Recency: {words(candidate.freshness_tier)}</span> : null}
        {candidate.origin ? <span>Feed: {candidate.origin}</span> : null}
        {candidate.approx_traffic ? <span>Reported traffic floor: {candidate.approx_traffic}</span> : null}
      </div>

      {candidate.format_angles?.short_form || candidate.format_angles?.long_form ? (
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {candidate.format_angles.short_form ? (
            <div className="rounded-[6px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-2 text-[12px]">
              <div className="font-semibold text-[var(--color-text)]">Short-form angle (9:16)</div>
              <p className="mt-0.5 text-[var(--color-text-muted)]">{candidate.format_angles.short_form.hook_angle}</p>
            </div>
          ) : null}
          {candidate.format_angles.long_form ? (
            <div className="rounded-[6px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-2 text-[12px]">
              <div className="font-semibold text-[var(--color-text)]">Long-form angle (16:9)</div>
              <p className="mt-0.5 text-[var(--color-text-muted)]">{candidate.format_angles.long_form.thesis_angle}</p>
            </div>
          ) : null}
        </div>
      ) : null}

      {candidate.score_components && Object.keys(candidate.score_components).length > 0 ? (
        <details className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-2.5 text-[12px]">
          <summary className="cursor-pointer font-medium text-[var(--color-primary-ink)]">
            Evidence evaluation factors
          </summary>
          <dl className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4">
            {Object.entries(candidate.score_components).map(([key, val]) => (
              <div key={key} className="rounded-[6px] bg-white px-2 py-1">
                <dt className="text-[11px] text-[var(--color-text-muted)]">{words(key)}</dt>
                <dd className="tabular-nums font-semibold text-[var(--color-text)]">{val}</dd>
              </div>
            ))}
          </dl>
        </details>
      ) : null}

      {primaryLink || sources.length > 0 ? (
        <div className="space-y-1.5 border-t border-[var(--color-border)] pt-2.5">
          <div className="text-[12px] font-semibold text-[var(--color-text)]">
            Corroborating sources ({sources.length || (primaryLink ? 1 : 0)})
          </div>
          {primaryLink ? (
            <a
              href={primaryLink}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-[13px] font-medium text-[var(--color-primary-ink)] hover:underline"
            >
              <span>Open primary source</span>
              <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
            </a>
          ) : null}
          <ul className="space-y-1.5">
            {sources.map((src, idx) => {
              const safeUrl = safeExternal(src.url);
              return (
                <li
                  key={`${src.url ?? idx}`}
                  className="rounded-[6px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] px-2.5 py-2 text-[12px]"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    {safeUrl ? (
                      <a
                        href={safeUrl}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 font-medium text-[var(--color-primary-ink)] hover:underline"
                      >
                        <span>{src.title || safeUrl}</span>
                        <ExternalLink className="h-3 w-3 shrink-0" aria-hidden="true" />
                      </a>
                    ) : (
                      <span className="font-medium text-[var(--color-text)]">{src.title || "Source"}</span>
                    )}
                    <span className="text-[var(--color-text-muted)]">
                      {src.publisher ? `${src.publisher}` : ""}
                      {src.published_at ? ` · Published ${formatDateTime(src.published_at)}` : ""}
                    </span>
                  </div>
                  {src.excerpt ? (
                    <p className="mt-1 line-clamp-2 text-[var(--color-text-muted)]">{src.excerpt}</p>
                  ) : null}
                </li>
              );
            })}
          </ul>
        </div>
      ) : null}

      <div className="flex justify-end border-t border-[var(--color-border)] pt-2">
        <Link
          to="/create"
          state={{
            config: {
              entry_mode: "manual",
              topic: title,
              discovery_selection: { operation_id: operationId, candidate_id: candidate.candidate_id },
              region: candidate.region && candidate.region.length === 2 ? candidate.region : "US",
            },
          }}
        >
          <Button variant="outline" size="sm">
            Create one-off video from topic
          </Button>
        </Link>
      </div>
    </Surface>
  );
}

function RuleBuilderForm({
  rule,
  presets,
  providers,
  accounts,
  onDone,
}: {
  rule?: Rule;
  presets: ProductionPreset[];
  providers: Provider[];
  accounts: EnrichedPublishAccount[];
  onDone: () => void;
}) {
  const queryClient = useQueryClient();
  const defaultTz = useMemo(() => localTimezoneLabel(), []);

  const [name, setName] = useState(rule?.name ?? "");
  const [enabled, setEnabled] = useState(rule?.enabled ?? false);
  const [timezone, setTimezone] = useState(rule?.timezone ?? defaultTz ?? "UTC");
  const [localTime, setLocalTime] = useState(rule?.local_time ?? "09:00");
  const [region, setRegion] = useState(rule?.region ?? "US");
  const [audience, setAudience] = useState(rule?.audience ?? "Curious general audience");
  const [language, setLanguage] = useState(rule?.language ?? "en");
  const [categoriesText, setCategoriesText] = useState(rule?.categories?.join(", ") ?? "");
  const [exclusionsText, setExclusionsText] = useState(rule?.exclusions?.join(", ") ?? "");
  const [maxDailyJobs, setMaxDailyJobs] = useState(rule?.max_daily_jobs ?? 1);
  const [maxDailySpend, setMaxDailySpend] = useState(rule?.max_daily_spend ?? 5);
  const [maxAgeHours, setMaxAgeHours] = useState(rule?.max_age_hours ?? 72);
  const [minSources, setMinSources] = useState(rule?.min_sources ?? 2);

  // Video production config
  const [genre, setGenre] = useState(rule?.video?.genre ?? "educational");
  const [brief, setBrief] = useState(rule?.video?.brief ?? "");
  const [styleId, setStyleId] = useState<CreateVideo["style_id"]>(rule?.video?.style_id ?? "motion_graphics");
  const [duration, setDuration] = useState(rule?.video?.target_duration_seconds ?? 45);
  const longPolicy = useQuery({
    queryKey: ["production-profiles", "long-form", "duration"],
    queryFn: () => request<import("../../api").ProductionCapabilitiesResponse>("/production-profiles"),
    enabled: duration > 180,
    staleTime: 0,
  }).data?.profiles.find(p => p.kind === "long");
  const [preset, setPreset] = useState<Preset>(rule?.video?.generation?.preset ?? "balanced");
  const [maxCost, setMaxCost] = useState(rule?.video?.generation?.max_cost ?? 3);
  const [reviewPlan, setReviewPlan] = useState(Boolean(rule?.video?.generation?.review_creative_plan));
  const [stage1Provider, setStage1Provider] = useState(rule?.video?.stage1?.provider ?? "auto");
  const [stage1Model, setStage1Model] = useState(rule?.video?.stage1?.model ?? "");
  const [stage2Provider, setStage2Provider] = useState(rule?.video?.stage2?.provider ?? "auto");
  const [stage2Model, setStage2Model] = useState(rule?.video?.stage2?.model ?? "");
  const [workflowEngine, setWorkflowEngine] = useState<"langgraph_v1" | "legacy">(
    rule?.video?.execution?.workflow_engine === "legacy" ? "legacy" : "langgraph_v1"
  );
  const [selectedTargets, setSelectedTargets] = useState<Array<"instagram_reels" | "youtube_shorts" | "youtube_standard">>(
    () => {
      const existing = rule?.video?.targets ?? [];
      const keys: Array<"instagram_reels" | "youtube_shorts" | "youtube_standard"> = [];
      for (const t of existing) {
        if (t.platform === "instagram" && t.surface === "reels") keys.push("instagram_reels");
        if (t.platform === "youtube" && t.surface === "shorts") keys.push("youtube_shorts");
        if (t.platform === "youtube" && t.surface === "standard") keys.push("youtube_standard");
      }
      return keys.length > 0 ? keys : ["youtube_shorts"];
    }
  );
  const [selectedPresetId, setSelectedPresetId] = useState("");
  const [targetAccountIds, setTargetAccountIds] = useState<string[]>(rule?.target_account_ids ?? []);
  const [perAccountCaps, setPerAccountCaps] = useState<Record<string, string>>(() => {
    const map: Record<string, string> = {};
    for (const [accId, cap] of Object.entries(rule?.per_account_daily_cap ?? {})) {
      map[accId] = String(cap);
    }
    return map;
  });
  const [formatClass, setFormatClass] = useState<"auto" | "shorts" | "long_form">(rule?.format_class ?? "auto");
  const [validationError, setValidationError] = useState<string | null>(null);

  const saveMutation = useMutation({
    mutationFn: (body: AutopilotRulePayload) =>
      request<Rule>(
        rule ? `/autopilot/rules/${encodeURIComponent(rule.id)}` : "/autopilot/rules",
        {
          method: rule ? "PATCH" : "POST",
          body,
        }
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.autopilotRules() });
      toast.success(rule ? "Autopilot rule updated." : "Autopilot rule created.");
      onDone();
    },
  });

  const applyPreset = (presetId: string) => {
    setSelectedPresetId(presetId);
    const match = presets.find((p) => p.id === presetId);
    if (!match) return;
    const v = match.video;
    if (v.genre) setGenre(v.genre);
    if (v.brief) setBrief(v.brief);
    setStyleId(v.style_id);
    setDuration(v.target_duration_seconds);
    setPreset(v.generation.preset);
    setMaxCost(v.generation.max_cost);
    setReviewPlan(Boolean(v.generation.review_creative_plan));
    setStage1Provider(v.stage1.provider);
    setStage1Model(v.stage1.model ?? "");
    setStage2Provider(v.stage2.provider);
    setStage2Model(v.stage2.model ?? "");
    if (v.execution?.workflow_engine) {
      setWorkflowEngine(v.execution.workflow_engine);
    }
  };

  const parsedCategories = useMemo(() => parseCommaList(categoriesText), [categoriesText]);
  const liveSummary = describeRulePlainEnglish({
    localTime,
    timezone,
    categories: parsedCategories,
    genre,
    region: region.toUpperCase(),
    maxDailyJobs,
    maxDailySpend,
    maxCostPerVideo: maxCost,
    reviewPlan,
  });

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    const cleanName = name.trim();
    const cleanRegion = region.trim().toUpperCase();
    if (!cleanName) {
      setValidationError("Enter a rule name.");
      return;
    }
    if (!/^[A-Z]{2}$/.test(cleanRegion)) {
      setValidationError("Region must be a 2-letter uppercase country code (e.g. US, IN, GB).");
      return;
    }
    if (maxCost > maxDailySpend) {
      setValidationError("Per-video max cost cannot exceed the rule's daily spend cap.");
      return;
    }
    setValidationError(null);

    const targets: ProductionTargetInput[] = selectedTargets.map((key) =>
      key === "instagram_reels"
        ? { platform: "instagram", surface: "reels", export_only: true }
        : key === "youtube_shorts"
          ? { platform: "youtube", surface: "shorts", export_only: true }
          : { platform: "youtube", surface: "standard", export_only: true }
    );
    const landscapeOnly =
      targets.length > 0 && targets.every((t) => t.platform === "youtube" && t.surface === "standard");
    if (duration > 180 && (!longPolicy || duration < longPolicy.duration_min_seconds ||
        duration > longPolicy.duration_max_seconds || !landscapeOnly || formatClass === "shorts")) {
      setValidationError("Long programs require a supported duration and only YouTube standard targets.");
      return;
    }
    if (duration > 180 && !longPolicy?.execution_available) {
      setValidationError(longPolicy?.unavailable_reason || "Long execution is unavailable.");
      return;
    }
    const renderBase = PRESET_RENDER_DIMENSIONS[preset];
    const renderWidth = landscapeOnly ? (renderBase.width === 720 ? 1280 : 1920) : renderBase.width;
    const renderHeight = landscapeOnly ? (renderBase.width === 720 ? 720 : 1080) : renderBase.height;

    const parsedPerAccountCaps: Record<string, number> = {};
    for (const accId of targetAccountIds) {
      const raw = (perAccountCaps[accId] ?? "").trim();
      if (raw) {
        const num = Number(raw);
        if (Number.isInteger(num) && num >= 1 && num <= 50) {
          parsedPerAccountCaps[accId] = num;
        }
      }
    }

    const payload: AutopilotRulePayload = {
      name: cleanName,
      enabled,
      timezone: timezone.trim() || "UTC",
      local_time: localTime,
      region: cleanRegion,
      audience: audience.trim() || "General audience",
      language: language.trim() || "en",
      categories: parsedCategories,
      exclusions: parseCommaList(exclusionsText),
      max_daily_jobs: maxDailyJobs,
      max_daily_spend: maxDailySpend,
      max_age_hours: maxAgeHours,
      min_sources: minSources,
      target_account_ids: targetAccountIds,
      per_account_daily_cap: parsedPerAccountCaps,
      format_class: formatClass,
      video: {
        schema_version: "1.0.0",
        entry_mode: "autonomous",
        brief: brief.trim() || undefined,
        genre: genre.trim() || "educational",
        style_id: styleId,
        audience: audience.trim() || "General audience",
        language: language.trim() || "en",
        region: cleanRegion,
        target_duration_seconds: duration,
        ...(duration > 180 ? {production_profile: {version: "1.0.0" as const, kind: "long" as const}} : {}),
        aspect_ratio: formatClass === "long_form" ? "16:9" : formatClass === "shorts" ? "9:16" : landscapeOnly ? "16:9" : "9:16",
        targets,
        stage1: {
          provider: stage1Provider,
          model: stage1Model.trim() || undefined,
        },
        stage2: {
          provider: stage2Provider,
          model: stage2Model.trim() || undefined,
          execution_mode: stage2Provider === "self_managed_openai" ? "self_hosted" : "hybrid",
        },
        stage3: {
          destination_account_ids: targetAccountIds.length > 0 ? targetAccountIds : (rule?.video?.stage3?.destination_account_ids ?? []),
          approval_required: true,
        },
        generation: {
          preset,
          priority: rule?.video?.generation?.priority ?? 0,
          timeout_seconds: rule?.video?.generation?.timeout_seconds ?? 900,
          max_iterations: rule?.video?.generation?.max_iterations ?? 2,
          max_cost: maxCost,
          review_creative_plan: reviewPlan,
          render: {
            width: renderWidth,
            height: renderHeight,
            fps: renderBase.fps,
            codec: "h264",
            concurrency: renderBase.concurrency,
            crf: renderBase.crf,
            narration: true,
            caption: true,
            music: "auto",
          },
        },
        execution: {
          workflow_engine: workflowEngine,
          ...(workflowEngine === "langgraph_v1" ? { multi_agent_stage1: true } : {}),
        },
      },
    };
    saveMutation.mutate(payload);
  };

  return (
    <Surface padded="lg" className="space-y-5 border-[var(--color-primary)]">
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[var(--color-border)] pb-3">
        <div>
          <h3 className="text-[18px] font-semibold text-[var(--color-text)]">
            {rule ? `Edit schedule: ${rule.name}` : "New recurring Autopilot rule"}
          </h3>
          <p className="text-[13px] text-[var(--color-text-muted)]">
            Configure schedule, topic guards, spending limits, and production defaults.
          </p>
        </div>
        <Badge intent={enabled ? "success" : "attention"}>{enabled ? "Enabled" : "Paused until enabled"}</Badge>
      </div>

      {/* Live plain-English rule summary */}
      <div
        role="region"
        aria-label="Plain-English rule summary"
        className="rounded-[8px] border border-[var(--color-border-brand)] bg-[var(--color-primary-soft)] p-3.5 text-[14px] text-[var(--color-primary-ink)]"
      >
        <div className="text-[12px] font-medium">Live schedule summary</div>
        <p className="mt-1 font-medium">{liveSummary}</p>
      </div>

      <form onSubmit={handleSubmit} className="space-y-5">
        {presets.length > 0 ? (
          <FormField label="Load from saved production preset" optional>
            {({ id }) => (
              <SelectNative id={id} value={selectedPresetId} onChange={(e) => applyPreset(e.target.value)}>
                <option value="">Keep current settings</option>
                {presets.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </SelectNative>
            )}
          </FormField>
        ) : null}

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <FormField label="Rule name">
            {({ id }) => (
              <Input
                id={id}
                required
                maxLength={100}
                placeholder="Morning science explainers"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            )}
          </FormField>
          <FormField label="Daily run time (local)">
            {({ id }) => (
              <Input
                id={id}
                type="time"
                required
                value={localTime}
                onChange={(e) => setLocalTime(e.target.value)}
              />
            )}
          </FormField>
          <FormField label="Timezone (IANA)" helper="e.g. UTC, America/New_York, Asia/Kolkata">
            {({ id }) => (
              <Input
                id={id}
                required
                value={timezone}
                onChange={(e) => setTimezone(e.target.value)}
              />
            )}
          </FormField>
          <FormField label="Trend region (ISO-2)" helper="2 uppercase letters, e.g. US, IN, GB">
            {({ id }) => (
              <Input
                id={id}
                required
                maxLength={2}
                value={region}
                onChange={(e) => setRegion(e.target.value.toUpperCase())}
              />
            )}
          </FormField>
          <FormField label="Topics / categories (comma-separated)" optional>
            {({ id }) => (
              <Input
                id={id}
                placeholder="science, space, physics"
                value={categoriesText}
                onChange={(e) => setCategoriesText(e.target.value)}
              />
            )}
          </FormField>
          <FormField label="Excluded keywords (comma-separated)" optional>
            {({ id }) => (
              <Input
                id={id}
                placeholder="celebrity, politics"
                value={exclusionsText}
                onChange={(e) => setExclusionsText(e.target.value)}
              />
            )}
          </FormField>
          <FormField label="Max videos per day (1–10)">
            {({ id }) => (
              <Input
                id={id}
                type="number"
                min={1}
                max={10}
                required
                value={maxDailyJobs}
                onChange={(e) => setMaxDailyJobs(Math.max(1, Math.min(10, Number(e.target.value) || 1)))}
              />
            )}
          </FormField>
          <FormField label="Rule daily spend cap (USD)">
            {({ id }) => (
              <Input
                id={id}
                type="number"
                min={0.01}
                max={1000}
                step="0.01"
                required
                value={maxDailySpend}
                onChange={(e) => setMaxDailySpend(Math.max(0.01, Number(e.target.value) || 1))}
              />
            )}
          </FormField>
          <FormField label="Max spend per video (USD)">
            {({ id }) => (
              <Input
                id={id}
                type="number"
                min={0.01}
                max={100}
                step="0.01"
                required
                value={maxCost}
                onChange={(e) => setMaxCost(Math.max(0.01, Number(e.target.value) || 1))}
              />
            )}
          </FormField>
          <FormField label="Max topic age (hours, 12–720)">
            {({ id }) => (
              <Input
                id={id}
                type="number"
                min={12}
                max={720}
                required
                value={maxAgeHours}
                onChange={(e) => setMaxAgeHours(Math.max(12, Math.min(720, Number(e.target.value) || 72)))}
              />
            )}
          </FormField>
          <FormField label="Minimum corroborating sources (2–4)">
            {({ id }) => (
              <Input
                id={id}
                type="number"
                min={2}
                max={4}
                required
                value={minSources}
                onChange={(e) => setMinSources(Math.max(2, Math.min(4, Number(e.target.value) || 2)))}
              />
            )}
          </FormField>
          <FormField label="Audience">
            {({ id }) => (
              <Input
                id={id}
                maxLength={240}
                value={audience}
                onChange={(e) => setAudience(e.target.value)}
              />
            )}
          </FormField>
          <FormField label="Genre">
            {({ id }) => (
              <Input id={id} maxLength={80} value={genre} onChange={(e) => setGenre(e.target.value)} />
            )}
          </FormField>
          <FormField label="Language">
            {({ id }) => (
              <Input id={id} maxLength={30} required value={language} onChange={(e) => setLanguage(e.target.value)} />
            )}
          </FormField>
          <FormField label="Duration (seconds, server-validated)">
            {({ id }) => (
              <Input
                id={id}
                type="number"
                min={3}
                max={420}
                required
                value={duration}
                onChange={(e) => setDuration(Number(e.target.value))}
              />
            )}
          </FormField>
          <FormField label="Animation style">
            {({ id }) => (
              <SelectNative
                id={id}
                value={styleId}
                onChange={(e) => setStyleId(e.target.value as CreateVideo["style_id"])}
              >
                {Object.entries(STYLE_LABELS).map(([idKey, info]) => (
                  <option key={idKey} value={idKey}>
                    {info.label}
                  </option>
                ))}
              </SelectNative>
            )}
          </FormField>
          <FormField label="Quality preset">
            {({ id }) => (
              <SelectNative id={id} value={preset} onChange={(e) => setPreset(e.target.value as Preset)}>
                <option value="fast">Fast (720p, 24fps)</option>
                <option value="balanced">Balanced (720p, 30fps)</option>
                <option value="studio">Studio (1080p, 30fps)</option>
              </SelectNative>
            )}
          </FormField>
          <FormField label="Workflow engine">
            {({ id }) => (
              <SelectNative
                id={id}
                value={workflowEngine}
                onChange={(e) => setWorkflowEngine(e.target.value as "langgraph_v1" | "legacy")}
              >
                <option value="langgraph_v1">LangGraph v1 (Multi-agent)</option>
                <option value="legacy">Legacy pipeline</option>
              </SelectNative>
            )}
          </FormField>
          <FormField label="Stage 1 research provider">
            {({ id }) => (
              <SelectNative id={id} value={stage1Provider} onChange={(e) => setStage1Provider(e.target.value)}>
                {RESEARCH_PROVIDERS.map(([pid, label]) => {
                  const status = providers.find((p) => p.provider_id === pid)?.status;
                  return (
                    <option key={pid} value={pid}>
                      {label}
                      {status && status.toLowerCase() !== "ready" ? ` (${words(status.toLowerCase())})` : ""}
                    </option>
                  );
                })}
              </SelectNative>
            )}
          </FormField>
          <FormField label="Stage 1 model override" optional>
            {({ id }) => (
              <Input
                id={id}
                maxLength={128}
                placeholder="Workspace default"
                value={stage1Model}
                onChange={(e) => setStage1Model(e.target.value)}
              />
            )}
          </FormField>
          <FormField label="Stage 2 coding provider">
            {({ id }) => (
              <SelectNative id={id} value={stage2Provider} onChange={(e) => setStage2Provider(e.target.value)}>
                {PRODUCTION_PROVIDERS.map(([pid, label]) => {
                  const status = providers.find((p) => p.provider_id === pid)?.status;
                  return (
                    <option key={pid} value={pid}>
                      {label}
                      {status && status.toLowerCase() !== "ready" ? ` (${words(status.toLowerCase())})` : ""}
                    </option>
                  );
                })}
              </SelectNative>
            )}
          </FormField>
          <FormField label="Stage 2 model override" optional>
            {({ id }) => (
              <Input
                id={id}
                maxLength={128}
                placeholder="Workspace default"
                value={stage2Model}
                onChange={(e) => setStage2Model(e.target.value)}
              />
            )}
          </FormField>
        </div>

        <FormField label="Creative direction / tone notes" optional>
          {({ id }) => (
            <Textarea
              id={id}
              rows={2}
              maxLength={2000}
              placeholder="Visual pacing, editorial tone, or recurring structure..."
              value={brief}
              onChange={(e) => setBrief(e.target.value)}
            />
          )}
        </FormField>

        <fieldset className="rounded-[8px] border border-[var(--color-border)] p-3">
          <legend className="px-1 text-[13px] font-medium text-[var(--color-text)]">Output platform formats</legend>
          <div className="mt-1 flex flex-wrap gap-4">
            {(
              [
                ["instagram_reels", "Instagram Reels (9:16)"],
                ["youtube_shorts", "YouTube Shorts (9:16)"],
                ["youtube_standard", "YouTube Standard (16:9)"],
              ] as const
            ).map(([k, lbl]) => (
              <label key={k} className="inline-flex items-center gap-2 text-[14px] cursor-pointer">
                <input
                  type="checkbox"
                  checked={selectedTargets.includes(k)}
                  onChange={(e) =>
                    setSelectedTargets((prev) =>
                      e.target.checked
                        ? [...prev, k]
                        : prev.length > 1
                          ? prev.filter((item) => item !== k)
                          : prev
                    )
                  }
                />
                <span>{lbl}</span>
              </label>
            ))}
          </div>
        </fieldset>

        {/* Multi-Account Scaling & Format Class */}
        <fieldset className="space-y-3 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3.5">
          <legend className="px-1 text-[13px] font-semibold text-[var(--color-text)]">
            Multi-account scaling &amp; release format
          </legend>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <FormField label="Format class" helper="Selects Shorts (9:16) or Long-Form (16:9) schedule & aspect ratio.">
              {({ id }) => (
                <SelectNative
                  id={id}
                  value={formatClass}
                  onChange={(e) => setFormatClass(e.target.value as "auto" | "shorts" | "long_form")}
                >
                  <option value="auto">Auto (derive from targets)</option>
                  <option value="shorts">Shorts (9:16)</option>
                  <option value="long_form">Long-Form (16:9)</option>
                </SelectNative>
              )}
            </FormField>
          </div>
          {accounts.length === 0 ? (
            <p className="text-[12px] text-[var(--color-text-muted)]">
              No social accounts connected yet. Connect YouTube or Instagram in{" "}
              <Link to="/connections/social" className="font-medium text-[var(--color-primary-ink)] underline">
                Social Accounts
              </Link>{" "}
              to assign targets.
            </p>
          ) : (
            <div className="space-y-2">
              <div className="text-[12px] font-medium text-[var(--color-text)]">
                Target accounts ({targetAccountIds.length} selected)
              </div>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {accounts.map((acc) => {
                  const checked = targetAccountIds.includes(acc.id);
                  return (
                    <div
                      key={acc.id}
                      className="flex items-center justify-between gap-2 rounded-[6px] border border-[var(--color-border)] bg-white px-2.5 py-2 text-[12px]"
                    >
                      <label className="flex min-w-0 cursor-pointer items-center gap-2">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) =>
                            setTargetAccountIds((prev) =>
                              e.target.checked
                                ? [...prev, acc.id]
                                : prev.filter((id) => id !== acc.id)
                            )
                          }
                        />
                        <span className="truncate font-medium text-[var(--color-text)]">
                          {acc.name} ({acc.platform})
                        </span>
                      </label>
                      {checked ? (
                        <input
                          type="number"
                          min={1}
                          max={50}
                          aria-label={`Daily cap for ${acc.name}`}
                          placeholder="Cap"
                          value={perAccountCaps[acc.id] ?? ""}
                          onChange={(e) =>
                            setPerAccountCaps((prev) => ({ ...prev, [acc.id]: e.target.value }))
                          }
                          className="h-7 w-16 rounded-[6px] border border-[var(--color-border)] px-1.5 text-[12px]"
                        />
                      ) : null}
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </fieldset>

        <div className="flex flex-col gap-2.5 sm:flex-row sm:flex-wrap sm:gap-6">
          <label className="inline-flex items-center gap-2 text-[14px] font-medium text-[var(--color-text)] cursor-pointer">
            <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
            <span>Enable recurring daily schedule</span>
          </label>
          <label className="inline-flex items-center gap-2 text-[14px] text-[var(--color-text)] cursor-pointer">
            <input type="checkbox" checked={reviewPlan} onChange={(e) => setReviewPlan(e.target.checked)} />
            <span>Pause for script &amp; creative plan review before visual coding</span>
          </label>
        </div>

        {validationError ? (
          <p role="alert" className="text-[13px] font-medium text-[var(--color-danger-ink)]">
            {validationError}
          </p>
        ) : null}
        {saveMutation.isError ? <ErrorState error={saveMutation.error} /> : null}

        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-[var(--color-border)] pt-4">
          <Button type="button" variant="outline" onClick={onDone}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" pending={saveMutation.isPending} pendingText="Saving rule...">
            <span>{rule ? "Save rule changes" : "Create Autopilot rule"}</span>
          </Button>
        </div>
      </form>
    </Surface>
  );
}

export function AutopilotPage() {
  const { identity, isLoading: sessionLoading } = useSession();
  const canProduce = hasCapability(identity, "produce");
  const queryClient = useQueryClient();

  const [editorState, setEditorState] = useState<Rule | "new" | null>(null);

  // One-time discovery preview state
  const [discRegion, setDiscRegion] = useState("US");
  const [discCategories, setDiscCategories] = useState("");
  const [discExclusions, setDiscExclusions] = useState("");
  const [discMaxAge, setDiscMaxAge] = useState(72);
  const [discMinSources, setDiscMinSources] = useState(2);
  const [discAudience, setDiscAudience] = useState("Curious general audience");
  const [discRuleId, setDiscRuleId] = useState("");
  const [pendingDiscoveryId, setPendingDiscoveryId] = useState<string | null>(null);
  const [discoveryResults, setDiscoveryResults] = useState<{
    operationId: string;
    label: string;
    fetchedAt: string | null;
    candidates: DiscoveryCandidate[];
  } | null>(null);
  const [lastTriggeredJob, setLastTriggeredJob] = useState<{ ruleName: string; jobId: string } | null>(null);

  const rulesQuery = useQuery({
    queryKey: queryKeys.autopilotRules(),
    queryFn: ({ signal }) => request<Rule[]>("/autopilot/rules", { signal }),
    enabled: canProduce,
    refetchInterval: canProduce ? 15_000 : false,
  });

  const readinessQuery = useQuery({
    queryKey: queryKeys.readiness(identity?.workspace_id),
    queryFn: () => getWorkflowReadiness(),
    enabled: canProduce,
  });

  const providersQuery = useQuery({
    queryKey: queryKeys.capabilities(),
    queryFn: ({ signal }) => request<Provider[]>("/providers", { signal }),
    enabled: canProduce,
  });

  const presetsQuery = useQuery({
    queryKey: ["avs", "production-presets"],
    queryFn: ({ signal }) => request<ProductionPreset[]>("/production-presets", { signal }),
    enabled: canProduce,
  });

  const accountsQuery = useQuery({
    queryKey: queryKeys.accounts(),
    queryFn: ({ signal }) => request<EnrichedPublishAccount[]>("/publish-accounts", { signal }),
    enabled: canProduce,
  });

  const discoverMutation = useMutation({
    onMutate: () => {
      setDiscoveryResults(null);
      cancelDiscovery.reset();
    },
    mutationFn: async (opts: { rule?: Rule }) => {
      const targetRule = opts.rule ?? (discRuleId ? rulesQuery.data?.find((r) => r.id === discRuleId) : undefined);
      const result = await discoverIdeas(targetRule ? { rule_id: targetRule.id } : {
        region: discRegion.trim().toUpperCase() || "IN",
        categories: parseCommaList(discCategories),
        exclusions: parseCommaList(discExclusions),
        max_age_hours: discMaxAge,
        min_sources: discMinSources,
        audience: discAudience.trim() || "General audience",
      }, setPendingDiscoveryId, pendingDiscoveryId);
      return {
        operationId: result.id,
        label: pendingDiscoveryId ? "Topic discovery results" : targetRule ? `Preview for ${targetRule.name}` : "One-time topic discovery",
        candidates: result.candidates,
        fetchedAt: result.generated_at,
      };
    },
    onSuccess: (res) => {
      setDiscoveryResults({
        operationId: res.operationId,
        label: res.label,
        fetchedAt: res.fetchedAt,
        candidates: res.candidates,
      });
    },
  });
  const cancelDiscovery = useMutation({
    mutationFn: cancelIdeaDiscovery,
  });

  const runRuleMutation = useMutation({
    mutationFn: async (rule: Rule) => {
      const idempotencyKey = createIdempotencyKey();
      try {
        return await request<{ job_id: string }>(
          `/autopilot/rules/${encodeURIComponent(rule.id)}/trigger`,
          { method: "POST", idempotencyKey }
        );
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) {
          return request<{ job_id: string }>("/autopilot/run", {
            method: "POST",
            idempotencyKey,
            body: { rule_id: rule.id },
          });
        }
        throw err;
      }
    },
    onSuccess: (res, rule) => {
      setLastTriggeredJob({ ruleName: rule.name, jobId: res.job_id });
      void queryClient.invalidateQueries({ queryKey: queryKeys.autopilotRules() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.videosRoot() });
      toast.success(`Autopilot queued video for "${rule.name}".`);
    },
  });

  const toggleRuleMutation = useMutation({
    mutationFn: async (rule: Rule) => {
      const path = `/autopilot/rules/${encodeURIComponent(rule.id)}`;
      if (rule.enabled) {
        try {
          return await request<Rule>(`${path}/pause`, { method: "POST" });
        } catch (err) {
          if (!(err instanceof ApiError && err.status === 404)) throw err;
        }
      }
      return request<Rule>(path, {
        method: "PATCH",
        body: toRulePayload(rule, { enabled: !rule.enabled }),
      });
    },
    onSuccess: (updated) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.autopilotRules() });
      toast.success(updated.enabled ? `Resumed "${updated.name}".` : `Paused "${updated.name}".`);
    },
  });

  if (sessionLoading) {
    return <LoadingState variant="detail" label="Loading Autopilot workspace" />;
  }

  if (!canProduce) {
    return (
      <div>
        <PageHeader
          title="Autopilot"
          subtitle="Run one-time topic discovery previews or automate recurring video schedules."
        />
        <EmptyState
          icon={<ShieldCheck className="h-5 w-5" aria-hidden="true" />}
          title="Creator permission required"
          description="Only creators (producers) and workspace administrators can inspect topic discovery or configure Autopilot rules."
          action={
            <Link to="/">
              <Button variant="outline">Back to home</Button>
            </Link>
          }
        />
      </div>
    );
  }

  const providers = providersQuery.data ?? [];
  const readiness = readinessQuery.data;
  const missingReadinessChecks = (readiness?.checks ?? []).filter(
    (c) => c.required && c.status !== "ready"
  );

  const getRuleProviderWarning = (rule: Rule): string | null => {
    if (providers.length === 0) return null;
    const s1 = rule.video?.stage1?.provider;
    const s2 = rule.video?.stage2?.provider;
    const issues: string[] = [];
    if (s1 && s1 !== "auto") {
      const match = providers.find((p) => p.provider_id === s1);
      if (!match || match.status.toLowerCase() !== "ready") {
        issues.push(`${match?.label ?? words(s1)} (${match ? words(match.status.toLowerCase()) : "not connected"})`);
      }
    }
    if (s2 && s2 !== "auto") {
      const match = providers.find((p) => p.provider_id === s2);
      if (!match || match.status.toLowerCase() !== "ready") {
        issues.push(`${match?.label ?? words(s2)} (${match ? words(match.status.toLowerCase()) : "not connected"})`);
      }
    }
    if (issues.length === 0 && readiness && !readiness.can_create_videos) {
      return readiness.blocking_issue || "Required AI provider connection is not ready.";
    }
    return issues.length > 0 ? `Missing or unverified AI provider connection: ${issues.join(", ")}` : null;
  };

  const rules = rulesQuery.data ?? [];

  return (
    <div className="space-y-8">
      <PageHeader
        title="Autopilot"
        subtitle="Preview evidence-backed topics once or configure recurring schedules that automatically route finished videos to human review."
        actions={
          !editorState ? (
            <Button variant="primary" onClick={() => setEditorState("new")}>
              <Plus className="h-4 w-4" aria-hidden="true" />
              <span>New recurring rule</span>
            </Button>
          ) : null
        }
      />

      {readiness && !readiness.can_create_videos ? (
        <Surface
          padded="md"
          className="border-[var(--color-border-warning)] bg-[var(--color-warning-soft)] text-[var(--color-warning-ink)]"
        >
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-start gap-2.5 text-[13px]">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <div>
                <p className="font-semibold">AI provider connection required for Autopilot execution</p>
                <p className="mt-0.5">
                  {readiness.blocking_issue || readiness.summary}{" "}
                  {missingReadinessChecks.length > 0
                    ? `(${missingReadinessChecks.map((c) => `${c.provider_label}: ${c.detail}`).join("; ")})`
                    : ""}
                </p>
              </div>
            </div>
            <Link to="/connections/ai" className="shrink-0">
              <Button variant="outline" size="sm" className="bg-white">
                Configure Connections
              </Button>
            </Link>
          </div>
        </Surface>
      ) : null}

      {lastTriggeredJob ? (
        <Surface padded="sm" className="border-[var(--color-border-success)] bg-[var(--color-success-soft)] text-[var(--color-success-ink)]">
          <div className="flex flex-wrap items-center justify-between gap-2 text-[13px]">
            <span className="flex items-center gap-2 font-medium">
              <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>
                Triggered <strong>{lastTriggeredJob.ruleName}</strong>. Production queued.
              </span>
            </span>
            <Link to={`/videos/${encodeURIComponent(lastTriggeredJob.jobId)}`}>
              <Button variant="outline" size="sm" className="bg-white">
                Open created video
              </Button>
            </Link>
          </div>
        </Surface>
      ) : null}

      {editorState ? (
        <RuleBuilderForm
          key={editorState === "new" ? "new" : editorState.id}
          rule={editorState === "new" ? undefined : editorState}
          presets={presetsQuery.data ?? []}
          providers={providers}
          accounts={accountsQuery.data ?? []}
          onDone={() => setEditorState(null)}
        />
      ) : null}

      {/* Section 1: One-time Topic Discovery Preview */}
      <section aria-label="One-time topic discovery preview" className="space-y-4">
        <SectionHeader
          title="One-time topic discovery preview"
          description="Inspect live corroborated topics with source citations and timestamps before creating a schedule or queuing any spend."
          action={<Badge intent="info">Read-only preview · $0.00</Badge>}
        />
        <Surface padded="md" className="space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <FormField label="Region (ISO-2)">
              {({ id }) => (
                <Input
                  id={id}
                  maxLength={2}
                  value={discRegion}
                  onChange={(e) => setDiscRegion(e.target.value.toUpperCase())}
                />
              )}
            </FormField>
            <FormField label="Topics / genres (comma-separated)" optional>
              {({ id }) => (
                <Input
                  id={id}
                  placeholder="science, astronomy, history"
                  value={discCategories}
                  onChange={(e) => setDiscCategories(e.target.value)}
                />
              )}
            </FormField>
            <FormField label="Excluded terms" optional>
              {({ id }) => (
                <Input
                  id={id}
                  placeholder="politics, sports"
                  value={discExclusions}
                  onChange={(e) => setDiscExclusions(e.target.value)}
                />
              )}
            </FormField>
            <FormField label="Audience">
              {({ id }) => (
                <Input
                  id={id}
                  maxLength={240}
                  value={discAudience}
                  onChange={(e) => setDiscAudience(e.target.value)}
                />
              )}
            </FormField>
            <FormField label="Max topic age (hours)">
              {({ id }) => (
                <Input
                  id={id}
                  type="number"
                  min={12}
                  max={720}
                  value={discMaxAge}
                  onChange={(e) => setDiscMaxAge(Math.max(12, Math.min(720, Number(e.target.value) || 72)))}
                />
              )}
            </FormField>
            <FormField label="Min corroborating sources">
              {({ id }) => (
                <Input
                  id={id}
                  type="number"
                  min={2}
                  max={4}
                  value={discMinSources}
                  onChange={(e) => setDiscMinSources(Math.max(2, Math.min(4, Number(e.target.value) || 2)))}
                />
              )}
            </FormField>
            {rules.length > 0 ? (
              <FormField label="Optional rule filter" optional>
                {({ id }) => (
                  <SelectNative id={id} value={discRuleId} onChange={(e) => setDiscRuleId(e.target.value)}>
                    <option value="">Custom criteria above</option>
                    {rules.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.name}
                      </option>
                    ))}
                  </SelectNative>
                )}
              </FormField>
            ) : null}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-[12px] text-[var(--color-text-muted)]">
              Discovery inspects live verified feeds and never invents trend scores or queues production automatically.
            </p>
            <Button
              type="button"
              variant="secondary"
              pending={discoverMutation.isPending}
              disabled={identity?.no_spend}
              pendingText="Discovering topics..."
              onClick={() => discoverMutation.mutate({})}
            >
              <Search className="h-4 w-4" aria-hidden="true" />
              <span>{pendingDiscoveryId ? "Check discovery results" : "Discover topics now"}</span>
            </Button>
          </div>

          {pendingDiscoveryId ? (
            <Button variant="outline" pending={cancelDiscovery.isPending}
              onClick={() => cancelDiscovery.mutate(pendingDiscoveryId)}>Cancel discovery</Button>
          ) : null}
          {cancelDiscovery.error && pendingDiscoveryId ? <ErrorState error={cancelDiscovery.error} /> : null}
          {discoverMutation.error instanceof ApiError && discoverMutation.error.code === "DISCOVERY_CANCELLED"
            ? <p role="status">Discovery cancelled.</p>
            : discoverMutation.isError ? <ErrorState error={discoverMutation.error} /> : null}

          {discoveryResults ? (
            <div className="space-y-3 border-t border-[var(--color-border)] pt-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-[15px] font-semibold text-[var(--color-text)]">
                  {discoveryResults.label} ({discoveryResults.candidates.length})
                </h3>
                <span className="text-[12px] text-[var(--color-text-muted)]">
                  Fetched {formatDateTime(discoveryResults.fetchedAt)}
                </span>
              </div>
              {discoveryResults.candidates.length === 0 ? (
                <EmptyState
                  compact
                  icon={<Compass className="h-5 w-5" aria-hidden="true" />}
                  title="No eligible topics matched those filters"
                  description="Try widening categories, increasing max topic age, or lowering minimum corroborating sources."
                />
              ) : (
                <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
                  {discoveryResults.candidates.map((cand, index) => (
                    <CandidateCard key={`${cand.topic ?? cand.title ?? "cand"}-${index}`} candidate={cand}
                      operationId={discoveryResults.operationId} />
                  ))}
                </div>
              )}
            </div>
          ) : null}
        </Surface>
      </section>

      {/* Section 2: Recurring Autopilot Schedules */}
      <section aria-label="Recurring Autopilot schedules" className="space-y-4">
        <SectionHeader
          title="Recurring Autopilot schedules"
          description="Daily intent-driven rules that discover novel evidence-backed topics and route creations through human review."
          action={<Badge intent="brand">{rules.filter((r) => r.enabled).length} active</Badge>}
        />

        {runRuleMutation.isError ? <ErrorState error={runRuleMutation.error} /> : null}
        {toggleRuleMutation.isError ? <ErrorState error={toggleRuleMutation.error} /> : null}

        {rulesQuery.isPending ? (
          <LoadingState variant="cards" count={3} label="Loading Autopilot schedules" />
        ) : rulesQuery.isError ? (
          <ErrorState error={rulesQuery.error} onRetry={() => void rulesQuery.refetch()} />
        ) : rules.length === 0 ? (
          <EmptyState
            icon={<Sparkles className="h-5 w-5" aria-hidden="true" />}
            title="No recurring Autopilot schedules"
            description="Create a rule to automate daily topic discovery within strict per-day and per-video budget caps."
            action={
              <Button variant="primary" onClick={() => setEditorState("new")}>
                <Plus className="h-4 w-4" aria-hidden="true" />
                <span>Create first Autopilot rule</span>
              </Button>
            }
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
            {rules.map((rule) => {
              const providerWarning = getRuleProviderWarning(rule);
              const plainSummary = describeRulePlainEnglish({
                localTime: rule.local_time,
                timezone: rule.timezone,
                categories: rule.categories ?? [],
                genre: rule.video?.genre ?? "educational",
                region: rule.region,
                maxDailyJobs: rule.max_daily_jobs,
                maxDailySpend: rule.max_daily_spend,
                maxCostPerVideo: rule.video?.generation?.max_cost ?? rule.max_daily_spend,
                reviewPlan: Boolean(rule.video?.generation?.review_creative_plan),
              });
              return (
                <Surface key={rule.id} padded="md" className="flex flex-col justify-between gap-4">
                  <div className="space-y-3">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0">
                        <h3 className="text-[16px] font-semibold text-[var(--color-text)]">{rule.name}</h3>
                        <p className="mt-0.5 flex items-center gap-1.5 text-[12px] text-[var(--color-text-muted)]">
                          <CalendarClock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                          <span>
                            {rule.local_time} {rule.timezone} · Region {rule.region}
                          </span>
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge intent={rule.enabled ? "success" : "attention"}>
                          {rule.enabled ? "Active schedule" : "Paused"}
                        </Badge>
                        {rule.format_class && rule.format_class !== "auto" ? (
                          <Badge intent="info">
                            {rule.format_class === "shorts" ? "Shorts (9:16)" : "Long-Form (16:9)"}
                          </Badge>
                        ) : null}
                        {(rule.target_account_ids?.length ?? 0) > 0 ? (
                          <Badge intent="brand">
                            {rule.target_account_ids!.length} target account(s)
                          </Badge>
                        ) : null}
                        {providerWarning ? <Badge intent="danger">Provider setup needed</Badge> : null}
                      </div>
                    </div>

                    <p className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-2.5 text-[13px] text-[var(--color-text)]">
                      {plainSummary}
                    </p>

                    {providerWarning ? (
                      <div className="flex items-start justify-between gap-2 rounded-[8px] border border-[var(--color-border-danger)] bg-[var(--color-danger-soft)] p-2.5 text-[12px] text-[var(--color-danger-ink)]">
                        <div className="flex items-start gap-2">
                          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                          <span>{providerWarning}</span>
                        </div>
                        <Link to="/connections/ai" className="shrink-0 font-semibold underline">
                          Connections
                        </Link>
                      </div>
                    ) : null}

                    <dl className="grid grid-cols-1 gap-2 text-[12px] sm:grid-cols-2">
                      <div>
                        <dt className="text-[var(--color-text-muted)]">Next scheduled run</dt>
                        <dd className="font-medium text-[var(--color-text)]">
                          {rule.enabled ? formatDateTime(rule.next_run_at) : "Paused (no scheduled runs)"}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-[var(--color-text-muted)]">Last execution</dt>
                        <dd className="font-medium text-[var(--color-text)]">
                          {rule.last_run_at ? formatDateTime(rule.last_run_at) : "Never run"}
                        </dd>
                      </div>
                    </dl>

                    {rule.last_result ? (
                      <div className="flex flex-wrap items-center justify-between gap-2 rounded-[8px] border border-[var(--color-border)] px-3 py-2 text-[12px]">
                        <div className="flex flex-wrap items-center gap-2">
                          {rule.last_result.status ? <StatusBadge status={rule.last_result.status} short /> : null}
                          {rule.last_result.reason ? (
                            <span className="text-[var(--color-text-muted)]">{rule.last_result.reason}</span>
                          ) : null}
                        </div>
                        {rule.last_result.job_id ? (
                          <Link
                            to={`/videos/${encodeURIComponent(rule.last_result.job_id)}`}
                            className="font-semibold text-[var(--color-primary-ink)] hover:underline"
                          >
                            Open created video
                          </Link>
                        ) : null}
                      </div>
                    ) : null}
                  </div>

                  <div className="flex flex-wrap items-center gap-2 border-t border-[var(--color-border)] pt-3">
                    <Button
                      variant="primary"
                      size="sm"
                      disabled={identity?.no_spend || runRuleMutation.isPending}
                      pending={runRuleMutation.isPending && runRuleMutation.variables?.id === rule.id}
                      pendingText="Starting..."
                      onClick={() => runRuleMutation.mutate(rule)}
                    >
                      <Play className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Run now</span>
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={identity?.no_spend || discoverMutation.isPending || pendingDiscoveryId !== null}
                      onClick={() => discoverMutation.mutate({ rule })}
                    >
                      <Search className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Preview topics</span>
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={toggleRuleMutation.isPending}
                      onClick={() => toggleRuleMutation.mutate(rule)}
                    >
                      {rule.enabled ? (
                        <>
                          <Pause className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Pause</span>
                        </>
                      ) : (
                        <>
                          <Play className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Resume</span>
                        </>
                      )}
                    </Button>
                    <Button variant="outline" size="sm" onClick={() => setEditorState(rule)}>
                      <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Edit</span>
                    </Button>
                  </div>
                </Surface>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
