import { Skeleton } from "../components/Skeleton";
import { Surface } from "../components/Surface";

export function LoadingState({
  variant = "cards",
  count = 6,
  label = "Loading workspace content",
}: {
  variant?: "cards" | "rows" | "detail";
  count?: number;
  label?: string;
}) {
  return (
    <div role="status" aria-label={label} className="space-y-4">
      <span className="sr-only">{label}</span>
      {variant === "cards" ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: count }).map((_, idx) => (
            <Surface key={idx} padded="none" className="overflow-hidden">
              <Skeleton className="aspect-video w-full rounded-none" />
              <div className="space-y-2.5 p-4">
                <Skeleton className="h-4 w-24" />
                <Skeleton className="h-5 w-4/5" />
                <Skeleton className="h-3.5 w-2/3" />
              </div>
            </Surface>
          ))}
        </div>
      ) : null}
      {variant === "rows" ? (
        <Surface padded="none" className="divide-y divide-[var(--color-border)]">
          {Array.from({ length: count }).map((_, idx) => (
            <div key={idx} className="flex items-center gap-4 p-4">
              <Skeleton className="h-14 w-24 shrink-0" />
              <div className="min-w-0 flex-1 space-y-2">
                <Skeleton className="h-4 w-1/2" />
                <Skeleton className="h-3.5 w-1/3" />
              </div>
              <Skeleton className="h-8 w-24 shrink-0" />
            </div>
          ))}
        </Surface>
      ) : null}
      {variant === "detail" ? (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <div className="space-y-4 lg:col-span-2">
            <Skeleton className="h-44 w-full" />
            <Skeleton className="h-64 w-full" />
          </div>
          <div className="space-y-4">
            <Skeleton className="h-48 w-full" />
            <Skeleton className="h-36 w-full" />
          </div>
        </div>
      ) : null}
    </div>
  );
}
