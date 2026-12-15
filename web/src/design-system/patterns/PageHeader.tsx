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

export function PageHeader({ title, subtitle, eyebrow, actions, meta, className }: PageHeaderProps) {
  return (
    <header className={cn("mb-6 flex flex-col gap-4 border-b border-[var(--color-border)] pb-5", className)}>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0 flex-1">
          {eyebrow ? (
            <div className="mb-1 text-[12px] font-medium uppercase tracking-[0.06em] text-[var(--color-text-muted)]">
              {eyebrow}
            </div>
          ) : null}
          {typeof title === "string" ? (
            <h1 className="text-[24px] leading-[1.2] font-semibold tracking-[-0.02em] text-[var(--color-text)] sm:text-[28px]">
              {title}
            </h1>
          ) : (
            title
          )}
          {subtitle ? (
            <p className="mt-1.5 max-w-[70ch] text-[15px] leading-[1.5] text-[var(--color-text-muted)]">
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
