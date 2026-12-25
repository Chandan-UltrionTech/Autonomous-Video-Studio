import { useMemo, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  createColumnHelper,
  flexRender,
  getCoreRowModel,
  getFilteredRowModel,
  getSortedRowModel,
  useReactTable,
  type SortingState,
} from "@tanstack/react-table";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip as RechartsTooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  AlertTriangle,
  ArrowDownUp,
  BarChart3,
  Calculator,
  Coins,
  Download,
  Lock,
  ShieldCheck,
  Table as TableIcon,
} from "lucide-react";
import { useSession } from "../../app/providers";
import { Badge } from "../../design-system/components/Badge";
import { Button } from "../../design-system/components/Button";
import { Input, SelectNative } from "../../design-system/components/Input";
import { Surface } from "../../design-system/components/Surface";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../../design-system/components/Tabs";
import { EmptyState } from "../../design-system/patterns/EmptyState";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { FormField } from "../../design-system/patterns/FormField";
import { LoadingState } from "../../design-system/patterns/LoadingState";
import { PageHeader } from "../../design-system/patterns/PageHeader";
import { SectionHeader } from "../../design-system/patterns/SectionHeader";
import { StatCard } from "../../design-system/patterns/StatCard";
import {
  request,
  type UsageForecastResponse,
  type UsageRecord,
  type UsageResponse,
  type UsageScenarioResponse,
} from "../../lib/api-client";
import { hasCapability } from "../../lib/permissions";
import { queryKeys } from "../../lib/query-keys";
import { formatDateTime, formatUsd, localTimezoneLabel } from "../../lib/time";

type WorkspaceSettingsShape = {
  paused?: boolean;
  max_concurrent_jobs?: number;
  max_daily_spend?: number;
  session_budget_warning_percent?: number;
  dual_approval?: boolean;
};

type UsageLedgerRow = UsageRecord & {
  project_id?: string | null;
  project_name?: string | null;
  job_status?: string;
  topic?: string | null;
};

type UsageTab = "overview" | "forecasts" | "records";
type ChartDimension = "provider" | "stage" | "daily";
type TargetKey = "instagram_reels" | "youtube_shorts" | "youtube_standard";

const ALLOWED_USAGE_PARAMS = [
  "project_id",
  "job_id",
  "provider",
  "model",
  "stage",
  "attempt_ref",
  "outcome",
  "job_status",
  "basis",
  "from_date",
  "before_date",
  "q",
  "group_by",
  "sort",
  "offset",
  "limit",
] as const;

const DEFAULT_LIMIT = 50;

const PROVIDER_DISPLAY_NAMES: Record<string, string> = {
  openai: "OpenAI",
  openai_agents: "OpenAI Agents",
  openai_speech: "OpenAI Speech",
  anthropic: "Anthropic Claude",
  claude_managed: "Claude Managed",
  gemini: "Google Gemini",
  elevenlabs: "ElevenLabs",
  google_tts: "Google Cloud TTS",
  edge_tts: "Edge Neural TTS",
  local_system: "Local Renderer",
};

function words(value: string | null | undefined): string {
  if (!value) return "Not reported";
  if (PROVIDER_DISPLAY_NAMES[value]) return PROVIDER_DISPLAY_NAMES[value];
  return value.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
}

function buildUsageParams(searchParams: URLSearchParams): URLSearchParams {
  const out = new URLSearchParams();
  for (const key of ALLOWED_USAGE_PARAMS) {
    const val = searchParams.get(key);
    if (val && val.trim()) {
      out.set(key, val.trim());
    }
  }
  if (!out.has("limit")) {
    out.set("limit", String(DEFAULT_LIMIT));
  }
  return out;
}

function basisBadgeProps(basis: string | undefined, amount: number | null | undefined): {
  label: string;
  intent: "success" | "info" | "attention" | "neutral";
} {
  if (amount == null || !Number.isFinite(amount) || basis === "unavailable" || !basis) {
    return { label: "Unpriced", intent: "attention" };
  }
  switch (basis) {
    case "provider_reported":
    case "settled_actual":
    case "settled":
    case "invoice_reconciled":
      return { label: "Provider reported", intent: "success" };
    case "observed":
      return { label: "Observed", intent: "info" };
    case "estimated":
    case "observed_estimate":
    case "forecast":
      return { label: "Estimated", intent: "attention" };
    default:
      return { label: words(basis), intent: "neutral" };
  }
}

function formatMetricsNote(metrics: Record<string, unknown> | undefined): string {
  if (!metrics) return "—";
  if (typeof metrics.audio_seconds === "number") {
    return `${metrics.audio_seconds}s audio (${typeof metrics.characters === "number" ? metrics.characters : 0} chars)`;
  }
  if (typeof metrics.elapsed_seconds === "number") {
    return `${metrics.elapsed_seconds}s elapsed`;
  }
  if (typeof metrics.seconds === "number") {
    return `${metrics.seconds}s`;
  }
  return "—";
}

function sanitizeCsvCell(value: unknown): string {
  if (value == null) return "";
  const raw = String(value);
  const formulaSafe = /^[=+\-@\t\r]/.test(raw.trimStart()) ? `'${raw}` : raw;
  if (/[",\n\r]/.test(formulaSafe)) {
    return `"${formulaSafe.replace(/"/g, '""')}"`;
  }
  return formulaSafe;
}

function downloadSafeUsageCsv(records: UsageLedgerRow[]) {
  const headers = [
    "id",
    "created_at",
    "provider",
    "model",
    "job_id",
    "topic",
    "project_id",
    "project_name",
    "stage",
    "outcome",
    "charge_basis",
    "amount_usd",
    "currency",
  ];
  const lines = [headers.join(",")];
  for (const row of records) {
    const basis = basisBadgeProps(row.basis, row.amount).label;
    lines.push(
      [
        row.id ?? "",
        row.created_at ?? "",
        row.provider ?? "",
        row.model ?? "",
        row.job_id ?? "",
        row.topic ?? "",
        row.project_id ?? "",
        row.project_name ?? "",
        row.stage ?? "",
        typeof row.metrics?.outcome === "string" ? row.metrics.outcome : "",
        basis,
        row.amount != null && Number.isFinite(row.amount) ? row.amount : "Unpriced",
        "USD",
      ]
        .map(sanitizeCsvCell)
        .join(",")
    );
  }
  const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = "avs-usage-ledger.csv";
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  URL.revokeObjectURL(url);
}

interface ChartTooltipPayloadItem {
  name?: string;
  value?: number;
  dataKey?: string;
  color?: string;
}

function SpendChartTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean;
  payload?: ReadonlyArray<ChartTooltipPayloadItem>;
  label?: string | number;
}) {
  if (!active || !payload || payload.length === 0) return null;
  return (
    <div className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface)] p-3 text-[12px] shadow-[var(--shadow-md)]">
      <p className="font-semibold text-[var(--color-text)]">{String(label ?? "")}</p>
      <div className="mt-1.5 space-y-1">
        {payload.map((entry, idx) => (
          <div key={`${entry.dataKey ?? idx}`} className="flex items-center justify-between gap-4">
            <span className="text-[var(--color-text-muted)]">{entry.name ?? entry.dataKey}:</span>
            <span className="tabular-nums font-semibold text-[var(--color-text)]">
              {typeof entry.value === "number" ? `${formatUsd(entry.value)} USD` : "Unpriced"}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

const columnHelper = createColumnHelper<UsageLedgerRow>();

export function UsagePage() {
  const { identity, isLoading: sessionLoading } = useSession();
  const isAdmin = hasCapability(identity, "admin");
  const [searchParams, setSearchParams] = useSearchParams();

  const tabParam = searchParams.get("tab");
  const activeTab: UsageTab =
    tabParam === "forecasts" || tabParam === "records" ? tabParam : "overview";

  const detectedTz = useMemo(() => localTimezoneLabel(), []);
  const tz = searchParams.get("tz") || detectedTz || "UTC";
  const tzOptions = useMemo(
    () => Array.from(new Set(["UTC", detectedTz, "America/New_York", "Europe/London", "Asia/Kolkata"])),
    [detectedTz]
  );

  const apiUsageParams = useMemo(() => buildUsageParams(searchParams), [searchParams]);
  const apiUsageQuery = apiUsageParams.toString();
  const projectId = apiUsageParams.get("project_id");

  const [chartDimension, setChartDimension] = useState<ChartDimension>("provider");
  const [showChartAsTable, setShowChartAsTable] = useState(false);
  const [tableQuickFilter, setTableQuickFilter] = useState("");
  const [sorting, setSorting] = useState<SortingState>([]);
  const [dateError, setDateError] = useState<string | null>(null);

  // Scenario simulator state (preserving all parameters cleanly)
  const [simVideosPerDay, setSimVideosPerDay] = useState(2);
  const [simDuration, setSimDuration] = useState(45);
  const longPolicy = useQuery({
    queryKey: ["production-profiles", "long-form", "simDuration"],
    queryFn: () => request<import("../../api").ProductionCapabilitiesResponse>("/production-profiles"),
    enabled: simDuration > 180,
    staleTime: 0,
  }).data?.profiles.find(p => p.kind === "long");
  const [simPlatforms, setSimPlatforms] = useState<TargetKey[]>(["instagram_reels", "youtube_shorts"]);
  const [simStage1Model, setSimStage1Model] = useState("gpt-5.4-mini");
  const [simStage2Model, setSimStage2Model] = useState("gpt-6-sol");
  const [simRetryRate, setSimRetryRate] = useState(0.15);

  const usageQuery = useQuery({
    queryKey: queryKeys.usage(Object.fromEntries(apiUsageParams.entries())),
    queryFn: ({ signal }) => request<UsageResponse>(`/usage${apiUsageQuery ? `?${apiUsageQuery}` : ""}`, { signal }),
    enabled: isAdmin,
    refetchInterval: isAdmin ? 15_000 : false,
  });

  const forecastQuery = useQuery({
    queryKey: queryKeys.usageForecast({ tz, project_id: projectId ?? undefined }),
    queryFn: ({ signal }) =>
      request<UsageForecastResponse>(
        `/usage/forecast?tz=${encodeURIComponent(tz)}${projectId ? `&project_id=${encodeURIComponent(projectId)}` : ""}`,
        { signal }
      ),
    enabled: isAdmin,
    refetchInterval: isAdmin ? 15_000 : false,
  });

  const settingsQuery = useQuery({
    queryKey: queryKeys.settings(),
    queryFn: ({ signal }) => request<WorkspaceSettingsShape>("/settings", { signal }),
    enabled: isAdmin,
  });

  const scenarioMutation = useMutation({
    mutationFn: () => {
      const targetDefs = simPlatforms.map((p) =>
        p === "instagram_reels"
          ? { platform: "instagram", surface: "reels", export_only: true }
          : p === "youtube_shorts"
            ? { platform: "youtube", surface: "shorts", export_only: true }
            : { platform: "youtube", surface: "standard", export_only: true }
      );
      if (simDuration > 180 && (!longPolicy || simDuration < longPolicy.duration_min_seconds ||
          simDuration > longPolicy.duration_max_seconds || targetDefs.some(t => t.surface !== "standard"))) {
        throw new Error("For long estimates use a supported duration and only YouTube standard.");
      }
      const stage1Provider = simStage1Model.startsWith("claude")
        ? "anthropic"
        : simStage1Model.startsWith("gemini")
          ? "gemini"
          : "openai";
      const stage2Provider = simStage2Model.startsWith("claude")
        ? "claude_managed"
        : simStage2Model === "gpt-5.4-mini"
          ? "self_managed_openai"
          : "openai_agents";
      return request<UsageScenarioResponse>("/usage/scenarios", {
        method: "POST",
        body: {
          videos_per_day: simVideosPerDay,
          duration_seconds: simDuration,
          ...(simDuration > 180 ? {production_profile: {version:"1.0.0",kind:"long"}, aspect_ratio:"16:9"} : {}),
          targets: targetDefs,
          stage1_provider: stage1Provider,
          stage1_model: simStage1Model,
          stage2_provider: stage2Provider,
          stage2_model: simStage2Model,
          retry_rate: simRetryRate,
        },
      });
    },
  });

  const usageData = usageQuery.data;
  const forecast = forecastQuery.data;
  const records = (usageData?.records ?? []) as UsageLedgerRow[];
  const byBasis = usageData?.summary?.by_basis;
  const settlement = usageData?.settlement;

  const reportedUsd = byBasis?.provider_reported?.amount ?? settlement?.provider_reported_usd ?? 0;
  const observedUsd = byBasis?.observed?.amount ?? settlement?.observed_usd ?? 0;
  const hasActualTotals = Boolean(
    byBasis?.provider_reported || byBasis?.observed || settlement || records.length > 0
  );
  const actualSpendUsd = hasActualTotals ? reportedUsd + observedUsd : null;

  const reservedBudgetUsd =
    forecast?.kpis?.committed_active_reservations_usd ?? usageData?.reservation?.open_or_recoverable_usd ?? 0;

  const estimatedRecordsUsd = byBasis?.estimated?.amount ?? settlement?.estimated_usd ?? 0;
  const pendingOperationsEstUsd = settlement?.pending_estimated_usd ?? 0;
  const estimatedUnbilledUsd = estimatedRecordsUsd + pendingOperationsEstUsd;

  const unpricedEventsCount =
    byBasis?.unavailable?.records ??
    forecast?.kpis?.unpriced_records_count ??
    settlement?.unpriced_records ??
    0;

  // Chart datasets
  const providerChartData = useMemo(() => {
    if (forecast?.by_provider?.length) {
      return forecast.by_provider.map((item) => ({
        name: words(item.provider),
        rawKey: item.provider,
        amount_usd: item.amount_usd,
      }));
    }
    if (usageData?.summary?.group_by === "provider") {
      return usageData.summary.groups.map((g) => ({
        name: g.key ? words(g.key) : "Unassigned",
        rawKey: g.key ?? "unassigned",
        amount_usd:
          (g.by_basis.provider_reported?.amount ?? 0) +
          (g.by_basis.observed?.amount ?? 0) +
          (g.by_basis.estimated?.amount ?? 0),
      }));
    }
    return [];
  }, [forecast?.by_provider, usageData?.summary]);

  const stageChartData = useMemo(() => {
    if (forecast?.by_stage?.length) {
      return forecast.by_stage.map((item) => ({
        name: words(item.stage),
        rawKey: item.stage,
        amount_usd: item.amount_usd,
      }));
    }
    if (usageData?.summary?.group_by === "stage") {
      return usageData.summary.groups.map((g) => ({
        name: g.key ? words(g.key) : "Unassigned",
        rawKey: g.key ?? "unassigned",
        amount_usd:
          (g.by_basis.provider_reported?.amount ?? 0) +
          (g.by_basis.observed?.amount ?? 0) +
          (g.by_basis.estimated?.amount ?? 0),
      }));
    }
    return [];
  }, [forecast?.by_stage, usageData?.summary]);

  const dailySeriesData = useMemo(() => {
    return (forecast?.daily_series ?? []).slice(-14).map((d) => ({
      name: d.date,
      actual_usd: d.actual_usd,
      estimated_usd: d.estimated_usd,
      total_usd: d.total_usd,
    }));
  }, [forecast?.daily_series]);

  // Top-cost videos derived strictly from fetched records
  const topCostVideos = useMemo(() => {
    const byJob = new Map<
      string,
      {
        jobId: string;
        topic: string;
        projectId: string | null;
        projectName: string | null;
        jobStatus: string | null;
        knownUsd: number;
        unpricedCount: number;
        eventsCount: number;
      }
    >();
    for (const r of records) {
      if (!r.job_id) continue;
      const cur = byJob.get(r.job_id) ?? {
        jobId: r.job_id,
        topic: r.topic || `Video ${r.job_id.slice(0, 8)}`,
        projectId: r.project_id ?? null,
        projectName: r.project_name ?? null,
        jobStatus: r.job_status ?? null,
        knownUsd: 0,
        unpricedCount: 0,
        eventsCount: 0,
      };
      cur.eventsCount += 1;
      if (typeof r.amount === "number" && Number.isFinite(r.amount) && r.basis !== "unavailable") {
        cur.knownUsd += r.amount;
      } else {
        cur.unpricedCount += 1;
      }
      byJob.set(r.job_id, cur);
    }
    return Array.from(byJob.values())
      .sort((a, b) => b.knownUsd - a.knownUsd || b.unpricedCount - a.unpricedCount)
      .slice(0, 6);
  }, [records]);

  const columns = useMemo(
    () => [
      columnHelper.accessor((row) => row.created_at ?? "", {
        id: "created_at",
        header: "Date",
        cell: (info) => (
          <span className="whitespace-nowrap text-[13px] text-[var(--color-text)]" title={info.getValue() || undefined}>
            {formatDateTime(info.getValue())}
          </span>
        ),
      }),
      columnHelper.accessor((row) => row.provider ?? "", {
        id: "provider",
        header: "Provider",
        cell: (info) => {
          const row = info.row.original;
          return (
            <div>
              <div className="font-medium text-[var(--color-text)]">
                {row.provider ? words(row.provider) : "Unknown"}
              </div>
              {row.model ? <div className="text-[12px] text-[var(--color-text-muted)]">{row.model}</div> : null}
            </div>
          );
        },
      }),
      columnHelper.accessor((row) => row.topic ?? row.job_id ?? "", {
        id: "job",
        header: "Video / project",
        cell: (info) => {
          const row = info.row.original;
          return (
            <div className="space-y-0.5">
              {row.job_id ? (
                <Link
                  to={`/videos/${encodeURIComponent(row.job_id)}`}
                  className="block font-medium text-[var(--color-primary-ink)] hover:underline"
                >
                  {row.topic || `Video ${row.job_id.slice(0, 8)}`}
                </Link>
              ) : (
                <span className="text-[var(--color-text-muted)]">Workspace event</span>
              )}
              {row.project_id ? (
                <Link
                  to={`/usage?project_id=${encodeURIComponent(row.project_id)}`}
                  className="block text-[12px] text-[var(--color-text-muted)] hover:text-[var(--color-primary)]"
                >
                  {row.project_name || "Project usage"}
                </Link>
              ) : null}
            </div>
          );
        },
      }),
      columnHelper.accessor((row) => row.stage ?? "", {
        id: "stage",
        header: "Stage",
        cell: (info) => {
          const row = info.row.original;
          return (
            <div>
              <div className="text-[var(--color-text)]">{row.stage ? words(row.stage) : "Unavailable"}</div>
              <div className="text-[12px] text-[var(--color-text-muted)]">
                {typeof row.metrics?.outcome === "string" ? `${words(row.metrics.outcome)} · ` : ""}
                {formatMetricsNote(row.metrics)}
              </div>
            </div>
          );
        },
      }),
      columnHelper.accessor((row) => basisBadgeProps(row.basis, row.amount).label, {
        id: "basis",
        header: "Charge basis",
        cell: (info) => {
          const row = info.row.original;
          const badge = basisBadgeProps(row.basis, row.amount);
          return <Badge intent={badge.intent}>{badge.label}</Badge>;
        },
      }),
      columnHelper.accessor((row) => row.amount ?? -1, {
        id: "amount",
        header: "Amount (USD)",
        cell: (info) => {
          const row = info.row.original;
          const isUnpriced = row.amount == null || !Number.isFinite(row.amount) || row.basis === "unavailable";
          return (
            <span className="tabular-nums font-semibold text-[var(--color-text)]">
              {isUnpriced ? "Unpriced" : formatUsd(row.amount)}
            </span>
          );
        },
      }),
    ],
    []
  );

  const table = useReactTable({
    data: records,
    columns,
    state: {
      globalFilter: tableQuickFilter,
      sorting,
    },
    onGlobalFilterChange: setTableQuickFilter,
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
    getSortedRowModel: getSortedRowModel(),
  });

  if (sessionLoading) {
    return <LoadingState variant="detail" label="Checking workspace permissions" />;
  }

  if (!isAdmin) {
    return (
      <div>
        <PageHeader
          title="Usage & costs"
          subtitle="Monitor verified spend, active budget holds, cost forecasts, and itemized records."
        />
        <EmptyState
          icon={<ShieldCheck className="h-5 w-5" aria-hidden="true" />}
          title="Administrator permission required (403)"
          description="Usage ledgers, workspace daily spend caps, and forecast controls are restricted to workspace administrators. Ask an admin to review billing details or update your role."
          action={
            <Link to="/">
              <Button variant="outline">Back to home</Button>
            </Link>
          }
        />
      </div>
    );
  }

  const updateTab = (nextTab: string) => {
    const next = new URLSearchParams(searchParams);
    next.set("tab", nextTab);
    setSearchParams(next, { replace: true });
  };

  const updateTz = (nextTz: string) => {
    const next = new URLSearchParams(searchParams);
    next.set("tz", nextTz);
    setSearchParams(next, { replace: true });
  };

  const applyFilterForm = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const formData = new FormData(event.currentTarget);
    const fromDate = String(formData.get("from_date") ?? "").trim();
    const beforeDate = String(formData.get("before_date") ?? "").trim();
    if (fromDate && beforeDate && fromDate >= beforeDate) {
      setDateError("End date (before) must be after start date (from).");
      return;
    }
    setDateError(null);
    const next = new URLSearchParams();
    if (projectId) next.set("project_id", projectId);
    if (searchParams.get("tz")) next.set("tz", searchParams.get("tz")!);
    next.set("tab", activeTab);
    for (const key of ALLOWED_USAGE_PARAMS) {
      if (key === "project_id" || key === "offset") continue;
      const val = formData.get(key);
      if (typeof val === "string" && val.trim()) {
        next.set(key, val.trim());
      }
    }
    setSearchParams(next);
  };

  const resetFilters = () => {
    setDateError(null);
    const next = new URLSearchParams();
    if (projectId) next.set("project_id", projectId);
    if (searchParams.get("tz")) next.set("tz", searchParams.get("tz")!);
    next.set("tab", activeTab);
    setSearchParams(next);
  };

  const goToOffset = (offset: number) => {
    const next = new URLSearchParams(searchParams);
    next.set("offset", String(Math.max(0, offset)));
    setSearchParams(next);
  };

  const dailyCapUsd =
    settingsQuery.data?.max_daily_spend ?? forecast?.kpis?.daily_cap_usd ?? null;
  const spentTodayUsd = forecast?.kpis?.spent_today_usd ?? 0;
  const remainingHeadroomUsd =
    dailyCapUsd != null ? Math.max(0, dailyCapUsd - (spentTodayUsd + reservedBudgetUsd)) : null;
  const capUtilizationPct =
    dailyCapUsd && dailyCapUsd > 0
      ? Math.min(100, Math.round(((spentTodayUsd + reservedBudgetUsd) / dailyCapUsd) * 100))
      : 0;

  const activeBreakdownData = chartDimension === "stage" ? stageChartData : providerChartData;
  const pageMeta = usageData?.page;
  const serverCsvParams = new URLSearchParams(apiUsageParams);
  serverCsvParams.set("format", "csv");

  return (
    <div className="space-y-6">
      <PageHeader
        title={projectId ? "Project usage & costs" : "Usage & costs"}
        subtitle="Track provider-reported charges, active budget reservations, estimated unbilled work, and forward spending forecasts."
        meta={
          <>
            <Badge intent="neutral">Currency: {forecast?.currency ?? usageData?.currency ?? "USD"}</Badge>
            <Badge intent="neutral">
              Forecast timezone: {forecast?.timezone ?? tz} · Daily cap reset: {forecast?.budget_timezone ?? "UTC"}
            </Badge>
            {projectId ? (
              <Link
                to={`/projects/${encodeURIComponent(projectId)}`}
                className="font-medium text-[var(--color-primary-ink)] hover:underline"
              >
                Open filtered project
              </Link>
            ) : null}
          </>
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <label htmlFor="usage-tz-select" className="text-[13px] font-medium text-[var(--color-text-muted)]">
              Timezone
            </label>
            <SelectNative
              id="usage-tz-select"
              aria-label="Forecast timezone"
              value={tz}
              onChange={(e) => updateTz(e.target.value)}
              className="w-auto min-w-[160px]"
            >
              {tzOptions.map((zone) => (
                <option key={zone} value={zone}>
                  {zone}
                </option>
              ))}
            </SelectNative>
          </div>
        }
      />

      {usageQuery.isError ? (
        <ErrorState
          error={usageQuery.error}
          onRetry={() => void usageQuery.refetch()}
          retrying={usageQuery.isFetching}
        />
      ) : null}
      {forecastQuery.isError ? (
        <ErrorState
          error={forecastQuery.error}
          onRetry={() => void forecastQuery.refetch()}
          retrying={forecastQuery.isFetching}
        />
      ) : null}

      {forecast?.alerts?.length ? (
        <div className="space-y-2" role="region" aria-label="Spending alerts">
          {forecast.alerts.map((alert) => (
            <Surface
              key={alert.code}
              padded="sm"
              className={
                alert.level === "warning"
                  ? "border-[var(--color-border-warning)] bg-[var(--color-warning-soft)] text-[var(--color-warning-ink)]"
                  : "border-[var(--color-border-info)] bg-[var(--color-info-soft)] text-[var(--color-info-ink)]"
              }
            >
              <div className="flex items-start gap-2.5 text-[13px]">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <div>
                  <span className="font-semibold">{alert.code.replace(/_/g, " ")}:</span> {alert.message}
                </div>
              </div>
            </Surface>
          ))}
        </div>
      ) : null}

      <Tabs value={activeTab} onValueChange={updateTab}>
        <TabsList aria-label="Usage and cost sections">
          <TabsTrigger value="overview">Overview</TabsTrigger>
          <TabsTrigger value="forecasts">Budget &amp; forecasts</TabsTrigger>
          <TabsTrigger value="records">Records</TabsTrigger>
        </TabsList>

        <TabsContent value="overview" className="space-y-6">
          {usageQuery.isPending && forecastQuery.isPending ? (
            <LoadingState variant="detail" label="Loading usage summary" />
          ) : (
            <>
              <section aria-label="Cost summary">
                <SectionHeader
                  title="Accounting summary (USD)"
                  description={`Actual spend, active budget holds, and unbilled estimates are kept strictly separate. Dates filter in UTC; daily forecast buckets use ${forecast?.timezone ?? tz}.`}
                />
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
                  <StatCard
                    label="Actual spend (USD)"
                    value={actualSpendUsd !== null ? formatUsd(actualSpendUsd) : "Unavailable"}
                    intent="success"
                    icon={<Coins className="h-4 w-4" aria-hidden="true" />}
                    detail={`Provider-reported: ${formatUsd(reportedUsd)} · Observed: ${formatUsd(observedUsd)}`}
                  />
                  <StatCard
                    label="Reserved budget (active holds)"
                    value={formatUsd(reservedBudgetUsd)}
                    intent="info"
                    icon={<Lock className="h-4 w-4" aria-hidden="true" />}
                    detail={`Active holds only — NOT spent until settled. Lifetime authorized: ${formatUsd(
                      usageData?.reservation?.authorized_usd ?? 0
                    )}`}
                  />
                  <StatCard
                    label="Estimated unbilled"
                    value={formatUsd(estimatedUnbilledUsd)}
                    intent="attention"
                    icon={<Calculator className="h-4 w-4" aria-hidden="true" />}
                    detail={`Estimated records: ${formatUsd(estimatedRecordsUsd)} · Pending operations (${
                      settlement?.pending_operations_count ?? 0
                    }): ${formatUsd(pendingOperationsEstUsd)}`}
                  />
                  <StatCard
                    label="Unpriced events"
                    value={unpricedEventsCount}
                    intent={unpricedEventsCount > 0 ? "attention" : "neutral"}
                    icon={<AlertTriangle className="h-4 w-4" aria-hidden="true" />}
                    detail={
                      unpricedEventsCount > 0
                        ? "Excluded from USD totals — missing provider tariff (never treated as $0.00)."
                        : "All fetched ledger events have pricing data."
                    }
                  />
                </div>
              </section>

              {forecast ? (
                <section aria-label="Period metrics" className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                  <StatCard
                    label={`Recorded today (${forecast.timezone || tz || "UTC"})`}
                    value={formatUsd(forecast.kpis.spent_today_usd)}
                    detail={`Daily cap: ${formatUsd(forecast.kpis.daily_cap_usd)} (${forecast.budget_timezone ?? "UTC"})`}
                  />
                  <StatCard
                    label="Rolling 7d / 30d"
                    value={`${formatUsd(forecast.kpis.spent_rolling_7d_usd)} / ${formatUsd(
                      forecast.kpis.spent_rolling_30d_usd
                    )}`}
                    detail={`Calendar week: ${formatUsd(forecast.kpis.spent_calendar_week_usd)} · Month: ${formatUsd(
                      forecast.kpis.spent_calendar_month_usd
                    )}`}
                  />
                  <StatCard
                    label="Cost per completed video"
                    value={
                      forecast.kpis.cost_per_successful_video_usd != null
                        ? formatUsd(forecast.kpis.cost_per_successful_video_usd)
                        : "Unavailable"
                    }
                    detail={`${forecast.kpis.completed_videos_count ?? 0} completed video(s)`}
                  />
                  <StatCard
                    label="Failed waste & shared reuse"
                    value={formatUsd(forecast.kpis.failed_chargeable_waste_usd)}
                    intent={forecast.kpis.failed_chargeable_waste_usd > 0 ? "danger" : "neutral"}
                    detail={`${forecast.kpis.reused_renders_count ?? 0} shared render(s) reused across targets`}
                  />
                </section>
              ) : null}

              <Surface padded="md" className="space-y-4">
                <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                  <div>
                    <h2 className="text-[18px] font-semibold text-[var(--color-text)]">
                      Spend breakdown &amp; daily burn
                    </h2>
                    <p className="text-[13px] text-[var(--color-text-muted)]">
                      Inspect known spend in USD by provider, production stage, or daily actual vs. estimated trend.
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <div className="inline-flex rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-1">
                      <button
                        type="button"
                        onClick={() => setChartDimension("provider")}
                        aria-pressed={chartDimension === "provider"}
                        className={`rounded-[6px] px-2.5 py-1 text-[13px] font-medium cursor-pointer ${
                          chartDimension === "provider"
                            ? "bg-[var(--color-surface)] text-[var(--color-text)] shadow-[var(--shadow-xs)]"
                            : "text-[var(--color-text-muted)]"
                        }`}
                      >
                        By provider
                      </button>
                      <button
                        type="button"
                        onClick={() => setChartDimension("stage")}
                        aria-pressed={chartDimension === "stage"}
                        className={`rounded-[6px] px-2.5 py-1 text-[13px] font-medium cursor-pointer ${
                          chartDimension === "stage"
                            ? "bg-[var(--color-surface)] text-[var(--color-text)] shadow-[var(--shadow-xs)]"
                            : "text-[var(--color-text-muted)]"
                        }`}
                      >
                        By stage
                      </button>
                      <button
                        type="button"
                        onClick={() => setChartDimension("daily")}
                        aria-pressed={chartDimension === "daily"}
                        className={`rounded-[6px] px-2.5 py-1 text-[13px] font-medium cursor-pointer ${
                          chartDimension === "daily"
                            ? "bg-[var(--color-surface)] text-[var(--color-text)] shadow-[var(--shadow-xs)]"
                            : "text-[var(--color-text-muted)]"
                        }`}
                      >
                        Daily trend
                      </button>
                    </div>
                    <Button
                      variant="outline"
                      size="sm"
                      aria-pressed={showChartAsTable}
                      onClick={() => setShowChartAsTable((prev) => !prev)}
                    >
                      {showChartAsTable ? (
                        <>
                          <BarChart3 className="h-4 w-4" aria-hidden="true" />
                          <span>Show visual chart</span>
                        </>
                      ) : (
                        <>
                          <TableIcon className="h-4 w-4" aria-hidden="true" />
                          <span>Show chart data as table</span>
                        </>
                      )}
                    </Button>
                  </div>
                </div>

                {showChartAsTable ? (
                  chartDimension === "daily" ? (
                    dailySeriesData.length > 0 ? (
                      <div className="overflow-x-auto">
                        <table className="w-full border-collapse text-left text-[13px]">
                          <thead>
                            <tr className="border-b border-[var(--color-border)] bg-[var(--color-surface-subtle)] text-[var(--color-text-muted)]">
                              <th scope="col" className="px-3 py-2 font-semibold">
                                Date ({forecast?.timezone ?? tz})
                              </th>
                              <th scope="col" className="px-3 py-2 font-semibold">
                                Actual (USD)
                              </th>
                              <th scope="col" className="px-3 py-2 font-semibold">
                                Estimated (USD)
                              </th>
                              <th scope="col" className="px-3 py-2 font-semibold">
                                Combined (USD)
                              </th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-[var(--color-border)]">
                            {dailySeriesData.map((row) => (
                              <tr key={row.name}>
                                <th scope="row" className="px-3 py-2 font-medium text-[var(--color-text)]">
                                  {row.name}
                                </th>
                                <td className="tabular-nums px-3 py-2">{formatUsd(row.actual_usd)}</td>
                                <td className="tabular-nums px-3 py-2">{formatUsd(row.estimated_usd)}</td>
                                <td className="tabular-nums px-3 py-2 font-semibold">{formatUsd(row.total_usd)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    ) : (
                      <EmptyState
                        compact
                        title="No daily trend data"
                        description="Daily spend buckets appear once priced provider or estimated events are recorded."
                      />
                    )
                  ) : activeBreakdownData.length > 0 ? (
                    <div className="overflow-x-auto">
                      <table className="w-full border-collapse text-left text-[13px]">
                        <thead>
                          <tr className="border-b border-[var(--color-border)] bg-[var(--color-surface-subtle)] text-[var(--color-text-muted)]">
                            <th scope="col" className="px-3 py-2 font-semibold">
                              {chartDimension === "stage" ? "Production stage" : "Provider"}
                            </th>
                            <th scope="col" className="px-3 py-2 font-semibold">
                              Spend (USD)
                            </th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[var(--color-border)]">
                          {activeBreakdownData.map((row) => (
                            <tr key={row.rawKey}>
                              <th scope="row" className="px-3 py-2 font-medium text-[var(--color-text)]">
                                {row.name}
                              </th>
                              <td className="tabular-nums px-3 py-2 font-semibold">{formatUsd(row.amount_usd)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : (
                    <EmptyState
                      compact
                      title="No breakdown records yet"
                      description="Spend breakdown rows appear after priced usage events are recorded."
                    />
                  )
                ) : chartDimension === "daily" ? (
                  dailySeriesData.length > 0 ? (
                    <div className="h-[280px] w-full" role="region" aria-label="Daily actual and estimated spend chart">
                      <ResponsiveContainer width="100%" height={280} initialDimension={{ width: 640, height: 280 }}>
                        <AreaChart data={dailySeriesData} margin={{ top: 10, right: 16, left: 4, bottom: 0 }}>
                          <CartesianGrid strokeDasharray="3 3" stroke="#dce4e1" />
                          <XAxis dataKey="name" tick={{ fontSize: 12, fill: "#52646e" }} />
                          <YAxis
                            tickFormatter={(val: number) => formatUsd(val)}
                            tick={{ fontSize: 12, fill: "#52646e" }}
                            width={72}
                          />
                          <RechartsTooltip content={<SpendChartTooltip />} />
                          <Area
                            type="monotone"
                            dataKey="actual_usd"
                            name="Actual spend"
                            stackId="1"
                            stroke="#185c54"
                            fill="#cfe5df"
                          />
                          <Area
                            type="monotone"
                            dataKey="estimated_usd"
                            name="Estimated spend"
                            stackId="1"
                            stroke="#9a640e"
                            fill="#fae7c2"
                          />
                        </AreaChart>
                      </ResponsiveContainer>
                    </div>
                  ) : (
                    <EmptyState
                      compact
                      title="No daily trend data"
                      description="Daily spend buckets appear once priced provider or estimated events are recorded."
                    />
                  )
                ) : activeBreakdownData.length > 0 ? (
                  <div
                    className="h-[280px] w-full"
                    role="region"
                    aria-label={chartDimension === "stage" ? "Spend by stage bar chart" : "Spend by provider bar chart"}
                  >
                    <ResponsiveContainer width="100%" height={280} initialDimension={{ width: 640, height: 280 }}>
                      <BarChart data={activeBreakdownData} margin={{ top: 10, right: 16, left: 4, bottom: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#dce4e1" />
                        <XAxis dataKey="name" tick={{ fontSize: 12, fill: "#52646e" }} />
                        <YAxis
                          tickFormatter={(val: number) => formatUsd(val)}
                          tick={{ fontSize: 12, fill: "#52646e" }}
                          width={72}
                        />
                        <RechartsTooltip content={<SpendChartTooltip />} />
                        <Bar dataKey="amount_usd" name="Spend (USD)" fill="#185c54" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                ) : (
                  <EmptyState
                    compact
                    title="No spend breakdown available"
                    description="Chart bars appear once priced usage records exist for this scope."
                  />
                )}
              </Surface>

              <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
                <Surface padded="md" className="space-y-3">
                  <SectionHeader
                    title="Top-cost videos"
                    description="Computed from currently fetched ledger records (USD)."
                  />
                  {topCostVideos.length > 0 ? (
                    <ul className="divide-y divide-[var(--color-border)]">
                      {topCostVideos.map((vid) => (
                        <li key={vid.jobId} className="flex items-center justify-between gap-3 py-2.5">
                          <div className="min-w-0">
                            <Link
                              to={`/videos/${encodeURIComponent(vid.jobId)}`}
                              className="block truncate text-[14px] font-medium text-[var(--color-primary-ink)] hover:underline"
                            >
                              {vid.topic}
                            </Link>
                            <p className="text-[12px] text-[var(--color-text-muted)]">
                              {vid.projectName ? `${vid.projectName} · ` : ""}
                              {vid.eventsCount} event(s)
                              {vid.unpricedCount > 0 ? ` · ${vid.unpricedCount} unpriced` : ""}
                            </p>
                          </div>
                          <span className="tabular-nums shrink-0 text-[14px] font-semibold text-[var(--color-text)]">
                            {vid.knownUsd === 0 && vid.unpricedCount > 0 ? "Unpriced" : formatUsd(vid.knownUsd)}
                          </span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <EmptyState
                      compact
                      title="No video cost entries yet"
                      description="Run a production or widen your filters to inspect per-video spend."
                    />
                  )}
                </Surface>

                <Surface padded="md" className="space-y-3">
                  <SectionHeader
                    title="Cost settlement & reconciliation"
                    description="Tracks pending external operations and failed chargeable attempts."
                  />
                  {settlement ? (
                    <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                      <div className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3">
                        <dt className="text-[12px] text-[var(--color-text-muted)]">Settlement state</dt>
                        <dd className="mt-1 text-[14px] font-semibold text-[var(--color-text)]">
                          {words(settlement.settlement_state)}
                        </dd>
                      </div>
                      <div className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3">
                        <dt className="text-[12px] text-[var(--color-text-muted)]">Pending operations</dt>
                        <dd className="mt-1 tabular-nums text-[14px] font-semibold text-[var(--color-text)]">
                          {settlement.pending_operations_count ?? 0} ({formatUsd(settlement.pending_estimated_usd ?? 0)} est.)
                        </dd>
                      </div>
                      <div className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3">
                        <dt className="text-[12px] text-[var(--color-text-muted)]">Failed chargeable records</dt>
                        <dd className="mt-1 tabular-nums text-[14px] font-semibold text-[var(--color-text)]">
                          {settlement.failed_records_count ?? 0} ({formatUsd(settlement.failed_chargeable_usd ?? 0)})
                        </dd>
                      </div>
                      <div className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3">
                        <dt className="text-[12px] text-[var(--color-text-muted)]">Cost per completed video</dt>
                        <dd className="mt-1 tabular-nums text-[14px] font-semibold text-[var(--color-text)]">
                          {settlement.cost_per_completed_video_usd != null
                            ? formatUsd(settlement.cost_per_completed_video_usd)
                            : `Unavailable (${words(settlement.cost_per_video_status)})`}
                        </dd>
                      </div>
                    </dl>
                  ) : (
                    <EmptyState
                      compact
                      title="Settlement summary unavailable"
                      description="Settlement reconciliation details appear once usage records are loaded."
                    />
                  )}
                </Surface>
              </div>
            </>
          )}
        </TabsContent>

        <TabsContent value="forecasts" className="space-y-6">
          <Surface padded="md" className="space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 className="text-[18px] font-semibold text-[var(--color-text)]">
                  Workspace daily spend cap &amp; remaining headroom
                </h2>
                <p className="text-[13px] text-[var(--color-text-muted)]">
                  Daily spending windows enforce budget headroom in {forecast?.budget_timezone ?? "UTC"} using both
                  recorded spend and active reservations.
                </p>
              </div>
              <Link to="/settings?section=spending">
                <Button variant="outline" size="sm">
                  Adjust spending limits
                </Button>
              </Link>
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <StatCard
                label="Workspace daily cap"
                value={dailyCapUsd != null ? formatUsd(dailyCapUsd) : "Unavailable"}
                detail="Configured in Settings -> Spending limits"
              />
              <StatCard
                label="Today + active holds"
                value={formatUsd(spentTodayUsd + reservedBudgetUsd)}
                intent={capUtilizationPct >= 80 ? "attention" : "info"}
                detail={`Recorded today: ${formatUsd(spentTodayUsd)} · Active holds: ${formatUsd(reservedBudgetUsd)}`}
              />
              <StatCard
                label="Remaining daily headroom"
                value={remainingHeadroomUsd != null ? formatUsd(remainingHeadroomUsd) : "Unavailable"}
                intent={remainingHeadroomUsd != null && remainingHeadroomUsd <= 1 ? "danger" : "success"}
                detail={`${capUtilizationPct}% of daily limit committed`}
              />
            </div>

            {dailyCapUsd != null ? (
              <div>
                <div className="mb-1 flex justify-between text-[12px] text-[var(--color-text-muted)]">
                  <span>Daily budget utilization ({capUtilizationPct}%)</span>
                  <span className="tabular-nums">
                    {formatUsd(spentTodayUsd + reservedBudgetUsd)} / {formatUsd(dailyCapUsd)} USD
                  </span>
                </div>
                <div className="h-2.5 w-full overflow-hidden rounded-[4px] border border-[var(--color-border)] bg-[var(--color-surface-muted)]">
                  <div
                    className={`h-full transition-colors ${
                      capUtilizationPct >= 90
                        ? "bg-[var(--color-danger)]"
                        : capUtilizationPct >= 75
                          ? "bg-[var(--color-warning)]"
                          : "bg-[var(--color-primary)]"
                    }`}
                    style={{ width: `${capUtilizationPct}%` }}
                  />
                </div>
              </div>
            ) : null}

            {forecast?.projections ? (
              <div className="space-y-2 border-t border-[var(--color-border)] pt-4">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge intent="attention">Forecast / Estimated (not actual spend)</Badge>
                  <span className="text-[12px] text-[var(--color-text-muted)]">
                    Basis: {words(forecast.projections.basis)}
                  </span>
                </div>
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                  <StatCard
                    label="Projected 7-day forecast"
                    value={formatUsd(forecast.projections.projected_rolling_7d_usd)}
                    detail="Estimated run-rate only"
                  />
                  <StatCard
                    label="Projected 30-day forecast"
                    value={formatUsd(forecast.projections.projected_rolling_30d_usd)}
                    detail="Estimated run-rate only"
                  />
                  <StatCard
                    label="Projected calendar month"
                    value={formatUsd(forecast.projections.projected_calendar_month_usd)}
                    detail={`Remaining days in ${forecast.timezone}`}
                  />
                </div>
              </div>
            ) : null}
          </Surface>

          <Surface padded="md" className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-[18px] font-semibold text-[var(--color-text)]">Job quote accuracy comparison</h2>
                <p className="text-[13px] text-[var(--color-text-muted)]">
                  Compares pre-run tariff quotes against settled provider-reported charges.
                </p>
              </div>
              <Badge intent="info">Observational</Badge>
            </div>
            {forecast?.quote_evaluation && forecast.quote_evaluation.sample_count > 0 ? (
              <p className="text-[14px] text-[var(--color-text)]">
                Evaluated across <strong>{forecast.quote_evaluation.sample_count}</strong> reconciled job(s).{" "}
                <strong>{Math.round((forecast.quote_evaluation.coverage ?? 0) * 100)}%</strong> landed within the quoted
                low to conservative range. Mean absolute error:{" "}
                <strong className="tabular-nums">
                  {forecast.quote_evaluation.mean_absolute_error_usd != null
                    ? formatUsd(forecast.quote_evaluation.mean_absolute_error_usd)
                    : "Unavailable"}
                </strong>
                .
              </p>
            ) : (
              <p className="text-[14px] text-[var(--color-text-muted)]">
                The current quote ranges use tariff assumptions. There are no reconciled jobs to compare yet.
              </p>
            )}

            {forecast?.recent_quotes?.length ? (
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-[13px]">
                  <thead>
                    <tr className="border-b border-[var(--color-border)] bg-[var(--color-surface-subtle)] text-[var(--color-text-muted)]">
                      <th scope="col" className="px-3 py-2 font-semibold">
                        Created
                      </th>
                      <th scope="col" className="px-3 py-2 font-semibold">
                        Models
                      </th>
                      <th scope="col" className="px-3 py-2 font-semibold">
                        Targets
                      </th>
                      <th scope="col" className="px-3 py-2 font-semibold">
                        Low / Expected / High (USD)
                      </th>
                      <th scope="col" className="px-3 py-2 font-semibold">
                        Status
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--color-border)]">
                    {forecast.recent_quotes.slice(0, 8).map((q) => (
                      <tr key={q.id}>
                        <td className="px-3 py-2">{formatDateTime(q.created_at)}</td>
                        <td className="px-3 py-2 text-[12px]">
                          {q.model_policy.stage1.model} + {q.model_policy.stage2.model}
                        </td>
                        <td className="px-3 py-2">{q.targets.length}</td>
                        <td className="tabular-nums px-3 py-2">
                          {formatUsd(q.low_usd)} / <strong>{formatUsd(q.expected_usd)}</strong> /{" "}
                          {formatUsd(q.conservative_usd)}
                        </td>
                        <td className="px-3 py-2">
                          <Badge intent={q.authorization_status === "consumed" ? "success" : "neutral"}>
                            {words(q.authorization_status)}
                          </Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}
          </Surface>

          <Surface padded="md" className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-[18px] font-semibold text-[var(--color-text)]">Interactive cost scenario simulator</h2>
                <p className="text-[13px] text-[var(--color-text-muted)]">
                  Estimate prospective daily and 30-day run rates using tariff cards and shared-render reuse.
                </p>
              </div>
              <Badge intent="attention">Forecast / Estimated (not actual spend)</Badge>
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <FormField label="Videos per day">
                {({ id }) => (
                  <Input
                    id={id}
                    type="number"
                    min={1}
                    max={100}
                    value={simVideosPerDay}
                    onChange={(e) => setSimVideosPerDay(Math.max(1, Number(e.target.value) || 1))}
                  />
                )}
              </FormField>
              <FormField label="Target duration (seconds)">
                {({ id }) => (
                  <Input
                    id={id}
                    type="number"
                    min={3}
                    max={420}
                    value={simDuration}
                    onChange={(e) => setSimDuration(Number(e.target.value))}
                  />
                )}
              </FormField>
              <FormField label="Research model (Stage 1)">
                {({ id }) => (
                  <SelectNative
                    id={id}
                    value={simStage1Model}
                    onChange={(e) => setSimStage1Model(e.target.value)}
                  >
                    <option value="gpt-5.4-mini">OpenAI gpt-5.4-mini</option>
                    <option value="gpt-5.4">OpenAI gpt-5.4</option>
                    <option value="claude-sonnet-4-5">Anthropic claude-sonnet-4-5</option>
                    <option value="claude-sonnet-5-5">Anthropic claude-sonnet-5-5</option>
                    <option value="gemini-2.5-flash">Gemini 2.5 Flash</option>
                    <option value="gemini-3.5-flash-lite">Gemini 3.5 Flash Lite</option>
                  </SelectNative>
                )}
              </FormField>
              <FormField label="Coding agent model (Stage 2)">
                {({ id }) => (
                  <SelectNative
                    id={id}
                    value={simStage2Model}
                    onChange={(e) => setSimStage2Model(e.target.value)}
                  >
                    <option value="gpt-6-sol">OpenAI Agents gpt-6-sol</option>
                    <option value="gpt-6-astra">OpenAI Agents gpt-6-astra</option>
                    <option value="claude-sonnet-5-5">Claude Managed claude-sonnet-5-5</option>
                    <option value="gpt-5.4-mini">Self-Managed OpenAI gpt-5.4-mini</option>
                  </SelectNative>
                )}
              </FormField>
              <FormField label="Expected retry frequency (%)">
                {({ id }) => (
                  <Input
                    id={id}
                    type="number"
                    min={0}
                    max={100}
                    value={Math.round(simRetryRate * 100)}
                    onChange={(e) => setSimRetryRate(Math.max(0, Math.min(100, Number(e.target.value) || 0)) / 100)}
                  />
                )}
              </FormField>
            </div>

            <fieldset className="rounded-[8px] border border-[var(--color-border)] p-3">
              <legend className="px-1 text-[13px] font-medium text-[var(--color-text)]">Target outputs</legend>
              <div className="mt-1 flex flex-wrap gap-4">
                {(
                  [
                    ["instagram_reels", "Instagram Reels"],
                    ["youtube_shorts", "YouTube Shorts"],
                    ["youtube_standard", "YouTube Standard (16:9)"],
                  ] as const
                ).map(([key, label]) => (
                  <label key={key} className="inline-flex items-center gap-2 text-[14px] text-[var(--color-text)] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={simPlatforms.includes(key)}
                      onChange={(e) => {
                        setSimPlatforms((prev) =>
                          e.target.checked
                            ? [...prev, key]
                            : prev.length > 1
                              ? prev.filter((item) => item !== key)
                              : prev
                        );
                      }}
                    />
                    <span>{label}</span>
                  </label>
                ))}
              </div>
            </fieldset>

            <div className="flex items-center gap-3">
              <Button
                variant="primary"
                pending={scenarioMutation.isPending}
                pendingText="Calculating scenario..."
                onClick={() => scenarioMutation.mutate()}
              >
                <Calculator className="h-4 w-4" aria-hidden="true" />
                <span>Simulate monthly &amp; per-video spend</span>
              </Button>
            </div>

            {scenarioMutation.isError ? <ErrorState error={scenarioMutation.error} /> : null}

            {scenarioMutation.data ? (
              <div className="space-y-3 rounded-[8px] border border-[var(--color-border-warning)] bg-[var(--color-warning-soft)] p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[13px] font-semibold text-[var(--color-warning-ink)]">
                    Simulated forecast output (Estimated — not actual billed charges)
                  </span>
                  <Badge intent="attention">Forecast / Estimated</Badge>
                </div>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  <StatCard
                    label="Expected per video"
                    value={formatUsd(scenarioMutation.data.per_video?.expected_usd)}
                    detail={`Low ${formatUsd(scenarioMutation.data.per_video?.low_usd)} – High ${formatUsd(
                      scenarioMutation.data.per_video?.conservative_usd
                    )}`}
                  />
                  <StatCard
                    label={`Daily forecast (${scenarioMutation.data.videos_per_day}/day)`}
                    value={formatUsd(scenarioMutation.data.periods?.daily_expected_usd)}
                    detail="Estimated daily run rate"
                  />
                  <StatCard
                    label="30-day rolling forecast"
                    value={formatUsd(scenarioMutation.data.periods?.rolling_30d_expected_usd)}
                    detail={`Weekly forecast: ${formatUsd(scenarioMutation.data.periods?.weekly_expected_usd)}`}
                  />
                  <StatCard
                    label="Shared-source reuse savings"
                    value={`${formatUsd(scenarioMutation.data.per_video?.reuse_savings_usd)} / video`}
                    intent="success"
                    detail={`${scenarioMutation.data.unique_renders_count} unique render(s) for ${scenarioMutation.data.target_count} target(s)`}
                  />
                </div>
              </div>
            ) : null}
          </Surface>
        </TabsContent>

        <TabsContent value="records" className="space-y-6">
          <Surface padded="md">
            <form key={apiUsageQuery} onSubmit={applyFilterForm} className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-[16px] font-semibold text-[var(--color-text)]">Ledger filters (UTC dates)</h2>
                  <p className="text-[12px] text-[var(--color-text-muted)]">
                    Filter server ledger by UTC window, provider, model, stage, outcome, and charge basis.
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={records.length === 0}
                    onClick={() => downloadSafeUsageCsv(records)}
                  >
                    <Download className="h-4 w-4" aria-hidden="true" />
                    <span>Download CSV</span>
                  </Button>
                  <a
                    href={`/api/v1/usage?${serverCsvParams.toString()}`}
                    download="avs-usage.csv"
                    className="inline-flex h-9 items-center gap-1.5 rounded-[8px] border border-[var(--color-border)] px-3 text-[13px] font-medium text-[var(--color-text-muted)] hover:bg-[var(--color-surface-muted)] hover:text-[var(--color-text)]"
                  >
                    <span>Full server CSV</span>
                  </a>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
                <FormField label="Search usage">
                  {({ id }) => (
                    <Input
                      id={id}
                      name="q"
                      type="search"
                      maxLength={120}
                      placeholder="Topic, project, provider..."
                      defaultValue={searchParams.get("q") ?? ""}
                    />
                  )}
                </FormField>
                <FormField label="From date (UTC)">
                  {({ id }) => (
                    <Input id={id} name="from_date" type="date" defaultValue={searchParams.get("from_date") ?? ""} />
                  )}
                </FormField>
                <FormField label="Before date (UTC)">
                  {({ id }) => (
                    <Input id={id} name="before_date" type="date" defaultValue={searchParams.get("before_date") ?? ""} />
                  )}
                </FormField>
                <FormField label="Provider">
                  {({ id }) => (
                    <Input
                      id={id}
                      name="provider"
                      maxLength={50}
                      placeholder="e.g. openai_agents"
                      defaultValue={searchParams.get("provider") ?? ""}
                    />
                  )}
                </FormField>
                <FormField label="Model">
                  {({ id }) => (
                    <Input
                      id={id}
                      name="model"
                      maxLength={200}
                      placeholder="e.g. gpt-5.4-mini"
                      defaultValue={searchParams.get("model") ?? ""}
                    />
                  )}
                </FormField>
                <FormField label="Stage">
                  {({ id }) => (
                    <Input
                      id={id}
                      name="stage"
                      maxLength={30}
                      placeholder="e.g. stage2_coding"
                      defaultValue={searchParams.get("stage") ?? ""}
                    />
                  )}
                </FormField>
                <FormField label="Attempt outcome">
                  {({ id }) => (
                    <SelectNative id={id} name="outcome" defaultValue={searchParams.get("outcome") ?? ""}>
                      <option value="">All outcomes</option>
                      <option value="completed">Completed</option>
                      <option value="failed">Failed</option>
                      <option value="pending">Pending</option>
                    </SelectNative>
                  )}
                </FormField>
                <FormField label="Charge basis">
                  {({ id }) => (
                    <SelectNative id={id} name="basis" defaultValue={searchParams.get("basis") ?? ""}>
                      <option value="">All bases</option>
                      <option value="provider_reported">Provider reported</option>
                      <option value="observed">Observed</option>
                      <option value="estimated">Estimated</option>
                      <option value="unavailable">Unpriced</option>
                    </SelectNative>
                  )}
                </FormField>
                <FormField label="Group summary by">
                  {({ id }) => (
                    <SelectNative id={id} name="group_by" defaultValue={searchParams.get("group_by") ?? "stage"}>
                      <option value="stage">Stage</option>
                      <option value="provider">Provider</option>
                      <option value="model">Model</option>
                      <option value="day">Day (UTC)</option>
                      <option value="outcome">Attempt outcome</option>
                      <option value="job_status">Current job status</option>
                    </SelectNative>
                  )}
                </FormField>
                <FormField label="Sort">
                  {({ id }) => (
                    <SelectNative id={id} name="sort" defaultValue={searchParams.get("sort") ?? "newest"}>
                      <option value="newest">Newest</option>
                      <option value="oldest">Oldest</option>
                      <option value="highest_cost">Highest cost</option>
                    </SelectNative>
                  )}
                </FormField>
              </div>

              {dateError ? (
                <p role="alert" className="text-[13px] font-medium text-[var(--color-danger-ink)]">
                  {dateError}
                </p>
              ) : null}

              <div className="flex flex-wrap items-center gap-2">
                <Button type="submit" variant="primary" size="sm">
                  Apply filters
                </Button>
                <Button type="button" variant="outline" size="sm" onClick={resetFilters}>
                  Reset
                </Button>
              </div>
            </form>
          </Surface>

          {usageData?.summary?.groups?.length ? (
            <Surface padded="md" className="space-y-3">
              <SectionHeader
                title={`Grouped summary by ${words(usageData.summary.group_by).toLowerCase()}`}
                description="Server-aggregated totals across matching ledger records (USD)."
              />
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-[13px]">
                  <thead>
                    <tr className="border-b border-[var(--color-border)] bg-[var(--color-surface-subtle)] text-[var(--color-text-muted)]">
                      <th scope="col" className="px-3 py-2 font-semibold">
                        Group
                      </th>
                      <th scope="col" className="px-3 py-2 font-semibold">
                        Provider reported
                      </th>
                      <th scope="col" className="px-3 py-2 font-semibold">
                        Observed
                      </th>
                      <th scope="col" className="px-3 py-2 font-semibold">
                        Estimated
                      </th>
                      <th scope="col" className="px-3 py-2 font-semibold">
                        Unpriced records
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--color-border)]">
                    {usageData.summary.groups.map((group) => (
                      <tr key={group.key ?? "unassigned"}>
                        <th scope="row" className="px-3 py-2 font-medium text-[var(--color-text)]">
                          {group.key ?? "Unassigned"}
                        </th>
                        <td className="tabular-nums px-3 py-2">
                          {group.by_basis.provider_reported?.amount != null
                            ? formatUsd(group.by_basis.provider_reported.amount)
                            : "—"}
                        </td>
                        <td className="tabular-nums px-3 py-2">
                          {group.by_basis.observed?.amount != null ? formatUsd(group.by_basis.observed.amount) : "—"}
                        </td>
                        <td className="tabular-nums px-3 py-2">
                          {group.by_basis.estimated?.amount != null ? formatUsd(group.by_basis.estimated.amount) : "—"}
                        </td>
                        <td className="tabular-nums px-3 py-2">{group.by_basis.unavailable?.records ?? 0}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {usageData.summary.groups_truncated ? (
                <p className="text-[12px] text-[var(--color-text-muted)]">
                  Some groups are truncated. Apply narrower filters to view additional groups.
                </p>
              ) : null}
            </Surface>
          ) : null}

          <Surface padded="md" className="space-y-4">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h2 className="text-[18px] font-semibold text-[var(--color-text)]">Itemized usage ledger</h2>
                <p className="text-[13px] text-[var(--color-text-muted)]">
                  Each charge carries its exact basis (Provider reported, Observed, Estimated, or Unpriced).
                </p>
              </div>
              <div className="w-full sm:w-[260px]">
                <Input
                  type="search"
                  aria-label="Filter loaded records"
                  placeholder="Quick filter loaded rows..."
                  value={tableQuickFilter}
                  onChange={(e) => setTableQuickFilter(e.target.value)}
                />
              </div>
            </div>

            {usageQuery.isPending ? (
              <LoadingState variant="rows" count={5} label="Loading usage records" />
            ) : table.getRowModel().rows.length === 0 ? (
              <EmptyState
                compact
                title="No itemized usage records"
                description="No usage ledger entries match the current filters."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-[13px]">
                  <thead>
                    {table.getHeaderGroups().map((headerGroup) => (
                      <tr
                        key={headerGroup.id}
                        className="border-b border-[var(--color-border)] bg-[var(--color-surface-subtle)] text-[var(--color-text-muted)]"
                      >
                        {headerGroup.headers.map((header) => (
                          <th key={header.id} scope="col" className="px-3 py-2.5 font-semibold">
                            <button
                              type="button"
                              onClick={header.column.getToggleSortingHandler()}
                              className="inline-flex items-center gap-1 hover:text-[var(--color-text)] cursor-pointer"
                            >
                              <span>{flexRender(header.column.columnDef.header, header.getContext())}</span>
                              <ArrowDownUp className="h-3.5 w-3.5" aria-hidden="true" />
                            </button>
                          </th>
                        ))}
                      </tr>
                    ))}
                  </thead>
                  <tbody className="divide-y divide-[var(--color-border)]">
                    {table.getRowModel().rows.map((row) => (
                      <tr key={row.id} className="hover:bg-[var(--color-surface-subtle)]">
                        {row.getVisibleCells().map((cell) => (
                          <td key={cell.id} className="px-3 py-2.5 align-top">
                            {flexRender(cell.column.columnDef.cell, cell.getContext())}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {pageMeta && pageMeta.total > pageMeta.limit ? (
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--color-border)] pt-3 text-[13px]">
                <span className="tabular-nums text-[var(--color-text-muted)]">
                  {pageMeta.offset + 1} to {Math.min(pageMeta.offset + pageMeta.limit, pageMeta.total)} of {pageMeta.total}
                </span>
                <div className="flex items-center gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={pageMeta.offset <= 0}
                    onClick={() => goToOffset(Math.max(0, pageMeta.offset - pageMeta.limit))}
                  >
                    Previous
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={pageMeta.offset + pageMeta.limit >= pageMeta.total}
                    onClick={() => goToOffset(pageMeta.offset + pageMeta.limit)}
                  >
                    Next
                  </Button>
                </div>
              </div>
            ) : null}
          </Surface>
        </TabsContent>
      </Tabs>
    </div>
  );
}
