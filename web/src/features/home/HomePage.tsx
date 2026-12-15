import { useMemo } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Coins,
  Eye,
  Film,
  FolderKanban,
  Plus,
  RadioTower,
  ShieldAlert,
  Wrench,
} from "lucide-react";
import { toast } from "sonner";
import { useSession } from "../../app/providers";
import { Badge } from "../../design-system/components/Badge";
import { Button } from "../../design-system/components/Button";
import { StatusBadge } from "../../design-system/components/StatusBadge";
import { Surface } from "../../design-system/components/Surface";
import { EmptyState } from "../../design-system/patterns/EmptyState";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { LoadingState } from "../../design-system/patterns/LoadingState";
import { PageHeader } from "../../design-system/patterns/PageHeader";
import { SectionHeader } from "../../design-system/patterns/SectionHeader";
import { StatCard } from "../../design-system/patterns/StatCard";
import { VideoCard } from "../../design-system/patterns/VideoCard";
import {
  getHomeSummary,
  renameVideo,
  safeMedia,
  type ReadinessCheckItem,
  type VideoSummary,
} from "../../lib/api-client";
import { hasCapability } from "../../lib/permissions";
import { queryKeys } from "../../lib/query-keys";
import { presentVideoStatus } from "../../lib/status-presentation";
import {
  computeElapsedSeconds,
  formatElapsed,
  formatRelativeTime,
  formatUsd,
} from "../../lib/time";

function actionPriorityRank(status: string): number {
  switch (status) {
    case "awaiting_plan_review":
      return 0;
    case "awaiting_review":
      return 1;
    case "blocked_external":
    case "blocked":
    case "failed":
    case "rejected":
      return 2;
    case "approved":
      return 3;
    default:
      return 4;
  }
}

function actionDescriptor(video: VideoSummary): { label: string; to: string } {
  switch (video.status) {
    case "awaiting_plan_review":
      return {
        label: "Review script",
        to: `/videos/${encodeURIComponent(video.id)}#creative-plan`,
      };
    case "awaiting_review":
      return {
        label: "Review video",
        to: `/videos/${encodeURIComponent(video.id)}#version-review`,
      };
    case "blocked_external":
    case "blocked":
    case "failed":
    case "rejected":
      return {
        label: "Resolve issue",
        to: `/videos/${encodeURIComponent(video.id)}`,
      };
    case "approved":
      return {
        label: "Publish or download",
        to: `/videos/${encodeURIComponent(video.id)}`,
      };
    default: {
      const pres = presentVideoStatus(video.status);
      return {
        label: pres.nextActionLabel,
        to: `/videos/${encodeURIComponent(video.id)}`,
      };
    }
  }
}

function readinessLabel(check: ReadinessCheckItem): string {
  if (check.key === "research") return "Research AI";
  if (check.key === "video_creation") return "Video creation engine";
  return check.label;
}

function ActiveWorkRow({
  video,
  asOf,
}: {
  video: VideoSummary;
  asOf: string;
}) {
  const thumbSrc = safeMedia(video.thumbnail_url ?? undefined);
  const pres = presentVideoStatus(video.status);
  const elapsedSeconds = computeElapsedSeconds(video.created_at, asOf);
  const dest = `/videos/${encodeURIComponent(video.id)}`;

  return (
    <div className="flex flex-col gap-3 p-4 transition-colors hover:bg-[var(--color-surface-subtle)] sm:flex-row sm:items-center sm:justify-between">
      <div className="flex min-w-0 flex-1 items-start gap-3.5">
        <Link
          to={dest}
          aria-label={`Open ${video.display_title}`}
          className="relative flex h-14 w-24 shrink-0 items-center justify-center overflow-hidden rounded-[6px] border border-[var(--color-border)] bg-[var(--color-surface-muted)]"
        >
          {thumbSrc ? (
            <img
              src={thumbSrc}
              alt=""
              loading="lazy"
              className="h-full w-full object-cover"
            />
          ) : (
            <Film className="h-5 w-5 text-[var(--color-primary)]/70" aria-hidden="true" />
          )}
        </Link>

        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <Link
              to={dest}
              className="truncate text-[15px] font-semibold text-[var(--color-text)] hover:text-[var(--color-primary)]"
            >
              {video.display_title}
            </Link>
            <StatusBadge status={video.status} short />
          </div>

          <p className="line-clamp-1 text-[13px] text-[var(--color-text-muted)]">
            {video.last_event_summary || pres.summary}
          </p>

          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-[var(--color-text-muted)] tabular-nums">
            {video.project_name ? (
              <span className="truncate font-medium text-[var(--color-text-subtle)]">
                {video.project_name}
              </span>
            ) : null}
            <span>Updated {formatRelativeTime(video.last_event_at || video.updated_at)}</span>
            {elapsedSeconds != null ? <span>Elapsed {formatElapsed(elapsedSeconds)}</span> : null}
          </div>
        </div>
      </div>

      <Link to={dest} className="shrink-0 self-start sm:self-center">
        <Button variant="outline" size="sm">
          <span>Open</span>
          <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
        </Button>
      </Link>
    </div>
  );
}

export function HomePage() {
  const { identity } = useSession();
  const queryClient = useQueryClient();
  const canProduce = hasCapability(identity, "produce");

  const homeQuery = useQuery({
    queryKey: queryKeys.home(identity?.workspace_id),
    queryFn: () => getHomeSummary(),
    refetchInterval: (query) => {
      const data = query.state.data;
      if (!data) return false;
      return data.active_work.length > 0 || data.counts.creating > 0 ? 5_000 : 20_000;
    },
  });

  const renameMutation = useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) => renameVideo(id, title),
    onSuccess: () => {
      toast.success("Video title updated.");
      void queryClient.invalidateQueries({ queryKey: queryKeys.home(identity?.workspace_id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.videosRoot() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.projectsRoot() });
    },
  });

  const sortedNeedsAction = useMemo(() => {
    const list = homeQuery.data?.needs_action ?? [];
    return [...list].sort((a, b) => {
      const rankDiff = actionPriorityRank(a.status) - actionPriorityRank(b.status);
      if (rankDiff !== 0) return rankDiff;
      return Date.parse(b.updated_at || b.created_at) - Date.parse(a.updated_at || a.created_at);
    });
  }, [homeQuery.data?.needs_action]);

  const home = homeQuery.data;

  const requiredChecks = useMemo(() => {
    if (!home) return [];
    const req = home.readiness.checks.filter((check) => check.required);
    return req.filter(
      (check) =>
        check.key === "research" ||
        check.key === "video_creation" ||
        (check.key === "renderer" && check.status !== "ready")
    );
  }, [home]);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Your studio"
        subtitle="See active video productions, handle items awaiting your decision, and start new work."
        actions={
          canProduce ? (
            <Link to="/create">
              <Button variant="primary" size="md">
                <Plus className="h-4 w-4" aria-hidden="true" />
                <span>Create video</span>
              </Button>
            </Link>
          ) : undefined
        }
      />

      {homeQuery.isLoading ? (
        <LoadingState variant="detail" label="Loading studio overview" />
      ) : homeQuery.isError ? (
        <ErrorState
          error={homeQuery.error}
          onRetry={() => void homeQuery.refetch()}
          retrying={homeQuery.isFetching}
        />
      ) : home ? (
        <>
          {/* Top-fold studio summary metrics */}
          <section aria-label="Production overview" className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <StatCard
              label="Creating"
              value={home.counts.creating}
              detail={
                home.counts.creating === 1
                  ? "1 video currently in progress"
                  : `${home.counts.creating} videos currently in progress`
              }
              to="/videos?status_group=creating"
              intent="info"
              icon={<Film className="h-4 w-4" aria-hidden="true" />}
            />
            <StatCard
              label="Needs review"
              value={home.counts.needs_review}
              detail={
                home.counts.needs_review > 0
                  ? "Scripts or videos awaiting approval"
                  : "No pending reviews"
              }
              to="/review"
              intent={home.counts.needs_review > 0 ? "attention" : "neutral"}
              icon={<Eye className="h-4 w-4" aria-hidden="true" />}
            />
            <StatCard
              label="Needs attention"
              value={home.counts.needs_attention}
              detail={
                home.counts.needs_attention > 0
                  ? "Interrupted or blocked productions"
                  : "No blocked productions"
              }
              to="/videos?status_group=needs_attention"
              intent={home.counts.needs_attention > 0 ? "danger" : "neutral"}
              icon={<AlertTriangle className="h-4 w-4" aria-hidden="true" />}
            />
          </section>

          {/* Concise setup readiness banner focused strictly on required capabilities */}
          <Surface
            padded="sm"
            className={
              home.readiness.can_create_videos
                ? "border-[var(--color-border)] bg-[var(--color-surface)]"
                : "border-[#ebd1a1] bg-[var(--color-warning-soft)]"
            }
          >
            <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
              <div className="flex flex-wrap items-center gap-3">
                <div className="flex items-center gap-2">
                  {home.readiness.can_create_videos ? (
                    <CheckCircle2 className="h-4 w-4 shrink-0 text-[var(--color-success)]" aria-hidden="true" />
                  ) : (
                    <ShieldAlert className="h-4 w-4 shrink-0 text-[var(--color-warning-ink)]" aria-hidden="true" />
                  )}
                  <span className="text-[14px] font-semibold text-[var(--color-text)]">
                    {home.readiness.can_create_videos
                      ? "Core studio ready"
                      : "Required setup needed before creating videos"}
                  </span>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  {requiredChecks.map((check) => (
                    <Badge
                      key={check.key}
                      intent={check.status === "ready" ? "success" : "attention"}
                    >
                      <span>
                        {readinessLabel(check)}:{" "}
                        {check.status === "ready" ? "Ready" : "Connect required"}
                      </span>
                    </Badge>
                  ))}
                  <span className="text-[12px] text-[var(--color-text-muted)]">
                    Publishing channels optional
                  </span>
                </div>
              </div>

              {!home.readiness.can_create_videos ? (
                <Link to="/connections" className="shrink-0">
                  <Button variant="outline" size="sm" className="bg-white">
                    <Wrench className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Connect providers</span>
                  </Button>
                </Link>
              ) : null}
            </div>
          </Surface>

          {/* Main 2/3 + 1/3 layout */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            {/* Left ~2/3 main column */}
            <div className="space-y-6 lg:col-span-8">
              {/* Continue working / Active productions */}
              <section aria-labelledby="active-productions-heading">
                <SectionHeader
                  title="Active productions"
                  description="Continue working on videos currently being researched, coded, or rendered."
                  action={
                    home.active_work.length > 0 ? (
                      <Link
                        to="/videos?status_group=creating"
                        className="text-[13px] font-medium text-[var(--color-primary)] hover:underline"
                      >
                        View all creating
                      </Link>
                    ) : undefined
                  }
                />
                {home.active_work.length > 0 ? (
                  <Surface padded="none" className="divide-y divide-[var(--color-border)] overflow-hidden">
                    {home.active_work.map((video) => (
                      <ActiveWorkRow key={video.id} video={video} asOf={home.as_of} />
                    ))}
                  </Surface>
                ) : (
                  <EmptyState
                    compact
                    icon={<Film className="h-5 w-5" aria-hidden="true" />}
                    title="No active productions right now"
                    description="Start a brief to research verified sources, review your script, and render a new video."
                    action={
                      canProduce ? (
                        <Link to="/create">
                          <Button variant="primary" size="sm">
                            <Plus className="h-4 w-4" aria-hidden="true" />
                            <span>Create video</span>
                          </Button>
                        </Link>
                      ) : undefined
                    }
                  />
                )}
              </section>

              {/* Needs your action (rendered only when non-empty) */}
              {sortedNeedsAction.length > 0 ? (
                <section aria-labelledby="needs-action-heading">
                  <SectionHeader
                    title="Needs your action"
                    description="Items waiting for script approval, final video review, issue resolution, or release."
                    action={
                      <Link
                        to="/review"
                        className="text-[13px] font-medium text-[var(--color-primary)] hover:underline"
                      >
                        Open review queue
                      </Link>
                    }
                  />
                  <Surface padded="none" className="divide-y divide-[var(--color-border)] overflow-hidden">
                    {sortedNeedsAction.map((video) => {
                      const action = actionDescriptor(video);
                      const pres = presentVideoStatus(video.status);
                      return (
                        <div
                          key={video.id}
                          className="flex flex-col gap-3 p-4 transition-colors hover:bg-[var(--color-surface-subtle)] sm:flex-row sm:items-center sm:justify-between"
                        >
                          <div className="min-w-0 flex-1 space-y-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <Link
                                to={action.to}
                                className="truncate text-[15px] font-semibold text-[var(--color-text)] hover:text-[var(--color-primary)]"
                              >
                                {video.display_title}
                              </Link>
                              <StatusBadge status={video.status} short />
                            </div>
                            <p className="line-clamp-1 text-[13px] text-[var(--color-text-muted)]">
                              {video.error_presentation?.human_title ||
                                video.last_event_summary ||
                                pres.summary}
                            </p>
                            <div className="flex flex-wrap items-center gap-x-3 text-[12px] text-[var(--color-text-muted)]">
                              {video.project_name ? <span>{video.project_name}</span> : null}
                              <span>Updated {formatRelativeTime(video.updated_at || video.created_at)}</span>
                            </div>
                          </div>

                          <Link to={action.to} className="shrink-0 self-start sm:self-center">
                            <Button
                              variant={
                                video.status === "awaiting_plan_review" ||
                                video.status === "awaiting_review"
                                  ? "primary"
                                  : "outline"
                              }
                              size="sm"
                            >
                              <span>{action.label}</span>
                              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                            </Button>
                          </Link>
                        </div>
                      );
                    })}
                  </Surface>
                </section>
              ) : null}

              {/* Recent videos */}
              <section aria-labelledby="recent-videos-heading">
                <SectionHeader
                  title="Recent videos"
                  description="Latest productions in your workspace with cached thumbnails."
                  action={
                    <Link
                      to="/videos"
                      className="text-[13px] font-medium text-[var(--color-primary)] hover:underline"
                    >
                      All videos
                    </Link>
                  }
                />
                {home.recent_videos.length > 0 ? (
                  <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                    {home.recent_videos.slice(0, 6).map((video) => (
                      <VideoCard
                        key={video.id}
                        video={video}
                        canRename={canProduce}
                        onRename={async (id, nextTitle) => {
                          await renameMutation.mutateAsync({ id, title: nextTitle });
                        }}
                      />
                    ))}
                  </div>
                ) : (
                  <EmptyState
                    icon={<Film className="h-5 w-5" aria-hidden="true" />}
                    title="No videos created yet"
                    description="Create your first video brief to see rendered previews and version history here."
                    action={
                      canProduce ? (
                        <Link to="/create">
                          <Button variant="primary" size="sm">
                            <Plus className="h-4 w-4" aria-hidden="true" />
                            <span>Create video</span>
                          </Button>
                        </Link>
                      ) : undefined
                    }
                  />
                )}
              </section>
            </div>

            {/* Right ~1/3 sidebar */}
            <aside className="space-y-5 lg:col-span-4" aria-label="Studio sidebar details">
              {/* Compact Studio readiness */}
              <Surface padded="md" className="space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <h2 className="text-[15px] font-semibold text-[var(--color-text)]">
                    Studio readiness
                  </h2>
                  <Link
                    to="/connections"
                    className="text-[13px] font-medium text-[var(--color-primary)] hover:underline"
                  >
                    Manage
                  </Link>
                </div>

                <div className="divide-y divide-[var(--color-border)]">
                  {home.readiness.checks
                    .filter((c) => c.required)
                    .map((check) => (
                      <div
                        key={check.key}
                        className="flex items-center justify-between gap-2 py-2.5 first:pt-1 last:pb-1"
                      >
                        <div className="min-w-0">
                          <p className="text-[13px] font-medium text-[var(--color-text)]">
                            {readinessLabel(check)}
                          </p>
                          <p className="truncate text-[12px] text-[var(--color-text-muted)]">
                            {check.provider_label}
                          </p>
                        </div>
                        <Badge intent={check.status === "ready" ? "success" : "attention"}>
                          {check.status === "ready" ? "Ready" : "Required"}
                        </Badge>
                      </div>
                    ))}
                </div>

                <p className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] px-3 py-2 text-[12px] text-[var(--color-text-muted)]">
                  Publishing channels optional — download MP4 exports directly or connect channels when ready.
                </p>
              </Surface>

              {/* Conditional Autopilot summary card */}
              {home.autopilot ? (
                <Surface padded="md" className="space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <RadioTower className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
                      <h2 className="text-[15px] font-semibold text-[var(--color-text)]">
                        Autopilot
                      </h2>
                    </div>
                    <Link
                      to="/autopilot"
                      className="text-[13px] font-medium text-[var(--color-primary)] hover:underline"
                    >
                      Manage
                    </Link>
                  </div>
                  <div className="flex items-baseline justify-between gap-2">
                    <span className="tabular-nums text-[22px] font-semibold text-[var(--color-text)]">
                      {home.autopilot.active_rules}{" "}
                      <span className="text-[13px] font-normal text-[var(--color-text-muted)]">
                        / {home.autopilot.total_rules} active rules
                      </span>
                    </span>
                  </div>
                  <p className="text-[12px] text-[var(--color-text-muted)]">
                    Last run:{" "}
                    {home.autopilot.last_run_at
                      ? formatRelativeTime(home.autopilot.last_run_at)
                      : "No runs recorded yet"}
                  </p>
                </Surface>
              ) : null}

              {/* Admin-only Spending today card (strictly hidden when null / non-admin) */}
              {home.spending_today ? (
                <Surface padded="md" className="space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Coins className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
                      <h2 className="text-[15px] font-semibold text-[var(--color-text)]">
                        Spending today
                      </h2>
                    </div>
                    <Link
                      to="/usage"
                      className="text-[13px] font-medium text-[var(--color-primary)] hover:underline"
                    >
                      Usage &amp; costs
                    </Link>
                  </div>
                  <div className="flex items-baseline gap-2">
                    <span className="tabular-nums text-[24px] font-semibold tracking-[-0.02em] text-[var(--color-text)]">
                      {formatUsd(home.spending_today.amount_usd)}
                    </span>
                    <Badge intent="neutral">{home.spending_today.currency || "USD"}</Badge>
                  </div>
                  <p className="text-[12px] text-[var(--color-text-muted)]">
                    Provider-reported and observed spend · {home.spending_today.timezone} ({home.spending_today.date})
                  </p>
                </Surface>
              ) : null}

              {/* Recent projects compact list */}
              <Surface padded="md" className="space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <FolderKanban className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
                    <h2 className="text-[15px] font-semibold text-[var(--color-text)]">
                      Recent projects
                    </h2>
                  </div>
                  <Link
                    to="/projects"
                    className="text-[13px] font-medium text-[var(--color-primary)] hover:underline"
                  >
                    All projects
                  </Link>
                </div>

                {home.recent_projects.length > 0 ? (
                  <div className="divide-y divide-[var(--color-border)]">
                    {home.recent_projects.map((project) => (
                      <Link
                        key={project.id}
                        to={`/projects/${encodeURIComponent(project.id)}`}
                        className="flex items-center justify-between gap-3 py-2.5 first:pt-1 last:pb-1 hover:text-[var(--color-primary)]"
                      >
                        <div className="min-w-0">
                          <p className="truncate text-[14px] font-medium text-[var(--color-text)]">
                            {project.name}
                          </p>
                          <p className="text-[12px] text-[var(--color-text-muted)] tabular-nums">
                            {project.video_count}{" "}
                            {project.video_count === 1 ? "video" : "videos"} ·{" "}
                            {project.reference_count}{" "}
                            {project.reference_count === 1 ? "reference" : "references"}
                          </p>
                        </div>
                        <span className="shrink-0 text-[12px] text-[var(--color-text-muted)]">
                          {formatRelativeTime(
                            project.last_activity_at || project.updated_at || project.created_at
                          )}
                        </span>
                      </Link>
                    ))}
                  </div>
                ) : (
                  <p className="text-[13px] text-[var(--color-text-muted)]">
                    Saved projects will appear here once you organize briefs or references.
                  </p>
                )}
              </Surface>
            </aside>
          </div>
        </>
      ) : null}
    </div>
  );
}
