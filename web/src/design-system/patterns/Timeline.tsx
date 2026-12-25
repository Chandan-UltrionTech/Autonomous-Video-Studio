import type { ReactNode } from "react";
import { CheckCircle2, Circle, AlertTriangle, Loader2, XCircle } from "lucide-react";
import { cn } from "../../lib/cn";
import { formatDateTime } from "../../lib/time";

export interface MilestoneItem {
  key: string;
  label: string;
  description: string;
  state: "done" | "current" | "pending" | "blocked" | "failed";
  detail?: ReactNode;
}

export function MilestoneTimeline({ items }: { items: MilestoneItem[] }) {
  return (
    <ol className="space-y-3" aria-label="Production milestones">
      {items.map((item) => {
        return (
          <li key={item.key} className="flex items-start gap-3">
            <span className="mt-0.5 shrink-0">
              {item.state === "done" ? (
                <CheckCircle2 className="h-5 w-5 text-[var(--color-success)]" aria-hidden="true" />
              ) : item.state === "current" ? (
                <Loader2 className="h-5 w-5 text-[var(--color-info)] motion-safe:animate-spin" aria-hidden="true" />
              ) : item.state === "blocked" ? (
                <AlertTriangle className="h-5 w-5 text-[var(--color-warning)]" aria-hidden="true" />
              ) : item.state === "failed" ? (
                <XCircle className="h-5 w-5 text-[var(--color-danger)]" aria-hidden="true" />
              ) : (
                <Circle className="h-5 w-5 text-[var(--color-border-strong)]" aria-hidden="true" />
              )}
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={cn(
                    "text-[14px] font-medium",
                    item.state === "pending" ? "text-[var(--color-text-muted)]" : "text-[var(--color-text)]"
                  )}
                >
                  {item.label}
                </span>
                <span className="text-[12px] text-[var(--color-text-muted)]">
                  {item.state === "done"
                    ? "Completed"
                    : item.state === "current"
                      ? "In progress"
                      : item.state === "blocked"
                        ? "Needs attention"
                        : item.state === "failed"
                          ? "Stopped"
                          : "Upcoming"}
                </span>
              </div>
              <p className="text-[13px] text-[var(--color-text-muted)]">{item.description}</p>
              {item.detail ? <div className="mt-2">{item.detail}</div> : null}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

export interface ActivityEntry {
  id: string;
  title: string;
  summary: string;
  occurredAt: string;
  phase?: string;
}

export function ActivityStream({ items }: { items: ActivityEntry[] }) {
  if (items.length === 0) {
    return (
      <p className="text-[14px] text-[var(--color-text-muted)]">
        No production events recorded yet. Events appear as workers advance each stage.
      </p>
    );
  }
  return (
    <ol className="divide-y divide-[var(--color-border)] rounded-[10px] border border-[var(--color-border)] bg-[var(--color-surface)]">
      {items.map((ev) => (
        <li key={ev.id} className="flex flex-col gap-1 px-4 py-3 sm:flex-row sm:items-baseline sm:justify-between">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[14px] font-medium text-[var(--color-text)]">{ev.title}</span>
              {ev.phase ? (
                <span className="rounded-[4px] bg-[var(--color-surface-muted)] px-1.5 py-0.5 text-[11px] font-medium text-[var(--color-text-muted)]">
                  {ev.phase}
                </span>
              ) : null}
            </div>
            <p className="mt-0.5 text-[13px] text-[var(--color-text-muted)]">{ev.summary}</p>
          </div>
          <time
            dateTime={ev.occurredAt}
            className="shrink-0 text-[12px] text-[var(--color-text-muted)]"
          >
            {formatDateTime(ev.occurredAt)}
          </time>
        </li>
      ))}
    </ol>
  );
}
