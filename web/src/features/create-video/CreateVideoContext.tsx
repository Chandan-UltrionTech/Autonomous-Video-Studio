import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import {
  ApiError,
  createIdempotencyKey,
  createOrResumeDraft,
  getDraft,
  getWorkflowReadiness,
  listProjectsPage,
  request,
  type Connection,
  type CreativeProject,
  type DraftSession,
  type Identity,
  type ModelPreferences,
  type PlatformProfile,
  type Preset,
  type ProductionPreset,
  type ProductionQuote,
  type Account,
  type Skill,
  type SkillsLibraryResponse,
  type SpeakerCastEntry,
  type Template,
  type VoiceConfiguration,
  type WorkflowReadinessSummary,
} from "../../lib/api-client";
import { hasCapability } from "../../lib/permissions";
import { queryKeys } from "../../lib/query-keys";
import {
  PRESET_SPECS,
  buildCreateVideoPayload,
  computePayloadSignature,
  createInitialFormState,
  resolveEffectivePreview,
  type CreateStepIndex,
  type CreateVideoFormState,
  type CreateVideoSubmission,
  type PreflightResult,
  type ProviderWithCapabilities,
  type SpecialistOverrideDraft,
  type SpecialistRoleKey,
  type UiAspectRatio,
} from "./types";

const DRAFT_STORAGE_PREFIX = "avs:create_draft:";
const SUBMIT_KEY_PREFIX = "avs:create_submit_key:";

function draftStorageKey(workspaceId: string): string {
  return `${DRAFT_STORAGE_PREFIX}${workspaceId}`;
}

function submitKeyStorageKey(workspaceId: string): string {
  return `${SUBMIT_KEY_PREFIX}${workspaceId}`;
}

function safeSessionRead<T>(key: string): T | null {
  try {
    const raw = sessionStorage.getItem(key);
    if (!raw) return null;
    return JSON.parse(raw) as T;
  } catch {
    return null;
  }
}

function safeSessionWrite(key: string, value: unknown): void {
  try {
    if (value === null || value === undefined) {
      sessionStorage.removeItem(key);
    } else {
      sessionStorage.setItem(key, JSON.stringify(value));
    }
  } catch {
    // Restricted storage contexts degrade gracefully to in-memory state.
  }
}

function sanitizePersistedDraft(raw: unknown): Partial<CreateVideoFormState> | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const r = raw as Record<string, unknown>;
  const safe: Partial<CreateVideoFormState> = {};

  if (typeof r.currentStep === "number" && [0, 1, 2, 3].includes(r.currentStep)) {
    safe.currentStep = r.currentStep as CreateStepIndex;
  }
  if (typeof r.completedUpTo === "number" && [0, 1, 2, 3].includes(r.completedUpTo)) {
    safe.completedUpTo = r.completedUpTo as CreateStepIndex;
  }
  if (r.ideaMode === "manual" || r.ideaMode === "discover") safe.ideaMode = r.ideaMode;
  if (typeof r.topic === "string") safe.topic = r.topic.slice(0, 240);
  if (r.discoverySelection && typeof r.discoverySelection === "object") {
    const selection = r.discoverySelection as Record<string, unknown>;
    if (typeof selection.operationId === "string" && /^[a-f0-9-]{36}$/.test(selection.operationId)
      && typeof selection.candidateId === "string" && /^[a-f0-9]{64}$/.test(selection.candidateId)
      && typeof selection.topic === "string" && selection.topic === safe.topic) {
      safe.discoverySelection = { operationId: selection.operationId, candidateId: selection.candidateId, topic: selection.topic };
    }
  }
  if (typeof r.brief === "string") safe.brief = r.brief.slice(0, 5000);
  if (typeof r.goalNotes === "string") safe.goalNotes = r.goalNotes.slice(0, 1500);
  if (typeof r.title === "string") safe.title = r.title.slice(0, 200);
  if (typeof r.genre === "string") safe.genre = r.genre.slice(0, 80);
  if (typeof r.projectId === "string") safe.projectId = r.projectId.slice(0, 64);
  if (typeof r.draftId === "string" || r.draftId === null) safe.draftId = r.draftId;
  if (typeof r.audience === "string") safe.audience = r.audience.slice(0, 240);
  if (typeof r.language === "string") safe.language = r.language.slice(0, 30);
  if (typeof r.region === "string") safe.region = r.region.slice(0, 4);

  if (typeof r.styleId === "string") safe.styleId = r.styleId;
  if (r.aspectRatio === "9:16" || r.aspectRatio === "16:9" || r.aspectRatio === "1:1" || r.aspectRatio === "4:5") {
    safe.aspectRatio = r.aspectRatio;
  }
  if (r.resolutionTier === "720p" || r.resolutionTier === "1080p") safe.resolutionTier = r.resolutionTier;
  if (r.productionProfile && typeof r.productionProfile === "object") {
    const profile = r.productionProfile as import("../../api").ProductionProfileSpec;
    if (profile.version !== "1.0.0" || !["short", "cut", "long"].includes(profile.kind)) return null;
    safe.productionProfile = profile;
  }
  if (typeof r.targetDurationSeconds === "number" && Number.isFinite(r.targetDurationSeconds)) {
    // Preserve profiled drafts verbatim so capability validation can flag an invalid duration.
    safe.targetDurationSeconds = safe.productionProfile ? r.targetDurationSeconds :
      Math.max(3, Math.min(180, Math.round(r.targetDurationSeconds)));
  }
  if (Array.isArray(r.referenceAssetIds)) {
    safe.referenceAssetIds = r.referenceAssetIds.filter((x): x is string => typeof x === "string").slice(0, 8);
  }
  if (typeof r.referenceVision === "boolean") safe.referenceVision = r.referenceVision;
  if (typeof r.templateVoiceId === "string") safe.templateVoiceId = r.templateVoiceId;
  if (r.voiceConfig && typeof r.voiceConfig === "object") {
    safe.voiceConfig = r.voiceConfig as VoiceConfiguration;
  }
  if (r.speakerCast && typeof r.speakerCast === "object" && !Array.isArray(r.speakerCast)) {
    safe.speakerCast = r.speakerCast as Record<string, SpeakerCastEntry>;
  }

  if (r.productionMode === "recommended" || r.productionMode === "customize") safe.productionMode = r.productionMode;
  if (r.preset === "fast" || r.preset === "balanced" || r.preset === "studio") safe.preset = r.preset;
  if (typeof r.stage1Provider === "string") safe.stage1Provider = r.stage1Provider;
  if (typeof r.stage1Model === "string") safe.stage1Model = r.stage1Model;
  if (typeof r.stage1ReasoningEffort === "string") {
    safe.stage1ReasoningEffort = r.stage1ReasoningEffort as CreateVideoFormState["stage1ReasoningEffort"];
  }
  if (typeof r.stage1ServiceTier === "string") {
    safe.stage1ServiceTier = r.stage1ServiceTier as CreateVideoFormState["stage1ServiceTier"];
  }
  if (typeof r.stage1SourceBudget === "string") safe.stage1SourceBudget = r.stage1SourceBudget;

  if (typeof r.stage2Provider === "string") safe.stage2Provider = r.stage2Provider;
  if (typeof r.stage2Model === "string") safe.stage2Model = r.stage2Model;
  if (typeof r.stage2ReasoningEffort === "string") {
    safe.stage2ReasoningEffort = r.stage2ReasoningEffort as CreateVideoFormState["stage2ReasoningEffort"];
  }
  if (
    r.stage2ExecutionMode === "hybrid" ||
    r.stage2ExecutionMode === "cloud" ||
    r.stage2ExecutionMode === "auto" ||
    r.stage2ExecutionMode === "self_hosted"
  ) {
    safe.stage2ExecutionMode = r.stage2ExecutionMode;
  }

  if (r.workflowEngine === "langgraph_v1" || r.workflowEngine === "legacy") safe.workflowEngine = r.workflowEngine;
  if (typeof r.multiAgentStage1 === "boolean") safe.multiAgentStage1 = r.multiAgentStage1;
  if (typeof r.creativeProduction2 === "boolean") safe.creativeProduction2 = r.creativeProduction2;
  if (r.creativeMode === "director" || r.creativeMode === "autonomous") safe.creativeMode = r.creativeMode;
  if (r.qualityPreset === "fast" || r.qualityPreset === "balanced" || r.qualityPreset === "studio" || r.qualityPreset === "custom") {
    safe.qualityPreset = r.qualityPreset;
  }
  if (typeof r.maxTurns === "number") safe.maxTurns = Math.max(1, Math.min(64, Math.trunc(r.maxTurns)));
  if (typeof r.conceptCount === "number") safe.conceptCount = Math.max(1, Math.min(5, Math.trunc(r.conceptCount)));
  if (r.requiredRuntime === "auto" || r.requiredRuntime === "manim" || r.requiredRuntime === "remotion" ||
      r.requiredRuntime === "web_canvas" || r.requiredRuntime === "python_frame" || r.requiredRuntime === "webgl_three_gsap") {
    safe.requiredRuntime = r.requiredRuntime;
  }
  if (typeof r.sceneParallel === "boolean") safe.sceneParallel = r.sceneParallel;
  if (typeof r.scriptReview === "boolean") safe.scriptReview = r.scriptReview;
  if (typeof r.creativeCritic === "boolean") safe.creativeCritic = r.creativeCritic;
  if (typeof r.agentEditor === "boolean") safe.agentEditor = r.agentEditor;
  if (typeof r.referenceVideoFrames === "boolean") safe.referenceVideoFrames = r.referenceVideoFrames;
  if (typeof r.maxRepairCycles === "number") safe.maxRepairCycles = Math.max(0, Math.min(3, r.maxRepairCycles));
  if (r.agentModelPolicy && typeof r.agentModelPolicy === "object") {
    safe.agentModelPolicy = r.agentModelPolicy as Partial<Record<SpecialistRoleKey, SpecialistOverrideDraft>>;
  }
  if (Array.isArray(r.skillIds)) {
    safe.skillIds = r.skillIds.filter((x): x is string => typeof x === "string").slice(0, 4);
  }
  if (typeof r.reviewCreativePlan === "boolean") safe.reviewCreativePlan = r.reviewCreativePlan;
  if (r.qaProvider === "local" || r.qaProvider === "auto") safe.qaProvider = r.qaProvider;
  if (Array.isArray(r.destinationAccountIds)) {
    safe.destinationAccountIds = r.destinationAccountIds.filter((x): x is string => typeof x === "string");
  }
  if (Array.isArray(r.targets)) {
    safe.targets = r.targets as CreateVideoFormState["targets"];
  }
  if (typeof r.maxCost === "number" && Number.isFinite(r.maxCost) && r.maxCost > 0) safe.maxCost = r.maxCost;
  if (typeof r.priority === "number") safe.priority = r.priority;
  if (typeof r.timeoutSeconds === "number") safe.timeoutSeconds = r.timeoutSeconds;
  if (typeof r.maxIterations === "number") safe.maxIterations = r.maxIterations;
  if (r.fps === 24 || r.fps === 30) safe.fps = r.fps;
  if (typeof r.crf === "number") safe.crf = r.crf;
  if (typeof r.concurrency === "number") safe.concurrency = r.concurrency;
  if (typeof r.narration === "boolean") safe.narration = r.narration;
  if (typeof r.caption === "boolean") safe.caption = r.caption;
  if (r.music === "auto" || r.music === "original" || r.music === "off") safe.music = r.music;

  return safe;
}

function formStateFromVideoConfig(
  video: Partial<CreateVideoSubmission>,
  base: CreateVideoFormState
): CreateVideoFormState {
  const aspect: UiAspectRatio =
    video.aspect_ratio === "16:9" || video.aspect_ratio === "1:1" || video.aspect_ratio === "9:16"
      ? video.aspect_ratio
      : base.aspectRatio;
  const width = video.generation?.render?.width ?? 720;
  const resolutionTier = width === 1080 || width === 1920 ? "1080p" : "720p";
  const preset: Preset = video.generation?.preset ?? base.preset;
  const presetSpec = PRESET_SPECS[preset];

  const policy: Partial<Record<SpecialistRoleKey, SpecialistOverrideDraft>> = {};
  if (video.agent_model_policy) {
    for (const [role, entry] of Object.entries(video.agent_model_policy)) {
      if (!entry) continue;
      policy[role as SpecialistRoleKey] = {
        provider: entry.provider ?? "auto",
        model: entry.model ?? "",
        reasoning_effort: entry.reasoning_effort ?? "",
        max_cost_usd: entry.max_cost_usd != null ? String(entry.max_cost_usd) : "",
        max_retries: "2",
        timeout_seconds: "180",
      };
    }
  }

  const hasCustomModels =
    Boolean(video.stage1?.provider && video.stage1.provider !== "auto") ||
    Boolean(video.stage2?.provider && video.stage2.provider !== "auto") ||
    Boolean(video.skill_ids?.length) ||
    Boolean(video.targets?.length) ||
    Boolean(Object.keys(policy).length);

  return {
    ...base,
    topic: video.topic ?? base.topic,
    discoverySelection: video.topic && video.discovery_selection ? {
      operationId: video.discovery_selection.operation_id,
      candidateId: video.discovery_selection.candidate_id,
      topic: video.topic,
    } : undefined,
    brief: video.brief ?? base.brief,
    title: video.title ?? base.title,
    genre: video.genre ?? base.genre,
    projectId: video.project_id ?? base.projectId,
    audience: video.audience ?? base.audience,
    language: video.language ?? base.language,
    region: video.region ?? base.region,
    styleId: video.style_id ?? base.styleId,
    aspectRatio: aspect,
    resolutionTier,
    productionProfile: video.production_profile,
    targetDurationSeconds: video.target_duration_seconds ?? base.targetDurationSeconds,
    referenceAssetIds: video.reference_asset_ids ?? base.referenceAssetIds,
    referenceVision: Boolean(video.reference_vision ?? video.execution?.reference_vision),
    templateVoiceId: video.voice_id ?? base.templateVoiceId,
    voiceConfig: video.voice_config ?? base.voiceConfig,
    speakerCast: video.speaker_cast ?? base.speakerCast,

    productionMode: hasCustomModels ? "customize" : base.productionMode,
    preset,
    stage1Provider: video.stage1?.provider ?? "auto",
    stage1Model: video.stage1?.model ?? "",
    stage1ReasoningEffort: video.stage1?.reasoning_effort ?? "",
    stage1ServiceTier: video.stage1?.service_tier ?? "",
    stage1SourceBudget: video.stage1?.source_budget != null ? String(video.stage1.source_budget) : "",

    stage2Provider: video.stage2?.provider ?? "auto",
    stage2Model: video.stage2?.model ?? "",
    stage2ReasoningEffort: video.stage2?.reasoning_effort ?? "",
    stage2ExecutionMode: video.stage2?.execution_mode ?? "hybrid",

    workflowEngine: video.execution?.workflow_engine ?? "langgraph_v1",
    creativeProduction2: video.execution?.graph_version === "3.0.0",
    creativeMode: video.execution?.mode ?? "autonomous",
    conceptCount: video.execution?.concepts ?? 3,
    qualityPreset: video.execution?.quality_preset ?? "balanced",
    maxTurns: video.execution?.max_turns ?? 6,
    requiredRuntime: video.execution?.required_runtime ?? "auto",
    nativeReview: false,
    multiAgentStage1: video.execution?.multi_agent_stage1 ?? true,
    sceneParallel: Boolean(video.execution?.scene_parallel),
    scriptReview: Boolean(video.execution?.script_review),
    creativeCritic: Boolean(video.execution?.creative_critic),
    agentEditor: Boolean(video.execution?.agent_editor),
    referenceVideoFrames: Boolean(video.execution?.reference_video_frames),
    maxRepairCycles: video.execution?.max_repair_cycles ?? 1,
    agentModelPolicy: policy,
    skillIds: video.skill_ids ?? [],

    reviewCreativePlan: Boolean(video.generation?.review_creative_plan),
    qaProvider: video.stage3?.qa_provider ?? "local",
    destinationAccountIds: video.stage3?.destination_account_ids ?? [],
    targets: video.targets ?? [],

    maxCost: video.generation?.max_cost ?? presetSpec.defaultMaxCost,
    priority: video.generation?.priority ?? 0,
    timeoutSeconds: video.generation?.timeout_seconds ?? 900,
    maxIterations: video.generation?.max_iterations ?? 2,
    fps: (video.generation?.render?.fps as 24 | 30) ?? presetSpec.fps,
    crf: video.generation?.render?.crf ?? presetSpec.crf,
    concurrency: video.generation?.render?.concurrency ?? presetSpec.concurrency,
    narration: video.generation?.render?.narration ?? true,
    caption: video.generation?.render?.caption ?? true,
    music: video.generation?.render?.music ?? "auto",
  };
}

export interface QuoteStateRecord {
  quote: ProductionQuote;
  signature: string;
  authorized: boolean;
  reservationId?: string;
  reservedUsd?: number;
}

export interface CreateVideoContextValue {
  identity: Identity | undefined;
  workspaceId: string;
  isAdmin: boolean;
  state: CreateVideoFormState;
  updateState: (patch: Partial<CreateVideoFormState> | ((prev: CreateVideoFormState) => CreateVideoFormState)) => void;
  setStep: (step: CreateStepIndex) => void;
  goToNextStep: () => boolean;
  goToPrevStep: () => void;
  applyPreset: (preset: Preset) => void;
  applySavedProductionPreset: (preset: ProductionPreset) => void;
  resetFormDraft: () => void;
  stepValidationError: string | null;
  clearStepValidationError: () => void;

  // Workspace resources
  providers: ProviderWithCapabilities[];
  providersLoading: boolean;
  providersError: unknown;
  connections: Connection[];
  readiness: WorkflowReadinessSummary | undefined;
  modelPreferences: ModelPreferences | undefined;
  templates: Template[];
  skills: Skill[];
  skillsLibrary: SkillsLibraryResponse | undefined;
  skillsLoading: boolean;
  platformProfiles: PlatformProfile[];
  publishAccounts: Account[];
  productionPresets: ProductionPreset[];
  speechProviders: ProviderWithCapabilities[];
  projects: CreativeProject[];
  selectedProject: CreativeProject | undefined;
  selectedProjectLoading: boolean;

  // Draft management
  draftSession: DraftSession | undefined;
  draftLoading: boolean;
  draftExpiredError: unknown;
  ensureDraft: () => Promise<DraftSession>;
  resetExpiredDraft: () => void;
  setDraftSessionData: (draft: DraftSession) => void;

  // Effective preview & payload
  basePayload: CreateVideoSubmission;
  currentSignature: string;
  effectivePreview: ReturnType<typeof resolveEffectivePreview>;

  // Preflight & Quote & Submit
  preflightData: PreflightResult | undefined;
  preflightStale: boolean;
  preflightPending: boolean;
  preflightError: unknown;
  runPreflight: () => Promise<void>;

  quoteRecord: QuoteStateRecord | null;
  quoteStale: boolean;
  quotePending: boolean;
  authorizePending: boolean;
  quoteError: unknown;
  generateQuote: () => Promise<void>;
  authorizeQuote: () => Promise<void>;

  submitPending: boolean;
  submitError: unknown;
  idempotencyKey: string;
  submitVideo: () => Promise<void>;
}

const CreateVideoContext = createContext<CreateVideoContextValue | null>(null);

export function CreateVideoProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams, setSearchParams] = useSearchParams();

  const urlProjectId = searchParams.get("project_id") ?? searchParams.get("project") ?? "";
  const reusedState = (location.state as { config?: Partial<CreateVideoSubmission> } | null)?.config;

  const meQuery = useQuery({
    queryKey: queryKeys.me(),
    queryFn: () => request<Identity>("/me"),
    retry: false,
  });

  const identity = meQuery.data;
  const workspaceId = identity?.workspace_id ?? "default";
  const isAdmin = hasCapability(identity, "admin");

  const [hydratedWorkspace, setHydratedWorkspace] = useState<string | null>(() => {
    const cachedMe = queryClient.getQueryData<Identity>(queryKeys.me());
    return cachedMe?.workspace_id ?? null;
  });

  const [state, setState] = useState<CreateVideoFormState>(() => {
    let base = createInitialFormState();
    const cachedMe = queryClient.getQueryData<Identity>(queryKeys.me());
    if (reusedState) {
      base = formStateFromVideoConfig(reusedState, base);
    } else if (cachedMe?.workspace_id) {
      const persisted = sanitizePersistedDraft(safeSessionRead(draftStorageKey(cachedMe.workspace_id)));
      if (persisted) {
        base = { ...base, ...persisted };
      }
    }
    if (urlProjectId) {
      base = { ...base, projectId: urlProjectId };
    }
    return base;
  });

  const [stepValidationError, setStepValidationError] = useState<string | null>(null);
  const appliedProjectDefaultsRef = useRef<string | null>(null);
  const dirtyFieldsRef = useRef<Set<string>>(new Set());

  // Hydrate when /me resolves asynchronously
  useEffect(() => {
    if (!identity?.workspace_id) return;
    if (hydratedWorkspace === identity.workspace_id) return;

    setHydratedWorkspace(identity.workspace_id);
    if (reusedState) return;
    const persisted = sanitizePersistedDraft(safeSessionRead(draftStorageKey(identity.workspace_id)));
    if (persisted) {
      setState((prev) => ({
        ...prev,
        ...persisted,
        ...(urlProjectId ? { projectId: urlProjectId } : {}),
      }));
    }
  }, [identity?.workspace_id, hydratedWorkspace, reusedState, urlProjectId]);

  // Persist non-secret form draft & draftId keyed per workspaceId
  useEffect(() => {
    if (!identity?.workspace_id || hydratedWorkspace !== identity.workspace_id) return;
    safeSessionWrite(draftStorageKey(identity.workspace_id), state);
  }, [state, identity?.workspace_id, hydratedWorkspace]);

  // Queries for capabilities, providers, connections, skills, speech, templates, profiles, projects
  const providersQuery = useQuery({
    queryKey: ["studio", "/providers"],
    queryFn: () => request<ProviderWithCapabilities[]>("/providers"),
  });

  const readinessQuery = useQuery({
    queryKey: queryKeys.readiness(workspaceId),
    queryFn: () => getWorkflowReadiness(),
  });

  const connectionsQuery = useQuery({
    queryKey: queryKeys.connections(),
    queryFn: () => request<Connection[]>("/connections"),
    enabled: isAdmin,
    retry: false,
  });

  const modelPrefsQuery = useQuery({
    queryKey: ["studio", "/model-preferences"],
    queryFn: () => request<ModelPreferences>("/model-preferences"),
  });

  const templatesQuery = useQuery({
    queryKey: queryKeys.styles(),
    queryFn: () => request<Template[]>("/templates"),
  });

  const skillsQuery = useQuery({
    queryKey: queryKeys.skills(),
    queryFn: () => request<Skill[]>("/skills"),
  });

  const skillsLibraryQuery = useQuery({
    queryKey: [...queryKeys.skillsRoot(), "library", state.projectId || "none"],
    queryFn: () =>
      request<SkillsLibraryResponse>(
        state.projectId ? `/skills/library?project_id=${encodeURIComponent(state.projectId)}` : "/skills/library"
      ),
  });

  const profilesQuery = useQuery({
    queryKey: ["studio", "/platform-profiles"],
    queryFn: () => request<PlatformProfile[]>("/platform-profiles"),
  });

  const accountsQuery = useQuery({
    queryKey: queryKeys.accounts(),
    queryFn: () => request<Account[]>("/publish-accounts"),
  });

  const presetsQuery = useQuery({
    queryKey: ["studio", "/production-presets"],
    queryFn: () => request<ProductionPreset[]>("/production-presets"),
  });

  const speechProvidersQuery = useQuery({
    queryKey: ["studio", "/speech/providers"],
    queryFn: () => request<ProviderWithCapabilities[]>("/speech/providers"),
  });

  const projectsQuery = useQuery({
    queryKey: queryKeys.projects({ limit: 40, offset: 0 }),
    queryFn: () => listProjectsPage({ limit: 40, offset: 0 }),
  });

  const selectedProjectQuery = useQuery({
    queryKey: queryKeys.project(state.projectId),
    queryFn: () => request<CreativeProject>(`/projects/${encodeURIComponent(state.projectId)}`),
    enabled: Boolean(state.projectId),
  });

  // Apply workspace speech defaults if user has no explicit voiceConfig yet
  const speechDefaultsQuery = useQuery({
    queryKey: ["studio", "/speech/defaults"],
    queryFn: () =>
      request<{ voice_config: VoiceConfiguration | null; speaker_cast: Record<string, SpeakerCastEntry> }>(
        "/speech/defaults"
      ),
  });

  useEffect(() => {
    const defaults = speechDefaultsQuery.data;
    if (!defaults) return;
    if (!dirtyFieldsRef.current.has("voiceConfig") && !state.voiceConfig && defaults.voice_config) {
      setState((prev) => ({
        ...prev,
        voiceConfig: prev.voiceConfig ?? defaults.voice_config,
        speakerCast:
          Object.keys(prev.speakerCast).length > 0 ? prev.speakerCast : defaults.speaker_cast ?? {},
      }));
    }
  }, [speechDefaultsQuery.data, state.voiceConfig]);

  // Apply project defaults when project is loaded & hasn't already been applied
  useEffect(() => {
    const proj = selectedProjectQuery.data;
    if (!proj || appliedProjectDefaultsRef.current === proj.id) return;
    appliedProjectDefaultsRef.current = proj.id;
    setState((prev) => ({
      ...prev,
      brief: !dirtyFieldsRef.current.has("brief") && !prev.brief ? proj.brief ?? "" : prev.brief,
      audience: !dirtyFieldsRef.current.has("audience") && !prev.audience ? proj.audience ?? "" : prev.audience,
      language: !dirtyFieldsRef.current.has("language") ? proj.language || prev.language : prev.language,
      styleId: !dirtyFieldsRef.current.has("styleId") ? proj.style_id || prev.styleId : prev.styleId,
      voiceConfig:
        !dirtyFieldsRef.current.has("voiceConfig") && !prev.voiceConfig && proj.voice_config
          ? proj.voice_config
          : prev.voiceConfig,
      speakerCast:
        !dirtyFieldsRef.current.has("speakerCast") &&
        Object.keys(prev.speakerCast).length === 0 &&
        proj.speaker_cast
          ? proj.speaker_cast
          : prev.speakerCast,
    }));
  }, [selectedProjectQuery.data]);

  // Draft query when draftId is present
  const [draftExpiredError, setDraftExpiredError] = useState<unknown>(null);
  const draftQuery = useQuery({
    queryKey: queryKeys.draft(state.draftId ?? "none"),
    queryFn: async () => {
      if (!state.draftId) return undefined;
      try {
        const res = await getDraft(state.draftId);
        setDraftExpiredError(null);
        return res;
      } catch (err) {
        if (err instanceof ApiError && (err.status === 410 || err.code === "DRAFT_EXPIRED" || err.status === 404)) {
          setDraftExpiredError(err);
        }
        throw err;
      }
    },
    enabled: Boolean(state.draftId),
    retry: false,
  });

  const draftCreationKeyRef = useRef<string | null>(null);
  const ensureDraft = useCallback(async (): Promise<DraftSession> => {
    if (state.draftId && draftQuery.data && !draftExpiredError) {
      return draftQuery.data;
    }
    if (!draftCreationKeyRef.current) {
      draftCreationKeyRef.current = createIdempotencyKey();
    }
    const created = await createOrResumeDraft(
      state.title.trim() || state.topic.trim() || undefined,
      draftCreationKeyRef.current
    );
    draftCreationKeyRef.current = null;
    setDraftExpiredError(null);
    queryClient.setQueryData(queryKeys.draft(created.id), created);
    setState((prev) => ({ ...prev, draftId: created.id }));
    return created;
  }, [state.draftId, state.title, state.topic, draftQuery.data, draftExpiredError, queryClient]);

  const resetExpiredDraft = useCallback(() => {
    const expiredAssetIds = new Set((draftQuery.data?.assets ?? []).map((a) => a.id));
    draftCreationKeyRef.current = null;
    setDraftExpiredError(null);
    setState((prev) => ({
      ...prev,
      draftId: null,
      referenceAssetIds: prev.referenceAssetIds.filter((id) => !expiredAssetIds.has(id)),
    }));
  }, [draftQuery.data?.assets]);

  const setDraftSessionData = useCallback(
    (draft: DraftSession) => {
      queryClient.setQueryData(queryKeys.draft(draft.id), draft);
    },
    [queryClient]
  );

  const updateState = useCallback(
    (patch: Partial<CreateVideoFormState> | ((prev: CreateVideoFormState) => CreateVideoFormState)) => {
      setStepValidationError(null);
      setState((prev) => {
        const next = typeof patch === "function" ? patch(prev) : { ...prev, ...patch };
        if (typeof patch === "object") {
          for (const k of Object.keys(patch)) {
            dirtyFieldsRef.current.add(k);
          }
          if ("projectId" in patch && patch.projectId !== prev.projectId) {
            appliedProjectDefaultsRef.current = null;
            // Sync URL search param only if it currently had project/project_id
            if (searchParams.has("project_id") || searchParams.has("project")) {
              const nextParams = new URLSearchParams(searchParams);
              if (patch.projectId) {
                nextParams.set("project_id", patch.projectId);
                nextParams.delete("project");
              } else {
                nextParams.delete("project_id");
                nextParams.delete("project");
              }
              setSearchParams(nextParams, { replace: true });
            }
          }
        }
        return next;
      });
    },
    [searchParams, setSearchParams]
  );

  const applyPreset = useCallback((preset: Preset) => {
    const spec = PRESET_SPECS[preset];
    dirtyFieldsRef.current.add("preset");
    setState((prev) => ({
      ...prev,
      preset,
      resolutionTier: preset === "studio" ? "1080p" : "720p",
      fps: spec.fps,
      crf: spec.crf,
      concurrency: spec.concurrency,
      maxCost: !dirtyFieldsRef.current.has("maxCost") ? spec.defaultMaxCost : prev.maxCost,
    }));
  }, []);

  const applySavedProductionPreset = useCallback((preset: ProductionPreset) => {
    setState((prev) => formStateFromVideoConfig(preset.video, prev));
  }, []);

  const capabilityQuery = useQuery({
    queryKey: ["production-profiles", identity?.workspace_id],
    enabled: Boolean(identity && state.productionProfile),
    queryFn: () => request<import("../../api").ProductionCapabilitiesResponse>("/production-profiles"),
  });
  const activeProfile = capabilityQuery.data?.profiles.find(p => p.kind === state.productionProfile?.kind);

  const validateStep = useCallback(
    (step: CreateStepIndex): string | null => {
      if (step === 0) {
        const hasTopic = state.topic.trim().length > 0;
        const hasBrief = state.brief.trim().length > 0 || state.goalNotes.trim().length > 0;
        const hasGenre = state.genre.trim().length > 0;
        if (!hasTopic && !hasBrief && !hasGenre) {
          return "Enter a topic, write a creative brief, or choose a genre for discovery.";
        }
        const regionTrimmed = state.region.trim().toUpperCase();
        if (regionTrimmed && !/^[A-Z]{2}$/.test(regionTrimmed)) {
          return "Use a two-letter uppercase region code such as US, IN, or GB.";
        }
        if (!state.language.trim()) {
          return "Specify a narration and script language (e.g. en).";
        }
      }
      if (step === 1) {
        if (state.productionProfile && (!activeProfile || activeProfile.profile_version !== state.productionProfile.version))
          return "Refresh the campaign profile before continuing.";
        const min = activeProfile?.duration_min_seconds ?? 3;
        const max = activeProfile?.duration_max_seconds ?? 180;
        if (!Number.isInteger(state.targetDurationSeconds) || state.targetDurationSeconds < min || state.targetDurationSeconds > max)
          return `Choose a whole number of seconds between ${min} and ${max}.`;
        if (activeProfile && activeProfile.aspect_ratio !== state.aspectRatio)
          return `Use ${activeProfile.aspect_ratio} for this campaign profile.`;
      }
      if (step === 2) {
        const managedGraph = state.productionProfile?.kind === "long" ||
          (state.productionProfile?.kind === "short" && Boolean(state.productionProfile.cleared_asset_hashes?.length));
        if (managedGraph && state.productionMode === "customize" &&
            !["auto", "openai_agents", "claude_managed"].includes(state.stage2Provider)) {
          return "Select Automatic, OpenAI Agents or Claude Managed for this campaign profile.";
        }
        if (!Number.isFinite(state.maxCost) || state.maxCost <= 0 || state.maxCost > 100) {
          return "Maximum job spend must be between $0.01 and $100.00 USD.";
        }
        if (
          state.productionMode === "customize" &&
          state.stage2ReasoningEffort &&
          (!["openai_agents", "claude_managed", "self_managed_openai"].includes(state.stage2Provider) ||
            !state.stage2Model.trim())
        ) {
          return "Select an explicit coding provider and model to set coding reasoning effort.";
        }
        if (
          state.productionMode === "customize" &&
          !managedGraph &&
          state.stage2ExecutionMode === "self_hosted" &&
          !["auto", "self_managed_openai"].includes(state.stage2Provider)
        ) {
          return "Self-hosted execution requires Self-Managed OpenAI or Auto provider.";
        }
      }
      return null;
    },
    [state, activeProfile]
  );

  const setStep = useCallback(
    (step: CreateStepIndex) => {
      if (step > state.currentStep) {
        const err = validateStep(state.currentStep);
        if (err) {
          setStepValidationError(err);
          return;
        }
      }
      setStepValidationError(null);
      setState((prev) => ({
        ...prev,
        currentStep: step,
        completedUpTo: Math.max(prev.completedUpTo, step) as CreateStepIndex,
      }));
    },
    [state.currentStep, validateStep]
  );

  const goToNextStep = useCallback((): boolean => {
    const err = validateStep(state.currentStep);
    if (err) {
      setStepValidationError(err);
      return false;
    }
    setStepValidationError(null);
    const nextStep = Math.min(3, state.currentStep + 1) as CreateStepIndex;
    setState((prev) => ({
      ...prev,
      currentStep: nextStep,
      completedUpTo: Math.max(prev.completedUpTo, nextStep) as CreateStepIndex,
    }));
    return true;
  }, [state.currentStep, validateStep]);

  const goToPrevStep = useCallback(() => {
    setStepValidationError(null);
    setState((prev) => ({
      ...prev,
      currentStep: Math.max(0, prev.currentStep - 1) as CreateStepIndex,
    }));
  }, []);

  const draftAssets = draftQuery.data?.assets ?? [];
  const hasDraftAssets = useMemo(() => {
    if (!state.draftId) return false;
    const draftIds = new Set(draftAssets.map((a) => a.id));
    return state.referenceAssetIds.some((id) => draftIds.has(id));
  }, [state.draftId, draftAssets, state.referenceAssetIds]);

  const basePayload = useMemo(
    () => buildCreateVideoPayload(state, { hasDraftAssets }),
    [state, hasDraftAssets]
  );
  const currentSignature = useMemo(() => computePayloadSignature(basePayload), [basePayload]);

  // Preflight state
  const [preflightRecord, setPreflightRecord] = useState<{
    result: PreflightResult;
    signature: string;
  } | null>(null);
  const preflightMutation = useMutation({
    mutationFn: async ({ body, signature }: { body: CreateVideoSubmission; signature: string }) => ({
      result: await request<PreflightResult>("/videos/preflight", { method: "POST", body }),
      signature,
    }),
    onSuccess: (data) => {
      setPreflightRecord(data);
    },
  });

  const runPreflight = useCallback(async () => {
    await preflightMutation.mutateAsync({ body: basePayload, signature: currentSignature });
  }, [basePayload, currentSignature, preflightMutation]);

  const preflightStale = Boolean(preflightRecord && preflightRecord.signature !== currentSignature);

  // Quote & authorization state
  const [quoteRecord, setQuoteRecord] = useState<QuoteStateRecord | null>(null);
  const [quoteRejectedByServer, setQuoteRejectedByServer] = useState(false);
  const quoteAuthKeysRef = useRef<Map<string, string>>(new Map());

  const quoteMutation = useMutation({
    mutationFn: async ({ body, signature }: { body: CreateVideoSubmission; signature: string }) => {
      const result = await request<ProductionQuote>("/production-quotes", {
        method: "POST",
        body: { ...body, ceiling_usd: body.generation.max_cost },
      });
      return { quote: result, signature };
    },
    onSuccess: ({ quote, signature }) => {
      setQuoteRejectedByServer(false);
      setQuoteRecord({
        quote,
        signature,
        authorized: quote.authorization_status === "authorized",
      });
    },
  });

  const authorizeMutation = useMutation({
    mutationFn: async (quote: ProductionQuote) => {
      let authKey = quoteAuthKeysRef.current.get(quote.id);
      if (!authKey) {
        authKey = createIdempotencyKey();
        quoteAuthKeysRef.current.set(quote.id, authKey);
      }
      return request<ProductionQuote & { reservation_id?: string; reserved_usd?: number }>(
        `/production-quotes/${encodeURIComponent(quote.id)}/authorize`,
        {
          method: "POST",
          idempotencyKey: authKey,
        }
      );
    },
    onSuccess: (updated) => {
      setQuoteRejectedByServer(false);
      setQuoteRecord((prev) =>
        prev && prev.quote.id === updated.id
          ? {
              ...prev,
              quote: updated,
              authorized: updated.authorization_status === "authorized" || Boolean(updated.reservation_id),
              reservationId: updated.reservation_id,
              reservedUsd: updated.reserved_usd,
            }
          : prev
      );
    },
  });

  const quoteExpired = useMemo(() => {
    if (!quoteRecord) return false;
    const ms = Date.parse(quoteRecord.quote.expires_at);
    return Number.isFinite(ms) && ms <= Date.now();
  }, [quoteRecord]);

  const quoteStale = Boolean(
    quoteRecord &&
      (quoteRecord.signature !== currentSignature || quoteRejectedByServer || quoteExpired)
  );

  const generateQuote = useCallback(async () => {
    await quoteMutation.mutateAsync({ body: basePayload, signature: currentSignature });
  }, [basePayload, currentSignature, quoteMutation]);

  const authorizeQuote = useCallback(async () => {
    if (!quoteRecord || quoteStale) return;
    await authorizeMutation.mutateAsync(quoteRecord.quote);
  }, [quoteRecord, quoteStale, authorizeMutation]);

  // Idempotent submission key: ONLY regenerated when submission payload changes or after a completed submission
  const activeQuote = quoteRecord && !quoteStale ? quoteRecord.quote : null;
  const submissionPayload: CreateVideoSubmission = useMemo(
    () =>
      activeQuote
        ? { ...basePayload, quote_id: activeQuote.id, quote_hash: activeQuote.quote_hash }
        : basePayload,
    [basePayload, activeQuote]
  );
  const submissionSignature = useMemo(
    () => computePayloadSignature(submissionPayload),
    [submissionPayload]
  );

  const submitKeyRef = useRef<{ signature: string; key: string } | null>(
    safeSessionRead<{ signature: string; key: string }>(submitKeyStorageKey(workspaceId))
  );

  const idempotencyKey = useMemo(() => {
    if (submitKeyRef.current?.signature === submissionSignature) {
      return submitKeyRef.current.key;
    }
    const nextKey = createIdempotencyKey();
    const record = { signature: submissionSignature, key: nextKey };
    submitKeyRef.current = record;
    safeSessionWrite(submitKeyStorageKey(workspaceId), record);
    return nextKey;
  }, [submissionSignature, workspaceId]);

  const submitMutation = useMutation({
    mutationFn: async ({ body, key }: { body: CreateVideoSubmission; key: string }) =>
      request<{ job_id: string; project_id?: string | null; display_title?: string; status?: string }>("/videos", {
        method: "POST",
        body,
        idempotencyKey: key,
      }),
    onSuccess: (res) => {
      safeSessionWrite(draftStorageKey(workspaceId), null);
      safeSessionWrite(submitKeyStorageKey(workspaceId), null);
      submitKeyRef.current = null;
      void queryClient.invalidateQueries({ queryKey: queryKeys.videosRoot() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.home(workspaceId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.projectsRoot() });
      navigate(`/videos/${encodeURIComponent(res.job_id)}`);
    },
    onError: (err) => {
      if (err instanceof ApiError && err.code?.startsWith("QUOTE_")) {
        setQuoteRejectedByServer(true);
      }
    },
  });

  const submitVideo = useCallback(async () => {
    if (submitMutation.isPending) return;
    const step0Err = validateStep(0);
    if (step0Err) {
      setStepValidationError(step0Err);
      return;
    }
    const formatError = validateStep(1);
    if (formatError || (activeProfile && !activeProfile.execution_available)) {
      setStepValidationError(formatError || activeProfile?.unavailable_reason || "This profile is draft-only.");
      return;
    }
    const step2Err = validateStep(2);
    if (step2Err) {
      setStepValidationError(step2Err);
      return;
    }
    if (quoteStale) {
      setStepValidationError(
        "Your production settings changed after the quote was calculated. Recalculate your cost quote before creating."
      );
      return;
    }
    setStepValidationError(null);
    await submitMutation.mutateAsync({ body: submissionPayload, key: idempotencyKey });
  }, [submitMutation, activeProfile, validateStep, quoteStale, submissionPayload, idempotencyKey]);

  const resetFormDraft = useCallback(() => {
    dirtyFieldsRef.current.clear();
    appliedProjectDefaultsRef.current = null;
    safeSessionWrite(draftStorageKey(workspaceId), null);
    safeSessionWrite(submitKeyStorageKey(workspaceId), null);
    submitKeyRef.current = null;
    setQuoteRecord(null);
    setPreflightRecord(null);
    setStepValidationError(null);
    setState(createInitialFormState());
  }, [workspaceId]);

  const providers = providersQuery.data ?? [];
  const effectivePreview = useMemo(
    () => resolveEffectivePreview(state, providers, modelPrefsQuery.data, readinessQuery.data),
    [state, providers, modelPrefsQuery.data, readinessQuery.data]
  );

  const value: CreateVideoContextValue = {
    identity,
    workspaceId,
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
    clearStepValidationError: () => setStepValidationError(null),

    providers,
    providersLoading: providersQuery.isLoading,
    providersError: providersQuery.error,
    connections: connectionsQuery.data ?? [],
    readiness: readinessQuery.data,
    modelPreferences: modelPrefsQuery.data,
    templates: templatesQuery.data ?? [],
    skills: skillsQuery.data ?? [],
    skillsLibrary: skillsLibraryQuery.data,
    skillsLoading: skillsQuery.isLoading,
    platformProfiles: profilesQuery.data ?? [],
    publishAccounts: accountsQuery.data ?? [],
    productionPresets: presetsQuery.data ?? [],
    speechProviders: speechProvidersQuery.data ?? [],
    projects: projectsQuery.data?.data ?? [],
    selectedProject: selectedProjectQuery.data,
    selectedProjectLoading: selectedProjectQuery.isLoading,

    draftSession: draftQuery.data,
    draftLoading: draftQuery.isLoading,
    draftExpiredError,
    ensureDraft,
    resetExpiredDraft,
    setDraftSessionData,

    basePayload,
    currentSignature,
    effectivePreview,

    preflightData: preflightRecord?.result,
    preflightStale,
    preflightPending: preflightMutation.isPending,
    preflightError: preflightMutation.error,
    runPreflight,

    quoteRecord,
    quoteStale,
    quotePending: quoteMutation.isPending,
    authorizePending: authorizeMutation.isPending,
    quoteError: quoteMutation.error || authorizeMutation.error,
    generateQuote,
    authorizeQuote,

    submitPending: submitMutation.isPending,
    submitError: submitMutation.error,
    idempotencyKey,
    submitVideo,
  };

  return <CreateVideoContext.Provider value={value}>{children}</CreateVideoContext.Provider>;
}

export function useCreateVideo(): CreateVideoContextValue {
  const ctx = useContext(CreateVideoContext);
  if (!ctx) {
    throw new Error("useCreateVideo must be used inside CreateVideoProvider");
  }
  return ctx;
}
