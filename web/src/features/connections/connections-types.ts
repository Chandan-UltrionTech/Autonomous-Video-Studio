import type {
  AgentModelPolicy,
  ModelPreferences,
  Provider,
  SpeakerCastEntry,
  VoiceConfiguration,
} from "../../lib/api-client";
import { presentProviderStatus, type DomainStatusPresentation } from "../../lib/status-presentation";

export interface ModelCapabilityItem {
  provider_id: string;
  model_id: string;
  stage: string;
  supports_managed_coding: boolean;
  supported_reasoning_efforts: string[];
  supported_environments: string[];
  supports_artifacts: boolean;
  supports_session_resumption: boolean;
  usage_reporting: string;
  billing_precision: string;
  supported_service_tiers: string[];
  capability_verification_status: string;
  entitlement_status: string;
  documentation_url?: string;
  last_verified_at?: string | null;
}

export type EnrichedProvider = Provider & {
  connection_id?: string | null;
  capability_registry_version?: string;
  model_capabilities?: ModelCapabilityItem[];
  probed_models?: string[];
  auth_type?: string;
  error_code?: string;
};

export interface WorkspaceSettings {
  paused: boolean;
  max_concurrent_jobs: number;
  max_daily_spend: number;
  session_budget_warning_percent?: number;
  dual_approval: boolean;
  model_preferences?: ModelPreferences;
  default_workflow_engine?: "legacy" | "langgraph_v1";
  agent_model_policy?: AgentModelPolicy | null;
  speech_defaults?: VoiceConfiguration | null;
  speaker_cast_defaults?: Record<string, SpeakerCastEntry>;
  allow_voice_cloning?: boolean;
}

export interface AgentCapabilitiesResponse {
  specialists: Array<{
    agent_id: string;
    role_title?: string;
    description?: string;
    default_stage?: string;
  }>;
  skills: Array<{ id: string; name: string }>;
  providers: Record<string, unknown>;
}

export type ProviderTabCategory = "research" | "production" | "speech" | "publish" | "video_generation";

export type CredentialFieldKey =
  | "api_key"
  | "auth_token"
  | "agent_id"
  | "environment_id"
  | "workspace_id"
  | "project_id"
  | "organization"
  | "region"
  | "endpoint_url"
  | "api_version"
  | "model";

export interface CredentialFieldSpec {
  key: CredentialFieldKey;
  label: string;
  kind: "secret" | "text" | "url";
  required?: boolean;
  placeholder?: string;
  helper?: string;
  pattern?: string;
}

export interface ProviderMetaInfo {
  role: string;
  setupSteps: string[];
  fields: CredentialFieldSpec[];
  oauthPlatform?: "youtube" | "instagram";
  noCredentialsNeeded?: boolean;
}

export function getProviderCategory(provider: Provider): ProviderTabCategory {
  const stage = String(provider.stage).toLowerCase();
  if (stage === "research") return "research";
  if (stage === "production") return "production";
  if (stage === "speech") return "speech";
  if (stage === "publish") return "publish";
  if (stage === "video_generation") return "video_generation";
  return "research";
}

export function normalizeProviderStatus(rawStatus?: string | null): string {
  const s = (rawStatus ?? "").trim().toLowerCase();
  if (s === "ready") return "ready";
  if (s === "untested") return "untested";
  if (s === "configured") return "configured";
  if (s === "missing_permission" || s === "invalid_credentials" || s === "failed") return "failed";
  if (s === "billing_required" || s === "rate_limited" || s === "degraded") return "degraded";
  if (s === "unsupported") return "unsupported";
  return "not_configured";
}

export function presentNormalizedProviderStatus(rawStatus?: string | null): DomainStatusPresentation {
  return presentProviderStatus(normalizeProviderStatus(rawStatus));
}

export function isProviderConnected(provider: Provider, hasConnectionRecord: boolean): boolean {
  const norm = normalizeProviderStatus(provider.status);
  if (norm === "unsupported") return false;
  if (hasConnectionRecord || provider.credential_source) return true;
  return norm === "ready" || norm === "untested" || norm === "configured" || norm === "degraded";
}

export function extractModelIds(provider: Provider): string[] {
  const ids = new Set<string>();
  if (provider.limits?.default_model) {
    ids.add(provider.limits.default_model);
  }
  if (provider.limits?.model_reasoning_efforts) {
    for (const modelId of Object.keys(provider.limits.model_reasoning_efforts)) {
      ids.add(modelId);
    }
  }
  for (const item of provider.models ?? []) {
    if (typeof item === "string" && item.trim()) {
      ids.add(item.trim());
    } else if (item && typeof item === "object") {
      const id = item.model_id || item.id;
      if (id) ids.add(id);
    }
  }
  const enriched = provider as EnrichedProvider;
  for (const mc of enriched.model_capabilities ?? []) {
    if (mc.model_id) ids.add(mc.model_id);
  }
  return [...ids];
}

export function extractCapabilityTags(provider: Provider): string[] {
  const supports = provider.supports ?? {};
  const tags: string[] = [];
  const mappings: Array<[string, string]> = [
    ["structured_output", "Structured JSON"],
    ["source_code_generation", "Scene codegen"],
    ["remote_sessions", "Managed sandbox"],
    ["self_managed", "Isolated local loop"],
    ["hybrid_render", "Hybrid render"],
    ["word_timing", "Word timings"],
    ["multi_speaker", "Multi-speaker"],
    ["voice_design", "Voice design"],
    ["custom_voices", "Custom voices"],
    ["ssml", "SSML"],
    ["file_generation", "WAV audio"],
    ["direct_video_generation", "Direct AI video"],
    ["resumable_upload", "Resumable upload"],
    ["reels_publish", "Reels publishing"],
    ["service_tier", "Service tiers"],
  ];
  for (const [key, label] of mappings) {
    if (supports[key] === true) {
      tags.push(label);
    }
  }
  if (provider.stage === "publish" && provider.status === "unsupported") {
    tags.push("Unavailable");
  }
  return tags.slice(0, 4);
}

const DEFAULT_API_KEY_FIELDS: CredentialFieldSpec[] = [
  {
    key: "api_key",
    label: "API key",
    kind: "secret",
    required: true,
    helper: "Stored encrypted at rest in your workspace; never shown again after saving.",
  },
  {
    key: "project_id",
    label: "Project ID",
    kind: "text",
    placeholder: "Optional workspace or cloud project identifier",
  },
  {
    key: "model",
    label: "Default model override",
    kind: "text",
    placeholder: "Leave blank to use Studio or AI defaults",
  },
];

export const PROVIDER_METADATA: Record<string, ProviderMetaInfo> = {
  openai: {
    role: "Structured research synthesis, fact-checking, and scene scriptwriting.",
    setupSteps: [
      "Create an OpenAI API key with Responses API permissions in your OpenAI dashboard.",
      "Optionally specify your Organization or Project ID for usage attribution.",
      "Save credentials, then click Verify connection to confirm live model visibility.",
    ],
    fields: [
      { key: "api_key", label: "OpenAI API key", kind: "secret", required: true },
      { key: "organization", label: "Organization ID", kind: "text", placeholder: "org-..." },
      { key: "project_id", label: "Project ID", kind: "text", placeholder: "proj_..." },
      { key: "model", label: "Preferred model", kind: "text", placeholder: "e.g. gpt-5.4-mini" },
    ],
  },
  anthropic: {
    role: "Structured research, script drafting, and creative planning via Claude Messages.",
    setupSteps: [
      "Generate an Anthropic API key in the Claude Console.",
      "Optionally enter an Anthropic Workspace ID if scoping access.",
      "Save credentials and run Verify connection to list accessible models.",
    ],
    fields: [
      { key: "api_key", label: "Anthropic API key", kind: "secret", required: true },
      { key: "workspace_id", label: "Workspace ID", kind: "text", placeholder: "Optional Anthropic workspace ID" },
      { key: "model", label: "Preferred model", kind: "text", placeholder: "e.g. claude-sonnet-5-5" },
    ],
  },
  gemini: {
    role: "Structured research, multimodal reference analysis, and creative writing.",
    setupSteps: [
      "Create a Gemini API key in Google AI Studio.",
      "Optionally record your Cloud Project ID and preferred region.",
      "Save credentials and click Verify connection.",
    ],
    fields: [
      { key: "api_key", label: "Gemini API key", kind: "secret", required: true },
      { key: "project_id", label: "Google Cloud project ID", kind: "text", placeholder: "Optional project ID" },
      { key: "region", label: "Region", kind: "text", placeholder: "e.g. us-central1" },
      { key: "model", label: "Preferred model", kind: "text", placeholder: "e.g. gemini-3.5-flash-lite" },
    ],
  },
  openai_agents: {
    role: "Managed cloud coding engine that authors bespoke animated scene codebases.",
    setupSteps: [
      "Provide an OpenAI API key enabled for Agents API sessions.",
      "Optionally bind an Organization or Project ID.",
      "Save credentials and verify read access; note full write verification occurs during a capped run.",
    ],
    fields: [
      { key: "api_key", label: "OpenAI API key", kind: "secret", required: true },
      { key: "organization", label: "Organization ID", kind: "text", placeholder: "org-..." },
      { key: "project_id", label: "Project ID", kind: "text", placeholder: "proj_..." },
      { key: "model", label: "Preferred coding model", kind: "text", placeholder: "e.g. gpt-6-sol" },
    ],
  },
  claude_managed: {
    role: "Managed Claude sandbox engine for deterministic video code authoring.",
    setupSteps: [
      "Create a single-agent Claude Managed Agent using a service account identity.",
      "Create a restricted cloud environment with limited networking and no external hosts or MCP servers.",
      "Enter your API key, Agent ID, and Environment ID, then verify access.",
    ],
    fields: [
      { key: "api_key", label: "Anthropic API key", kind: "secret", required: true },
      { key: "agent_id", label: "Agent ID", kind: "text", required: true, placeholder: "agent_..." },
      {
        key: "environment_id",
        label: "Restricted environment ID",
        kind: "text",
        required: true,
        placeholder: "env_...",
      },
      { key: "workspace_id", label: "Workspace ID", kind: "text", placeholder: "Optional Anthropic workspace ID" },
      { key: "model", label: "Preferred model", kind: "text", placeholder: "e.g. claude-sonnet-5-5" },
    ],
  },
  self_managed_openai: {
    role: "Controlled local tool-loop coding engine using your OpenAI key and worker renderer.",
    setupSteps: [
      "Enter an OpenAI API key authorized for Responses API tool calling.",
      "Save credentials and click Verify connection to confirm isolated coding model access.",
    ],
    fields: [
      { key: "api_key", label: "OpenAI API key", kind: "secret", required: true },
      { key: "organization", label: "Organization ID", kind: "text", placeholder: "org-..." },
      { key: "project_id", label: "Project ID", kind: "text", placeholder: "proj_..." },
      { key: "model", label: "Preferred model", kind: "text", placeholder: "e.g. gpt-5.4-mini" },
    ],
  },
  openai_realtime: {
    role: "Expressive low-latency narration using OpenAI Realtime voices.",
    setupSteps: [
      "If you already connected OpenAI Responses, you can test the shared key or supply a dedicated key.",
      "Click Verify connection to validate Realtime audio entitlement.",
    ],
    fields: [
      { key: "api_key", label: "OpenAI API key", kind: "secret", required: true },
      { key: "organization", label: "Organization ID", kind: "text", placeholder: "org-..." },
      { key: "model", label: "Preferred voice model", kind: "text", placeholder: "gpt-realtime-2.1-mini" },
    ],
  },
  elevenlabs: {
    role: "Studio-grade narration, word-level caption alignment, and voice design.",
    setupSteps: [
      "Create an ElevenLabs API key with Text-to-Speech and Voices read permissions.",
      "Save credentials and click Verify connection to discover available voices.",
    ],
    fields: [
      { key: "api_key", label: "ElevenLabs API key", kind: "secret", required: true },
      { key: "model", label: "Preferred speech model", kind: "text", placeholder: "e.g. eleven_multilingual_v2" },
    ],
  },
  gemini_tts: {
    role: "Single and native multi-speaker narration synthesis via Gemini TTS.",
    setupSteps: [
      "Provide a Gemini API key (or verify a shared Gemini key) enabled for speech models.",
      "Save credentials and verify access.",
    ],
    fields: [
      { key: "api_key", label: "Gemini API key", kind: "secret", required: true },
      { key: "project_id", label: "Project ID", kind: "text", placeholder: "Optional project ID" },
      { key: "model", label: "Preferred TTS model", kind: "text", placeholder: "gemini-2.5-flash-preview-tts" },
    ],
  },
  azure_speech: {
    role: "Enterprise neural TTS with SSML controls and regional Azure endpoints.",
    setupSteps: [
      "Copy your Azure AI Speech subscription key and exact region slug (e.g. eastus, centralindia).",
      "Save both fields and click Verify connection to fetch the neural voice catalog.",
    ],
    fields: [
      { key: "api_key", label: "Azure Speech key", kind: "secret", required: true },
      {
        key: "region",
        label: "Azure region",
        kind: "text",
        required: true,
        placeholder: "eastus",
        pattern: "^[a-z0-9-]{2,40}$",
        helper: "Lowercase Azure region identifier such as eastus, westeurope, or centralindia.",
      },
      { key: "model", label: "Preferred model", kind: "text", placeholder: "neural" },
    ],
  },
  cartesia: {
    role: "Fast natural voice synthesis with emotion and speaking-rate controls.",
    setupSteps: [
      "Create a Cartesia API key from your Cartesia dashboard.",
      "Optionally pin an API version date, then save and verify connection.",
    ],
    fields: [
      { key: "api_key", label: "Cartesia API key", kind: "secret", required: true },
      { key: "api_version", label: "API version", kind: "text", placeholder: "e.g. 2026-08-14" },
      { key: "model", label: "Preferred model", kind: "text", placeholder: "sonic-3.6" },
    ],
  },
  deepgram: {
    role: "Clear, fast English & multilingual narration via Deepgram Aura.",
    setupSteps: [
      "Generate a Deepgram API key with Aura TTS permissions.",
      "Save credentials and verify access.",
    ],
    fields: [
      { key: "api_key", label: "Deepgram API key", kind: "secret", required: true },
      { key: "model", label: "Preferred model", kind: "text", placeholder: "aura-2" },
    ],
  },
  self_hosted_kokoro: {
    role: "Self-hosted Kokoro-FastAPI narration endpoint on your allowlisted network.",
    setupSteps: [
      "Ensure the base URL is registered in STUDIO_SELF_HOSTED_TTS_ALLOWLIST on the server.",
      "Enter the endpoint base URL and optional local bearer token (never reuse a cloud API key).",
    ],
    fields: [
      {
        key: "endpoint_url",
        label: "Inference endpoint base URL",
        kind: "url",
        required: true,
        placeholder: "http://127.0.0.1:8880",
        helper: "Must match an entry in STUDIO_SELF_HOSTED_TTS_ALLOWLIST.",
      },
      {
        key: "auth_token",
        label: "Local bearer token",
        kind: "secret",
        helper: "Optional token for your private endpoint. Never reuse a cloud provider key.",
      },
      { key: "model", label: "Preferred model", kind: "text", placeholder: "kokoro" },
    ],
  },
  edge_tts: {
    role: "Free Microsoft Edge neural voices (Indian English, US, UK, Hindi) requiring no API key.",
    setupSteps: ["Edge Neural TTS runs inside the Studio worker with zero API fee. Select an en-IN, en-US, en-GB, or hi-IN neural voice in Step 2."],
    fields: [],
    noCredentialsNeeded: true,
  },
  local_system: {
    role: "Built-in offline fallback speech engine requiring no external keys.",
    setupSteps: ["Local system speech runs automatically inside the Studio worker with zero API cost."],
    fields: [],
    noCredentialsNeeded: true,
  },
  youtube: {
    role: "Publish Shorts and widescreen videos directly to an authorized YouTube channel.",
    setupSteps: [
      "Enable YouTube Data API v3 and create a Web application OAuth client in Google Cloud.",
      "Add the callback URL ending in /api/v1/publish-accounts/youtube/callback.",
      "Configure GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET on the backend, then connect below.",
    ],
    fields: [],
    oauthPlatform: "youtube",
  },
  instagram: {
    role: "Publish vertical 9:16 Reels directly to an eligible Business or Creator account.",
    setupSteps: [
      "Configure Instagram Login in the Meta App dashboard for Business or Creator accounts.",
      "Register the HTTPS callback URL ending in /api/v1/publish-accounts/instagram/callback.",
      "Set INSTAGRAM_APP_ID and INSTAGRAM_APP_SECRET on the backend, then connect below.",
    ],
    fields: [],
    oauthPlatform: "instagram",
  },
  gemini_omni: {
    role: "Optional direct video clip generation and editing for timeline B-roll and scenes.",
    setupSteps: [
      "Enter a Gemini API key authorized for Gemini Omni video generation models.",
      "Save credentials and verify model entitlement.",
    ],
    fields: [
      { key: "api_key", label: "Gemini API key", kind: "secret", required: true },
      { key: "project_id", label: "Project ID", kind: "text", placeholder: "Optional project ID" },
      { key: "region", label: "Region", kind: "text", placeholder: "e.g. us-central1" },
      { key: "model", label: "Preferred model", kind: "text", placeholder: "gemini-omni-1.2-flash" },
    ],
  },
  veo: {
    role: "Optional Google Veo generative video clips for hybrid timelines.",
    setupSteps: [
      "Provide a Gemini API key with Veo video generation access.",
      "Save credentials and verify model entitlement.",
    ],
    fields: [
      { key: "api_key", label: "Gemini API key", kind: "secret", required: true },
      { key: "project_id", label: "Project ID", kind: "text", placeholder: "Optional project ID" },
      { key: "region", label: "Region", kind: "text", placeholder: "e.g. us-central1" },
      { key: "model", label: "Preferred model", kind: "text", placeholder: "veo-3" },
    ],
  },
  runway: {
    role: "Optional Runway generative clips for hybrid scene authoring and AI edits.",
    setupSteps: [
      "Create a Runway API secret in your Runway developer workspace.",
      "Save credentials and verify model entitlement.",
    ],
    fields: [
      { key: "api_key", label: "Runway API secret", kind: "secret", required: true },
      { key: "api_version", label: "API version", kind: "text", placeholder: "2024-11-06" },
      { key: "model", label: "Preferred model", kind: "text", placeholder: "gen4_turbo" },
    ],
  },
};

export function getProviderMetaInfo(provider: Provider): ProviderMetaInfo {
  const found = PROVIDER_METADATA[provider.provider_id];
  if (found) return found;
  if (provider.stage === "publish") {
    return {
      role: provider.reason || "External publishing connector.",
      setupSteps: [provider.reason || "This connector is not enabled in the current environment."],
      fields: [],
    };
  }
  return {
    role: provider.reason || "Studio model or service provider.",
    setupSteps: ["Enter the required credentials for this provider and run Verify connection."],
    fields: provider.status.toLowerCase() === "unsupported" ? [] : DEFAULT_API_KEY_FIELDS,
  };
}
