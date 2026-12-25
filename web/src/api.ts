export type Identity = {
  id: string
  email: string
  workspace_id: string
  no_spend?: boolean
  spending_control?: { revision: number; expires_at: string | null }
  workspace_name: string
  roles: string[]
}

export type Provider = {
  provider_id: string
  stage: number | string
  label: string
  status: string
  reason?: string
  models: (string | { id?: string; model_id?: string; name?: string })[]
  supports?: Record<string, unknown>
  limits?: {
    default_model?: string
    model_reasoning_efforts?: Record<string, ResearchEffort[]>
    hardware_requirements?: string
    cost_disclaimer?: string
    allowlist_configured?: boolean
    allowlisted_origins?: string[]
  }
  credential_source?: 'workspace' | 'workspace_shared' | 'environment' | 'local' | null
  documentation_url?: string
  voices_count?: number
  quota?: Record<string, unknown>
  verification?: Record<string, boolean>
  last_verified_at?: string | null
}
export type SpeechModel = {
  model_id: string
  id?: string
  name: string
  provider_id: string
  languages: string[]
  locales?: string[]
  synthesis_modes: string[]
  supports_multi_speaker: boolean
  supports_word_timing: boolean
  supports_pronunciation_dict: boolean
  supports_ssml: boolean
  supports_delivery_controls: string[]
  supported_output_formats: string[]
  max_input_chars?: number | null
  deprecated?: boolean
  deprecation_notice?: string | null
}
export type VoiceIdentity = {
  provider_id: string
  voice_id: string
  name: string
  compatible_models: string[]
  languages: string[]
  locales?: string[]
  is_custom: boolean
  custom_kind?: string | null
  custom_voice_record_id?: string | null
  consent_status?: string | null
  preview_available: boolean
  has_free_preview: boolean
  verified_metadata: Record<string, string | boolean | number>
  styles?: string[]
  source: string
  favorite?: boolean
}
export type SpeakerCastEntry = {
  speaker_id: string
  label?: string
  provider_id: string
  model_id?: string | null
  voice_id: string
  language?: string
  style?: string | null
  emotion?: string | null
  speaking_rate?: number | null
  pitch?: number | null
}
export type VoiceConfiguration = {
  provider_id: string
  model_id?: string | null
  voice_id: string
  language: string
  locale?: string | null
  style?: string | null
  emotion?: string | null
  delivery_instructions?: string | null
  speaking_rate?: number | null
  pitch?: number | null
  stability?: number | null
  similarity_boost?: number | null
  expressiveness?: number | null
  pause_ms?: number | null
  output_format?: 'wav_48k_mono' | 'wav_24k_mono' | 'pcm_24k' | 'mp3'
  pronunciations?: Record<string, string>
  pronunciation_dictionary_id?: string | null
  custom_voice_record_id?: string | null
  speaker_assignments?: Record<string, SpeakerCastEntry>
}
export type SpeechEstimate = {
  provider_id: string
  model_id?: string | null
  characters: number
  estimated_seconds: number
  estimated_usd: number | null
  basis: string
  pricing_source?: string | null
  verified_at?: string | null
  is_preview?: boolean
  notes?: string
}
export type CustomVoiceRecord = {
  id: string
  provider_id: string
  provider_voice_id: string
  kind: string
  name: string
  description: string
  allowed_project_ids: string[]
  consent_status: string
  consent_reference?: string | null
  rights_declaration?: string | null
  status: string
  error_message?: string | null
  created_at: string
  updated_at: string
  revoked_at?: string | null
}
export type Connection = {
  id: string
  provider_id: string
  status: string
  last_verified_at?: string | null
}
export type Account = { id: string; label?: string; name?: string; provider?: string; platform?: string; status: string; reason?: string }

export type Preset = 'fast' | 'balanced' | 'studio'
export type CodingEffort = 'none' | 'low' | 'medium' | 'high' | 'xhigh' | 'max'
export type ResearchEffort = CodingEffort | 'minimal'
export type ModelPreferences = {
  stage1: { provider: string; model: string; reasoning_effort: ResearchEffort | null } | null
  stage2: { provider: string; model: string; reasoning_effort: CodingEffort | null } | null
}
export type ExecutionFeatures = {
  workflow_engine: 'legacy' | 'langgraph_v1'
  multi_agent_stage1?: boolean
  reference_vision?: boolean
  reference_video_frames?: boolean
  scene_parallel?: boolean
  script_review?: boolean
  creative_critic?: boolean
  agent_editor?: boolean
  max_repair_cycles?: number
  graph_version?: 'legacy' | '3.0.0'
  quality_preset?: 'fast' | 'balanced' | 'studio' | 'custom'
  mode?: 'autonomous' | 'director'
  concepts?: number
  max_turns?: number
  max_tool_calls?: number
  max_compute_seconds?: number
  max_parallel_experiments?: number
  mcp_tools?: Record<string, string>
  library_version_ids?: string[]
  music_catalog_sha256?: string
  sfx_catalog_sha256?: string
  required_runtime?: "web_canvas" | "webgl_three_gsap" | "python_frame" | "manim" | "remotion"
  av_evaluator?: { provider: 'gemini'; model: string; authorized: boolean; max_cost_usd?: number }
  reserve_for_final_render_usd?: number
}
export type AgentModelOverride = {
  provider: string
  model?: string
  reasoning_effort?: ResearchEffort | CodingEffort
  max_cost_usd?: number
}
export type AgentModelPolicy = Record<string, AgentModelOverride | undefined>
export type ProductionRunSummary = {
  run: {
    id: string; job_id: string; project_id: string | null; graph_name: string; graph_version: string
    workflow_engine: string; thread_id: string; status: string; current_node: string | null
    feature_flags: Record<string, unknown>; error?: { code?: string; message?: string } | null
    created_at: string; updated_at: string
  }
  agent_runs: {
    id: string; agent_id: string; agent_version: string; scene_id?: string | null; node_name: string
    status: string; attempt: number; provider?: string | null; model?: string | null
    reasoning_effort?: string | null; skill_versions: { id: string; version: string; state: string }[]
    context_manifest?: {
      schema_version: "1.0"; system_prompt: { version: string; sha256: string }
      resolved_prompt_sha256: string; wire_schema_sha256: string
      skill_count: number; media_count: number; estimated_media_tokens: number
      estimated_input_tokens: number; max_output_tokens: number
    }
    output_artifact_ids: string[]; tool_calls: string[]; estimated_cost_usd?: number | null
    actual_cost_usd?: number | null; latency_ms?: number | null; error?: { code?: string; message?: string } | null
    created_at: string
  }[]
  creative_artifacts: {
    id: string; artifact_type: string; schema_version: string; version_number: number
    scene_id?: string | null; content_hash: string; producer_agent: string
    payload: Record<string, unknown>; created_at: string
  }[]
  scene_tasks: {
    id: string; scene_id: string; stage: string; task_key: string; dependency_fingerprint: string
    status: string; attempts: number; render_sha256?: string | null
    error?: { code?: string; message?: string } | null; updated_at: string
  }[]
}
export type ProductionProfileKind = 'short' | 'long' | 'cut'
export type ProductionProfileSpec = {
  version: '1.0.0'
  kind: ProductionProfileKind
  editorial_revision?: string | null
  cleared_asset_hashes?: string[]
}
export type ProductionProfileCapability = {
  kind: ProductionProfileKind
  label: string
  profile_version: string
  duration_min_seconds: number
  duration_max_seconds: number
  aspect_ratio: '9:16' | '16:9'
  default_surfaces: { platform: string; surface: string }[]
  allowed_surfaces: { platform: string; surface: string }[]
  execution_path: string
  execution_available: boolean
  unavailable_reason: string | null
  draft_preparation_allowed: boolean
  requires_parent_spans: boolean
  max_scene_execution_seconds: number
  notes: string
}
export type ProductionCapabilitiesResponse = {
  workspace_id: string
  profile_version: string
  max_scene_execution_seconds: number
  legacy: {
    kind: 'legacy'
    label: string
    duration_min_seconds: number
    duration_max_seconds: number
    aspect_ratios: ('9:16' | '16:9' | '1:1')[]
    execution_path: string
    notes: string
  }
  profiles: ProductionProfileCapability[]
}
export type CreateVideo = {
  schema_version?: '1.0.0'
  project_id?: string
  reference_asset_ids?: string[]
  reference_vision?: boolean
  skill_ids?: string[]
  entry_mode: 'manual' | 'autonomous'
  topic?: string
  brief?: string
  genre?: string
  style_id: string
  audience?: string
  language: string
  region?: string
  voice_id?: string
  voice_config?: VoiceConfiguration | null
  speaker_cast?: Record<string, SpeakerCastEntry> | null
  target_duration_seconds: number
  aspect_ratio: '9:16' | '16:9' | '1:1'
  production_profile?: ProductionProfileSpec | null
  targets?: ProductionTargetInput[]
  quote_id?: string
  quote_hash?: string
  stage1: { provider: string; model?: string; connection_id?: string; reasoning_effort?: ResearchEffort; service_tier?: 'auto' | 'default' | 'flex' | 'priority'; source_budget?: number }
  stage2: { provider: string; model?: string; connection_id?: string; reasoning_effort?: CodingEffort; execution_mode: 'hybrid' | 'cloud' | 'auto' | 'self_hosted' }
  stage3: { destination_account_ids: string[]; approval_required: true }
  generation: {
    preset: Preset; priority?: number; timeout_seconds?: number; max_iterations?: number; max_cost: number
    review_creative_plan?: boolean
    render: { width: number; height: number; fps: number; codec: 'h264'; concurrency?: number; crf?: number; narration?: boolean; caption?: boolean; music?: 'auto' | 'original' | 'off' }
  }
  execution?: ExecutionFeatures
  agent_model_policy?: AgentModelPolicy
}
export type ProductionPreset = { id: string; name: string; video: CreateVideo }
export type CreativeProject = {
  id: string; name: string; brief: string; audience: string; language: string; style_id: string
  output_formats: ['9:16']; budget_cents: number | null; created_at: string
  voice_config?: VoiceConfiguration | null; speaker_cast?: Record<string, SpeakerCastEntry> | null
}
export type ReferenceAsset = {
  id: string; label: string; url: string; role: string; rights: 'inspiration_only' | 'authorized_reuse'
  mime?: 'image/png' | 'video/mp4' | 'audio/wav'
  interpretation?: { revision: number; note: string; decision: 'accepted' | 'rejected'; created_at: string }
  details: { width?: number; height?: number; original_format: string; palette_on_white?: string[]
    duration_seconds?: number; fps?: number; has_audio?: boolean; sample_rate?: number
    visual_change_seconds?: number[]; representative_seconds?: number[]
    edit_observations?: { sampling_fps: number; estimated_cut_seconds: number[]; interval_lengths_seconds: number[] } | null
    audio_observations?: { peak_dbfs: number; rms_dbfs: number; quiet_fraction: number; level_rise_seconds: number[] } | null }
}

export type Artifact = { id: string; kind: string; sha256: string; bytes: number; url?: string; mime?: string }
export type StageArtifact = Artifact & {
  scene_id: string; attempt_ref: string; current: boolean; created_at: string
  provider_id?: string | null; model_id?: string | null; voice_id?: string | null
  speaker_id?: string | null; duration_seconds?: number | null; sample_rate?: number | null
  channels?: number | null; codec?: string | null
  details?: {
    origin?: string; license?: string; cost_usd?: number | null; cost_basis?: string
    timing_source?: string; word_timings?: { word: string; start_seconds: number; end_seconds: number }[]
    audio_qa?: { passed: boolean; errors: string[]; warnings: string[]; metrics?: Record<string, unknown> }
  }
}
export type StudioNotification = {
  id: number; job_id: string; title: string; message: string; kind: string; created_at: string
  artifact_id?: string | null; read: boolean
}
export type NotificationPreferences = {
  failures: boolean; approvals: boolean; deliverables: boolean; publishing: boolean; budgeting: boolean; toasts: boolean
  sound_alerts?: boolean; quiet_mode?: boolean
}
export type Metadata = {
  title: string
  caption: string
  privacy: string
  account_ids: string[]
  made_for_kids?: boolean
  contains_synthetic_media?: boolean
  scheduled_at?: string | null
}
export type Version = {
  id: string; number: number; sha256: string; qa: Record<string, unknown>; artifacts: Artifact[]; metadata?: Metadata | null
  created_at: string; spec?: Spec | null; provenance?: { production_run_id?: string } & Record<string, unknown>
}
export type Review = {
  id: string; decision: string; version_id: string; reviewer_id?: string; comments?: string
  release?: Metadata; created_at?: string; revoked_at?: string | null
  asset_hash?: string; metadata_hash?: string
}
export type Scene = {
  id: string; start_seconds: number; end_seconds: number; purpose: string; narration?: string; visual_direction?: string
  caption_text?: string; camera?: string; animation?: string; transition?: string; music_cue?: string; sfx?: string[]
}
export type Spec = {
  title: string; hook?: string; story_beats?: string[]; scenes: Scene[]
  source_claims?: { id: string; claim: string; source_urls: string[]; confidence: number }[]
  publishing?: { suggested_title?: string; suggested_caption?: string }
}
export type Job = {
  id: string
  project_id?: string | null
  topic: string
  title?: string
  status: string
  entry_mode: string
  config?: CreateVideo
  stage1_provider?: string
  stage2_provider?: string
  stage1_model?: string
  stage2_model?: string
  applied?: unknown
  attempt?: number
  created_at: string
  updated_at: string
  active_version_id?: string | null
  error?: string | { code?: string; message?: string } | null
  versions?: Version[]
  reviews?: Review[]
  research?: unknown
  spec?: Spec | null
  brief?: string | null
  remote_id?: string | null
  coding_continuation?: { available_cents: number; sessions: {
    operation_id: string | null; scene_id: string | null; minimum_additional_cents: number
  }[] } | null
  resume_status?: string | null
  stage_artifacts?: StageArtifact[]
  usage?: UsageRecord[]
  creative_plan?: {
    id: string; sha256: string; number: number; decision: 'approve' | 'regenerate' | 'auto' | null
    script_review?: { script_notes: { scene_id: string; criterion: string; problem: string; repair: string }[] }
    reference_assignments?: { scene_id: string; asset_ids: string[] }[]
  } | null
}
export type UsageRecord = {
  id?: string; job_id?: string; provider?: string; model?: string; stage?: string
  amount?: number | null; basis?: string; metrics?: Record<string, unknown>; created_at?: string
}
export type UsageBreakdown = Record<string, { amount: number | null; records: number }>
export type UsageSettlement = {
  settlement_state: 'settled' | 'pending_operations' | 'unresolved_pricing'
  pending_operations_count: number
  pending_estimated_usd: number
  provider_reported_usd: number
  observed_usd: number
  estimated_usd: number
  unpriced_records: number
  failed_records_count: number
  failed_chargeable_usd: number
  completed_videos_count: number
  cost_per_completed_video_usd: number | null
  cost_per_video_status: string
}
export type VideoGenModel = {
  model_id: string; label: string; operations: string[]; durations_seconds: number[]
  aspect_ratios: string[]; resolutions: string[]; fps: number; max_references: number
  supports_audio: boolean; cost_per_second_usd?: number | null; notes?: string
}
export type VideoGenProvider = {
  provider_id: string; stage: string; label: string; status: string; reason?: string
  models: VideoGenModel[]; credential_source?: string | null; last_verified_at?: string | null
}
export type VideoGenOperation = {
  id: string; project_id?: string | null; job_id?: string | null; provider_id: string; model_id: string
  operation_type: string; remote_operation_id?: string | null; state: string; output_asset_id?: string | null
  estimated_cost_usd?: number | null; observed_cost_usd?: number | null; cost_basis: string
  error?: { code?: string; message?: string } | null; media_url?: string | null
  request_snapshot?: Record<string, unknown>; result_metadata?: Record<string, unknown>
  created_at: string; updated_at: string
}
export type TimelineClip = {
  id: string; clip_type: string; label?: string; scene_id?: string | null
  start_frame: number; duration_frames: number; source_in_frame: number; source_out_frame: number
  volume: number; text_overlay?: { text: string; position: string; font_size: number } | null
  source_ref: { kind: string; artifact_id?: string | null; asset_id?: string | null; operation_id?: string | null; scene_id?: string | null }
}
export type TimelineTrack = { id: string; kind: string; label: string; layer_order: number; muted: boolean; clips: TimelineClip[] }
export type TimelineDocument = {
  schema_version: string; fps: number; width: number; height: number; total_frames: number
  tracks: TimelineTrack[]; transitions: { id: string; from_clip_id: string; to_clip_id: string; kind: string; duration_frames: number }[]
  captions: { enabled: boolean; font_size: number; position: string; cues: { id: string; start_frame: number; end_frame: number; text: string }[] }
  audio_mix: Record<string, number | boolean>; render_plan: Record<string, unknown>
}
export type TimelineRevision = {
  id: string; project_id: string; job_id?: string | null; parent_revision_id?: string | null
  version_number: number; timebase_fps: number; width: number; height: number; total_frames: number
  sha256: string; edit_instruction?: string | null; rendered_version_id?: string | null; status: string
  created_at: string; timeline: TimelineDocument; video_url?: string | null; captions_url?: string | null; thumbnail_url?: string | null
  result_metadata?: { video_sha256?: string; video_bytes?: number; qa?: Record<string, unknown> }
}
export type EditPlan = {
  schema_version: string; summary: string; strategy: string; affected_clip_ids: string[]
  affected_scene_ids: string[]; estimated_cost_usd: number; required_tools: string[]
  regeneration_scope?: string[]; operations: { op: string; route: string; target_clip_id?: string | null; target_scene_id?: string | null; params?: Record<string, unknown> }[]
}
export type EditSession = {
  id: string; project_id: string; job_id?: string | null; base_revision_id: string; target_revision_id?: string | null
  instruction: string; strategy: string; status: string; estimated_cost_usd?: number | null; actual_cost_usd?: number | null
  edit_plan: EditPlan; execution_log: string[]; error?: { code?: string; message?: string } | null
  planner_mode?: 'basic' | 'model' | 'unknown'; planner_model?: string | null
  created_at: string; updated_at: string
}
export type UsageResponse = {
  records: (UsageRecord & { project_id?: string | null; project_name?: string | null; job_status?: string; topic?: string | null })[]
  limits?: unknown; currency?: string
  summary?: { records: number; by_basis: UsageBreakdown; group_by: string
    groups: { key: string | null; by_basis: UsageBreakdown }[]; groups_truncated: boolean }
  page?: { offset: number; limit: number; total: number }
  reservation?: { authorized_usd: number; open_or_recoverable_usd: number; project_limit_cents: number | null }
  settlement?: UsageSettlement
}
export type JobEvent = { id: string | number; status: string; message: string; created_at: string; details?: unknown }
export type Publication = {
  id: string; job_id?: string; account_id?: string; platform?: string; status: string; scheduled_at?: string
  remote_post_id?: string; remote_url?: string; last_error?: string | { message?: string }; created_at?: string
}
export type Rule = {
  id: string; name: string; enabled: boolean; timezone: string; local_time: string; region: string; audience: string; language: string
  categories: string[]; exclusions: string[]; max_daily_jobs: number; max_daily_spend: number; max_age_hours: number
  min_sources: number; target_account_ids?: string[]; per_account_daily_cap?: Record<string, number>; format_class?: 'auto' | 'shorts' | 'long_form'
  video: Omit<CreateVideo, 'topic'>; next_run_at?: string | null
  last_run_at?: string | null; last_result?: { job_id?: string; status?: string; reason?: string }
}
export type ProductionTargetInput = {
  platform: 'instagram' | 'youtube' | 'tiktok' | 'linkedin'
  surface: string
  profile_id?: string
  account_id?: string | null
  export_only?: boolean
  desired_metadata?: Record<string, unknown>
}
export type PlatformProfile = {
  id: string; platform: string; surface: string; spec_version: string; status: string
  effective_date: string; last_verified_at: string; source_urls: string[]
  accepted_constraints: { duration_min_seconds?: number; duration_max_seconds?: number; aspect_ratios?: string[]; require_faststart?: boolean }
  recommended_output: { width: number; height: number; aspect_ratio: string; fps: number; label: string }
  safe_zone_rules: { top_pct?: number; bottom_pct?: number; left_pct?: number; right_pct?: number; guidance?: string }
  account_requirements: { oauth_required?: boolean; publish_adapter_available?: boolean; privacy_options?: string[]; notes?: string }
  profile_hash: string
}
export type ProductionQuote = {
  id: string; workspace_id: string; project_id?: string | null; quote_hash: string; request_hash: string
  targets: { platform: string; surface: string; width: number; height: number; aspect_ratio: string; adaptation_strategy: string; reuses_canonical_bytes: boolean; expected_micro_usd: number }[]
  model_policy: { stage1: { provider: string; model: string; reasoning_effort?: string | null }; stage2: { provider: string; model: string; reasoning_effort?: string | null } }
  low_usd: number; expected_usd: number; conservative_usd: number
  shared_expected_usd: number; incremental_expected_usd: number; ceiling_usd: number
  confidence: string
  unknown_components: { stage: string; provider: string; model: string; reason: string }[]
  assumptions: {
    duration_seconds?: number; unique_renders_count?: number; target_count?: number
    line_items?: { category: string; scope: string; provider: string; model: string; expected_micro_usd: number; known: boolean }[]
    lower_cost_comparison?: { expected_usd: number; savings_usd: number; stage1_model: string; stage2_model: string } | null
  }
  authorization_status: string; expires_at: string; created_at: string
}
export type DeliveryVariant = {
  campaign_id?: string | null
  reservation?: {id: string; revision: number; scheduled_at_utc: string; expected_remote_account_id: string; expires_at: string} | null
  id: string; delivery_set_id: string; job_id: string; platform: string; surface: string
  account_id?: string | null; profile_snapshot_hash: string; adaptation_strategy: string; render_fingerprint: string
  media_sha256: string; metadata_sha256: string; width: number; height: number; fps: number; codec: string
  duration_ms: number; file_size: number; publish_eligible: boolean; status: string
  qa: { passed?: boolean; faststart?: boolean; errors?: string[]; warnings?: string[]; publication_blockers?: string[] }
  metadata: { title?: string; caption?: string; privacy?: string; scheduled_at?: string | null; hashtags?: string[] }
  safe_zone_rules?: { top_pct?: number; bottom_pct?: number; left_pct?: number; right_pct?: number; guidance?: string }
  approvals?: { id: string; decision: string; reviewer_id: string; created_at: string }[]
  publications?: { id: string; status: string; remote_url?: string | null; error?: unknown;
    distribution?: { overall_status: string; requested_visibility: string | null; observed_visibility: string | null;
      thumbnail_status: string; next_safe_action: string | null }
  }[]
  urls?: { media?: string; download?: string; cover?: string | null; captions?: string | null }
  preview_url?: string; download_url?: string; cover_url?: string | null; cover_sha256?: string | null; captions_url?: string | null
}
export type JobDeliveriesResponse = {
  job_id: string; active_version_id?: string | null
  materialization?: { status: string; attempts: number; error?: { code: string; message: string } | null } | null
  output_plan?: { id: string; immutable_digest: string; plan: { unique_render_count: number; target_count: number; reused_renders_count: number } } | null
  delivery_sets: { id: string; set_number: number; source_version_id: string; manifest_sha256: string; status: string; created_at: string }[]
  variants: DeliveryVariant[]
}
export type UsageForecastResponse = {
  currency: string; timezone: string; budget_timezone?: string
  quote_evaluation?: {
    sample_count: number; coverage?: number | null
    mean_absolute_error_usd?: number | null; mean_signed_error_usd?: number | null
  }
  kpis: {
    spent_today_usd: number; spent_calendar_week_usd: number; spent_calendar_month_usd: number
    spent_rolling_7d_usd: number; spent_rolling_30d_usd: number
    committed_active_reservations_usd: number; failed_chargeable_waste_usd: number
    unpriced_records_count: number; completed_videos_count: number
    cost_per_successful_video_usd: number | null; reused_renders_count: number; daily_cap_usd: number
  }
  projections: { projected_rolling_7d_usd: number; projected_rolling_30d_usd: number; projected_calendar_month_usd: number; basis: string }
  daily_series: { date: string; actual_usd: number; estimated_usd: number; total_usd: number }[]
  by_stage: { stage: string; amount_usd: number }[]
  by_provider: { provider: string; amount_usd: number }[]
  recent_quotes: ProductionQuote[]
  alerts: { level: string; code: string; message: string }[]
}
export type UsageScenarioResponse = {
  videos_per_day: number; target_count: number; unique_renders_count: number
  per_video: { low_usd: number; expected_usd: number; conservative_usd: number; shared_usd: number; incremental_usd: number; reuse_savings_usd: number }
  periods: { daily_expected_usd: number; weekly_expected_usd: number; rolling_30d_expected_usd: number }
}
export type SkillVersionInfo = {
  id: string; package_id: string; version_number: number; version_label: string; package_sha256: string
  instructions: string; file_manifest: string[]; has_scripts: boolean; execution_policy: string
  security_warnings: { severity: string; code: string; message: string }[]
  compatible_providers: string[]; supported_roles: string[]; approval_status: string; created_at: string
}
export type SkillPackageInfo = {
  id: string; slug: string; name: string; description: string; scope: 'personal' | 'team'; license: string; status: string
  active_version_id: string | null; active_version: SkillVersionInfo | null; versions: SkillVersionInfo[]
}
export type SkillDryRunResult = {
  dry_run: boolean; cost_usd: number; package_id: string; version_id: string; package_sha256: string
  role: string; role_supported: boolean; provider: string; provider_compatible: boolean; execution_policy: string
  has_scripts: boolean; security_warnings: { severity: string; code: string; message: string }[]
  estimated_prompt_tokens: number; rendered_system_preview: string; advisory_note: string
}
export type Skill = {
  id: string; name: string; version: string; description: string; sha256?: string
  publisher: string; trust: string; compatible_providers: string[]; permissions: string[]
  supported_roles?: string[]
  upstream?: { url: string; license: string }
  runtime_status?: "guidance" | "blocked_review"
  runtime_note?: string
  file_manifest?: string[]
}
export type SkillsLibraryResponse = {
  built_in: Skill[]
  my_skills: SkillPackageInfo[]
  team_skills: SkillPackageInfo[]
  project_assignments: { id: string; project_id: string; package_id: string; version_id: string; role: string; enabled: boolean }[]
}
export type OperationsCapacitySnapshot = {
  workspace_max_concurrent_jobs: number; workspace_paused: boolean
  workspace_active_jobs: number; workspace_queued_jobs: number; workspace_in_flight_jobs: number
  global_active_jobs: number; global_max_jobs: number
  active_scene_tasks: number; max_scene_parallel_per_job: number
  active_render_leases: number; max_render_concurrency: number
  provider_active_sessions: Record<string, number>; global_max_provider_sessions: number
  pending_publications: number; pending_outbox_messages: number; in_flight_budget_exposure_usd: number
  host_cpu_count: number
  queue: { job_id: string; topic: string; status: string; leased: boolean; queue_position: number | null; priority: number; reserved_usd: number; created_at: string }[]
}
export type Template = {
  id: string; label: string; status: string; template_version?: string; license?: string; reason?: string
  voice_ids?: string[]; voice_previews?: string[]
}

export type ApiIssue = { message: string; code?: string; retriable?: boolean }
export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly code?: string, readonly requestId?: string) {
    super(message)
    this.name = 'ApiError'
  }
}

type RequestOptions = { method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'; body?: unknown; idempotencyKey?: string; signal?: AbortSignal; referenceLabel?: string }
export async function request<T>(path: string, { method = 'GET', body, idempotencyKey, signal, referenceLabel }: RequestOptions = {}): Promise<T> {
  const headers = new Headers({ Accept: 'application/json', 'X-Studio-Request': '1' })
  const binary = body instanceof Blob
  if (body !== undefined) headers.set('Content-Type', binary ? 'application/octet-stream' : 'application/json')
  if (idempotencyKey) headers.set('Idempotency-Key', idempotencyKey)
  if (referenceLabel) headers.set('X-Studio-Reference-Label', encodeURIComponent(referenceLabel))
  let response: Response
  try {
    response = await fetch(`/api/v1${path}`, {
      method, headers, credentials: 'same-origin', signal,
      body: binary ? body : body === undefined ? undefined : JSON.stringify(body),
    })
  } catch (error) {
    if (signal?.aborted) throw error
    throw new ApiError('Studio could not reach the API. Check the connection and try again.', 0)
  }
  const result = await response.json().catch(() => undefined)
  if (!response.ok) {
    const message = result?.error?.message ?? (typeof result?.detail === 'string' ? result.detail : undefined)
    throw new ApiError(message ?? `Studio could not complete this request (HTTP ${response.status}).`, response.status, result?.error?.code, result?.request_id)
  }
  if (response.status === 204) return undefined as T
  if (!result || !Object.hasOwn(result, 'data')) throw new ApiError('The Studio API returned an unreadable response.', response.status)
  return result.data as T
}

export async function fetchSpeechAudition(body: {
  provider_id: string
  model_id?: string | null
  voice_id: string
  language: string
  text?: string
  voice_config?: VoiceConfiguration | null
  confirm_paid_preview?: boolean
}): Promise<{
  blobUrl: string
  origin: string
  durationSeconds: number | null
  isPaid: boolean
  costUsd: number | null
  costBasis: string
}> {
  const response = await fetch('/api/v1/speech/audition', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Studio-Request': '1' },
    credentials: 'same-origin',
    body: JSON.stringify(body),
  })
  if (!response.ok) {
    const result = await response.json().catch(() => undefined)
    throw new ApiError(
      result?.error?.message ?? `Voice audition failed (HTTP ${response.status}).`,
      response.status,
      result?.error?.code,
      result?.request_id,
    )
  }
  const blob = await response.blob()
  const rawCost = response.headers.get('X-AVS-Speech-Cost-USD')
  const rawDur = response.headers.get('X-AVS-Speech-Duration')
  return {
    blobUrl: URL.createObjectURL(blob),
    origin: response.headers.get('X-AVS-Speech-Origin') ?? body.provider_id,
    durationSeconds: rawDur ? Number(rawDur) : null,
    isPaid: response.headers.get('X-AVS-Speech-Paid') === '1',
    costUsd: rawCost ? Number(rawCost) : null,
    costBasis: response.headers.get('X-AVS-Speech-Cost-Basis') ?? 'unavailable',
  }
}

export function createIdempotencyKey() {
  return crypto.randomUUID()
}

export function errorMessage(value: unknown): string {
  if (value instanceof Error) return value.message
  if (typeof value === 'string') return value
  if (value && typeof value === 'object' && 'message' in value && typeof value.message === 'string') return value.message
  return 'Studio could not complete this request.'
}

export function safeExternal(value?: string): string | undefined {
  if (!value) return
  try {
    const url = new URL(value)
    if (url.protocol === 'https:' || url.protocol === 'http:') return url.href
  } catch {
    return
  }
}

export function safeMedia(value?: string): string | undefined {
  if (!value) return
  try {
    const url = new URL(value, window.location.origin)
    if (url.origin === window.location.origin && url.pathname.startsWith('/api/')) return url.pathname + url.search
    if (url.protocol === 'https:') return url.href
  } catch {
    return
  }
}
