import { CutEditor } from "./CutEditor";
import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Copy,
  Download,
  Film,
  GitCompare,
  Play,
  RotateCcw,
  Send,
  ShieldCheck,
} from "lucide-react";
import { Link } from "react-router-dom";
import {
  createIdempotencyKey,
  request,
  safeMedia,
  type Account,
  type Identity,
  type JobDeliveriesResponse,
  type Metadata,
  type Review,
  type Version,
  type VideoSummary,
} from "../../lib/api-client";
import { hasCapability } from "../../lib/permissions";
import { queryKeys } from "../../lib/query-keys";
import { formatDateTime } from "../../lib/time";
import { Badge } from "../../design-system/components/Badge";
import { Button } from "../../design-system/components/Button";
import { Input, SelectNative, Textarea } from "../../design-system/components/Input";
import { StatusBadge } from "../../design-system/components/StatusBadge";
import { Surface } from "../../design-system/components/Surface";
import { ConfirmAction } from "../../design-system/patterns/ConfirmAction";
import { DiagnosticsPanel } from "../../design-system/patterns/DiagnosticsPanel";
import { EmptyState } from "../../design-system/patterns/EmptyState";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { FormField } from "../../design-system/patterns/FormField";
import {
  CreativeScorecardSection,
  DEFAULT_SCORECARD,
  type CreativeScorecardInput,
} from "./CreativeScorecardSection";
import { MultiPlatformDeliveries } from "./DeliveryVariantsPanel";

function formatTimestamp(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
}

function localDateTimeValue(value?: string | null): string {
  if (!value) return "";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "";
  const local = new Date(d.getTime() - d.getTimezoneOffset() * 60_000);
  return local.toISOString().slice(0, 16);
}

function labelWords(value: string): string {
  return value.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
}

function accountDisplayName(account: Account): string {
  return account.label ?? account.name ?? labelWords(account.platform ?? account.provider ?? account.id);
}

export interface FinalReviewWorkspaceProps {
  video: VideoSummary;
  versions: Version[];
  selectedVersion: Version;
  onSelectVersion: (versionId: string) => void;
  deliveries?: JobDeliveriesResponse | null;
  accounts?: Account[];
  accountsLoading?: boolean;
  accountsError?: unknown;
  user?: Identity | null;
  onActionComplete?: () => void;
  onRecoverDeliveries?: () => void;
  recoveringDeliveries?: boolean;
}

export function FinalReviewWorkspace({
  video,
  versions,
  selectedVersion,
  onSelectVersion,
  deliveries,
  accounts: propAccounts,
  accountsLoading: propAccountsLoading,
  accountsError: propAccountsError,
  user = null,
  onActionComplete,
  onRecoverDeliveries,
  recoveringDeliveries = false,
}: FinalReviewWorkspaceProps) {
  const qc = useQueryClient();
  const videoRef = useRef<HTMLVideoElement>(null);
  const keyMapRef = useRef(new Map<string, string>());

  const stableKey = (payload: unknown) => {
    const sig = JSON.stringify(payload);
    let existing = keyMapRef.current.get(sig);
    if (!existing) {
      existing = createIdempotencyKey();
      keyMapRef.current.set(sig, existing);
    }
    return existing;
  };

  const accountsQuery = useQuery({
    queryKey: queryKeys.accounts(),
    queryFn: () => request<Account[]>("/publish-accounts"),
    enabled: propAccounts === undefined,
  });

  const rawAccounts = propAccounts ?? accountsQuery.data;
  const accounts = Array.isArray(rawAccounts) ? rawAccounts : [];
  const accountsLoading = propAccountsLoading ?? accountsQuery.isPending;
  const accountsError = propAccountsError ?? accountsQuery.error;

  const [safeZone, setSafeZone] = useState(false);
  const [playbackError, setPlaybackError] = useState<string | null>(null);
  const [copiedHash, setCopiedHash] = useState(false);

  const isCurrentVersion = selectedVersion.id === video.active_version_id || versions.length === 1;
  const spec = selectedVersion.spec ?? (isCurrentVersion ? video.spec : null);

  const mp4Artifact = selectedVersion.artifacts.find(
    (artifact) =>
      ["rendered_video", "video", "mp4"].includes(artifact.kind) || artifact.mime === "video/mp4"
  );
  const thumbArtifact = selectedVersion.artifacts.find((artifact) => artifact.kind === "thumbnail");
  const captionsArtifact = selectedVersion.artifacts.find(
    (artifact) => artifact.mime === "text/vtt" || artifact.url?.endsWith(".vtt") || artifact.kind === "captions"
  );

  const videoSrc = safeMedia(mp4Artifact?.url);
  const thumbSrc = safeMedia(thumbArtifact?.url);
  const captionsSrc = safeMedia(captionsArtifact?.url);
  const downloadHref = videoSrc
    ? `${videoSrc}${videoSrc.includes("?") ? "&" : "?"}download=true`
    : undefined;

  const activeApproval = useMemo(
    () =>
      video.reviews?.find(
        (review) =>
          review.version_id === selectedVersion.id &&
          review.decision === "approve" &&
          !review.revoked_at
      ),
    [video.reviews, selectedVersion.id]
  );

  const defaultRelease = activeApproval?.release ?? selectedVersion.metadata;
  const initialSelectedAccounts = useMemo(() => {
    const raw = defaultRelease?.account_ids ?? video.config?.stage3?.destination_account_ids ?? [];
    return raw.filter((id) => accounts.length === 0 || accounts.some((a) => a.id === id && a.status === "ready"));
  }, [defaultRelease?.account_ids, video.config?.stage3?.destination_account_ids, accounts]);

  const [releaseTitle, setReleaseTitle] = useState(
    () => defaultRelease?.title ?? spec?.publishing?.suggested_title ?? video.display_title ?? video.title ?? video.topic ?? ""
  );
  const [releaseCaption, setReleaseCaption] = useState(
    () => defaultRelease?.caption ?? spec?.publishing?.suggested_caption ?? ""
  );
  const [releasePrivacy, setReleasePrivacy] = useState<"private" | "unlisted" | "public">(
    () => (defaultRelease?.privacy as "private" | "unlisted" | "public" | undefined) ?? "private"
  );
  const [selectedAccountIds, setSelectedAccountIds] = useState<string[]>(initialSelectedAccounts);
  const [madeForKids, setMadeForKids] = useState(() => Boolean(defaultRelease?.made_for_kids));
  const [syntheticMedia, setSyntheticMedia] = useState(
    () => defaultRelease?.contains_synthetic_media ?? true
  );
  const [scheduledLocal, setScheduledLocal] = useState(() => localDateTimeValue(defaultRelease?.scheduled_at));

  const [useScorecard, setUseScorecard] = useState(false);
  const [scorecard, setScorecard] = useState<CreativeScorecardInput>(DEFAULT_SCORECARD);

  const [changeComments, setChangeComments] = useState("");
  const [selectedSceneIds, setSelectedSceneIds] = useState<string[]>([]);
  const [additionalBudget, setAdditionalBudget] = useState("");
  const [validationError, setValidationError] = useState<string | null>(null);
  const [confirmApproveOpen, setConfirmApproveOpen] = useState(false);
  const [decisionSuccess, setDecisionSuccess] = useState<string | null>(null);

  const [compareVersionId, setCompareVersionId] = useState<string>(() => {
    const prev = versions.find((item) => item.number === selectedVersion.number - 1);
    return prev?.id ?? versions.find((item) => item.id !== selectedVersion.id)?.id ?? "";
  });

  useEffect(() => {
    setPlaybackError(null);
    const nextRelease = activeApproval?.release ?? selectedVersion.metadata;
    const nextSpec = selectedVersion.spec ?? (isCurrentVersion ? video.spec : null);
    setReleaseTitle(
      nextRelease?.title ?? nextSpec?.publishing?.suggested_title ?? video.display_title ?? video.title ?? video.topic ?? ""
    );
    setReleaseCaption(nextRelease?.caption ?? nextSpec?.publishing?.suggested_caption ?? "");
    setReleasePrivacy(
      (nextRelease?.privacy as "private" | "unlisted" | "public" | undefined) ?? "private"
    );
    setMadeForKids(Boolean(nextRelease?.made_for_kids));
    setSyntheticMedia(nextRelease?.contains_synthetic_media ?? true);
    setScheduledLocal(localDateTimeValue(nextRelease?.scheduled_at));
    setDecisionSuccess(null);
  }, [selectedVersion.id]);

  const saveCut = useMutation({
    mutationFn: (draft: Parameters<React.ComponentProps<typeof CutEditor>["onSaveDraft"]>[0]) => {
      const id = crypto.randomUUID();
      return request<{id: string; parent_version_id: string}>(`/versions/${selectedVersion.id}/cuts`, {
        method: "POST", idempotencyKey: id,
        body: {
          child_version_id: id, parent_sha256: selectedVersion.sha256,
          source_ranges: [{ start_ms: draft.start_ms, end_ms: draft.end_ms }],
          crop_spec: { mode: draft.crop_mode, target_aspect: "9:16" },
          caption_decisions: { mode: draft.caption_mode, cues: draft.subtitle ? [{ start_ms: 0, end_ms: 3000, text: draft.subtitle }] : [] }, cta_text: draft.cta_text,
        },
      });
    },
  });
  const renderCut = useMutation({
    mutationFn: (draft: {id: string; parent_version_id: string}) =>
      request<{job_id: string; version_id: string}>(`/versions/${draft.parent_version_id}/cuts/${draft.id}/render`, {
        method: "POST", idempotencyKey: draft.id,
      }),
  });
  const probe = selectedVersion.qa?.ffprobe as
    | {
        streams?: { codec_type?: string; width?: number; height?: number; r_frame_rate?: string }[];
        format?: { duration?: string };
      }
    | undefined;
  const videoStream = probe?.streams?.find((stream) => stream.codec_type === "video");
  const audioPresent = probe?.streams?.some((stream) => stream.codec_type === "audio");
  const audioAnalysis = selectedVersion.qa?.analysis as { integrated_loudness_lufs?: number; true_peak_dbtp?: number; near_static_intervals?: { start_seconds: number; end_seconds: number; quiet_overlap_seconds?: number }[] } | undefined;
  const probeDuration = Number(probe?.format?.duration);
  const rateParts = videoStream?.r_frame_rate?.split("/").map(Number);
  const fps =
    rateParts && rateParts.length === 2 && rateParts[1] > 0
      ? Math.round((rateParts[0] / rateParts[1]) * 100) / 100
      : undefined;

  const qaErrors = Array.isArray(selectedVersion.qa?.errors)
    ? selectedVersion.qa.errors.filter((x): x is string => typeof x === "string")
    : [];
  const qaWarnings = Array.isArray(selectedVersion.qa?.warnings)
    ? selectedVersion.qa.warnings.filter((x): x is string => typeof x === "string")
    : [];
  const qaBlockers = Array.isArray(selectedVersion.qa?.publication_blockers)
    ? selectedVersion.qa.publication_blockers.filter((x): x is string => typeof x === "string")
    : [];
  const creativeQa = selectedVersion.qa?.creative_qa as
    | {
        technical_passed?: boolean;
        measured_findings?: { dimension: string; status: string; detail: string }[];
        subjective_judgments?: {
          issue_id: string; summary: string; evidence_timestamps_seconds?: number[];
          criterion?: string; severity?: string; confidence?: number;
        }[];
        coverage?: { samples: unknown[]; audio: "measured_levels" | "absent" | "unassessed"; full_av_review: false; budget_limited?: boolean };
        note?: string;
      }
    | undefined;

  const qaExplicitlyFailed = selectedVersion.qa?.passed === false;
  const hasQuote = Boolean((video.applied as { quote?: unknown } | undefined)?.quote);

  const canReview = hasCapability(user, "review");
  const canProduce = hasCapability(user, "produce");
  const canPublish = hasCapability(user, "publish");
  const isAdmin = hasCapability(user, "admin");

  const compareTarget = useMemo(
    () =>
      versions.find((v) => v.id === compareVersionId && v.id !== selectedVersion.id) ??
      versions.find((v) => v.number === selectedVersion.number - 1) ??
      versions.find((v) => v.id !== selectedVersion.id),
    [versions, compareVersionId, selectedVersion.id, selectedVersion.number]
  );

  const invalidateAll = async () => {
    await Promise.all([
      qc.invalidateQueries({ queryKey: queryKeys.video(video.id) }),
      qc.invalidateQueries({ queryKey: queryKeys.videoProgress(video.id) }),
      qc.invalidateQueries({ queryKey: queryKeys.videoDeliveries(video.id) }),
      qc.invalidateQueries({ queryKey: queryKeys.reviewQueue() }),
      qc.invalidateQueries({ queryKey: queryKeys.home() }),
      qc.invalidateQueries({ queryKey: queryKeys.publications() }),
      qc.invalidateQueries({ queryKey: ["studio"] }),
    ]);
    onActionComplete?.();
  };

  const reviewMutation = useMutation({
    mutationFn: (body: {
      decision: "approve" | "revision" | "reject";
      asset_version_id: string;
      artifact_sha256: string;
      confirm_publish_policy: boolean;
      metadata?: Metadata;
      comments?: string;
      scene_ids?: string[];
      additional_budget_usd?: number;
      creative_scorecard?: CreativeScorecardInput;
    }) =>
      request<Review>(`/videos/${encodeURIComponent(video.id)}/reviews`, {
        method: "POST",
        body,
        idempotencyKey: stableKey(body),
      }),
    onSuccess: async (_data, vars) => {
      setConfirmApproveOpen(false);
      setValidationError(null);
      if (vars.decision === "approve") {
        setDecisionSuccess("Version approved and locked by SHA-256 checksum.");
      } else if (vars.decision === "revision") {
        setChangeComments("");
        setSelectedSceneIds([]);
        setDecisionSuccess("Revision requested. A new version is being prepared.");
      } else {
        setChangeComments("");
        setDecisionSuccess("Version marked as rejected with your feedback.");
      }
      await invalidateAll();
    },
  });

  const [publishAccountId, setPublishAccountId] = useState("");
  const publishMutation = useMutation({
    mutationFn: (body: { job_id: string; account_id: string; scheduled_at?: string }) =>
      request("/publications", {
        method: "POST",
        body,
        idempotencyKey: stableKey({ op: "publish-job", ...body }),
      }),
    onSuccess: invalidateAll,
  });

  const isPortrait =
    (video.aspect_ratio ?? video.config?.aspect_ratio) === "9:16" ||
    (videoStream?.height && videoStream?.width && videoStream.height > videoStream.width);

  const buildApproveMetadata = (): Metadata => ({
    title: releaseTitle.trim(),
    caption: releaseCaption.trim(),
    privacy: releasePrivacy,
    account_ids: Array.from(new Set(selectedAccountIds)).sort(),
    made_for_kids: madeForKids,
    contains_synthetic_media: syntheticMedia,
    scheduled_at: scheduledLocal ? new Date(scheduledLocal).toISOString() : undefined,
  });

  const openApproveConfirmation = () => {
    setValidationError(null);
    setDecisionSuccess(null);
    if (!releaseTitle.trim()) {
      setValidationError("Enter a publication title before approving this version.");
      return;
    }
    if (qaExplicitlyFailed) {
      setValidationError("This version failed automated media QA and cannot be approved.");
      return;
    }
    setConfirmApproveOpen(true);
  };

  const confirmApprove = async () => {
    const metadata = buildApproveMetadata();
    await reviewMutation.mutateAsync({
      decision: "approve",
      asset_version_id: selectedVersion.id,
      artifact_sha256: selectedVersion.sha256,
      confirm_publish_policy: true,
      metadata,
      ...(useScorecard ? { creative_scorecard: scorecard } : {}),
    });
  };

  const submitChangeRequest = (decision: "revision" | "reject") => {
    setValidationError(null);
    setDecisionSuccess(null);
    if (!changeComments.trim()) {
      setValidationError("Describe the changes needed so the team knows what to fix.");
      return;
    }
    let parsedBudget: number | undefined;
    if (decision === "revision") {
      if (additionalBudget.trim()) {
        parsedBudget = Number(additionalBudget);
        if (!Number.isFinite(parsedBudget) || parsedBudget <= 0 || parsedBudget > 100) {
          setValidationError("Enter an additional revision budget between $0.01 and $100.00.");
          return;
        }
      } else if (hasQuote) {
        setValidationError("Authorize an additional revision budget (USD) for this quoted video.");
        return;
      }
    }
    reviewMutation.mutate({
      decision,
      asset_version_id: selectedVersion.id,
      artifact_sha256: selectedVersion.sha256,
      confirm_publish_policy: false,
      comments: changeComments.trim(),
      scene_ids: selectedSceneIds,
      ...(decision === "revision" && parsedBudget !== undefined
        ? { additional_budget_usd: parsedBudget }
        : {}),
      ...(useScorecard ? { creative_scorecard: scorecard } : {}),
    });
  };

  const toggleAccount = (accountId: string) => {
    setSelectedAccountIds((prev) =>
      prev.includes(accountId) ? prev.filter((id) => id !== accountId) : [...prev, accountId]
    );
  };

  const toggleSceneId = (sceneId: string) => {
    setSelectedSceneIds((prev) =>
      prev.includes(sceneId) ? prev.filter((id) => id !== sceneId) : [...prev, sceneId]
    );
  };

  const permittedAccounts = useMemo(
    () =>
      accounts.filter((a) => activeApproval?.release?.account_ids?.includes(a.id)),
    [accounts, activeApproval?.release?.account_ids]
  );

  const selectedApprovalTargetsText = useMemo(() => {
    if (selectedAccountIds.length === 0) return "None selected (approved for local MP4 download only)";
    return selectedAccountIds
      .map((id) => {
        const match = accounts.find((a) => a.id === id);
        return match ? accountDisplayName(match) : id;
      })
      .join(", ");
  }, [selectedAccountIds, accounts]);

  const handleCopyHash = async () => {
    try {
      await navigator.clipboard.writeText(selectedVersion.sha256);
      setCopiedHash(true);
      window.setTimeout(() => setCopiedHash(false), 2000);
    } catch {
      // Clipboard unavailable in restricted browser context.
    }
  };

  const reviewActionAllowed =
    isCurrentVersion &&
    ["awaiting_review", "approved", "rejected"].includes(video.status) &&
    canReview;

  return (
    <div id="version-review" className="space-y-6">
      {/* Video-first review stage */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left: Primary Video Player + Safe Zone + Caption/Scene jump check */}
        <div className="space-y-4 lg:col-span-7">
          <Surface padded="none" className="overflow-hidden border-[var(--color-border)]">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--color-border)] px-4 py-3 sm:px-5">
              <div className="flex flex-wrap items-center gap-2">
                <Film className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
                <h2 className="text-[17px] font-semibold text-[var(--color-text)]">
                  Version {selectedVersion.number} preview
                </h2>
                {isCurrentVersion ? <Badge intent="brand">Current</Badge> : <Badge intent="neutral">Archived</Badge>}
                <Badge intent="neutral" className="font-mono">
                  {selectedVersion.sha256.slice(0, 12)}
                </Badge>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {versions.length > 1 ? (
                  <SelectNative
                    aria-label="Artifact version"
                    value={selectedVersion.id}
                    onChange={(e) => onSelectVersion(e.target.value)}
                    className="min-h-[36px] w-auto text-[13px]"
                  >
                    {versions.map((ver) => (
                      <option key={ver.id} value={ver.id}>
                        Version {ver.number}
                        {ver.id === video.active_version_id ? " (current)" : ""}
                      </option>
                    ))}
                  </SelectNative>
                ) : null}
                {videoSrc ? (
                  <Button
                    variant={safeZone ? "secondary" : "outline"}
                    size="sm"
                    aria-pressed={safeZone}
                    onClick={() => setSafeZone((prev) => !prev)}
                  >
                    {safeZone ? "Hide safe zone" : "Show safe zone"}
                  </Button>
                ) : null}
                {downloadHref && (
                  <a
                    href={`/api/v1/videos/${encodeURIComponent(video.id)}/versions/${encodeURIComponent(selectedVersion.id)}/evidence`}
                    download
                    className="inline-flex h-9 items-center gap-1.5 rounded-[8px] border border-[var(--color-border-strong)] px-3 text-[13px] font-medium hover:bg-[var(--color-surface-muted)]"
                  >
                    <Download className="h-3.5 w-3.5" aria-hidden="true" />
                    Evidence ZIP
                  </a>
                )}
                {downloadHref ? (
                  <a
                    href={downloadHref}
                    download
                    className="inline-flex h-9 items-center gap-1.5 rounded-[8px] border border-[var(--color-border-strong)] bg-[var(--color-surface)] px-3 text-[13px] font-medium text-[var(--color-text)] hover:bg-[var(--color-surface-muted)]"
                  >
                    <Download className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Download MP4</span>
                  </a>
                ) : null}
              </div>
            </div>

            {videoSrc ? (
              <div className="bg-[var(--color-stage-dark)] p-4 sm:p-6">
                <div
                  className={`relative mx-auto overflow-hidden rounded-[8px] bg-black ${
                    isPortrait ? "aspect-[9/16] max-w-[330px]" : "aspect-video w-full"
                  }`}
                >
                  <video
                    ref={videoRef}
                    src={videoSrc}
                    poster={thumbSrc}
                    controls
                    playsInline
                    preload="metadata"
                    aria-label={`Preview for ${video.display_title || video.title || video.topic}`}
                    onError={() =>
                      setPlaybackError(
                        "The video preview could not be played in this browser. Refresh the page or download the MP4."
                      )
                    }
                    className="block h-full w-full object-contain"
                  >
                    {captionsSrc ? (
                      <track
                        kind="captions"
                        src={captionsSrc}
                        srcLang={video.config?.language ?? "en"}
                        label="Captions"
                        default
                      />
                    ) : null}
                  </video>
                  {safeZone ? (
                    <div
                      aria-label="Safe-zone overlay"
                      className="safe-zone pointer-events-none absolute inset-x-[9%] top-[11%] bottom-[17%] border-2 border-dashed border-[var(--color-safe-zone-bright)] shadow-[var(--shadow-sm)]"
                    >
                      <span className="inline-block rounded-[4px] bg-[var(--color-stage-overlay-strong)] px-1.5 py-0.5 text-[11px] font-medium text-[var(--color-on-primary)]">
                        Safe framing zone
                      </span>
                    </div>
                  ) : null}
                </div>
                {captionsSrc ? (
                  <p className="mt-3 text-center text-[12px] text-[var(--color-stage-ink)]">
                    Captions track attached (.vtt). Check timing and safe zone.
                  </p>
                ) : null}
              </div>
            ) : (
              <div className="p-6">
                <EmptyState
                  compact
                  icon={<Film className="h-5 w-5" aria-hidden="true" />}
                  title="MP4 preview unavailable"
                  description="This version does not have a playable MP4 URL yet."
                />
              </div>
            )}

            {playbackError ? (
              <div className="p-4">
                <ErrorState error={playbackError} />
              </div>
            ) : null}
          </Surface>

          {Array.isArray(selectedVersion.provenance?.evidence_pairs) && selectedVersion.provenance.evidence_pairs.map(pair =>
            <Surface key={pair.span_id} padded="md" className="space-y-2">
              <h3 className="font-semibold">Recording comparison · {pair.events.join(" · ")}</h3>
              <div className="grid gap-3 sm:grid-cols-2">
                {["source", "final"].map(side => {
                  const seconds = (pair[side+"_in_ms"] + pair[side+"_out_ms"]) / 2000;
                  const label = (side === "source" ? "Original recording" : "Final video") + " at " + seconds.toFixed(3) + " s";
                  return <figure key={side}>
                    <img className="w-full" loading="lazy" alt={label} src={`/api/v1/versions/${encodeURIComponent(selectedVersion.id)}/comparison/${encodeURIComponent(pair.span_id)}/${side}`} />
                    <figcaption>{label}</figcaption>
                  </figure>;
                })}
              </div>
            </Surface>)}
          {probeDuration >= 300 && selectedVersion.id === video.active_version_id && (
            <fieldset disabled={saveCut.isPending || renderCut.isPending}>
              <CutEditor videoSrc={videoSrc} duration={Number(probe?.format?.duration)} key={selectedVersion.id} parentVersionId={selectedVersion.id}
                parentSha256={selectedVersion.sha256} onSaveDraft={(draft) => { renderCut.reset(); saveCut.mutate(draft); }} />
              {saveCut.data?.parent_version_id === selectedVersion.id && <>
                <p role="status">Cut draft saved. Rendering requires separate review.</p>
                {renderCut.data ? <a className="underline" href={`/videos/${renderCut.data.job_id}`}>Inspect child version</a> :
                  <Button onClick={() => saveCut.data && renderCut.mutate(saveCut.data)}>Render saved cut</Button>}
                {renderCut.isError && <p role="alert">{renderCut.error.message}</p>}
              </>}
              {saveCut.isError && <p role="alert">{saveCut.error.message}</p>}
            </fieldset>
          )}
          {/* Script & caption check with direct video seek */}
          {spec && spec.scenes?.length ? (
            <Surface padded="md" className="space-y-3 border-[var(--color-border)]">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-[16px] font-semibold text-[var(--color-text)]">
                  Caption &amp; scene timing check
                </h3>
                <span className="text-[12px] text-[var(--color-text-muted)]">
                  Jump directly to any scene in the player
                </span>
              </div>
              {spec.hook ? (
                <p className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] px-3 py-2 text-[13px] text-[var(--color-text)]">
                  <strong className="font-semibold">Opening hook:</strong> {spec.hook}
                </p>
              ) : null}
              <ul className="divide-y divide-[var(--color-border)] rounded-[8px] border border-[var(--color-border)]">
                {spec.scenes.map((scene) => (
                  <li key={scene.id} className="space-y-1.5 p-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        {videoSrc ? (
                          <button
                            type="button"
                            onClick={() => {
                              if (videoRef.current) {
                                videoRef.current.currentTime = scene.start_seconds;
                                videoRef.current.focus();
                              }
                            }}
                            className="inline-flex h-7 items-center gap-1 rounded-[6px] border border-[var(--color-border-strong)] bg-[var(--color-surface)] px-2 text-[12px] font-semibold tabular-nums text-[var(--color-primary-ink)] hover:bg-[var(--color-primary-soft)] cursor-pointer"
                          >
                            <Play className="h-3 w-3" aria-hidden="true" />
                            <span>{formatTimestamp(scene.start_seconds)}</span>
                          </button>
                        ) : (
                          <Badge intent="neutral" className="tabular-nums">
                            {formatTimestamp(scene.start_seconds)}
                          </Badge>
                        )}
                        <span className="text-[14px] font-semibold text-[var(--color-text)]">
                          {scene.purpose}
                        </span>
                      </div>
                      <span className="tabular-nums text-[12px] text-[var(--color-text-muted)]">
                        {formatTimestamp(scene.start_seconds)} to {formatTimestamp(scene.end_seconds)}
                      </span>
                    </div>
                    {scene.narration ? (
                      <p className="text-[13px] text-[var(--color-text)]">{scene.narration}</p>
                    ) : null}
                    {scene.caption_text ? (
                      <p className="text-[12px] text-[var(--color-text-muted)]">
                        <span className="font-medium">Caption:</span> {scene.caption_text}
                      </p>
                    ) : null}
                  </li>
                ))}
              </ul>
            </Surface>
          ) : null}
        </div>

        {/* Right: QA summary, Version Comparison, & Explicit Decision Bar */}
        <div className="space-y-4 lg:col-span-5">
          {/* Plain-English Quality Assurance card */}
          <Surface padded="md" className="space-y-3 border-[var(--color-border)]">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <ShieldCheck className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
                <h3 className="text-[16px] font-semibold text-[var(--color-text)]">
                  Quality checks &amp; checksum
                </h3>
              </div>
              {typeof selectedVersion.qa?.passed === "boolean" ? (
                <Badge intent={selectedVersion.qa.passed ? "success" : "danger"}>
                  {selectedVersion.qa.passed ? (
                    <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                  ) : (
                    <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                  )}
                  <span>{selectedVersion.qa.passed ? "Technical QA passed" : "Technical QA issues detected"}</span>
                </Badge>
              ) : null}
            </div>

            <dl className="grid grid-cols-2 gap-3 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3 text-[13px]">
              <div>
                <dt className="text-[11px] text-[var(--color-text-muted)]">Duration</dt>
                <dd className="tabular-nums font-semibold text-[var(--color-text)]">
                  {Number.isFinite(probeDuration) ? `${probeDuration.toFixed(1)}s` : "—"}
                </dd>
              </div>
              <div>
                <dt className="text-[11px] text-[var(--color-text-muted)]">Resolution</dt>
                <dd className="tabular-nums font-semibold text-[var(--color-text)]">
                  {videoStream?.width && videoStream.height
                    ? `${videoStream.width} × ${videoStream.height}`
                    : "—"}
                </dd>
              </div>
              <div>
                <dt className="text-[11px] text-[var(--color-text-muted)]">Frame rate</dt>
                <dd className="tabular-nums font-semibold text-[var(--color-text)]">
                  {fps !== undefined ? `${fps} fps` : "—"}
                </dd>
              </div>
              <div>
                <dt className="text-[11px] text-[var(--color-text-muted)]">Audio track</dt>
                <dd className="font-semibold text-[var(--color-text)]">
                  {audioPresent === undefined ? "—" : audioPresent ? "Present" : "Absent"}
                </dd>
              </div>
              {audioAnalysis?.near_static_intervals?.length ? (
                <div>
                  <dt>Near-static holds · check intended timing</dt>
                  <dd>{audioAnalysis.near_static_intervals.map((hold, i) => (
                    <div key={i}>{hold.start_seconds.toFixed(2)} to {hold.end_seconds.toFixed(2)} s
                      {hold.quiet_overlap_seconds ? ` (${hold.quiet_overlap_seconds.toFixed(2)} s quiet)` : ""}
                    </div>
                  ))}</dd>
                </div>
              ) : null}
              {typeof audioAnalysis?.integrated_loudness_lufs === "number" ? (
                <div>
                  <dt className="text-[11px] text-[var(--color-text-muted)]">Integrated loudness</dt>
                  <dd className="tabular-nums font-semibold">{audioAnalysis.integrated_loudness_lufs.toFixed(1)} LUFS</dd>
                </div>
              ) : null}
              {typeof audioAnalysis?.true_peak_dbtp === "number" ? (
                <div>
                  <dt className="text-[11px] text-[var(--color-text-muted)]">True peak</dt>
                  <dd className="tabular-nums font-semibold">{audioAnalysis.true_peak_dbtp.toFixed(1)} dBTP</dd>
                </div>
              ) : null}
            </dl>

            {qaErrors.map((err) => (
              <div
                key={err}
                role="alert"
                className="rounded-[8px] border border-[var(--color-border-danger)] bg-[var(--color-danger-soft)] px-3 py-2 text-[13px] text-[var(--color-danger-ink)]"
              >
                {err}
              </div>
            ))}

            {[...new Set([...qaWarnings, ...qaBlockers])].map((warn) => (
              <div
                key={warn}
                className="rounded-[8px] border border-[var(--color-border-warning)] bg-[var(--color-warning-soft)] px-3 py-2 text-[13px] text-[var(--color-warning-ink)]"
              >
                {warn}
              </div>
            ))}

            {creativeQa?.measured_findings?.length ? (
              <div className="space-y-1.5 border-t border-[var(--color-border)] pt-2">
                <p className="text-[12px] font-semibold text-[var(--color-text)]">
                  Creative readability observations
                </p>
                <ul className="space-y-1 text-[12px] text-[var(--color-text-muted)]">
                  {creativeQa.measured_findings.map((finding, idx) => (
                    <li key={idx}>
                      <strong className="font-medium text-[var(--color-text)]">
                        {labelWords(finding.dimension)}:
                      </strong>{" "}
                      {finding.detail}
                    </li>
                  ))}
                </ul>
                {creativeQa.note ? (
                  <p className="text-[11px] text-[var(--color-text-muted)]">{creativeQa.note}</p>
                ) : null}
              </div>
            ) : null}

            {creativeQa?.coverage ? (
              <p className="text-sm text-[var(--color-text-muted)]">
                {creativeQa.coverage.budget_limited ? "The remaining budget could not cover frame-based creative review." :
                  creativeQa.coverage.samples.length > 0 ? `Creative review inspected ${creativeQa.coverage.samples.length} frame samples.` :
                    "Creative review used technical measurements."}{" "}
                {creativeQa.coverage.audio === "measured_levels" ? "Audio levels were measured." :
                  creativeQa.coverage.audio === "absent" ? "The video has no audio track." : "Audio quality is unassessed."}{" "}
                Watch the full video to assess motion, editing, and sound.
              </p>
            ) : null}

            {creativeQa?.subjective_judgments?.length ? (
              <div className="space-y-2 border-t border-[var(--color-border)] pt-2">
                <h3 className="text-[13px] font-semibold">Creative findings</h3>
                <ul className="space-y-2 text-sm">
                  {creativeQa.subjective_judgments.map((finding) => (
                    <li key={finding.issue_id}>
                      {finding.criterion ? <span className="block text-xs text-[var(--color-text-muted)]">
                        {labelWords(finding.criterion)} · {finding.severity}
                        {typeof finding.confidence === "number" ? ` · ${Math.round(finding.confidence * 100)}% model confidence` : ""}
                      </span> : null}
                      {finding.summary}
                      {finding.evidence_timestamps_seconds?.map((seconds) => (
                        <button type="button" key={seconds} className="ml-2 underline"
                          onClick={() => {
                            if (videoRef.current) {
                              videoRef.current.currentTime = seconds;
                              videoRef.current.focus();
                            }
                          }}>
                          {seconds.toFixed(2)}s
                        </button>
                      ))}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}

            {/* Immutable SHA-256 Checksum */}
            <div className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-3">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[12px] font-medium text-[var(--color-text-muted)]">
                  Immutable SHA-256 checksum
                </span>
                <button
                  type="button"
                  onClick={() => void handleCopyHash()}
                  className="inline-flex items-center gap-1 rounded-[4px] px-1.5 py-0.5 text-[11px] font-medium text-[var(--color-primary-ink)] hover:bg-white cursor-pointer"
                >
                  <Copy className="h-3 w-3" aria-hidden="true" />
                  <span>{copiedHash ? "Copied" : "Copy"}</span>
                </button>
              </div>
              <code className="mt-1 block break-all font-mono text-[11px] text-[var(--color-text)]">
                {selectedVersion.sha256}
              </code>
            </div>

            {/* Version comparison when multiple versions exist */}
            {versions.length > 1 && compareTarget ? (
              <details className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3">
                <summary className="inline-flex cursor-pointer items-center gap-1.5 text-[13px] font-semibold text-[var(--color-primary-ink)]">
                  <GitCompare className="h-4 w-4" aria-hidden="true" />
                  <span>
                    Compare v{selectedVersion.number} with v{compareTarget.number}
                  </span>
                </summary>
                <div className="mt-3 space-y-3">
                  <FormField label="Compare against version">
                    {({ id }) => (
                      <SelectNative
                        id={id}
                        value={compareTarget.id}
                        onChange={(e) => setCompareVersionId(e.target.value)}
                        className="min-h-[36px] text-[13px]"
                      >
                        {versions
                          .filter((v) => v.id !== selectedVersion.id)
                          .map((v) => (
                            <option key={v.id} value={v.id}>
                              Version {v.number} ({formatDateTime(v.created_at)})
                            </option>
                          ))}
                      </SelectNative>
                    )}
                  </FormField>
                  <dl className="grid grid-cols-2 gap-2 text-[12px]">
                    <div>
                      <dt className="text-[var(--color-text-muted)]">v{compareTarget.number} title</dt>
                      <dd className="font-medium text-[var(--color-text)]">
                        {compareTarget.spec?.title ?? compareTarget.metadata?.title ?? "Untitled"}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[var(--color-text-muted)]">v{selectedVersion.number} title</dt>
                      <dd className="font-medium text-[var(--color-text)]">
                        {spec?.title ?? selectedVersion.metadata?.title ?? "Untitled"}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[var(--color-text-muted)]">v{compareTarget.number} scenes</dt>
                      <dd className="tabular-nums font-medium text-[var(--color-text)]">
                        {compareTarget.spec?.scenes?.length ?? "—"}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[var(--color-text-muted)]">v{selectedVersion.number} scenes</dt>
                      <dd className="tabular-nums font-medium text-[var(--color-text)]">
                        {spec?.scenes?.length ?? "—"}
                      </dd>
                    </div>
                  </dl>
                  <div className="text-[11px] text-[var(--color-text-muted)]">
                    v{compareTarget.number} SHA-256:{" "}
                    <code className="font-mono">{compareTarget.sha256.slice(0, 16)}…</code>
                  </div>
                </div>
              </details>
            ) : null}

            {isAdmin ? (
              <DiagnosticsPanel
                title="Raw QA payload"
                description="FFprobe stream details and automated gate output."
                data={selectedVersion.qa}
              />
            ) : null}
          </Surface>

          {/* Explicit Decision Bar & Approval Form */}
          {reviewActionAllowed ? (
            <Surface padded="md" className="space-y-4 border-[var(--color-border)]">
              <div className="border-b border-[var(--color-border)] pb-3">
                <h3 className="text-[17px] font-semibold text-[var(--color-text)]">
                  Review decision
                </h3>
                <p className="mt-0.5 text-[13px] text-[var(--color-text-muted)]">
                  Approving locks this exact video checksum and release settings. Any later edit revokes prior approval.
                </p>
              </div>

              <FormField label="Publication title" helper="Up to 100 characters.">
                {({ id, describedBy }) => (
                  <Input
                    id={id}
                    aria-describedby={describedBy}
                    maxLength={100}
                    value={releaseTitle}
                    onChange={(e) => setReleaseTitle(e.target.value)}
                  />
                )}
              </FormField>

              <FormField label="Caption or description" optional>
                {({ id }) => (
                  <Textarea
                    id={id}
                    rows={3}
                    maxLength={2200}
                    value={releaseCaption}
                    onChange={(e) => setReleaseCaption(e.target.value)}
                  />
                )}
              </FormField>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <FormField label="Visibility">
                  {({ id }) => (
                    <SelectNative
                      id={id}
                      value={releasePrivacy}
                      onChange={(e) =>
                        setReleasePrivacy(e.target.value as "private" | "unlisted" | "public")
                      }
                    >
                      <option value="private">Private</option>
                      <option value="unlisted">Unlisted</option>
                      <option value="public">Public</option>
                    </SelectNative>
                  )}
                </FormField>
                <FormField label="Release time" optional helper="Local time; blank allows immediate queuing.">
                  {({ id, describedBy }) => (
                    <Input
                      id={id}
                      type="datetime-local"
                      aria-describedby={describedBy}
                      value={scheduledLocal}
                      onChange={(e) => setScheduledLocal(e.target.value)}
                    />
                  )}
                </FormField>
              </div>

              {accountsError ? <ErrorState error={accountsError} /> : null}
              <fieldset className="rounded-[8px] border border-[var(--color-border)] p-3 space-y-2">
                <legend className="px-1 text-[13px] font-semibold text-[var(--color-text)]">
                  Permitted publishing destinations
                </legend>
                {accountsLoading ? (
                  <p className="text-[12px] text-[var(--color-text-muted)]">Loading connected accounts…</p>
                ) : accounts.length > 0 ? (
                  <div className="space-y-2">
                    {accounts.map((account) => {
                      const ready = account.status === "ready";
                      const checked = selectedAccountIds.includes(account.id);
                      return (
                        <label
                          key={account.id}
                          className="flex items-center justify-between gap-2 text-[13px] text-[var(--color-text)] cursor-pointer"
                        >
                          <span className="inline-flex items-center gap-2">
                            <input
                              type="checkbox"
                              checked={checked}
                              disabled={!ready}
                              onChange={() => toggleAccount(account.id)}
                              className="h-4 w-4 accent-[var(--color-primary)]"
                            />
                            <span>{accountDisplayName(account)}</span>
                          </span>
                          <StatusBadge status={account.status} short />
                        </label>
                      );
                    })}
                  </div>
                ) : (
                  <p className="text-[12px] text-[var(--color-text-muted)]">
                    No destination channels connected. You can still approve this version for local MP4 download.
                  </p>
                )}
              </fieldset>

              <div className="space-y-2">
                <label className="flex items-center gap-2 text-[13px] text-[var(--color-text)] cursor-pointer">
                  <input
                    type="checkbox"
                    checked={madeForKids}
                    onChange={(e) => setMadeForKids(e.target.checked)}
                    className="h-4 w-4 accent-[var(--color-primary)]"
                  />
                  <span>Made for kids</span>
                </label>
                <label className="flex items-center gap-2 text-[13px] text-[var(--color-text)] cursor-pointer">
                  <input
                    type="checkbox"
                    checked={syntheticMedia}
                    onChange={(e) => setSyntheticMedia(e.target.checked)}
                    className="h-4 w-4 accent-[var(--color-primary)]"
                  />
                  <span>Contains synthetic or altered media requiring disclosure</span>
                </label>
              </div>

              <CreativeScorecardSection
                enabled={useScorecard}
                onToggle={setUseScorecard}
                value={scorecard}
                onChange={setScorecard}
                disabled={reviewMutation.isPending}
              />

              {/* Request changes feedback & scene reference notes */}
              <div className="space-y-3 border-t border-[var(--color-border)] pt-3">
                <FormField
                  label="Change request feedback"
                  optional
                  helper="Required when requesting changes or rejecting. Include timestamps or pick affected scenes."
                >
                  {({ id, describedBy }) => (
                    <Textarea
                      id={id}
                      aria-describedby={describedBy}
                      rows={3}
                      maxLength={4000}
                      value={changeComments}
                      onChange={(e) => {
                        setChangeComments(e.target.value);
                        if (validationError) setValidationError(null);
                      }}
                      placeholder="Example: At 0:12, slow down the chart transition and adjust voice emphasis."
                    />
                  )}
                </FormField>

                {canProduce && spec?.scenes?.length ? (
                  <details className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3">
                    <summary className="cursor-pointer text-[13px] font-semibold text-[var(--color-primary-ink)]">
                      Reference specific scenes ({selectedSceneIds.length} selected)
                    </summary>
                    <div className="mt-2 space-y-1.5">
                      {spec.scenes.map((scene) => (
                        <label
                          key={scene.id}
                          className="flex items-center gap-2 text-[13px] text-[var(--color-text)] cursor-pointer"
                        >
                          <input
                            type="checkbox"
                            checked={selectedSceneIds.includes(scene.id)}
                            onChange={() => toggleSceneId(scene.id)}
                            className="h-4 w-4 accent-[var(--color-primary)]"
                          />
                          <span className="tabular-nums text-[var(--color-text-muted)]">
                            {formatTimestamp(scene.start_seconds)}
                          </span>
                          <span>{scene.purpose}</span>
                        </label>
                      ))}
                    </div>
                  </details>
                ) : null}

                {canProduce ? (
                  <FormField
                    label="Additional revision budget (USD)"
                    optional={!hasQuote}
                    helper={
                      hasQuote
                        ? "Required for quoted productions when requesting a revision."
                        : "Optional spending cap increase for the revision pass."
                    }
                  >
                    {({ id, describedBy }) => (
                      <Input
                        id={id}
                        type="number"
                        min="0.01"
                        max="100"
                        step="0.01"
                        aria-describedby={describedBy}
                        value={additionalBudget}
                        onChange={(e) => setAdditionalBudget(e.target.value)}
                        placeholder="e.g. 1.50"
                      />
                    )}
                  </FormField>
                ) : null}
              </div>

              {validationError ? (
                <div
                  role="alert"
                  className="rounded-[8px] border border-[var(--color-border-danger)] bg-[var(--color-danger-soft)] px-3 py-2 text-[13px] text-[var(--color-danger-ink)]"
                >
                  {validationError}
                </div>
              ) : null}
              {reviewMutation.error ? <ErrorState error={reviewMutation.error} /> : null}
              {decisionSuccess ? (
                <div
                  role="status"
                  className="rounded-[8px] border border-[var(--color-border-success)] bg-[var(--color-success-soft)] px-3 py-2 text-[13px] font-medium text-[var(--color-success-ink)]"
                >
                  {decisionSuccess}
                </div>
              ) : null}

              {/* Explicit Decision Bar */}
              <div className="flex flex-wrap items-center gap-2 border-t border-[var(--color-border)] pt-3">
                {video.status !== "rejected" ? (
                  <Button
                    variant="primary"
                    disabled={reviewMutation.isPending || qaExplicitlyFailed}
                    onClick={openApproveConfirmation}
                  >
                    <Check className="h-4 w-4" aria-hidden="true" />
                    <span>Approve this version</span>
                  </Button>
                ) : null}
                {canProduce ? (
                  <Button
                    variant="outline"
                    disabled={reviewMutation.isPending}
                    pending={
                      reviewMutation.isPending && reviewMutation.variables?.decision === "revision"
                    }
                    pendingText="Requesting changes..."
                    onClick={() => submitChangeRequest("revision")}
                  >
                    <RotateCcw className="h-4 w-4" aria-hidden="true" />
                    <span>Request changes</span>
                  </Button>
                ) : null}
                {video.status !== "rejected" ? (
                  <Button
                    variant="dangerOutline"
                    disabled={reviewMutation.isPending}
                    pending={
                      reviewMutation.isPending && reviewMutation.variables?.decision === "reject"
                    }
                    pendingText="Rejecting..."
                    onClick={() => submitChangeRequest("reject")}
                  >
                    <span>Reject</span>
                  </Button>
                ) : null}
                {downloadHref ? (
                  <a
                    href={downloadHref}
                    download
                    className="inline-flex h-10 items-center gap-1.5 rounded-[8px] border border-[var(--color-border-strong)] bg-[var(--color-surface)] px-3 text-[13px] font-medium text-[var(--color-text)] hover:bg-[var(--color-surface-muted)]"
                  >
                    <Download className="h-4 w-4" aria-hidden="true" />
                    <span>Download MP4</span>
                  </a>
                ) : null}
              </div>
            </Surface>
          ) : null}

          {/* Publish Approved Version card */}
          {isCurrentVersion &&
          activeApproval &&
          ["approved", "scheduled", "publishing", "published"].includes(video.status) &&
          canPublish ? (
            <Surface padded="md" className="space-y-3 border-[var(--color-border)]">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-[16px] font-semibold text-[var(--color-text)]">
                  Publish approved version
                </h3>
                <Badge intent="success">SHA-256 locked</Badge>
              </div>
              {permittedAccounts.length > 0 ? (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    const chosen = publishAccountId || permittedAccounts[0]?.id;
                    if (!chosen) return;
                    publishMutation.mutate({
                      job_id: video.id,
                      account_id: chosen,
                      scheduled_at: activeApproval.release?.scheduled_at ?? undefined,
                    });
                  }}
                  className="space-y-3"
                >
                  <FormField label="Approved destination">
                    {({ id }) => (
                      <SelectNative
                        id={id}
                        value={publishAccountId || permittedAccounts[0]?.id || ""}
                        onChange={(e) => setPublishAccountId(e.target.value)}
                      >
                        {permittedAccounts.map((acc) => (
                          <option key={acc.id} value={acc.id}>
                            {accountDisplayName(acc)} ({labelWords(acc.status)})
                          </option>
                        ))}
                      </SelectNative>
                    )}
                  </FormField>
                  <p className="text-[12px] text-[var(--color-text-muted)]">
                    {activeApproval.release?.scheduled_at
                      ? `Approved release window: ${formatDateTime(activeApproval.release.scheduled_at)}`
                      : "Approved for immediate publishing queue."}
                  </p>
                  {publishMutation.error ? <ErrorState error={publishMutation.error} /> : null}
                  {publishMutation.isSuccess ? (
                    <div
                      role="status"
                      className="rounded-[8px] border border-[var(--color-border-success)] bg-[var(--color-success-soft)] px-3 py-2 text-[13px] text-[var(--color-success-ink)]"
                    >
                      Publication queued.{" "}
                      <Link to="/publishing" className="font-semibold underline">
                        Track status in Publishing
                      </Link>
                      .
                    </div>
                  ) : null}
                  <Button
                    type="submit"
                    variant="primary"
                    pending={publishMutation.isPending}
                    pendingText="Queuing release..."
                  >
                    <Send className="h-4 w-4" aria-hidden="true" />
                    <span>Publish</span>
                  </Button>
                </form>
              ) : (
                <p className="text-[13px] text-[var(--color-text-muted)]">
                  This approval does not include a connected destination channel. Use Download MP4 or re-approve with a connected channel.
                </p>
              )}
            </Surface>
          ) : null}
        </div>
      </div>

      {/* Multi-Platform Delivery Variants */}
      {deliveries &&
      (deliveries.materialization?.status === "failed" ||
        ["pending", "dispatching"].includes(deliveries.materialization?.status ?? "") ||
        (Array.isArray(deliveries.variants) && deliveries.variants.length === 0)) ? (
        <Surface padded="md" className="space-y-3 border-[var(--color-border)]">
          <h3 className="text-[16px] font-semibold text-[var(--color-text)]">Delivery preparation</h3>
          {deliveries.materialization?.error ? (
            <ErrorState error={deliveries.materialization.error} />
          ) : null}
          {["pending", "dispatching"].includes(deliveries.materialization?.status ?? "") ? (
            <p role="status" className="text-[13px] text-[var(--color-text-muted)]">
              Preparing platform-adapted delivery variants from the saved creative source.
            </p>
          ) : canProduce && onRecoverDeliveries ? (
            <Button
              variant="outline"
              size="sm"
              pending={recoveringDeliveries}
              pendingText="Preparing deliveries..."
              onClick={onRecoverDeliveries}
            >
              Prepare missing deliveries
            </Button>
          ) : null}
        </Surface>
      ) : null}

      {deliveries && Array.isArray(deliveries.variants) && deliveries.variants.length > 0 ? (
        <MultiPlatformDeliveries
          jobId={video.id}
          deliveries={deliveries}
          actor={user}
          accounts={accounts}
          onUpdated={onActionComplete}
        />
      ) : null}

      {/* Review history */}
      {video.reviews && video.reviews.length > 0 ? (
        <Surface padded="md" className="space-y-3 border-[var(--color-border)]">
          <h3 className="text-[16px] font-semibold text-[var(--color-text)]">Review history</h3>
          <ul className="divide-y divide-[var(--color-border)]">
            {video.reviews.map((rev) => {
              const sc = (rev as Review & { creative_scorecard?: { average_score?: number } | null })
                .creative_scorecard;
              return (
                <li key={rev.id} className="space-y-1.5 py-3 first:pt-0 last:pb-0">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge
                        intent={
                          rev.decision === "approve"
                            ? "success"
                            : rev.decision === "reject"
                              ? "danger"
                              : "attention"
                        }
                      >
                        {labelWords(rev.decision)}
                      </Badge>
                      {rev.revoked_at ? <Badge intent="neutral">Revoked</Badge> : null}
                      {sc?.average_score != null ? (
                        <Badge intent="brand">Scorecard avg {sc.average_score} / 5</Badge>
                      ) : null}
                    </div>
                    <span className="text-[12px] text-[var(--color-text-muted)]">
                      {formatDateTime(rev.created_at)}
                      {rev.reviewer_id ? ` · ${rev.reviewer_id}` : ""}
                    </span>
                  </div>
                  {rev.comments ? (
                    <p className="text-[13px] text-[var(--color-text)]">{rev.comments}</p>
                  ) : null}
                  {rev.asset_hash ? (
                    <p className="text-[12px] text-[var(--color-text-muted)]">
                      Bound SHA-256: <code className="font-mono">{rev.asset_hash.slice(0, 16)}…</code>
                    </p>
                  ) : null}
                </li>
              );
            })}
          </ul>
        </Surface>
      ) : null}

      {/* Confirmation Dialog with Exact SHA-256 Lock & Permitted Targets Disclosure */}
      <ConfirmAction
        open={confirmApproveOpen}
        onOpenChange={setConfirmApproveOpen}
        title="Approve this exact video version"
        description="Your approval cryptographically binds to this rendered MP4 checksum and release policy."
        confirmLabel="Confirm approval"
        pending={reviewMutation.isPending}
        onConfirm={confirmApprove}
      >
        <div className="space-y-2 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3 text-[13px]">
          <div>
            <span className="text-[var(--color-text-muted)]">Version:</span>{" "}
            <strong className="text-[var(--color-text)]">v{selectedVersion.number}</strong>
          </div>
          <div>
            <span className="text-[var(--color-text-muted)]">Locked SHA-256:</span>
            <code className="mt-0.5 block break-all font-mono text-[11px] text-[var(--color-text)]">
              {selectedVersion.sha256}
            </code>
          </div>
          <div>
            <span className="text-[var(--color-text-muted)]">Release title:</span>{" "}
            <strong className="text-[var(--color-text)]">{releaseTitle.trim()}</strong> ({releasePrivacy})
          </div>
          <div>
            <span className="text-[var(--color-text-muted)]">Permitted targets:</span>{" "}
            <strong className="text-[var(--color-text)]">{selectedApprovalTargetsText}</strong>
          </div>
          <div>
            <span className="text-[var(--color-text-muted)]">Schedule:</span>{" "}
            <span className="text-[var(--color-text)]">
              {scheduledLocal ? formatDateTime(new Date(scheduledLocal).toISOString()) : "Immediate queuing permitted"}
            </span>
          </div>
          {useScorecard ? (
            <div>
              <span className="text-[var(--color-text-muted)]">Creative scorecard:</span>{" "}
              <span className="text-[var(--color-text)]">14 criteria attached</span>
            </div>
          ) : null}
        </div>
      </ConfirmAction>
    </div>
  );
}
