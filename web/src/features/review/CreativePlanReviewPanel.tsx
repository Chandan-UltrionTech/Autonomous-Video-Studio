import { useMemo, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ExternalLink, FileText, Layers, RotateCcw } from "lucide-react";
import {
  request,
  safeExternal,
  type ReferenceAsset,
  type VideoSummary,
} from "../../lib/api-client";
import { queryKeys } from "../../lib/query-keys";
import { Badge } from "../../design-system/components/Badge";
import { Button } from "../../design-system/components/Button";
import { Surface } from "../../design-system/components/Surface";
import { Textarea } from "../../design-system/components/Input";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { FormField } from "../../design-system/patterns/FormField";

function formatTimestamp(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds));
  const mins = Math.floor(whole / 60);
  const secs = whole % 60;
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

function extractResearchSources(research: unknown): Array<{ title: string; url: string; publisher?: string }> {
  if (!research || typeof research !== "object") return [];
  const rec = research as { sources?: unknown };
  if (!Array.isArray(rec.sources)) return [];
  const out: Array<{ title: string; url: string; publisher?: string }> = [];
  for (const item of rec.sources) {
    if (!item || typeof item !== "object") continue;
    const src = item as { title?: unknown; url?: unknown; publisher?: unknown };
    const safeUrl = typeof src.url === "string" ? safeExternal(src.url) : undefined;
    if (!safeUrl) continue;
    out.push({
      url: safeUrl,
      title: typeof src.title === "string" && src.title.trim() ? src.title.trim() : safeUrl,
      publisher: typeof src.publisher === "string" && src.publisher.trim() ? src.publisher.trim() : undefined,
    });
  }
  return out;
}

export interface CreativePlanReviewPanelProps {
  video: VideoSummary;
  canProduce: boolean;
  onReviewed?: () => void;
}

export function CreativePlanReviewPanel({
  video,
  canProduce,
  onReviewed,
}: CreativePlanReviewPanelProps) {
  const qc = useQueryClient();
  const plan = video.creative_plan;
  const spec = video.spec;
  const scenes = spec?.scenes ?? [];
  const isPlanReview = video.status === "awaiting_plan_review" && Boolean(plan);
  const maxIterations = video.config?.generation.max_iterations ?? 1;
  const mayRegenerate = Boolean(plan && plan.number < maxIterations);

  const selectedRefIds = video.config?.reference_asset_ids ?? [];
  const mediaQuery = useQuery({
    queryKey: queryKeys.projectMedia(video.project_id ?? ""),
    queryFn: () =>
      request<{ assets: ReferenceAsset[] }>(`/projects/${encodeURIComponent(video.project_id ?? "")}/media`),
    enabled: isPlanReview && Boolean(video.project_id && selectedRefIds.length > 0),
  });
  const eligibleAssets = useMemo(
    () => (mediaQuery.data?.assets ?? []).filter((asset) => selectedRefIds.includes(asset.id)),
    [mediaQuery.data?.assets, selectedRefIds]
  );

  const initialAssignments = useMemo(() => {
    const map: Record<string, string[]> = {};
    for (const item of plan?.reference_assignments ?? []) {
      map[item.scene_id] = [...item.asset_ids];
    }
    return map;
  }, [plan?.id, plan?.reference_assignments]);

  const [feedback, setFeedback] = useState("");
  const [assignments, setAssignments] = useState<Record<string, string[]>>(initialAssignments);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [successNotice, setSuccessNotice] = useState<string | null>(null);

  const reviewMutation = useMutation({
    mutationFn: (body: {
      plan_id: string;
      plan_sha256: string;
      decision: "approve" | "regenerate";
      feedback: string;
      reference_assignments?: { scene_id: string; asset_ids: string[] }[];
    }) =>
      request(`/videos/${encodeURIComponent(video.id)}/creative-plan/review`, {
        method: "POST",
        body,
      }),
    onSuccess: async (_data, vars) => {
      setValidationError(null);
      setSuccessNotice(
        vars.decision === "approve"
          ? "Script approved. Visual creation is starting."
          : "Script edit request sent. Rewriting the plan now."
      );
      await Promise.all([
        qc.invalidateQueries({ queryKey: queryKeys.video(video.id) }),
        qc.invalidateQueries({ queryKey: queryKeys.videoProgress(video.id) }),
        qc.invalidateQueries({ queryKey: queryKeys.reviewQueue() }),
        qc.invalidateQueries({ queryKey: queryKeys.home() }),
        qc.invalidateQueries({ queryKey: ["studio"] }),
      ]);
      onReviewed?.();
    },
  });

  const researchSources = useMemo(() => extractResearchSources(video.research), [video.research]);
  const sourceClaims = spec?.source_claims ?? [];

  const toggleAssetForScene = (sceneId: string, assetId: string) => {
    setAssignments((prev) => {
      const current = prev[sceneId] ?? [];
      const exists = current.includes(assetId);
      const nextList = exists ? current.filter((id) => id !== assetId) : [...current, assetId];
      return { ...prev, [sceneId]: nextList };
    });
  };

  const hasAssignmentChanges = useMemo(() => {
    return scenes.some((scene) => {
      const curr = [...(assignments[scene.id] ?? [])].sort().join(",");
      const orig = [...(initialAssignments[scene.id] ?? [])].sort().join(",");
      return curr !== orig;
    });
  }, [scenes, assignments, initialAssignments]);

  const handleDecision = (decision: "approve" | "regenerate") => {
    if (!plan || !canProduce || reviewMutation.isPending) return;
    setValidationError(null);
    setSuccessNotice(null);

    if (decision === "regenerate") {
      if (!mayRegenerate) {
        setValidationError(`Maximum script revision limit (${maxIterations}) reached for this video.`);
        return;
      }
      if (!feedback.trim() && !hasAssignmentChanges) {
        setValidationError("Describe what to change in the script or scenes before requesting edits.");
        return;
      }
    }

    const formattedAssignments = scenes
      .map((scene) => ({
        scene_id: scene.id,
        asset_ids: assignments[scene.id] ?? [],
      }))
      .filter((entry) => entry.asset_ids.length > 0);

    reviewMutation.mutate({
      plan_id: plan.id,
      plan_sha256: plan.sha256,
      decision,
      feedback: decision === "regenerate" ? feedback.trim() : "",
      ...(decision === "regenerate" && eligibleAssets.length > 0
        ? { reference_assignments: formattedAssignments }
        : {}),
    });
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const submitter = (event.nativeEvent as SubmitEvent).submitter;
    const action = submitter instanceof HTMLButtonElement ? submitter.value : "approve";
    if (action === "approve" || action === "regenerate") {
      handleDecision(action);
    }
  };

  return (
    <Surface padded="lg" className="space-y-5 border-[var(--color-border)]">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--color-border)] pb-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <FileText className="h-5 w-5 text-[var(--color-primary)]" aria-hidden="true" />
            <h2 className="text-[20px] font-semibold text-[var(--color-text)]">
              {plan ? "Script & creative plan review" : "Script & scene breakdown"}
            </h2>
            {plan ? (
              <Badge intent="brand">
                Plan v{plan.number} · {plan.sha256.slice(0, 12)}
              </Badge>
            ) : null}
          </div>
          <p className="text-[14px] text-[var(--color-text-muted)]">
            {isPlanReview
              ? "Check the research sources, narration, and scene directions before visual code generation begins."
              : "Review the screenplay, narration lines, and source citations generated for this video."}
          </p>
        </div>
        {spec?.title ? (
          <div className="text-right">
            <span className="block text-[12px] font-medium text-[var(--color-text-muted)]">
              Working script title
            </span>
            <span className="text-[14px] font-semibold text-[var(--color-text)]">{spec.title}</span>
          </div>
        ) : null}
      </div>

      {plan?.script_review && (
        <section aria-label="Independent script review" className="space-y-2.5">
          <h3 className="text-[15px] font-semibold">Independent script review</h3>
          {!plan.script_review.script_notes.length && <p>The critic raised no concerns.</p>}
          {plan.script_review.script_notes.map((note, index) => (
            <div key={index} className="space-y-1 rounded-lg border border-[var(--color-border)] p-3 text-sm">
              <strong>{note.scene_id} / {note.criterion}</strong>
              <p>{note.problem}</p>
              <p className="text-[var(--color-text-muted)]">Suggested change / {note.repair}</p>
            </div>
          ))}
        </section>
      )}

      {/* Research sources & claims */}
      {(researchSources.length > 0 || sourceClaims.length > 0) ? (
        <section aria-label="Research sources" className="space-y-2.5">
          <h3 className="text-[15px] font-semibold text-[var(--color-text)]">
            Research sources &amp; fact citations
          </h3>
          {researchSources.length > 0 ? (
            <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {researchSources.map((src) => (
                <li
                  key={src.url}
                  className="flex items-start justify-between gap-2 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3 text-[13px]"
                >
                  <div className="min-w-0">
                    <a
                      href={src.url}
                      target="_blank"
                      rel="noreferrer"
                      className="font-medium text-[var(--color-primary-ink)] hover:underline break-words"
                    >
                      {src.title}
                    </a>
                    {src.publisher ? (
                      <p className="mt-0.5 text-[12px] text-[var(--color-text-muted)]">{src.publisher}</p>
                    ) : null}
                  </div>
                  <ExternalLink className="h-3.5 w-3.5 shrink-0 text-[var(--color-text-muted)] mt-0.5" aria-hidden="true" />
                </li>
              ))}
            </ul>
          ) : null}
          {sourceClaims.length > 0 ? (
            <div className="space-y-2">
              {sourceClaims.map((claim) => (
                <div
                  key={claim.id}
                  className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface)] p-3 text-[13px]"
                >
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <p className="font-medium text-[var(--color-text)]">{claim.claim}</p>
                    <Badge intent="neutral">
                      Confidence {Math.round(claim.confidence * 100)}%
                    </Badge>
                  </div>
                  {claim.source_urls.length > 0 ? (
                    <div className="mt-1.5 flex flex-wrap gap-3">
                      {claim.source_urls.map((rawUrl) => {
                        const safe = safeExternal(rawUrl);
                        if (!safe) return null;
                        return (
                          <a
                            key={rawUrl}
                            href={safe}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-[12px] text-[var(--color-primary-ink)] hover:underline break-all"
                          >
                            <span>{safe}</span>
                            <ExternalLink className="h-3 w-3 shrink-0" aria-hidden="true" />
                          </a>
                        );
                      })}
                    </div>
                  ) : null}
                </div>
              ))}
            </div>
          ) : null}
        </section>
      ) : null}

      {/* Opening hook & story beats */}
      {spec?.hook || (spec?.story_beats && spec.story_beats.length > 0) ? (
        <section aria-label="Story overview" className="rounded-[10px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-4 space-y-2">
          {spec.hook ? (
            <div>
              <span className="text-[12px] font-medium text-[var(--color-text-muted)]">
                Opening hook
              </span>
              <p className="mt-0.5 text-[15px] font-medium text-[var(--color-text)]">{spec.hook}</p>
            </div>
          ) : null}
          {spec.story_beats && spec.story_beats.length > 0 ? (
            <div>
              <span className="text-[12px] font-medium text-[var(--color-text-muted)]">
                Story beats
              </span>
              <ol className="mt-1 list-decimal space-y-1 pl-5 text-[13px] text-[var(--color-text)]">
                {spec.story_beats.map((beat, idx) => (
                  <li key={idx}>{beat}</li>
                ))}
              </ol>
            </div>
          ) : null}
        </section>
      ) : null}

      {/* Screenplay & scene cards */}
      {scenes.length > 0 ? (
        <section aria-label="Screenplay and scenes" className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-[15px] font-semibold text-[var(--color-text)]">
              Screenplay &amp; scenes ({scenes.length})
            </h3>
          </div>
          <ol className="space-y-3">
            {scenes.map((scene, index) => (
              <li
                key={scene.id}
                className="rounded-[10px] border border-[var(--color-border)] bg-[var(--color-surface)] p-4 space-y-2.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge intent="neutral" className="tabular-nums">
                      Scene {index + 1} ({formatTimestamp(scene.start_seconds)} to {formatTimestamp(scene.end_seconds)})
                    </Badge>
                    <h4 className="text-[15px] font-semibold text-[var(--color-text)]">{scene.purpose}</h4>
                  </div>
                </div>

                {scene.narration ? (
                  <div className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3">
                    <span className="block text-[12px] font-medium text-[var(--color-text-muted)]">
                      Narration
                    </span>
                    <p className="mt-1 text-[14px] leading-relaxed text-[var(--color-text)]">{scene.narration}</p>
                  </div>
                ) : null}

                {scene.visual_direction ? (
                  <div>
                    <span className="block text-[12px] font-medium text-[var(--color-text-muted)]">
                      Visual notes
                    </span>
                    <p className="mt-0.5 text-[13px] leading-relaxed text-[var(--color-text-muted)]">
                      {scene.visual_direction}
                    </p>
                  </div>
                ) : null}

                {scene.caption_text || scene.camera || scene.animation || scene.transition || scene.music_cue || scene.sfx?.length ? (
                  <dl className="grid grid-cols-1 gap-2 border-t border-[var(--color-border)] pt-2.5 text-[12px] sm:grid-cols-2 lg:grid-cols-3">
                    {scene.caption_text ? (
                      <div>
                        <dt className="text-[var(--color-text-muted)]">Caption cue</dt>
                        <dd className="font-medium text-[var(--color-text)]">{scene.caption_text}</dd>
                      </div>
                    ) : null}
                    {scene.camera ? (
                      <div>
                        <dt className="text-[var(--color-text-muted)]">Camera</dt>
                        <dd className="font-medium text-[var(--color-text)]">{scene.camera}</dd>
                      </div>
                    ) : null}
                    {scene.animation ? (
                      <div>
                        <dt className="text-[var(--color-text-muted)]">Motion</dt>
                        <dd className="font-medium text-[var(--color-text)]">{scene.animation}</dd>
                      </div>
                    ) : null}
                    {scene.transition ? (
                      <div>
                        <dt className="text-[var(--color-text-muted)]">Transition</dt>
                        <dd className="font-medium text-[var(--color-text)]">{scene.transition}</dd>
                      </div>
                    ) : null}
                    {scene.music_cue ? (
                      <div>
                        <dt className="text-[var(--color-text-muted)]">Music cue</dt>
                        <dd className="font-medium text-[var(--color-text)]">{scene.music_cue}</dd>
                      </div>
                    ) : null}
                    {scene.sfx && scene.sfx.length > 0 ? (
                      <div>
                        <dt className="text-[var(--color-text-muted)]">Sound effects</dt>
                        <dd className="font-medium text-[var(--color-text)]">{scene.sfx.join(", ")}</dd>
                      </div>
                    ) : null}
                  </dl>
                ) : null}
              </li>
            ))}
          </ol>
        </section>
      ) : (
        <p className="text-[14px] text-[var(--color-text-muted)]">
          Scene details will appear here once the script finishes drafting.
        </p>
      )}

      {video.brief ? (
        <details className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3">
          <summary className="cursor-pointer text-[13px] font-semibold text-[var(--color-primary-ink)]">
            Saved director brief
          </summary>
          <pre className="mt-2 max-h-72 overflow-auto whitespace-pre-wrap text-[12px] leading-relaxed text-[var(--color-text)]">
            {video.brief}
          </pre>
        </details>
      ) : null}

      {/* Plan approval & edit request form */}
      {isPlanReview && plan ? (
        <form onSubmit={handleSubmit} className="space-y-4 border-t border-[var(--color-border)] pt-4">
          {!canProduce ? (
            <div className="rounded-[8px] border border-[var(--color-border-warning)] bg-[var(--color-warning-soft)] p-3 text-[13px] text-[var(--color-warning-ink)]">
              Your current workspace role is read-only for creative plan decisions. A Creator or Admin must approve or request edits.
            </div>
          ) : null}

          {mayRegenerate ? (
            <FormField
              label="Requested script edits"
              optional
              helper="Required if requesting edits. Your note is preserved if the server request fails."
              error={validationError}
            >
              {({ id, describedBy, hasError }) => (
                <Textarea
                  id={id}
                  name="feedback"
                  aria-describedby={describedBy}
                  hasError={hasError}
                  rows={3}
                  maxLength={2000}
                  disabled={!canProduce || reviewMutation.isPending}
                  value={feedback}
                  onChange={(e) => {
                    setFeedback(e.target.value);
                    if (validationError) setValidationError(null);
                  }}
                  placeholder="Example: Make the opening hook punchier, tighten scene 2 narration, and cite the NASA study directly."
                />
              )}
            </FormField>
          ) : (
            <p className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-3 py-2 text-[13px] text-[var(--color-text-muted)]">
              Maximum plan iterations ({maxIterations}) reached. You can approve this script to begin visuals or stop the production.
            </p>
          )}

          {mayRegenerate && eligibleAssets.length > 0 ? (
            <details className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-3">
              <summary className="inline-flex cursor-pointer items-center gap-2 text-[13px] font-semibold text-[var(--color-primary-ink)]">
                <Layers className="h-4 w-4" aria-hidden="true" />
                <span>Assign references to scenes</span>
              </summary>
              <p className="mt-1.5 text-[12px] text-[var(--color-text-muted)]">
                Choose which uploaded reference assets guide each scene, then request script edits to apply them.
              </p>
              <div className="mt-3 space-y-3">
                {scenes.map((scene) => (
                  <fieldset
                    key={scene.id}
                    className="rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface)] p-3"
                  >
                    <legend className="px-1 text-[13px] font-semibold text-[var(--color-text)]">
                      {scene.purpose}
                    </legend>
                    <div className="mt-1 flex flex-wrap gap-3">
                      {eligibleAssets.map((asset) => {
                        const checked = (assignments[scene.id] ?? []).includes(asset.id);
                        return (
                          <label
                            key={asset.id}
                            className="inline-flex items-center gap-2 text-[13px] text-[var(--color-text)] cursor-pointer"
                          >
                            <input
                              type="checkbox"
                              checked={checked}
                              disabled={!canProduce || reviewMutation.isPending}
                              onChange={() => toggleAssetForScene(scene.id, asset.id)}
                              className="h-4 w-4 accent-[var(--color-primary)]"
                            />
                            <span>{asset.label}</span>
                          </label>
                        );
                      })}
                    </div>
                  </fieldset>
                ))}
              </div>
            </details>
          ) : null}

          {mediaQuery.error ? <ErrorState error={mediaQuery.error} /> : null}
          {reviewMutation.error ? <ErrorState error={reviewMutation.error} /> : null}
          {successNotice ? (
            <div
              role="status"
              className="rounded-[8px] border border-[var(--color-border-success)] bg-[var(--color-success-soft)] px-3 py-2 text-[13px] font-medium text-[var(--color-success-ink)]"
            >
              {successNotice}
            </div>
          ) : null}

          <div className="flex flex-wrap items-center gap-2.5">
            <Button
              type="submit"
              name="decision"
              value="approve"
              variant="primary"
              disabled={!canProduce || reviewMutation.isPending}
              pending={reviewMutation.isPending && reviewMutation.variables?.decision === "approve"}
              pendingText="Approving script..."
            >
              <Check className="h-4 w-4" aria-hidden="true" />
              <span>Approve script</span>
            </Button>
            {mayRegenerate ? (
              <Button
                type="submit"
                name="decision"
                value="regenerate"
                variant="outline"
                disabled={!canProduce || reviewMutation.isPending}
                pending={reviewMutation.isPending && reviewMutation.variables?.decision === "regenerate"}
                pendingText="Requesting edits..."
              >
                <RotateCcw className="h-4 w-4" aria-hidden="true" />
                <span>Request script edits</span>
              </Button>
            ) : null}
          </div>
        </form>
      ) : null}
    </Surface>
  );
}
