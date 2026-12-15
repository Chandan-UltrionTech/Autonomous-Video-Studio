import type { HTMLAttributes } from "react";
import { cn } from "../../lib/cn";

/** Reserved-dimension skeleton block with subtle surface contrast (never frantic neon blinking). */
export function Skeleton({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      aria-hidden="true"
      className={cn(
        "rounded-[8px] bg-[#e6ebe8] motion-safe:animate-pulse",
        className
      )}
      {...props}
    />
  );
}
