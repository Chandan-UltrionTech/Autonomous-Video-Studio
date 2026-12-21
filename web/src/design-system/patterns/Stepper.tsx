import { Check } from "lucide-react";
import { cn } from "../../lib/cn";

export interface StepItem {
  id: string;
  label: string;
  hint?: string;
}

export function Stepper({
  steps,
  currentStep,
  onSelectStep,
  completedUpTo,
}: {
  steps: StepItem[];
  currentStep: number;
  completedUpTo: number;
  onSelectStep?: (index: number) => void;
}) {
  return (
    <nav aria-label="Creation steps" className="mb-6">
      <ol className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {steps.map((step, index) => {
          const isCurrent = index === currentStep;
          const isDone = index < currentStep || (index <= completedUpTo && index !== currentStep);
          const canNavigate = Boolean(onSelectStep) && index <= Math.max(currentStep, completedUpTo);

          return (
            <li key={step.id}>
              <button
                type="button"
                disabled={!canNavigate}
                aria-current={isCurrent ? "step" : undefined}
                onClick={() => canNavigate && onSelectStep?.(index)}
                className={cn(
                  "flex w-full items-center gap-2.5 rounded-[10px] border px-3 py-2.5 text-left transition-colors",
                  isCurrent
                    ? "border-[var(--color-primary)] bg-[var(--color-primary-soft)] text-[var(--color-text)]"
                    : isDone
                      ? "border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text)] hover:border-[var(--color-primary)]"
                      : "border-[var(--color-border)] bg-[var(--color-surface-subtle)] text-[var(--color-text-muted)]",
                  canNavigate ? "cursor-pointer" : "cursor-not-allowed opacity-70"
                )}
              >
                <span
                  className={cn(
                    "flex h-6 w-6 shrink-0 items-center justify-center rounded-[6px] text-[12px] font-semibold",
                    isCurrent
                      ? "bg-[var(--color-primary)] text-white"
                      : isDone
                        ? "bg-[var(--color-success-soft)] text-[var(--color-success-ink)] border border-[var(--color-border-success)]"
                        : "bg-[var(--color-surface-muted)] text-[var(--color-text-muted)] border border-[var(--color-border)]"
                  )}
                >
                  {isDone ? <Check className="h-3.5 w-3.5" aria-hidden="true" /> : index + 1}
                </span>
                <span className="min-w-0">
                  <span className="block truncate text-[13px] font-semibold">{step.label}</span>
                  {step.hint ? (
                    <span className="block truncate text-[11px] text-[var(--color-text-muted)]">{step.hint}</span>
                  ) : null}
                </span>
              </button>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
