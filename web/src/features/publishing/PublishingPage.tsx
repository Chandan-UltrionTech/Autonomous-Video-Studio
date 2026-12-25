import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Calendar,
  CheckCircle2,
  Download,
  ExternalLink,
  Lock,
  Plug,
  RefreshCw,
  Send,
  ShieldCheck,
  Video,
} from "lucide-react";
import {
  listVideosPage,
  request,
  safeMedia,
  type Identity,
  type Job,
  type JobDeliveriesResponse,
  type VideoSummary,
} from "../../lib/api-client";
import { presentError } from "../../lib/error-messages";
import { hasCapability } from "../../lib/permissions";
import { queryKeys } from "../../lib/query-keys";
import { formatDateTime, formatRelativeTime, localTimezoneLabel } from "../../lib/time";
import { Badge } from "../../design-system/components/Badge";
import { Button } from "../../design-system/components/Button";
import { StatusBadge } from "../../design-system/components/StatusBadge";
import { Surface } from "../../design-system/components/Surface";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../../design-system/components/Tabs";
import { EmptyState } from "../../design-system/patterns/EmptyState";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { LoadingState } from "../../design-system/patterns/LoadingState";
import { PageHeader } from "../../design-system/patterns/PageHeader";
import { StatCard } from "../../design-system/patterns/StatCard";
import { VideoThumbnail } from "../../design-system/patterns/VideoCard";
import { PublisherComposer } from "./PublisherComposer";
import {
  accountDisplayName,
  isAttentionPublicationStatus,
  isScheduledOrInFlightStatus,
  OAUTH_ISSUE_MESSAGES,
  platformLabel,
  presentPublicationRowStatus,
  safeConfirmedPostUrl,
  validateOAuthRedirectUrl,
  type EnrichedAccount,
  type EnrichedPublication,
} from "./publishing-types";

export interface PublishingPageProps {
  user?: Identity;
}

export function PublishingPage({ user: propUser }: PublishingPageProps) {
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const tz = useMemo(() => localTimezoneLabel(), []);

  const preselectedJobId = params.get("job_id");
  const oauthPlatform = params.get("oauth_platform");
  const oauthError = params.get("oauth_error");
  const oauthResult = params.get("oauth_result");

  const [activeTab, setActiveTab] = useState<string>("ready");
  const [composerJobId, setComposerJobId] = useState<string | null>(preselectedJobId);
  const [composerOpen, setComposerOpen] = useState<boolean>(Boolean(preselectedJobId));
  const [downloadingJobId, setDownloadingJobId] = useState<string | null>(null);
  const [downloadError, setDownloadError] = useState<unknown>(null);
  const [reconcileNotice, setReconcileNotice] = useState<string | null>(null);
  const [reconcileError, setReconcileError] = useState<unknown>(null);
  const [reconcilingId, setReconcilingId] = useState<string | null>(null);

  // Resolve current actor if not explicitly passed as prop
  const meQuery = useQuery({
    queryKey: queryKeys.me(),
    queryFn: () => request<Identity>("/me"),
    enabled: !propUser,
    retry: false,
  });
  const actor = propUser ?? meQuery.data ?? null;
  const canPublish = hasCapability(actor, "publish");
  const isAdmin = hasCapability(actor, "admin");

  useEffect(() => {
    if (preselectedJobId) {
      setComposerJobId(preselectedJobId);
      setComposerOpen(true);
    }
  }, [preselectedJobId]);

  const handleComposerOpenChange = (nextOpen: boolean) => {
    setComposerOpen(nextOpen);
    if (!nextOpen && params.has("job_id")) {
      const next = new URLSearchParams(params);
      next.delete("job_id");
      setParams(next, { replace: true });
    }
  };

  const accountsQuery = useQuery({
    queryKey: queryKeys.accounts(),
    queryFn: () => request<EnrichedAccount[]>("/publish-accounts"),
  });

  const publicationsQuery = useQuery({
    queryKey: queryKeys.publications(),
    queryFn: () => request<EnrichedPublication[]>("/publications"),
    refetchInterval: (query) => {
      const rows = query.state.data ?? [];
      return rows.some((p) => isScheduledOrInFlightStatus(p.status)) ? 8_000 : false;
    },
  });

  const readyVideosQuery = useQuery({
    queryKey: queryKeys.videos({ status_group: "ready", limit: 50 }),
    queryFn: () => listVideosPage({ status_group: "ready", limit: 50 }),
  });

  const publishedVideosQuery = useQuery({
    queryKey: queryKeys.videos({ status_group: "published", limit: 50 }),
    queryFn: () => listVideosPage({ status_group: "published", limit: 50 }),
  });

  const accounts = accountsQuery.data ?? [];
  const readyAccounts = useMemo(
    () => accounts.filter((a) => (a.status ?? "").toLowerCase() === "ready"),
    [accounts]
  );

  const publications = publicationsQuery.data ?? [];
  const readyVideos = readyVideosQuery.data?.data ?? [];
  const publishedVideos = publishedVideosQuery.data?.data ?? [];

  // Map job_id -> VideoSummary for enriching publication rows with human titles & thumbnails
  const videoById = useMemo(() => {
    const map = new Map<string, VideoSummary>();
    for (const v of readyVideos) map.set(v.id, v);
    for (const v of publishedVideos) map.set(v.id, v);
    return map;
  }, [readyVideos, publishedVideos]);

  const accountById = useMemo(() => {
    const map = new Map<string, EnrichedAccount>();
    for (const a of accounts) map.set(a.id, a);
    return map;
  }, [accounts]);

  const scheduledAndInFlightPubs = useMemo(
    () => publications.filter((p) => isScheduledOrInFlightStatus(p.status)),
    [publications]
  );

  const confirmedPublishedPubs = useMemo(
    () => publications.filter((p) => (p.status ?? "").trim().toLowerCase() === "published"),
    [publications]
  );

  const attentionPubs = useMemo(
    () => publications.filter((p) => isAttentionPublicationStatus(p.status)),
    [publications]
  );

  // Videos in `published` status group that do not already have a publication row in confirmedPublishedPubs
  const fallbackPublishedVideos = useMemo(() => {
    const coveredJobIds = new Set(publications.map((p) => p.job_id).filter(Boolean));
    return publishedVideos.filter((v) => !coveredJobIds.has(v.id));
  }, [publications, publishedVideos]);

  const connectOAuthMutation = useMutation({
    mutationFn: async (platform: "youtube" | "instagram") => {
      const res = await request<{ authorization_url: string }>(`/publish-accounts/${platform}/connect`, {
        method: "POST",
      });
      const href = validateOAuthRedirectUrl(platform, res.authorization_url);
      window.location.assign(href);
    },
  });

  const reconcileMutation = useMutation({
    mutationFn: async (pub: EnrichedPublication) => {
      setReconcilingId(pub.id);
      setReconcileError(null);
      setReconcileNotice(null);
      if (pub.delivery_variant_id) {
        return request<EnrichedPublication>(
          `/deliveries/${encodeURIComponent(pub.delivery_variant_id)}/retry-publish`,
          { method: "POST" }
        );
      }
      return request<EnrichedPublication>(`/publications/${encodeURIComponent(pub.id)}/retry`, {
        method: "POST",
      });
    },
    onSuccess: async (updated) => {
      setReconcilingId(null);
      const nextStatus = presentPublicationRowStatus(updated?.status).label;
      setReconcileNotice(`Status reconciled: ${nextStatus}.`);
      await qc.invalidateQueries({ queryKey: queryKeys.publications() });
      await qc.invalidateQueries({ queryKey: queryKeys.videosRoot() });
    },
    onError: (err) => {
      setReconcilingId(null);
      setReconcileNotice(null);
      setReconcileError(err);
    },
  });

  const handleDownloadOfflineMp4 = async (videoId: string) => {
    setDownloadingJobId(videoId);
    setDownloadError(null);
    try {
      let downloadHref: string | undefined;
      try {
        const deliveries = await request<JobDeliveriesResponse>(
          `/videos/${encodeURIComponent(videoId)}/deliveries`
        );
        const firstVariant = deliveries.variants?.[0];
        downloadHref = safeMedia(firstVariant?.urls?.download ?? firstVariant?.download_url);
      } catch {
        // Fallback to active version video artifact below
      }
      if (!downloadHref) {
        const detail = await request<Job>(`/videos/${encodeURIComponent(videoId)}`);
        const ver =
          detail.versions?.find((v) => v.id === detail.active_version_id) ?? detail.versions?.[0];
        const art = ver?.artifacts?.find(
          (a) => ["rendered_video", "video", "mp4"].includes(a.kind) || a.mime === "video/mp4"
        );
        const raw = safeMedia(art?.url);
        if (raw) {
          downloadHref = `${raw}${raw.includes("?") ? "&" : "?"}download=true`;
        }
      }
      if (!downloadHref) {
        throw new Error("No downloadable MP4 file is available for this video yet.");
      }
      const anchor = document.createElement("a");
      anchor.href = downloadHref;
      anchor.download = "";
      document.body.appendChild(anchor);
      anchor.click();
      document.body.removeChild(anchor);
    } catch (err) {
      setDownloadError(err);
    } finally {
      setDownloadingJobId(null);
    }
  };

  const openComposerForJob = (jobId: string) => {
    setComposerJobId(jobId);
    setComposerOpen(true);
  };

  const oauthBannerLabel =
    oauthPlatform === "youtube" ? "YouTube" : oauthPlatform === "instagram" ? "Instagram" : null;

  const isInitialLoading =
    accountsQuery.isLoading || publicationsQuery.isLoading || readyVideosQuery.isLoading;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Release & distribution"
        title="Publishing"
        subtitle="Download approved MP4s offline or publish and schedule verified releases to your connected channels."
        actions={
          <Link to="/connections/social">
            <Button variant="outline" size="sm">
              <Plug className="h-4 w-4" aria-hidden="true" />
              <span>Manage channels</span>
            </Button>
          </Link>
        }
        meta={
          <span>
            Times shown in your local timezone: <strong className="text-[var(--color-text)]">{tz}</strong>
          </span>
        }
      />

      {Array.from(new Set(publications.filter(p => p.distribution).flatMap(p => p.job_id ? [p.job_id] : []))).map(jobId => {
        const rows = publications.filter(p => p.job_id === jobId && p.distribution);
        const completed = rows.filter(p => p.distribution?.overall_status === "published").length;
        return <section key={jobId} className="space-y-3">
          <h2 className="font-semibold">{videoById.get(jobId)?.title || "Video " + jobId.slice(0,8)} · {completed} of {rows.length} releases verified</h2>
          <div className="grid gap-3 md:grid-cols-2">
            {rows.map(pub => {
              const card = pub.distribution!;
              const action = card.next_safe_action;
              return <Surface key={pub.id} padded="md" className="space-y-2 break-words text-sm">
                <h3 className="font-semibold">{pub.platform} · {pub.account_name || pub.account_id}</h3>
                <p>{card.overall_status.replaceAll("_", " ")}</p>
                <p>Upload {card.upload_status} · Processing {card.processing_status}</p>
                <p>Thumbnail {card.thumbnail_status.replaceAll("_", " ")} · Metadata {card.metadata_status}</p>
                <p>Requested {card.requested_visibility || "unknown"} · Observed {card.observed_visibility || "unconfirmed"}</p>
                <p className="text-xs">Receipt {card.redacted_receipt.publication_id} · Remote ID {card.redacted_receipt.remote_post_id || "unconfirmed"}</p>
                {card.blocking_reason && <p>{card.blocking_reason}</p>}
                {action === "reconnect" ? <Link className="underline" to="/connections/social">Reconnect channel</Link> :
                  action && ["retry_thumbnail", "verify_existing", "resume_receipt", "retry_preflight"].includes(action) ?
                  <Button disabled={!canPublish || reconcileMutation.isPending} onClick={() => reconcileMutation.mutate(pub)}>
                    {action === "retry_thumbnail" ? "Retry thumbnail on existing video" : action === "verify_existing" ? "Verify existing post" : action === "retry_preflight" ? "Retry Instagram after reconnect" : "Resume from receipt"}
                  </Button> : action && <p>Next step · {action.replaceAll("_", " ")}</p>}
              </Surface>;
            })}
          </div>
        </section>;
      })}

      {/* OAuth callback notices */}
      {oauthBannerLabel && oauthError ? (
        <Surface
          role="alert"
          padded="sm"
          className="border-[var(--color-border-danger)] bg-[var(--color-danger-soft)] text-[14px] text-[var(--color-danger-ink)] flex items-start gap-2.5"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>
            {OAUTH_ISSUE_MESSAGES[oauthError] ??
              `${oauthBannerLabel} could not authorize the channel. Check OAuth configuration in Connections and try again.`}
          </span>
        </Surface>
      ) : null}

      {oauthBannerLabel && oauthResult === "authorized" ? (
        <Surface
          role="status"
          padded="sm"
          className="border-[var(--color-border-success)] bg-[var(--color-success-soft)] text-[14px] text-[var(--color-success-ink)] flex items-center gap-2.5"
        >
          <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span>
            {oauthBannerLabel} channel connected. You can now select it when preparing a release.
          </span>
        </Surface>
      ) : null}

      {connectOAuthMutation.error ? <ErrorState error={connectOAuthMutation.error} /> : null}
      {downloadError ? <ErrorState error={downloadError} /> : null}

      {/* Non-blocking Setup Banner when no connected publishing accounts */}
      {!accountsQuery.isLoading && !accountsQuery.error && readyAccounts.length === 0 ? (
        <Surface
          padded="md"
          className="border-[var(--color-border-info)] bg-[var(--color-info-soft)] flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"
        >
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <Badge intent="info">Optional channel setup</Badge>
              <h2 className="text-[15px] font-semibold text-[var(--color-info-ink)]">
                No social channels connected yet
              </h2>
            </div>
            <p className="text-[13px] text-[var(--color-text)] max-w-[68ch]">
              You can still create videos and download approved MP4 files for offline use anytime. Connect YouTube or
              Instagram when you are ready to publish or schedule directly.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2 shrink-0">
            {isAdmin ? (
              <>
                <Button
                  size="sm"
                  variant="outline"
                  className="bg-white"
                  pending={connectOAuthMutation.isPending && connectOAuthMutation.variables === "youtube"}
                  onClick={() => connectOAuthMutation.mutate("youtube")}
                >
                  <Plug className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Connect YouTube</span>
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  className="bg-white"
                  pending={connectOAuthMutation.isPending && connectOAuthMutation.variables === "instagram"}
                  onClick={() => connectOAuthMutation.mutate("instagram")}
                >
                  <Plug className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Connect Instagram</span>
                </Button>
              </>
            ) : null}
            <Link to="/connections/social">
              <Button size="sm" variant="primary">
                <span>Channel setup</span>
              </Button>
            </Link>
          </div>
        </Surface>
      ) : null}

      {/* Summary KPI strip */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard
          label="Ready to publish"
          value={readyVideos.length}
          detail="Approved & checksum-locked"
          intent={readyVideos.length > 0 ? "success" : "neutral"}
          icon={<ShieldCheck className="h-4 w-4" aria-hidden="true" />}
        />
        <StatCard
          label="Scheduled & in flight"
          value={scheduledAndInFlightPubs.length}
          detail={`Timezone: ${tz}`}
          intent={scheduledAndInFlightPubs.length > 0 ? "info" : "neutral"}
          icon={<Calendar className="h-4 w-4" aria-hidden="true" />}
        />
        <StatCard
          label="Published"
          value={confirmedPublishedPubs.length + fallbackPublishedVideos.length}
          detail="Confirmed live releases"
          intent="success"
          icon={<CheckCircle2 className="h-4 w-4" aria-hidden="true" />}
        />
        <StatCard
          label="Needs attention"
          value={attentionPubs.length}
          detail={attentionPubs.length > 0 ? "Safe reconciliation available" : "No delivery failures"}
          intent={attentionPubs.length > 0 ? "danger" : "neutral"}
          icon={<AlertTriangle className="h-4 w-4" aria-hidden="true" />}
        />
      </div>

      {isInitialLoading ? (
        <LoadingState variant="cards" count={3} label="Loading publishing workspace" />
      ) : (
        <Tabs value={activeTab} onValueChange={setActiveTab}>
          <TabsList aria-label="Publishing status views">
            <TabsTrigger value="ready">
              <span>Ready to publish</span>
              <Badge intent="neutral">{readyVideos.length}</Badge>
            </TabsTrigger>
            <TabsTrigger value="scheduled">
              <span>Scheduled</span>
              <Badge intent="neutral">{scheduledAndInFlightPubs.length}</Badge>
            </TabsTrigger>
            <TabsTrigger value="published">
              <span>Published</span>
              <Badge intent="neutral">{confirmedPublishedPubs.length + fallbackPublishedVideos.length}</Badge>
            </TabsTrigger>
            <TabsTrigger value="attention">
              <span>Needs attention</span>
              <Badge intent={attentionPubs.length > 0 ? "danger" : "neutral"}>{attentionPubs.length}</Badge>
            </TabsTrigger>
          </TabsList>

          {/* TAB 1: Ready to publish */}
          <TabsContent value="ready" className="space-y-4">
            {readyVideosQuery.error ? (
              <ErrorState error={readyVideosQuery.error} onRetry={() => void readyVideosQuery.refetch()} />
            ) : readyVideos.length === 0 ? (
              <EmptyState
                icon={<Video className="h-5 w-5" aria-hidden="true" />}
                title="No approved videos waiting to publish"
                description="Once a reviewer approves a rendered video version in Needs review, it appears here ready for offline MP4 export or channel release."
                action={
                  <Link to="/review">
                    <Button variant="primary" size="sm">
                      Open Needs review
                    </Button>
                  </Link>
                }
                secondaryAction={
                  <Link to="/create">
                    <Button variant="outline" size="sm">
                      Create video
                    </Button>
                  </Link>
                }
              />
            ) : (
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
                {readyVideos.map((video) => (
                  <Surface key={video.id} padded="none" className="flex flex-col overflow-hidden">
                    <VideoThumbnail
                      src={video.thumbnail_url}
                      alt={`Thumbnail for ${video.display_title}`}
                      aspectRatio={video.aspect_ratio}
                      durationSeconds={video.duration_seconds}
                      readyToPlay={Boolean(video.active_version_id)}
                    />
                    <div className="flex flex-1 flex-col justify-between gap-4 p-4">
                      <div className="space-y-2.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <StatusBadge status="approved" labelOverride="Approved — ready to publish" />
                          {video.latest_version_number ? (
                            <Badge intent="neutral">v{video.latest_version_number}</Badge>
                          ) : null}
                        </div>

                        <div>
                          <Link
                            to={`/videos/${encodeURIComponent(video.id)}`}
                            className="text-[15px] font-semibold text-[var(--color-text)] hover:text-[var(--color-primary)]"
                          >
                            {video.display_title}
                          </Link>
                          <p className="mt-0.5 text-[12px] text-[var(--color-text-muted)]">
                            {video.project_name ? `${video.project_name} · ` : ""}
                            Approved {formatRelativeTime(video.updated_at || video.created_at)}
                          </p>
                        </div>

                        <div className="flex items-center gap-1.5 rounded-[6px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] px-2.5 py-1.5 text-[12px] text-[var(--color-text-muted)]">
                          <Lock className="h-3.5 w-3.5 shrink-0 text-[var(--color-primary)]" aria-hidden="true" />
                          <span>SHA-256 locked version · Offline export &amp; release ready</span>
                        </div>
                      </div>

                      <div className="space-y-2 border-t border-[var(--color-border)] pt-3">
                        <div className="flex flex-wrap items-center gap-2">
                          <Button
                            variant="primary"
                            size="sm"
                            className="flex-1"
                            onClick={() => openComposerForJob(video.id)}
                          >
                            <Send className="h-3.5 w-3.5" aria-hidden="true" />
                            <span>Prepare release</span>
                          </Button>
                          <Button
                            variant="outline"
                            size="sm"
                            pending={downloadingJobId === video.id}
                            pendingText="Preparing..."
                            onClick={() => void handleDownloadOfflineMp4(video.id)}
                          >
                            <Download className="h-3.5 w-3.5" aria-hidden="true" />
                            <span>Download MP4</span>
                          </Button>
                        </div>
                        <p className="text-[11px] text-[var(--color-text-muted)]">
                          Download MP4 saves locally for offline use (does not post externally).
                        </p>
                      </div>
                    </div>
                  </Surface>
                ))}
              </div>
            )}
          </TabsContent>

          {/* TAB 2: Scheduled & in-flight */}
          <TabsContent value="scheduled" className="space-y-4">
            {publicationsQuery.error ? (
              <ErrorState error={publicationsQuery.error} onRetry={() => void publicationsQuery.refetch()} />
            ) : scheduledAndInFlightPubs.length === 0 ? (
              <EmptyState
                icon={<Calendar className="h-5 w-5" aria-hidden="true" />}
                title="No scheduled or active releases"
                description="Queue an approved video from Ready to publish to schedule a future release time or monitor an active upload."
                action={
                  readyVideos.length > 0 ? (
                    <Button variant="primary" size="sm" onClick={() => setActiveTab("ready")}>
                      View ready videos
                    </Button>
                  ) : undefined
                }
              />
            ) : (
              <Surface padded="none" className="divide-y divide-[var(--color-border)] overflow-hidden">
                {scheduledAndInFlightPubs.map((pub) => {
                  const statusPres = presentPublicationRowStatus(pub.status);
                  const account = pub.account_id ? accountById.get(pub.account_id) : undefined;
                  const linkedVideo = pub.job_id ? videoById.get(pub.job_id) : undefined;
                  const normalized = (pub.status ?? "").trim().toLowerCase();
                  const isAcceptedPending = normalized === "accepted_pending";

                  return (
                    <div
                      key={pub.id}
                      className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between"
                    >
                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <StatusBadge
                            status={normalized === "scheduled" ? "scheduled" : "publishing"}
                            labelOverride={statusPres.label}
                            intentOverride={statusPres.intent}
                          />
                          <Badge intent="neutral">
                            {platformLabel(pub.platform ?? account?.platform)} ·{" "}
                            {pub.account_name || accountDisplayName(account, pub.account_id)}
                          </Badge>
                        </div>

                        <div className="text-[15px] font-semibold text-[var(--color-text)]">
                          {pub.job_id ? (
                            <Link to={`/videos/${encodeURIComponent(pub.job_id)}`} className="hover:underline">
                              {linkedVideo?.display_title || `Video ${pub.job_id.slice(0, 8)}`}
                            </Link>
                          ) : (
                            <span>Release {pub.id.slice(0, 8)}</span>
                          )}
                        </div>

                        <p className="text-[13px] text-[var(--color-text-muted)]">
                          {pub.scheduled_at
                            ? `Scheduled for ${formatDateTime(pub.scheduled_at)} (${tz})`
                            : isAcceptedPending
                              ? "Upload accepted by platform; waiting for confirmed live post URL before marking Published."
                              : statusPres.detail}
                        </p>
                      </div>

                      <div className="flex flex-wrap items-center gap-2 shrink-0">
                        {pub.job_id ? (
                          <Button variant="outline" size="sm" onClick={() => openComposerForJob(pub.job_id!)}>
                            Inspect release
                          </Button>
                        ) : null}
                      </div>
                    </div>
                  );
                })}
              </Surface>
            )}
          </TabsContent>

          {/* TAB 3: Published */}
          <TabsContent value="published" className="space-y-4">
            {publicationsQuery.error ? (
              <ErrorState error={publicationsQuery.error} onRetry={() => void publicationsQuery.refetch()} />
            ) : confirmedPublishedPubs.length === 0 && fallbackPublishedVideos.length === 0 ? (
              <EmptyState
                icon={<CheckCircle2 className="h-5 w-5" aria-hidden="true" />}
                title="No confirmed published posts yet"
                description="Confirmed live links appear here only after the external platform verifies the published post."
              />
            ) : (
              <Surface padded="none" className="divide-y divide-[var(--color-border)] overflow-hidden">
                {confirmedPublishedPubs.map((pub) => {
                  const statusPres = presentPublicationRowStatus(pub.status);
                  const account = pub.account_id ? accountById.get(pub.account_id) : undefined;
                  const linkedVideo = pub.job_id ? videoById.get(pub.job_id) : undefined;
                  const confirmedUrl = safeConfirmedPostUrl(pub.status, pub.remote_url);

                  return (
                    <div
                      key={pub.id}
                      className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between"
                    >
                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <StatusBadge
                            status="published"
                            labelOverride={statusPres.label}
                            intentOverride={statusPres.intent}
                          />
                          <Badge intent="neutral">
                            {platformLabel(pub.platform ?? account?.platform)} ·{" "}
                            {pub.account_name || accountDisplayName(account, pub.account_id)}
                          </Badge>
                          {pub.remote_post_id ? (
                            <Badge intent="neutral" className="text-[11px]">
                              ID: {pub.remote_post_id}
                            </Badge>
                          ) : null}
                        </div>

                        <div className="text-[15px] font-semibold text-[var(--color-text)]">
                          {pub.job_id ? (
                            <Link to={`/videos/${encodeURIComponent(pub.job_id)}`} className="hover:underline">
                              {linkedVideo?.display_title || `Video ${pub.job_id.slice(0, 8)}`}
                            </Link>
                          ) : (
                            <span>Published release</span>
                          )}
                        </div>

                        <p className="text-[12px] text-[var(--color-text-muted)]">
                          {pub.created_at
                            ? `Published ${formatDateTime(pub.created_at)} (${tz})`
                            : "Confirmed live on destination channel"}
                        </p>
                      </div>

                      <div className="flex flex-wrap items-center gap-2 shrink-0">
                        {pub.job_id ? (
                          <Button
                            variant="outline"
                            size="sm"
                            pending={downloadingJobId === pub.job_id}
                            onClick={() => void handleDownloadOfflineMp4(pub.job_id!)}
                          >
                            <Download className="h-3.5 w-3.5" aria-hidden="true" />
                            <span>Download MP4</span>
                          </Button>
                        ) : null}
                        {confirmedUrl ? (
                          <a
                            href={confirmedUrl}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex h-9 items-center gap-1.5 rounded-[8px] border border-[var(--color-primary)] bg-[var(--color-primary)] px-3 text-[13px] font-medium text-white hover:bg-[var(--color-primary-hover)]"
                          >
                            <span>View live post</span>
                            <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                          </a>
                        ) : (
                          <Badge intent="info">Confirmed without public URL</Badge>
                        )}
                      </div>
                    </div>
                  );
                })}

                {fallbackPublishedVideos.map((vid) => {
                  const statusPres = presentPublicationRowStatus(vid.publication_status ?? vid.status);
                  const confirmedUrl = safeConfirmedPostUrl(
                    vid.publication_status ?? vid.status,
                    vid.publication_url
                  );
                  return (
                    <div
                      key={vid.id}
                      className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between"
                    >
                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <StatusBadge
                            status={vid.publication_status === "accepted_pending" ? "publishing" : "published"}
                            labelOverride={statusPres.label}
                            intentOverride={statusPres.intent}
                          />
                        </div>
                        <Link
                          to={`/videos/${encodeURIComponent(vid.id)}`}
                          className="text-[15px] font-semibold text-[var(--color-text)] hover:underline"
                        >
                          {vid.display_title}
                        </Link>
                        <p className="text-[12px] text-[var(--color-text-muted)]">
                          Updated {formatDateTime(vid.updated_at)} ({tz})
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-2 shrink-0">
                        <Button
                          variant="outline"
                          size="sm"
                          pending={downloadingJobId === vid.id}
                          onClick={() => void handleDownloadOfflineMp4(vid.id)}
                        >
                          <Download className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Download MP4</span>
                        </Button>
                        {confirmedUrl ? (
                          <a
                            href={confirmedUrl}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex h-9 items-center gap-1.5 rounded-[8px] border border-[var(--color-primary)] bg-[var(--color-primary)] px-3 text-[13px] font-medium text-white hover:bg-[var(--color-primary-hover)]"
                          >
                            <span>View live post</span>
                            <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                          </a>
                        ) : null}
                      </div>
                    </div>
                  );
                })}
              </Surface>
            )}
          </TabsContent>

          {/* TAB 4: Needs attention */}
          <TabsContent value="attention" className="space-y-4">
            {reconcileNotice ? (
              <Surface
                role="status"
                padded="sm"
                className="border-[var(--color-border-success)] bg-[var(--color-success-soft)] text-[13px] text-[var(--color-success-ink)] flex items-center gap-2"
              >
                <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{reconcileNotice}</span>
              </Surface>
            ) : null}
            {reconcileError ? <ErrorState error={reconcileError} /> : null}

            {publicationsQuery.error ? (
              <ErrorState error={publicationsQuery.error} onRetry={() => void publicationsQuery.refetch()} />
            ) : attentionPubs.length === 0 ? (
              <EmptyState
                icon={<CheckCircle2 className="h-5 w-5" aria-hidden="true" />}
                title="No deliveries need attention"
                description="Interrupted or unconfirmed channel uploads appear here with safe status reconciliation."
              />
            ) : (
              <div className="space-y-3">
                {attentionPubs.map((pub) => {
                  const statusPres = presentPublicationRowStatus(pub.status);
                  const account = pub.account_id ? accountById.get(pub.account_id) : undefined;
                  const linkedVideo = pub.job_id ? videoById.get(pub.job_id) : undefined;
                  const errInfo = presentError(pub.last_error ?? pub.error);
                  const isAmbiguous =
                    (pub.status ?? "").trim().toLowerCase() === "ambiguous" ||
                    (pub.status ?? "").trim().toLowerCase() === "needs_reconciliation";

                  return (
                    <Surface key={pub.id} padded="md" className="space-y-3">
                      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                        <div className="space-y-1.5">
                          <div className="flex flex-wrap items-center gap-2">
                            <StatusBadge
                              status={isAmbiguous ? "blocked" : "failed"}
                              labelOverride={statusPres.label}
                              intentOverride={statusPres.intent}
                            />
                            <Badge intent="neutral">
                              {platformLabel(pub.platform ?? account?.platform)} ·{" "}
                              {pub.account_name || accountDisplayName(account, pub.account_id)}
                            </Badge>
                            {pub.remote_post_id ? (
                              <Badge intent="info" className="text-[11px]">
                                Receipt: {pub.remote_post_id}
                              </Badge>
                            ) : null}
                          </div>

                          <div className="text-[15px] font-semibold text-[var(--color-text)]">
                            {pub.job_id ? (
                              <Link to={`/videos/${encodeURIComponent(pub.job_id)}`} className="hover:underline">
                                {linkedVideo?.display_title || `Video ${pub.job_id.slice(0, 8)}`}
                              </Link>
                            ) : (
                              <span>Publication {pub.id.slice(0, 8)}</span>
                            )}
                          </div>

                          <p className="text-[13px] text-[var(--color-text-muted)]">
                            {errInfo.explanation}
                          </p>
                          <p className="text-[12px] font-medium text-[var(--color-text-muted)]">
                            {isAmbiguous
                              ? "Do not submit a second publish — reconcile the existing upload receipt first to avoid duplicate posts."
                              : errInfo.nextAction}
                          </p>
                        </div>

                        <div className="flex flex-wrap items-center gap-2 shrink-0">
                          {pub.job_id ? (
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => openComposerForJob(pub.job_id!)}
                            >
                              Inspect release
                            </Button>
                          ) : null}
                          <Button
                            variant="primary"
                            size="sm"
                            disabled={!canPublish || (reconcileMutation.isPending && reconcilingId === pub.id)}
                            pending={reconcileMutation.isPending && reconcilingId === pub.id}
                            pendingText="Reconciling..."
                            onClick={() => reconcileMutation.mutate(pub)}
                          >
                            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                            <span>Reconcile status</span>
                          </Button>
                        </div>
                      </div>
                    </Surface>
                  );
                })}
              </div>
            )}
          </TabsContent>
        </Tabs>
      )}

      <PublisherComposer
        jobId={composerJobId}
        open={composerOpen}
        onOpenChange={handleComposerOpenChange}
        accounts={accounts}
        user={actor}
      />
    </div>
  );
}
