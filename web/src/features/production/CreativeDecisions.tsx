import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { request } from "../../lib/api-client";
import { queryKeys } from "../../lib/query-keys";
import { Button } from "../../design-system/components/Button";
import { Surface } from "../../design-system/components/Surface";

type Concept = { id: string; premise: string; opening_event: string };
type Repair = {
  criterion: string;
  window: [number, number];
  instruction: string;
  observation?: string;
  estimated_cost_usd: number;
  confidence?: number;
  scene_ids: string[];
};
const engines: Record<string, string> = {
  manim: "Manim", remotion: "Remotion", web_canvas: "Web Canvas",
  webgl_three_gsap: "Three.js and GSAP", python_frame: "Python",
};
const reasons: Record<string, string> = {
  first_valid_candidate: "First cut to pass technical checks",
  evaluations_not_comparable: "Review coverage differs between cuts",
  improvement_below_threshold: "The revision did not improve enough",
  challenger_failed_mandatory_gates: "Required checks failed",
  new_serious_regressions: "The revision introduced a serious issue",
  independent_evidence_of_improvement: "The revised cut scored higher",
};
function timestamp(seconds: number) {
  const tenths = Math.round(seconds * 10);
  const whole = Math.floor(tenths / 10);
  return Math.floor(whole / 60) + ":" + String(whole % 60).padStart(2, "0") +
    (tenths % 10 ? "." + tenths % 10 : "");
}
type Decision = {
  concepts?: Concept[];
  selected_concept?: Concept;
  choices_sha256?: string;
  concept_choice?: string;
  feasible_ids?: string[];
  committed_runtime?: { runtime: string; adapter_version?: string };
  technical_challenges?: string[];
  best_candidate_id?: string;
  candidates?: Record<string, { sha256: string; full_av_review: boolean; limitations: string[]; reason: string; repair_plan?: Repair[] }>;
};
type Asset = { id: string; name: string; number: number; kind: string;
  rights: { license?: string; allowed_uses?: string[] }; compatibility: { runtimes?: string[] } };

export function CreativeDecisions({ applied, id, canChoose }: { applied: unknown; id: string; canChoose: boolean }) {
  const cp = (applied as { cp2?: Decision } | undefined)?.cp2;
  const cache = useQueryClient();
  const assets = useQuery({
    queryKey: ["compound-assets", id],
    queryFn: () => request<Asset[]>("/compound-assets"),
    enabled: Boolean(cp),
  });
  const choose = useMutation({
    mutationFn: (concept_id: string) => request("/videos/" + encodeURIComponent(id) + "/concept-choice", {
      method: "POST", body: { concept_id, choices_sha256: cp?.choices_sha256 },
    }),
    onSuccess: () => cache.invalidateQueries({ queryKey: queryKeys.video(id) }),
  });
  if (!cp) return null;
  const selected = cp.selected_concept?.id ?? cp.concept_choice;
  return (
    <Surface padded="lg" className="space-y-4 text-sm">
      <h2 className="text-lg font-semibold">Creative decisions</h2>
      <div className="grid gap-3 sm:grid-cols-2">
        {cp.concepts?.map((concept) => (
          <section key={concept.id} className="space-y-2 rounded-lg border border-[var(--color-border)] p-3">
            <h3 className="font-semibold">{concept.premise}</h3>
            <p>{concept.opening_event}</p>
            {selected === concept.id && <strong>Selected concept</strong>}
            {!selected && canChoose && cp.choices_sha256 && cp.feasible_ids?.includes(concept.id) &&
              <Button disabled={choose.isPending} onClick={() => choose.mutate(concept.id)}>Choose this concept</Button>}
          </section>
        ))}
      </div>
      {choose.isError && <p role="alert">Could not save this choice. Refresh to see the current options.</p>}
      {cp.committed_runtime && <section>
        <h3 className="font-semibold">Runtime plan</h3>
        <p>{engines[cp.committed_runtime.runtime] ?? cp.committed_runtime.runtime} {cp.committed_runtime.adapter_version}</p>
        {cp.technical_challenges?.map((item, i) => <p key={i}>{item}</p>)}
      </section>}
      {cp.candidates && <section>
        <h3 className="font-semibold">Candidate reviews</h3>
        {Object.entries(cp.candidates).map(([key, candidate]) =>
          <div className="border-t py-2" key={key}>
            <strong>{key === cp.best_candidate_id ? "Retained" : "Alternative"}</strong> · <code>{candidate.sha256.slice(0, 12)}</code>
            <p>{candidate.full_av_review ? "Full audiovisual review" : "Partial review"} · {reasons[candidate.reason] ?? candidate.reason}</p>
            {!!candidate.repair_plan?.length && <details className="mt-2">
              <summary className="cursor-pointer">Proposed repairs ({candidate.repair_plan.length})</summary>
              {candidate.repair_plan.map((patch, i) => (
                <div key={i} className="mt-2 space-y-1 break-words">
                  <strong>{timestamp(patch.window[0])} to {timestamp(patch.window[1])} ({patch.criterion.replaceAll("_", " ")})</strong>
                  {patch.observation && patch.observation !== patch.instruction && <p>{patch.observation}</p>}
                  <p>{patch.instruction}</p>
                  <p>Estimated cost ${patch.estimated_cost_usd.toFixed(2)}
                    {patch.confidence !== undefined && <> · Critic confidence {Math.round(patch.confidence * 100)}%</>}</p>
                </div>
              ))}
            </details>}
            {candidate.limitations.map((text, i) => <p key={i}>{text}</p>)}
          </div>)}
      </section>}
      <details>
        <summary className="cursor-pointer font-semibold">Compound asset library</summary>
        {assets.isPending ? "Loading versions…" : assets.isError ? "Library unavailable." :
          !assets.data.length ? "No reviewed assets yet." : assets.data.map((asset) =>
            <div key={asset.id} className="border-t py-2">
              <strong>{asset.name} · v{asset.number}</strong> · {asset.kind}
              <p>{asset.rights.license ?? "Rights unspecified"} · {asset.rights.allowed_uses?.join(", ")}</p>
              <p>Compatible with {asset.compatibility.runtimes?.join(", ") || "unspecified runtimes"}</p>
            </div>)}
      </details>
    </Surface>
  );
}
