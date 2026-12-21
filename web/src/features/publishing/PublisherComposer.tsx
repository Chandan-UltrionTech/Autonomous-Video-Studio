import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Calendar,
  CheckCircle2,
  Download,
  ExternalLink,
  Film,
  Lock,
  Send,
  ShieldCheck,
} from "lucide-react";
import {
  createIdempotencyKey,
  request,
  safeMedia,
  type DeliveryVariant,
  type Identity,
  type Job,
  type JobDeliveriesResponse,
  type Review,
} from "../../lib/api-client";
import { hasCapability } from "../../lib/permissions";
import { presentProviderStatus } from "../../lib/status-presentation";
import { formatDateTime, localTimezoneLabel } from "../../lib/time";
import { queryKeys } from "../../lib/query-keys";
import { Badge } from "../../design-system/components/Badge";
import { Button } from "../../design-system/components/Button";
import { Input, SelectNative, Textarea } from "../../design-system/components/Input";
import { Sheet, SheetContent } from "../../design-system/components/Sheet";
import { StatusBadge } from "../../design-system/components/StatusBadge";
import { Surface } from "../../design-system/components/Surface";
import { ConfirmAction } from "../../design-system/patterns/ConfirmAction";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { FormField } from "../../design-system/patterns/FormField";
import { LoadingState } from "../../design-system/patterns/LoadingState";
import {
  accountDisplayName,
  formatBytes,
  isoToLocalDatetimeInput,
  localDatetimeInputToIso,
  platformLabel,
  surfaceLabel,
  type EnrichedAccount,
} from "./publishing-types";

export interface PublisherComposerProps {
  jobId: string | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  accounts: EnrichedAccount[];
  user?: Identity | null;
}

export function PublisherComposer({ jobId, open, onOpenChange, accounts, user }: PublisherComposerProps) {
  const qc = useQueryClient();
  const tz = useMemo(() => localTimezoneLabel(), []);
  const canPublish = hasCapability(user, "publish");
  const canProduce = hasCapability(user, "produce");
  const canReview = hasCapability(user, "review");

  const [selectedVariantId, setSelectedVariantId] = useState<string>("");
  const [accountId, setAccountId] = useState<string>("");
  const [title, setTitle] = useState<string>("");
  const [caption, setCaption] = useState<string>("");
  const [privacy, setPrivacy] = useState<string>("private");
  const [scheduleMode, setScheduleMode] = useState<"now" | "schedule">("now");
  const [scheduledLocal, setScheduledLocal] = useState<string>("");
  const [showSafeZone, setShowSafeZone] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [actionError, setActionError] = useState<unknown>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);

  const hydratedContextRef = useRef<string>("");
  const intentKeysRef = useRef(new Map<string, string>());

  const getIntentKey = (payload: unknown): string => {
    const signature = JSON.stringify(payload);
    let key = intentKeysRef.current.get(signature);
    if (!key) {
      key = createIdempotencyKey();
      intentKeysRef.current.set(signature, key);
    }
    return key;
  };

  const jobQuery = useQuery({
    queryKey: queryKeys.video(jobId ?? ""),
    queryFn: () => request<Job>(`/videos/${encodeURIComponent(jobId ?? "")}`),
    enabled: open && Boolean(jobId),
  });

  const deliveriesQuery = useQuery({
    queryKey: queryKeys.videoDeliveries(jobId ?? ""),
    queryFn: () => request<JobDeliveriesResponse>(`/videos/${encodeURIComponent(jobId ?? "")}/deliveries`),
    enabled: open && Boolean(jobId),
  });

  const job = jobQuery.data;
  const deliveries = deliveriesQuery.data;
  const variants = deliveries?.variants ?? [];

  const activeVersion = useMemo(() => {
    const versions = job?.versions ?? [];
    if (!versions.length) return undefined;
    return versions.find((v) => v.id === job?.active_version_id) ?? versions[0];
  }, [job?.versions, job?.active_version_id]);

  const activeVariant: DeliveryVariant | undefined = useMemo(() => {
    if (!variants.length) return undefined;
    return variants.find((v) => v.id === selectedVariantId) ?? variants[0];
  }, [variants, selectedVariantId]);

  const activeApproval: Review | undefined = useMemo(() => {
    if (!job?.reviews || !activeVersion) return undefined;
    return job.reviews.find(
      (r) => r.version_id === activeVersion.id && r.decision === "approve" && !r.revoked_at
    );
  }, [job?.reviews, activeVersion]);

  // Reset hydration key whenever composer closes or switches jobs
  useEffect(() => {
    if (!open) {
      hydratedContextRef.current = "";
      setActionError(null);
      setActionNotice(null);
      setConfirmOpen(false);
    }
  }, [open]);

  // Hydrate fields cleanly only when opening a new job/variant context — never wipe after user edits or failed requests.
  useEffect(() => {
    if (!open || !jobId || !job) return;
    const contextKey = `${jobId}:${activeVariant?.id ?? "version"}`;
    if (hydratedContextRef.current === contextKey) return;
    if (deliveriesQuery.isLoading && !deliveries) return;

    hydratedContextRef.current = contextKey;
    setActionError(null);
    setActionNotice(null);

    if (activeVariant) {
      setSelectedVariantId(activeVariant.id);
      const compatible = accounts.filter(
        (a) => (a.platform ?? a.provider)?.toLowerCase() === activeVariant.platform.toLowerCase()
      );
      const defaultAcc =
        activeVariant.account_id ??
        compatible.find((a) => a.status === "ready")?.id ??
        compatible[0]?.id ??
        "";
      setAccountId(defaultAcc);
      setTitle(activeVariant.metadata?.title ?? job.title ?? job.topic ?? "");
      setCaption(activeVariant.metadata?.caption ?? job.spec?.publishing?.suggested_caption ?? "");
      setPrivacy(
        activeVariant.metadata?.privacy ??
          (activeVariant.platform.toLowerCase() === "instagram" ? "public" : "private")
      );
      const sched = activeVariant.metadata?.scheduled_at;
      if (sched) {
        setScheduleMode("schedule");
        setScheduledLocal(isoToLocalDatetimeInput(sched));
      } else {
        setScheduleMode("now");
        setScheduledLocal("");
      }
      return;
    }

    const release = activeApproval?.release ?? activeVersion?.metadata;
    const defaultAcc =
      release?.account_ids?.[0] ??
      accounts.find((a) => a.status === "ready")?.id ??
      accounts[0]?.id ??
      "";
    setAccountId(defaultAcc);
    setTitle(release?.title ?? job.spec?.publishing?.suggested_title ?? job.title ?? job.topic ?? "");
    setCaption(release?.caption ?? job.spec?.publishing?.suggested_caption ?? "");
    setPrivacy(release?.privacy ?? "private");
    if (release?.scheduled_at) {
      setScheduleMode("schedule");
      setScheduledLocal(isoToLocalDatetimeInput(release.scheduled_at));
    } else {
      setScheduleMode("now");
      setScheduledLocal("");
    }
  }, [open, jobId, job, activeVariant, activeApproval, activeVersion, accounts, deliveries, deliveriesQuery.isLoading]);

  const handleSelectVariant = (nextId: string) => {
    setSelectedVariantId(nextId);
    hydratedContextRef.current = "";
  };

  // Determine compatible destination accounts for current variant or legacy release
  const targetPlatform = activeVariant?.platform?.toLowerCase() ?? null;
  const isLegacyExportProfile = targetPlatform === "legacy" || targetPlatform === "tiktok" || targetPlatform === "linkedin";
  const compatibleAccounts = useMemo(() => {
    if (!targetPlatform || targetPlatform === "legacy") return accounts;
    return accounts.filter((a) => (a.platform ?? a.provider)?.toLowerCase() === targetPlatform);
  }, [accounts, targetPlatform]);

  const selectedAccount = useMemo(
    () => accounts.find((a) => a.id === accountId),
    [accounts, accountId]
  );

  // Media preview & offline download URLs
  const versionVideoArtifact = useMemo(
    () =>
      activeVersion?.artifacts.find(
        (a) => ["rendered_video", "video", "mp4"].includes(a.kind) || a.mime === "video/mp4"
      ),
    [activeVersion]
  );
  const versionThumbArtifact = useMemo(
    () => activeVersion?.artifacts.find((a) => a.kind === "thumbnail" || a.mime?.startsWith("image/")),
    [activeVersion]
  );
  const versionCaptionArtifact = useMemo(
    () => activeVersion?.artifacts.find((a) => a.mime === "text/vtt" || a.url?.endsWith(".vtt")),
    [activeVersion]
  );

  const previewVideoUrl = safeMedia(
    activeVariant?.urls?.media ?? activeVariant?.preview_url ?? versionVideoArtifact?.url
  );
  const downloadMp4Url = (() => {
    const direct = safeMedia(activeVariant?.urls?.download ?? activeVariant?.download_url);
    if (direct) return direct;
    const raw = safeMedia(versionVideoArtifact?.url);
    if (!raw) return undefined;
    return `${raw}${raw.includes("?") ? "&" : "?"}download=true`;
  })();
  const coverUrl = safeMedia(
    activeVariant?.urls?.cover ?? activeVariant?.cover_url ?? versionThumbArtifact?.url ?? undefined
  );
  const captionsUrl = safeMedia(
    activeVariant?.urls?.captions ?? activeVariant?.captions_url ?? versionCaptionArtifact?.url ?? undefined
  );

  // Determine exact approval & metadata alignment
  const variantHasValidApproval = useMemo(() => {
    if (!activeVariant) return false;
    if (activeVariant.status !== "approved") return false;
    const validVarApproval = activeVariant.approvals?.some(
      (a) => a.decision === "approve" && !(a as { revoked_at?: string | null }).revoked_at
    );
    return Boolean(validVarApproval || activeVariant.status === "approved");
  }, [activeVariant]);

  const jobHasValidApproval = Boolean(job?.status === "approved" && activeVersion && activeApproval);

  const scheduledIso = scheduleMode === "schedule" ? localDatetimeInputToIso(scheduledLocal) : undefined;

  const variantMetadataDirty = useMemo(() => {
    if (!activeVariant) return false;
    const origTitle = activeVariant.metadata?.title ?? "";
    const origCaption = activeVariant.metadata?.caption ?? "";
    const origPrivacy = activeVariant.metadata?.privacy ?? "private";
    const origAccount = activeVariant.account_id ?? "";
    return (
      title.trim() !== origTitle.trim() ||
      caption.trim() !== origCaption.trim() ||
      privacy !== origPrivacy ||
      (accountId && origAccount && accountId !== origAccount)
    );
  }, [activeVariant, title, caption, privacy, accountId]);

  const variantScheduleDiffers = useMemo(() => {
    if (!activeVariant) return false;
    const origSched = activeVariant.metadata?.scheduled_at ?? null;
    const currentSched = scheduledIso ?? null;
    if (!origSched && !currentSched) return false;
    if (!origSched || !currentSched) return true;
    return Math.abs(Date.parse(origSched) - Date.parse(currentSched)) > 1000;
  }, [activeVariant, scheduledIso]);

  const legacyReleaseDiffers = useMemo(() => {
    if (activeVariant || !activeApproval?.release) return false;
    const rel = activeApproval.release;
    const origAccountOk = !accountId || (rel.account_ids ?? []).includes(accountId);
    const origSched = rel.scheduled_at ?? null;
    const currentSched = scheduledIso ?? null;
    const schedOk =
      (!origSched && !currentSched) ||
      (Boolean(origSched && currentSched) && Math.abs(Date.parse(origSched!) - Date.parse(currentSched!)) <= 1000);
    return (
      !origAccountOk ||
      !schedOk ||
      title.trim() !== (rel.title ?? "").trim() ||
      caption.trim() !== (rel.caption ?? "").trim() ||
      privacy !== (rel.privacy ?? "private")
    );
  }, [activeVariant, activeApproval, accountId, scheduledIso, title, caption, privacy]);

  const activeSha256 = activeVariant?.media_sha256 ?? activeVersion?.sha256 ?? null;
  const qaPassed = activeVariant ? Boolean(activeVariant.qa?.passed) : Boolean(activeVersion?.qa?.passed);
  const qaBlockers = useMemo(() => {
    const raw = activeVariant
      ? activeVariant.qa?.publication_blockers
      : (activeVersion?.qa?.publication_blockers as string[] | undefined);
    return Array.isArray(raw) ? raw.filter((item): item is string => typeof item === "string") : [];
  }, [activeVariant, activeVersion]);

  const isTargetApproved = activeVariant ? variantHasValidApproval : jobHasValidApproval;
  const approvalBlockedReason = useMemo(() => {
    if (!job || !activeVersion) return "No rendered video version is available yet.";
    if (qaBlockers.length > 0) return qaBlockers[0];
    if (!qaPassed) return "Media quality checks have not passed for this version.";
    if (isLegacyExportProfile) {
      return `${platformLabel(activeVariant?.platform)} uses offline MP4 export only. Download the MP4 below for manual upload.`;
    }
    if (!isTargetApproved) {
      return "Human approval is required (or prior approval was invalidated after changes). Approve this exact version before publishing.";
    }
    if (activeVariant && (variantMetadataDirty || variantScheduleDiffers)) {
      return "Release details or schedule changed from the approved snapshot. Save updates and re-approve before publishing.";
    }
    if (!activeVariant && legacyReleaseDiffers) {
      return "Title, caption, privacy, destination account, or schedule changed from your signed release approval. Re-approve in Needs review before publishing.";
    }
    if (!accountId || !selectedAccount || selectedAccount.status !== "ready") {
      return "Select a verified connected publishing account before releasing.";
    }
    if (scheduleMode === "schedule" && !scheduledIso) {
      return "Choose a valid future local date and time to schedule this release.";
    }
    return null;
  }, [
    job,
    activeVersion,
    qaBlockers,
    qaPassed,
    isLegacyExportProfile,
    activeVariant,
    isTargetApproved,
    variantMetadataDirty,
    variantScheduleDiffers,
    legacyReleaseDiffers,
    accountId,
    selectedAccount,
    scheduleMode,
    scheduledIso,
  ]);

  const saveMetadataMutation = useMutation({
    mutationFn: async () => {
      if (!activeVariant) throw new Error("No deliverable variant selected.");
      const metadataPayload: Record<string, unknown> = {
        title: title.trim(),
        caption: caption.trim(),
        privacy,
        scheduled_at: scheduledIso ?? null,
      };
      return request<DeliveryVariant>(`/deliveries/${encodeURIComponent(activeVariant.id)}/metadata`, {
        method: "PATCH",
        body: {
          metadata: metadataPayload,
          account_id: accountId || null,
        },
      });
    },
    onSuccess: async () => {
      setActionError(null);
      setActionNotice("Release metadata saved. Any prior approval for this deliverable was invalidated and must be re-approved.");
      await qc.invalidateQueries({ queryKey: queryKeys.videoDeliveries(jobId ?? "") });
      await qc.invalidateQueries({ queryKey: queryKeys.video(jobId ?? "") });
    },
    onError: (err) => {
      setActionNotice(null);
      setActionError(err);
    },
  });

  const approveVariantMutation = useMutation({
    mutationFn: async () => {
      if (!activeVariant) throw new Error("No deliverable variant selected.");
      const body = {
        asset_hash: activeVariant.media_sha256,
        metadata_sha256: activeVariant.metadata_sha256,
        account_id: accountId || activeVariant.account_id || undefined,
        scheduled_at: scheduledIso,
        confirm_publish_policy: true,
        comments: `Approved ${activeVariant.platform} ${activeVariant.surface} in Publishing`,
      };
      return request(`/deliveries/${encodeURIComponent(activeVariant.id)}/approve`, {
        method: "POST",
        body,
        idempotencyKey: getIntentKey({ op: "approve-variant", id: activeVariant.id, body }),
      });
    },
    onSuccess: async () => {
      setActionError(null);
      setActionNotice("Deliverable approved and cryptographically locked for publishing.");
      await qc.invalidateQueries({ queryKey: queryKeys.videoDeliveries(jobId ?? "") });
      await qc.invalidateQueries({ queryKey: queryKeys.video(jobId ?? "") });
      await qc.invalidateQueries({ queryKey: queryKeys.videosRoot() });
    },
    onError: (err) => {
      setActionNotice(null);
      setActionError(err);
    },
  });

  const publishMutation = useMutation({
    mutationFn: async () => {
      if (!job) throw new Error("Video job is not loaded.");
      if (activeVariant && !isLegacyExportProfile) {
        const body = {
          account_id: accountId || activeVariant.account_id || undefined,
          scheduled_at: scheduledIso,
        };
        return request(`/deliveries/${encodeURIComponent(activeVariant.id)}/publish`, {
          method: "POST",
          body,
          idempotencyKey: getIntentKey({
            op: "publish-variant",
            id: activeVariant.id,
            sha: activeVariant.media_sha256,
            meta: activeVariant.metadata_sha256,
            body,
          }),
        });
      }
      const body = {
        job_id: job.id,
        account_id: accountId,
        scheduled_at: scheduledIso,
      };
      return request("/publications", {
        method: "POST",
        body,
        idempotencyKey: getIntentKey({
          op: "publish-job",
          jobId: job.id,
          sha: activeVersion?.sha256,
          body,
        }),
      });
    },
    onSuccess: async () => {
      setConfirmOpen(false);
      setActionError(null);
      setActionNotice(
        scheduleMode === "schedule" && scheduledIso
          ? `Scheduled for ${formatDateTime(scheduledIso)} (${tz}).`
          : "Release queued. Monitor confirmation status in Scheduled / Published."
      );
      await qc.invalidateQueries({ queryKey: queryKeys.publications() });
      await qc.invalidateQueries({ queryKey: queryKeys.videosRoot() });
      if (jobId) {
        await qc.invalidateQueries({ queryKey: queryKeys.videoDeliveries(jobId) });
        await qc.invalidateQueries({ queryKey: queryKeys.video(jobId) });
      }
    },
    onError: (err) => {
      setConfirmOpen(false);
      setActionNotice(null);
      setActionError(err);
    },
  });

  const sz = activeVariant?.safe_zone_rules;
  const confirmTargetLabel = selectedAccount
    ? `${platformLabel(selectedAccount.platform ?? selectedAccount.provider)} (${accountDisplayName(selectedAccount)})`
    : "selected channel";

  return (
    <>
      <Sheet open={open} onOpenChange={onOpenChange}>
        <SheetContent
          side="right"
          className="sm:w-[min(94vw,680px)]"
          title={((job as { display_title?: string } | undefined)?.display_title) || job?.title || job?.topic || "Prepare release"}
          description="Verify immutable approval checksum, download offline MP4, or schedule external channel publishing."
        >
          {!jobId ? null : jobQuery.isLoading ? (
            <LoadingState variant="detail" label="Loading video release details" />
          ) : jobQuery.error ? (
            <ErrorState error={jobQuery.error} onRetry={() => void jobQuery.refetch()} />
          ) : job ? (
            <div className="space-y-5">
              {/* Video preview & safe-zone */}
              <Surface padded="none" className="overflow-hidden bg-[var(--color-stage-dark)]">
                {previewVideoUrl ? (
                  <div className="relative flex items-center justify-center bg-[var(--color-stage-dark)] p-3">
                    <div className="relative max-h-[340px] w-full flex justify-center">
                      <video
                        controls
                        playsInline
                        preload="metadata"
                        poster={coverUrl}
                        src={previewVideoUrl}
                        aria-label={`Release preview for ${((job as { display_title?: string }).display_title) || job.topic}`}
                        className="max-h-[320px] w-auto rounded-[6px] bg-black"
                      >
                        {captionsUrl ? (
                          <track kind="captions" src={captionsUrl} srcLang={job.config?.language ?? "en"} label="Captions" />
                        ) : null}
                      </video>
                      {showSafeZone && sz ? (
                        <div
                          aria-label="Platform safe-zone guide"
                          className="pointer-events-none absolute inset-0 border-2 border-dashed border-sky-300/70"
                        >
                          <div
                            className="absolute border-2 border-dashed border-sky-400 bg-sky-400/10"
                            style={{
                              top: `${sz.top_pct ?? 12}%`,
                              bottom: `${sz.bottom_pct ?? 20}%`,
                              left: `${sz.left_pct ?? 6}%`,
                              right: `${sz.right_pct ?? 12}%`,
                            }}
                          />
                        </div>
                      ) : null}
                    </div>
                  </div>
                ) : (
                  <div className="flex h-44 flex-col items-center justify-center gap-2 text-white/80">
                    <Film className="h-6 w-6" aria-hidden="true" />
                    <span className="text-[13px]">Video preview unavailable</span>
                  </div>
                )}

                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--color-border)] bg-[var(--color-surface)] px-4 py-3 text-[13px]">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge
                      status={isTargetApproved ? "approved" : job.status}
                      labelOverride={isTargetApproved ? "Approved — ready to publish" : undefined}
                    />
                    {activeVersion ? <Badge intent="neutral">Version v{activeVersion.number}</Badge> : null}
                    {activeVariant ? (
                      <Badge intent="info">
                        {activeVariant.width}×{activeVariant.height} · {activeVariant.fps} fps ·{" "}
                        {formatBytes(activeVariant.file_size)}
                      </Badge>
                    ) : null}
                  </div>
                  {sz ? (
                    <label className="flex cursor-pointer items-center gap-1.5 text-[12px] font-medium text-[var(--color-text-muted)]">
                      <input
                        type="checkbox"
                        checked={showSafeZone}
                        onChange={(e) => setShowSafeZone(e.target.checked)}
                        className="h-4 w-4 rounded-[4px] accent-[var(--color-primary)]"
                      />
                      <span>Safe-zone guide</span>
                    </label>
                  ) : null}
                </div>
              </Surface>

              {/* Immutable Checksum & Offline Export */}
              <Surface muted padded="sm" className="space-y-3">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0 space-y-1">
                    <div className="flex items-center gap-1.5 text-[13px] font-semibold text-[var(--color-text)]">
                      <Lock className="h-3.5 w-3.5 text-[var(--color-primary)]" aria-hidden="true" />
                      <span>Immutable version lock (SHA-256)</span>
                    </div>
                    <p className="break-all font-mono text-[11px] text-[var(--color-text-muted)]">
                      {activeSha256 ?? "Pending rendered digest"}
                    </p>
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--color-border)] pt-3">
                  <div className="text-[12px] text-[var(--color-text-muted)]">
                    <strong className="text-[var(--color-text)]">Offline MP4 export:</strong> Saves the approved video
                    file locally without posting to any social account.
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    {downloadMp4Url ? (
                      <a
                        href={downloadMp4Url}
                        download
                        className="inline-flex h-9 items-center gap-1.5 rounded-[8px] border border-[var(--color-border-strong)] bg-[var(--color-surface)] px-3 text-[13px] font-medium text-[var(--color-text)] hover:bg-[var(--color-surface-subtle)]"
                      >
                        <Download className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>Download MP4 (offline)</span>
                      </a>
                    ) : (
                      <Button variant="outline" size="sm" disabled>
                        <Download className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>MP4 unavailable</span>
                      </Button>
                    )}
                    {coverUrl ? (
                      <a
                        href={`${coverUrl}${coverUrl.includes("?") ? "&" : "?"}download=true`}
                        download
                        className="inline-flex h-9 items-center gap-1.5 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-[12px] font-medium text-[var(--color-text-muted)] hover:text-[var(--color-text)]"
                      >
                        <span>Cover JPG</span>
                      </a>
                    ) : null}
                    {captionsUrl ? (
                      <a
                        href={`${captionsUrl}${captionsUrl.includes("?") ? "&" : "?"}download=true`}
                        download
                        className="inline-flex h-9 items-center gap-1.5 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-[12px] font-medium text-[var(--color-text-muted)] hover:text-[var(--color-text)]"
                      >
                        <span>Captions VTT</span>
                      </a>
                    ) : null}
                  </div>
                </div>
              </Surface>

              {/* Deliverable target selector when multi-platform variants exist */}
              {variants.length > 0 ? (
                <FormField label="Target deliverable format" helper="Each target uses platform-verified framing and encoding.">
                  {({ id }) => (
                    <SelectNative
                      id={id}
                      value={activeVariant?.id ?? ""}
                      onChange={(e) => handleSelectVariant(e.target.value)}
                    >
                      {variants.map((v) => (
                        <option key={v.id} value={v.id}>
                          {platformLabel(v.platform)} {surfaceLabel(v.surface)} ({v.width}×{v.height} ·{" "}
                          {v.status === "approved" ? "Approved" : v.status.replace(/_/g, " ")})
                        </option>
                      ))}
                    </SelectNative>
                  )}
                </FormField>
              ) : null}

              {/* Platform format / transformation notes */}
              {activeVariant ? (
                <Surface padded="sm" className="border-[var(--color-border)] bg-[var(--color-surface-subtle)] space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge intent="brand">
                      {platformLabel(activeVariant.platform)} {surfaceLabel(activeVariant.surface)}
                    </Badge>
                    <Badge intent="neutral">
                      Adaptation: {activeVariant.adaptation_strategy.replace(/_/g, " ")}
                    </Badge>
                    {activeVariant.qa?.faststart ? <Badge intent="success">Faststart MP4</Badge> : null}
                  </div>
                  {sz?.guidance ? (
                    <p className="text-[12px] text-[var(--color-text-muted)]">{sz.guidance}</p>
                  ) : null}
                  {activeVariant.platform.toLowerCase() === "instagram" ? (
                    <p className="text-[12px] text-[var(--color-text-muted)]">
                      Instagram Reels requires public visibility and an eligible Business or Creator account.
                    </p>
                  ) : null}
                </Surface>
              ) : null}

              {/* Approval Warning when unapproved or stale */}
              {!isTargetApproved && !isLegacyExportProfile ? (
                <Surface
                  role="alert"
                  padded="sm"
                  className="border-[var(--color-border-warning)] bg-[var(--color-warning-soft)] space-y-2"
                >
                  <div className="flex items-start gap-2.5">
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[var(--color-warning-ink)]" aria-hidden="true" />
                    <div className="space-y-1 text-[13px]">
                      <p className="font-semibold text-[var(--color-warning-ink)]">
                        Human approval required before external publishing
                      </p>
                      <p className="text-[var(--color-text)]">
                        This video version or deliverable does not have a current unrevoked approval. Revisions or
                        metadata edits automatically invalidate earlier approvals.
                      </p>
                      <div className="flex flex-wrap items-center gap-2 pt-1">
                        <Link
                          to={`/videos/${encodeURIComponent(job.id)}#version-review`}
                          className="inline-flex items-center gap-1 text-[13px] font-semibold text-[var(--color-primary-ink)] hover:underline"
                        >
                          <span>Review &amp; approve in video workspace</span>
                          <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                        </Link>
                        {activeVariant && canReview && !variantMetadataDirty && !variantScheduleDiffers && qaPassed ? (
                          <Button
                            size="sm"
                            variant="secondary"
                            pending={approveVariantMutation.isPending}
                            pendingText="Approving..."
                            onClick={() => approveVariantMutation.mutate()}
                          >
                            <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                            <span>Approve this deliverable</span>
                          </Button>
                        ) : null}
                      </div>
                    </div>
                  </div>
                </Surface>
              ) : null}

              {/* Destination Account & Metadata Form */}
              {!isLegacyExportProfile ? (
                <div className="space-y-4">
                  <FormField
                    label="Destination account"
                    helper={
                      compatibleAccounts.length === 0
                        ? "No connected accounts for this platform yet. Connect a channel to enable direct publishing."
                        : "Only verified accounts can receive external releases."
                    }
                  >
                    {({ id, describedBy }) => (
                      <SelectNative
                        id={id}
                        aria-describedby={describedBy}
                        value={accountId}
                        onChange={(e) => setAccountId(e.target.value)}
                      >
                        <option value="">Select destination account...</option>
                        {compatibleAccounts.map((acc) => {
                          const statusPres = presentProviderStatus(acc.status);
                          return (
                            <option key={acc.id} value={acc.id}>
                              {platformLabel(acc.platform ?? acc.provider)} · {accountDisplayName(acc)} ({statusPres.label})
                            </option>
                          );
                        })}
                      </SelectNative>
                    )}
                  </FormField>

                  {selectedAccount ? (
                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] px-3 py-2 text-[13px]">
                      <span className="font-medium text-[var(--color-text)]">
                        {platformLabel(selectedAccount.platform ?? selectedAccount.provider)} ·{" "}
                        {accountDisplayName(selectedAccount)}
                      </span>
                      <StatusBadge
                        status={selectedAccount.status === "ready" ? "published" : "blocked"}
                        labelOverride={presentProviderStatus(selectedAccount.status).label}
                        intentOverride={presentProviderStatus(selectedAccount.status).intent}
                      />
                    </div>
                  ) : (
                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] px-3 py-2.5 text-[13px]">
                      <span className="text-[var(--color-text-muted)]">
                        Need to authorize a YouTube or Instagram channel?
                      </span>
                      <Link
                        to="/connections/social"
                        className="font-semibold text-[var(--color-primary-ink)] hover:underline"
                      >
                        Set up in Connections
                      </Link>
                    </div>
                  )}

                  <FormField label="Release title" helper="Up to 100 characters.">
                    {({ id, describedBy }) => (
                      <Input
                        id={id}
                        aria-describedby={describedBy}
                        maxLength={100}
                        value={title}
                        onChange={(e) => setTitle(e.target.value)}
                      />
                    )}
                  </FormField>

                  <FormField label="Caption / description" helper="Up to 2,200 characters including hashtags.">
                    {({ id, describedBy }) => (
                      <Textarea
                        id={id}
                        aria-describedby={describedBy}
                        rows={3}
                        maxLength={2200}
                        value={caption}
                        onChange={(e) => setCaption(e.target.value)}
                      />
                    )}
                  </FormField>

                  <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                    <FormField label="Visibility">
                      {({ id }) => (
                        <SelectNative id={id} value={privacy} onChange={(e) => setPrivacy(e.target.value)}>
                          {targetPlatform !== "instagram" ? <option value="private">Private</option> : null}
                          {targetPlatform !== "instagram" ? <option value="unlisted">Unlisted</option> : null}
                          <option value="public">Public</option>
                        </SelectNative>
                      )}
                    </FormField>

                    <FormField label="Release timing">
                      {({ id }) => (
                        <SelectNative
                          id={id}
                          value={scheduleMode}
                          onChange={(e) => setScheduleMode(e.target.value === "schedule" ? "schedule" : "now")}
                        >
                          <option value="now">Publish now (immediate queue)</option>
                          <option value="schedule">Schedule for local date &amp; time</option>
                        </SelectNative>
                      )}
                    </FormField>
                  </div>

                  {scheduleMode === "schedule" ? (
                    <FormField
                      label="Scheduled local date & time"
                      helper={`Using your local timezone: ${tz}. Converted safely to UTC on submission.`}
                    >
                      {({ id, describedBy }) => (
                        <div className="flex items-center gap-2">
                          <Input
                            id={id}
                            type="datetime-local"
                            aria-describedby={describedBy}
                            value={scheduledLocal}
                            onChange={(e) => setScheduledLocal(e.target.value)}
                          />
                          <Badge intent="neutral" className="shrink-0">
                            <Calendar className="h-3.5 w-3.5" aria-hidden="true" />
                            <span>{tz}</span>
                          </Badge>
                        </div>
                      )}
                    </FormField>
                  ) : null}

                  {activeVariant && (variantMetadataDirty || variantScheduleDiffers) ? (
                    <Surface muted padded="sm" className="flex flex-wrap items-center justify-between gap-3">
                      <p className="text-[13px] text-[var(--color-text-muted)]">
                        You edited release metadata or schedule. Save changes first (this revokes prior deliverable
                        approval until re-approved).
                      </p>
                      {canProduce ? (
                        <Button
                          size="sm"
                          variant="secondary"
                          pending={saveMetadataMutation.isPending}
                          pendingText="Saving..."
                          onClick={() => saveMetadataMutation.mutate()}
                        >
                          Save metadata changes
                        </Button>
                      ) : null}
                    </Surface>
                  ) : null}
                </div>
              ) : null}

              {actionNotice ? (
                <Surface
                  role="status"
                  padded="sm"
                  className="border-[var(--color-border-success)] bg-[var(--color-success-soft)] text-[13px] text-[var(--color-success-ink)] flex items-center gap-2"
                >
                  <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>{actionNotice}</span>
                </Surface>
              ) : null}

              {actionError ? <ErrorState error={actionError} /> : null}

              {approvalBlockedReason && !isLegacyExportProfile ? (
                <p className="text-[13px] text-[var(--color-text-muted)]">{approvalBlockedReason}</p>
              ) : null}

              {/* Footer Actions */}
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--color-border)] pt-4">
                <Link
                  to={`/videos/${encodeURIComponent(job.id)}`}
                  className="text-[13px] font-medium text-[var(--color-primary-ink)] hover:underline"
                >
                  Open full video details
                </Link>

                <div className="flex flex-wrap items-center gap-2">
                  <Button variant="outline" onClick={() => onOpenChange(false)}>
                    Close
                  </Button>
                  {!isLegacyExportProfile ? (
                    <Button
                      variant="primary"
                      disabled={!canPublish || Boolean(approvalBlockedReason) || publishMutation.isPending}
                      pending={publishMutation.isPending}
                      pendingText={scheduleMode === "schedule" ? "Scheduling..." : "Publishing..."}
                      onClick={() => setConfirmOpen(true)}
                    >
                      {scheduleMode === "schedule" ? (
                        <>
                          <Calendar className="h-4 w-4" aria-hidden="true" />
                          <span>Schedule release</span>
                        </>
                      ) : (
                        <>
                          <Send className="h-4 w-4" aria-hidden="true" />
                          <span>Publish externally</span>
                        </>
                      )}
                    </Button>
                  ) : null}
                </div>
              </div>
              {!canPublish ? (
                <p className="text-[12px] text-[var(--color-text-muted)]">
                  Your workspace role does not include Publisher permissions. You can still download the offline MP4.
                </p>
              ) : null}
            </div>
          ) : null}
        </SheetContent>
      </Sheet>

      <ConfirmAction
        open={confirmOpen}
        onOpenChange={setConfirmOpen}
        title={scheduleMode === "schedule" ? "Confirm scheduled external release" : "Confirm external publication"}
        description={
          scheduleMode === "schedule" && scheduledIso
            ? `This will queue your approved video to publish externally to ${confirmTargetLabel} at ${formatDateTime(scheduledIso)} (${tz}).`
            : `This will post your approved video externally to ${confirmTargetLabel}.`
        }
        consequence={`Visibility is set to "${privacy}". Locked SHA-256: ${activeSha256 ? `${activeSha256.slice(0, 16)}…` : "verified"}.`}
        confirmLabel={scheduleMode === "schedule" ? "Schedule external release" : "Publish to channel"}
        cancelLabel="Cancel"
        pending={publishMutation.isPending}
        onConfirm={async () => {
          await publishMutation.mutateAsync();
        }}
      />
    </>
  );
}
