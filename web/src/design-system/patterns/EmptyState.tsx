import type { ReactNode } from "react";
import { cn } from "../../lib/cn";
import { Surface } from "../components/Surface";

export interface EmptyStateProps {
  icon?: ReactNode;
  title: string;
  description: string;
  action?: ReactNode;
  secondaryAction?: ReactNode;
  compact?: boolean;
  className?: string;
}

export function EmptyState({
  icon,
  title,
  description,
  action,
  secondaryAction,
  compact = false,
  className,
}: EmptyStateProps) {
  return (
    <Surface
      padded={compact ? "md" : "lg"}
      className={cn(
        "flex flex-col items-start gap-3 border-dashed bg-[var(--color-surface)]",
        compact ? "py-6" : "py-10",
        className
      )}
    >
      {icon ? (
        <div className="flex h-10 w-10 items-center justify-center rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-muted)] text-[var(--color-primary)]">
          {icon}
        </div>
      ) : null}
      <div>
        <h3 className="text-[16px] font-semibold text-[var(--color-text)]">{title}</h3>
        <p className="mt-1 max-w-[58ch] text-[14px] leading-relaxed text-[var(--color-text-muted)]">
          {description}
        </p>
      </div>
      {action || secondaryAction ? (
        <div className="mt-1 flex flex-wrap items-center gap-2">
          {action}
          {secondaryAction}
        </div>
      ) : null}
    </Surface>
  );
}
