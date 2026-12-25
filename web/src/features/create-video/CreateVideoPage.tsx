import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import { PaidIntelligenceDialog } from "../intelligence/PaidIntelligenceDialog";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Calculator,
  CheckCircle2,
  Coins,
  Eye,
  Film,
  Lightbulb,
  Palette,
  Settings2,
  ShieldCheck,
  Sparkles,
  Wand2,
} from "lucide-react";
import { ApiError, cancelIdeaDiscovery, discoverIdeas, type DiscoveryCandidate, type Preset } from "../../lib/api-client";
import { PRODUCT_INITIALS } from "../../branding";
import { presentStyleLabel, presentVideoStatus, STYLE_LABELS } from "../../lib/status-presentation";
import { formatDateTime, formatElapsed, formatUsd } from "../../lib/time";
import { Badge } from "../../design-system/components/Badge";
import { Button } from "../../design-system/components/Button";
import { Dialog, DialogContent, DialogFooter } from "../../design-system/components/Dialog";
import { Input, SelectNative, Textarea } from "../../design-system/components/Input";
import { Surface } from "../../design-system/components/Surface";
import { Switch } from "../../design-system/components/Switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../../design-system/components/Tabs";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { FormField } from "../../design-system/patterns/FormField";
import { PageHeader } from "../../design-system/patterns/PageHeader";
import { Stepper, type StepItem } from "../../design-system/patterns/Stepper";
import { CreateVideoProvider, useCreateVideo } from "./CreateVideoContext";
import { DraftReferencesPanel } from "./DraftReferencesPanel";
import {
  ASPECT_RATIO_OPTIONS,
  GENRE_OPTIONS,
  LANGUAGE_OPTIONS,
  PRESET_SPECS,
  PRODUCTION_PROVIDER_CHOICES,
  RESEARCH_PROVIDER_CHOICES,
  SPECIALIST_ROLES,
  STYLE_IDS,
  getProviderModels,
  getSupportedEfforts,
  type CreateStepIndex,
  type UiAspectRatio,
} from "./types";
import { StylePreviews } from "../../style-previews";
import { VoiceBrowserPanel } from "../../voice-browser";
import { LocalRehearsal } from "./LocalRehearsal";

const STEPS: StepItem[] = [
  { id: "idea", label: "Idea", hint: "Topic or discovery" },
  { id: "look", label: "Look & sound", hint: "Style, refs & voice" },
  { id: "options", label: "Production options", hint: "Models & safeguards" },
  { id: "review", label: "Review & create", hint: "Quote & submit" },
];

function CreateVideoWizard() {
  const {
    identity,
    isAdmin,
    state,
    updateState,
    setStep,
    goToNextStep,
    goToPrevStep,
    applyPreset,
    applySavedProductionPreset,
    resetFormDraft,
    stepValidationError,
    providers,
    readiness,
    skills,
    productionPresets,
    projects,
    draftSession,
    effectivePreview,
    preflightData,
    preflightStale,
    preflightPending,
    preflightError,
    runPreflight,
    quoteRecord,
    quoteStale,
    quotePending,
    authorizePending,
    quoteError,
    generateQuote,
    authorizeQuote,
    submitPending,
    submitError,
    submitVideo,
  } = useCreateVideo();

  const recordingShort = state.productionProfile?.kind === "short" && Boolean(state.productionProfile.cleared_asset_hashes?.length);
  const managedGraph = recordingShort || state.productionProfile?.kind === "long";
  const [styleGalleryOpen, setStyleGalleryOpen] = useState(false);
  const [discoveredTopics, setDiscoveredTopics] = useState<DiscoveryCandidate[]>([]);
  const [discoveryId, setDiscoveryId] = useState<string | null>(null);
  const [pendingDiscoveryId, setPendingDiscoveryId] = useState<string | null>(null);
  const [developCandidate, setDevelopCandidate] = useState<{ id: string; candidate: DiscoveryCandidate } | null>(null);
  const [discoverSourceNote, setDiscoverSourceNote] = useState<string | null>(null);
  const [customTab, setCustomTab] = useState("models");

  const discoverMutation = useMutation({
    mutationFn: () => discoverIdeas(
      { region: state.region || undefined, audience: state.audience || undefined }, setPendingDiscoveryId, pendingDiscoveryId,
    ),
    onMutate: () => {
      setDiscoveredTopics([]);
      setDiscoveryId(null);
      setDiscoverSourceNote(null);
      cancelDiscovery.reset();
    },
    onSuccess: (result) => {
      setDiscoveredTopics(result.candidates);
      setDiscoveryId(result.id);
      setDiscoverSourceNote(result.candidates.length
        ? `Fetched ${formatDateTime(result.generated_at)} from live sources.`
        : "No source-backed ideas matched this search.");
    },
  });
  const cancelDiscovery = useMutation({
    mutationFn: cancelIdeaDiscovery,
  });

  const s1ProviderObj = providers.find((p) => p.provider_id === effectivePreview.stage1Provider);
  const s2ProviderObj = providers.find((p) => p.provider_id === effectivePreview.stage2Provider);
  const s1Models = getProviderModels(s1ProviderObj);
  const s2Models = getProviderModels(s2ProviderObj);
  const s1Efforts = getSupportedEfforts(s1ProviderObj, state.stage1Model || effectivePreview.stage1Model);
  const s2Efforts = getSupportedEfforts(s2ProviderObj, state.stage2Model || effectivePreview.stage2Model);

  const attachedRefsCount =
    state.referenceAssetIds.length || (draftSession?.assets?.length ?? 0);
  const critiqueQuote = quoteRecord?.quote.assumptions?.line_items?.find(item => item.category === "creative_critique");

  return (
    <div className="space-y-6">
      <PageHeader
        title="Create video"
        subtitle="Brief, look, engine, then launch."
        actions={
          <Button variant="ghost" size="sm" onClick={resetFormDraft}>
            Reset draft
          </Button>
        }
      />

      {readiness && !readiness.can_create_videos && !identity?.no_spend && !readiness.no_spend ? (
        <Surface
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 border-[var(--color-border-warning)] bg-[var(--color-warning-soft)]"
        >
          <div className="flex items-start gap-2.5">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[var(--color-warning)]" aria-hidden="true" />
            <div>
              <p className="text-[14px] font-semibold text-[var(--color-warning-ink)]">
                {readiness.status_label}
              </p>
              <p className="text-[13px] text-[var(--color-text)]">{readiness.summary}</p>
            </div>
          </div>
          <Link to="/connections/ai">
            <Button variant="outline" size="sm">
              Open Connections
            </Button>
          </Link>
        </Surface>
      ) : null}

      <Stepper
        steps={STEPS}
        currentStep={state.currentStep}
        completedUpTo={state.completedUpTo}
        onSelectStep={(idx) => setStep(idx as CreateStepIndex)}
      />

      {stepValidationError ? (
        <div
          role="alert"
          className="rounded-[8px] border border-[var(--color-border-danger)] bg-[var(--color-danger-soft)] px-4 py-3 text-[14px] font-medium text-[var(--color-danger-ink)]"
        >
          {stepValidationError}
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Left 2/3 Guided Step Body */}
        <div className="space-y-6 lg:col-span-2">
          {/* STEP 1 — IDEA */}
          {state.currentStep === 0 ? (
            <Surface padded="lg" className="space-y-6">
              <div>
                <h2 className="text-[18px] font-semibold text-[var(--color-text)]">1. Start with your idea</h2>
                <p className="mt-1 text-[14px] text-[var(--color-text-muted)]">
                  {identity?.no_spend ? "Draft an idea and try local voice rehearsal."
                    : "Write your topic, or pull source-backed ideas."}
                </p>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2" role="radiogroup" aria-label="Idea entry mode">
                <button
                  type="button"
                  role="radio"
                  aria-checked={state.ideaMode === "manual"}
                  onClick={() => updateState({ ideaMode: "manual" })}
                  className={
                    state.ideaMode === "manual"
                      ? "rounded-[10px] border-2 border-[var(--color-primary)] bg-[var(--color-primary-soft)] p-4 text-left cursor-pointer"
                      : "rounded-[10px] border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-left hover:border-[var(--color-border-strong)] cursor-pointer"
                  }
                >
                  <div className="flex items-center gap-2 font-semibold text-[var(--color-text)]">
                    <Lightbulb className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
                    <span>I have an idea</span>
                  </div>
                  <p className="mt-1 text-[13px] text-[var(--color-text-muted)]">
                    Write a topic or brief.
                  </p>
                </button>

                <button
                  type="button"
                  role="radio"
                  aria-checked={state.ideaMode === "discover"}
                  onClick={() => updateState({ ideaMode: "discover" })}
                  className={
                    state.ideaMode === "discover"
                      ? "rounded-[10px] border-2 border-[var(--color-primary)] bg-[var(--color-primary-soft)] p-4 text-left cursor-pointer"
                      : "rounded-[10px] border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-left hover:border-[var(--color-border-strong)] cursor-pointer"
                  }
                >
                  <div className="flex items-center gap-2 font-semibold text-[var(--color-text)]">
                    <Sparkles className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
                    <span>Find an idea for me</span>
                  </div>
                  <p className="mt-1 text-[13px] text-[var(--color-text-muted)]">
                    Pull verified topics.
                  </p>
                </button>
              </div>

              {state.ideaMode === "discover" ? (
                <Surface muted padded="md" className="space-y-4">
                  <div className="flex flex-wrap items-end justify-between gap-3">
                    <Button
                      variant="primary"
                      disabled={identity?.no_spend}
                      onClick={() => discoverMutation.mutate()}
                      pending={discoverMutation.isPending}
                      pendingText="Searching real sources..."
                    >
                      <Sparkles className="h-4 w-4" aria-hidden="true" />
                      <span>{pendingDiscoveryId ? "Check discovery results" : "Find verified topics"}</span>
                    </Button>
                    {pendingDiscoveryId ? (
                      <Button variant="outline" pending={cancelDiscovery.isPending}
                        onClick={() => cancelDiscovery.mutate(pendingDiscoveryId)}>Cancel discovery</Button>
                    ) : null}
                  </div>

                  {cancelDiscovery.error && pendingDiscoveryId ? <ErrorState error={cancelDiscovery.error} /> : null}
                  {discoverMutation.error instanceof ApiError && discoverMutation.error.code === "DISCOVERY_CANCELLED"
                    ? <p role="status">Discovery cancelled.</p>
                    : discoverMutation.error ? <ErrorState error={discoverMutation.error} /> : null}
                  {discoverSourceNote ? (
                    <p className="text-[12px] text-[var(--color-text-muted)]">{discoverSourceNote}</p>
                  ) : null}

                  {discoveredTopics.length > 0 ? (
                    <div className="space-y-2">
                      {discoveredTopics.map((item, idx) => (
                        <div
                          key={idx}
                          className="flex flex-wrap items-center justify-between gap-3 rounded-[8px] border border-[var(--color-border)] bg-white p-3"
                        >
                          <div className="min-w-0 flex-1">
                            <p className="text-[14px] font-semibold text-[var(--color-text)]">
                              {item.topic}
                            </p>
                            {item.selection_reason ? (
                              <p className="mt-0.5 text-[12px] text-[var(--color-text-muted)]">
                                {item.selection_reason}
                              </p>
                            ) : null}
                            {item.sources?.length ? (
                              <ul className="mt-1 flex flex-wrap gap-x-3 text-xs">
                                {item.sources.filter((source) => /^https?:\/\//i.test(source.url ?? "")).map((source) => (
                                  <li key={source.url}>
                                    <a href={source.url} target="_blank" rel="noopener noreferrer" className="underline">
                                      {source.publisher || source.title || "Source"}
                                    </a>
                                  </li>
                                ))}
                              </ul>
                            ) : null}
                          </div>
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() =>
                              updateState({
                                topic: item.topic,
                                discoverySelection: discoveryId
                                  ? { operationId: discoveryId, candidateId: item.candidate_id, topic: item.topic }
                                  : undefined,
                              })
                            }
                          >
                            Use this idea
                          </Button>
                          {discoveryId ? (
                            <Button variant="outline" size="sm" onClick={() => setDevelopCandidate({ id: discoveryId, candidate: item })}>
                              Develop angle
                            </Button>
                          ) : null}
                        </div>
                      ))}
                    </div>
                  ) : null}
                </Surface>
              ) : null}

              {developCandidate ? (
                <PaidIntelligenceDialog name={developCandidate.candidate.topic}
                  subject={{ kind: "idea", operationId: developCandidate.id, candidateId: developCandidate.candidate.candidate_id,
                    genre: state.genre || "educational", language: state.language || "en",
                    audience: state.audience || "General audience" }}
                  workspaceId={developCandidate.id} onClose={() => setDevelopCandidate(null)}
                  onUseIdea={(brief) => {
                    updateState({ topic: developCandidate.candidate.topic, brief,
                      discoverySelection: { operationId: developCandidate.id, candidateId: developCandidate.candidate.candidate_id,
                        topic: developCandidate.candidate.topic } });
                    setDevelopCandidate(null);
                  }} />
              ) : null}
              <FormField label="Video genre" helper="Sets creative direction.">
                {({ id }) => (
                  <SelectNative
                    id={id}
                    value={state.genre}
                    onChange={(e) => updateState({ genre: e.target.value })}
                  >
                    <option value="">Choose a genre…</option>
                    {GENRE_OPTIONS.map((g) => (
                      <option key={g.value} value={g.value}>
                        {g.label}
                      </option>
                    ))}
                  </SelectNative>
                )}
              </FormField>

              <FormField
                label="Topic or video idea"
                optional={Boolean(state.genre || state.brief)}
                helper="What question to answer or story to tell."
              >
                {({ id, describedBy }) => (
                  <Textarea
                    id={id}
                    aria-describedby={describedBy}
                    rows={3}
                    value={state.topic}
                    onChange={(e) => updateState({ topic: e.target.value })}
                    placeholder="Example: Why lithium-iron-phosphate batteries last longer than nickel chemistries"
                  />
                )}
              </FormField>

              {identity?.no_spend && <LocalRehearsal topic={state.topic} target={state.targetDurationSeconds} aspect={state.aspectRatio} />}
              <FormField
                label="Display title"
                optional
                helper="Optional short name for Studio."
              >
                {({ id, describedBy }) => (
                  <Input
                    id={id}
                    aria-describedby={describedBy}
                    value={state.title}
                    maxLength={200}
                    onChange={(e) => updateState({ title: e.target.value })}
                    placeholder="LFP Batteries Explained in 60s"
                  />
                )}
              </FormField>

              <FormField
                label="Creative brief & screenplay notes"
                optional
                helper="Beats, tone, or call to action."
              >
                {({ id, describedBy }) => (
                  <Textarea
                    id={id}
                    aria-describedby={describedBy}
                    rows={3}
                    value={state.brief}
                    onChange={(e) => updateState({ brief: e.target.value })}
                    placeholder="Open with a sharp 3-second contrast visual, then use animated cross-sections."
                  />
                )}
              </FormField>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <FormField label="Project folder" optional helper="Group related videos and shared project defaults.">
                  {({ id, describedBy }) => (
                    <SelectNative
                      id={id}
                      aria-describedby={describedBy}
                      value={state.projectId}
                      onChange={(e) => updateState({ projectId: e.target.value })}
                    >
                      <option value="">Create or assign automatically</option>
                      {projects.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name}
                        </option>
                      ))}
                    </SelectNative>
                  )}
                </FormField>

                <FormField label="Target audience" optional>
                  {({ id }) => (
                    <Input
                      id={id}
                      value={state.audience}
                      onChange={(e) => updateState({ audience: e.target.value })}
                      placeholder="Curious non-technical viewers"
                    />
                  )}
                </FormField>

                <FormField label="Language">
                  {({ id }) => (
                    <SelectNative
                      id={id}
                      value={state.language}
                      onChange={(e) => updateState({ language: e.target.value })}
                    >
                      {LANGUAGE_OPTIONS.map((l) => (
                        <option key={l.value} value={l.value}>
                          {l.label}
                        </option>
                      ))}
                    </SelectNative>
                  )}
                </FormField>

                <FormField label="Goal & context" optional>
                  {({ id }) => (
                    <Input
                      id={id}
                      value={state.goalNotes}
                      onChange={(e) => updateState({ goalNotes: e.target.value })}
                      placeholder="Educational explainer for channel launch"
                    />
                  )}
                </FormField>
              </div>
            </Surface>
          ) : null}

          {/* STEP 2 — LOOK & SOUND */}
          {state.currentStep === 1 ? (
            <div className="space-y-6">
              <Surface padded="lg" className="space-y-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-[18px] font-semibold text-[var(--color-text)]">
                      2. Visual style, format & length
                    </h2>
                    <p className="mt-1 text-[14px] text-[var(--color-text-muted)]">
                      Pick the look, frame, and runtime.
                    </p>
                  </div>
                  <Button variant="outline" size="sm" onClick={() => setStyleGalleryOpen(true)}>
                    <Eye className="h-4 w-4" aria-hidden="true" />
                    <span>Preview visual styles</span>
                  </Button>
                </div>

                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3" role="radiogroup" aria-label="Visual style">
                  {STYLE_IDS.map((styleKey) => {
                    const info = STYLE_LABELS[styleKey];
                    const selected = state.styleId === styleKey;
                    return (
                      <button
                        key={styleKey}
                        type="button"
                        role="radio"
                        aria-checked={selected}
                        onClick={() => updateState({ styleId: styleKey })}
                        className={
                          selected
                            ? "flex flex-col justify-between rounded-[10px] border-2 border-[var(--color-primary)] bg-[var(--color-primary-soft)] p-3.5 text-left cursor-pointer"
                            : "flex flex-col justify-between rounded-[10px] border border-[var(--color-border)] bg-[var(--color-surface)] p-3.5 text-left hover:border-[var(--color-border-strong)] cursor-pointer"
                        }
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-[14px] font-semibold text-[var(--color-text)]">
                            {info?.label ?? presentStyleLabel(styleKey)}
                          </span>
                          <Palette className="h-4 w-4 shrink-0 text-[var(--color-primary)]" aria-hidden="true" />
                        </div>
                        <p className="mt-1.5 text-[12px] leading-snug text-[var(--color-text-muted)]">
                          {info?.summary}
                        </p>
                      </button>
                    );
                  })}
                </div>

                <div className="grid grid-cols-1 gap-4 pt-2 sm:grid-cols-2">
                  <FormField label="Aspect ratio & framing">
                    {({ id }) => (
                      <SelectNative
                        id={id}
                        value={state.aspectRatio}
                        onChange={(e) => updateState({ aspectRatio: e.target.value as UiAspectRatio })}
                      >
                        {ASPECT_RATIO_OPTIONS.map((ar) => (
                          <option key={ar.value} value={ar.value}>
                            {ar.label} ({ar.summary})
                          </option>
                        ))}
                      </SelectNative>
                    )}
                  </FormField>

                  <FormField
                    label="Target duration (seconds)"
                    helper="General studio supports 3–180s. Campaign profiles enforce server-returned bounds (30–60s short/cut, 300–420s long)."
                  >
                    {({ id, describedBy }) => (
                      <Input
                        id={id}
                        aria-describedby={describedBy}
                        type="number"
                        min={3}
                        max={state.productionProfile?.kind === "long" ? 420 : state.productionProfile ? 60 : 180}
                        value={state.targetDurationSeconds}
                        onChange={(e) =>
                          updateState({ targetDurationSeconds: Number(e.target.value) })
                        }
                      />
                    )}
                  </FormField>
                </div>

                <div className="flex flex-wrap gap-6 border-t border-[var(--color-border)] pt-4">
                  <label className="inline-flex cursor-pointer items-center gap-2 text-[14px] font-medium">
                    <Switch checked={state.narration} onCheckedChange={(v) => updateState({ narration: v })} />
                    <span>Include voice narration</span>
                  </label>
                  <label className="inline-flex cursor-pointer items-center gap-2 text-[14px] font-medium">
                    <Switch checked={state.caption} onCheckedChange={(v) => updateState({ caption: v })} />
                    <span>Burn-in captions</span>
                  </label>
                </div>
              </Surface>

              {/* Inline Reference Upload (no separate Project creation detour needed!) */}
              <DraftReferencesPanel />

              {/* Voice Browser */}
              <Surface padded="lg" className="space-y-3">
                <div>
                  <h3 className="text-[16px] font-semibold text-[var(--color-text)]">Narration voice & multi-speaker cast</h3>
                  <p className="text-[13px] text-[var(--color-text-muted)]">
                    Audition voices from connected speech providers or stay on your workspace voice default.
                  </p>
                </div>
                <VoiceBrowserPanel
                  value={state.voiceConfig}
                  speakerCast={state.speakerCast}
                  language={state.language}
                  durationSeconds={state.targetDurationSeconds}
                  isAdmin={isAdmin}
                  onChange={(voiceConfig) => updateState({ voiceConfig })}
                  onSpeakerCastChange={(speakerCast) => updateState({ speakerCast })}
                />
              </Surface>
            </div>
          ) : null}

          {/* STEP 3 — PRODUCTION OPTIONS */}
          {state.currentStep === 2 ? (
            <Surface padded="lg" className="space-y-6">
              <div>
                <h2 className="text-[18px] font-semibold text-[var(--color-text)]">
                  3. Production engine & safeguards
                </h2>
                <p className="mt-1 text-[14px] text-[var(--color-text-muted)]">
                  Keep workspace defaults, or tune models and limits.
                </p>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2" role="radiogroup" aria-label="Production configuration mode">
                <button
                  type="button"
                  role="radio"
                  aria-checked={state.productionMode === "recommended"}
                  onClick={() => updateState({ productionMode: "recommended" })}
                  className={
                    state.productionMode === "recommended"
                      ? "rounded-[10px] border-2 border-[var(--color-primary)] bg-[var(--color-primary-soft)] p-4 text-left cursor-pointer"
                      : "rounded-[10px] border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-left hover:border-[var(--color-border-strong)] cursor-pointer"
                  }
                >
                  <div className="flex items-center gap-2 font-semibold text-[var(--color-text)]">
                    <CheckCircle2 className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
                    <span>Recommended defaults</span>
                  </div>
                  <p className="mt-1 text-[13px] text-[var(--color-text-muted)]">
                    Uses workspace default models and safe cost ceilings transparently.
                  </p>
                </button>

                <button
                  type="button"
                  role="radio"
                  aria-checked={state.productionMode === "customize"}
                  onClick={() => updateState({ productionMode: "customize" })}
                  className={
                    state.productionMode === "customize"
                      ? "rounded-[10px] border-2 border-[var(--color-primary)] bg-[var(--color-primary-soft)] p-4 text-left cursor-pointer"
                      : "rounded-[10px] border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-left hover:border-[var(--color-border-strong)] cursor-pointer"
                  }
                >
                  <div className="flex items-center gap-2 font-semibold text-[var(--color-text)]">
                    <Settings2 className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
                    <span>Customize everything</span>
                  </div>
                  <p className="mt-1 text-[13px] text-[var(--color-text-muted)]">
                    Override research/coding models, thinking depth, skills, and render specs.
                  </p>
                </button>
              </div>

              {/* Quality presets */}
              <div className="space-y-2">
                <p className="text-[14px] font-medium text-[var(--color-text)]">Speed & visual quality tier</p>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  {(["fast", "balanced", "studio"] as Preset[]).map((key) => {
                    const spec = PRESET_SPECS[key];
                    const active = state.preset === key;
                    return (
                      <button
                        key={key}
                        type="button"
                        onClick={() => applyPreset(key)}
                        className={
                          active
                            ? "rounded-[10px] border-2 border-[var(--color-primary)] bg-[var(--color-primary-soft)] p-3 text-left cursor-pointer"
                            : "rounded-[10px] border border-[var(--color-border)] bg-[var(--color-surface)] p-3 text-left hover:border-[var(--color-border-strong)] cursor-pointer"
                        }
                      >
                        <div className="flex items-center justify-between">
                          <span className="text-[14px] font-semibold">{spec.label}</span>
                          <span className="tabular-nums text-[12px] font-medium text-[var(--color-primary)]">
                            {formatUsd(spec.defaultMaxCost)} cap
                          </span>
                        </div>
                        <p className="mt-1 text-[12px] text-[var(--color-text-muted)]">{spec.summary}</p>
                      </button>
                    );
                  })}
                </div>
              </div>

              {productionPresets.length > 0 ? (
                <FormField label="Workspace saved presets" optional>
                  {({ id }) => (
                    <SelectNative
                      id={id}
                      defaultValue=""
                      onChange={(e) => {
                        const found = productionPresets.find((p) => p.id === e.target.value);
                        if (found) applySavedProductionPreset(found);
                      }}
                    >
                      <option value="">Apply a saved workspace preset...</option>
                      {productionPresets.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name}
                        </option>
                      ))}
                    </SelectNative>
                  )}
                </FormField>
              ) : null}

              {state.productionMode === "recommended" ? (
                <Surface muted padded="md" className="space-y-2">
                  <p className="text-[14px] font-semibold text-[var(--color-text)]">
                    Active engines & models (no hidden upgrades)
                  </p>
                  <div className="grid grid-cols-1 gap-2 text-[13px] sm:grid-cols-2">
                    <div>
                      <span className="text-[var(--color-text-muted)]">Research & script: </span>
                      <span className="font-medium text-[var(--color-text)]">
                        {effectivePreview.stage1Label} ({effectivePreview.stage1Model})
                      </span>
                    </div>
                    <div>
                      <span className="text-[var(--color-text-muted)]">Video creation: </span>
                      <span className="font-medium text-[var(--color-text)]">
                        {effectivePreview.stage2Label} ({effectivePreview.stage2Model})
                      </span>
                    </div>
                    <div>
                      <span className="text-[var(--color-text-muted)]">Orchestration: </span>
                      <span className="font-medium text-[var(--color-text)]">{effectivePreview.engineLabel}</span>
                    </div>
                    <div>
                      <span className="text-[var(--color-text-muted)]">Maximum authorized spend: </span>
                      <span className="font-medium text-[var(--color-text)]">{formatUsd(state.maxCost)} USD</span>
                    </div>
                  </div>
                </Surface>
              ) : (
                <Tabs value={customTab} onValueChange={setCustomTab}>
                  <TabsList aria-label="Custom production categories">
                    <TabsTrigger value="models">AI models</TabsTrigger>
                    <TabsTrigger value="workflow">Workflow & skills</TabsTrigger>
                    <TabsTrigger value="rendering">Rendering & costs</TabsTrigger>
                  </TabsList>

                  <TabsContent value="models" className="space-y-4">
                    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                      <FormField label="Research & script provider">
                        {({ id }) => (
                          <SelectNative
                            id={id}
                            value={state.stage1Provider}
                            onChange={(e) => updateState({ stage1Provider: e.target.value, stage1Model: "" })}
                          >
                            <option value="auto">Automatic choice (workspace default)</option>
                            {RESEARCH_PROVIDER_CHOICES.map((p) => (
                              <option key={p.id} value={p.id}>
                                {p.label}
                              </option>
                            ))}
                          </SelectNative>
                        )}
                      </FormField>

                      <FormField label="Research model">
                        {({ id }) => (
                          <>
                            <Input
                              id={id}
                              list="s1-models-list"
                              value={state.stage1Model}
                              onChange={(e) => updateState({ stage1Model: e.target.value })}
                              placeholder={effectivePreview.stage1Model}
                            />
                            <datalist id="s1-models-list">
                              {s1Models.map((m) => (
                                <option key={m} value={m} />
                              ))}
                            </datalist>
                          </>
                        )}
                      </FormField>

                      <FormField label="Research thinking level">
                        {({ id }) => (
                          <SelectNative
                            id={id}
                            value={state.stage1ReasoningEffort}
                            onChange={(e) => updateState({ stage1ReasoningEffort: e.target.value as "" })}
                          >
                            <option value="">Provider default</option>
                            {(s1Efforts.length ? s1Efforts : ["minimal", "low", "medium", "high"]).map((ef) => (
                              <option key={ef} value={ef}>
                                {ef}
                              </option>
                            ))}
                          </SelectNative>
                        )}
                      </FormField>

                      <FormField label="Research service tier">
                        {({ id }) => (
                          <SelectNative
                            id={id}
                            value={state.stage1ServiceTier}
                            onChange={(e) => updateState({ stage1ServiceTier: e.target.value as "" })}
                          >
                            <option value="">Provider default</option>
                            <option value="auto">Auto</option>
                            <option value="default">Default</option>
                            <option value="flex">Flex (lower cost)</option>
                            <option value="priority">Priority</option>
                          </SelectNative>
                        )}
                      </FormField>

                      <FormField label="Video coding engine">
                        {({ id }) => (
                          <SelectNative
                            id={id}
                            value={state.stage2Provider}
                            onChange={(e) => updateState({ stage2Provider: e.target.value, stage2Model: "" })}
                          >
                            <option value="auto">Automatic choice (workspace default)</option>
                            {managedGraph && !["auto", "openai_agents", "claude_managed"].includes(state.stage2Provider) && (
                              <option disabled value={state.stage2Provider}>Choose a supported provider</option>
                            )}
                            {PRODUCTION_PROVIDER_CHOICES.filter(p => !managedGraph || ["openai_agents","claude_managed"].includes(p.id)).map((p) => (
                              <option key={p.id} value={p.id}>
                                {p.label}
                              </option>
                            ))}
                          </SelectNative>
                        )}
                      </FormField>

                      <FormField label="Coding agent model">
                        {({ id }) => (
                          <>
                            <Input
                              id={id}
                              list="s2-models-list"
                              value={state.stage2Model}
                              onChange={(e) => updateState({ stage2Model: e.target.value })}
                              placeholder={effectivePreview.stage2Model}
                            />
                            <datalist id="s2-models-list">
                              {s2Models.map((m) => (
                                <option key={m} value={m} />
                              ))}
                            </datalist>
                          </>
                        )}
                      </FormField>

                      <FormField label="Coding thinking level">
                        {({ id }) => (
                          <SelectNative
                            id={id}
                            value={state.stage2ReasoningEffort}
                            onChange={(e) => updateState({ stage2ReasoningEffort: e.target.value as "" })}
                          >
                            <option value="">Provider default</option>
                            {(s2Efforts.length ? s2Efforts : ["low", "medium", "high"]).map((ef) => (
                              <option key={ef} value={ef}>
                                {ef}
                              </option>
                            ))}
                          </SelectNative>
                        )}
                      </FormField>

                      <FormField label="Execution environment">
                        {({ id }) => (
                          <SelectNative
                            id={id}
                            disabled={managedGraph} value={managedGraph ? "hybrid" : state.stage2ExecutionMode}
                            onChange={(e) =>
                              updateState({
                                stage2ExecutionMode: e.target.value as "hybrid" | "cloud" | "auto" | "self_hosted",
                              })
                            }
                          >
                            <option value="hybrid">Hybrid (cloud coding + isolated local render)</option>
                            <option value="cloud">Cloud managed</option>
                            <option value="auto">Automatic</option>
                            <option value="self_hosted">Self-hosted sandbox</option>
                          </SelectNative>
                        )}
                      </FormField>
                    </div>

                    {/* Specialist role overrides */}
                    <div className="space-y-2 rounded-[8px] border border-[var(--color-border)] p-3">
                      <p className="text-[13px] font-semibold text-[var(--color-text)]">
                        Specialist agent overrides (optional)
                      </p>
                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                        {SPECIALIST_ROLES.slice(0, 4).map((role) => {
                          const cur = state.agentModelPolicy[role.key] ?? {
                            provider: "auto",
                            model: "",
                            reasoning_effort: "",
                            max_retries: "",
                            timeout_seconds: "",
                          };
                          return (
                            <div key={role.key} className="rounded-[6px] border border-[var(--color-border)] p-2 text-[12px]">
                              <div className="font-medium text-[var(--color-text)]">{role.label}</div>
                              <Input
                                aria-label={`${role.label} model override`}
                                placeholder="Inherit stage model"
                                value={cur.model}
                                onChange={(e) =>
                                  updateState({
                                    agentModelPolicy: {
                                      ...state.agentModelPolicy,
                                      [role.key]: { ...cur, model: e.target.value },
                                    },
                                  })
                                }
                                className="mt-1 min-h-[34px] text-[12px]"
                              />
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  </TabsContent>

                  <TabsContent value="workflow" className="space-y-4">
                    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                      <FormField label="Workflow orchestration engine">
                        {({ id }) => (
                          <SelectNative
                            id={id}
                            disabled={managedGraph} value={managedGraph ? "langgraph_v1" : state.workflowEngine}
                            onChange={(e) =>
                              updateState({ workflowEngine: e.target.value as "langgraph_v1" | "legacy" })
                            }
                          >
                            <option value="langgraph_v1">LangGraph multi-agent orchestration (v1)</option>
                            <option value="legacy">Classic sequential workflow</option>
                          </SelectNative>
                        )}
                      </FormField>

                      <FormField label="Require script review before visuals">
                        {() => (
                          <div className="flex h-[42px] items-center gap-2">
                            <Switch
                              checked={state.reviewCreativePlan}
                              onCheckedChange={(v) => updateState({ reviewCreativePlan: v })}
                            />
                            <span className="text-[13px] text-[var(--color-text)]">
                              {state.reviewCreativePlan ? "Pause for script approval" : "Proceed directly to visuals"}
                            </span>
                          </div>
                        )}
                      </FormField>
                    </div>

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                      <label className="inline-flex cursor-pointer items-center gap-2 text-[13px]">
                        <Switch disabled={managedGraph} checked={managedGraph ? true : state.multiAgentStage1} onCheckedChange={(v) => updateState({ multiAgentStage1: v })} />
                        <span>Multi-agent research</span>
                      </label>
                      <label className="inline-flex cursor-pointer items-center gap-2 text-[13px]">
                        <Switch checked={state.scriptReview} onCheckedChange={(v) => updateState({ scriptReview: v })} />
                        <span>Independent script review (one critic call per draft)</span>
                      </label>
                      <label className="inline-flex cursor-pointer items-center gap-2 text-[13px]">
                        <Switch disabled={managedGraph} checked={!managedGraph && state.sceneParallel} onCheckedChange={(v) => updateState({ sceneParallel: v })} />
                        <span>Parallel scene authoring</span>
                      </label>
                      <label className="inline-flex cursor-pointer items-center gap-2 text-[13px]">
                        <Switch checked={state.creativeCritic} onCheckedChange={(v) => updateState({ creativeCritic: v })} />
                        <span>Visual quality critic pass</span>
                      </label>
                      <label className="inline-flex cursor-pointer items-center gap-2 text-[13px]">
                        <Switch checked={state.agentEditor} onCheckedChange={(v) => updateState({ agentEditor: v })} />
                        <span>Timeline revision manifest</span>
                      </label>
                    </div>

                    <fieldset className="space-y-3 border-t border-[var(--color-border)] pt-3" aria-describedby="cp2-help">
                      <label className="inline-flex cursor-pointer items-center gap-2 text-[13px] font-semibold">
                        <Switch
                          disabled={managedGraph} checked={managedGraph ? true : state.creativeProduction2}
                          onCheckedChange={(v) => updateState({ creativeProduction2: v })}
                          aria-label="Creative Production 2.0"
                        />
                        <span>Creative Production 2.0 (concept alternatives, technical consultation, evidence-based candidate selection)</span>
                      </label>
                      <p id="cp2-help" className="text-[12px] text-[var(--color-text-muted)]">
                        Each extra concept and critic pass is a separate model call included in the quote. Director mode pauses for your concept choice.
                      </p>
                      {state.creativeProduction2 || managedGraph ? (
                        <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
                          <label className="text-[13px]">
                            <span className="mb-1 block">Mode</span>
                            <select
                              className="w-full rounded-md border border-[var(--color-border)] bg-transparent px-2 py-1"
                              value={state.creativeMode}
                              onChange={(e) => updateState({ creativeMode: e.target.value as "autonomous" | "director" })}
                            >
                              <option value="autonomous">Autonomous</option>
                              <option value="director">Director (I choose)</option>
                            </select>
                          </label>
                          <label className="text-[13px]">
                            <span className="mb-1 block">Quality preset</span>
                            <select
                              className="w-full rounded-md border border-[var(--color-border)] bg-transparent px-2 py-1"
                              value={state.qualityPreset}
                              onChange={(e) => updateState({ qualityPreset: e.target.value as "fast" | "balanced" | "studio" | "custom" })}
                            >
                              <option value="fast">Fast</option>
                              <option value="balanced">Balanced</option>
                              <option value="studio">Studio</option>
                              <option value="custom">Custom</option>
                            </select>
                          </label>
                          <label className="text-[13px]">
                            <span className="mb-1 block">Concepts</span>
                            <input
                              type="number" min={1} max={5}
                              className="w-full rounded-md border border-[var(--color-border)] bg-transparent px-2 py-1"
                              value={state.conceptCount}
                              disabled={state.qualityPreset === "fast"}
                              onChange={(e) => updateState({ conceptCount: Math.max(1, Math.min(5, Number(e.target.value) || 1)) })}
                            />
                          </label>
                          <label className="text-[13px]">
                            <span className="mb-1 block">Max coding turns</span>
                            <input
                              type="number" min={1} max={64}
                              className="w-full rounded-md border border-[var(--color-border)] bg-transparent px-2 py-1"
                              value={state.maxTurns}
                              onChange={(e) => updateState({ maxTurns: Math.max(1, Math.min(64, Number(e.target.value) || 1)) })}
                            />
                          </label>
                          <label className="space-y-1 text-[13px] sm:col-span-4">
                            <span className="block font-semibold">Production renderer</span>
                            <select className="w-full rounded-md border border-[var(--color-border)] bg-transparent px-2 py-1.5"
                              value={state.productionProfile?.kind === "long" && !["manim","remotion"].includes(state.requiredRuntime)
                                ? "web_canvas" : state.requiredRuntime}
                              onChange={(e) => updateState({ requiredRuntime: e.target.value as typeof state.requiredRuntime })}>
                              <option disabled={state.productionProfile?.kind === "long"} value="auto">Automatic (agent chooses)</option>
                              <option value="manim">Manim (math animation)</option>
                              <option value="remotion">Remotion (motion graphics)</option>
                              <option disabled={state.productionProfile?.kind === "long"} value="webgl_three_gsap">Three.js and GSAP (3D)</option>
                              <option value="web_canvas">Web Canvas (2D)</option>
                              <option disabled={state.productionProfile?.kind === "long"} value="python_frame">Python frame renderer</option>
                            </select>
                            <span className="block text-[12px] text-[var(--color-text-muted)]">
                              {state.productionProfile?.kind === "long"
                                ? "Web Canvas is the chapter default. Manim and Remotion require verified isolated images."
                                : "A required renderer stops the job if unavailable. Manim, Remotion and 3D require a managed hybrid provider. Manim and Remotion require parallel scenes off."}
                            </span>
                          </label>
                          <div className="space-y-1 sm:col-span-4">
                            <label className="inline-flex items-center gap-2 text-[13px] font-semibold">
                              <Switch aria-label="Review rendered video and audio" checked={state.nativeReview}
                                disabled={!state.nativeReview && (identity?.no_spend || !providers.some((p) =>
                                  p.provider_id === "gemini" && ["ready", "untested"].includes(p.status)))}
                                onCheckedChange={(nativeReview) => updateState({ nativeReview })} />
                              Review rendered video and audio
                            </label>
                            <p className="text-[12px] text-[var(--color-text-muted)]">
                              Sends each cut to Gemini 3.5 Flash Lite for a paid review within the production budget.
                              Requires a Gemini connection and spending enabled. Publishing still requires approval.
                            </p>
                          </div>
                        </div>
                      ) : null}
                    </fieldset>

                    {skills.length > 0 ? (
                      <div className="space-y-2 border-t border-[var(--color-border)] pt-3">
                        <p className="text-[13px] font-semibold text-[var(--color-text)]">
                          Add optional skills (up to 4)
                        </p>
                        <p className="text-[12px] text-[var(--color-text-muted)]">
                          AVS applies required skills based on your genre, brief, and video references.
                        </p>
                        <div className="grid max-h-80 grid-cols-1 gap-2 overflow-y-auto sm:grid-cols-2">
                          {skills.map((skill) => {
                            const checked = state.skillIds.includes(skill.id);
                            return (
                              <label
                                key={skill.id}
                                className="flex cursor-pointer items-start gap-2 rounded-[8px] border border-[var(--color-border)] p-2.5 text-[13px]"
                              >
                                <input
                                  type="checkbox"
                                  checked={checked}
                                  disabled={!checked && (state.skillIds.length >= 4 || skill.runtime_status === "blocked_review")}
                                  onChange={(e) => {
                                    const next = e.target.checked
                                      ? [...state.skillIds, skill.id]
                                      : state.skillIds.filter((s) => s !== skill.id);
                                    updateState({ skillIds: next });
                                  }}
                                  className="mt-0.5 h-4 w-4 accent-[var(--color-primary)]"
                                />
                                <span>
                                  <span className="font-medium text-[var(--color-text)]">{skill.name}</span>
                                  <span className="block text-[11px] text-[var(--color-text-muted)]">
                                    {skill.description}
                                  </span>
                                  {skill.runtime_status === "blocked_review" ? (
                                    <span className="block text-[11px] text-[var(--color-text-muted)]">
                                      Original available in Skills. Agent use is blocked by security review.
                                    </span>
                                  ) : null}
                                </span>
                              </label>
                            );
                          })}
                        </div>
                      </div>
                    ) : null}
                  </TabsContent>

                  <TabsContent value="rendering" className="space-y-4">
                    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
                      <FormField label="Maximum budget cap (USD)">
                        {({ id }) => (
                          <Input
                            id={id}
                            type="number"
                            step="0.5"
                            min={0.5}
                            max={100}
                            value={state.maxCost}
                            onChange={(e) => updateState({ maxCost: Number(e.target.value) || 2 })}
                          />
                        )}
                      </FormField>
                      <FormField label="Frame rate">
                        {({ id }) => (
                          <SelectNative
                            id={id}
                            value={String(state.fps)}
                            onChange={(e) => updateState({ fps: Number(e.target.value) === 30 ? 30 : 24 })}
                          >
                            <option value="24">24 fps (cinematic)</option>
                            <option value="30">30 fps (crisp motion)</option>
                          </SelectNative>
                        )}
                      </FormField>
                      <FormField label="Resolution tier">
                        {({ id }) => (
                          <SelectNative
                            id={id}
                            value={state.resolutionTier}
                            onChange={(e) => updateState({ resolutionTier: e.target.value as "720p" | "1080p" })}
                          >
                            <option value="720p">720p HD (faster render)</option>
                            <option value="1080p">1080p Full HD</option>
                          </SelectNative>
                        )}
                      </FormField>
                      <FormField label="Quality CRF (14–28)">
                        {({ id }) => (
                          <Input
                            id={id}
                            type="number"
                            min={14}
                            max={28}
                            value={state.crf}
                            onChange={(e) => updateState({ crf: Number(e.target.value) || 18 })}
                          />
                        )}
                      </FormField>
                      <FormField label="Scene timeout (seconds)">
                        {({ id }) => (
                          <Input
                            id={id}
                            type="number"
                            min={60}
                            max={900}
                            value={state.timeoutSeconds}
                            onChange={(e) => updateState({ timeoutSeconds: Number(e.target.value) || 240 })}
                          />
                        )}
                      </FormField>
                      <FormField label="Background music">
                        {({ id }) => (
                          <SelectNative
                            id={id}
                            value={state.music}
                            onChange={(e) => updateState({ music: e.target.value as "auto" | "original" | "off" })}
                          >
                            <option value="auto">Automatic soundtrack</option>
                            <option value="original">Generate custom bed</option>
                            <option value="off">No background music</option>
                          </SelectNative>
                        )}
                      </FormField>
                    </div>
                  </TabsContent>
                </Tabs>
              )}
            </Surface>
          ) : null}

          {/* STEP 4 — REVIEW & CREATE */}
          {state.currentStep === 3 ? (
            <div className="space-y-6">
              <Surface padded="lg" className="space-y-4">
                <h2 className="text-[18px] font-semibold text-[var(--color-text)]">
                  4. Review plan, quote & start creation
                </h2>

                <dl className="grid grid-cols-1 gap-4 rounded-[10px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-4 text-[13px] sm:grid-cols-2">
                  <div>
                    <dt className="text-[var(--color-text-muted)]">Video idea / title</dt>
                    <dd className="mt-0.5 font-semibold text-[var(--color-text)]">
                      {state.title.trim() || state.topic.trim() || `Discovery (${state.genre || "educational"})`}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[var(--color-text-muted)]">Visual style & framing</dt>
                    <dd className="mt-0.5 font-semibold text-[var(--color-text)]">
                      {presentStyleLabel(state.styleId)}, {state.aspectRatio}, {formatElapsed(state.targetDurationSeconds)}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[var(--color-text-muted)]">Attached visual references</dt>
                    <dd className="mt-0.5 font-semibold text-[var(--color-text)]">
                      {attachedRefsCount > 0 ? `${attachedRefsCount} file(s) attached` : "None attached"}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[var(--color-text-muted)]">AI pipeline</dt>
                    <dd className="mt-0.5 font-semibold text-[var(--color-text)]">
                      {effectivePreview.stage1Model} + {effectivePreview.stage2Model}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[var(--color-text-muted)]">Script approval policy</dt>
                    <dd className="mt-0.5 font-semibold text-[var(--color-text)]">
                      {state.reviewCreativePlan
                        ? "Pause after script for your review"
                        : "Generate visuals automatically after research"}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[var(--color-text-muted)]">Final video release policy</dt>
                    <dd className="mt-0.5 font-semibold text-[var(--color-text)]">
                      Human approval mandatory before external publishing
                    </dd>
                  </div>
                </dl>

                {/* Preflight verification */}
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-[10px] border border-[var(--color-border)] p-4">
                  <div className="space-y-0.5">
                    <div className="flex items-center gap-2 text-[14px] font-semibold text-[var(--color-text)]">
                      <ShieldCheck className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
                      <span>Preflight & credential check</span>
                      {preflightData && !preflightStale ? (
                        <Badge intent="success">Passed</Badge>
                      ) : preflightStale ? (
                        <Badge intent="attention">Options changed, recheck</Badge>
                      ) : null}
                    </div>
                    <p className="text-[12px] text-[var(--color-text-muted)]">
                      Verifies providers, attached references, and rendering readiness before enqueueing.
                    </p>
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={identity?.no_spend}
                    onClick={() => void runPreflight()}
                    pending={preflightPending}
                    pendingText="Checking..."
                  >
                    Run preflight check
                  </Button>
                </div>

                {preflightError ? <ErrorState error={preflightError} /> : null}

                {/* Quote & Spend Authorization */}
                <Surface muted padded="md" className="space-y-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <Coins className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
                        <h3 className="text-[15px] font-semibold text-[var(--color-text)]">
                          Cost estimate & budget ceiling
                        </h3>
                        {quoteRecord ? (
                          quoteStale ? (
                            <Badge intent="attention">Quote outdated, recalculate</Badge>
                          ) : quoteRecord.authorized ? (
                            <Badge intent="success">Ceiling authorized</Badge>
                          ) : (
                            <Badge intent="info">Estimated, awaiting authorization</Badge>
                          )
                        ) : null}
                      </div>
                      <p className="mt-1 text-[12px] text-[var(--color-text-muted)]">
                        Quotes are non-binding estimates; actual charges reflect provider usage up to your authorized spending cap ({formatUsd(state.maxCost)} USD).
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={identity?.no_spend}
                        onClick={() => void generateQuote()}
                        pending={quotePending}
                        pendingText="Calculating..."
                      >
                        <Calculator className="h-4 w-4" aria-hidden="true" />
                        <span>{quoteRecord ? "Recalculate cost quote" : "Calculate cost quote"}</span>
                      </Button>
                      {quoteRecord && !quoteStale && !quoteRecord.authorized ? (
                        <Button
                          variant="primary"
                          size="sm"
                          disabled={identity?.no_spend}
                          onClick={() => void authorizeQuote()}
                          pending={authorizePending}
                          pendingText="Authorizing..."
                        >
                          Authorize spend ceiling
                        </Button>
                      ) : null}
                    </div>
                  </div>

                  {quoteRecord ? (
                    <div className="grid grid-cols-1 gap-3 rounded-[8px] border border-[var(--color-border)] bg-white p-3 text-[13px] sm:grid-cols-3">
                      <div>
                        <span className="text-[var(--color-text-muted)]">Expected cost</span>
                        <p className="tabular-nums text-[16px] font-semibold text-[var(--color-text)]">
                          {formatUsd(quoteRecord.quote.expected_usd)}
                        </p>
                      </div>
                      <div>
                        <span className="text-[var(--color-text-muted)]">Conservative upper estimate</span>
                        <p className="tabular-nums text-[16px] font-semibold text-[var(--color-text)]">
                          {formatUsd(quoteRecord.quote.conservative_usd)}
                        </p>
                      </div>
                      <div>
                        <span className="text-[var(--color-text-muted)]">Authorized ceiling cap</span>
                        <p className="tabular-nums text-[16px] font-semibold text-[var(--color-primary)]">
                          {formatUsd(quoteRecord.quote.ceiling_usd)}
                        </p>
                      </div>
                    </div>
                  ) : null}

                  {critiqueQuote ? (
                    <p className="text-sm text-[var(--color-text-muted)]">
                      {critiqueQuote.known
                        ? `The expected cost includes ${formatUsd(critiqueQuote.expected_micro_usd / 1_000_000)} for frame-based creative review.`
                        : "Pricing for frame-based creative review is unknown."}
                    </p>
                  ) : null}
                  {quoteError ? <ErrorState error={quoteError} /> : null}
                </Surface>

                {submitError ? <ErrorState error={submitError} /> : null}
              </Surface>
            </div>
          ) : null}

          {/* Bottom Step Navigation Bar */}
          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            {state.currentStep > 0 ? (
              <Button variant="outline" onClick={goToPrevStep} disabled={submitPending}>
                <ArrowLeft className="h-4 w-4" aria-hidden="true" />
                <span>Back</span>
              </Button>
            ) : (
              <Link to="/">
                <Button variant="ghost">Cancel</Button>
              </Link>
            )}

            {state.currentStep < 3 ? (
              <Button variant="primary" size="lg" onClick={() => goToNextStep()}>
                <span>Continue</span>
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Button>
            ) : (
              <Button
                variant="primary"
                size="lg"
                disabled={identity?.no_spend || submitPending || quoteStale}
                pending={submitPending}
                pendingText="Creating video..."
                onClick={() => void submitVideo()}
              >
                <Wand2 className="h-4 w-4" aria-hidden="true" />
                <span>Create video</span>
              </Button>
            )}
          </div>
        </div>

        {/* Right 1/3 Sticky Creation Summary */}
        <aside aria-label="Creation summary" className="space-y-4">
          <Surface padded="md" className="sticky top-22 space-y-4">
            <div className="flex items-center justify-between gap-2 border-b border-[var(--color-border)] pb-3">
              <div className="flex items-center gap-2">
                <Film className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
                <h2 className="text-[15px] font-semibold text-[var(--color-text)]">Your video summary</h2>
              </div>
              <Badge intent={effectivePreview.readyToCreate ? "success" : "attention"}>
                {effectivePreview.readyToCreate ? "Ready" : "Setup needed"}
              </Badge>
            </div>

            <dl className="space-y-2.5 text-[13px]">
              <div>
                <dt className="text-[var(--color-text-muted)]">Title / Topic</dt>
                <dd className="mt-0.5 line-clamp-2 font-medium text-[var(--color-text)]">
                  {state.title.trim() || state.topic.trim() || "Not written yet"}
                </dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-[var(--color-text-muted)]">Style</dt>
                <dd className="font-medium text-[var(--color-text)]">{presentStyleLabel(state.styleId)}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-[var(--color-text-muted)]">Format & length</dt>
                <dd className="font-medium text-[var(--color-text)]">
                  {state.aspectRatio}, {state.targetDurationSeconds}s
                </dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-[var(--color-text-muted)]">References</dt>
                <dd className="font-medium text-[var(--color-text)]">{attachedRefsCount} attached</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-[var(--color-text-muted)]">Research AI</dt>
                <dd className="truncate font-medium text-[var(--color-text)]">{effectivePreview.stage1Model}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-[var(--color-text-muted)]">Video creation</dt>
                <dd className="truncate font-medium text-[var(--color-text)]">{effectivePreview.stage2Model}</dd>
              </div>
              <div className="flex justify-between gap-2 border-t border-[var(--color-border)] pt-2.5">
                <dt className="text-[var(--color-text-muted)]">Authorized spend cap</dt>
                <dd className="tabular-nums font-semibold text-[var(--color-primary)]">
                  {formatUsd(state.maxCost)} USD
                </dd>
              </div>
            </dl>

            <p className="text-[12px] text-[var(--color-text-muted)]">
              Draft status: {presentVideoStatus("queued").shortLabel} only after you click Create video on Step 4.
            </p>
          </Surface>
        </aside>
      </div>

      {/* Style Gallery Dialog (no hover-only dependency) */}
      <Dialog open={styleGalleryOpen} onOpenChange={setStyleGalleryOpen}>
        <DialogContent
          title="Visual style previews"
          description={`Compare ${PRODUCT_INITIALS} rendering styles before choosing one for your video.`}
          className="w-[min(95vw,820px)]"
        >
          <StylePreviews />
          <DialogFooter>
            <Button variant="primary" onClick={() => setStyleGalleryOpen(false)}>
              Done
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

export function CreateVideoPage() {
  return (
    <CreateVideoProvider>
      <CreateVideoWizard />
    </CreateVideoProvider>
  );
}
