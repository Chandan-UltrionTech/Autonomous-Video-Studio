import { useEffect, useRef, useState } from "react";
import { Check, Pencil, X } from "lucide-react";
import { cn } from "../../lib/cn";
import { inlineRenameSchema } from "../../lib/validation";

export interface InlineRenameProps {
  value: string;
  onSave: (nextValue: string) => Promise<void> | void;
  canEdit?: boolean;
  label?: string;
  as?: "h1" | "h2" | "span";
  className?: string;
}

/**
 * Accessible inline title editor with Enter-to-save, Escape-to-cancel,
 * explicit controls, validation, and automatic revert on failed server save.
 */
export function InlineRename({
  value,
  onSave,
  canEdit = true,
  label = "Rename",
  as = "h1",
  className,
}: InlineRenameProps) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(value);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!editing) setDraft(value);
  }, [value, editing]);

  useEffect(() => {
    if (editing) {
      inputRef.current?.focus();
      inputRef.current?.select();
    }
  }, [editing]);

  const cancel = () => {
    setDraft(value);
    setError(null);
    setEditing(false);
    window.requestAnimationFrame(() => triggerRef.current?.focus());
  };

  const commit = async () => {
    const parsed = inlineRenameSchema.safeParse({ value: draft });
    if (!parsed.success) {
      setError(parsed.error.issues[0]?.message ?? "Enter a valid name.");
      return;
    }
    const clean = parsed.data.value;
    if (clean === value.trim()) {
      setEditing(false);
      setError(null);
      return;
    }
    setPending(true);
    setError(null);
    try {
      await onSave(clean);
      setEditing(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save that name.");
    } finally {
      setPending(false);
    }
  };

  if (!editing) {
    const HeadingTag = as;
    return (
      <div className={cn("inline-flex max-w-full flex-wrap items-center gap-2", className)}>
        <HeadingTag
          title={value}
          className={cn(
            "min-w-0 break-words",
            as === "h1" && "text-[24px] leading-[1.2] font-semibold sm:text-[28px]",
            as === "h2" && "text-[20px] leading-[1.25] font-semibold",
            as === "span" && "text-[15px] font-medium"
          )}
        >
          {value}
        </HeadingTag>
        {canEdit ? (
          <button
            ref={triggerRef}
            type="button"
            onClick={() => setEditing(true)}
            aria-label={label}
            title={label}
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-[6px] border border-transparent text-[var(--color-text-muted)] hover:border-[var(--color-border)] hover:bg-[var(--color-surface-muted)] hover:text-[var(--color-text)] cursor-pointer"
          >
            <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        ) : null}
      </div>
    );
  }

  return (
    <div className={cn("flex flex-col gap-1.5", className)}>
      <div className="flex flex-wrap items-center gap-2">
        <input
          ref={inputRef}
          type="text"
          value={draft}
          disabled={pending}
          aria-label={label}
          aria-invalid={Boolean(error) || undefined}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              void commit();
            } else if (e.key === "Escape") {
              e.preventDefault();
              cancel();
            }
          }}
          className="min-h-[40px] min-w-[220px] flex-1 rounded-[8px] border border-[var(--color-border-strong)] bg-[var(--color-surface)] px-3 py-1.5 text-[16px] font-medium text-[var(--color-text)] focus-visible:outline-2 focus-visible:outline-[var(--color-focus)]"
        />
        <button
          type="button"
          disabled={pending}
          onClick={() => void commit()}
          aria-label="Save name"
          className="inline-flex h-10 items-center gap-1.5 rounded-[8px] bg-[var(--color-primary)] px-3 text-[13px] font-medium text-white hover:bg-[var(--color-primary-hover)] disabled:opacity-50 cursor-pointer"
        >
          <Check className="h-4 w-4" aria-hidden="true" />
          <span>{pending ? "Saving..." : "Save"}</span>
        </button>
        <button
          type="button"
          disabled={pending}
          onClick={cancel}
          aria-label="Cancel rename"
          className="inline-flex h-10 items-center gap-1 rounded-[8px] border border-[var(--color-border-strong)] bg-[var(--color-surface)] px-3 text-[13px] font-medium text-[var(--color-text)] hover:bg-[var(--color-surface-muted)] cursor-pointer"
        >
          <X className="h-4 w-4" aria-hidden="true" />
          <span>Cancel</span>
        </button>
      </div>
      {error ? (
        <p role="alert" className="text-[13px] text-[var(--color-danger-ink)]">
          {error}
        </p>
      ) : null}
    </div>
  );
}
