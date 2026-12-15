import { useState } from "react";
import { ChevronDown, ChevronRight, Terminal } from "lucide-react";
import { Button } from "../components/Button";
import { Surface } from "../components/Surface";

/**
 * Operator/developer technical payload viewer. Never placed as primary creator workflow;
 * preserves full inspection of underlying manifests, provider traces, and JSON records.
 */
export function DiagnosticsPanel({
  title = "Technical diagnostics & raw records",
  description = "Structured server payload and trace metadata for authorized operators.",
  data,
  defaultOpen = false,
}: {
  title?: string;
  description?: string;
  data: unknown;
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);

  return (
    <Surface muted padded="sm" className="border-[var(--color-border)]">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Terminal className="h-4 w-4 text-[var(--color-text-muted)]" aria-hidden="true" />
          <div>
            <p className="text-[13px] font-semibold text-[var(--color-text)]">{title}</p>
            <p className="text-[12px] text-[var(--color-text-muted)]">{description}</p>
          </div>
        </div>
        <Button
          variant="outline"
          size="sm"
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
          className="bg-white"
        >
          {open ? <ChevronDown className="h-4 w-4" aria-hidden="true" /> : <ChevronRight className="h-4 w-4" aria-hidden="true" />}
          <span>{open ? "Hide technical JSON" : "Show technical JSON"}</span>
        </Button>
      </div>
      {open ? (
        <pre className="mt-3 max-h-[380px] overflow-auto rounded-[8px] border border-[var(--color-border)] bg-white p-3 font-mono text-[12px] leading-relaxed text-[var(--color-text)]">
          {JSON.stringify(data, null, 2)}
        </pre>
      ) : null}
    </Surface>
  );
}
