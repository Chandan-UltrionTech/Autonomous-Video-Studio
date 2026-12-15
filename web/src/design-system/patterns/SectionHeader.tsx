import type { ReactNode } from "react";
import { cn } from "../../lib/cn";

export function SectionHeader({
  title,
  description,
  action,
  className,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("mb-3 flex flex-wrap items-end justify-between gap-2", className)}>
      <div className="min-w-0">
        <h2 className="text-[18px] leading-[1.3] font-semibold text-[var(--color-text)]">{title}</h2>
        {description ? (
          <p className="mt-0.5 text-[13px] text-[var(--color-text-muted)]">{description}</p>
        ) : null}
      </div>
      {action ? <div className="shrink-0">{action}</div> : null}
    </div>
  );
}
