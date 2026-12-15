import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ArrowRight, CheckCircle2, Clock, Eye, FileText, Film, User } from "lucide-react";
import {
  listReviewQueue,
  request,
  type Identity,
  type JobDeliveriesResponse,
  type VideoSummary,
} from "../../lib/api-client";
import { hasCapability } from "../../lib/permissions";
import { queryKeys } from "../../lib/query-keys";
import { formatRelativeTime } from "../../lib/time";
import { Badge } from "../../design-system/components/Badge";
import { Button } from "../../design-system/components/Button";
import { Sheet, SheetContent } from "../../design-system/components/Sheet";
import { Surface } from "../../design-system/components/Surface";
import { SegmentedFilter } from "../../design-system/components/Tabs";
import { EmptyState } from "../../design-system/patterns/EmptyState";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { LoadingState } from "../../design-system/patterns/LoadingState";
import { PageHeader } from "../../design-system/patterns/PageHeader";
import { VideoThumbnail } from "../../design-system/patterns/VideoCard";
import { CreativePlanReviewPanel } from "./CreativePlanReviewPanel";
import { FinalReviewWorkspace } from "./FinalReviewWorkspace";

type ReviewFilterTab = "all" | "plan" | "final";

function useOptionalActor(propUser?: Identity | null): Identity | null {
  const qc = useQueryClient();
  const cached =
    propUser !== undefined
      ? propUser
      : qc.getQueryData<Identity>(queryKeys.me()) ??
        qc.getQueryData<Identity>(["studio", "/me"]) ??
        null;

  const meQuery = useQuery({
    queryKey: queryKeys.me(),
    queryFn: () => request<Identity>("/me"),
    enabled: propUser === undefined && cached === null,
    retry: false,
    staleTime: 60_000,
  });

  if (propUser !== undefined) return propUser;
  return cached ?? meQuery.data ?? null;
}

function InlineQuickReviewSheet({
  videoId,
  open,
  onOpenChange,
  actor,
}: {
  videoId: string | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  actor: Identity | null;
}) {
  const qc = useQueryClient();
  const [selectedVersionId, setSelectedVersionId] = useState<string>("");

  const videoQuery = useQuery({
    queryKey: queryKeys.video(videoId ?? ""),
    queryFn: () => request<VideoSummary>(`/videos/${encodeURIComponent(videoId ?? "")}`),
    enabled: open && Boolean(videoId),
  });

  const deliveriesQuery = useQuery({
    queryKey: queryKeys.videoDeliveries(videoId ?? ""),
    queryFn: () =>
      request<JobDeliveriesResponse>(`/videos/${encodeURIComponent(videoId ?? "")}/deliveries`),
    enabled: open && Boolean(videoId) && videoQuery.data?.status !== "awaiting_plan_review",
  });

  const video = videoQuery.data;
  const versions = video?.versions ?? [];
  const activeVersion =
    versions.find((v) => v.id === selectedVersionId) ??
    versions.find((v) => v.id === video?.active_version_id) ??
    versions[0];

  const handleReviewed = () => {
    void qc.invalidateQueries({ queryKey: queryKeys.reviewQueue() });
    onOpenChange(false);
  };

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent
        side="right"
        className="w-[min(96vw,880px)]"
        title={video?.display_title || "Review workspace"}
        description="Inspect and complete this review decision without leaving your queue."
      >
        {videoQuery.isPending ? <LoadingState variant="detail" /> : null}
        {videoQuery.error ? (
          <ErrorState error={videoQuery.error} onRetry={() => void videoQuery.refetch()} />
        ) : null}
        {video ? (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <Link
                to={`/videos/${encodeURIComponent(video.id)}#review`}
                className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-[var(--color-primary-ink)] hover:underline"
              >
                <span>Open full production workspace</span>
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </Link>
            </div>
            {video.status === "awaiting_plan_review" ? (
              <CreativePlanReviewPanel
                video={video}
                canProduce={hasCapability(actor, "produce")}
                onReviewed={handleReviewed}
              />
            ) : activeVersion ? (
              <FinalReviewWorkspace
                video={video}
                versions={versions}
                selectedVersion={activeVersion}
                onSelectVersion={setSelectedVersionId}
                deliveries={deliveriesQuery.data}
                user={actor}
                onActionComplete={handleReviewed}
              />
            ) : (
              <EmptyState
                compact
                title="Rendered version unavailable"
                description="Open the full video page to check production status."
              />
            )}
          </div>
        ) : null}
      </SheetContent>
    </Sheet>
  );
}

export function NeedsReviewPage({ user }: { user?: Identity | null } = {}) {
  const actor = useOptionalActor(user);
  const [filter, setFilter] = useState<ReviewFilterTab>("all");
  const [quickReviewId, setQuickReviewId] = useState<string | null>(null);

  const queueQuery = useQuery({
    queryKey: queryKeys.reviewQueue({ review_type: filter }),
    queryFn: () => listReviewQueue({ review_type: filter }),
    refetchInterval: 15_000,
  });

  const items = queueQuery.data?.data ?? [];
  const totalCount = queueQuery.data?.meta?.total ?? items.length;

  const emptyCopy =
    filter === "plan"
      ? {
          title: "No scripts waiting for review",
          description: "Videos configured for script review appear here once research and story drafting finish.",
        }
      : filter === "final"
        ? {
            title: "No rendered videos waiting for review",
            description: "Completed MP4 renders that pass automated quality checks will appear here for final approval.",
          }
        : {
            title: "Review queue is clear",
            description: "You have no scripts or finished videos awaiting a human decision right now.",
          };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Human review"
        title="Needs review"
        subtitle="Inspect scripts before visual creation and approve finished videos before download or release."
        meta={
          !queueQuery.isPending && !queueQuery.isError ? (
            <span>
              {totalCount} {totalCount === 1 ? "item" : "items"} waiting
            </span>
          ) : undefined
        }
      />

      <SegmentedFilter
        ariaLabel="Filter review queue"
        value={filter}
        options={[
          { value: "all", label: "All awaiting review" },
          { value: "plan", label: "Scripts to review" },
          { value: "final", label: "Videos to review" },
        ]}
        onChange={(next) => setFilter(next)}
      />

      {queueQuery.isPending ? <LoadingState variant="rows" count={4} label="Loading review queue" /> : null}

      {queueQuery.error ? (
        <ErrorState error={queueQuery.error} onRetry={() => void queueQuery.refetch()} />
      ) : null}

      {!queueQuery.isPending && !queueQuery.error && items.length === 0 ? (
        <EmptyState
          icon={<CheckCircle2 className="h-5 w-5" aria-hidden="true" />}
          title={emptyCopy.title}
          description={emptyCopy.description}
          action={
            <Link to="/videos">
              <Button variant="outline">Browse my videos</Button>
            </Link>
          }
          secondaryAction={
            hasCapability(actor, "produce") ? (
              <Link to="/create">
                <Button variant="primary">Create video</Button>
              </Link>
            ) : undefined
          }
        />
      ) : null}

      {items.length > 0 ? (
        <ul className="space-y-3" aria-label="Videos awaiting review">
          {items.map((item) => {
            const isPlan = item.review_type === "plan" || item.status === "awaiting_plan_review";
            const waitAnchor = item.last_event_at || item.updated_at || item.created_at;
            const destination = `/videos/${encodeURIComponent(item.id)}#review`;

            return (
              <li key={item.id}>
                <Surface
                  padded="sm"
                  className="flex flex-col gap-4 border-[var(--color-border)] transition-colors hover:border-[var(--color-border-strong)] sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="flex min-w-0 flex-1 flex-col gap-3 sm:flex-row sm:items-center">
                    <Link
                      to={destination}
                      className="block w-full shrink-0 overflow-hidden rounded-[8px] border border-[var(--color-border)] sm:w-44"
                    >
                      <VideoThumbnail
                        src={item.thumbnail_url}
                        alt={`Thumbnail for ${item.display_title}`}
                        aspectRatio={item.aspect_ratio}
                        durationSeconds={item.duration_seconds}
                        readyToPlay={Boolean(item.active_version_id)}
                      />
                    </Link>

                    <div className="min-w-0 flex-1 space-y-1.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge intent={isPlan ? "attention" : "brand"}>
                          {isPlan ? (
                            <FileText className="h-3.5 w-3.5" aria-hidden="true" />
                          ) : (
                            <Film className="h-3.5 w-3.5" aria-hidden="true" />
                          )}
                          <span>{isPlan ? "Review script" : "Review final video"}</span>
                        </Badge>
                        {item.latest_version_number ? (
                          <Badge intent="neutral">v{item.latest_version_number}</Badge>
                        ) : null}
                        {item.project_name ? (
                          <span className="truncate text-[12px] text-[var(--color-text-muted)]">
                            {item.project_name}
                          </span>
                        ) : null}
                      </div>

                      <Link
                        to={destination}
                        className="block rounded-[4px] focus-visible:outline-2 focus-visible:outline-[var(--color-focus)]"
                      >
                        <h2 className="truncate text-[17px] font-semibold text-[var(--color-text)] hover:text-[var(--color-primary)]">
                          {item.display_title || item.title || item.topic || "Untitled video"}
                        </h2>
                      </Link>

                      {item.last_event_summary ? (
                        <p className="line-clamp-1 text-[13px] text-[var(--color-text-muted)]">
                          {item.last_event_summary}
                        </p>
                      ) : null}

                      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[12px] text-[var(--color-text-muted)]">
                        <span className="inline-flex items-center gap-1">
                          <User className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>{item.creator_email || "Workspace creator"}</span>
                        </span>
                        <span className="inline-flex items-center gap-1">
                          <Clock className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Waiting since {formatRelativeTime(waitAnchor)}</span>
                        </span>
                      </div>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 sm:shrink-0">
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setQuickReviewId(item.id)}
                    >
                      <Eye className="h-4 w-4" aria-hidden="true" />
                      <span>Quick review</span>
                    </Button>
                    <Link to={destination}>
                      <Button variant="primary" size="sm">
                        <span>{isPlan ? "Review script" : "Review video"}</span>
                        <ArrowRight className="h-4 w-4" aria-hidden="true" />
                      </Button>
                    </Link>
                  </div>
                </Surface>
              </li>
            );
          })}
        </ul>
      ) : null}

      <InlineQuickReviewSheet
        videoId={quickReviewId}
        open={Boolean(quickReviewId)}
        onOpenChange={(open) => {
          if (!open) setQuickReviewId(null);
        }}
        actor={actor}
      />
    </div>
  );
}
