import { CreativeDecisions } from "./CreativeDecisions";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Ban,
  CheckCircle2,
  Clock,
  Copy,
  Download,
  Film,
  FolderKanban,
  Info,
  Play,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Wifi,
  WifiOff,
  Wrench,
} from "lucide-react";
import {
  request,
  renameVideo,
  getJobProgress,
  safeMedia,
  type Account,
  type JobDeliveriesResponse,
  type JobEvent,
  type JobProgressView,
  type ProductionRunSummary,
  type Review,
  type Spec,
  type StageArtifact,
  type UsageRecord,
  type Version,
  type VideoSummary,
} from "../../lib/api-client";
import { queryKeys } from "../../lib/query-keys";
import {
  presentStyleLabel,
  presentVideoStatus,
  STYLE_LABELS,
} from "../../lib/status-presentation";
import { presentError } from "../../lib/error-messages";
import {
  computeElapsedSeconds,
  formatDateTime,
  formatDurationRange,
  formatElapsed,
  formatRelativeTime,
  formatUsd,
} from "../../lib/time";
import { hasCapability } from "../../lib/permissions";
import { subscribeJobEvents, type StreamEventEnvelope } from "../../lib/event-stream";
import { useSession } from "../../app/providers";
import { Badge } from "../../design-system/components/Badge";
import { Button } from "../../design-system/components/Button";
import { InlineRename } from "../../design-system/components/InlineRename";
import { StatusBadge } from "../../design-system/components/StatusBadge";
import { Surface } from "../../design-system/components/Surface";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../../design-system/components/Tabs";
import { ConfirmAction } from "../../design-system/patterns/ConfirmAction";
import { DiagnosticsPanel } from "../../design-system/patterns/DiagnosticsPanel";
import { EmptyState } from "../../design-system/patterns/EmptyState";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { LoadingState } from "../../design-system/patterns/LoadingState";
import { PageHeader } from "../../design-system/patterns/PageHeader";
import { SectionHeader } from "../../design-system/patterns/SectionHeader";
import {
  ActivityStream,
  MilestoneTimeline,
  type ActivityEntry,
  type MilestoneItem,
} from "../../design-system/patterns/Timeline";
import { CreativePlanReviewPanel } from "../review/CreativePlanReviewPanel";
import { FinalReviewWorkspace } from "../review/FinalReviewWorkspace";
import { HybridEditorPanel } from "../../editor";

export interface VideoDetailPayload extends VideoSummary {
  research?: Record<string, unknown>;
  spec?: Spec | null;
  progress?: JobProgressView;
  versions?: Version[];
  reviews?: Review[];
  usage?: UsageRecord[];
  stage_artifacts?: StageArtifact[];
}

const ACTIVE_PHASES = new Set([
  "queued",
  "discovering",
  "researching",
  "scripting",
  "spec_validation",
  "generating",
  "rendering",
  "qa",
  "revision_requested",
  "publishing",
  "cancellation_requested",
]);

const STAGE_ORDER = [
  "queued",
  "discovering",
  "researching",
  "scripting",
  "spec_validation",
  "awaiting_plan_review",
  "generating",
  "rendering",
  "qa",
  "awaiting_review",
  "approved",
  "scheduled",
  "publishing",
  "published",
];

function milestoneStateFor(
  stepIdx: number,
  currentStatus: string
): MilestoneItem["state"] {
  if (currentStatus === "failed") {
    return stepIdx === 0 ? "done" : stepIdx === 1 ? "failed" : "pending";
  }
  if (currentStatus === "blocked" || currentStatus === "blocked_external") {
    return stepIdx === 0 ? "done" : stepIdx === 1 ? "blocked" : "pending";
  }
  const mapStageIndex: Record<string, number> = {
    queued: 0,
    discovering: 0,
    researching: 0,
    scripting: 1,
    spec_validation: 1,
    awaiting_plan_review: 1,
    generating: 2,
    rendering: 3,
    qa: 4,
    revision_requested: 2,
    awaiting_review: 5,
    approved: 6,
    scheduled: 6,
    publishing: 6,
    published: 6,
    cancellation_requested: 2,
    canceled: 0,
  };
  const activeIdx = mapStageIndex[currentStatus] ?? 0;
  if (currentStatus === "approved" || currentStatus === "published" || currentStatus === "scheduled") {
    return stepIdx <= activeIdx ? "done" : "pending";
  }
  if (stepIdx < activeIdx) return "done";
  if (stepIdx === activeIdx) return "current";
  return "pending";
}

function formatPhaseHint(hint?: string | null): string {
  switch (hint) {
    case "setup":
      return "Setup";
    case "authoring_scenes":
      return "Authoring scenes";
    case "visual_review":
      return "Visual inspection";
    case "audio_synthesis":
      return "Audio synthesis";
    case "packaging":
      return "Packaging project";
    default:
      return "Working";
  }
}

function formatAgentLabel(nodeName: string, agentId: string): string {
  const map: Record<string, string> = {
    creative_director: "Creative director",
    research: "Research",
    fact_check: "Fact check",
    reference_continuity: "Continuity check",
    screenwriting: "Screenwriter",
    storyboard_planning: "Storyboard",
    creative_consistency: "Consistency check",
    audio_direction: "Voiceover & audio",
    video_coding: "Video coding agent",
    creative_critic: "Quality critic",
  };
  return map[nodeName] || (agentId || nodeName).replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
}

function StageRunsList({ runs }: { runs: NonNullable<JobProgressView["stage_runs"]> }) {
  if (runs.length === 0) return null;
  return (
    <ul className="space-y-1.5 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-2.5 text-[12px]">
      {runs.map((r) => {
        const badgeIntent =
          r.status === "completed"
            ? "success"
            : r.status === "running"
              ? "info"
              : r.status === "failed"
                ? "danger"
                : "neutral";
        const dur = r.latency_ms != null ? formatElapsed(Math.max(1, Math.round(r.latency_ms / 1000))) : null;
        return (
          <li key={r.id} className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5 min-w-0">
              <Badge intent={badgeIntent}>{r.status}</Badge>
              <span className="font-medium text-[var(--color-text)]">
                {formatAgentLabel(r.node_name, r.agent_id)}
              </span>
              {r.model ? (
                <span className="font-mono text-[11px] text-[var(--color-text-muted)]">
                  {r.model}
                </span>
              ) : null}
              {r.error_code ? (
                <span className="font-mono text-[11px] text-[var(--color-danger)]">
                  {r.error_code}
                </span>
              ) : null}
            </div>
            <div className="flex items-center gap-2 text-[11px] tabular-nums text-[var(--color-text-muted)]">
              {dur ? <span>{dur}</span> : null}
              {r.actual_cost_usd != null ? <span>{formatUsd(r.actual_cost_usd)}</span> : null}
            </div>
          </li>
        );
      })}
    </ul>
  );
}

function buildMilestones(
  video: VideoDetailPayload,
  progress?: JobProgressView | null
): MilestoneItem[] {
  const s = video.status;
  const planDone = STAGE_ORDER.indexOf(s) > STAGE_ORDER.indexOf("awaiting_plan_review");
  const cp = progress?.coding_progress;
  const rp = progress?.render_progress;
  const allRuns = progress?.stage_runs ?? [];
  const np = progress?.narration_progress;

  const researchRuns = allRuns.filter((r) =>
    ["researcher", "fact_checker"].includes(r.agent_id)
  );
  const scriptRuns = allRuns.filter((r) =>
    ["director", "reference_continuity", "screenwriter", "storyboard"].includes(r.agent_id)
  );
  const audioRuns = allRuns.filter((r) => r.agent_id === "audio_director");
  const qaRuns = allRuns.filter((r) => r.agent_id === "critic");

  const codingDetail =
    cp || audioRuns.length > 0 || (np && np.total > 0 && (s === "generating" || s === "rendering" || s === "qa" || s === "awaiting_review")) ? (
      <div className="space-y-2">
        {audioRuns.length > 0 ? <StageRunsList runs={audioRuns} /> : null}
        {np && np.total > 0 && (s === "generating" || s === "rendering" || s === "qa" || s === "awaiting_review") ? (
          <div className="text-[11px] text-[var(--color-text-muted)]">
            Narration tracks prepared: <strong className="font-medium text-[var(--color-text)]">{np.completed} of {np.total}</strong>
          </div>
        ) : null}
        {cp && (s === "generating" || s === "rendering" || s === "qa" || s === "awaiting_review" || s === "failed" || s === "blocked_external") ? (
          <div className="space-y-2.5 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3 text-[12px]">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2 min-w-0">
                <Badge intent={cp.provider_status === "running" ? "info" : cp.provider_status === "idle" ? "success" : "neutral"}>
                  {formatPhaseHint(cp.phase_hint)}
                </Badge>
                <span className="font-medium text-[var(--color-text)] truncate">
                  {cp.current_action || "Running coding session"}
                </span>
              </div>
              {cp.remote_session_id_suffix ? (
                <span className="font-mono text-[11px] text-[var(--color-text-muted)]">
                  Session …{cp.remote_session_id_suffix} ({cp.provider_status || "unknown"})
                </span>
              ) : null}
            </div>

            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              <div>
                <div className="text-[11px] text-[var(--color-text-muted)]">Active time</div>
                <div className="font-medium tabular-nums text-[var(--color-text)]">
                  {cp.active_seconds != null ? formatElapsed(Math.round(cp.active_seconds)) : "—"}
                </div>
              </div>
              <div>
                <div className="text-[11px] text-[var(--color-text-muted)]">Estimated spend</div>
                <div className="font-medium tabular-nums text-[var(--color-text)]">
                  {cp.estimated_cost_usd != null ? formatUsd(cp.estimated_cost_usd) : "—"}
                  {cp.budget_usd != null ? (
                    <span className="font-normal text-[var(--color-text-muted)]"> / {formatUsd(cp.budget_usd)}</span>
                  ) : null}
                </div>
              </div>
              <div>
                <div className="text-[11px] text-[var(--color-text-muted)]">Output tokens</div>
                <div className="font-medium tabular-nums text-[var(--color-text)]">
                  {cp.output_tokens != null ? cp.output_tokens.toLocaleString() : "—"}
                </div>
              </div>
              <div>
                <div className="text-[11px] text-[var(--color-text-muted)]">Tool calls</div>
                <div className="font-medium tabular-nums text-[var(--color-text)]">
                  {cp.tool_calls_count != null ? cp.tool_calls_count : "—"}
                </div>
              </div>
            </div>

            {cp.last_event_at ? (
              <div className="text-[11px] text-[var(--color-text-muted)]">
                Last remote update: {formatRelativeTime(cp.last_event_at)} ({formatDateTime(cp.last_event_at)})
              </div>
            ) : cp.updated_at ? (
              <div className="text-[11px] text-[var(--color-text-muted)]">
                Last polled: {formatRelativeTime(cp.updated_at)}
              </div>
            ) : null}

            {cp.files_touched && cp.files_touched.length > 0 ? (
              <div className="space-y-1">
                <div className="text-[11px] font-medium text-[var(--color-text-muted)]">
                  Files created / updated ({cp.files_touched.length})
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {cp.files_touched.slice(-12).map((file) => (
                    <span
                      key={file}
                      className="rounded-[4px] border border-[var(--color-border)] bg-[var(--color-surface)] px-1.5 py-0.5 font-mono text-[11px] text-[var(--color-text)]"
                    >
                      {file}
                    </span>
                  ))}
                </div>
              </div>
            ) : null}

            {cp.recent_actions && cp.recent_actions.length > 0 && s === "generating" ? (
              <div className="space-y-1 border-t border-[var(--color-border)] pt-2">
                <div className="text-[11px] font-medium text-[var(--color-text-muted)]">
                  Recent coding steps
                </div>
                <ul className="space-y-1">
                  {cp.recent_actions.slice(0, 6).map((act, idx) => (
                    <li key={`${act.label}-${idx}`} className="flex items-baseline justify-between gap-2 text-[11px]">
                      <span className="text-[var(--color-text)]">{act.label}</span>
                      {act.occurred_at ? (
                        <span className="shrink-0 text-[var(--color-text-muted)]">{formatRelativeTime(act.occurred_at)}</span>
                      ) : null}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>
        ) : null}
      </div>
    ) : undefined;

  const renderDetail =
    rp && (s === "rendering" || s === "qa" || s === "awaiting_review" || s === "failed") ? (
      <div className="space-y-2 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3 text-[12px]">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="font-medium text-[var(--color-text)]">
            {rp.phase === "starting_renderer"
              ? "Starting isolated Chromium renderer…"
              : rp.phase === "encoding"
                ? "Encoding final MP4 and thumbnail…"
                : `Rendering frame ${rp.done.toLocaleString()} of ${rp.total.toLocaleString()} (${rp.percent}%)`}
          </span>
          <span className="tabular-nums text-[11px] text-[var(--color-text-muted)]">
            {rp.fps != null && rp.fps > 0 ? `${rp.fps.toFixed(1)} fps` : "Measuring speed…"}
            {rp.eta_seconds != null && rp.eta_seconds > 0 && s === "rendering"
              ? ` · ~${formatElapsed(rp.eta_seconds)} left`
              : ""}
          </span>
        </div>
        <div
          role="progressbar"
          aria-valuenow={rp.done}
          aria-valuemin={0}
          aria-valuemax={rp.total}
          aria-label={`Rendered ${rp.done} of ${rp.total} frames`}
          className="h-2 w-full overflow-hidden rounded-[4px] bg-[var(--color-track-bg)]"
        >
          <div
            className="h-full bg-[var(--color-primary)] transition-all duration-300"
            style={{ width: `${Math.min(100, Math.max(0, rp.percent))}%` }}
          />
        </div>
      </div>
    ) : undefined;

  return [
    {
      key: "research",
      label: "Research & topic",
      description: "Verify topic fit, reference signals, and grounded source evidence.",
      state:
        s === "queued" || s === "discovering" || s === "researching"
          ? milestoneStateFor(0, s)
          : s === "canceled"
            ? "done"
            : "done",
      detail: researchRuns.length > 0 ? <StageRunsList runs={researchRuns} /> : undefined,
    },
    {
      key: "script",
      label: "Script & creative plan",
      description:
        s === "awaiting_plan_review"
          ? "Paused here for your approval before generating visual code."
          : "Write scenes, narration, and scene pacing.",
      state:
        s === "awaiting_plan_review"
          ? "blocked"
          : planDone
            ? "done"
            : milestoneStateFor(1, s),
      detail: scriptRuns.length > 0 ? <StageRunsList runs={scriptRuns} /> : undefined,
    },
    {
      key: "source",
      label: "Video visuals authoring",
      description: "Write scene animation code, transitions, and voiceover tracks.",
      state: milestoneStateFor(2, s),
      detail: codingDetail,
    },
    {
      key: "render",
      label: "Render MP4 output",
      description: "Compile scenes and mix synchronized narration into video frames.",
      state: milestoneStateFor(3, s),
      detail: renderDetail,
    },
    {
      key: "qa",
      label: "Quality & playback check",
      description: "Verify video playback, audio levels, framing, and safety rules.",
      state: milestoneStateFor(4, s),
      detail: qaRuns.length > 0 ? <StageRunsList runs={qaRuns} /> : undefined,
    },
    {
      key: "review",
      label: "Human review",
      description: "Watch the rendered output and approve the immutable release version.",
      state:
        s === "awaiting_review"
          ? "blocked"
          : s === "rejected"
            ? "failed"
            : s === "approved" || s === "scheduled" || s === "publishing" || s === "published"
              ? "done"
              : "pending",
    },
    {
      key: "release",
      label: "Ready & publishing",
      description: "Approved video available for download or channel publishing.",
      state:
        s === "published"
          ? "done"
          : s === "approved" || s === "scheduled" || s === "publishing"
            ? "current"
            : "pending",
    },
  ];
}

export function VideoProductionPage() {
  const { id = "" } = useParams<{ id: string }>();
  const location = useLocation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { identity } = useSession();

  const canProduce = hasCapability(identity, "produce");
  const canReview = hasCapability(identity, "review");
  const isAdmin = hasCapability(identity, "admin");

  const [activeTab, setActiveTab] = useState("overview");
  const [selectedVersionId, setSelectedVersionId] = useState<string>("");
  const [streamConnected, setStreamConnected] = useState(false);
  const [streamLastReceivedAt, setStreamLastReceivedAt] = useState<string | null>(null);
  const [liveEvents, setLiveEvents] = useState<StreamEventEnvelope[]>([]);
  const [cancelConfirmOpen, setCancelConfirmOpen] = useState(false);
  const [nowTickMs, setNowTickMs] = useState(() => Date.now());
  const announcedStatusRef = useRef<string | null>(null);
  const [statusAnnouncement, setStatusAnnouncement] = useState("");

  const videoQuery = useQuery({
    queryKey: queryKeys.video(id),
    queryFn: () => request<VideoDetailPayload>(`/videos/${encodeURIComponent(id)}`),
    enabled: Boolean(id),
    refetchInterval: (query) => {
      const st = query.state.data?.status;
      return st && ACTIVE_PHASES.has(st) ? (streamConnected ? 15_000 : 6_000) : false;
    },
  });

  const video = videoQuery.data;
  const isActive = Boolean(video && ACTIVE_PHASES.has(video.status));

  const progressQuery = useQuery({
    queryKey: queryKeys.videoProgress(id),
    queryFn: () => getJobProgress(id),
    enabled: Boolean(id),
    initialData: video?.progress,
    refetchInterval: isActive ? (streamConnected ? 5_000 : 4_000) : false,
  });

  const eventsQuery = useQuery({
    queryKey: queryKeys.videoEvents(id),
    queryFn: () => request<JobEvent[]>(`/videos/${encodeURIComponent(id)}/events`),
    enabled: Boolean(id),
  });

  const deliveriesQuery = useQuery({
    queryKey: queryKeys.videoDeliveries(id),
    queryFn: () => request<JobDeliveriesResponse>(`/videos/${encodeURIComponent(id)}/deliveries`),
    enabled: Boolean(id && (video?.versions?.length ?? 0) > 0),
  });

  const accountsQuery = useQuery({
    queryKey: queryKeys.accounts(),
    queryFn: () => request<Account[]>("/publish-accounts"),
    enabled: Boolean(id && (canReview || isAdmin)),
  });

  const runSummaryQuery = useQuery({
    queryKey: [...queryKeys.video(id), "run"],
    queryFn: () => request<ProductionRunSummary | null>(`/videos/${encodeURIComponent(id)}/production-run`),
    enabled: Boolean(id),
    retry: false,
    refetchInterval: isActive ? 4000 : false,
  });
  const studioPreview = runSummaryQuery.data?.creative_artifacts
    ?.filter((artifact) => artifact.artifact_type === "production_preview").at(-1);
  const specialistRuns = runSummaryQuery.data?.agent_runs?.filter((agent) => agent.context_manifest) ?? [];

  // Update localized tick every second while active so elapsed timer matches reality
  useEffect(() => {
    if (!isActive) return;
    const handle = window.setInterval(() => setNowTickMs(Date.now()), 1000);
    return () => window.clearInterval(handle);
  }, [isActive]);

  // Announce ONLY meaningful status transitions to screen readers (never heartbeat spam)
  useEffect(() => {
    if (!video?.status) return;
    if (announcedStatusRef.current && announcedStatusRef.current !== video.status) {
      const pres = presentVideoStatus(video.status);
      setStatusAnnouncement(`Video status updated: ${pres.label}.`);
    }
    announcedStatusRef.current = video.status;
  }, [video?.status]);

  // Reset version selection cleanly when navigating between jobs
  useEffect(() => {
    setSelectedVersionId("");
    setLiveEvents([]);
  }, [id]);

  // Auto-select appropriate tab when URL hash points to #review or #editor
  useEffect(() => {
    if (location.hash === "#editor") setActiveTab("editor");
  }, [location.hash]);

  // Subscribe cleanly to SSE only when job is active
  useEffect(() => {
    if (!id || !isActive) {
      setStreamConnected(false);
      return;
    }
    const refreshSnapshot = () => {
      void qc.invalidateQueries({ queryKey: queryKeys.video(id) });
      void qc.invalidateQueries({ queryKey: queryKeys.videoProgress(id) });
      void qc.invalidateQueries({ queryKey: queryKeys.videoEvents(id) });
    };
    const unsubscribe = subscribeJobEvents({
      url: `/api/v1/videos/${encodeURIComponent(id)}/events`,
      onStatusChange: (connected, lastAt) => {
        setStreamConnected(connected);
        if (lastAt) setStreamLastReceivedAt(lastAt);
      },
      onEvent: (ev) => {
        setLiveEvents((prev) => {
          if (prev.some((p) => String(p.id) === String(ev.id))) return prev;
          return [...prev, ev];
        });
        refreshSnapshot();
        void qc.invalidateQueries({ queryKey: queryKeys.home(identity?.workspace_id) });
        void qc.invalidateQueries({ queryKey: queryKeys.notificationsRoot() });
      },
      onSnapshotRefresh: refreshSnapshot,
    });
    return unsubscribe;
  }, [id, isActive, qc, identity?.workspace_id]);

  const cancelMutation = useMutation({
    mutationFn: () =>
      request(`/videos/${encodeURIComponent(id)}/cancel`, {
        method: "POST",
      }),
    onSuccess: () => {
      toast.info("Stopping video creation cleanly.");
      setCancelConfirmOpen(false);
      void qc.invalidateQueries({ queryKey: queryKeys.video(id) });
      void qc.invalidateQueries({ queryKey: queryKeys.videoProgress(id) });
      void qc.invalidateQueries({ queryKey: queryKeys.home(identity?.workspace_id) });
    },
    onError: (err) => {
      toast.error(presentError(err).explanation);
    },
  });

  const retryMutation = useMutation({
    mutationFn: () =>
      request(`/videos/${encodeURIComponent(id)}/retry`, {
        method: "POST",
      }),
    onSuccess: () => {
      toast.success("Retrying from last safe checkpoint.");
      void qc.invalidateQueries({ queryKey: queryKeys.video(id) });
      void qc.invalidateQueries({ queryKey: queryKeys.videoProgress(id) });
      void qc.invalidateQueries({ queryKey: queryKeys.home(identity?.workspace_id) });
    },
    onError: (err) => {
      toast.error(presentError(err).explanation);
    },
  });

  const continueMutation = useMutation({
    mutationFn: () => {
      const firstSess = video?.coding_continuation?.sessions?.[0];
      return request(`/videos/${encodeURIComponent(id)}/continue`, {
        method: "POST",
        body: {
          operation_id: firstSess?.operation_id ?? undefined,
          additional_budget_usd: firstSess?.minimum_additional_cents
            ? Number((firstSess.minimum_additional_cents / 100).toFixed(2))
            : 2,
        },
      });
    },
    onSuccess: () => {
      toast.success("Authorized additional budget to resume coding session.");
      void qc.invalidateQueries({ queryKey: queryKeys.video(id) });
      void qc.invalidateQueries({ queryKey: queryKeys.videoProgress(id) });
    },
    onError: (err) => {
      toast.error(presentError(err).explanation);
    },
  });

  const recoverDeliveriesMutation = useMutation({
    mutationFn: () =>
      request(`/jobs/${encodeURIComponent(id)}/deliveries/recover`, {
        method: "POST",
      }),
    onSuccess: () => {
      toast.success("Platform deliverables re-evaluated.");
      void qc.invalidateQueries({ queryKey: queryKeys.videoDeliveries(id) });
    },
    onError: (err) => {
      toast.error(presentError(err).explanation);
    },
  });

  const versions = video?.versions ?? [];
  const selectedVersion = useMemo(() => {
    if (versions.length === 0) return null;
    if (selectedVersionId) {
      const found = versions.find((v) => v.id === selectedVersionId);
      if (found) return found;
    }
    if (video?.active_version_id) {
      const active = versions.find((v) => v.id === video.active_version_id);
      if (active) return active;
    }
    return versions[0];
  }, [versions, selectedVersionId, video?.active_version_id]);

  const progress = progressQuery.data ?? video?.progress;
  const elapsedFromServer = useMemo(() => {
    if (!video) return null;
    if (!isActive && progress?.elapsed_seconds != null) {
      return progress.elapsed_seconds;
    }
    // Anchor strictly to server started timestamps; update smoothly using elapsed delta on active jobs
    const serverComputed = computeElapsedSeconds(video.created_at, progress?.as_of);
    const localComputed = computeElapsedSeconds(video.created_at, undefined, nowTickMs);
    return serverComputed ?? localComputed ?? progress?.elapsed_seconds ?? null;
  }, [video, isActive, progress?.elapsed_seconds, progress?.as_of, nowTickMs]);

  const combinedActivity = useMemo<ActivityEntry[]>(() => {
    const persisted = Array.isArray(eventsQuery.data) ? eventsQuery.data : [];
    const byId = new Map<string, JobEvent | StreamEventEnvelope>();
    for (const item of persisted) byId.set(String(item.id), item);
    for (const item of liveEvents) byId.set(String(item.id), item);
    return Array.from(byId.values())
      .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))
      .map((item) => {
        const det = (item.details && typeof item.details === "object"
          ? item.details
          : {}) as Record<string, unknown>;
        const pres = presentVideoStatus(item.status);
        return {
          id: String(item.id),
          title:
            (typeof det.display_title === "string" && det.display_title) ||
            pres.label,
          summary:
            (typeof det.summary === "string" && det.summary) ||
            item.message,
          occurredAt: item.created_at,
          phase: pres.shortLabel,
        };
      });
  }, [eventsQuery.data, liveEvents]);

  const usageTotalUsd = useMemo(() => {
    const recs = video?.usage ?? [];
    const priced = recs.filter((u) => u.amount != null);
    if (priced.length === 0) return null;
    return priced.reduce((acc, u) => acc + Number(u.amount ?? 0), 0);
  }, [video?.usage]);

  const handleRenameVideo = async (nextTitle: string) => {
    await renameVideo(id, nextTitle);
    toast.success("Video title updated.");
    void qc.invalidateQueries({ queryKey: queryKeys.video(id) });
    void qc.invalidateQueries({ queryKey: queryKeys.videosRoot() });
    void qc.invalidateQueries({ queryKey: queryKeys.home(identity?.workspace_id) });
    void qc.invalidateQueries({ queryKey: queryKeys.notificationsRoot() });
  };

  const copyId = async () => {
    try {
      await navigator.clipboard.writeText(id);
      toast.success("Video ID copied.");
    } catch {
      toast.info(`Video ID: ${id}`);
    }
  };

  if (videoQuery.isLoading) {
    return (
      <div className="space-y-6">
        <PageHeader title="Loading video" subtitle="Fetching latest production snapshot and artifacts." />
        <LoadingState variant="detail" label="Loading video production view" />
      </div>
    );
  }

  if (videoQuery.error || !video) {
    return (
      <div className="space-y-6">
        <PageHeader
          title="Video unavailable"
          actions={
            <Link to="/videos">
              <Button variant="outline">Back to My videos</Button>
            </Link>
          }
        />
        <ErrorState error={videoQuery.error ?? new Error("This video could not be loaded.")} onRetry={() => void videoQuery.refetch()} />
      </div>
    );
  }

  const displayTitle = video.display_title || video.title || video.topic || "Video production";
  const statusPres = presentVideoStatus(video.status);
  const canCancel =
    canProduce &&
    ACTIVE_PHASES.has(video.status) &&
    video.status !== "cancellation_requested";
  const canRetry =
    canProduce &&
    (video.status === "failed" || video.status === "blocked_external" || video.status === "blocked") &&
    Boolean(video.resume_status);

  const longWaitMinutes = elapsedFromServer != null ? Math.floor(elapsedFromServer / 60) : 0;
  const workerHealthy = progress?.worker?.healthy;
  const lastMeaningful = progress?.last_meaningful_event;
  const isLongWaitWithNoRecentEvent =
    isActive &&
    progress?.current_task?.started_at &&
    (computeElapsedSeconds(progress.current_task.started_at, progress.as_of) ?? 0) >= 120;
  const exceedsEmpiricalRange =
    Boolean(
      isActive &&
        progress?.estimate &&
        elapsedFromServer != null &&
        elapsedFromServer > progress.estimate.max_seconds
    );

  const selectedStyle =
    (video.config as { style_id?: string } | undefined)?.style_id;
  const latestThumb = safeMedia(video.thumbnail_url ?? undefined);
  const milestones = buildMilestones(video, progress);

  return (
    <div className="space-y-6">
      {/* Screen-reader live region ONLY for genuine status transitions */}
      <div className="sr-only" role="status" aria-live="polite">
        {statusAnnouncement}
      </div>

      <PageHeader
        eyebrow={
          <div className="flex flex-wrap items-center gap-2">
            {video.project_id ? (
              <Link
                to={`/projects/${video.project_id}`}
                className="inline-flex items-center gap-1 hover:text-[var(--color-primary)]"
              >
                <FolderKanban className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{video.project_name || "Project"}</span>
              </Link>
            ) : (
              <span>Standalone video</span>
            )}
            <span aria-hidden="true">·</span>
            <button
              type="button"
              onClick={() => void copyId()}
              className="inline-flex items-center gap-1 rounded-[4px] px-1 py-0.5 font-mono text-[11px] hover:bg-[var(--color-surface-muted)] cursor-pointer"
              title="Copy video production ID"
            >
              <span>ID {id.slice(0, 8)}</span>
              <Copy className="h-3 w-3" aria-hidden="true" />
            </button>
          </div>
        }
        title={
          <InlineRename
            value={displayTitle}
            onSave={handleRenameVideo}
            canEdit={canProduce}
            label="Rename video display title"
          />
        }
        meta={
          <div className="flex flex-wrap items-center gap-3">
            <StatusBadge status={video.status} />
            <span className="inline-flex items-center gap-1.5 text-[13px] text-[var(--color-text-muted)]">
              <Clock className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Started {formatDateTime(video.created_at)}</span>
            </span>
            {elapsedFromServer != null ? (
              <span className="tabular-nums text-[13px] font-medium text-[var(--color-text)]">
                Elapsed: {formatElapsed(elapsedFromServer)}
              </span>
            ) : null}
          </div>
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {canRetry ? (
              <Button
                variant="primary"
                onClick={() => retryMutation.mutate()}
                pending={retryMutation.isPending}
                pendingText="Retrying..."
              >
                <RefreshCw className="h-4 w-4" aria-hidden="true" />
                <span>Retry from checkpoint</span>
              </Button>
            ) : null}
            {canCancel ? (
              <Button
                variant="dangerOutline"
                onClick={() => setCancelConfirmOpen(true)}
                pending={cancelMutation.isPending}
              >
                <Ban className="h-4 w-4" aria-hidden="true" />
                <span>Stop video</span>
              </Button>
            ) : null}
            {video.status === "approved" && hasCapability(identity, "publish") ? (
              <Link to={`/publishing?job_id=${video.id}`}>
                <Button variant="primary">
                  <ArrowRight className="h-4 w-4" aria-hidden="true" />
                  <span>Go to publishing</span>
                </Button>
              </Link>
            ) : null}
          </div>
        }
      />

      {/* Action-first precedence: Failed / Blocked / Script Review / Ready for Review */}
      {video.status === "failed" || video.status === "blocked_external" || video.status === "blocked" ? (
        <div className="space-y-3">
          <ErrorState
            error={video.error_presentation ?? video.error ?? "Creation paused or stopped unexpectedly."}
            onRetry={canRetry ? () => retryMutation.mutate() : undefined}
            retrying={retryMutation.isPending}
          />
          {(video.coding_continuation?.sessions?.length ?? 0) > 0 && canProduce ? (
            <Surface className="flex flex-wrap items-center justify-between gap-3 border-[var(--color-border-warning)] bg-[var(--color-warning-soft)]">
              <div className="min-w-0">
                <p className="text-[14px] font-semibold text-[var(--color-warning-ink)]">
                  Video coding session reached its authorized session limit
                </p>
                <p className="text-[13px] text-[var(--color-text)]">
                  Your coding progress is saved. Authorize additional budget only if you want to continue from this checkpoint.
                </p>
              </div>
              <Button
                variant="primary"
                onClick={() => continueMutation.mutate()}
                pending={continueMutation.isPending}
                pendingText="Authorizing..."
              >
                Authorize continuation
              </Button>
            </Surface>
          ) : null}
        </div>
      ) : null}

      {video.status === "awaiting_plan_review" ? (
        <section id="creative-plan" aria-label="Script and creative plan review">
          <CreativePlanReviewPanel
            video={video}
            canProduce={canProduce}
            onReviewed={() => {
              void qc.invalidateQueries({ queryKey: queryKeys.video(id) });
              void qc.invalidateQueries({ queryKey: queryKeys.videoProgress(id) });
            }}
          />
        </section>
      ) : null}

      {selectedVersion &&
      (video.status === "awaiting_review" ||
        video.status === "approved" ||
        video.status === "scheduled" ||
        video.status === "publishing" ||
        video.status === "published") ? (
        <section id="version-review" aria-label="Rendered video review">
          <FinalReviewWorkspace
            video={video}
            versions={versions}
            selectedVersion={selectedVersion}
            onSelectVersion={setSelectedVersionId}
            deliveries={deliveriesQuery.data}
            accounts={accountsQuery.data}
            accountsLoading={accountsQuery.isLoading}
            accountsError={accountsQuery.error}
            user={identity}
            onActionComplete={() => {
              void qc.invalidateQueries({ queryKey: queryKeys.video(id) });
              void qc.invalidateQueries({ queryKey: queryKeys.home(identity?.workspace_id) });
            }}
            onRecoverDeliveries={() => recoverDeliveriesMutation.mutate()}
            recoveringDeliveries={recoverDeliveriesMutation.isPending}
          />
        </section>
      ) : null}

      {studioPreview ? (
        <Surface>
          <details>
            <summary className="cursor-pointer font-medium">Studio production preview</summary>
            <video className="mt-3 max-h-96 max-w-full rounded-md bg-black" controls preload="none" playsInline
              aria-label="Studio production preview"
              src={`/api/v1/videos/${encodeURIComponent(id)}/creative-artifacts/${encodeURIComponent(studioPreview.id)}/preview`} />
          </details>
        </Surface>
      ) : null}

      {/* Main 2/3 + 1/3 layout */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <CreativeDecisions applied={video.applied} id={id} canChoose={canProduce && video.status === "awaiting_plan_review"} />
          {/* Current-stage Hero + Truthful Progress Engine (prominent for active/blocked/stopped runs) */}
          {isActive ||
          video.status === "failed" ||
          video.status === "blocked_external" ||
          video.status === "blocked" ||
          video.status === "canceled" ? (
          <Surface padded="lg" className="space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex items-center gap-2 text-[12px] font-medium text-[var(--color-text-muted)]">
                  <span>Current state</span>
                  {progress?.queue?.position != null ? (
                    <Badge intent="neutral">Queue #{progress.queue.position}</Badge>
                  ) : null}
                </div>
                <h2 className="text-[20px] font-semibold text-[var(--color-text)]">
                  {progress?.current_task?.title ?? statusPres.label}
                </h2>
                <p className="text-[14px] leading-relaxed text-[var(--color-text-muted)]">
                  {progress?.current_task?.explanation ?? statusPres.summary}
                </p>
              </div>
            </div>

            {/* Real measurable unit progress ONLY when backend has completed & total numerator/denominator */}
            {progress?.units ? (
              <div className="space-y-1.5 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3">
                <div className="flex items-center justify-between text-[13px] font-medium">
                  <span>Stage progress</span>
                  <span className="tabular-nums text-[var(--color-text)]">
                    {progress.units.completed} of {progress.units.total} {progress.units.label}
                  </span>
                </div>
                <div
                  role="progressbar"
                  aria-valuenow={progress.units.completed}
                  aria-valuemin={0}
                  aria-valuemax={progress.units.total}
                  aria-label={`${progress.units.completed} of ${progress.units.total} ${progress.units.label}`}
                  className="h-2.5 w-full overflow-hidden rounded-[4px] bg-[var(--color-track-bg)]"
                >
                  <div
                    className="h-full bg-[var(--color-primary)] transition-opacity duration-300"
                    style={{
                      width: `${Math.min(
                        100,
                        progress.units.total > 0
                          ? Math.round((progress.units.completed / progress.units.total) * 100)
                          : 0
                      )}%`,
                    }}
                  />
                </div>
              </div>
            ) : null}

            {/* Last meaningful event vs Connection vs Worker Health (explicitly never conflated) */}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3">
                <div className="text-[12px] font-medium text-[var(--color-text-muted)]">
                  Latest milestone
                </div>
                <p className="mt-1 text-[13px] font-medium text-[var(--color-text)]">
                  {lastMeaningful?.title ?? "Waiting for first milestone"}
                </p>
                <p className="mt-0.5 line-clamp-2 text-[12px] text-[var(--color-text-muted)]">
                  {lastMeaningful?.summary ?? "Real step progress updates appear here when recorded."}
                </p>
                {lastMeaningful?.occurred_at ? (
                  <p className="mt-1 text-[11px] text-[var(--color-text-muted)]">
                    {formatRelativeTime(lastMeaningful.occurred_at)} ({formatDateTime(lastMeaningful.occurred_at)})
                  </p>
                ) : null}
              </div>

              <div className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3">
                <div className="text-[12px] font-medium text-[var(--color-text-muted)]">
                  Worker
                </div>
                <div className="mt-1 flex items-center gap-1.5 text-[13px] font-medium text-[var(--color-text)]">
                  {workerHealthy === true ? (
                    <>
                      <CheckCircle2 className="h-4 w-4 text-[var(--color-success)]" aria-hidden="true" />
                      <span>Active heartbeat</span>
                    </>
                  ) : workerHealthy === false ? (
                    <>
                      <AlertTriangle className="h-4 w-4 text-[var(--color-warning)]" aria-hidden="true" />
                      <span>Checking worker status</span>
                    </>
                  ) : (
                    <>
                      <Clock className="h-4 w-4 text-[var(--color-text-muted)]" aria-hidden="true" />
                      <span>{progress?.worker?.source === "queued_waiting" ? "Waiting in queue" : "Idle / finished"}</span>
                    </>
                  )}
                </div>
                <p className="mt-0.5 text-[12px] text-[var(--color-text-muted)]">
                  {progress?.worker?.last_heartbeat_at
                    ? `Worker check-in ${formatRelativeTime(progress.worker.last_heartbeat_at)}`
                    : isActive
                      ? "No active lease recorded yet."
                      : "No active background worker needed."}
                </p>
              </div>

              <div className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3">
                <div className="text-[12px] font-medium text-[var(--color-text-muted)]">
                  Live updates
                </div>
                <div className="mt-1 flex items-center gap-1.5 text-[13px] font-medium text-[var(--color-text)]">
                  {isActive ? (
                    streamConnected ? (
                      <>
                        <Wifi className="h-4 w-4 text-[var(--color-success)]" aria-hidden="true" />
                        <span>Live stream connected</span>
                      </>
                    ) : (
                      <>
                        <WifiOff className="h-4 w-4 text-[var(--color-warning)]" aria-hidden="true" />
                        <span>Reconnecting (polling backup)</span>
                      </>
                    )
                  ) : (
                    <>
                      <ShieldCheck className="h-4 w-4 text-[var(--color-text-muted)]" aria-hidden="true" />
                      <span>Snapshot synced</span>
                    </>
                  )}
                </div>
                <p className="mt-0.5 text-[12px] text-[var(--color-text-muted)]">
                  {streamLastReceivedAt
                    ? `Last ping ${formatRelativeTime(streamLastReceivedAt)}`
                    : `Synced ${formatDateTime(progress?.as_of ?? video.updated_at)}`}
                </p>
              </div>
            </div>

            {/* Honest long-wait / estimate disclosure without ever inventing % or fake ETAs */}
            {isActive ? (
              <div className="space-y-2 rounded-[8px] border border-[var(--color-border-info)] bg-[var(--color-info-soft)] p-3 text-[13px] text-[var(--color-info-ink)]">
                <div className="flex items-start gap-2">
                  <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                  <div className="space-y-1">
                    {workerHealthy === false ? (
                      <p className="font-medium">
                        We are checking whether the production service is still advancing this step cleanly.
                      </p>
                    ) : isLongWaitWithNoRecentEvent || longWaitMinutes >= 2 ? (
                      <p className="font-medium">
                        Still processing this step. Multi-scene builds can take several minutes between updates.
                      </p>
                    ) : (
                      <p className="font-medium">
                        You can leave this page. Production runs in the background and alerts you when review is ready.
                      </p>
                    )}

                    {progress?.estimate ? (
                      <p>
                        Typical window:{" "}
                        <strong className="font-semibold">
                          {formatDurationRange(progress.estimate.min_seconds, progress.estimate.max_seconds)}
                        </strong>{" "}
                        ({progress.estimate.confidence} confidence, {progress.estimate.sample_count} prior workspace videos
                        {exceedsEmpiricalRange ? ", slower than typical" : ""}).
                      </p>
                    ) : (
                      <p>
                        Estimated finish time is omitted until at least 5 comparable workspace runs finish.
                      </p>
                    )}
                  </div>
                </div>
              </div>
            ) : null}
          </Surface>
          ) : null}

          {/* Milestone timeline */}
          <Surface padded="lg">
            <SectionHeader
              title="Production milestones"
              description="Step-by-step progress across research, authoring, rendering, quality checks, and review."
            />
            <MilestoneTimeline items={milestones} />
          </Surface>

          {/* Lower details Tabs */}
          <Surface padded="lg">
            <Tabs value={activeTab} onValueChange={setActiveTab}>
              <TabsList aria-label="Production detail sections">
                <TabsTrigger value="overview">Overview</TabsTrigger>
                <TabsTrigger value="script">Script & scenes</TabsTrigger>
                <TabsTrigger value="versions">Versions ({versions.length})</TabsTrigger>
                <TabsTrigger value="activity">Activity ({combinedActivity.length})</TabsTrigger>
                {video.project_id && (selectedVersion || versions.length > 0) ? (
                  <TabsTrigger value="editor">AI Timeline Editor</TabsTrigger>
                ) : null}
                {isAdmin || hasCapability(identity, "produce") ? (
                  <TabsTrigger value="technical">Technical details</TabsTrigger>
                ) : null}
              </TabsList>

              <TabsContent value="overview" className="space-y-4">
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                  <div>
                    <h3 className="text-[13px] font-semibold text-[var(--color-text-muted)]">
                      Topic & prompt
                    </h3>
                    <p className="mt-1 whitespace-pre-wrap text-[14px] text-[var(--color-text)]">
                      {video.topic || video.brief || "Generated from workspace topic discovery."}
                    </p>
                  </div>
                  <div>
                    <h3 className="text-[13px] font-semibold text-[var(--color-text-muted)]">
                      Direction & notes
                    </h3>
                    <p className="mt-1 whitespace-pre-wrap text-[14px] text-[var(--color-text-muted)]">
                      {video.brief || "Using style defaults and workspace voice configuration."}
                    </p>
                  </div>
                </div>
              </TabsContent>

              <TabsContent value="script" className="space-y-4">
                {video.spec && Array.isArray(video.spec.scenes) && video.spec.scenes.length > 0 ? (
                  <div className="space-y-3">
                    {video.spec.hook ? (
                      <div className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3">
                        <div className="text-[12px] font-medium text-[var(--color-text-muted)]">Opening hook</div>
                        <p className="mt-1 text-[14px] font-medium text-[var(--color-text)]">{video.spec.hook}</p>
                      </div>
                    ) : null}
                    <div className="divide-y divide-[var(--color-border)] rounded-[10px] border border-[var(--color-border)]">
                      {video.spec.scenes.map((scene, idx) => (
                        <div key={scene.id || idx} className="space-y-1.5 p-4">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="text-[14px] font-semibold text-[var(--color-text)]">
                              Scene {idx + 1}: {scene.purpose || "Story beat"}
                            </span>
                            <span className="tabular-nums text-[12px] text-[var(--color-text-muted)]">
                              {scene.start_seconds}s to {scene.end_seconds}s
                            </span>
                          </div>
                          {scene.narration ? (
                            <p className="text-[14px] text-[var(--color-text)]">{scene.narration}</p>
                          ) : null}
                          {scene.visual_direction ? (
                            <p className="text-[13px] text-[var(--color-text-muted)]">
                              Visuals: {scene.visual_direction}
                            </p>
                          ) : null}
                        </div>
                      ))}
                    </div>
                  </div>
                ) : (
                  <EmptyState
                    compact
                    icon={<Sparkles className="h-5 w-5" aria-hidden="true" />}
                    title="Script is not generated yet"
                    description="Scenes and narration appear here as soon as the research and script step finishes."
                  />
                )}
              </TabsContent>

              <TabsContent value="versions" className="space-y-3">
                {versions.length === 0 ? (
                  <EmptyState
                    compact
                    icon={<Film className="h-5 w-5" aria-hidden="true" />}
                    title="No rendered versions yet"
                    description="Rendered MP4 outputs and their immutable checksums appear here when rendering completes."
                  />
                ) : (
                  <div className="divide-y divide-[var(--color-border)] rounded-[10px] border border-[var(--color-border)]">
                    {versions.map((ver) => {
                      const mp4 = ver.artifacts.find((a) => a.kind === "video" || a.mime?.startsWith("video/"));
                      const selected = selectedVersion?.id === ver.id;
                      return (
                        <div key={ver.id} className="flex flex-wrap items-center justify-between gap-3 p-4">
                          <div className="min-w-0 space-y-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="text-[15px] font-semibold text-[var(--color-text)]">
                                Version {ver.number}
                              </span>
                              {video.active_version_id === ver.id ? (
                                <Badge intent="brand">Current version</Badge>
                              ) : null}
                              <Badge intent="neutral">SHA {ver.sha256.slice(0, 12)}</Badge>
                            </div>
                            <p className="text-[12px] text-[var(--color-text-muted)]">
                              Rendered {formatDateTime(ver.created_at)}
                            </p>
                          </div>
                          <div className="flex flex-wrap items-center gap-2">
                            <Button
                              variant={selected ? "secondary" : "outline"}
                              size="sm"
                              onClick={() => setSelectedVersionId(ver.id)}
                            >
                              <Play className="h-3.5 w-3.5" aria-hidden="true" />
                              <span>{selected ? "Selected" : "Inspect"}</span>
                            </Button>
                            {mp4?.url ? (
                              <a
                                href={safeMedia(mp4.url)}
                                download={`video-${id.slice(0, 8)}-v${ver.number}.mp4`}
                                className="inline-flex h-9 items-center gap-1.5 rounded-[8px] border border-[var(--color-border-strong)] bg-[var(--color-surface)] px-3 text-[13px] font-medium hover:bg-[var(--color-surface-muted)]"
                              >
                                <Download className="h-3.5 w-3.5" aria-hidden="true" />
                                <span>Download MP4</span>
                              </a>
                            ) : null}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </TabsContent>

              <TabsContent value="activity">
                <ActivityStream items={combinedActivity} />
              </TabsContent>

              {video.project_id && (selectedVersion || versions.length > 0) ? (
                <TabsContent value="editor" className="space-y-3">
                  <div className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3 text-[13px] text-[var(--color-text-muted)]">
                    Adjust clips, audio offsets, and captions without mutating existing approved releases. Saving creates a new draft revision for fresh review.
                  </div>
                  <HybridEditorPanel
                    projectId={video.project_id}
                    jobId={id}
                    canProduce={canProduce}
                  />
                </TabsContent>
              ) : null}

              <TabsContent value="technical" className="space-y-4">
                {specialistRuns.length ? (
                  <div className="space-y-2">
                    <h3 className="text-sm font-semibold">Specialist request context</h3>
                    <ul className="space-y-1 text-sm">
                      {specialistRuns.map((agent) => agent.context_manifest ? (
                        <li key={agent.id}>
                          <span className="font-medium">{agent.agent_id.replaceAll("_", " ")}</span>
                          {" · "}{agent.context_manifest.estimated_input_tokens.toLocaleString()} estimated input tokens
                          {" · "}{agent.context_manifest.skill_count} skills
                          {" · "}{agent.context_manifest.media_count} media inputs
                        </li>
                      ) : null)}
                    </ul>
                  </div>
                ) : null}
                <DiagnosticsPanel
                  title="Job & production run records"
                  description="Raw server DTO, config, applied model choices, and LangGraph checkpoint metadata."
                  defaultOpen
                  data={{
                    job_id: video.id,
                    status: video.status,
                    resume_status: video.resume_status ?? null,
                    error: video.error ?? null,
                    progress,
                    run: runSummaryQuery.data ?? null,
                    config: video.config ?? null,
                    applied: video.applied ?? null,
                    reviews: video.reviews ?? [],
                    usage: video.usage ?? [],
                  }}
                />
              </TabsContent>
            </Tabs>
          </Surface>
        </div>

        {/* Right 1/3 Summary Sidebar */}
        <aside aria-label="Video settings and budget summary" className="space-y-4">
          <Surface padded="md" className="space-y-3">
            <h2 className="text-[15px] font-semibold text-[var(--color-text)]">Preview</h2>
            {latestThumb ? (
              <img
                src={latestThumb}
                alt={`Latest frame for ${displayTitle}`}
                className="aspect-video w-full rounded-[8px] border border-[var(--color-border)] bg-[var(--color-stage-dark)] object-contain"
              />
            ) : (
              <div className="flex aspect-video w-full flex-col items-center justify-center gap-1.5 rounded-[8px] border border-dashed border-[var(--color-border)] bg-[var(--color-surface-subtle)] text-center text-[var(--color-text-muted)]">
                <Film className="h-6 w-6 text-[var(--color-primary)]/70" aria-hidden="true" />
                <span className="text-[12px]">
                  {versions.length > 0 ? "Preview video player above" : "Rendered frame will appear here"}
                </span>
              </div>
            )}
          </Surface>

          <Surface padded="md" className="space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-[15px] font-semibold text-[var(--color-text)]">Your production settings</h2>
              <Wrench className="h-4 w-4 text-[var(--color-text-muted)]" aria-hidden="true" />
            </div>
            <dl className="space-y-2.5 text-[13px]">
              <div className="flex items-center justify-between gap-2">
                <dt className="text-[var(--color-text-muted)]">Visual style</dt>
                <dd className="font-medium text-[var(--color-text)]">
                  {presentStyleLabel(selectedStyle) || STYLE_LABELS.motion_graphics.label}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-2">
                <dt className="text-[var(--color-text-muted)]">Format</dt>
                <dd className="font-medium text-[var(--color-text)]">{video.aspect_ratio || "9:16"}</dd>
              </div>
              <div className="flex items-center justify-between gap-2">
                <dt className="text-[var(--color-text-muted)]">Research & script AI</dt>
                <dd className="font-medium text-[var(--color-text)] text-right">
                  {video.stage1_model || video.stage1_provider || "Workspace default"}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-2">
                <dt className="text-[var(--color-text-muted)]">Video coding engine</dt>
                <dd className="font-medium text-[var(--color-text)] text-right">
                  {video.stage2_model || video.stage2_provider || "Workspace default"}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-2 border-t border-[var(--color-border)] pt-2">
                <dt className="text-[var(--color-text-muted)]">Recorded charges</dt>
                <dd className="tabular-nums font-semibold text-[var(--color-text)]">
                  {usageTotalUsd != null ? formatUsd(usageTotalUsd) : isActive ? "Pending usage settlement" : "No priced charge"}
                </dd>
              </div>
            </dl>
          </Surface>

          {video.status === "approved" || video.status === "published" ? (
            <Surface padded="md" className="space-y-2 border-[var(--color-border-success)] bg-[var(--color-success-soft)]">
              <div className="flex items-center gap-2 text-[14px] font-semibold text-[var(--color-success-ink)]">
                <Activity className="h-4 w-4" aria-hidden="true" />
                <span>Release status</span>
              </div>
              <p className="text-[13px] text-[var(--color-text)]">
                {video.status === "published"
                  ? "This approved video has been published to its destination channel."
                  : "This video is approved and checksum-locked. Publish when ready or download the MP4."}
              </p>
              <Button
                variant="outline"
                size="sm"
                className="w-full bg-white"
                onClick={() => navigate(`/publishing?job_id=${video.id}`)}
              >
                Open Publishing
              </Button>
            </Surface>
          ) : null}
        </aside>
      </div>

      <ConfirmAction
        open={cancelConfirmOpen}
        onOpenChange={setCancelConfirmOpen}
        title="Stop this video?"
        description="Stopping sends a safe cancellation signal to active production workers and releases unused reserved budget."
        consequence="Any AI work already completed may still carry metered provider charges, and the stopped job will not finish automatically."
        confirmLabel="Yes, stop video"
        destructive
        pending={cancelMutation.isPending}
        onConfirm={() => cancelMutation.mutate()}
      />
    </div>
  );
}
