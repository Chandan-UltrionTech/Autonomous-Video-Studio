import { STATUS_ICONS } from "../icons";
import { cn } from "../../lib/cn";
import { presentVideoStatus, type StatusIntent } from "../../lib/status-presentation";
import { Badge } from "./Badge";

export interface StatusBadgeProps {
  status?: string | null;
  labelOverride?: string;
  intentOverride?: StatusIntent;
  short?: boolean;
  className?: string;
}

/** Accessible non-color-only semantic badge displaying icon + human state label. */
export function StatusBadge({
  status,
  labelOverride,
  intentOverride,
  short = false,
  className,
}: StatusBadgeProps) {
  const pres = presentVideoStatus(status);
  const intent = intentOverride ?? pres.intent;
  const label = labelOverride ?? (short ? pres.shortLabel : pres.label);
  const Icon = STATUS_ICONS[pres.iconName];

  return (
    <Badge intent={intent} className={cn("font-medium", className)}>
      <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>{label}</span>
    </Badge>
  );
}
