export type Identity = {
  id: string
  email: string
  workspace_id: string
  workspace_name: string
  roles: string[]
}

export type Provider = {
  provider_id: string
  stage: number | string
  label: string
  status: string
  reason?: string
  models: (string | { id?: string; model_id?: string })[]
  supports?: Record<string, unknown>
  limits?: { default_model?: string; model_reasoning_efforts?: Record<string, ResearchEffort[]> }
  credential_source?: 'workspace' | 'environment' | null
  documentation_url?: string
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
export type CreateVideo = {
  schema_version?: '1.0.0'
  entry_mode: 'manual' | 'autonomous'
  topic?: string
  brief?: string
  genre?: string
  style_id: string
  audience?: string
  language: string
  region?: string
  voice_id?: string
  target_duration_seconds: number
  aspect_ratio: '9:16'
  stage1: { provider: string; model?: string; connection_id?: string; reasoning_effort?: ResearchEffort; service_tier?: 'auto' | 'default' | 'flex' | 'priority'; source_budget?: number }
  stage2: { provider: string; model?: string; connection_id?: string; reasoning_effort?: CodingEffort; execution_mode: 'hybrid' | 'cloud' | 'auto' }
  stage3: { destination_account_ids: string[]; approval_required: true }
  generation: {
    preset: Preset; priority?: number; timeout_seconds?: number; max_iterations?: number; max_cost: number
    render: { width: number; height: number; fps: number; codec: 'h264'; concurrency?: number; crf?: number; narration?: boolean; caption?: boolean; music?: 'auto' | 'original' | 'off' }
  }
}
export type ProductionPreset = { id: string; name: string; video: CreateVideo }

export type Artifact = { id: string; kind: string; sha256: string; bytes: number; url?: string; mime?: string }
export type StageArtifact = Artifact & { scene_id: string; attempt_ref: string; current: boolean; created_at: string }
export type StudioNotification = {
  id: number; job_id: string; title: string; message: string; kind: string; created_at: string
  artifact_id?: string | null; read: boolean
}
export type NotificationPreferences = {
  failures: boolean; approvals: boolean; deliverables: boolean; publishing: boolean; budgeting: boolean; toasts: boolean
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
  created_at: string; spec?: Spec | null; provenance?: unknown
}
export type Review = {
  id: string; decision: string; version_id: string; reviewer_id?: string; comments?: string
  release?: Metadata; created_at?: string; revoked_at?: string | null
  asset_hash?: string; metadata_hash?: string
}
export type Scene = { id: string; start_seconds: number; end_seconds: number; purpose: string; narration?: string; visual_direction?: string; caption_text?: string }
export type Spec = {
  title: string; hook?: string; story_beats?: string[]; scenes: Scene[]
  source_claims?: { id: string; claim: string; source_urls: string[]; confidence: number }[]
  publishing?: { suggested_title?: string; suggested_caption?: string }
}
export type Job = {
  id: string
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
  resume_status?: string | null
  stage_artifacts?: StageArtifact[]
  usage?: UsageRecord[]
}
export type UsageRecord = {
  id?: string; job_id?: string; provider?: string; model?: string; stage?: string
  amount?: number | null; basis?: string; metrics?: Record<string, unknown>; created_at?: string
}
export type UsageResponse = { records: UsageRecord[]; limits?: unknown; currency?: string }
export type JobEvent = { id: string | number; status: string; message: string; created_at: string; details?: unknown }
export type Publication = {
  id: string; job_id?: string; account_id?: string; platform?: string; status: string; scheduled_at?: string
  remote_post_id?: string; remote_url?: string; last_error?: string | { message?: string }; created_at?: string
}
export type Rule = {
  id: string; name: string; enabled: boolean; timezone: string; local_time: string; region: string; audience: string; language: string
  categories: string[]; exclusions: string[]; max_daily_jobs: number; max_daily_spend: number; max_age_hours: number
  min_sources: number; video: Omit<CreateVideo, 'topic'>; next_run_at?: string | null
  last_run_at?: string | null; last_result?: { job_id?: string; status?: string; reason?: string }
}
export type Template = { id: string; label: string; status: string; template_version?: string; license?: string; reason?: string; voice_ids?: string[] }

export type ApiIssue = { message: string; code?: string; retriable?: boolean }
export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly code?: string, readonly requestId?: string) {
    super(message)
    this.name = 'ApiError'
  }
}

type RequestOptions = { method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'; body?: unknown; idempotencyKey?: string; signal?: AbortSignal }
export async function request<T>(path: string, { method = 'GET', body, idempotencyKey, signal }: RequestOptions = {}): Promise<T> {
  const headers = new Headers({ Accept: 'application/json', 'X-Studio-Request': '1' })
  if (body !== undefined) headers.set('Content-Type', 'application/json')
  if (idempotencyKey) headers.set('Idempotency-Key', idempotencyKey)
  let response: Response
  try {
    response = await fetch(`/api/v1${path}`, {
      method, headers, credentials: 'same-origin', signal, body: body === undefined ? undefined : JSON.stringify(body),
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
