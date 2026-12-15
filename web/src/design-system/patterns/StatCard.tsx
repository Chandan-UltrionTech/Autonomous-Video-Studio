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

const ACCENT_BY_INTENT: Record<StatusIntent, string> = {
  neutral: "border-l-[var(--color-border-strong)]",
  info: "border-l-[var(--color-info)]",
  attention: "border-l-[var(--color-warning)]",
  success: "border-l-[var(--color-success)]",
  danger: "border-l-[var(--color-danger)]",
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
        "flex h-full flex-col justify-between gap-2 border-l-[3px] transition-colors",
        ACCENT_BY_INTENT[intent],
        to && "hover:border-[var(--color-primary)] hover:bg-[var(--color-surface-subtle)]",
        className
      )}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="text-[13px] font-medium text-[var(--color-text-muted)]">{label}</span>
        {icon ? <span className="text-[var(--color-text-muted)]">{icon}</span> : null}
      </div>
      <div className="tabular-nums text-[28px] leading-[1.15] font-semibold tracking-[-0.02em] text-[var(--color-text)]">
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
