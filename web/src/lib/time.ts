/** Formatting utilities for timestamps, durations, and currency. */

export function parseIsoDate(iso: string | null | undefined): Date | null {
  if (!iso) return null;
  const ms = Date.parse(iso);
  return Number.isNaN(ms) ? null : new Date(ms);
}

/** Compute non-negative elapsed seconds using server `asOf` reference when available to avoid clock drift. */
export function computeElapsedSeconds(
  startedAt: string | null | undefined,
  asOf?: string | null,
  clientClockMs: number = Date.now()
): number | null {
  const start = parseIsoDate(startedAt);
  if (!start) return null;
  const ref = parseIsoDate(asOf);
  const endMs = ref ? ref.getTime() : clientClockMs;
  return Math.max(0, Math.floor((endMs - start.getTime()) / 1000));
}

export function formatElapsed(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds) || seconds < 0) return "—";
  const whole = Math.floor(seconds);
  const hrs = Math.floor(whole / 3600);
  const mins = Math.floor((whole % 3600) / 60);
  const secs = whole % 60;
  if (hrs > 0) return `${hrs}h ${mins}m`;
  if (mins > 0) return `${mins}m ${secs}s`;
  return `${secs}s`;
}

export function formatDurationRange(minSeconds: number, maxSeconds: number): string {
  const minMins = Math.max(1, Math.round(minSeconds / 60));
  const maxMins = Math.max(minMins, Math.round(maxSeconds / 60));
  if (minMins === maxMins) return `~${minMins} min`;
  return `${minMins}–${maxMins} min`;
}

export function formatDateTime(iso: string | null | undefined, locale?: string): string {
  const d = parseIsoDate(iso);
  if (!d) return "—";
  try {
    return new Intl.DateTimeFormat(locale, {
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    }).format(d);
  } catch {
    return d.toISOString().slice(0, 16).replace("T", " ");
  }
}

export function formatDate(iso: string | null | undefined, locale?: string): string {
  const d = parseIsoDate(iso);
  if (!d) return "—";
  try {
    return new Intl.DateTimeFormat(locale, {
      month: "short",
      day: "numeric",
      year: "numeric",
    }).format(d);
  } catch {
    return d.toISOString().slice(0, 10);
  }
}

export function formatRelativeTime(iso: string | null | undefined, nowMs: number = Date.now()): string {
  const d = parseIsoDate(iso);
  if (!d) return "—";
  const diffSec = Math.round((d.getTime() - nowMs) / 1000);
  const abs = Math.abs(diffSec);
  if (abs < 45) return diffSec <= 0 ? "just now" : "in moments";
  const mins = Math.round(abs / 60);
  if (mins < 60) return diffSec < 0 ? `${mins}m ago` : `in ${mins}m`;
  const hrs = Math.round(mins / 60);
  if (hrs < 24) return diffSec < 0 ? `${hrs}h ago` : `in ${hrs}h`;
  const days = Math.round(hrs / 24);
  if (days < 7) return diffSec < 0 ? `${days}d ago` : `in ${days}d`;
  return formatDate(iso);
}

/** Format server-provided USD dollars safely without fabricating missing amounts. */
export function formatUsd(amount: number | null | undefined, options?: { nullLabel?: string }): string {
  if (amount == null || !Number.isFinite(amount)) return options?.nullLabel ?? "Unpriced";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: Math.abs(amount) > 0 && Math.abs(amount) < 0.01 ? 4 : 2,
    maximumFractionDigits: Math.abs(amount) > 0 && Math.abs(amount) < 0.01 ? 4 : 2,
  }).format(amount);
}

export function formatCents(cents: number | null | undefined): string {
  if (cents == null || !Number.isFinite(cents)) return "—";
  return formatUsd(cents / 100);
}

export function localTimezoneLabel(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}
