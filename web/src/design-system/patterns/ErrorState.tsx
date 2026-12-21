import { AlertTriangle, RefreshCw } from "lucide-react";
import { cn } from "../../lib/cn";
import { presentError } from "../../lib/error-messages";
import { Button } from "../components/Button";
import { Surface } from "../components/Surface";

export interface ErrorStateProps {
  error: unknown;
  onRetry?: () => void;
  retrying?: boolean;
  className?: string;
}

export function ErrorState({ error, onRetry, retrying = false, className }: ErrorStateProps) {
  const info = presentError(error);
  const isAttention = info.severity === "attention";

  return (
    <Surface
      role="alert"
      className={cn(
        "border",
        isAttention
          ? "border-[var(--color-border-warning)] bg-[var(--color-warning-soft)]"
          : "border-[var(--color-border-danger)] bg-[var(--color-danger-soft)]",
        className
      )}
    >
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="flex items-start gap-3">
          <div
            className={cn(
              "mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-[8px] border bg-white",
              isAttention
                ? "border-[var(--color-border-warning)] text-[var(--color-warning-ink)]"
                : "border-[var(--color-border-danger)] text-[var(--color-danger-ink)]"
            )}
          >
            <AlertTriangle className="h-4 w-4" aria-hidden="true" />
          </div>
          <div className="min-w-0">
            <h3
              className={cn(
                "text-[15px] font-semibold",
                isAttention ? "text-[var(--color-warning-ink)]" : "text-[var(--color-danger-ink)]"
              )}
            >
              {info.humanTitle}
            </h3>
            <p className="mt-1 text-[14px] text-[var(--color-text)]">{info.explanation}</p>
            <p className="mt-1 text-[13px] font-medium text-[var(--color-text-muted)]">{info.nextAction}</p>
            <p className="mt-2 text-[12px] text-[var(--color-text-muted)]">
              Reference code: <code className="rounded-[4px] bg-white/80 px-1.5 py-0.5">{info.supportCode}</code>
              {info.requestId ? ` · Request ${info.requestId}` : ""}
            </p>
          </div>
        </div>
        {onRetry ? (
          <Button
            variant="outline"
            size="sm"
            onClick={onRetry}
            pending={retrying}
            pendingText="Retrying..."
            className="shrink-0 bg-white"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Try again</span>
          </Button>
        ) : null}
      </div>
    </Surface>
  );
}
