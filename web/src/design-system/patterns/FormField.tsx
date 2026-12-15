import { useId, type ReactNode } from "react";
import { cn } from "../../lib/cn";

export interface FormFieldProps {
  label: string;
  htmlFor?: string;
  optional?: boolean;
  helper?: string;
  error?: string | null;
  children: (props: { id: string; describedBy?: string; hasError: boolean }) => ReactNode;
  className?: string;
}

export function FormField({
  label,
  htmlFor,
  optional = false,
  helper,
  error,
  children,
  className,
}: FormFieldProps) {
  const autoId = useId();
  const id = htmlFor ?? autoId;
  const helperId = helper ? `${id}-help` : undefined;
  const errorId = error ? `${id}-error` : undefined;
  const describedBy = [helperId, errorId].filter(Boolean).join(" ") || undefined;

  return (
    <div className={cn("flex flex-col gap-1.5", className)}>
      <div className="flex items-baseline justify-between gap-2">
        <label htmlFor={id} className="text-[14px] font-medium text-[var(--color-text)]">
          {label}
        </label>
        {optional ? <span className="text-[12px] text-[var(--color-text-muted)]">Optional</span> : null}
      </div>
      {children({ id, describedBy, hasError: Boolean(error) })}
      {helper ? (
        <p id={helperId} className="text-[12px] leading-snug text-[var(--color-text-muted)]">
          {helper}
        </p>
      ) : null}
      {error ? (
        <p id={errorId} role="alert" className="text-[13px] font-medium text-[var(--color-danger-ink)]">
          {error}
        </p>
      ) : null}
    </div>
  );
}
