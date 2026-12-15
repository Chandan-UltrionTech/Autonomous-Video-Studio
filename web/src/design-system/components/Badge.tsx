import type { HTMLAttributes } from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "../../lib/cn";

/** Rectangular architectural tag (never pill-shaped) for categories, formats, and labels. */
export const badgeVariants = cva(
  "inline-flex items-center gap-1.5 rounded-[6px] border px-2 py-0.5 text-[12px] font-medium leading-[1.35] whitespace-nowrap",
  {
    variants: {
      intent: {
        neutral: "bg-[var(--color-surface-muted)] text-[var(--color-text-muted)] border-[var(--color-border)]",
        info: "bg-[var(--color-info-soft)] text-[var(--color-info-ink)] border-[#bfd6e4]",
        attention: "bg-[var(--color-warning-soft)] text-[var(--color-warning-ink)] border-[#ebd1a1]",
        success: "bg-[var(--color-success-soft)] text-[var(--color-success-ink)] border-[#b8dacb]",
        danger: "bg-[var(--color-danger-soft)] text-[var(--color-danger-ink)] border-[#e9bcbc]",
        brand: "bg-[var(--color-primary-soft)] text-[var(--color-primary-ink)] border-[#b9d9d1]",
      },
    },
    defaultVariants: {
      intent: "neutral",
    },
  }
);

export interface BadgeProps extends HTMLAttributes<HTMLSpanElement>, VariantProps<typeof badgeVariants> {}

export function Badge({ className, intent, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ intent }), className)} {...props} />;
}
