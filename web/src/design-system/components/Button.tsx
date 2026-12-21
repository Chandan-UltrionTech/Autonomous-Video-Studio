import { forwardRef, type ButtonHTMLAttributes } from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { Loader2 } from "lucide-react";
import { cn } from "../../lib/cn";

export const buttonVariants = cva(
  [
    "inline-flex items-center justify-center gap-2 font-medium whitespace-nowrap select-none cursor-pointer",
    "rounded-[8px] transition-colors duration-150",
    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--color-focus)]",
    "disabled:pointer-events-none disabled:opacity-50",
  ].join(" "),
  {
    variants: {
      variant: {
        primary:
          "bg-[var(--color-primary)] text-[var(--color-on-primary)] hover:bg-[var(--color-primary-hover)] shadow-[var(--shadow-xs)] border border-transparent",
        secondary:
          "bg-[var(--color-surface-muted)] text-[var(--color-text)] border border-[var(--color-border-strong)] hover:bg-[var(--color-surface-hover)]",
        outline:
          "bg-[var(--color-surface)] text-[var(--color-text)] border border-[var(--color-border-strong)] hover:bg-[var(--color-surface-subtle)]",
        ghost:
          "bg-transparent text-[var(--color-text-muted)] border border-transparent hover:bg-[var(--color-surface-muted)] hover:text-[var(--color-text)]",
        danger:
          "bg-[var(--color-danger)] text-[var(--color-on-primary)] hover:bg-[var(--color-danger-hover)] border border-transparent shadow-[var(--shadow-xs)]",
        dangerOutline:
          "bg-[var(--color-surface)] text-[var(--color-danger-ink)] border border-[var(--color-danger)] hover:bg-[var(--color-danger-soft)]",
      },
      size: {
        sm: "h-9 px-3 text-[13px]",
        md: "h-10 px-4 text-[14px]",
        lg: "h-11 px-5 text-[15px]",
        icon: "h-10 w-10 p-0",
      },
    },
    defaultVariants: {
      variant: "primary",
      size: "md",
    },
  }
);

export interface ButtonProps
  extends ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  pending?: boolean;
  pendingText?: string;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, pending, pendingText, disabled, children, type = "button", ...props }, ref) => {
    return (
      <button
        ref={ref}
        type={type}
        disabled={disabled || pending}
        aria-busy={pending || undefined}
        className={cn(buttonVariants({ variant, size }), className)}
        {...props}
      >
        {pending ? <Loader2 className="h-4 w-4 animate-spin shrink-0" aria-hidden="true" /> : null}
        {pending && pendingText ? (
          <span>{pendingText}</span>
        ) : (
          <span className="inline-flex items-center justify-center gap-2">{children}</span>
        )}
      </button>
    );
  }
);
Button.displayName = "Button";
