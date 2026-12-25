import { safeExternal, type Account, type Publication } from "../../lib/api-client";
import { presentPublishingStatus, type DomainStatusPresentation } from "../../lib/status-presentation";

export interface EnrichedPublication extends Publication {
  distribution?: {
    overall_status: string;
    upload_status: string;
    processing_status: string;
    thumbnail_status: string;
    metadata_status: string;
    requested_visibility: string | null;
    observed_visibility: string | null;
    blocking_reason: string | null;
    next_safe_action: string | null;
    redacted_receipt: {publication_id: string; remote_post_id: string | null};
  };
  version_id?: string;
  review_id?: string;
  account_name?: string;
  error?: unknown;
  delivery_variant_id?: string | null;
}

export interface EnrichedAccount extends Account {
  remote_account_id?: string | null;
  last_verified_at?: string | null;
}

export const OAUTH_ISSUE_MESSAGES: Record<string, string> = {
  YOUTUBE_CHANNEL_REQUIRED: "Choose a Google account with access to exactly one YouTube channel.",
  YOUTUBE_PERMISSION_REQUIRED: "Authorize both YouTube read and upload access, including offline access.",
  YOUTUBE_OAUTH_STATE: "The YouTube authorization was canceled or expired. Start again in this browser.",
  INSTAGRAM_ACCOUNT_INELIGIBLE: "Sign in to an eligible Instagram Business or Creator account.",
  INSTAGRAM_PERMISSION_REQUIRED: "Authorize both basic account access and content publishing.",
  INSTAGRAM_OAUTH_STATE: "The Instagram authorization was canceled or expired. Start again in this browser.",
};

export function platformLabel(platform?: string | null): string {
  switch ((platform ?? "").toLowerCase()) {
    case "youtube":
      return "YouTube";
    case "instagram":
      return "Instagram";
    case "tiktok":
      return "TikTok";
    case "linkedin":
      return "LinkedIn";
    case "legacy":
      return "Direct export";
    default:
      return platform ? platform.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()) : "Channel";
  }
}

export function surfaceLabel(surface?: string | null): string {
  switch ((surface ?? "").toLowerCase()) {
    case "reels":
      return "Reels";
    case "shorts":
      return "Shorts";
    case "standard":
      return "Standard";
    case "video":
      return "Video";
    case "legacy_9x16":
      return "Vertical 9:16";
    default:
      return surface ? surface.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()) : "";
  }
}

export function accountDisplayName(account: Partial<EnrichedAccount> | null | undefined, fallbackId?: string): string {
  if (!account) return fallbackId || "Connected channel";
  return account.label || account.name || platformLabel(account.platform ?? account.provider) || account.id || fallbackId || "Channel";
}

/** Map all backend publication statuses (including active upload states and needs_reconciliation) to creator-safe UI labels. */
export function presentPublicationRowStatus(status?: string | null): DomainStatusPresentation {
  const normalized = (status ?? "").trim().toLowerCase();
  if (normalized === "needs_reconciliation" || normalized === "ambiguous") {
    return presentPublishingStatus("ambiguous");
  }
  if (normalized === "temporarily_failed" || normalized === "failed") {
    return presentPublishingStatus("failed");
  }
  if (normalized === "queued" || normalized === "dispatching" || normalized === "uploading" || normalized === "processing") {
    const base = presentPublishingStatus("publishing");
    const stepLabels: Record<string, string> = {
      queued: "Queued for release",
      dispatching: "Starting upload",
      uploading: "Uploading video",
      processing: "Processing on platform",
    };
    return {
      ...base,
      label: stepLabels[normalized] ?? base.label,
    };
  }
  return presentPublishingStatus(normalized);
}

export function isAttentionPublicationStatus(status?: string | null): boolean {
  const s = (status ?? "").trim().toLowerCase();
  return s === "failed" || s === "temporarily_failed" || s === "ambiguous" || s === "needs_reconciliation";
}

export function isScheduledOrInFlightStatus(status?: string | null): boolean {
  const s = (status ?? "").trim().toLowerCase();
  return (
    s === "scheduled" ||
    s === "queued" ||
    s === "dispatching" ||
    s === "uploading" ||
    s === "processing" ||
    s === "publishing" ||
    s === "accepted_pending"
  );
}

/** Only return a clickable confirmed remote post URL when status is strictly `published` and URL passes safeExternal. */
export function safeConfirmedPostUrl(status?: string | null, remoteUrl?: string | null): string | undefined {
  if ((status ?? "").trim().toLowerCase() !== "published") return undefined;
  return safeExternal(remoteUrl ?? undefined);
}

export function formatBytes(bytes?: number | null): string {
  if (bytes == null || !Number.isFinite(bytes) || bytes <= 0) return "—";
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${Math.max(1, Math.ceil(bytes / 1024))} KB`;
}

export function isoToLocalDatetimeInput(iso?: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const shifted = new Date(d.getTime() - d.getTimezoneOffset() * 60_000);
  return shifted.toISOString().slice(0, 16);
}

export function localDatetimeInputToIso(localValue: string): string | undefined {
  const clean = localValue.trim();
  if (!clean) return undefined;
  const parsed = new Date(clean);
  if (Number.isNaN(parsed.getTime())) return undefined;
  return parsed.toISOString();
}

export function validateOAuthRedirectUrl(platform: "youtube" | "instagram", rawUrl: string): string {
  const url = new URL(rawUrl);
  const expectedOrigin = platform === "youtube" ? "https://accounts.google.com" : "https://www.instagram.com";
  if (url.origin !== expectedOrigin) {
    throw new Error(`Studio received an invalid ${platformLabel(platform)} authorization URL.`);
  }
  return url.href;
}
