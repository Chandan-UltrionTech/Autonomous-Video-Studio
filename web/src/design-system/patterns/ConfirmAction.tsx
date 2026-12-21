import type { ReactNode } from "react";
import { Button } from "../components/Button";
import { Dialog, DialogContent, DialogFooter } from "../components/Dialog";

export interface ConfirmActionProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description: string;
  consequence?: string;
  confirmLabel: string;
  cancelLabel?: string;
  destructive?: boolean;
  pending?: boolean;
  children?: ReactNode;
  onConfirm: () => Promise<void> | void;
}

export function ConfirmAction({
  open,
  onOpenChange,
  title,
  description,
  consequence,
  confirmLabel,
  cancelLabel = "Keep as is",
  destructive = false,
  pending = false,
  children,
  onConfirm,
}: ConfirmActionProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title={title} description={description} role="alertdialog">
        {consequence ? (
          <div
            className={
              destructive
                ? "rounded-[8px] border border-[var(--color-border-danger)] bg-[var(--color-danger-soft)] p-3 text-[13px] text-[var(--color-danger-ink)]"
                : "rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-3 text-[13px] text-[var(--color-text)]"
            }
          >
            {consequence}
          </div>
        ) : null}
        {children ? <div className="mt-3">{children}</div> : null}
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)} disabled={pending}>
            {cancelLabel}
          </Button>
          <Button
            variant={destructive ? "danger" : "primary"}
            pending={pending}
            pendingText="Working..."
            onClick={() => void onConfirm()}
          >
            {confirmLabel}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
