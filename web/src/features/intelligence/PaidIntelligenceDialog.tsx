import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createIdempotencyKey, request } from "../../lib/api-client";
import { Button } from "../../design-system/components/Button";
import { Dialog, DialogContent, DialogFooter } from "../../design-system/components/Dialog";
import { Input, Textarea } from "../../design-system/components/Input";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { FormField } from "../../design-system/patterns/FormField";

interface Evaluation {
  id: string;
  status: "queued" | "running" | "cancel_requested" | "reconciliation_required" | "completed" | "failed" | "cancelled";
  error: { message: string } | null;
  result: { verdict: string; findings: string[] } | {
    visual_language: string; editing: string; storytelling: string; audio_observations: string;
    transferable_techniques: string[]; limitations: string[];
  } | { hook: string; director_brief: string; source_urls: string[] } | null;
  cost_micro_usd: number | null;
  cost_basis: string;
}

const endpoint = "/intelligence/operations";

type Subject = { kind: "skill"; packageId: string; versionId: string }
  | { kind: "reference"; projectId: string; assetId: string; audioOnly?: boolean }
  | { kind: "idea"; operationId: string; candidateId: string; genre: string; language: string; audience: string };

export function PaidIntelligenceDialog({ subject, name, workspaceId, onClose, onApply, onUseIdea }: {
  subject: Subject; name: string; workspaceId: string; onClose: () => void; onApply?: () => void;
  onUseIdea?: (brief: string) => void;
}) {
  const cache = useQueryClient();
  const [key] = useState(createIdempotencyKey);
  const [expectedBehavior, setExpectedBehavior] = useState("");
  const [ceiling, setCeiling] = useState("");
  const [consent, setConsent] = useState(false);
  const [operationId, setOperationId] = useState("");
  const operationPath = endpoint + "/" + encodeURIComponent(operationId);
  const queryKey = ["skill-evaluation", workspaceId, operationId];
  const query = useQuery({
    queryKey,
    enabled: Boolean(operationId),
    queryFn: ({ signal }) => request<Evaluation>(operationPath, { signal }),
    refetchInterval: (current) => ["completed", "failed", "cancelled"].includes(current.state.data?.status ?? "") ? false : 2000,
  });
  const start = useMutation({
    mutationFn: () => request<Evaluation>(endpoint, {
      method: "POST", idempotencyKey: key,
      body: {
        ...(subject.kind === "reference" ? {
          operation_type: "reference_analysis", project_id: subject.projectId, reference_asset_id: subject.assetId,
          authorize_reference_pixels: consent,
        } : subject.kind === "idea" ? {
          operation_type: "idea_development",
          idea_selection: { operation_id: subject.operationId, candidate_id: subject.candidateId },
          idea_genre: subject.genre, idea_language: subject.language, idea_audience: subject.audience,
        } : {
          operation_type: "skill_evaluation", skill_package_id: subject.packageId, skill_version_id: subject.versionId,
          expected_behavior: expectedBehavior.trim(),
        }),
        ceiling_micro_usd: Math.round(Number(ceiling) * 1_000_000),
        authorize_spend: true,
      },
    }),
    onSuccess: (operation) => {
      cache.setQueryData(["skill-evaluation", workspaceId, operation.id], operation);
      setOperationId(operation.id);
    },
  });
  const cancel = useMutation({
    mutationFn: () => request<Evaluation>(operationPath + "/cancel", { method: "POST" }),
    onSuccess: (operation) => cache.setQueryData(queryKey, operation),
  });
  const result = query.data;
  const apply = useMutation({
    mutationFn: () => request(operationPath + "/apply-reference", { method: "POST" }),
    onSuccess: onApply,
  });
  const isReference = subject.kind === "reference";
  const isIdea = subject.kind === "idea";
  const ready = isReference ? consent : isIdea || Boolean(expectedBehavior.trim());
  return (
    <Dialog open onOpenChange={(open) => { if (!open && !start.isPending) onClose(); }}>
      <DialogContent title={(isReference ? "Analyze " : isIdea ? "Develop " : "Evaluate ") + name}
        description={isReference
          ? subject.audioOnly
            ? "OpenAI receives measured audio characteristics. The analysis describes acoustic patterns without transcribing the recording."
            : "OpenAI receives this still image or sampled video frames. You can review the analysis before using it in creative direction."
          : isIdea ? "OpenAI develops a hook and director brief from the selected topic and its sources."
            : "OpenAI evaluates the saved instructions against your criteria. This does not change security approval."}>
        {operationId ? (
          <div className="space-y-3">
            <p role="status" className="capitalize">{(result?.status ?? "queued").replaceAll("_", " ")}</p>
            {result?.error ? <p className="text-sm">{result.error.message}</p> : null}
            {query.error ? <ErrorState error={query.error} /> : null}
            {cancel.error ? <ErrorState error={cancel.error} /> : null}
            {result?.cost_micro_usd != null ? (
              <p>Cost · USD {(result.cost_micro_usd / 1_000_000).toFixed(6)} · {result.cost_basis.replaceAll("_", " ")}</p>
            ) : null}
            {result?.result && "findings" in result.result ? (
              <ul className="list-disc pl-5">
                {result.result.findings.map((finding, index) => <li key={index}>{finding}</li>)}
              </ul>
            ) : null}
            {result?.result && "visual_language" in result.result ? (
              <div className="space-y-3">
                <p>{result.result.visual_language}</p>
                <p>{result.result.editing}</p>
                <p>{result.result.storytelling}</p>
                <p>{result.result.audio_observations}</p>
                <ul className="list-disc pl-5">
                  {result.result.transferable_techniques.concat(result.result.limitations).map((detail, index) => <li key={index}>{detail}</li>)}
                </ul>
                {apply.error ? <ErrorState error={apply.error} /> : null}
                <Button pending={apply.isPending} disabled={apply.isSuccess} onClick={() => apply.mutate()}>
                  {apply.isSuccess ? "Applied to reference" : "Use in creative direction"}
                </Button>
              </div>
            ) : null}
            {result?.result && "director_brief" in result.result ? (
              <div className="space-y-3">
                <p className="font-semibold">{result.result.hook}</p>
                <p className="whitespace-pre-wrap">{result.result.director_brief}</p>
                {onUseIdea ? (
                  <Button onClick={() => {
                    if (result.result && "director_brief" in result.result) onUseIdea(result.result.director_brief);
                  }}>Use director brief</Button>
                ) : null}
              </div>
            ) : null}
            {result?.status === "queued" || result?.status === "running" ? (
              <Button variant="outline" pending={cancel.isPending} onClick={() => cancel.mutate()}>Cancel evaluation</Button>
            ) : null}
          </div>
        ) : (
          <form className="space-y-4" onSubmit={(event) => {
            event.preventDefault();
            if (ready && Number(ceiling) > 0 && Number(ceiling) <= 5) start.mutate();
          }}>
            {isReference ? (
              <label className="flex items-start gap-2">
                <input type="checkbox" required checked={consent} onChange={(event) => setConsent(event.target.checked)} />
                <span>{subject.audioOnly
                  ? "I authorize sending measured audio characteristics to OpenAI for this analysis."
                  : "I authorize sending the reference pixels to OpenAI for this analysis."}</span>
              </label>
            ) : isIdea ? null : (
              <FormField label="Expected behavior">
                {({ id }) => <Textarea id={id} required rows={3} value={expectedBehavior} maxLength={2000}
                  onChange={(event) => setExpectedBehavior(event.target.value)} />}
              </FormField>
            )}
            <FormField label="Spending ceiling in USD" helper="A stopped evaluation may still incur charges after dispatch.">
              {({ id }) => <Input id={id} type="number" min="0.000001" max="5" step="0.000001" required value={ceiling}
                onChange={(event) => setCeiling(event.target.value)} />}
            </FormField>
            {start.error ? <ErrorState error={start.error} /> : null}
            <DialogFooter><Button type="submit" pending={start.isPending}>
              {isReference ? "Authorize and analyze" : isIdea ? "Authorize and develop" : "Authorize and evaluate"}
            </Button></DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}
