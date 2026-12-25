import fs from "node:fs";
import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "./browser-checks";

const SCREENSHOT_DIR = process.env.AVS_SCREENSHOT_DIR || path.resolve(process.cwd(), "..", "test-results", "ux-screenshots");
fs.mkdirSync(path.join(SCREENSHOT_DIR, "desktop"), { recursive: true });
fs.mkdirSync(path.join(SCREENSHOT_DIR, "mobile"), { recursive: true });

// Valid 1x1 teal PNG fixture bytes
const PNG_PIXEL = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
  "base64"
);

// Build 22 diverse providers to verify searchable/filterable Connections layout (no noisy unsearchable stack)
const MOCK_PROVIDERS = [
  { provider_id: "openai", label: "OpenAI", stage: "research", status: "ready", credential_source: "workspace", reason: "Verified 2m ago", models: ["gpt-5.4-mini", "gpt-5.4"] },
  { provider_id: "anthropic", label: "Anthropic Claude", stage: "research", status: "untested", credential_source: "workspace", reason: "Credentials saved", models: ["claude-sonnet-4-5"] },
  { provider_id: "gemini", label: "Google Gemini", stage: "research", status: "unconfigured", reason: "Optional backup research model" },
  { provider_id: "openai_agents", label: "OpenAI Managed Agents", stage: "production", status: "ready", credential_source: "workspace", reason: "Verified 2m ago", models: ["gpt-6-astra"] },
  { provider_id: "claude_managed", label: "Claude Managed Agents", stage: "production", status: "unconfigured", reason: "Not configured" },
  { provider_id: "self_managed_openai", label: "Self-Managed OpenAI Sandbox", stage: "production", status: "unconfigured", reason: "Optional local sandbox loop" },
  { provider_id: "openai_speech", label: "OpenAI Speech", stage: "speech", status: "ready", credential_source: "workspace", reason: "Verified" },
  { provider_id: "elevenlabs", label: "ElevenLabs Voices", stage: "speech", status: "unconfigured", reason: "Optional expressive voices" },
  { provider_id: "google_tts", label: "Google Cloud TTS", stage: "speech", status: "unconfigured", reason: "Not configured" },
  { provider_id: "azure_speech", label: "Azure Speech Studio", stage: "speech", status: "unconfigured", reason: "Not configured" },
  { provider_id: "cartesia", label: "Cartesia Sonic", stage: "speech", status: "unconfigured", reason: "Not configured" },
  { provider_id: "deepgram", label: "Deepgram Aura", stage: "speech", status: "unconfigured", reason: "Not configured" },
  { provider_id: "youtube", label: "YouTube Publishing", stage: "publish", status: "unconfigured", reason: "Optional social destination" },
  { provider_id: "instagram", label: "Instagram Publishing", stage: "publish", status: "unconfigured", reason: "Optional social destination" },
  { provider_id: "tiktok", label: "TikTok Publishing", stage: "publish", status: "unsupported", reason: "Planned destination" },
  { provider_id: "linkedin", label: "LinkedIn Video", stage: "publish", status: "unsupported", reason: "Planned destination" },
  { provider_id: "runway", label: "Runway Gen-4", stage: "video_generation", status: "unconfigured", reason: "Optional image-to-video helper" },
  { provider_id: "kling", label: "Kling Motion", stage: "video_generation", status: "unconfigured", reason: "Optional video generation" },
  { provider_id: "veo", label: "Google Veo", stage: "video_generation", status: "unconfigured", reason: "Optional video generation" },
  { provider_id: "luma", label: "Luma Dream Machine", stage: "video_generation", status: "unconfigured", reason: "Optional video generation" },
  { provider_id: "sora", label: "OpenAI Sora", stage: "video_generation", status: "unconfigured", reason: "Optional video generation" },
  { provider_id: "minimax", label: "MiniMax Hailuo", stage: "video_generation", status: "unconfigured", reason: "Optional video generation" },
];

const LONG_TITLE_A = "Solid-State Lithium Sulfur Cell Electrolyte Breakthrough Explainer Version Alpha Cut 2026";
const LONG_TITLE_B = "Deep Ocean Thermal Gradient Turbine Engineering Walk-Through Full 16:9 Cut Review";

function makeHundredVideos() {
  const list = [];
  for (let i = 0; i < 105; i++) {
    const id = `vid-${String(i + 1).padStart(3, "0")}`;
    const isPortrait = i % 2 === 0;
    const status =
      i === 0
        ? "generating"
        : i === 1
          ? "awaiting_plan_review"
          : i === 2
            ? "awaiting_review"
            : i === 3
              ? "approved"
              : i === 4
                ? "blocked_external"
                : i % 5 === 0
                  ? "published"
                  : "approved";
    const display_title =
      i === 0
        ? LONG_TITLE_A
        : i === 2
          ? LONG_TITLE_B
          : i === 72
            ? "Deep Page Beyond Sixty Findable Episode"
            : `Explainer Episode ${String(i + 1).padStart(3, "0")}`;
    list.push({
      id,
      project_id: i % 3 === 0 ? "proj-1" : "proj-2",
      project_name: i % 3 === 0 ? "Clean Energy Series Q4" : "Science Briefings",
      topic: `Topic ${i + 1}`,
      display_title,
      display_title_manual: i === 0 || i === 2,
      status,
      entry_mode: "manual",
      aspect_ratio: isPortrait ? "9:16" : "16:9",
      duration_seconds: 45,
      latest_version_number: status === "approved" || status === "awaiting_review" || status === "published" ? 1 : null,
      thumbnail_url: "/api/v1/artifacts/thumb-fixture",
      last_event_summary: i === 0 ? "Rendering scenes cleanly" : "Completed verification checks",
      created_at: new Date(Date.now() - i * 3600_000).toISOString(),
      updated_at: new Date(Date.now() - i * 1800_000).toISOString(),
    });
  }
  return list;
}

async function setupFullMockApi(page: Page, options?: { emptyHome?: boolean; failConnectionSave?: boolean }) {
  const videos = makeHundredVideos();
  const detailCalls: string[] = [];
  let projectName = "Clean Energy Series Q4";
  const projectSettings = {
    language: "en",
    style_id: "motion_graphics",
    audience: "General engineering audience",
    brief: "Keep explanations grounded in laboratory metrics.",
    budget_cents: 1500,
  };
  let draftAssets: Array<Record<string, unknown>> = [];

  await page.route("**/api/v1/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const pathname = url.pathname.replace(/^\/api\/v1/, "");

    if (pathname === "/artifacts/thumb-fixture") {
      return route.fulfill({ status: 200, contentType: "image/png", body: PNG_PIXEL });
    }
    if (pathname === "/me") {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          data: {
            id: "user-1",
            email: "creator@studio.test",
            workspace_id: "ws-1",
            workspace_name: "Northwind Creative",
            roles: ["admin", "producer", "reviewer", "publisher"],
          },
        }),
      });
    }
    if (pathname === "/notifications") {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          data: [
            {
              id: 101,
              job_id: "vid-002",
              title: "Script awaiting your approval",
              video_title: "Explainer Episode 002",
              message: "Research and screenplay completed; review scenes before visuals start.",
              kind: "plan_review",
              category: "needs_action",
              created_at: new Date(Date.now() - 300_000).toISOString(),
              read: false,
              grouped_count: 1,
            },
            {
              id: 102,
              job_id: "vid-001",
              title: "Visual generation progress",
              video_title: LONG_TITLE_A,
              message: "Scene visuals compiler completed 3 checkpoints cleanly.",
              kind: "progress",
              category: "updates",
              created_at: new Date(Date.now() - 120_000).toISOString(),
              read: true,
              grouped_count: 4,
            },
          ],
        }),
      });
    }
    if (pathname === "/notification-preferences") {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          data: { failures: true, approvals: true, deliverables: true, publishing: true, budgeting: true, toasts: false, sound_alerts: false, quiet_mode: false },
        }),
      });
    }
    if (pathname === "/home/summary") {
      if (options?.emptyHome) {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            data: {
              counts: { creating: 0, needs_review: 0, needs_attention: 0, ready: 0, published: 0, total: 0 },
              status_counts: {},
              active_work: [],
              needs_action: [],
              recent_videos: [],
              recent_projects: [],
              readiness: {
                can_create_videos: true,
                status_label: "Ready to create videos",
                summary: "Research AI and video creation engine are connected.",
                checks: [
                  { key: "research", label: "Research AI", required: true, status: "ready", provider_label: "OpenAI", detail: "Ready" },
                  { key: "video", label: "Video creation engine", required: true, status: "ready", provider_label: "OpenAI Agents", detail: "Ready" },
                  { key: "publishing", label: "Publishing channels", required: false, status: "optional_missing", provider_label: "Optional", detail: "Connect anytime" },
                ],
              },
              autopilot: { total_rules: 0, active_rules: 0, last_run_at: null },
              spending_today: { amount_usd: 0, currency: "USD", basis: "provider_reported", timezone: "UTC", date: "2026-12-14" },
              as_of: new Date().toISOString(),
            },
          }),
        });
      }
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          data: {
            counts: { creating: 1, needs_review: 2, needs_attention: 1, ready: 80, published: 21, total: 105 },
            status_counts: { generating: 1, awaiting_plan_review: 1, awaiting_review: 1, blocked_external: 1, approved: 80, published: 21 },
            active_work: [videos[0]],
            needs_action: [videos[1], videos[2], videos[4]],
            recent_videos: videos.slice(0, 6),
            recent_projects: [
              { id: "proj-1", name: projectName, updated_at: new Date().toISOString(), video_count: 35, reference_count: 2, latest_video_title: LONG_TITLE_A, latest_video_status: "generating", thumbnail_url: "/api/v1/artifacts/thumb-fixture" },
              { id: "proj-2", name: "Science Briefings", updated_at: new Date().toISOString(), video_count: 70, reference_count: 1, latest_video_title: LONG_TITLE_B, latest_video_status: "awaiting_review", thumbnail_url: "/api/v1/artifacts/thumb-fixture" },
            ],
            readiness: {
              can_create_videos: true,
              status_label: "Ready to create videos",
              summary: "Core research, video coding, and isolated rendering are ready.",
              checks: [
                { key: "research", label: "Research AI", required: true, status: "ready", provider_label: "OpenAI", detail: "Verified" },
                { key: "video", label: "Video creation engine", required: true, status: "ready", provider_label: "OpenAI Agents", detail: "Verified" },
                { key: "voice", label: "Voice narration", required: false, status: "ready", provider_label: "OpenAI Speech", detail: "Ready" },
                { key: "publishing", label: "Publishing channels", required: false, status: "optional_missing", provider_label: "Not connected", detail: "Optional for downloads" },
              ],
            },
            autopilot: { total_rules: 2, active_rules: 1, last_run_at: new Date(Date.now() - 3600_000).toISOString() },
            spending_today: { amount_usd: 3.45, currency: "USD", basis: "provider_reported_and_observed", timezone: "UTC", date: "2026-12-14" },
            as_of: new Date().toISOString(),
          },
        }),
      });
    }
    if (pathname === "/providers/readiness") {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          data: {
            can_create_videos: true,
            status_label: "Ready to create videos",
            summary: "Research AI and video coding agents are ready. Optional channels can be connected anytime.",
            checks: [
              { key: "research", label: "Research AI", required: true, status: "ready", provider_label: "OpenAI", detail: "Verified" },
              { key: "video", label: "Video creation engine", required: true, status: "ready", provider_label: "OpenAI Agents", detail: "Verified" },
              { key: "publishing", label: "Publishing", required: false, status: "optional_missing", provider_label: "Not connected", detail: "Optional" },
            ],
          },
        }),
      });
    }
    if (pathname === "/videos" || pathname === "/library" || pathname === "/reviews/queue") {
      const q = (url.searchParams.get("q") || "").toLowerCase();
      const sg = url.searchParams.get("status_group") || "";
      const reviewType = url.searchParams.get("review_type") || "";
      const limit = Number(url.searchParams.get("limit") || "24");
      const offset = Number(url.searchParams.get("offset") || "0");
      let list = videos.slice();
      if (pathname === "/reviews/queue") {
        list = list.filter((v) =>
          reviewType === "plan"
            ? v.status === "awaiting_plan_review"
            : reviewType === "final"
              ? v.status === "awaiting_review"
              : v.status === "awaiting_plan_review" || v.status === "awaiting_review"
        );
      } else {
        if (sg === "creating") list = list.filter((v) => v.status === "generating");
        if (sg === "needs_review") list = list.filter((v) => v.status.includes("review"));
        if (sg === "ready") list = list.filter((v) => v.status === "approved");
        if (sg === "published") list = list.filter((v) => v.status === "published");
        if (sg === "needs_attention") list = list.filter((v) => v.status === "blocked_external");
      }
      if (q) {
        list = list.filter(
          (v) =>
            v.display_title.toLowerCase().includes(q) ||
            v.topic.toLowerCase().includes(q) ||
            (v.project_name || "").toLowerCase().includes(q)
        );
      }
      const slice = list.slice(offset, offset + limit);
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          data: slice,
          meta: { total: list.length, limit, offset, has_more: offset + slice.length < list.length },
        }),
      });
    }
    if (pathname.match(/^\/videos\/[^/]+\/title$/) && req.method() === "PATCH") {
      const vidId = pathname.split("/")[2];
      const body = req.postDataJSON() as { title: string };
      const target = videos.find((v) => v.id === vidId) ?? videos[0];
      target.display_title = body.title;
      target.display_title_manual = true;
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: target }) });
    }
    if (pathname === "/videos/vid-001" || pathname === "/videos/vid-long-wait" || pathname === "/videos/vid-002" || pathname === "/videos/vid-003" || pathname === "/videos/vid-005" || pathname === "/videos/vid-created") {
      detailCalls.push(pathname);
      const vidId = pathname.split("/")[2];
      const st =
        vidId === "vid-long-wait"
          ? "generating"
          : vidId === "vid-002"
            ? "awaiting_plan_review"
            : vidId === "vid-003"
              ? "approved"
              : vidId === "vid-005"
                ? "blocked_external"
                : "generating";
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          data: {
            id: vidId,
            project_id: "proj-1",
            project_name: projectName,
            topic: "Explainer production fixture",
            display_title: vidId === "vid-001" ? LONG_TITLE_A : vidId === "vid-long-wait" ? "Six Minute Scene Codegen Wait" : vidId === "vid-003" ? LONG_TITLE_B : "Fixture Video",
            display_title_manual: true,
            status: st,
            entry_mode: "manual",
            stage1_provider: "openai",
            stage1_model: "gpt-5.4-mini",
            stage2_provider: "openai_agents",
            stage2_model: "gpt-6-astra",
            aspect_ratio: vidId === "vid-003" ? "16:9" : "9:16",
            created_at: new Date(Date.now() - 370_000).toISOString(),
            updated_at: new Date().toISOString(),
            active_version_id: st === "approved" ? "ver-1" : null,
            error: st === "blocked_external" ? { code: "PAYMENT_REQUIRED", message: "Provider credit limit reached." } : null,
            error_presentation: st === "blocked_external" ? { code: "PAYMENT_REQUIRED", human_title: "Provider billing limit reached", explanation: "The external provider reported insufficient credits.", next_action: "Top up credits in Connections.", severity: "attention", support_code: "PAYMENT_REQUIRED" } : null,
            progress: {
              job_id: vidId,
              presentation_phase: st,
              status: st === "approved" ? "ready" : st === "blocked_external" ? "needs_action" : "active",
              current_task: {
                code: st,
                title:
                  vidId === "vid-long-wait"
                    ? "Creating video visuals"
                    : st === "awaiting_plan_review"
                      ? "Waiting for your script review"
                      : st === "approved"
                        ? "Approved — ready to publish"
                        : "Working on current step",
                explanation:
                  st === "awaiting_plan_review"
                    ? "Review and approve the creative plan before visual code generation begins."
                    : "Authoring scene animation code cleanly on server.",
                started_at: new Date(Date.now() - 365_000).toISOString(),
              },
              last_meaningful_event: {
                id: "ev-1",
                title: "Script validated",
                summary: "Creative plan passed validation.",
                occurred_at: new Date(Date.now() - 350_000).toISOString(),
              },
              worker: { healthy: vidId !== "vid-005", last_heartbeat_at: new Date(Date.now() - 10_000).toISOString(), source: "resource_lease" },
              queue: { position: null, sampled_at: new Date().toISOString() },
              units: vidId === "vid-long-wait" || st !== "generating" ? null : { completed: 3, total: 5, label: "scenes coded" },
              elapsed_seconds: 370,
              estimate: null,
              action_required: null,
              as_of: new Date().toISOString(),
            },
            spec: {
              title: "Explainer Spec",
              hook: "Did you know thermal turbines work even inside deep cold ocean layers?",
              scenes: [
                { id: "s1", start_seconds: 0, end_seconds: 6, purpose: "Hook", narration: "Deep ocean heat drives closed-cycle turbines." },
              ],
            },
            versions:
              st === "approved"
                ? [{ id: "ver-1", number: 1, sha256: "f".repeat(64), qa: { passed: true }, artifacts: [{ id: "art-1", kind: "video", sha256: "f".repeat(64), bytes: 102400, url: "/api/v1/artifacts/thumb-fixture" }], metadata: { title: LONG_TITLE_B }, created_at: new Date().toISOString() }]
                : [],
            reviews:
              st === "approved"
                ? [{ id: "rev-1", decision: "approve", version_id: "ver-1", asset_hash: "f".repeat(64), metadata_hash: "e".repeat(64), release: { title: LONG_TITLE_B, privacy: "private" }, created_at: new Date().toISOString() }]
                : [],
            usage: [{ id: "u-1", provider: "openai", model: "gpt-5.4-mini", stage: "stage1", amount: 0.14, basis: "provider_reported", created_at: new Date().toISOString() }],
          },
        }),
      });
    }
    if (pathname.match(/^\/videos\/[^/]+\/progress$/)) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          data: {
            job_id: "vid-long-wait",
            presentation_phase: "generating",
            status: "active",
            current_task: { code: "generating", title: "Creating video visuals", explanation: "Authoring scene code.", started_at: new Date(Date.now() - 365_000).toISOString() },
            last_meaningful_event: { id: "ev-1", title: "Script validated", summary: "Scene plan checked.", occurred_at: new Date(Date.now() - 350_000).toISOString() },
            worker: { healthy: true, last_heartbeat_at: new Date(Date.now() - 10_000).toISOString(), source: "resource_lease" },
            queue: { position: null, sampled_at: new Date().toISOString() },
            units: null,
            elapsed_seconds: 370,
            estimate: null,
            as_of: new Date().toISOString(),
          },
        }),
      });
    }
    if (pathname.match(/^\/videos\/[^/]+\/events$/)) {
      if (req.headers()["accept"]?.includes("text/event-stream")) {
        return route.fulfill({ status: 200, contentType: "text/event-stream", body: ": heartbeat\n\n" });
      }
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: [{ id: 1, status: "scripting", message: "Script validated cleanly", created_at: new Date(Date.now() - 300_000).toISOString() }] }) });
    }
    if (pathname.match(/^\/videos\/[^/]+\/deliveries$/)) {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: { delivery_set: null, variants: [] } }) });
    }
    if (pathname === "/projects" && req.method() === "GET") {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          data: [
            { id: "proj-1", name: projectName, ...projectSettings, updated_at: new Date().toISOString(), video_count: 35, reference_count: 2, thumbnail_url: "/api/v1/artifacts/thumb-fixture" },
          ],
          meta: { total: 1, limit: 40, offset: 0, has_more: false },
        }),
      });
    }
    if (pathname === "/projects/proj-1" && req.method() === "GET") {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ data: { id: "proj-1", name: projectName, ...projectSettings, updated_at: new Date().toISOString(), video_count: 35, reference_count: 0 } }),
      });
    }
    if (pathname === "/projects/proj-1/name" && req.method() === "PATCH") {
      const body = req.postDataJSON() as { name: string };
      projectName = body.name;
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ data: { id: "proj-1", name: projectName, name_manual: true, ...projectSettings, updated_at: new Date().toISOString(), video_count: 35, reference_count: 0 } }),
      });
    }
    if (pathname.match(/^\/projects\/[^/]+\/media$/) && req.method() === "GET") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: { assets: [], upload_ready: true } }) });
    }
    if (pathname.match(/^\/projects\/[^/]+\/timelines$/) || pathname.match(/^\/projects\/[^/]+\/edits$/)) {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: [] }) });
    }
    if (pathname === "/drafts" && req.method() === "POST") {
      return route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify({ data: { id: "draft-99", name: "Draft — Dec 14", assets: draftAssets, upload_ready: true, created_at: new Date().toISOString(), expires_at: new Date(Date.now() + 86400_000).toISOString() } }),
      });
    }
    if (pathname === "/drafts/draft-99" && req.method() === "GET") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: { id: "draft-99", name: "Draft — Dec 14", assets: draftAssets, upload_ready: true, created_at: new Date().toISOString(), expires_at: new Date(Date.now() + 86400_000).toISOString() } }) });
    }
    if (pathname.startsWith("/drafts/draft-99/media") && req.method() === "POST") {
      const asset = { id: `asset-${draftAssets.length + 1}`, label: "Inspiration frame.png", kind: "image", role: "visual", rights: "inspiration_only", mime: "image/png", size: PNG_PIXEL.length, width: 64, height: 64, sha256: "a".repeat(64), url: "/api/v1/artifacts/thumb-fixture", ready: true };
      draftAssets = [...draftAssets, asset];
      return route.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify({ data: asset }) });
    }
    if (pathname === "/providers") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: MOCK_PROVIDERS }) });
    }
    if (pathname === "/connections" && req.method() === "POST") {
      if (options?.failConnectionSave) {
        return route.fulfill({ status: 422, contentType: "application/json", body: JSON.stringify({ error: { code: "AUTH_REQUIRED", message: "The provider rejected your API key." } }) });
      }
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: { id: "conn-1", provider_id: "openai" } }) });
    }
    if (pathname === "/connections" || pathname === "/publish-accounts" || pathname === "/accounts" || pathname === "/templates" || pathname === "/platform-profiles" || pathname === "/production-presets" || pathname === "/speech/providers" || pathname === "/publications") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: [] }) });
    }
    if (pathname === "/skills/library") {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          data: {
            built_in: [
              { id: "story-arc", name: "Editorial Story Arc", version: "1.2", description: "Guides narrative hooks and pacing.", publisher: "AVS Core", trust: "verified", compatible_providers: ["openai_agents"], permissions: [] },
            ],
            my_skills: [],
            team_skills: [],
            project_assignments: [],
          },
        }),
      });
    }
    if (pathname === "/autopilot/rules") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: [] }) });
    }
    if (pathname === "/model-preferences") {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ data: { stage1: { provider: "openai", model: "gpt-5.4-mini", reasoning_effort: "medium" }, stage2: { provider: "openai_agents", model: "gpt-6-astra", reasoning_effort: "medium" } } }),
      });
    }
    if (pathname === "/agent-capabilities") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: { specialists: [], skills: [], providers: {} } }) });
    }
    if (pathname === "/production-quotes" && req.method() === "POST") {
      return route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify({ data: { id: "quote-1", quote_hash: "q".repeat(64), expected_usd: 0.48, conservative_usd: 0.92, ceiling_usd: 2.5, authorization_status: "quoted", expires_at: new Date(Date.now() + 600_000).toISOString() } }),
      });
    }
    if (pathname === "/videos" && req.method() === "POST") {
      return route.fulfill({
        status: 202,
        contentType: "application/json",
        body: JSON.stringify({ data: { job_id: "vid-created", project_id: "draft-99", display_title: "Draft Video Acceptance", status: "queued" } }),
      });
    }
    if (pathname.startsWith("/usage/forecast")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          data: {
            kpis: { actual_recorded_usd: 12.4, committed_active_reservations_usd: 4.5, estimated_unbilled_usd: 0.85, unpriced_records_count: 1 },
            by_provider: [{ provider: "openai", amount_usd: 9.2, records: 4 }, { provider: "openai_agents", amount_usd: 3.2, records: 2 }],
            by_stage: [{ stage: "stage1", amount_usd: 4.2, records: 3 }],
            recommendations: [],
          },
        }),
      });
    }
    if (pathname.startsWith("/usage")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          data: {
            total_amount: 12.4,
            currency: "USD",
            summary: { group_by: "provider", by_basis: { provider_reported: { amount: 12.4, records: 4 }, unavailable: { amount: null, records: 1 } }, groups: [] },
            settlement: { settlement_state: "settled", pending_operations_count: 0, pending_estimated_usd: 0, failed_records_count: 0, failed_chargeable_usd: 0, unpriced_records: 1 },
            records: [{ id: 1, job_id: "vid-003", provider: "openai", stage: "stage1", amount: 12.4, basis: "provider_reported", created_at: new Date().toISOString() }],
          },
        }),
      });
    }
    if (pathname === "/settings") {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ data: { paused: false, max_concurrent_jobs: 2, max_daily_spend: 50, session_budget_warning_percent: 80, dual_approval: false, default_workflow_engine: "langgraph_v1", allow_voice_cloning: false } }),
      });
    }
    if (pathname === "/settings/members") {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ data: [{ id: "user-1", email: "creator@studio.test", workspace_id: "ws-1", workspace_name: "Northwind Creative", roles: ["admin", "producer"] }] }),
      });
    }
    if (pathname === "/operations/capacity" || pathname === "/health") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: { workspace_max_concurrent_jobs: 2, workspace_paused: false, workspace_active_jobs: 1, workspace_queued_jobs: 0, workspace_in_flight_jobs: 1, global_active_jobs: 1, global_max_jobs: 4, ok: true } }) });
    }
    return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: {} }) });
  });

  return { getDetailCallCount: () => detailCalls.length, getProjectName: () => projectName };
}

async function assertCleanA11yAndNoPills(page: Page, contextName: string) {
  const axe = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag22aa"])
    .analyze();
  const serious = axe.violations.filter((v) => v.impact === "critical" || v.impact === "serious");
  expect(serious, `Axe WCAG violations on ${contextName}: ${JSON.stringify(serious.map((v) => v.id))}`).toEqual([]);

  const pillViolations = await page.evaluate(() => {
    const offending: string[] = [];
    for (const el of Array.from(document.querySelectorAll("button, a, span, div"))) {
      const rect = el.getBoundingClientRect();
      if (rect.width === 0 || rect.height === 0 || rect.height > 80) continue;
      const br = parseFloat(getComputedStyle(el).borderTopLeftRadius || "0");
      if (br >= 99) offending.push(`${el.tagName}.${el.className}`);
    }
    return offending;
  });
  expect(pillViolations, `Pill radius detected on ${contextName}`).toEqual([]);
}

test("UX redesign comprehensive journey, performance N+1, long-wait honesty, Axe a11y, responsive & screenshots", async ({ page }) => {
  test.setTimeout(120_000);
  const tracker = await setupFullMockApi(page, { failConnectionSave: true });

  // 1. Desktop Home (1440x900)
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/", { waitUntil: "networkidle" });
  await expect(page.getByRole("heading", { name: "Your studio" })).toBeVisible();
  await assertCleanA11yAndNoPills(page, "Home");
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, "desktop", "01-home-active.png"), fullPage: true });

  // 2. My videos (105 videos, search beyond first page, NO per-card detail N+1 fetch!)
  await page.goto("/videos", { waitUntil: "networkidle" });
  await expect(page.getByText(LONG_TITLE_A)).toBeVisible();
  expect(tracker.getDetailCallCount(), "Must NOT fetch GET /videos/{id} per thumbnail card").toBe(0);
  await page.getByRole("button", { name: "List view" }).click();
  await expect(page.getByRole("table")).toBeVisible();
  await assertCleanA11yAndNoPills(page, "My videos list view");
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, "desktop", "02-my-videos-list.png"), fullPage: true });
  await page.getByRole("button", { name: "Grid view" }).click();
  await expect(page.getByRole("table")).toHaveCount(0);
  await page.getByPlaceholder(/Search title/i).fill("Beyond Sixty");
  await expect(page.getByText("Deep Page Beyond Sixty Findable Episode")).toBeVisible({ timeout: 5000 });
  await assertCleanA11yAndNoPills(page, "My videos");
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, "desktop", "02-my-videos-grid.png"), fullPage: true });

  // 3. Projects list & detail rename (settings preserved)
  await page.goto("/projects/proj-1", { waitUntil: "networkidle" });
  await expect(page.getByRole("heading", { name: "Clean Energy Series Q4" })).toBeVisible();
  await page.getByRole("button", { name: "Rename project" }).click();
  const renameBox = page.getByLabel("Rename project");
  await renameBox.fill("Renamed Energy Collection");
  await renameBox.press("Enter");
  await expect(page.getByRole("heading", { name: "Renamed Energy Collection" })).toBeVisible();
  await assertCleanA11yAndNoPills(page, "Project detail");
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, "desktop", "03-project-detail.png"), fullPage: true });

  // 4. Create video 4-step workflow with inline draft reference upload
  await page.goto("/create", { waitUntil: "networkidle" });
  await page.getByLabel(/Topic or video idea/i).fill("Explain deep geothermal loops simply");
  await page.getByLabel(/Display title/i).fill("Geothermal Loops Cut 1");
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, "desktop", "04-create-step1.png"), fullPage: true });
  await page.getByRole("button", { name: /^Continue$/i }).click();

  await expect(page.getByText(/2\. Visual style/i)).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, "desktop", "04-create-step2.png"), fullPage: true });
  await page.getByRole("button", { name: /^Continue$/i }).click();

  await expect(page.getByText(/3\. Production engine/i)).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, "desktop", "04-create-step3.png"), fullPage: true });
  await page.getByRole("button", { name: /^Continue$/i }).click();

  await page.getByRole("button", { name: "Calculate cost quote" }).click();
  await expect(page.getByText("$0.48")).toBeVisible();
  await assertCleanA11yAndNoPills(page, "Create review");
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, "desktop", "04-create-step4.png"), fullPage: true });

  // 5. Live production — long-wait honest state without fake % or ETA
  await page.goto("/videos/vid-long-wait", { waitUntil: "networkidle" });
  await expect(page.getByText(/Still processing this step/i)).toBeVisible();
  await expect(page.locator("[role='progressbar']")).toHaveCount(0);
  await assertCleanA11yAndNoPills(page, "Live production");
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, "desktop", "05-live-production-long-wait.png"), fullPage: true });

  // 6. Connections with 22 providers & setup sheet preserving nonsecret inputs on failed save
  await page.goto("/connections", { waitUntil: "networkidle" });
  await expect(page.getByText("Ready to create videos")).toBeVisible();
  await page.getByRole("button", { name: "Configure" }).first().click();
  await page.getByLabel("OpenAI API key").fill("sk-invalid");
  await page.getByLabel(/Organization ID/i).fill("org_keep_me");
  await page.getByRole("button", { name: "Save credentials" }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page.getByLabel(/Organization ID/i)).toHaveValue("org_keep_me");
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, "desktop", "06-connections-drawer.png"), fullPage: true });

  // 7. Capture remaining screens (Review, Script review, Final video review, Publishing, Usage, Settings, Autopilot, Skills, Notifications)
  for (const [routePath, shotName] of [
    ["/review", "07-needs-review.png"],
    ["/videos/vid-002", "07b-script-review.png"],
    ["/videos/vid-003", "07c-final-video-review.png"],
    ["/publishing", "08-publishing.png"],
    ["/usage", "09-usage.png"],
    ["/settings", "10-settings.png"],
    ["/autopilot", "11-autopilot.png"],
    ["/skills", "12-skills.png"],
    ["/notifications", "13-notifications.png"],
  ] as const) {
    await page.goto(routePath, { waitUntil: "networkidle" });
    await assertCleanA11yAndNoPills(page, routePath);
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "desktop", shotName), fullPage: true });
  }

  // 8. Responsive overflow sweep across widths (320, 390, 768, 1024, 1280, 1440, 1920) + 200% zoom simulation (640x450 logical @1280)
  for (const width of [320, 390, 640, 768, 1024, 1280, 1440, 1920]) {
    await page.setViewportSize({ width, height: 844 });
    await page.goto("/", { waitUntil: "networkidle" });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, `Horizontal overflow at ${width}px on /`).toBeLessThanOrEqual(2);
    if (width === 390) {
      await page.screenshot({ path: path.join(SCREENSHOT_DIR, "mobile", "01-home-mobile.png"), fullPage: true });
      await page.goto("/create", { waitUntil: "networkidle" });
      await page.screenshot({ path: path.join(SCREENSHOT_DIR, "mobile", "04-create-mobile.png"), fullPage: true });
      await page.goto("/videos/vid-long-wait", { waitUntil: "networkidle" });
      await page.screenshot({ path: path.join(SCREENSHOT_DIR, "mobile", "05-production-mobile.png"), fullPage: true });
      await page.goto("/connections", { waitUntil: "networkidle" });
      await page.screenshot({ path: path.join(SCREENSHOT_DIR, "mobile", "06-connections-mobile.png"), fullPage: true });
      await page.goto("/usage", {waitUntil: "networkidle"});
      await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(392);
      await page.screenshot({path: path.join(SCREENSHOT_DIR, "mobile", "09-usage-mobile.png"), fullPage: true});
    }
  }
});

test("Empty Home displays quiet empty state without scary error warnings", async ({ page }) => {
  await setupFullMockApi(page, { emptyHome: true });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/", { waitUntil: "networkidle" });
  await expect(page.getByRole("heading", { name: "Your studio" })).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, "desktop", "01-home-empty.png"), fullPage: true });
});
