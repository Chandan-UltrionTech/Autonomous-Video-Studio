import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { request } from "../../lib/api-client";
import { Badge } from "../../design-system/components/Badge";
import { Button } from "../../design-system/components/Button";
import { Input, SelectNative } from "../../design-system/components/Input";
import { Surface } from "../../design-system/components/Surface";

interface CampaignSummary {
  id: string;
  campaign_key: string;
  name: string;
  audience: string;
  region: string;
  timezone: string;
  brand_name: string;
  approver_user_id: string | null;
  reply_owner_user_id: string | null;
}

interface IdeaSummary {
  id: string;
  bank_id: string;
  pillar: number;
  format: "short" | "long";
  source_page: number;
  source_mode: "script" | "outline" | "brief_only";
  current_revision_number: number;
  evidence_status: string;
  local_edited: boolean;
  eligible: boolean;
  required_footage: boolean;
  title: string;
  payload: Record<string, unknown>;
}

interface IdeaDetail extends IdeaSummary {
  original_revision?: { revision_number: number; payload: Record<string, unknown> } | null;
  revisions?: Array<{ id: string; revision_number: number; origin: string; created_at: string; payload: Record<string, unknown> }>;
}

interface BatchPrepResult {
  count: number;
  draft_only: boolean;
  total_expected_usd: number;
  total_conservative_usd: number;
  total_estimated_wall_seconds: number;
  items: Array<{
    bank_id: string;
    status: string;
    format: string;
    duration_seconds: number;
    estimate: { expected_usd: number; estimated_wall_seconds: number };
    missing_requirements: string[];
  }>;
}

import { RecordingReview } from "./RecordingReview";
import { useNavigate } from "react-router-dom";

export function CampaignBankPage() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [selectedCampaignId, setSelectedCampaignId] = useState<string>("");
  const [pillarFilter, setPillarFilter] = useState<string>("");
  const [formatFilter, setFormatFilter] = useState<string>("");
  const [evidenceFilter, setEvidenceFilter] = useState<string>("");
  const [search, setSearch] = useState<string>("");
  const [selectedIdeaId, setSelectedIdeaId] = useState<string>("");
  const [batchIds, setBatchIds] = useState<string[]>([]);
  const [batchResult, setBatchResult] = useState<BatchPrepResult | null>(null);
  const [message, setMessage] = useState<string>("");

  const campaignsQuery = useQuery({
    queryKey: ["campaigns"],
    queryFn: () => request<CampaignSummary[]>("/campaigns"),
  });

  const activeCampaignId = selectedCampaignId || campaignsQuery.data?.[0]?.id || "";

  const ideasQuery = useQuery({
    queryKey: ["campaigns", activeCampaignId, "ideas", pillarFilter, formatFilter, evidenceFilter],
    enabled: Boolean(activeCampaignId),
    queryFn: () => {
      const params = new URLSearchParams();
      if (pillarFilter) params.set("pillar", pillarFilter);
      if (formatFilter) params.set("format", formatFilter);
      if (evidenceFilter) params.set("evidence_status", evidenceFilter);
      const qs = params.toString();
      return request<IdeaSummary[]>(`/campaigns/${activeCampaignId}/ideas${qs ? `?${qs}` : ""}`);
    },
  });

  const ideaDetailQuery = useQuery({
    queryKey: ["ideas", selectedIdeaId],
    enabled: Boolean(selectedIdeaId),
    queryFn: () => request<IdeaDetail>(`/ideas/${selectedIdeaId}`),
  });

  const prepare = useMutation({
    mutationFn: (id: string) => request<{quote_inputs: import("../../api").CreateVideo; status: string;
        missing_requirements: string[]}>(`/ideas/${id}/prepare`, {method: "POST", body: {}}),
    onSuccess: draft => {
      if (draft.status !== "ready_for_draft") {
        setMessage(draft.missing_requirements.join(" "));
        return;
      }
      navigate("/create", {state: {config: draft.quote_inputs}});
    },
    onError: (err: Error) => setMessage(err.message),
  });
  const createCampaign = useMutation({
    mutationFn: () => request<CampaignSummary>("/campaigns", {
      method: "POST", idempotencyKey: crypto.randomUUID(),
      body: { campaign_key: "ultrion-tech-v1", name: "Ultrion Tech", brand_name: "Ultrion Tech",
        audience: "Indian business owners and operations and finance heads in manufacturing, pharma, logistics, trading and hospitals",
        logo_requirement: "Use the approved black Ultrion Tech logo on a light background." },
    }),
    onSuccess: () => qc.invalidateQueries({queryKey: ["campaigns"]}),
    onError: (err: Error) => setMessage(err.message),
  });

  const previewSeed = useMutation({
    mutationFn: async () => {
      const preview = await request<{ preview_digest: string; added: string[]; changed_source: string[]; conflicts_with_local_edit: string[] }>(
        `/campaigns/${activeCampaignId}/ideas/import`,
        { method: "POST", body: { mode: "preview" } }
      );
      return { ...preview, campaign: activeCampaignId };
    },
    onError: (err: Error) => setMessage(err.message),
  });
  const importMutation = useMutation({
    mutationFn: async () => {
      const preview = previewSeed.data;
      if (!preview || preview.campaign !== activeCampaignId) throw Error("Preview the selected campaign first.");
      return request<{ created_or_updated: string[]; skipped_conflicts: string[] }>(
        `/campaigns/${activeCampaignId}/ideas/import`,
        {
          method: "POST",
          idempotencyKey: `ui-import-${Date.now()}`,
          body: { mode: "apply", preview_digest: preview.preview_digest },
        }
      );
    },
    onSuccess: (res) => {
      previewSeed.reset();
      setMessage(`Imported seed: ${res.created_or_updated.length} updated, ${res.skipped_conflicts.length} conflicts preserved.`);
      qc.invalidateQueries({ queryKey: ["campaigns", activeCampaignId, "ideas"] });
    },
    onError: (err: Error) => setMessage(err.message),
  });

  const batchMutation = useMutation({
    mutationFn: () =>
      request<BatchPrepResult>(`/campaigns/${activeCampaignId}/ideas/prepare-batch`, {
        method: "POST",
        body: { idea_ids: batchIds },
      }),
    onSuccess: (res) => {
      setBatchResult(res);
      setMessage(`Prepared ${res.count} draft-only brief(s). No jobs or release authority created.`);
    },
    onError: (err: Error) => setMessage(err.message),
  });

  const filteredIdeas = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (ideasQuery.data ?? []).filter((item) => {
      if (!q) return true;
      return item.bank_id.toLowerCase().includes(q) || (item.title || "").toLowerCase().includes(q);
    });
  }, [ideasQuery.data, search]);

  const toggleBatch = (id: string) => {
    setBatchIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : prev.length < 5 ? [...prev, id] : prev
    );
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[22px] font-semibold text-[var(--color-text)]">Campaign bank</h1>
          <p className="text-[14px] text-[var(--color-text-muted)]">
            Governed content bank with immutable brief revisions and draft-only preparation.
          </p>
        </div>
        {campaignsQuery.isSuccess && !campaignsQuery.data.length && (
          <Button disabled={createCampaign.isPending} onClick={() => createCampaign.mutate()}>
            Create Ultrion Tech campaign
          </Button>
        )}
        {activeCampaignId && (
          <div className="flex flex-wrap gap-2">
            <a className="self-center underline" href={`/campaigns/outcomes?campaign=${encodeURIComponent(activeCampaignId)}`}>Weekly outcomes</a>
            <Button
              variant="outline"
              onClick={() => previewSeed.mutate()}
              disabled={previewSeed.isPending || importMutation.isPending}
            >
              Preview seed
            </Button>
            {previewSeed.data && previewSeed.data.campaign === activeCampaignId && (
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span>{previewSeed.data.added.length} new · {previewSeed.data.changed_source.length} changed ·
                  Local edits preserved {previewSeed.data.conflicts_with_local_edit.join(", ") || "—"}</span>
                <Button onClick={() => importMutation.mutate()} disabled={importMutation.isPending}>Apply reviewed import</Button>
              </div>
            )}
            <Button
              onClick={() => batchMutation.mutate()}
              disabled={batchIds.length === 0 || batchMutation.isPending}
            >
              Prepare {batchIds.length}/5 drafts
            </Button>
          </div>
        )}
      </div>

      {message && (
        <Surface role="status" padded="sm" className="text-[13px] text-[var(--color-text)]">
          {message}
        </Surface>
      )}

      <Surface padded="md" className="grid grid-cols-1 gap-3 md:grid-cols-5">
        <SelectNative
          aria-label="Campaign"
          value={activeCampaignId}
          onChange={(e) => {
            setSelectedCampaignId(e.target.value);
            setSelectedIdeaId("");
            setBatchIds([]);
          }}
        >
          {(campaignsQuery.data ?? []).map((c) => (
            <option key={c.id} value={c.id}>
              {c.name} ({c.region})
            </option>
          ))}
        </SelectNative>
        <SelectNative aria-label="Pillar filter" value={pillarFilter} onChange={(e) => setPillarFilter(e.target.value)}>
          <option value="">All pillars</option>
          <option value="1">Pillar 1 · Work that wastes time</option>
          <option value="2">Pillar 2 · Before you spend on AI</option>
          <option value="3">Pillar 3 · See it working</option>
          <option value="4">Pillar 4 · Help your team use AI</option>
        </SelectNative>
        <SelectNative aria-label="Format filter" value={formatFilter} onChange={(e) => setFormatFilter(e.target.value)}>
          <option value="">All formats</option>
          <option value="short">Short (9:16, 30–60s)</option>
          <option value="long">Long (16:9, 300–420s)</option>
        </SelectNative>
        <SelectNative aria-label="Evidence filter" value={evidenceFilter} onChange={(e) => setEvidenceFilter(e.target.value)}>
          <option value="">All evidence states</option>
          <option value="not_required">No footage required</option>
          <option value="awaiting_footage">Awaiting footage</option>
          <option value="cleared">Cleared</option>
          <option value="skipped">Skipped</option>
        </SelectNative>
        <Input
          aria-label="Search bank"
          placeholder="Search ID or title..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </Surface>

      {batchResult && (
        <Surface padded="md" className="space-y-2 border-[var(--color-border)]">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-[15px] font-semibold">Draft batch summary (draft-only)</h2>
            <span className="text-[13px] text-[var(--color-text-muted)]">
              Est. ${batchResult.total_expected_usd.toFixed(4)} expected · ${batchResult.total_conservative_usd.toFixed(4)} conservative · {batchResult.total_estimated_wall_seconds}s
            </span>
          </div>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-5">
            {batchResult.items.map((item) => (
              <div key={item.bank_id} className="rounded border border-[var(--color-border)] p-2 text-[12px]">
                <div className="font-semibold">{item.bank_id} · {item.format}</div>
                <div>Status: {item.status}</div>
                <div>{item.duration_seconds}s · ${item.estimate.expected_usd.toFixed(4)}</div>
              </div>
            ))}
          </div>
        </Surface>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Surface padded="md" className="space-y-2 lg:col-span-2">
          {filteredIdeas.length === 0 ? (
            <p className="text-[14px] text-[var(--color-text-muted)]">
              {activeCampaignId ? "No ideas match the current filters." : "Create a campaign to begin importing the reviewed seed."}
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-[13px] max-sm:[&_th:nth-child(n+4)]:hidden max-sm:[&_td:nth-child(4)]:hidden max-sm:[&_td:nth-child(5)]:hidden max-sm:[&_tr]:grid max-sm:[&_tr]:grid-cols-[40px_36px_minmax(0,1fr)]">
                <thead>
                  <tr className="border-b border-[var(--color-border)] text-[var(--color-text-muted)]">
                    <th className="py-2 pr-2">Pick</th>
                    <th className="py-2 pr-2">ID</th>
                    <th className="py-2 pr-2">Title</th>
                    <th className="py-2 pr-2">Format</th>
                    <th className="py-2 pr-2">Mode</th>
                    <th className="py-2">Evidence</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredIdeas.map((idea) => (
                    <tr
                      key={idea.id}
                      className="cursor-pointer border-b border-[var(--color-border)] hover:bg-[var(--color-surface-subtle)]"
                      onClick={() => setSelectedIdeaId(idea.id)}
                    >
                      <td className="py-2 pr-2" onClick={(e) => e.stopPropagation()}>
                        <input
                          type="checkbox"
                          aria-label={`Select ${idea.bank_id} for draft batch`}
                          checked={batchIds.includes(idea.id)}
                          onChange={() => toggleBatch(idea.id)}
                        />
                      </td>
                      <td className="py-2 pr-2 font-mono font-semibold">{idea.bank_id}</td>
                      <td className="py-2 pr-2">
                        <button type="button" className="text-left hover:underline focus-visible:underline">
                          {idea.title}
                        </button>
                        <span className="block text-xs text-[var(--color-text-muted)] sm:hidden">
                          {idea.format} · {idea.source_mode}
                        </span>
                      </td>
                      <td className="py-2 pr-2">{idea.format}</td>
                      <td className="py-2 pr-2">{idea.source_mode}</td>
                      <td className="py-2 max-sm:col-span-3 max-sm:pl-[76px] max-sm:pt-0">
                        <Badge intent={idea.evidence_status === "awaiting_footage" ? "attention" : "neutral"}>
                          {idea.evidence_status}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Surface>

        <Surface padded="md" className="space-y-3">
          {ideaDetailQuery.data ? (
            <>
              <div className="flex items-center justify-between">
                <h2 className="text-[16px] font-semibold">
                  {ideaDetailQuery.data.bank_id} · r{ideaDetailQuery.data.current_revision_number}
                </h2>
                <Badge intent="neutral">p.{ideaDetailQuery.data.source_page}</Badge>
              </div>
              <p className="text-[14px] font-medium">{ideaDetailQuery.data.title}</p>
              <div className="space-y-1 text-[13px] text-[var(--color-text-muted)]">
                <div><strong>Main point:</strong> {String(ideaDetailQuery.data.payload.main_point || "—")}</div>
                <div><strong>Explicit CTA:</strong> {String(ideaDetailQuery.data.payload.explicit_cta || "Pillar default")}</div>
                <div><strong>Source mode:</strong> {ideaDetailQuery.data.source_mode}</div>
              </div>
              <Button disabled={prepare.isPending || (ideaDetailQuery.data.required_footage &&
                !(ideaDetailQuery.data.bank_id === "S25" && ideaDetailQuery.data.evidence_status === "cleared"))}
                onClick={() => prepare.mutate(selectedIdeaId)}>Open production draft</Button>
              {ideaDetailQuery.data.required_footage && (
                <p role="status" className="text-sm">
                  {ideaDetailQuery.data.bank_id !== "S25"
                    ? "Draft blocked. This idea needs cleared footage and a verified recording workflow. Only S25 supports clearance here."
                    : ideaDetailQuery.data.evidence_status !== "cleared"
                      ? "Draft blocked. Verify and clear the invoice recording first."
                      : "Recording cleared for drafting. Review the final frames before approval."}
                </p>
              )}
              {ideaDetailQuery.data.required_footage && <RecordingReview key={selectedIdeaId}
                ideaId={selectedIdeaId} bankId={ideaDetailQuery.data.bank_id} />}
              {ideaDetailQuery.data.payload.supplied_voiceover && (
                <div className="space-y-1">
                  <div className="text-[12px] font-semibold uppercase text-[var(--color-text-muted)]">Supplied script</div>
                  <pre className="whitespace-pre-wrap rounded border border-[var(--color-border)] p-2 text-[12px]">
                    {String(ideaDetailQuery.data.payload.supplied_voiceover)}
                  </pre>
                </div>
              )}
              {ideaDetailQuery.data.original_revision && ideaDetailQuery.data.current_revision_number > 1 && (
                <div className="space-y-1 border-t border-[var(--color-border)] pt-2">
                  <div className="text-[12px] font-semibold text-[var(--color-text-muted)]">
                    Original r1 main point
                  </div>
                  <p className="text-[12px]">{String(ideaDetailQuery.data.original_revision.payload.main_point || "—")}</p>
                </div>
              )}
            </>
          ) : (
            <p className="text-[13px] text-[var(--color-text-muted)]">Select an idea row to inspect original copy and revisions.</p>
          )}
        </Surface>
      </div>
    </div>
  );
}
