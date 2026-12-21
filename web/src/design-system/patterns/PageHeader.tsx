import type { ReactNode } from "react";
import { cn } from "../../lib/cn";

export interface PageHeaderProps {
  title: ReactNode;
  subtitle?: ReactNode;
  eyebrow?: ReactNode;
  actions?: ReactNode;
  meta?: ReactNode;
  className?: string;
}

export function PageHeader({ title, subtitle, actions, meta, className }: PageHeaderProps) {
  return (
    <header className={cn("mb-6 flex flex-col gap-3 border-b border-[var(--color-border)] pb-4", className)}>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0 flex-1">
          {typeof title === "string" ? (
            <h1 className="text-[24px] leading-[1.18] font-semibold tracking-[-0.025em] text-[var(--color-text)] sm:text-[28px]">
              {title}
            </h1>
          ) : (
            title
          )}
          {subtitle ? (
            <p className="mt-1 max-w-[60ch] text-[14px] leading-[1.45] text-[var(--color-text-muted)]">
              {subtitle}
            </p>
          ) : null}
        </div>
        {actions ? (
          <div className="flex flex-wrap items-center gap-2 sm:shrink-0">{actions}</div>
        ) : null}
      </div>
      {meta ? <div className="flex flex-wrap items-center gap-3 text-[13px] text-[var(--color-text-muted)]">{meta}</div> : null}
    </header>
  );
}
