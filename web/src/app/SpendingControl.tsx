import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ShieldCheck, ShieldAlert } from "lucide-react";
import { request, type Identity } from "../api";
import { Button } from "../design-system/components/Button";
import { Dialog, DialogContent } from "../design-system/components/Dialog";
import { queryKeys } from "../lib/query-keys";

export function SpendingControl({ identity }: { identity: Identity }) {
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const control = identity.spending_control;
  const enabled = identity.no_spend;
  const expires = control?.expires_at;
  const Icon = enabled ? ShieldCheck : ShieldAlert;

  useEffect(() => {
    if (!expires) return;
    const timer = window.setTimeout(() => void client.invalidateQueries(),
      Math.max(1000, Date.parse(expires) - Date.now() + 500));
    return () => window.clearTimeout(timer);
  }, [client, expires]);

  if (!enabled && !control) return null;

  async function change(noSpend: boolean) {
    if (!control || busy) return;
    setBusy(true);
    setError("");
    try {
      const next = await request<Identity>("/settings/no-spend", {
        method: "POST", body: { schema_version: "1.0.0", no_spend: noSpend,
          revision: control.revision, accept_charges: !noSpend },
      });
      client.setQueryData(queryKeys.me(), next);
      setOpen(false);
      await client.invalidateQueries();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not change no-spend mode.");
      void client.invalidateQueries({ queryKey: queryKeys.me() });
    } finally {
      setBusy(false);
    }
  }

  return <aside className="mb-4 flex flex-wrap items-center gap-3 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-4 py-3 text-sm">
    <Icon aria-hidden="true" className={enabled ? "text-[var(--color-primary)]" : "text-[var(--color-warning)]"} size={20} />
    <div role="status" className="min-w-0 flex-1 basis-56">
      {enabled ? <><strong>No-spend mode.</strong> You can edit drafts and review saved work.
        Provider calls, autopilot runs and publishing are paused.</> :
        <><strong>No-spend mode is off.</strong> Provider charges may apply.
          {expires && <> Protection resumes at {new Date(expires).toLocaleTimeString()}.</>}</>}
    </div>
    {control && <Button type="button" size="sm" variant={enabled ? "outline" : "primary"} disabled={busy}
      onClick={() => { setError(""); if (enabled) setOpen(true); else void change(true); }}>
      {enabled ? "Turn off no-spend mode" : "Turn on no-spend mode"}
    </Button>}
    {!control && identity.roles.includes("admin") && <span className="text-xs">Controlled by server settings</span>}
    {!open && error && <p role="alert">{error}</p>}
    <Dialog open={open} onOpenChange={value => { if (!busy) { setOpen(value); setError(""); } }}>
      <DialogContent title="Turn off no-spend mode for 15 minutes?"
        description="This affects everyone in this workspace. Configured providers may charge you immediately.">
        <p className="my-4 text-sm">Queued work, autopilot and previously approved publishing may resume.
          Turning protection back on cannot cancel calls already in progress. For a free demonstration, keep protection on.</p>
        {error && <p role="alert">{error}</p>}
        <div className="flex flex-wrap justify-end gap-2">
          <Button type="button" variant="outline" disabled={busy} onClick={() => setOpen(false)}>Keep protection on</Button>
          <Button type="button" variant="dangerOutline" disabled={busy} onClick={() => void change(false)}>Allow charges for 15 minutes</Button>
        </div>
      </DialogContent>
    </Dialog>
  </aside>;
}
