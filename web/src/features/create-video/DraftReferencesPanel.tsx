import { useRef, useState, type ChangeEvent, type DragEvent, type KeyboardEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  FileAudio,
  Film,
  Image as ImageIcon,
  Loader2,
  ShieldAlert,
  Trash2,
  Upload,
} from "lucide-react";
import {
  ApiError,
  deleteDraftMedia,
  deleteProjectMedia,
  request,
  safeMedia,
  uploadDraftMedia,
  type DraftSession,
  type ReferenceAsset,
} from "../../lib/api-client";
import { cn } from "../../lib/cn";
import { presentError } from "../../lib/error-messages";
import { queryKeys } from "../../lib/query-keys";
import { Badge } from "../../design-system/components/Badge";
import { Button } from "../../design-system/components/Button";
import { Input, SelectNative } from "../../design-system/components/Input";
import { Surface } from "../../design-system/components/Surface";
import { FormField } from "../../design-system/patterns/FormField";
import { useCreateVideo } from "./CreateVideoContext";
import { REFERENCE_RIGHTS, REFERENCE_ROLES } from "./types";

type MediaKind = "image" | "video" | "audio";
type MediaListResponse = { assets: ReferenceAsset[]; upload_ready: boolean };

const ACCEPTED_MIME_BY_KIND: Record<MediaKind, string> = {
  image: "image/png,image/jpeg,image/webp,.png,.jpg,.jpeg,.webp",
  video: "video/mp4,.mp4",
  audio: "audio/wav,audio/mpeg,.wav,.mp3",
};

const ALL_ACCEPTED_FILES =
  "image/png,image/jpeg,image/webp,video/mp4,audio/wav,audio/mpeg,.png,.jpg,.jpeg,.webp,.mp4,.wav,.mp3";

const MAX_UPLOAD_BYTES = 8 * 1024 * 1024;
const MAX_REFERENCES_PER_VIDEO = 8;

interface PendingUploadItem {
  tempId: string;
  fileName: string;
  kind: MediaKind;
  role: string;
  rights: "inspiration_only" | "authorized_reuse";
}

function inferKindFromFile(file: File): MediaKind | null {
  const type = file.type.toLowerCase();
  const name = file.name.toLowerCase();
  if (type === "image/png" || type === "image/jpeg" || type === "image/webp" || /\.(png|jpe?g|webp)$/.test(name)) {
    return "image";
  }
  if (type === "video/mp4" || name.endsWith(".mp4")) {
    return "video";
  }
  if (type === "audio/wav" || type === "audio/mpeg" || type === "audio/mp3" || /\.(wav|mp3)$/.test(name)) {
    return "audio";
  }
  return null;
}

function formatAssetMetadata(asset: ReferenceAsset): string {
  const d = asset.details;
  if (!d) return "Inspected media";
  return [
    d.original_format,
    d.width && d.height ? `${d.width} × ${d.height}` : null,
    d.duration_seconds != null ? `${d.duration_seconds.toFixed(1)}s` : null,
    d.fps ? `${d.fps} fps` : null,
    d.sample_rate ? `${Math.round(d.sample_rate / 1000)} kHz` : null,
  ]
    .filter(Boolean)
    .join(" · ");
}

function AssetThumbnail({ asset, parentId }: { asset: ReferenceAsset; parentId: string }) {
  const rawUrl = asset.url || `/api/v1/projects/${encodeURIComponent(parentId)}/media/${encodeURIComponent(asset.id)}`;
  const src = safeMedia(rawUrl);
  const [failed, setFailed] = useState(false);

  if (!src || failed) {
    return (
      <div className="flex h-20 w-28 shrink-0 items-center justify-center rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]">
        {asset.mime === "video/mp4" ? (
          <Film className="h-5 w-5" aria-hidden="true" />
        ) : asset.mime === "audio/wav" ? (
          <FileAudio className="h-5 w-5" aria-hidden="true" />
        ) : (
          <ImageIcon className="h-5 w-5" aria-hidden="true" />
        )}
      </div>
    );
  }

  if (asset.mime === "video/mp4") {
    return (
      <video
        src={src}
        controls
        preload="metadata"
        playsInline
        aria-label={asset.label}
        onError={() => setFailed(true)}
        className="h-24 w-40 shrink-0 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-stage-video)] object-contain"
      />
    );
  }

  if (asset.mime === "audio/wav") {
    return (
      <div className="flex w-52 shrink-0 flex-col gap-1.5 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-2">
        <div className="flex items-center gap-1.5 text-[12px] font-medium text-[var(--color-text-muted)]">
          <FileAudio className="h-4 w-4" aria-hidden="true" />
          <span>Audio reference</span>
        </div>
        <audio src={src} controls preload="metadata" aria-label={asset.label} className="h-8 w-full" />
      </div>
    );
  }

  return (
    <img
      src={src}
      alt={asset.label}
      loading="lazy"
      decoding="async"
      onError={() => setFailed(true)}
      className="h-20 w-28 shrink-0 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-muted)] object-contain"
    />
  );
}

export function DraftReferencesPanel() {
  const queryClient = useQueryClient();
  const {
    state,
    updateState,
    selectedProject,
    draftSession,
    draftLoading,
    draftExpiredError,
    ensureDraft,
    resetExpiredDraft,
    setDraftSessionData,
  } = useCreateVideo();

  const fileInputRef = useRef<HTMLInputElement>(null);
  const [kind, setKind] = useState<MediaKind>("image");
  const [role, setRole] = useState<string>("visual");
  const [rights, setRights] = useState<"inspiration_only" | "authorized_reuse">("inspiration_only");
  const [label, setLabel] = useState<string>("");
  const [dragActive, setDragActive] = useState<boolean>(false);
  const [pendingUploads, setPendingUploads] = useState<PendingUploadItem[]>([]);
  const [localError, setLocalError] = useState<string | null>(null);
  const [serverError, setServerError] = useState<unknown>(null);
  const [deletingAssetId, setDeletingAssetId] = useState<string | null>(null);

  const projectMediaQuery = useQuery({
    queryKey: queryKeys.projectMedia(state.projectId),
    queryFn: () => request<MediaListResponse>(`/projects/${encodeURIComponent(state.projectId)}/media`),
    enabled: Boolean(state.projectId),
  });

  const projectAssets = projectMediaQuery.data?.assets ?? [];
  const draftAssets = draftSession?.assets ?? [];
  const activeProjectMode = Boolean(state.projectId);

  const toggleAssetSelection = (assetId: string, checked: boolean) => {
    updateState((prev) => {
      const current = prev.referenceAssetIds;
      if (checked) {
        if (current.includes(assetId) || current.length >= MAX_REFERENCES_PER_VIDEO) return prev;
        return { ...prev, referenceAssetIds: [...current, assetId] };
      }
      return { ...prev, referenceAssetIds: current.filter((id) => id !== assetId) };
    });
  };

  const handleFiles = async (files: FileList | File[] | null) => {
    if (!files || files.length === 0) return;
    setLocalError(null);
    setServerError(null);

    const fileList = Array.from(files);
    if (fileList.length > 4) {
      setLocalError("Upload up to 4 files at a time so each reference can be inspected cleanly.");
      return;
    }

    if (role === "source" && rights !== "authorized_reuse") {
      setLocalError(
        "Source material requires 'Authorized reuse' usage permission before uploading. Change usage permission or pick an inspiration role."
      );
      return;
    }

    for (const file of fileList) {
      if (!file.size) {
        setLocalError(`"${file.name}" is empty. Choose a valid media file.`);
        continue;
      }
      if (file.size > MAX_UPLOAD_BYTES) {
        setLocalError(`"${file.name}" exceeds the 8 MiB limit. Export a smaller file and try again.`);
        continue;
      }
      const detectedKind = inferKindFromFile(file);
      const effectiveKind = detectedKind ?? kind;
      if (!detectedKind) {
        setLocalError(`"${file.name}" is not a supported PNG, JPEG, WebP, MP4, WAV, or MP3 file.`);
        continue;
      }

      const tempId = `${file.name}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      const assetLabel = label.trim() || file.name.slice(0, 160);

      setPendingUploads((prev) => [
        ...prev,
        { tempId, fileName: file.name, kind: effectiveKind, role, rights },
      ]);

      try {
        let uploadedAsset: ReferenceAsset;
        if (activeProjectMode && projectMediaQuery.data?.upload_ready !== false) {
          const qs = new URLSearchParams({ role, rights, kind: effectiveKind });
          uploadedAsset = await request<ReferenceAsset>(
            `/projects/${encodeURIComponent(state.projectId)}/media?${qs.toString()}`,
            {
              method: "POST",
              body: file,
              referenceLabel: assetLabel,
            }
          );
          queryClient.setQueryData<MediaListResponse>(queryKeys.projectMedia(state.projectId), (cur) =>
            cur
              ? { ...cur, assets: [uploadedAsset, ...cur.assets.filter((a) => a.id !== uploadedAsset.id)] }
              : { assets: [uploadedAsset], upload_ready: true }
          );
        } else {
          const draft = await ensureDraft();
          uploadedAsset = await uploadDraftMedia(draft.id, file, {
            label: assetLabel,
            role,
            rights,
            kind: effectiveKind,
          });
          const latest = queryClient.getQueryData<DraftSession>(queryKeys.draft(draft.id)) ?? draft;
          setDraftSessionData({
            ...latest,
            assets: [uploadedAsset, ...latest.assets.filter((a) => a.id !== uploadedAsset.id)],
          });
        }

        updateState((prev) => {
          if (
            prev.referenceAssetIds.includes(uploadedAsset.id) ||
            prev.referenceAssetIds.length >= MAX_REFERENCES_PER_VIDEO
          ) {
            return prev;
          }
          return {
            ...prev,
            referenceAssetIds: [...prev.referenceAssetIds, uploadedAsset.id],
          };
        });
        setLabel("");
      } catch (err) {
        if (err instanceof ApiError && (err.status === 410 || err.code === "DRAFT_EXPIRED")) {
          resetExpiredDraft();
        }
        setServerError(err);
      } finally {
        setPendingUploads((prev) => prev.filter((item) => item.tempId !== tempId));
      }
    }

    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  };

  const deleteMutation = useMutation({
    mutationFn: async ({ assetId, parentKind }: { assetId: string; parentKind: "draft" | "project" }) => {
      setDeletingAssetId(assetId);
      setServerError(null);
      if (parentKind === "draft" && state.draftId) {
        await deleteDraftMedia(state.draftId, assetId);
        return { assetId, parentKind, parentId: state.draftId };
      }
      if (parentKind === "project" && state.projectId) {
        await deleteProjectMedia(state.projectId, assetId);
        return { assetId, parentKind, parentId: state.projectId };
      }
      throw new Error("Missing parent container for deletion.");
    },
    onSuccess: ({ assetId, parentKind, parentId }) => {
      if (parentKind === "draft") {
        const current = queryClient.getQueryData<DraftSession>(queryKeys.draft(parentId));
        if (current) {
          setDraftSessionData({
            ...current,
            assets: current.assets.filter((a) => a.id !== assetId),
          });
        }
      } else {
        queryClient.setQueryData<MediaListResponse>(queryKeys.projectMedia(parentId), (cur) =>
          cur ? { ...cur, assets: cur.assets.filter((a) => a.id !== assetId) } : cur
        );
      }
      updateState((prev) => ({
        ...prev,
        referenceAssetIds: prev.referenceAssetIds.filter((id) => id !== assetId),
      }));
    },
    onError: (err) => {
      setServerError(err);
    },
    onSettled: () => {
      setDeletingAssetId(null);
    },
  });

  const onFileInputChange = (e: ChangeEvent<HTMLInputElement>) => {
    void handleFiles(e.target.files);
  };

  const onDragOver = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(true);
  };

  const onDragLeave = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
  };

  const onDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
    void handleFiles(e.dataTransfer.files);
  };

  const onDropzoneKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      fileInputRef.current?.click();
    }
  };

  const roleMeta = REFERENCE_ROLES.find((r) => r.value === role);
  const uploadUnavailable = activeProjectMode
    ? projectMediaQuery.data?.upload_ready === false
    : draftSession?.upload_ready === false;

  const expiredPresentation = draftExpiredError ? presentError(draftExpiredError) : null;
  const serverPresentation = serverError ? presentError(serverError) : null;

  const combinedAssets: Array<{ asset: ReferenceAsset; parentKind: "project" | "draft"; parentId: string }> = [
    ...projectAssets.map((asset) => ({ asset, parentKind: "project" as const, parentId: state.projectId })),
    ...draftAssets
      .filter((da) => !projectAssets.some((pa) => pa.id === da.id))
      .map((asset) => ({ asset, parentKind: "draft" as const, parentId: state.draftId ?? "" })),
  ];

  const selectedCount = state.referenceAssetIds.length;

  return (
    <Surface padded="md" className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[var(--color-border)] pb-3">
        <div>
          <h3 className="text-[16px] font-semibold text-[var(--color-text)]">
            Visual &amp; audio references
          </h3>
          <p className="mt-0.5 text-[13px] text-[var(--color-text-muted)]">
            {activeProjectMode
              ? `Attach saved references from ${selectedProject?.name || "this project"} or upload new files directly here.`
              : "Attach images, video clips, or audio references right now — Studio creates a temporary draft automatically without leaving this page."}
          </p>
        </div>
        <Badge intent={selectedCount > 0 ? "brand" : "neutral"}>
          {selectedCount} of {MAX_REFERENCES_PER_VIDEO} selected
        </Badge>
      </div>

      {expiredPresentation ? (
        <div
          role="alert"
          className="flex flex-col gap-3 rounded-[8px] border border-[var(--color-border-warning)] bg-[var(--color-warning-soft)] p-3 sm:flex-row sm:items-center sm:justify-between"
        >
          <div className="flex items-start gap-2.5">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[var(--color-warning-ink)]" aria-hidden="true" />
            <div className="text-[13px]">
              <p className="font-semibold text-[var(--color-warning-ink)]">{expiredPresentation.humanTitle}</p>
              <p className="mt-0.5 text-[var(--color-text)]">{expiredPresentation.explanation}</p>
            </div>
          </div>
          <Button
            variant="outline"
            size="sm"
            className="shrink-0 bg-white"
            onClick={() => {
              resetExpiredDraft();
              void ensureDraft();
            }}
          >
            Start fresh draft
          </Button>
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <FormField label="Reference type">
          {({ id }) => (
            <SelectNative
              id={id}
              value={kind}
              onChange={(e) => setKind(e.target.value as MediaKind)}
            >
              <option value="image">Still image (PNG, JPG, WebP)</option>
              <option value="video">Video clip (MP4)</option>
              <option value="audio">Audio clip (WAV, MP3)</option>
            </SelectNative>
          )}
        </FormField>

        <FormField label="Reference role" helper={roleMeta?.hint}>
          {({ id, describedBy }) => (
            <SelectNative
              id={id}
              aria-describedby={describedBy}
              value={role}
              onChange={(e) => {
                setRole(e.target.value);
                setLocalError(null);
              }}
            >
              {REFERENCE_ROLES.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </SelectNative>
          )}
        </FormField>

        <FormField label="Usage permission">
          {({ id }) => (
            <SelectNative
              id={id}
              value={rights}
              onChange={(e) => {
                setRights(e.target.value as "inspiration_only" | "authorized_reuse");
                setLocalError(null);
              }}
            >
              {REFERENCE_RIGHTS.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </SelectNative>
          )}
        </FormField>

        <FormField label="Reference label" optional helper="Defaults to filename.">
          {({ id, describedBy }) => (
            <Input
              id={id}
              aria-describedby={describedBy}
              maxLength={160}
              value={label}
              placeholder="e.g. Hero mascot sheet"
              onChange={(e) => setLabel(e.target.value)}
            />
          )}
        </FormField>
      </div>

      {role === "source" ? (
        <div
          role="note"
          className={cn(
            "flex items-start gap-2.5 rounded-[8px] border p-3 text-[13px]",
            rights === "authorized_reuse"
              ? "border-[var(--color-border-brand)] bg-[var(--color-primary-soft)] text-[var(--color-primary-ink)]"
              : "border-[var(--color-border-warning)] bg-[var(--color-warning-soft)] text-[var(--color-warning-ink)]"
          )}
        >
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <div>
            <span className="font-semibold">Authorized source guardrail: </span>
            <span>
              Uploading media as <strong>Authorized source</strong> requires{" "}
              <strong>Authorized reuse</strong> permission. Never upload third-party copyrighted footage as reusable source material without license rights.
            </span>
          </div>
        </div>
      ) : null}

      {uploadUnavailable ? (
        <div
          role="status"
          className="rounded-[8px] border border-[var(--color-border-warning)] bg-[var(--color-warning-soft)] p-3 text-[13px] text-[var(--color-warning-ink)]"
        >
          Reference uploads are unavailable until the isolated media inspector runtime is running. You can still attach previously saved references below.
        </div>
      ) : (
        <div
          role="button"
          tabIndex={0}
          aria-label="Drop reference files here or press Enter to choose files"
          onDragEnter={onDragOver}
          onDragOver={onDragOver}
          onDragLeave={onDragLeave}
          onDrop={onDrop}
          onKeyDown={onDropzoneKeyDown}
          className={cn(
            "flex flex-col items-center justify-center gap-3 rounded-[10px] border-2 border-dashed px-4 py-6 text-center transition-colors cursor-pointer",
            "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--color-focus)]",
            dragActive
              ? "border-[var(--color-primary)] bg-[var(--color-primary-soft)]"
              : "border-[var(--color-border-strong)] bg-[var(--color-surface-subtle)] hover:border-[var(--color-primary)]"
          )}
        >
          <div className="flex h-10 w-10 items-center justify-center rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-primary)]">
            <Upload className="h-5 w-5" aria-hidden="true" />
          </div>
          <div className="space-y-1">
            <p className="text-[14px] font-medium text-[var(--color-text)]">
              Drag and drop image, video, or audio references here
            </p>
            <p className="text-[12px] text-[var(--color-text-muted)]">
              PNG, JPEG, WebP, H.264 MP4, WAV, or MP3 · Max 8 MiB per file (up to 30s for clips)
            </p>
          </div>
          <div className="flex flex-wrap items-center justify-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="bg-white"
              onClick={(e) => {
                e.stopPropagation();
                fileInputRef.current?.click();
              }}
            >
              <Upload className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Choose reference file</span>
            </Button>
          </div>
          <input
            ref={fileInputRef}
            type="file"
            aria-label="Choose reference file"
            accept={ACCEPTED_MIME_BY_KIND[kind] || ALL_ACCEPTED_FILES}
            multiple
            className="sr-only"
            onChange={onFileInputChange}
          />
        </div>
      )}

      {pendingUploads.length > 0 ? (
        <div role="status" aria-live="polite" className="space-y-2">
          {pendingUploads.map((item) => (
            <div
              key={item.tempId}
              className="flex items-center justify-between gap-3 rounded-[8px] border border-[var(--color-border-info)] bg-[var(--color-info-soft)] px-3 py-2 text-[13px] text-[var(--color-info-ink)]"
            >
              <div className="flex items-center gap-2 min-w-0">
                <Loader2 className="h-4 w-4 shrink-0 animate-spin" aria-hidden="true" />
                <span className="truncate font-medium">Uploading {item.fileName}…</span>
              </div>
              <span className="shrink-0 text-[12px]">Inspecting &amp; normalizing</span>
            </div>
          ))}
        </div>
      ) : null}

      {localError ? (
        <div
          role="alert"
          className="rounded-[8px] border border-[var(--color-border-danger)] bg-[var(--color-danger-soft)] px-3 py-2.5 text-[13px] font-medium text-[var(--color-danger-ink)]"
        >
          {localError}
        </div>
      ) : null}

      {serverPresentation ? (
        <div
          role="alert"
          className={cn(
            "rounded-[8px] border px-3 py-2.5 text-[13px]",
            serverPresentation.severity === "attention"
              ? "border-[var(--color-border-warning)] bg-[var(--color-warning-soft)] text-[var(--color-warning-ink)]"
              : "border-[var(--color-border-danger)] bg-[var(--color-danger-soft)] text-[var(--color-danger-ink)]"
          )}
        >
          <p className="font-semibold">{serverPresentation.humanTitle}</p>
          <p className="mt-0.5 text-[var(--color-text)]">{serverPresentation.explanation}</p>
          <p className="mt-0.5 text-[12px] text-[var(--color-text-muted)]">
            {serverPresentation.nextAction} · Code: <code>{serverPresentation.supportCode}</code>
          </p>
        </div>
      ) : null}

      {draftLoading || projectMediaQuery.isLoading ? (
        <p className="text-[13px] text-[var(--color-text-muted)]" role="status">
          Loading saved references…
        </p>
      ) : null}

      {combinedAssets.length > 0 ? (
        <div className="space-y-3">
          <label className="flex items-start gap-2.5 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3 text-[13px] cursor-pointer">
            <input
              type="checkbox"
              className="mt-0.5 h-4 w-4 accent-[var(--color-primary)]"
              checked={state.referenceVision}
              onChange={(e) => updateState({ referenceVision: e.target.checked })}
            />
            <span>
              <span className="block font-medium text-[var(--color-text)]">
                Allow the creative AI model to inspect eligible still images directly
              </span>
              <span className="block text-[12px] text-[var(--color-text-muted)]">
                Compatible vision models can inspect up to 4 normalized stills; other models receive measured text &amp; color observations.
              </span>
            </span>
          </label>

          <ul className="space-y-2.5" aria-label="Attached references">
            {combinedAssets.map(({ asset, parentKind, parentId }) => {
              const isSelected = state.referenceAssetIds.includes(asset.id);
              const needsRightsFix = asset.role === "source" && asset.rights !== "authorized_reuse";
              const isReadyToUse = isSelected && !needsRightsFix && Boolean(asset.details);
              const selectionDisabled = !isSelected && selectedCount >= MAX_REFERENCES_PER_VIDEO;
              const roleLabel = REFERENCE_ROLES.find((r) => r.value === asset.role)?.label ?? asset.role;

              return (
                <li
                  key={asset.id}
                  className={cn(
                    "flex flex-col gap-3 rounded-[10px] border p-3 sm:flex-row sm:items-start sm:justify-between",
                    isSelected
                      ? "border-[var(--color-primary)] bg-[var(--color-primary-soft)]/35"
                      : "border-[var(--color-border)] bg-[var(--color-surface)]"
                  )}
                >
                  <div className="flex flex-col gap-3 sm:flex-row sm:items-start min-w-0 flex-1">
                    <AssetThumbnail asset={asset} parentId={parentId} />
                    <div className="min-w-0 flex-1 space-y-1.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <label className="flex items-center gap-2 cursor-pointer">
                          <input
                            type="checkbox"
                            className="h-4 w-4 accent-[var(--color-primary)]"
                            checked={isSelected}
                            disabled={selectionDisabled}
                            onChange={(e) => toggleAssetSelection(asset.id, e.target.checked)}
                          />
                          <span className="font-semibold text-[14px] text-[var(--color-text)] break-words">
                            {asset.label}
                          </span>
                        </label>
                        {isReadyToUse ? (
                          <Badge intent="success">
                            <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                            <span>Ready for video</span>
                          </Badge>
                        ) : needsRightsFix ? (
                          <Badge intent="attention">Rights confirmation needed</Badge>
                        ) : (
                          <Badge intent="neutral">Uploaded (not attached)</Badge>
                        )}
                        <Badge intent="neutral">
                          {parentKind === "draft" ? "Draft upload" : "Project media"}
                        </Badge>
                      </div>

                      <p className="text-[12px] text-[var(--color-text-muted)]">
                        {roleLabel} · {asset.rights === "authorized_reuse" ? "Authorized reuse" : "Inspiration only"}
                      </p>

                      <p className="tabular-nums text-[12px] text-[var(--color-text-muted)]">
                        {formatAssetMetadata(asset)}
                      </p>

                      {asset.details?.palette_on_white?.length ? (
                        <div className="flex items-center gap-1.5" role="group" aria-label="Detected color palette">
                          <span className="text-[11px] text-[var(--color-text-muted)]">Palette:</span>
                          {asset.details.palette_on_white.map((hex) => (
                            <span
                              key={hex}
                              title={hex}
                              aria-label={hex}
                              role="img"
                              className="inline-block h-3.5 w-3.5 rounded-[4px] border border-[var(--color-border-strong)]"
                              style={{ backgroundColor: hex }}
                            />
                          ))}
                        </div>
                      ) : null}

                      {asset.interpretation?.decision === "accepted" ? (
                        <p className="rounded-[6px] border border-[var(--color-border)] bg-white px-2.5 py-1.5 text-[12px] text-[var(--color-text)]">
                          Guidance: {asset.interpretation.note}
                        </p>
                      ) : null}
                    </div>
                  </div>

                  <div className="flex shrink-0 items-center gap-2 self-end sm:self-start">
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      aria-label={`Remove ${asset.label}`}
                      pending={deletingAssetId === asset.id}
                      pendingText="Removing…"
                      onClick={() => deleteMutation.mutate({ assetId: asset.id, parentKind })}
                    >
                      <Trash2 className="h-4 w-4 text-[var(--color-danger-ink)]" aria-hidden="true" />
                      <span>Remove</span>
                    </Button>
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      ) : (
        <p className="text-[13px] text-[var(--color-text-muted)]">
          No references yet. Optional: drop files above or continue.
        </p>
      )}
    </Surface>
  );
}
