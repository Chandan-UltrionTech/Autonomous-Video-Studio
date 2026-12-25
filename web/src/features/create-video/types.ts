import type {
  AgentModelOverride,
  AgentModelPolicy,
  CodingEffort,
  CreateVideo,
  ExecutionFeatures,
  Preset,
  ProductionTargetInput,
  Provider,
  ResearchEffort,
  SpeakerCastEntry,
  VoiceConfiguration,
} from "../../api";
import type { WorkflowReadinessSummary } from "../../lib/api-client";

export type IdeaMode = "manual" | "discover";
export type ProductionMode = "recommended" | "customize";
export type UiAspectRatio = "9:16" | "16:9" | "1:1" | "4:5";
export type ApiAspectRatio = CreateVideo["aspect_ratio"];
export type ResolutionTier = "720p" | "1080p";
export type CreateStepIndex = 0 | 1 | 2 | 3;

export type SpecialistRoleKey =
  | "director"
  | "researcher"
  | "fact_checker"
  | "screenwriter"
  | "storyboard"
  | "reference_continuity"
  | "video_coder"
  | "audio_director"
  | "critic"
  | "revision_coordinator";

export type CreateVideoSubmission = CreateVideo & {
  draft_id?: string;
  title?: string;
  discovery_selection?: { operation_id: string; candidate_id: string };
  stage3: CreateVideo["stage3"] & {
    qa_provider?: "local" | "auto";
  };
};

export interface ModelCapabilityEntry {
  provider_id: string;
  model_id: string;
  stage: string;
  supports_managed_coding?: boolean;
  supported_reasoning_efforts?: string[];
  supported_environments?: string[];
  supports_artifacts?: boolean;
  supports_session_resumption?: boolean;
  usage_reporting?: string;
  billing_precision?: string;
  supported_service_tiers?: string[];
  entitlement_status?: string;
  capability_verification_status?: string;
  documentation_url?: string;
  last_verified_at?: string | null;
}

export interface ProviderWithCapabilities extends Provider {
  connection_id?: string | null;
  capability_registry_version?: string;
  model_capabilities?: ModelCapabilityEntry[];
}

export interface PreflightResult {
  stage1: { provider: string; model: string; reasoning_effort?: string | null };
  stage2: { provider: string; model: string; reasoning_effort?: string | null };
  job_budget_usd: number;
  research_standard_rates_usd_per_million?: { input: number; output: number } | null;
  reference_delivery?: Array<{ asset_id: string; representation: string; reason?: string }>;
}

export interface TopicSuggestionSource {
  url?: string;
  title?: string;
  publisher?: string;
  published_at?: string;
  excerpt?: string;
}

export interface TopicSuggestion {
  topic?: string;
  title?: string;
  selection_reason?: string;
  score?: number;
  url?: string;
  region?: string;
  sources?: TopicSuggestionSource[];
  published_at?: string;
  observed_at?: string;
}

export interface SpecialistOverrideDraft {
  provider: string;
  model: string;
  reasoning_effort: string;
  max_cost_usd: string;
  max_retries: string;
  timeout_seconds: string;
}

export interface CreateVideoFormState {
  currentStep: CreateStepIndex;
  completedUpTo: CreateStepIndex;

  // Step 1 — Idea
  ideaMode: IdeaMode;
  topic: string;
  discoverySelection?: { operationId: string; candidateId: string; topic: string };
  brief: string;
  goalNotes: string;
  title: string;
  genre: string;
  projectId: string;
  draftId: string | null;
  audience: string;
  language: string;
  region: string;

  // Step 2 — Look & sound
  styleId: string;
  aspectRatio: UiAspectRatio;
  resolutionTier: ResolutionTier;
  productionProfile?: CreateVideo["production_profile"];
  targetDurationSeconds: number;
  referenceAssetIds: string[];
  referenceVision: boolean;
  templateVoiceId: string;
  voiceConfig: VoiceConfiguration | null;
  speakerCast: Record<string, SpeakerCastEntry>;

  // Step 3 — Production options
  productionMode: ProductionMode;
  preset: Preset;
  stage1Provider: string;
  stage1Model: string;
  stage1ReasoningEffort: ResearchEffort | "";
  stage1ServiceTier: "auto" | "default" | "flex" | "priority" | "";
  stage1SourceBudget: string;

  stage2Provider: string;
  stage2Model: string;
  stage2ReasoningEffort: CodingEffort | "";
  stage2ExecutionMode: "hybrid" | "cloud" | "auto" | "self_hosted";

  workflowEngine: "langgraph_v1" | "legacy";
  multiAgentStage1: boolean;
  sceneParallel: boolean;
  scriptReview: boolean;
  creativeCritic: boolean;
  agentEditor: boolean;
  referenceVideoFrames: boolean;
  maxRepairCycles: number;
  creativeProduction2: boolean;
  creativeMode: "autonomous" | "director";
  qualityPreset: "fast" | "balanced" | "studio" | "custom";
  conceptCount: number;
  maxTurns: number;
  requiredRuntime: "auto" | "web_canvas" | "webgl_three_gsap" | "python_frame" | "manim" | "remotion";
  nativeReview: boolean;
  agentModelPolicy: Partial<Record<SpecialistRoleKey, SpecialistOverrideDraft>>;
  skillIds: string[];

  reviewCreativePlan: boolean;
  qaProvider: "local" | "auto";
  destinationAccountIds: string[];
  targets: ProductionTargetInput[];

  maxCost: number;
  priority: number;
  timeoutSeconds: number;
  maxIterations: number;
  fps: 24 | 30;
  crf: number;
  concurrency: number;
  narration: boolean;
  caption: boolean;
  music: "auto" | "original" | "off";
}

export const PRESET_SPECS: Record<
  Preset,
  {
    label: string;
    summary: string;
    portraitWidth: 720 | 1080;
    portraitHeight: 1280 | 1920;
    fps: 24 | 30;
    crf: number;
    concurrency: number;
    sourceBudget: number;
    defaultMaxCost: number;
  }
> = {
  fast: {
    label: "Fast draft",
    summary: "720p · 24 fps · quicker research & render pass",
    portraitWidth: 720,
    portraitHeight: 1280,
    fps: 24,
    crf: 25,
    concurrency: 2,
    sourceBudget: 4,
    defaultMaxCost: 2,
  },
  balanced: {
    label: "Balanced",
    summary: "720p · 30 fps · reliable pacing & source depth",
    portraitWidth: 720,
    portraitHeight: 1280,
    fps: 30,
    crf: 22,
    concurrency: 2,
    sourceBudget: 6,
    defaultMaxCost: 5,
  },
  studio: {
    label: "Studio quality",
    summary: "1080p · 30 fps · sharper encode & deeper sourcing",
    portraitWidth: 1080,
    portraitHeight: 1920,
    fps: 30,
    crf: 19,
    concurrency: 4,
    sourceBudget: 9,
    defaultMaxCost: 8,
  },
};

export const STYLE_IDS = [
  "motion_graphics",
  "mascot",
  "doodle",
  "comics",
  "animated_documentary",
  "custom",
] as const;

export const REFERENCE_ROLES: Array<{ value: string; label: string; hint: string }> = [
  { value: "visual", label: "Visual inspiration", hint: "General look, texture, or lighting mood" },
  { value: "character", label: "Character", hint: "Character silhouette, attire, or mascot look" },
  { value: "environment", label: "Environment", hint: "Scene backdrop, architecture, or setting" },
  { value: "brand", label: "Brand or color", hint: "Logo palette, typography feel, or brand colors" },
  { value: "composition", label: "Composition", hint: "Camera framing or layout arrangement" },
  { value: "source", label: "Authorized source", hint: "Media you are licensed to reuse directly" },
  { value: "motion", label: "Motion", hint: "Movement style or kinetic timing reference" },
  { value: "rhythm", label: "Editing rhythm", hint: "Cut cadence and scene pacing reference" },
  { value: "atmosphere", label: "Atmosphere", hint: "Color temperature, ambient feel, or mood" },
];

export const REFERENCE_RIGHTS: Array<{ value: "inspiration_only" | "authorized_reuse"; label: string }> = [
  { value: "inspiration_only", label: "Inspiration only (observations & style guide)" },
  { value: "authorized_reuse", label: "Authorized reuse (I hold reuse rights)" },
];

export const GENRE_OPTIONS = [
  { value: "educational", label: "Educational" },
  { value: "science", label: "Science" },
  { value: "history", label: "History" },
  { value: "mystery", label: "Mystery" },
  { value: "technology", label: "Technology" },
  { value: "nature", label: "Nature" },
  { value: "comics", label: "Comics & Story" },
  { value: "fiction", label: "Original fiction" },
  { value: "fictional_comedy", label: "Fictional comedy" },
] as const;

export const LANGUAGE_OPTIONS = [
  { value: "en", label: "English (en)" },
  { value: "hi", label: "Hindi (hi)" },
  { value: "es", label: "Spanish (es)" },
  { value: "fr", label: "French (fr)" },
  { value: "de", label: "German (de)" },
  { value: "ja", label: "Japanese (ja)" },
  { value: "pt", label: "Portuguese (pt)" },
] as const;

export const ASPECT_RATIO_OPTIONS: Array<{
  value: UiAspectRatio;
  label: string;
  summary: string;
  dims720: string;
  dims1080: string;
  supportedDirectly: boolean;
}> = [
  {
    value: "9:16",
    label: "9:16 Vertical",
    summary: "Reels, Shorts & TikTok vertical framing",
    dims720: "720 × 1280",
    dims1080: "1080 × 1920",
    supportedDirectly: true,
  },
  {
    value: "16:9",
    label: "16:9 Widescreen",
    summary: "YouTube standard & LinkedIn landscape",
    dims720: "1280 × 720",
    dims1080: "1920 × 1080",
    supportedDirectly: true,
  },
  {
    value: "1:1",
    label: "1:1 Square",
    summary: "Feed posts & square Shorts framing",
    dims720: "720 × 720",
    dims1080: "1080 × 1080",
    supportedDirectly: true,
  },
  {
    value: "4:5",
    label: "4:5 Portrait Feed",
    summary: "Feed portrait crop (renders on 9:16 safe canvas)",
    dims720: "720 × 1280 (9:16 canvas)",
    dims1080: "1080 × 1920 (9:16 canvas)",
    supportedDirectly: false,
  },
];

export const RESEARCH_PROVIDER_CHOICES = [
  { id: "openai", label: "OpenAI" },
  { id: "anthropic", label: "Anthropic" },
  { id: "gemini", label: "Gemini" },
] as const;

export const PRODUCTION_PROVIDER_CHOICES = [
  { id: "openai_agents", label: "OpenAI Agents" },
  { id: "claude_managed", label: "Claude Managed Agents" },
  { id: "self_managed_openai", label: "Self-Managed OpenAI" },
] as const;

export const SPECIALIST_ROLES: Array<{
  key: SpecialistRoleKey;
  label: string;
  stageKind: "research" | "production";
}> = [
  { key: "director", label: "Creative director", stageKind: "research" },
  { key: "researcher", label: "Researcher", stageKind: "research" },
  { key: "fact_checker", label: "Fact checker", stageKind: "research" },
  { key: "reference_continuity", label: "Continuity specialist", stageKind: "research" },
  { key: "screenwriter", label: "Screenwriter", stageKind: "research" },
  { key: "storyboard", label: "Storyboard artist", stageKind: "research" },
  { key: "audio_director", label: "Audio director", stageKind: "research" },
  { key: "critic", label: "Film critic", stageKind: "research" },
  { key: "revision_coordinator", label: "Revision coordinator", stageKind: "research" },
  { key: "video_coder", label: "Video coding specialist", stageKind: "production" },
];

export function createInitialFormState(): CreateVideoFormState {
  const preset = PRESET_SPECS.balanced;
  return {
    currentStep: 0,
    completedUpTo: 0,
    ideaMode: "manual",
    topic: "",
    brief: "",
    goalNotes: "",
    title: "",
    genre: "",
    projectId: "",
    draftId: null,
    audience: "",
    language: "en",
    region: "US",

    styleId: "motion_graphics",
    aspectRatio: "9:16",
    resolutionTier: "720p",
    targetDurationSeconds: 45,
    referenceAssetIds: [],
    referenceVision: false,
    templateVoiceId: "",
    voiceConfig: null,
    speakerCast: {},

    productionMode: "recommended",
    preset: "balanced",
    stage1Provider: "auto",
    stage1Model: "",
    stage1ReasoningEffort: "",
    stage1ServiceTier: "",
    stage1SourceBudget: "",

    stage2Provider: "auto",
    stage2Model: "",
    stage2ReasoningEffort: "",
    stage2ExecutionMode: "hybrid",

    workflowEngine: "langgraph_v1",
    multiAgentStage1: true,
    sceneParallel: false,
    scriptReview: false,
    creativeCritic: false,
    agentEditor: false,
    referenceVideoFrames: false,
    maxRepairCycles: 1,
    creativeProduction2: false,
    creativeMode: "autonomous",
    qualityPreset: "balanced",
    conceptCount: 3,
    maxTurns: 6,
    requiredRuntime: "auto",
    nativeReview: false,
    agentModelPolicy: {},
    skillIds: [],

    reviewCreativePlan: false,
    qaProvider: "local",
    destinationAccountIds: [],
    targets: [],

    maxCost: preset.defaultMaxCost,
    priority: 0,
    timeoutSeconds: 900,
    maxIterations: 2,
    fps: preset.fps,
    crf: preset.crf,
    concurrency: preset.concurrency,
    narration: true,
    caption: true,
    music: "auto",
  };
}

export function resolveRenderDimensions(
  uiAspect: UiAspectRatio,
  tier: ResolutionTier
): { apiAspectRatio: ApiAspectRatio; width: 720 | 1080 | 1280 | 1920; height: 720 | 1080 | 1280 | 1920 } {
  const apiAspectRatio: ApiAspectRatio = uiAspect === "4:5" ? "9:16" : uiAspect;
  if (apiAspectRatio === "16:9") {
    return tier === "1080p"
      ? { apiAspectRatio, width: 1920, height: 1080 }
      : { apiAspectRatio, width: 1280, height: 720 };
  }
  if (apiAspectRatio === "1:1") {
    return tier === "1080p"
      ? { apiAspectRatio, width: 1080, height: 1080 }
      : { apiAspectRatio, width: 720, height: 720 };
  }
  return tier === "1080p"
    ? { apiAspectRatio, width: 1080, height: 1920 }
    : { apiAspectRatio, width: 720, height: 1280 };
}

export function combineBriefAndGoals(brief: string, goalNotes: string): string {
  const b = brief.trim();
  const g = goalNotes.trim();
  if (!b && !g) return "";
  if (b && g) return `${b}\n\nGoal & notes: ${g}`.slice(0, 5000);
  return (b || g).slice(0, 5000);
}

export function buildCreateVideoPayload(
  state: CreateVideoFormState,
  opts?: {
    hasDraftAssets?: boolean;
    quoteId?: string;
    quoteHash?: string;
  }
): CreateVideoSubmission {
  const { apiAspectRatio, width, height } = resolveRenderDimensions(state.aspectRatio, state.resolutionTier);
  const combinedBrief = combineBriefAndGoals(state.brief, state.goalNotes);
  const hasCast = Object.keys(state.speakerCast).length > 0;
  const cleanTopic = state.topic.trim();
  const cleanTitle = state.title.trim();
  const cleanGenre = state.genre.trim();
  const cleanAudience = state.audience.trim();
  const cleanLanguage = state.language.trim() || "en";
  const cleanRegion = /^[A-Z]{2}$/.test(state.region.trim().toUpperCase())
    ? state.region.trim().toUpperCase()
    : "US";

  const isRecommended = state.productionMode === "recommended";
  const longProgram = state.productionProfile?.kind === "long";
  const recordingShort = state.productionProfile?.kind === "short" && Boolean(state.productionProfile.cleared_asset_hashes?.length);
  const managedGraph = longProgram || recordingShort;
  const effectiveEngine: "langgraph_v1" | "legacy" = isRecommended || managedGraph ? "langgraph_v1" : state.workflowEngine;

  const stage1Provider = isRecommended ? "auto" : state.stage1Provider || "auto";
  const stage1Model = isRecommended || stage1Provider === "auto" ? undefined : state.stage1Model.trim() || undefined;
  const stage1Effort =
    isRecommended || stage1Provider === "auto" || !state.stage1ReasoningEffort
      ? undefined
      : state.stage1ReasoningEffort;
  const stage1Tier =
    isRecommended || stage1Provider === "auto" || !state.stage1ServiceTier
      ? undefined
      : state.stage1ServiceTier;
  const sourceBudgetNum = !isRecommended && state.stage1SourceBudget.trim()
    ? Number(state.stage1SourceBudget)
    : undefined;

  const stage2Provider = isRecommended ? "auto" : state.stage2Provider || "auto";
  const stage2Model = isRecommended || stage2Provider === "auto" ? undefined : state.stage2Model.trim() || undefined;
  const stage2SupportsEffort =
    !isRecommended &&
    ["openai_agents", "claude_managed", "self_managed_openai"].includes(stage2Provider) &&
    Boolean(stage2Model) &&
    Boolean(state.stage2ReasoningEffort);
  const stage2Effort = stage2SupportsEffort ? (state.stage2ReasoningEffort as CodingEffort) : undefined;
  const stage2ExecutionMode = isRecommended || managedGraph
    ? "hybrid"
    : state.stage2ExecutionMode === "self_hosted" && !["auto", "self_managed_openai"].includes(stage2Provider)
      ? "hybrid"
      : state.stage2ExecutionMode;

  const builtPolicy: AgentModelPolicy = {};
  if (!isRecommended && effectiveEngine === "langgraph_v1") {
    for (const { key } of SPECIALIST_ROLES) {
      const entry = state.agentModelPolicy[key];
      if (!entry) continue;
      const prov = entry.provider || "auto";
      const mod = entry.model.trim() || undefined;
      const eff = entry.reasoning_effort.trim() || undefined;
      const maxCostUsd = entry.max_cost_usd.trim() ? Number(entry.max_cost_usd) : undefined;
      const maxRetries = entry.max_retries.trim() ? Number(entry.max_retries) : undefined;
      const timeoutSec = entry.timeout_seconds.trim() ? Number(entry.timeout_seconds) : undefined;
      const hasOverride =
        prov !== "auto" ||
        Boolean(mod) ||
        Boolean(eff) ||
        (maxCostUsd !== undefined && Number.isFinite(maxCostUsd)) ||
        (maxRetries !== undefined && Number.isFinite(maxRetries) && maxRetries !== 2) ||
        (timeoutSec !== undefined && Number.isFinite(timeoutSec) && timeoutSec !== 180);
      if (hasOverride) {
        const overrideObj: AgentModelOverride = {
          provider: prov,
          ...(mod ? { model: mod } : {}),
          ...(eff ? { reasoning_effort: eff as AgentModelOverride["reasoning_effort"] } : {}),
          ...(maxCostUsd !== undefined && Number.isFinite(maxCostUsd) ? { max_cost_usd: maxCostUsd } : {}),
        };
        if (maxRetries !== undefined && Number.isFinite(maxRetries)) {
          (overrideObj as AgentModelOverride & { max_retries?: number }).max_retries = maxRetries;
        }
        if (timeoutSec !== undefined && Number.isFinite(timeoutSec)) {
          (overrideObj as AgentModelOverride & { timeout_seconds?: number }).timeout_seconds = timeoutSec;
        }
        builtPolicy[key] = overrideObj;
      }
    }
  }

  const execution: ExecutionFeatures =
    effectiveEngine === "langgraph_v1"
      ? {
          workflow_engine: "langgraph_v1",
          multi_agent_stage1: isRecommended || managedGraph ? true : state.multiAgentStage1,
          reference_vision: state.referenceVision,
          reference_video_frames: isRecommended ? false : state.referenceVideoFrames,
          scene_parallel: isRecommended || managedGraph ? false : state.sceneParallel,
          ...(state.scriptReview && !isRecommended ? { script_review: true } : {}),
          creative_critic: isRecommended ? false : state.creativeCritic,
          agent_editor: isRecommended ? false : state.agentEditor,
          max_repair_cycles: isRecommended ? 1 : state.maxRepairCycles,
          ...(state.creativeProduction2 || managedGraph
            ? {
                graph_version: "3.0.0" as const,
                quality_preset: state.qualityPreset,
                mode: state.creativeMode,
                concepts: state.qualityPreset === "fast" ? 1 : state.conceptCount,
                max_turns: state.maxTurns,
                ...(longProgram ? { required_runtime: state.requiredRuntime === "manim" || state.requiredRuntime === "remotion"
                  ? state.requiredRuntime : "web_canvas" as const } : state.requiredRuntime !== "auto" ? { required_runtime: state.requiredRuntime } : {}),
                ...(state.nativeReview ? { av_evaluator: {
                  provider: "gemini" as const, model: "gemini-3.5-flash-lite", authorized: true,
                } } : {}),
              }
            : {}),
        }
      : {
          workflow_engine: "legacy",
        };

  const presetSpec = PRESET_SPECS[state.preset];
  const normalizedTargets: ProductionTargetInput[] = state.targets.map((t) => ({
    platform: t.platform,
    surface: t.surface,
    ...(t.profile_id ? { profile_id: t.profile_id } : {}),
    account_id: t.export_only ? null : (t.account_id ?? null),
    export_only: Boolean(t.export_only),
  }));

  const payload: CreateVideoSubmission = {
    schema_version: "1.0.0",
    entry_mode: "manual",
    ...(state.projectId ? { project_id: state.projectId } : {}),
    ...(state.draftId && (opts?.hasDraftAssets || (!state.projectId && state.referenceAssetIds.length > 0))
      ? { draft_id: state.draftId }
      : {}),
    ...(cleanTitle ? { title: cleanTitle } : {}),
    ...(state.referenceAssetIds.length > 0 ? { reference_asset_ids: state.referenceAssetIds.slice(0, 8) } : {}),
    ...(state.referenceVision ? { reference_vision: true } : {}),
    ...(!isRecommended && state.skillIds.length > 0 ? { skill_ids: state.skillIds.slice(0, 4) } : {}),
    ...(cleanTopic ? { topic: cleanTopic } : {}),
    ...(state.discoverySelection && state.discoverySelection.topic === cleanTopic
      ? { discovery_selection: { operation_id: state.discoverySelection.operationId, candidate_id: state.discoverySelection.candidateId } }
      : {}),
    ...(combinedBrief ? { brief: combinedBrief } : {}),
    genre: cleanGenre || "educational",
    style_id: state.styleId || "motion_graphics",
    ...(cleanAudience ? { audience: cleanAudience } : {}),
    language: cleanLanguage,
    region: cleanRegion,
    ...(state.voiceConfig?.voice_id || state.templateVoiceId
      ? { voice_id: state.voiceConfig?.voice_id || state.templateVoiceId }
      : {}),
    ...(state.voiceConfig ? { voice_config: state.voiceConfig } : {}),
    ...(hasCast ? { speaker_cast: state.speakerCast } : {}),
    ...(state.productionProfile ? {production_profile: state.productionProfile} : {}),
    target_duration_seconds: Math.round(state.targetDurationSeconds || 45),
    aspect_ratio: apiAspectRatio,
    ...(normalizedTargets.length > 0 ? { targets: normalizedTargets } : {}),
    ...(opts?.quoteId && opts?.quoteHash ? { quote_id: opts.quoteId, quote_hash: opts.quoteHash } : {}),
    stage1: {
      provider: stage1Provider,
      ...(stage1Model ? { model: stage1Model } : {}),
      ...(stage1Effort ? { reasoning_effort: stage1Effort } : {}),
      ...(stage1Tier ? { service_tier: stage1Tier } : {}),
      ...(sourceBudgetNum !== undefined && Number.isFinite(sourceBudgetNum)
        ? { source_budget: sourceBudgetNum }
        : {}),
    },
    stage2: {
      provider: stage2Provider,
      ...(stage2Model ? { model: stage2Model } : {}),
      ...(stage2Effort ? { reasoning_effort: stage2Effort } : {}),
      execution_mode: stage2ExecutionMode,
    },
    stage3: {
      approval_required: true,
      qa_provider: isRecommended ? "local" : state.qaProvider,
      destination_account_ids: isRecommended ? [] : state.destinationAccountIds,
    },
    generation: {
      preset: state.preset,
      priority: isRecommended ? 0 : state.priority,
      timeout_seconds: isRecommended ? 900 : state.timeoutSeconds,
      max_iterations: isRecommended ? 2 : state.maxIterations,
      max_cost: Number.isFinite(state.maxCost) && state.maxCost > 0 ? state.maxCost : presetSpec.defaultMaxCost,
      review_creative_plan: state.reviewCreativePlan,
      render: {
        width,
        height,
        fps: isRecommended ? presetSpec.fps : state.fps,
        codec: "h264",
        concurrency: isRecommended ? presetSpec.concurrency : state.concurrency,
        crf: isRecommended ? presetSpec.crf : state.crf,
        narration: isRecommended ? true : state.narration,
        caption: isRecommended ? true : state.caption,
        music: isRecommended ? "auto" : state.music,
      },
    },
    execution,
    ...(Object.keys(builtPolicy).length > 0 ? { agent_model_policy: builtPolicy } : {}),
  };

  return payload;
}

export function computePayloadSignature(payload: CreateVideoSubmission): string {
  return JSON.stringify(payload);
}

export function resolveEffectivePreview(
  state: CreateVideoFormState,
  providers: ProviderWithCapabilities[],
  modelPrefs: { stage1: { provider: string; model: string; reasoning_effort?: string | null } | null; stage2: { provider: string; model: string; reasoning_effort?: string | null } | null } | undefined,
  readiness?: WorkflowReadinessSummary
): {
  stage1Provider: string;
  stage1Label: string;
  stage1Model: string;
  stage1Effort: string | null;
  stage2Provider: string;
  stage2Label: string;
  stage2Model: string;
  stage2Effort: string | null;
  engineLabel: string;
  budgetSummary: string;
  readyToCreate: boolean;
} {
  const usable = new Set(["ready", "untested"]);
  const s1Choice = state.productionMode === "recommended" ? "auto" : state.stage1Provider;
  const s2Choice = state.productionMode === "recommended" ? "auto" : state.stage2Provider;

  const researchList = providers.filter((p) => p.stage === "research");
  const prodList = providers.filter((p) => p.stage === "production");

  let s1Prov = s1Choice;
  let s1Model = state.productionMode === "recommended" ? "" : state.stage1Model;
  let s1Effort: string | null = state.productionMode === "recommended" ? null : state.stage1ReasoningEffort || null;

  if (s1Prov === "auto") {
    if (modelPrefs?.stage1) {
      s1Prov = modelPrefs.stage1.provider;
      s1Model = modelPrefs.stage1.model;
      s1Effort = modelPrefs.stage1.reasoning_effort ?? null;
    } else {
      const readyFirst = researchList.find((p) => usable.has(p.status.toLowerCase())) ?? researchList[0];
      s1Prov = readyFirst?.provider_id ?? "openai";
      s1Model = readyFirst?.limits?.default_model ?? "gpt-5.4-mini";
    }
  } else {
    const match = researchList.find((p) => p.provider_id === s1Prov);
    if (!s1Model) {
      if (modelPrefs?.stage1?.provider === s1Prov) {
        s1Model = modelPrefs.stage1.model;
        s1Effort = s1Effort ?? modelPrefs.stage1.reasoning_effort ?? null;
      } else {
        s1Model = match?.limits?.default_model ?? "Provider default";
      }
    }
  }

  let s2Prov = s2Choice;
  let s2Model = state.productionMode === "recommended" ? "" : state.stage2Model;
  let s2Effort: string | null = state.productionMode === "recommended" ? null : state.stage2ReasoningEffort || null;

  if (s2Prov === "auto") {
    if (modelPrefs?.stage2) {
      s2Prov = modelPrefs.stage2.provider;
      s2Model = modelPrefs.stage2.model;
      s2Effort = modelPrefs.stage2.reasoning_effort ?? null;
    } else {
      const readyFirst = prodList.find((p) => usable.has(p.status.toLowerCase())) ?? prodList[0];
      s2Prov = readyFirst?.provider_id ?? "openai_agents";
      s2Model = readyFirst?.limits?.default_model ?? "gpt-6-sol";
    }
  } else {
    const match = prodList.find((p) => p.provider_id === s2Prov);
    if (!s2Model) {
      if (modelPrefs?.stage2?.provider === s2Prov) {
        s2Model = modelPrefs.stage2.model;
        s2Effort = s2Effort ?? modelPrefs.stage2.reasoning_effort ?? null;
      } else {
        s2Model = match?.limits?.default_model ?? "Provider default";
      }
    }
  }

  const s1Meta = researchList.find((p) => p.provider_id === s1Prov);
  const s2Meta = prodList.find((p) => p.provider_id === s2Prov);

  const engine = state.productionMode === "recommended" || state.productionProfile?.kind === "long" ? "langgraph_v1" : state.workflowEngine;
  return {
    stage1Provider: s1Prov,
    stage1Label: s1Meta?.label ?? s1Prov,
    stage1Model: s1Model,
    stage1Effort: s1Effort,
    stage2Provider: s2Prov,
    stage2Label: s2Meta?.label ?? s2Prov,
    stage2Model: s2Model,
    stage2Effort: s2Effort,
    engineLabel:
      engine === "langgraph_v1"
        ? "LangGraph multi-agent team"
        : "Legacy single-pass pipeline",
    budgetSummary: `Max spend cap $${state.maxCost.toFixed(2)} USD · ${
      state.reviewCreativePlan ? "Pause for script approval + final human review" : "Final human review before publishing"
    }`,
    readyToCreate: readiness ? readiness.can_create_videos : true,
  };
}

export function getProviderModels(provider: Provider | undefined): string[] {
  if (!provider) return [];
  const effortModels = Object.keys(provider.limits?.model_reasoning_efforts ?? {});
  const listed = (provider.models ?? [])
    .map((m) => (typeof m === "string" ? m : m.id ?? m.model_id))
    .filter((id): id is string => Boolean(id));
  return [...new Set([...effortModels, ...listed])];
}

export function getSupportedEfforts(provider: ProviderWithCapabilities | undefined, model: string): string[] {
  if (!provider || !model) return [];
  const cap = provider.model_capabilities?.find((c) => c.model_id === model);
  if (cap?.supported_reasoning_efforts?.length) return cap.supported_reasoning_efforts;
  return provider.limits?.model_reasoning_efforts?.[model] ?? [];
}
