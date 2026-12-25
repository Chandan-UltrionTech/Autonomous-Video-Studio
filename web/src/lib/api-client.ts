export * from "../api";
import {
  ApiError,
  type CreativeProject,
  type Identity,
  type Job,
  type ReferenceAsset,
  type StudioNotification,
  createIdempotencyKey,
  request,
} from "../api";

export interface PageMeta {
  total: number | null;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface DiscoveryCandidate {
  candidate_id: string;
  topic: string;
  title?: string;
  selection_reason?: string;
  score?: number;
  url?: string;
  region?: string;
  signal?: string;
  origin?: string;
  approx_traffic?: string;
  search_count_floor?: number | null;
  sources?: {
    url?: string;
    title?: string;
    publisher?: string;
    published_at?: string;
    observed_at?: string;
    excerpt?: string;
  }[];
  score_components?: Record<string, number>;
  freshness_tier?: string;
  source_diversity_count?: number;
  audience_fit_score?: number;
  format_angles?: {
    short_form?: {
      aspect_ratio: string;
      target_duration_range: number[];
      hook_angle: string;
      opening_frame_cue: string;
      payoff_focus: string;
      loop_cue: string;
    };
    long_form?: {
      aspect_ratio: string;
      target_duration_range: number[];
      thesis_angle: string;
      chapter_arc: string[];
      evidence_anchor: string;
    };
  };
  published_at?: string;
  observed_at?: string;
}

export interface GlobalSchedule {
  id: string | null;
  workspace_id: string;
  format_class: "shorts" | "long_form";
  enabled: boolean;
  timezone: string;
  release_windows: string[];
  active_days: number[];
  daily_cap: number;
  min_spacing_minutes: number;
  updated_at: string | null;
}

export type GlobalSchedulesMap = {
  shorts: GlobalSchedule;
  long_form: GlobalSchedule;
};

export interface PendingOAuthChannel {
  remote_account_id: string;
  name: string;
  handle?: string;
  thumbnail_url?: string | null;
  eligible: boolean;
  already_connected?: boolean;
}

export interface PendingYouTubeSelection {
  platform: "youtube";
  oauth_grant_id: string;
  expires_at: string;
  channels: PendingOAuthChannel[];
}

export interface EnrichedPublishAccount {
  id: string;
  platform: "youtube" | "instagram" | string;
  name: string;
  status: string;
  remote_account_id: string;
  oauth_grant_id?: string | null;
  daily_publish_cap?: number | null;
  default_format?: "auto" | "shorts" | "long_form" | null;
  account_metadata?: Record<string, unknown>;
  last_verified_at?: string | null;
  assigned_schedules?: GlobalSchedulesMap;
}

export function getGlobalSchedules() {
  return request<GlobalSchedulesMap>("/schedules/global");
}

export function updateGlobalSchedule(
  formatClass: "shorts" | "long_form",
  body: Pick<GlobalSchedule, "enabled" | "timezone" | "release_windows" | "active_days" | "daily_cap" | "min_spacing_minutes">,
) {
  return request<GlobalSchedule>(`/schedules/global/${encodeURIComponent(formatClass)}`, {
    method: "PUT",
    body,
  });
}

export function getPendingYouTubeChannels(selectionId: string) {
  return request<PendingYouTubeSelection>(
    `/publish-accounts/youtube/pending?selection_id=${encodeURIComponent(selectionId)}`,
  );
}

export function selectYouTubeChannels(selectionId: string, channelIds: string[]) {
  return request<EnrichedPublishAccount[]>("/publish-accounts/youtube/select", {
    method: "POST",
    body: { selection_id: selectionId, channel_ids: channelIds },
  });
}

export function updatePublishAccount(
  accountId: string,
  body: { daily_publish_cap?: number | null; default_format?: "auto" | "shorts" | "long_form" | null },
) {
  return request<EnrichedPublishAccount>(`/publish-accounts/${encodeURIComponent(accountId)}`, {
    method: "PATCH",
    body,
  });
}

interface DiscoveryOperation {
  schema_version: "1.0";
  id: string;
  status: "queued" | "running" | "completed" | "failed" | "cancelled";
  candidates: DiscoveryCandidate[];
  generated_at: string | null;
  error: { code: string; message: string } | null;
}

type DiscoveryFilters = {
  region?: string;
  categories?: string[];
  exclusions?: string[];
  audience?: string;
  max_age_hours?: number;
  min_sources?: number;
};

export async function cancelIdeaDiscovery(id: string) {
  return request<DiscoveryOperation>("/autopilot/discover/" + encodeURIComponent(id) + "/cancel", { method: "POST" });
}

export async function discoverIdeas(
  body: DiscoveryFilters | { rule_id: string },
  onPending: (id: string | null) => void,
  pendingId: string | null,
) {
  const endpoint = "/autopilot/discover";
  const signal = AbortSignal.timeout(120_000);
  // Store only the idempotency key and a digest of the filters. The API scopes
  // idempotency by workspace and actor, including across browser reloads.
  async function submit() {
    const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(JSON.stringify(body)));
    const slot = "avs.discovery.v1." + Array.from(new Uint8Array(hash)).join(".");
    const key = sessionStorage.getItem(slot) ?? createIdempotencyKey();
    sessionStorage.setItem(slot, key);
    const post = () => request<DiscoveryOperation>(endpoint, { method: "POST", body, signal, idempotencyKey: key });
    try {
      const accepted = await post().catch((error) => {
        if (error instanceof ApiError && error.status === 0 && !signal.aborted) return post();
        throw error;
      });
      sessionStorage.removeItem(slot);
      return accepted;
    } catch (error) {
      if (error instanceof ApiError && error.status >= 400 && error.status < 500) sessionStorage.removeItem(slot);
      throw error;
    }
  }
  try {
    let operation = pendingId
      ? await request<DiscoveryOperation>(`${endpoint}/${encodeURIComponent(pendingId)}`, { signal })
      : await submit();
    if (operation.status === "queued" || operation.status === "running") onPending(operation.id);
    while (operation.status === "queued" || operation.status === "running") {
      await new Promise((resolve) => window.setTimeout(resolve, 1500));
      operation = await request<DiscoveryOperation>(`${endpoint}/${encodeURIComponent(operation.id)}`, { signal });
    }
    onPending(null);
    if (operation.status !== "completed") {
      const message = operation.status === "cancelled" ? "Discovery was cancelled." : "Discovery could not complete.";
      throw new ApiError(operation.error?.message ?? message, operation.status === "cancelled" ? 409 : 503,
        operation.status === "cancelled" ? "DISCOVERY_CANCELLED" : operation.error?.code);
    }
    return operation;
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) onPending(null);
    if (signal.aborted) {
      throw new ApiError("The worker has not returned a discovery result yet. Check again for the result.", 504, "DISCOVERY_PENDING");
    }
    throw error;
  }
}

export interface ErrorPresentationPayload {
  code: string;
  human_title: string;
  explanation: string;
  next_action: string;
  severity: "attention" | "danger" | "info";
  support_code: string;
}

export interface VideoSummary extends Job {
  display_title: string;
  display_title_manual: boolean;
  suggested_title?: string | null;
  project_name?: string | null;
  creator_email?: string | null;
  thumbnail_url?: string | null;
  aspect_ratio?: string | null;
  duration_seconds?: number | null;
  latest_version_number?: number | null;
  last_event_summary?: string | null;
  last_event_at?: string | null;
  review_type?: "plan" | "final" | null;
  publication_status?: string | null;
  publication_url?: string | null;
  error_presentation?: ErrorPresentationPayload | null;
}

export interface ProjectSummary extends CreativeProject {
  name_manual?: boolean;
  updated_at?: string | null;
  video_count: number;
  reference_count: number;
  thumbnail_url?: string | null;
  latest_video_title?: string | null;
  latest_video_status?: string | null;
  last_activity_at?: string | null;
}

export interface ReadinessCheckItem {
  key: string;
  label: string;
  required: boolean;
  status: "ready" | "optional_missing" | "blocked";
  provider_label: string;
  detail: string;
}

export interface WorkflowReadinessSummary {
  no_spend?: boolean;
  can_create_videos: boolean;
  status_label: string;
  summary: string;
  blocking_issue?: string | null;
  checks: ReadinessCheckItem[];
}

export interface HomeSummary {
  counts: {
    creating: number;
    needs_review: number;
    needs_attention: number;
    ready: number;
    published: number;
    total: number;
  };
  status_counts: Record<string, number>;
  active_work: VideoSummary[];
  needs_action: VideoSummary[];
  recent_videos: VideoSummary[];
  recent_projects: ProjectSummary[];
  readiness: WorkflowReadinessSummary;
  autopilot: {
    total_rules: number;
    active_rules: number;
    last_run_at: string | null;
  } | null;
  spending_today: {
    amount_usd: number;
    currency: string;
    basis: string;
    timezone: string;
    date: string;
  } | null;
  as_of: string;
}

export interface JobProgressView {
  job_id: string;
  presentation_phase: string;
  status: "queued" | "active" | "needs_action" | "ready" | "failed" | "stopped" | "unknown";
  current_task: {
    code: string;
    title: string;
    explanation: string;
    started_at: string | null;
  } | null;
  last_meaningful_event: {
    id: string;
    title: string;
    summary: string;
    occurred_at: string;
  } | null;
  worker: {
    healthy: boolean | null;
    last_heartbeat_at: string | null;
    source: string | null;
  };
  queue: {
    position: number | null;
    sampled_at: string | null;
  };
  units: {
    completed: number;
    total: number;
    label: string;
  } | null;
  stage_runs?: Array<{
    id: string;
    agent_id: string;
    node_name: string;
    status: string;
    provider?: string | null;
    model?: string | null;
    latency_ms?: number | null;
    actual_cost_usd?: number | null;
    estimated_cost_usd?: number | null;
    error_code?: string | null;
    created_at?: string | null;
    updated_at?: string | null;
  }>;
  narration_progress?: {
    completed: number;
    total: number;
  } | null;
  coding_progress?: {
    provider_status?: string | null;
    phase_hint?: string | null;
    current_action?: string | null;
    active_seconds?: number | null;
    output_tokens?: number | null;
    cache_read_tokens?: number | null;
    estimated_cost_usd?: number | null;
    cost_status?: string | null;
    budget_usd?: number | null;
    tool_calls_count?: number | null;
    recent_events_count?: number | null;
    files_touched?: string[];
    recent_actions?: Array<{
      label: string;
      phase?: string | null;
      occurred_at?: string | null;
    }>;
    last_event_type?: string | null;
    last_event_at?: string | null;
    remote_session_id_suffix?: string | null;
    deadline_at?: string | null;
    updated_at?: string | null;
  } | null;
  render_progress?: {
    done: number;
    total: number;
    percent: number;
    phase: string;
    fps?: number | null;
    eta_seconds?: number | null;
    started_at?: string | null;
    updated_at?: string | null;
  } | null;
  elapsed_seconds: number | null;
  estimate: {
    min_seconds: number;
    max_seconds: number;
    sample_count: number;
    confidence: "low" | "medium" | "high";
  } | null;
  action_required: {
    reason: string;
    label: string;
    destination: string | null;
  } | null;
  error_presentation?: ErrorPresentationPayload | null;
  as_of: string;
}

export interface DraftSession {
  id: string;
  name: string;
  expires_at: string | null;
  created_at: string;
  assets: ReferenceAsset[];
  upload_ready: boolean;
}

export interface EnrichedNotification extends StudioNotification {
  category?: "needs_action" | "updates";
  video_title?: string | null;
  grouped_count?: number;
}

export async function requestWithMeta<T>(
  path: string,
  options?: { method?: string; body?: unknown; idempotencyKey?: string; signal?: AbortSignal }
): Promise<{ data: T; meta?: PageMeta }> {
  const { method = "GET", body, idempotencyKey, signal } = options ?? {};
  const headers: Record<string, string> = { "X-Studio-Request": "1" };
  if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
  if (body !== undefined) headers["Content-Type"] = "application/json";

  const response = await fetch(`/api/v1${path}`, {
    method,
    credentials: "same-origin",
    headers,
    signal,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });

  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const err = (payload as { error?: { message?: string; code?: string } }).error;
    throw new ApiError(
      err?.message || "Request failed",
      response.status,
      err?.code || "REQUEST_FAILED",
      (payload as { request_id?: string }).request_id
    );
  }
  return {
    data: (payload as { data: T }).data,
    meta: (payload as { meta?: PageMeta }).meta,
  };
}

export function getHomeSummary(): Promise<HomeSummary> {
  return request<HomeSummary>("/home/summary");
}

export function getWorkflowReadiness(): Promise<WorkflowReadinessSummary> {
  return request<WorkflowReadinessSummary>("/providers/readiness");
}

export function listVideosPage(params: {
  q?: string;
  status?: string;
  status_group?: string;
  sort?: string;
  project_id?: string;
  limit?: number;
  offset?: number;
}): Promise<{ data: VideoSummary[]; meta?: PageMeta }> {
  const qs = new URLSearchParams();
  if (params.q?.trim()) qs.set("q", params.q.trim());
  if (params.status) qs.set("status", params.status);
  if (params.status_group) qs.set("status_group", params.status_group);
  if (params.sort) qs.set("sort", params.sort);
  if (params.project_id) qs.set("project_id", params.project_id);
  qs.set("limit", String(params.limit ?? 30));
  qs.set("offset", String(params.offset ?? 0));
  return requestWithMeta<VideoSummary[]>(`/videos?${qs.toString()}`);
}

export function listReviewQueue(params?: {
  review_type?: "all" | "plan" | "final";
  limit?: number;
  offset?: number;
}): Promise<{ data: VideoSummary[]; meta?: PageMeta }> {
  const qs = new URLSearchParams();
  qs.set("include_plan_reviews", "true");
  if (params?.review_type && params.review_type !== "all") {
    qs.set("review_type", params.review_type);
  }
  qs.set("limit", String(params?.limit ?? 60));
  qs.set("offset", String(params?.offset ?? 0));
  return requestWithMeta<VideoSummary[]>(`/reviews/queue?${qs.toString()}`);
}

export function listProjectsPage(params: {
  q?: string;
  sort?: string;
  limit?: number;
  offset?: number;
}): Promise<{ data: ProjectSummary[]; meta?: PageMeta }> {
  const qs = new URLSearchParams();
  if (params.q?.trim()) qs.set("q", params.q.trim());
  if (params.sort) qs.set("sort", params.sort);
  qs.set("limit", String(params.limit ?? 40));
  qs.set("offset", String(params.offset ?? 0));
  return requestWithMeta<ProjectSummary[]>(`/projects?${qs.toString()}`);
}

export function renameProject(id: string, name: string): Promise<ProjectSummary> {
  return request<ProjectSummary>(`/projects/${encodeURIComponent(id)}/name`, {
    method: "PATCH",
    body: { name },
  });
}

export function renameVideo(id: string, title: string): Promise<VideoSummary> {
  return request<VideoSummary>(`/videos/${encodeURIComponent(id)}/title`, {
    method: "PATCH",
    body: { title },
  });
}

export function getJobProgress(id: string): Promise<JobProgressView> {
  return request<JobProgressView>(`/videos/${encodeURIComponent(id)}/progress`);
}

export function createOrResumeDraft(title?: string, idempotencyKey?: string): Promise<DraftSession> {
  return request<DraftSession>("/drafts", {
    method: "POST",
    body: title ? { title } : {},
    idempotencyKey: idempotencyKey ?? createIdempotencyKey(),
  });
}

export function getDraft(draftId: string): Promise<DraftSession> {
  return request<DraftSession>(`/drafts/${encodeURIComponent(draftId)}`);
}

export async function uploadDraftMedia(
  draftId: string,
  file: File | Blob,
  opts: { label: string; role: string; rights: string; kind: "image" | "video" | "audio" }
): Promise<ReferenceAsset> {
  const qs = new URLSearchParams({ role: opts.role, rights: opts.rights, kind: opts.kind });
  return request<ReferenceAsset>(`/drafts/${encodeURIComponent(draftId)}/media?${qs.toString()}`, {
    method: "POST",
    body: file,
    referenceLabel: opts.label,
  });
}

export function deleteDraftMedia(draftId: string, assetId: string): Promise<{ deleted: boolean; asset_id: string }> {
  return request(`/drafts/${encodeURIComponent(draftId)}/media/${encodeURIComponent(assetId)}`, {
    method: "DELETE",
  });
}

export function deleteProjectMedia(projectId: string, assetId: string): Promise<{ deleted: boolean; asset_id: string }> {
  return request(`/projects/${encodeURIComponent(projectId)}/media/${encodeURIComponent(assetId)}`, {
    method: "DELETE",
  });
}

export function listMembers(): Promise<Identity[]> {
  return request<Identity[]>("/settings/members");
}

export function addMember(body: { email: string; password: string; roles: string[] }): Promise<Identity> {
  return request<Identity>("/settings/members", {
    method: "POST",
    body,
  });
}
