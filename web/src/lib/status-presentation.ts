export type StatusIntent = "neutral" | "info" | "attention" | "success" | "danger";

export interface VideoStatusPresentation {
  code: string;
  label: string;
  shortLabel: string;
  summary: string;
  intent: StatusIntent;
  nextActionLabel: string;
  iconName:
    | "clock"
    | "sparkles"
    | "file-text"
    | "wand"
    | "film"
    | "shield-check"
    | "eye"
    | "check-circle"
    | "calendar"
    | "send"
    | "globe"
    | "alert-triangle"
    | "x-circle"
    | "ban";
  isActive: boolean;
  needsAction: boolean;
  isTerminal: boolean;
}

const VIDEO_STATUS_MAP: Record<string, VideoStatusPresentation> = {
  queued: {
    code: "queued",
    label: "Waiting to start",
    shortLabel: "Queued",
    summary: "Accepted and waiting for the next production worker.",
    intent: "neutral",
    nextActionLabel: "View progress",
    iconName: "clock",
    isActive: true,
    needsAction: false,
    isTerminal: false,
  },
  discovering: {
    code: "discovering",
    label: "Finding a topic",
    shortLabel: "Discovering",
    summary: "Searching verified sources for a subject that fits your criteria.",
    intent: "info",
    nextActionLabel: "View progress",
    iconName: "sparkles",
    isActive: true,
    needsAction: false,
    isTerminal: false,
  },
  researching: {
    code: "researching",
    label: "Researching facts",
    shortLabel: "Researching",
    summary: "Gathering verified references and checking source facts.",
    intent: "info",
    nextActionLabel: "View progress",
    iconName: "sparkles",
    isActive: true,
    needsAction: false,
    isTerminal: false,
  },
  scripting: {
    code: "scripting",
    label: "Writing your script",
    shortLabel: "Writing script",
    summary: "Drafting the scene-by-scene screenplay and narration.",
    intent: "info",
    nextActionLabel: "View progress",
    iconName: "file-text",
    isActive: true,
    needsAction: false,
    isTerminal: false,
  },
  spec_validation: {
    code: "spec_validation",
    label: "Checking the video plan",
    shortLabel: "Checking plan",
    summary: "Validating scene timing, facts, and structure before generating visuals.",
    intent: "info",
    nextActionLabel: "View progress",
    iconName: "shield-check",
    isActive: true,
    needsAction: false,
    isTerminal: false,
  },
  awaiting_plan_review: {
    code: "awaiting_plan_review",
    label: "Script ready for review",
    shortLabel: "Review script",
    summary: "Inspect the script and scene plan before visual generation starts.",
    intent: "attention",
    nextActionLabel: "Review script",
    iconName: "eye",
    isActive: false,
    needsAction: true,
    isTerminal: false,
  },
  generating: {
    code: "generating",
    label: "Creating video visuals",
    shortLabel: "Creating visuals",
    summary: "Writing scene code, layouts, and voiceover tracks.",
    intent: "info",
    nextActionLabel: "View progress",
    iconName: "wand",
    isActive: true,
    needsAction: false,
    isTerminal: false,
  },
  rendering: {
    code: "rendering",
    label: "Rendering your video",
    shortLabel: "Rendering",
    summary: "Compiling video scenes, sound, and captions into MP4 output.",
    intent: "info",
    nextActionLabel: "View progress",
    iconName: "film",
    isActive: true,
    needsAction: false,
    isTerminal: false,
  },
  qa: {
    code: "qa",
    label: "Checking video quality",
    shortLabel: "Checking quality",
    summary: "Verifying video playback, audio levels, framing, and safety.",
    intent: "info",
    nextActionLabel: "View progress",
    iconName: "shield-check",
    isActive: true,
    needsAction: false,
    isTerminal: false,
  },
  awaiting_review: {
    code: "awaiting_review",
    label: "Video ready for review",
    shortLabel: "Ready for review",
    summary: "Watch the rendered output and approve it for publishing or download.",
    intent: "attention",
    nextActionLabel: "Review video",
    iconName: "eye",
    isActive: false,
    needsAction: true,
    isTerminal: false,
  },
  revision_requested: {
    code: "revision_requested",
    label: "Updating your video",
    shortLabel: "Revising",
    summary: "Applying review feedback to produce a new video version.",
    intent: "info",
    nextActionLabel: "View progress",
    iconName: "wand",
    isActive: true,
    needsAction: false,
    isTerminal: false,
  },
  approved: {
    code: "approved",
    label: "Approved — not published",
    shortLabel: "Approved",
    summary: "Locked and ready to download or publish to a channel.",
    intent: "success",
    nextActionLabel: "Publish or download",
    iconName: "check-circle",
    isActive: false,
    needsAction: false,
    isTerminal: false,
  },
  scheduled: {
    code: "scheduled",
    label: "Scheduled to publish",
    shortLabel: "Scheduled",
    summary: "Waiting for its approved release time.",
    intent: "neutral",
    nextActionLabel: "View schedule",
    iconName: "calendar",
    isActive: false,
    needsAction: false,
    isTerminal: false,
  },
  publishing: {
    code: "publishing",
    label: "Publishing",
    shortLabel: "Publishing",
    summary: "Uploading and confirming release with the connected destination.",
    intent: "info",
    nextActionLabel: "View publishing",
    iconName: "send",
    isActive: true,
    needsAction: false,
    isTerminal: false,
  },
  published: {
    code: "published",
    label: "Published",
    shortLabel: "Published",
    summary: "Confirmed live on the target destination.",
    intent: "success",
    nextActionLabel: "View post",
    iconName: "globe",
    isActive: false,
    needsAction: false,
    isTerminal: true,
  },
  blocked_external: {
    code: "blocked_external",
    label: "Needs your help",
    shortLabel: "Needs help",
    summary: "Paused on a provider credential, quota, or spending limit.",
    intent: "attention",
    nextActionLabel: "Resolve issue",
    iconName: "alert-triangle",
    isActive: false,
    needsAction: true,
    isTerminal: false,
  },
  blocked: {
    code: "blocked",
    label: "Needs your help",
    shortLabel: "Blocked",
    summary: "Paused until the issue below is resolved.",
    intent: "attention",
    nextActionLabel: "Resolve issue",
    iconName: "alert-triangle",
    isActive: false,
    needsAction: true,
    isTerminal: false,
  },
  rejected: {
    code: "rejected",
    label: "Changes required",
    shortLabel: "Changes needed",
    summary: "Rejected during quality or review checks.",
    intent: "danger",
    nextActionLabel: "View feedback",
    iconName: "x-circle",
    isActive: false,
    needsAction: true,
    isTerminal: false,
  },
  failed: {
    code: "failed",
    label: "Creation stopped",
    shortLabel: "Stopped",
    summary: "An error stopped this video. Review the reason and retry safely.",
    intent: "danger",
    nextActionLabel: "View error",
    iconName: "x-circle",
    isActive: false,
    needsAction: true,
    isTerminal: true,
  },
  cancellation_requested: {
    code: "cancellation_requested",
    label: "Stopping your video",
    shortLabel: "Stopping",
    summary: "Finishing cleanup and releasing remaining reserved budget.",
    intent: "neutral",
    nextActionLabel: "View status",
    iconName: "ban",
    isActive: true,
    needsAction: false,
    isTerminal: false,
  },
  canceled: {
    code: "canceled",
    label: "Stopped",
    shortLabel: "Stopped",
    summary: "Production was canceled before completion.",
    intent: "neutral",
    nextActionLabel: "View summary",
    iconName: "ban",
    isActive: false,
    needsAction: false,
    isTerminal: true,
  },
};

const UNKNOWN_STATUS: VideoStatusPresentation = {
  code: "unknown",
  label: "Status unavailable",
  shortLabel: "Unknown",
  summary: "Waiting for the server to report the latest production state.",
  intent: "neutral",
  nextActionLabel: "View details",
  iconName: "clock",
  isActive: false,
  needsAction: false,
  isTerminal: false,
};

/** Map any backend video status string to its creator-facing presentation without raw enum fallback. */
export function presentVideoStatus(status: string | null | undefined): VideoStatusPresentation {
  if (!status) return UNKNOWN_STATUS;
  const normalized = status.trim().toLowerCase();
  return VIDEO_STATUS_MAP[normalized] ?? UNKNOWN_STATUS;
}

export interface DomainStatusPresentation {
  label: string;
  intent: StatusIntent;
  detail: string;
}

const PROVIDER_STATUS_MAP: Record<string, DomainStatusPresentation> = {
  ready: {
    label: "Verified",
    intent: "success",
    detail: "Credentials connected and last verification check passed.",
  },
  untested: {
    label: "Connected — not tested",
    intent: "attention",
    detail: "Credentials are saved, but availability has not been verified yet.",
  },
  configured: {
    label: "Connected — not tested",
    intent: "attention",
    detail: "Saved in workspace; run a verification test before relying on it.",
  },
  degraded: {
    label: "Degraded",
    intent: "attention",
    detail: "Recent checks reported rate limits or intermittent failures.",
  },
  failed: {
    label: "Connection failed",
    intent: "danger",
    detail: "Verification failed. Update credentials or inspect the test output.",
  },
  unconfigured: {
    label: "Not connected",
    intent: "neutral",
    detail: "No credentials or OAuth session configured yet.",
  },
  not_configured: {
    label: "Not connected",
    intent: "neutral",
    detail: "No credentials or OAuth session configured yet.",
  },
  unsupported: {
    label: "Unsupported",
    intent: "neutral",
    detail: "Not supported in the current environment or runtime.",
  },
};

export function presentProviderStatus(status: string | null | undefined): DomainStatusPresentation {
  if (!status) return PROVIDER_STATUS_MAP.unconfigured;
  return PROVIDER_STATUS_MAP[status.trim().toLowerCase()] ?? PROVIDER_STATUS_MAP.unconfigured;
}

const PUBLISHING_STATUS_MAP: Record<string, DomainStatusPresentation> = {
  draft: {
    label: "Draft",
    intent: "neutral",
    detail: "Not yet scheduled or submitted.",
  },
  scheduled: {
    label: "Scheduled",
    intent: "neutral",
    detail: "Waiting for scheduled publish window.",
  },
  publishing: {
    label: "Publishing",
    intent: "info",
    detail: "Submitting to the external platform.",
  },
  accepted_pending: {
    label: "Accepted — confirming post",
    intent: "info",
    detail: "Platform accepted upload; awaiting confirmation of public URL.",
  },
  published: {
    label: "Published",
    intent: "success",
    detail: "Confirmed live on the connected destination.",
  },
  failed: {
    label: "Publish failed",
    intent: "danger",
    detail: "Platform upload did not succeed. Review the error before retrying.",
  },
  ambiguous: {
    label: "Status unconfirmed",
    intent: "attention",
    detail: "Connection dropped mid-publish. Reconcile before retrying to avoid duplicates.",
  },
  canceled: {
    label: "Canceled",
    intent: "neutral",
    detail: "Scheduled release was canceled before publishing.",
  },
};

export function presentPublishingStatus(status: string | null | undefined): DomainStatusPresentation {
  if (!status) return PUBLISHING_STATUS_MAP.draft;
  return PUBLISHING_STATUS_MAP[status.trim().toLowerCase()] ?? PUBLISHING_STATUS_MAP.draft;
}

const QUOTE_STATUS_MAP: Record<string, DomainStatusPresentation> = {
  quoted: {
    label: "Estimated — not authorized",
    intent: "neutral",
    detail: "Cost estimate calculated; authorize your maximum budget before creating.",
  },
  authorized: {
    label: "Authorized ceiling",
    intent: "success",
    detail: "Workspace spending ceiling approved for these settings.",
  },
  stale: {
    label: "Quote outdated",
    intent: "attention",
    detail: "Production choices changed or the quote expired. Recalculate first.",
  },
  expired: {
    label: "Quote expired",
    intent: "attention",
    detail: "Generate a fresh quote before starting production.",
  },
};

export function presentQuoteStatus(status: string | null | undefined): DomainStatusPresentation {
  if (!status) return QUOTE_STATUS_MAP.quoted;
  return QUOTE_STATUS_MAP[status.trim().toLowerCase()] ?? QUOTE_STATUS_MAP.quoted;
}

export const STYLE_LABELS: Record<string, { label: string; summary: string }> = {
  motion_graphics: {
    label: "Motion Graphics",
    summary: "Clean editorial typography, kinetic charts, and crisp geometry.",
  },
  mascot: {
    label: "2D Character & Mascot",
    summary: "Expressive character-led storytelling with structured scene transitions.",
  },
  doodle: {
    label: "Whiteboard & Sketch",
    summary: "Hand-drawn educational diagrams and progressive ink reveals.",
  },
  comics: {
    label: "Sequential Comics",
    summary: "Framed panel storytelling, captions, and graphic novel pacing.",
  },
  animated_documentary: {
    label: "Animated Documentary",
    summary: "Archival framing, layered parallax visual essays, and calm narration.",
  },
  custom: {
    label: "Custom Creative Style",
    summary: "Follows your written brief and visual references directly.",
  },
};

export function presentStyleLabel(styleId: string | null | undefined): string {
  if (!styleId) return "Motion Graphics";
  return STYLE_LABELS[styleId]?.label ?? "Custom Creative Style";
}
