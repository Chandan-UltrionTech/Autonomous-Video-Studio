import { useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Check, Download, ExternalLink, Pencil, RotateCcw, Send } from "lucide-react";
import {
  createIdempotencyKey,
  request,
  safeExternal,
  safeMedia,
  type Account,
  type DeliveryVariant,
  type Identity,
  type JobDeliveriesResponse,
} from "../../lib/api-client";
import { hasCapability } from "../../lib/permissions";
import { queryKeys } from "../../lib/query-keys";
import { Badge } from "../../design-system/components/Badge";
import { Button } from "../../design-system/components/Button";
import { Input, SelectNative, Textarea } from "../../design-system/components/Input";
import { StatusBadge } from "../../design-system/components/StatusBadge";
import { Surface } from "../../design-system/components/Surface";
import { ConfirmAction } from "../../design-system/patterns/ConfirmAction";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { FormField } from "../../design-system/patterns/FormField";

function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 KB";
  return bytes >= 1048576 ? `${(bytes / 1048576).toFixed(1)} MB` : `${Math.ceil(bytes / 1024)} KB`;
}

function labelWords(value: string): string {
  return value.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
}

function accountDisplayName(account: Account): string {
  return account.label ?? account.name ?? labelWords(account.platform ?? account.provider ?? account.id);
}

function DeliveryVariantCard({
  jobId,
  variant,
  actor,
  accounts,
  onUpdated,
}: {
  jobId: string;
  variant: DeliveryVariant;
  actor: Identity | null;
  accounts: Account[];
  onUpdated?: () => void;
}) {
  const qc = useQueryClient();
  const keyMap = useRef(new Map<string, string>());
  const stableKey = (payload: unknown) => {
    const sig = JSON.stringify(payload);
    let existing = keyMap.current.get(sig);
    if (!existing) {
      existing = createIdempotencyKey();
      keyMap.current.set(sig, existing);
    }
    return existing;
  };

  const [safeZoneOn, setSafeZoneOn] = useState(false);
  const [editingMeta, setEditingMeta] = useState(false);
  const [confirmApproveOpen, setConfirmApproveOpen] = useState(false);
  const [useGlobalSchedule, setUseGlobalSchedule] = useState(false);
  const [title, setTitle] = useState(variant.metadata.title ?? "");
  const [caption, setCaption] = useState(variant.metadata.caption ?? "");
  const [privacy, setPrivacy] = useState(variant.metadata.privacy ?? "private");

  const canProduce = hasCapability(actor, "produce");
  const canReview = hasCapability(actor, "review");
  const canPublish = hasCapability(actor, "publish");

  const formatClass = variant.surface === "standard" || variant.width > variant.height ? "long_form" : "shorts";
  const nextSlotQuery = useQuery({
    queryKey: ["global-schedule-next-slot", variant.account_id, formatClass],
    queryFn: () =>
      request<{ account_id: string; format_class: string; next_slot_utc: string | null }>(
        `/schedules/global/next-slot?account_id=${encodeURIComponent(variant.account_id || "")}&format_class=${encodeURIComponent(formatClass)}`
      ),
    enabled: Boolean(useGlobalSchedule && variant.account_id && variant.status === "approved"),
  });

  const invalidate = async () => {
    await Promise.all([
      qc.invalidateQueries({ queryKey: queryKeys.videoDeliveries(jobId) }),
      qc.invalidateQueries({ queryKey: queryKeys.video(jobId) }),
      qc.invalidateQueries({ queryKey: queryKeys.publications() }),
      qc.invalidateQueries({ queryKey: ["studio"] }),
    ]);
    onUpdated?.();
  };

  const saveMeta = useMutation({
    mutationFn: () =>
      request(`/deliveries/${encodeURIComponent(variant.id)}/metadata`, {
        method: "PATCH",
        body: { metadata: { title: title.trim(), caption, privacy } },
      }),
    onSuccess: async () => {
      setEditingMeta(false);
      await invalidate();
    },
  });

  const campaignMaster = Boolean(variant.campaign_id && variant.platform === "youtube" && variant.surface === "standard");
  const [coverId, setCoverId] = useState("");
  const options = useQuery({
    queryKey: ["cover-options", variant.id],
    enabled: canProduce && campaignMaster,
    queryFn: () => request<{id:string; label:string; sha256:string; url:string}[]>(`/deliveries/${variant.id}/cover-options`),
  });
  const candidate = options.data?.find(o=>o.id===coverId);
  const changeCover = useMutation({
    mutationFn: () => request(`/deliveries/${variant.id}/cover`, {
      method:"PATCH", body:{asset_id:candidate?.id,asset_sha256:candidate?.sha256,previous_sha256:variant.cover_sha256 ?? null},
    }),
    onSuccess: async () => {setCoverId(""); await invalidate();},
  });
  const [slotTime, setSlotTime] = useState("");
  const slot = variant.reservation;
  const reserve = useMutation({
    mutationFn: (action: "reserve" | "edit" | "cancel") => slot && action==="edit"
      ? request(`/release-reservations/${slot.id}`, {method:"PATCH", body:{
          expected_revision:slot.revision, scheduled_at:slotTime+":00+05:30",
        }})
      : slot
      ? request(`/release-reservations/${slot.id}?expected_revision=${slot.revision}`, { method: "DELETE" })
      : request(`/deliveries/${variant.id}/reserve`, {
          method: "POST", idempotencyKey: crypto.randomUUID(),
          body: { campaign_id: variant.campaign_id, account_id: variant.account_id,
                  scheduled_at: slotTime + ":00+05:30", display_timezone: "Asia/Kolkata" },
        }),
    onSuccess: () => {setSlotTime(""); return invalidate();},
  });

  const approveVariant = useMutation({
    mutationFn: () => {
      const payload = {
        asset_hash: variant.media_sha256,
        ...(campaignMaster ? {cover_sha256:variant.cover_sha256} : {}),
        ...(slot ? {metadata: {scheduled_at: slot.scheduled_at_utc}} : {metadata_sha256: variant.metadata_sha256}),
        account_id: variant.account_id ?? undefined,
        confirm_publish_policy: true,
        comments: `Approved ${variant.platform} ${variant.surface}`,
      };
      return request(`/deliveries/${encodeURIComponent(variant.id)}/approve`, {
        method: "POST",
        idempotencyKey: stableKey({ op: "approve-var", id: variant.id, reservation: slot?.id, revision: slot?.revision, ...payload }),
        body: payload,
      });
    },
    onSuccess: async () => {
      setConfirmApproveOpen(false);
      await invalidate();
    },
  });

  const publishVariant = useMutation({
    mutationFn: () => {
      const payload = {
        account_id: variant.account_id ?? undefined,
        scheduled_at: variant.campaign_id ? variant.metadata.scheduled_at : undefined,
        use_global_schedule: !variant.campaign_id && useGlobalSchedule || undefined,
      };
      return request(`/deliveries/${encodeURIComponent(variant.id)}/publish`, {
        method: "POST",
        idempotencyKey: stableKey({ op: "publish-var", id: variant.id, sha: variant.media_sha256, reservation: slot?.id, revision: slot?.revision, ...payload }),
        body: payload,
      });
    },
    onSuccess: invalidate,
  });

  const retryPublish = useMutation({
    mutationFn: () =>
      request(`/deliveries/${encodeURIComponent(variant.id)}/retry-publish`, {
        method: "POST",
      }),
    onSuccess: invalidate,
  });

  const sz = variant.safe_zone_rules;
  const account = accounts.find((a) => a.id === variant.account_id);
  const mediaSrc = safeMedia(variant.urls?.media ?? variant.preview_url);
  const dlSrc = safeMedia(variant.urls?.download ?? variant.download_url);
  const coverSrc = safeMedia((variant.urls?.cover ?? variant.cover_url) ?? undefined);
  const capSrc = safeMedia((variant.urls?.captions ?? variant.captions_url) ?? undefined);
  const latestPub = variant.publications?.[0];
  const card = latestPub?.distribution;
  const remoteLink = latestPub?.remote_url ? safeExternal(latestPub.remote_url) : undefined;

  return (
    <Surface padded="md" className="space-y-3 border-[var(--color-border)]">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h4 className="text-[15px] font-semibold text-[var(--color-text)]">
            {labelWords(variant.platform)} {labelWords(variant.surface)}
          </h4>
          <p className="flex flex-wrap gap-x-2 text-[12px] text-[var(--color-text-muted)]">
            <span>{variant.width} × {variant.height}</span>
            <span>{variant.fps} fps</span>
            <span>{variant.codec.toUpperCase()}</span>
            <span>{formatBytes(variant.file_size)}</span>
          </p>
        </div>
        <StatusBadge status={variant.status} short />
      </div>

      <div className="flex flex-wrap items-center gap-2 text-[12px]">
        <Badge intent={variant.qa.passed ? "success" : "danger"}>
          {variant.qa.passed ? "Platform QA passed" : "QA issues"}
        </Badge>
        <Badge intent="neutral">{labelWords(variant.adaptation_strategy)}</Badge>
        {variant.qa.faststart ? <Badge intent="neutral">Faststart MP4</Badge> : null}
        {account ? <Badge intent="brand">{accountDisplayName(account)}</Badge> : null}
      </div>

      {mediaSrc ? (
        <div className="relative overflow-hidden rounded-[8px] bg-[var(--color-stage-dark)]">
          <video
            controls
            playsInline
            preload="metadata"
            poster={coverSrc}
            src={mediaSrc}
            aria-label={`${labelWords(variant.platform)} ${labelWords(variant.surface)} preview`}
            className="mx-auto block max-h-[340px] w-full object-contain"
          >
            {capSrc ? <track kind="captions" src={capSrc} label="Captions" /> : null}
          </video>
          {safeZoneOn && sz ? (
            <div
              aria-label="Platform safe-zone guide"
              className="pointer-events-none absolute inset-0 border-2 border-dashed border-white/60"
            >
              <div
                className="absolute border-2 border-dashed border-[var(--color-safe-zone)] bg-[var(--color-safe-zone-soft)]"
                style={{
                  top: `${sz.top_pct ?? 10}%`,
                  bottom: `${sz.bottom_pct ?? 18}%`,
                  left: `${sz.left_pct ?? 6}%`,
                  right: `${sz.right_pct ?? 12}%`,
                }}
              />
            </div>
          ) : null}
        </div>
      ) : coverSrc ? (
        <div className="overflow-hidden rounded-[8px] border border-[var(--color-border)] bg-[var(--color-stage-dark)]">
          <img
            src={coverSrc}
            alt={`${labelWords(variant.platform)} cover preview`}
            className="mx-auto block max-h-[260px] w-full object-contain"
          />
        </div>
      ) : null}

      {sz?.guidance ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] px-3 py-2 text-[12px]">
          <label className="inline-flex items-center gap-2 font-medium text-[var(--color-text)] cursor-pointer">
            <input
              type="checkbox"
              checked={safeZoneOn}
              onChange={(e) => setSafeZoneOn(e.target.checked)}
              className="h-4 w-4 accent-[var(--color-primary)]"
            />
            <span>Safe-zone overlay</span>
          </label>
          <span className="text-[var(--color-text-muted)]">{sz.guidance}</span>
        </div>
      ) : null}

      {variant.qa.errors?.map((err) => (
        <div
          key={err}
          role="alert"
          className="rounded-[8px] border border-[var(--color-border-danger)] bg-[var(--color-danger-soft)] px-3 py-2 text-[12px] text-[var(--color-danger-ink)]"
        >
          {err}
        </div>
      ))}
      {variant.qa.warnings?.map((warn) => (
        <div
          key={warn}
          className="rounded-[8px] border border-[var(--color-border-warning)] bg-[var(--color-warning-soft)] px-3 py-2 text-[12px] text-[var(--color-warning-ink)]"
        >
          {warn}
        </div>
      ))}

      {editingMeta ? (
        <div className="space-y-3 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3">
          <FormField label="Target title">
            {({ id }) => (
              <Input
                id={id}
                maxLength={100}
                value={title}
                onChange={(e) => setTitle(e.target.value)}
              />
            )}
          </FormField>
          <FormField label="Target caption">
            {({ id }) => (
              <Textarea
                id={id}
                rows={2}
                maxLength={2200}
                value={caption}
                onChange={(e) => setCaption(e.target.value)}
              />
            )}
          </FormField>
          <FormField label="Privacy">
            {({ id }) => (
              <SelectNative
                id={id}
                value={privacy}
                onChange={(e) => setPrivacy(e.target.value)}
              >
                <option value="private">Private</option>
                <option value="unlisted">Unlisted</option>
                <option value="public">Public</option>
              </SelectNative>
            )}
          </FormField>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              variant="primary"
              pending={saveMeta.isPending}
              pendingText="Saving..."
              onClick={() => saveMeta.mutate()}
            >
              Save metadata
            </Button>
            <Button size="sm" variant="outline" onClick={() => setEditingMeta(false)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap items-center justify-between gap-2 text-[13px]">
          <div className="min-w-0">
            <span className="font-medium text-[var(--color-text)]">
              {variant.metadata.title || "Untitled release"}
            </span>{" "}
            <span className="text-[var(--color-text-muted)]">
              ({variant.metadata.privacy || "private"})
            </span>
          </div>
          {canProduce ? (
            <Button size="sm" variant="ghost" onClick={() => setEditingMeta(true)}>
              <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Edit target metadata</span>
            </Button>
          ) : null}
        </div>
      )}

      {campaignMaster && <section className="space-y-2">
        <h4 className="font-semibold">YouTube thumbnail</h4>
        {coverSrc && <img className="max-w-full rounded" width="240" src={coverSrc+"?v="+variant.cover_sha256} alt="Current thumbnail for review" />}
        <p className="break-all text-xs">{variant.cover_sha256 || "Select a thumbnail before approval."}</p>
        {canProduce && ["ready_for_approval","approved","export_only"].includes(variant.status) && <>
          <label>Authorised project image
            <select value={coverId} onChange={e=>setCoverId(e.target.value)} className="w-full">
              <option value="">Select a PNG or JPEG up to 2 MB</option>
              {options.data?.map(o=><option key={o.id} value={o.id}>{o.label} · {o.sha256.slice(0,10)}</option>)}
            </select>
          </label>
          {candidate && <img width="240" src={safeMedia(candidate.url)} alt="Proposed thumbnail" />}
          <button className="underline" disabled={!candidate || changeCover.isPending} onClick={()=>changeCover.mutate()}>
            Use thumbnail and request fresh approval
          </button>
          {(options.error || changeCover.error) && <p role="alert">{(options.error || changeCover.error)?.message}</p>}
        </>}
      </section>}
      {variant.campaign_id && variant.account_id && (
        <div className="space-y-2">
          {slot && <p>Account {slot.expected_remote_account_id} · {new Date(slot.scheduled_at_utc).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })} IST</p>}
          {canPublish && <label>{slot ? "New release time" : "Release time"} (IST) <input type="datetime-local" value={slotTime}
                onChange={e => setSlotTime(e.target.value)} /></label>}
          {slot && canPublish && <div>
            <button type="button" className="underline" disabled={reserve.isPending || !slotTime}
              onClick={()=>reserve.mutate("edit")}>Reschedule and revoke approval</button>
            <p>Changing or cancelling an unsent release requires fresh approval.</p>
          </div>}
          {canPublish && <button type="button" className="underline"
            disabled={reserve.isPending || (!slot && !slotTime)} onClick={() => reserve.mutate(slot ? "cancel" : "reserve")}>
            {slot ? "Cancel reservation" : "Reserve release time"}
          </button>}
          {reserve.isError && <p role="alert">{reserve.error.message}</p>}
        </div>
      )}
      {saveMeta.error || approveVariant.error || publishVariant.error || retryPublish.error ? (
        <ErrorState
          error={saveMeta.error || approveVariant.error || publishVariant.error || retryPublish.error}
        />
      ) : null}

      <div className="flex flex-wrap items-center gap-2 pt-1">
        {dlSrc ? (
          <a
            href={dlSrc}
            download
            className="inline-flex h-9 items-center gap-1.5 rounded-[8px] border border-[var(--color-border-strong)] bg-[var(--color-surface)] px-3 text-[13px] font-medium text-[var(--color-text)] hover:bg-[var(--color-surface-muted)]"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Download MP4</span>
          </a>
        ) : null}
        {coverSrc ? (
          <a
            href={`${coverSrc}${coverSrc.includes("?") ? "&" : "?"}download=true`}
            download
            className="inline-flex h-9 items-center gap-1.5 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-[13px] font-medium text-[var(--color-text)] hover:bg-[var(--color-surface-muted)]"
          >
            <span>Cover JPG</span>
          </a>
        ) : null}
        {capSrc ? (
          <a
            href={`${capSrc}${capSrc.includes("?") ? "&" : "?"}download=true`}
            download
            className="inline-flex h-9 items-center gap-1.5 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-[13px] font-medium text-[var(--color-text)] hover:bg-[var(--color-surface-muted)]"
          >
            <span>Captions VTT</span>
          </a>
        ) : null}
        {canReview && variant.qa.passed && variant.status === "ready_for_approval" ? (
          <Button
            size="sm"
            variant="primary"
            pending={approveVariant.isPending}
            pendingText="Approving..."
            onClick={() => setConfirmApproveOpen(true)}
          >
            <Check className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Approve deliverable</span>
          </Button>
        ) : null}
        {canPublish && variant.account_id && variant.status === "approved" ? (
          <div className="flex w-full flex-col gap-2 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-2.5 text-[12px]">
            <label className="inline-flex cursor-pointer items-center gap-2 font-medium text-[var(--color-text)]">
              <input
                type="checkbox"
                disabled={Boolean(variant.campaign_id)} checked={useGlobalSchedule}
                onChange={(e) => setUseGlobalSchedule(e.target.checked)}
                className="h-4 w-4 accent-[var(--color-primary)]"
              />
              <CalendarClock className="h-3.5 w-3.5 text-[var(--color-primary)]" aria-hidden="true" />
              <span>Use global {formatClass === "shorts" ? "Shorts (9:16)" : "Long-Form (16:9)"} schedule</span>
            </label>
            {useGlobalSchedule ? (
              <p className="text-[var(--color-text-muted)]">
                {nextSlotQuery.isLoading
                  ? "Calculating next open slot..."
                  : nextSlotQuery.data?.next_slot_utc
                    ? `Next open slot (UTC): ${nextSlotQuery.data.next_slot_utc} — bound to exact approval hash (schedule_hash).`
                    : "No open slot found in the next 30 days."}
              </p>
            ) : null}
            <div>
              <Button
                size="sm"
                variant="primary"
                pending={publishVariant.isPending}
                pendingText={useGlobalSchedule ? "Scheduling..." : "Publishing..."}
                onClick={() => publishVariant.mutate()}
              >
                <Send className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{useGlobalSchedule ? "Schedule via global slot" : "Publish deliverable"}</span>
              </Button>
            </div>
          </div>
        ) : null}
        {canPublish && ["failed", "needs_reconciliation"].includes(variant.status) &&
          (!card || ["retry_thumbnail", "verify_existing", "resume_receipt", "retry_preflight"].includes(card.next_safe_action ?? "")) ? (
          <Button
            size="sm"
            variant="outline"
            pending={retryPublish.isPending}
            pendingText="Retrying..."
            onClick={() => retryPublish.mutate()}
          >
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Retry publish</span>
          </Button>
        ) : null}
      </div>

      {card && <div className="text-sm">
        <p>{card.overall_status.replaceAll("_", " ")} / Thumbnail {card.thumbnail_status.replaceAll("_", " ")}</p>
        <p>Requested {card.requested_visibility || "unknown"} / Observed {card.observed_visibility || "unconfirmed"}</p>
        {card.next_safe_action && <p>Next step / {card.next_safe_action.replaceAll("_", " ")}</p>}
      </div>}
      {latestPub?.status === "needs_reconciliation" ? (
        <div className="rounded-[8px] border border-[var(--color-border-warning)] bg-[var(--color-warning-soft)] px-3 py-2 text-[12px] text-[var(--color-warning-ink)]">
          Check the connected destination channel before attempting another upload.
        </div>
      ) : null}
      {remoteLink ? (
        <a
          href={remoteLink}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1 text-[12px] font-medium text-[var(--color-primary-ink)] hover:underline break-all"
        >
          <span>View published post</span>
          <ExternalLink className="h-3 w-3 shrink-0" aria-hidden="true" />
        </a>
      ) : null}

      <div className="border-t border-[var(--color-border)] pt-2 text-[11px] text-[var(--color-text-muted)]">
        MP4 SHA-256: <code className="font-mono">{variant.media_sha256.slice(0, 16)}…</code>
      </div>

      <ConfirmAction
        open={confirmApproveOpen}
        onOpenChange={setConfirmApproveOpen}
        title={`Approve ${labelWords(variant.platform)} ${labelWords(variant.surface)} deliverable`}
        description="Locks approval to this deliverable's exact MP4 checksum and target metadata."
        consequence={`MP4 SHA-256: ${variant.media_sha256} · Metadata SHA-256: ${variant.metadata_sha256}${account ? ` · Destination: ${accountDisplayName(account)}` : " · Export only"}`}
        confirmLabel="Approve deliverable"
        pending={approveVariant.isPending}
        onConfirm={async () => {
          await approveVariant.mutateAsync();
        }}
      />
    </Surface>
  );
}

export function MultiPlatformDeliveries({
  jobId,
  deliveries,
  actor,
  accounts,
  onUpdated,
}: {
  jobId: string;
  deliveries: JobDeliveriesResponse;
  actor: Identity | null;
  accounts: Account[];
  onUpdated?: () => void;
}) {
  const qc = useQueryClient();
  const variantList = Array.isArray(deliveries.variants) ? deliveries.variants : [];
  const [selectedVariantId, setSelectedVariantId] = useState<string>("all");
  const keyRef = useRef(new Map<string, string>());

  const activeSet = deliveries.delivery_sets?.[0];
  const approveSet = useMutation({
    mutationFn: () => {
      const sig = `${activeSet?.id}:${activeSet?.manifest_sha256}`;
      let key = keyRef.current.get(sig);
      if (!key) {
        key = createIdempotencyKey();
        keyRef.current.set(sig, key);
      }
      return request(`/delivery-sets/${encodeURIComponent(activeSet?.id ?? "")}/approve`, {
        method: "POST",
        idempotencyKey: key,
        body: { confirm_publish_policy: true, comments: `Batch approval for ${jobId}` },
      });
    },
    onSuccess: async () => {
      await Promise.all([
        qc.invalidateQueries({ queryKey: queryKeys.videoDeliveries(jobId) }),
        qc.invalidateQueries({ queryKey: queryKeys.video(jobId) }),
        qc.invalidateQueries({ queryKey: ["studio"] }),
      ]);
      onUpdated?.();
    },
  });

  const visibleVariants = useMemo(() => {
    if (selectedVariantId === "all") return variantList;
    const match = variantList.filter((v) => v.id === selectedVariantId);
    return match.length > 0 ? match : variantList;
  }, [variantList, selectedVariantId]);

  if (variantList.length === 0) return null;

  const canReview = hasCapability(actor, "review");
  const approvable = variantList.some((v) => v.status === "ready_for_approval" && v.account_id && v.qa?.passed);

  return (
    <Surface padded="md" className="space-y-4 border-[var(--color-border)]">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-[17px] font-semibold text-[var(--color-text)]">
            Output deliverables &amp; platform readiness
          </h3>
          {deliveries.output_plan ? (
            <p className="mt-0.5 text-[13px] text-[var(--color-text-muted)]">
              {deliveries.output_plan.plan.target_count} destination targets served by{" "}
              {deliveries.output_plan.plan.unique_render_count} unique render(s)
              {deliveries.output_plan.plan.reused_renders_count > 0
                ? ` (${deliveries.output_plan.plan.reused_renders_count} shared without re-encoding).`
                : "."}
            </p>
          ) : null}
        </div>
        {activeSet && canReview && approvable ? (
          <Button
            size="sm"
            variant="primary"
            pending={approveSet.isPending}
            pendingText="Approving targets..."
            onClick={() => approveSet.mutate()}
          >
            <Check className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Approve all ready targets</span>
          </Button>
        ) : null}
      </div>

      {variantList.length > 1 ? (
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Filter delivery variants">
          <button
            type="button"
            onClick={() => setSelectedVariantId("all")}
            aria-pressed={selectedVariantId === "all"}
            className={`rounded-[6px] border px-2.5 py-1.5 text-[12px] font-medium cursor-pointer transition-colors ${
              selectedVariantId === "all"
                ? "border-[var(--color-primary)] bg-[var(--color-primary-soft)] text-[var(--color-primary-ink)]"
                : "border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-muted)] hover:text-[var(--color-text)]"
            }`}
          >
            All variants ({variantList.length})
          </button>
          {variantList.map((v) => (
            <button
              key={v.id}
              type="button"
              onClick={() => setSelectedVariantId(v.id)}
              aria-pressed={selectedVariantId === v.id}
              className={`rounded-[6px] border px-2.5 py-1.5 text-[12px] font-medium cursor-pointer transition-colors ${
                selectedVariantId === v.id
                  ? "border-[var(--color-primary)] bg-[var(--color-primary-soft)] text-[var(--color-primary-ink)]"
                  : "border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-muted)] hover:text-[var(--color-text)]"
              }`}
            >
              {labelWords(v.platform)} {labelWords(v.surface)} ({v.width}×{v.height})
            </button>
          ))}
        </div>
      ) : null}

      {approveSet.error ? <ErrorState error={approveSet.error} /> : null}

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        {visibleVariants.map((variant) => (
          <DeliveryVariantCard
            key={variant.id}
            jobId={jobId}
            variant={variant}
            actor={actor}
            accounts={accounts}
            onUpdated={onUpdated}
          />
        ))}
      </div>
    </Surface>
  );
}
