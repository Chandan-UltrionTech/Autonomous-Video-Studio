import { forwardRef, type HTMLAttributes } from "react";
import { cn } from "../../lib/cn";

export interface SurfaceProps extends HTMLAttributes<HTMLDivElement> {
  muted?: boolean;
  padded?: "none" | "sm" | "md" | "lg";
}

export const Surface = forwardRef<HTMLDivElement, SurfaceProps>(
  ({ className, muted = false, padded = "md", ...props }, ref) => {
    return (
      <div
        ref={ref}
        className={cn(
          "rounded-[12px] border border-[var(--color-border)] shadow-[var(--shadow-xs)]",
          muted ? "bg-[var(--color-surface-muted)]" : "bg-[var(--color-surface)]",
          padded === "sm" && "p-3 sm:p-4",
          padded === "md" && "p-4 sm:p-5",
          padded === "lg" && "p-5 sm:p-6",
          className
        )}
        {...props}
      />
    );
  }
);
Surface.displayName = "Surface";
