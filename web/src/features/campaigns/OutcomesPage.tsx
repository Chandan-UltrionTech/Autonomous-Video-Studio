import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { request } from "../../lib/api-client";
import { Badge } from "../../design-system/components/Badge";
import { Surface } from "../../design-system/components/Surface";

import { OperationsPanel, useOperations } from "./OperationsPanel";

interface WeeklyReport {
  enquiries: { total: number; unknown_source_count: number; unassigned_count: number; overdue_count: number; by_pillar: Record<string, number>; by_creative: Record<string, number> };
  engagement: { useful_comments: number | null; messages: number | null };
  traffic: { account_total_profile_visits:number|null; account_total_website_clicks:number|null; attributable_profile_visits: number | null; attributable_website_clicks: number | null };
  reach: { account_total_views:number|null; account_total_watch_time_seconds:number|null; views: number | null; watch_time_seconds: number | null };
  calls_booked: { unique_count: number };
  inventory: { distinct_released_creatives: number; original_bank_creatives: number; standalone_cuts: number };
  decision_panel: { full_window_creatives: Record<string,number>; enquiries_per_creative_by_pillar: Record<string,number>; unlocked: boolean; threshold: number; auto_adjusts_schedule: boolean };
  responder_prompts: string[];
}

export function OutcomesPage({ campaignId }: { campaignId: string }) {
  const operations = useOperations(campaignId);
  const [day, setDay] = useState(() => new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Kolkata",
  }).format(new Date()));
  const monday = new Date(day + "T00:00:00Z");
  monday.setUTCDate(monday.getUTCDate() - (monday.getUTCDay() + 6) % 7);
  const start = monday.toISOString().slice(0, 10);
  monday.setUTCDate(monday.getUTCDate() + 6);
  const end = monday.toISOString().slice(0, 10);
  const query = useQuery({
    queryKey: ["campaigns", campaignId, "weekly", start],
    enabled: Boolean(campaignId),
    queryFn: () =>
      request<WeeklyReport>(
        `/campaigns/${encodeURIComponent(campaignId)}/weekly?start_ist=${start}T00:00:00&end_ist=${end}T23:59:59.999999`
      ),
  });

  const save = useMutation({
    mutationFn: (form: FormData) => {
      const source = String(form.get("source") || "").trim();
      const booking = String(form.get("booking") || "").trim();
      return request(`/campaigns/${encodeURIComponent(campaignId)}/enquiries`, {
        method: "POST", idempotencyKey: crypto.randomUUID(),
        body: {
          contact_ref: String(form.get("ref")).trim(),
          received_at_iso: String(form.get("received")) + ":00+05:30",
          primary_creative_key: source || null,
          primary_pillar: null,
          attribution_confidence: source ? "direct" : "unknown",
          booking_ref: booking || null, booking_status: booking ? "booked" : null,
        },
      });
    },
    onSuccess: () => Promise.all([query.refetch(), operations.refetch()]),
  });

  if (!campaignId) {
    return <p className="text-[13px] text-[var(--color-text-muted)]">Select a campaign to review Friday outcomes.</p>;
  }
  const rep = query.data;
  if (query.isError) return <p role="alert">{query.error.message}</p>;
  if (!rep) {
    return <p className="text-[13px] text-[var(--color-text-muted)]">Loading weekly outcome report...</p>;
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-[22px] font-semibold">Friday outcome review</h1>
        <label>Week containing <input aria-label="Week containing" type="date" value={day}
          onChange={(event) => { if (event.target.value && event.target.validity.valid) setDay(event.target.value); }} />
          {start} – {end} IST</label>
        <Badge intent={rep.decision_panel.unlocked ? "success" : "neutral"}>
          {rep.inventory.distinct_released_creatives}/{rep.decision_panel.threshold} distinct creatives
        </Badge>
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
        <Surface padded="md">
          <div className="text-[12px] text-[var(--color-text-muted)]">1. Enquiries</div>
          <div className="text-[24px] font-semibold">{rep.enquiries.total}</div>
          <div className="text-[12px] text-[var(--color-text-muted)]">{rep.enquiries.unknown_source_count} unknown source</div>
        </Surface>
        <Surface padded="md">
          <div className="text-[12px] text-[var(--color-text-muted)]">2. Unique calls booked</div>
          <div className="text-[24px] font-semibold">{rep.calls_booked.unique_count}</div>
        </Surface>
        <Surface padded="md">
          <div className="text-[12px] text-[var(--color-text-muted)]">Unassigned / Overdue</div>
          <div className="text-[24px] font-semibold">{rep.enquiries.unassigned_count} / {rep.enquiries.overdue_count}</div>
        </Surface>
        <Surface padded="md">
          <div className="text-[12px] text-[var(--color-text-muted)]">Standalone cuts</div>
          <div className="text-[24px] font-semibold">{rep.inventory.standalone_cuts}</div>
        </Surface>
      </div>
      <Surface padded="md" className="space-y-1 text-[13px]">
        <h2 className="font-semibold">Enquiries by source</h2>
        {Object.entries(rep.enquiries.by_pillar).map(([key,total])=><p key={key}>Pillar {key} · {total}</p>)}
        {Object.entries(rep.enquiries.by_creative ?? {}).map(([key,total])=>
          <p className="break-all" key={key}>{operations.data?.releases.find(r=>r.creative_key===key)?.bank_id} · {key} · {total}</p>)}
        <h2 className="font-semibold">3. Conversations</h2>
        <p>Messages {rep.engagement.messages ?? "—"} · Useful comments {rep.engagement.useful_comments ?? "—"}</p>
        <h2 className="font-semibold">4. Attributed traffic</h2>
        <p>Profile visits {rep.traffic.attributable_profile_visits ?? "—"} · Website clicks {rep.traffic.attributable_website_clicks ?? "—"}</p>
        <h2 className="font-semibold">5. Reach</h2>
        <p>Views {rep.reach.views ?? "—"} · Watch time (seconds) {rep.reach.watch_time_seconds ?? "—"}</p>
        <h2 className="font-semibold">Whole account totals · excluded from attributed results</h2>
        <p>Visits {rep.traffic.account_total_profile_visits ?? "—"} · Website clicks {rep.traffic.account_total_website_clicks ?? "—"}
          {" · "}Views {rep.reach.account_total_views ?? "—"} · Watch time (seconds) {rep.reach.account_total_watch_time_seconds ?? "—"}</p>
        <p>A dash means no observation was recorded for this week.</p>
      </Surface>
      <Surface padded="md" className="space-y-3">
        <h2 className="font-semibold">Record an enquiry</h2>
        <form className="grid gap-3 sm:grid-cols-2" onSubmit={async event => {
          event.preventDefault();
          const form = event.currentTarget;
          try { await save.mutateAsync(new FormData(form)); form.reset(); } catch { /* error below */ }
        }}>
          <label>Contact reference (no personal details) <input name="ref" required maxLength={120} /></label>
          <label>Received (IST) <input name="received" type="datetime-local" required /></label>
          <label>Confirmed video <select name="source"><option value="">Unknown</option>
            {operations.data?.releases.map(r=><option key={r.creative_key} value={r.creative_key}>{r.bank_id} · {r.creative_key}</option>)}
          </select></label>
          <label>Booking reference <input name="booking" maxLength={80} /></label>
          <button className="underline" disabled={save.isPending}>Save enquiry</button>
          {save.isSuccess && <p role="status">Enquiry recorded</p>}
          {save.isError && <p role="alert">{save.error.message}</p>}
        </form>
        <div className="font-semibold">Responder prompts</div>
        <ul className="list-disc pl-5 text-[var(--color-text-muted)]">
          {rep.responder_prompts.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      </Surface>
      {operations.hasNextPage && <button type="button" disabled={operations.isFetching}
        onClick={()=>void operations.fetchNextPage()}>
        {operations.isFetchingNextPage ? "Loading older records…" : "Load older enquiries, releases and incidents"}
      </button>}
      {operations.isError && <p role="alert">{operations.error.message}</p>}
      {operations.data && <OperationsPanel key={campaignId} id={campaignId} data={operations.data} />}
      {rep.decision_panel.unlocked && <Surface padded="md">
        <h2 className="font-semibold">Enquiries per creative available all week</h2>
        {Object.entries(rep.decision_panel.full_window_creatives ?? {}).map(([pillar,count])=>
          <p key={pillar}>Pillar {pillar} · {rep.decision_panel.enquiries_per_creative_by_pillar[pillar]} per creative ({count} eligible)</p>)}
      </Surface>}
    </div>
  );
}
