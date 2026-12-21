import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { cn } from "../../lib/cn";
import type { StatusIntent } from "../../lib/status-presentation";
import { Surface } from "../components/Surface";

export interface StatCardProps {
  label: string;
  value: ReactNode;
  detail?: string;
  to?: string;
  intent?: StatusIntent;
  icon?: ReactNode;
  className?: string;
}

const ICON_COLOR_BY_INTENT: Record<StatusIntent, string> = {
  neutral: "text-[var(--color-text-muted)]",
  info: "text-[var(--color-info)]",
  attention: "text-[var(--color-warning)]",
  success: "text-[var(--color-success)]",
  danger: "text-[var(--color-danger)]",
};

export function StatCard({
  label,
  value,
  detail,
  to,
  intent = "neutral",
  icon,
  className,
}: StatCardProps) {
  const inner = (
    <Surface
      padded="md"
      className={cn(
        "flex h-full flex-col justify-between gap-2 transition-colors",
        to && "hover:border-[var(--color-border-strong)] hover:bg-[var(--color-surface-subtle)]",
        className
      )}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="text-[13px] font-medium text-[var(--color-text-muted)]">{label}</span>
        {icon ? <span className={ICON_COLOR_BY_INTENT[intent]}>{icon}</span> : null}
      </div>
      <div className="tabular-nums text-[30px] leading-[1.1] font-semibold tracking-[-0.025em] text-[var(--color-text)]">
        {value}
      </div>
      {detail ? <p className="text-[12px] text-[var(--color-text-muted)]">{detail}</p> : null}
    </Surface>
  );

  if (!to) return inner;
  return (
    <Link
      to={to}
      className="block h-full rounded-[12px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--color-focus)]"
    >
      {inner}
    </Link>
  );
}
