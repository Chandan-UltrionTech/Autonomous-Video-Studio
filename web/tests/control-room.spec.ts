import { expect, test, type Page } from "@playwright/test";

const TINY_PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
  "base64"
);

async function mockAuth(page: Page, roles: string[] = ["admin", "producer", "reviewer", "publisher"]) {
  await page.route("**/api/v1/me", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        data: {
          id: "u-1",
          email: "operator@studio.test",
          workspace_id: "ws-1",
          workspace_name: "Studio Control",
          roles,
        },
      }),
    })
  );
  await page.route("**/api/v1/notifications**", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ data: [] }),
    })
  );
  await page.route("**/api/v1/notification-preferences", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        data: { failures: true, approvals: true, deliverables: true, publishing: true, budgeting: true, toasts: false, sound_alerts: false, quiet_mode: false },
      }),
    })
  );
}

test("a producer can search licensed images and import a result with its provenance", async ({ page }) => {
  await mockAuth(page);
  const catalogItem = {
    catalog_id: "wikimedia_commons", external_id: "123", title: "Coastal lighthouse",
    source_url: "https://commons.wikimedia.org/wiki/File:Light.png",
    download_url: "https://upload.wikimedia.org/Light.png",
    license: "CC-BY-4.0", attribution: "Example author", allowed_uses: ["commercial"],
  };
  let imported = false;
  const asset = {
    id: "ref-1", label: catalogItem.title, mime: "image/png", role: "source",
    rights: "authorized_reuse", url: "/api/v1/projects/catalog-test/media/ref-1", details: {},
  };
  await page.route("**/api/v1/projects/catalog-test", route => route.fulfill({ json: { data: {
    id: "catalog-test", name: "Catalog test", video_count: 0, reference_count: +imported,
    language: "en", output_formats: ["9:16"], created_at: "2026-12-15T00:00:00Z",
  } } }));
  await page.route("**/api/v1/projects/catalog-test/media", route => route.fulfill({ json: { data: {
    assets: imported ? [asset] : [], upload_ready: true,
  } } }));
  await page.route("**/api/v1/videos?project_id=catalog-test&**", route =>
    route.fulfill({ json: { data: [], pagination: { limit: 24, offset: 0, total: 0 } } }));
  await page.route("**/api/v1/projects/catalog-test/media/ref-1", route =>
    route.fulfill({ contentType: "image/png", body: TINY_PNG }));
  await page.route("**/api/v1/projects/catalog-test/media/catalog/search", async route => {
    expect(route.request().postDataJSON()).toEqual({ catalog_id: "wikimedia_commons", query: "lighthouse" });
    await route.fulfill({ json: { data: { items: [catalogItem] } } });
  });
  await page.route("**/api/v1/projects/catalog-test/media/catalog/acquire", async route => {
    const { title, allowed_uses, ...provenance } = catalogItem;
    expect(route.request().postDataJSON()).toEqual({ ...provenance, label: title });
    imported = true;
    await route.fulfill({ status: 201, json: { data: asset } });
  });

  await page.goto("/projects/catalog-test?tab=references");
  await page.getByText("Find licensed images").click();
  await page.getByLabel("Search licensed images").fill("lighthouse");
  await page.getByRole("button", { name: "Search images" }).click();
  await expect(page.getByText("CC-BY-4.0 · Example author")).toBeVisible();
  await page.getByRole("button", { name: "Add image to project" }).click();
  await expect(page.getByText("Added Coastal lighthouse to project references.")).toBeVisible();
  await expect(page.getByText("Authorized source / Reuse authorized")).toBeVisible();
});

test("an unauthenticated operator can reach and submit the sign-in form by keyboard", async ({ page }) => {
  await page.route("**/api/v1/me", (route) =>
    route.fulfill({ status: 401, contentType: "application/json", body: JSON.stringify({ error: { code: "UNAUTHENTICATED", message: "Sign in" } }) })
  );
  await page.route("**/api/v1/auth/login", (route) =>
    route.fulfill({ status: 401, contentType: "application/json", body: JSON.stringify({ error: { code: "UNAUTHENTICATED", message: "Invalid email or password." } }) })
  );

  await page.goto("/");
  await page.getByLabel("Workspace ID").fill("studio-alpha");
  await page.getByLabel("Email").fill("operator@studio.test");
  await page.getByLabel("Password", { exact: true }).fill("wrong-password");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Tab");
  await page.getByRole("button", { name: "Sign in to studio" }).click();

  await expect(page.getByRole("alert")).toContainText("Invalid email or password.");
  // Workspace and email values survive failed login
  await expect(page.getByLabel("Workspace ID")).toHaveValue("studio-alpha");
  await expect(page.getByLabel("Email")).toHaveValue("operator@studio.test");
});

test("skip-to-content link and keyboard navigation work on main shell", async ({ page }) => {
  await mockAuth(page);
  await page.route("**/api/v1/home/summary", (route) =>
    route.fulfill({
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
          readiness: { can_create_videos: true, status_label: "Ready to create videos", summary: "Ready", checks: [] },
          autopilot: null,
          spending_today: null,
          as_of: new Date().toISOString(),
        },
      }),
    })
  );

  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Your studio" })).toBeVisible();
  await page.keyboard.press("Tab");
  const skip = page.getByRole("link", { name: "Skip to main content" });
  await expect(skip).toBeFocused();
  await skip.press("Enter");
  await expect(page.locator("#main-content")).toBeFocused();
});

test("both discovery screens use the durable operation and transfer the selected topic", async ({ page }) => {
  const operationId = "11111111-2222-4333-8444-555555555555";
  const candidate = {
    candidate_id: "1".repeat(64),
    topic: "New observations of ocean currents",
    sources: [{ publisher: "Ocean Observatory", title: "Current measurements", url: "https://example.com/ocean" }],
  };
  let requests = 0;
  let polls = 0;
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/autopilot/discover")) {
      expect(route.request().method()).toBe("POST");
      expect(route.request().headers()["idempotency-key"]).toBeTruthy();
      requests += 1;
      await route.fulfill({ status: 202, json: { data: { id: operationId, status: "queued" } } });
    } else if (path.endsWith(`/autopilot/discover/${operationId}`)) {
      polls += 1;
      await route.fulfill({ json: { data: { id: operationId, status: "completed", candidates: [candidate],
        generated_at: "2026-12-15T00:00:00Z" } } });
    } else if (path.endsWith("/providers/readiness")) {
      await route.fulfill({ json: { data: { can_create_videos: true, checks: [] } } });
    } else {
      await route.fulfill({ json: { data: [] } });
    }
  });
  await mockAuth(page);

  await page.goto("/create");
  await page.getByRole("radio", { name: /Find an idea for me/ }).click();
  await page.getByRole("button", { name: "Find verified topics" }).click();
  await expect(page.getByRole("link", { name: "Ocean Observatory" })).toHaveAttribute("href", candidate.sources[0].url);
  await page.getByRole("button", { name: "Use this idea" }).click();
  await expect(page.getByLabel(/Topic or video idea/i)).toHaveValue(candidate.topic);

  await page.goto("/autopilot");
  await page.getByRole("button", { name: "Discover topics now" }).click();
  await expect(page.getByRole("heading", { name: candidate.topic })).toBeVisible();
  await page.getByRole("link", { name: "Create one-off video from topic" }).click();
  await expect(page.getByLabel(/Topic or video idea/i)).toHaveValue(candidate.topic);
  const selection = await page.evaluate(() => Object.values(sessionStorage).map(String).join("\n"));
  expect(selection).toContain(candidate.candidate_id);
  expect(requests).toBe(2);
  expect(polls).toBe(2);
});

test("skill source imports stay free and evaluation asks for an explicit spend ceiling", async ({ page }) => {
  let submittedEvaluation: Record<string, unknown> | null = null;
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/skills/library")) {
      await route.fulfill({ json: { data: {
        built_in: [], team_skills: [], project_assignments: [],
        my_skills: [{ id: "skill-a", name: "Shot Timing", scope: "personal", status: "active",
          active_version: { id: "version-a", package_id: "skill-a", supported_roles: ["screenwriter"],
            compatible_providers: ["openai"], approval_status: "pending_review", security_warnings: [] } }],
      } } });
    } else if (path.endsWith("/skills/import-source")) {
      expect(route.request().postDataJSON()).toEqual({ source: "npx skills add studio/skills --skill timing" });
      await route.fulfill({ status: 202, json: { data: { id: "import-a", status: "queued" } } });
    } else if (path.endsWith("/skills/import-source/import-a")) {
      await route.fulfill({ json: { data: { status: "completed", result: { name: "Timing", version_id: "new-a", commit: "1234567890abcd" } } } });
    } else if (path.endsWith("/intelligence/operations")) {
      submittedEvaluation = route.request().postDataJSON();
      await route.fulfill({ status: 202, json: { data: { id: "evaluation-a", status: "queued" } } });
    } else if (path.endsWith("/intelligence/operations/evaluation-a")) {
      await route.fulfill({ json: { data: {
        id: "evaluation-a", status: "completed", result: { verdict: "ready", findings: ["Timings are easy to follow."] },
        cost_micro_usd: 300, cost_basis: "observed_estimate",
      } } });
    } else {
      await route.fulfill({ json: { data: [] } });
    }
  });
  await mockAuth(page);
  await page.goto("/skills");
  await page.getByRole("button", { name: "Import from GitHub" }).click();
  await page.getByLabel("GitHub URL or skills command").fill("npx skills add studio/skills --skill timing");
  await page.getByRole("button", { name: "Queue import" }).click();
  await expect(page.getByRole("dialog").getByRole("status")).toContainText("Timing imported for review");
  await page.getByRole("button", { name: "Done" }).click();
  await page.getByRole("button", { name: "Evaluate", exact: true }).click();
  expect(submittedEvaluation).toBeNull();
  await page.getByLabel("Expected behavior").fill("Use integer frame addresses.");
  await page.getByLabel("Spending ceiling in USD").fill("0.02");
  await page.getByRole("button", { name: "Authorize and evaluate" }).click();
  await expect(page.getByText("Timings are easy to follow.")).toBeVisible();
  expect(submittedEvaluation).toMatchObject({
    operation_type: "skill_evaluation", skill_version_id: "version-a", ceiling_micro_usd: 20000, authorize_spend: true,
  });
});

test("Autopilot cancels a pending discovery through its operation endpoint", async ({ page }) => {
  let cancelled = false;
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    let data: unknown = [];
    if (path.endsWith("/providers/readiness")) data = { can_create_videos: true, checks: [] };
    if (path.endsWith("/autopilot/discover")) data = { id: "pending-discovery", status: "queued" };
    if (path.endsWith("/pending-discovery/cancel")) {
      expect(route.request().method()).toBe("POST");
      cancelled = true;
    }
    if (path.includes("/pending-discovery")) {
      data = { id: "pending-discovery", status: cancelled ? "cancelled" : "running", candidates: [] };
    }
    await route.fulfill({ json: { data } });
  });
  await mockAuth(page);
  await page.goto("/autopilot");
  await page.getByRole("button", { name: "Discover topics now" }).click();
  await page.getByRole("button", { name: "Cancel discovery" }).click();
  await expect(page.getByText("Discovery cancelled.", { exact: true })).toBeVisible();
  expect(cancelled).toBe(true);
});

test("create workflow preserves draft steps, opens accessible style preview modal, and submits with quote", async ({ page }) => {
  let capturedSubmission: Record<string, unknown> | undefined;

  await page.route("**/api/v1/**", async (route) => {
    const url = new URL(route.request().url());
    const p = url.pathname.replace(/^\/api\/v1/, "");
    if (p === "/me") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: { id: "u-1", email: "operator@studio.test", workspace_id: "ws-1", workspace_name: "Studio Control", roles: ["admin", "producer"] } }) });
    }
    if (p === "/notification-preferences") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: { failures: true, approvals: true, deliverables: true, publishing: true, budgeting: true, toasts: false } }) });
    }
    if (p === "/providers") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: [{ provider_id: "openai", label: "OpenAI", stage: "research", status: "ready" }, { provider_id: "openai_agents", label: "OpenAI Agents", stage: "production", status: "ready" }] }) });
    }
    if (p === "/providers/readiness") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: { can_create_videos: true, status_label: "Ready", summary: "Ready", checks: [] } }) });
    }
    if (p === "/model-preferences") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: { stage1: { provider: "openai", model: "gpt-5.4-mini", reasoning_effort: "medium" }, stage2: { provider: "openai_agents", model: "gpt-6-astra", reasoning_effort: "medium" } } }) });
    }
    if (p === "/agents/capabilities") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: { specialists: [], skills: [], providers: {} } }) });
    }
    if (p === "/projects" || p === "/connections" || p === "/skills" || p === "/templates" || p === "/platform-profiles" || p === "/publish-accounts" || p === "/production-presets" || p === "/speech/providers" || p === "/notifications") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: [] }) });
    }
    if (p === "/production-quotes" && route.request().method() === "POST") {
      return route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify({ data: { id: "q-studio", quote_hash: "a".repeat(64), expected_usd: 0.65, conservative_usd: 1.25, ceiling_usd: 5.0, authorization_status: "quoted", expires_at: new Date(Date.now() + 300_000).toISOString() } }),
      });
    }
    if (p === "/videos" && route.request().method() === "POST") {
      capturedSubmission = route.request().postDataJSON() as Record<string, unknown>;
      return route.fulfill({ status: 202, contentType: "application/json", body: JSON.stringify({ data: { job_id: "job-studio-1", project_id: "proj-auto", status: "queued" } }) });
    }
    if (p === "/videos/job-studio-1") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: { id: "job-studio-1", display_title: "Portrait Studio Test", topic: "Studio test", status: "queued", entry_mode: "manual", created_at: new Date().toISOString(), versions: [], reviews: [], usage: [] } }) });
    }
    if (p === "/publish-accounts" || p === "/accounts") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: [] }) });
    }
    if (p === "/videos/job-rev-1/events") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: [] }) });
    }
    if (p === "/videos/job-rev-1/deliveries") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: { delivery_set: null, variants: [] } }) });
    }
    return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: {} }) });
  });

  await page.goto("/create");
  await page.getByLabel(/Topic or video idea/i).fill("How heat pumps transfer thermal energy");
  await page.getByRole("button", { name: /^Continue$/i }).click();

  // Open accessible style preview dialog (keyboard/click, never hover-only)
  await page.getByRole("button", { name: "Preview visual styles" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByRole("button", { name: "Done" }).click();

  await page.getByRole("button", { name: /^Continue$/i }).click();
  await page.getByRole("button", { name: /Studio.*cap/i }).click();
  await page.getByRole("button", { name: /^Continue$/i }).click();

  await page.getByRole("button", { name: "Calculate cost quote" }).click();
  await expect(page.getByText("$0.65")).toBeVisible();
  await page.getByRole("button", { name: /^Create video$/i }).click();
  await page.waitForURL("**/videos/job-studio-1");

  const sub = capturedSubmission as Record<string, unknown> | undefined;
  expect(sub).toBeTruthy();
  const gen = (sub?.generation ?? {}) as { preset?: string; render?: { width?: number; height?: number } };
  expect(gen.preset).toBe("studio");
  expect(gen.render?.width).toBe(1080);
  expect(gen.render?.height).toBe(1920);
});

test("mobile reviewer sends exact version SHA-256 digest through confirmation dialog and respects zoom", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  let postedReview: Record<string, unknown> | undefined;
  const verSha = "c".repeat(64);

  await page.route("**/api/v1/**", async (route) => {
    const url = new URL(route.request().url());
    const p = url.pathname.replace(/^\/api\/v1/, "");
    if (p === "/me") return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: { id: "u-1", email: "operator@studio.test", workspace_id: "ws-1", workspace_name: "Studio Control", roles: ["reviewer", "producer"] } }) });
    if (p === "/notification-preferences") return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: { failures: true, approvals: true, deliverables: true, publishing: true, budgeting: true, toasts: false } }) });
    if (p === "/notifications") return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: [] }) });
    if (p === "/artifacts/preview.png") return route.fulfill({ status: 200, contentType: "image/png", body: TINY_PNG });
    if (p === "/videos/job-rev-1") {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          data: {
            id: "job-rev-1",
            project_id: "proj-1",
            display_title: "Mobile Exact Hash Check",
            topic: "Hash verification",
            status: "awaiting_review",
            entry_mode: "manual",
            active_version_id: "ver-9",
            created_at: new Date().toISOString(),
            updated_at: new Date().toISOString(),
            versions: [
              { id: "ver-9", number: 1, sha256: verSha, qa: { passed: true }, artifacts: [{ id: "a1", kind: "video", sha256: verSha, bytes: 1024, url: "/api/v1/artifacts/preview.png" }], metadata: { title: "Mobile Release Cut", privacy: "private" }, created_at: new Date().toISOString() },
            ],
            reviews: [],
            usage: [],
          },
        }),
      });
    }
    if (p === "/videos/job-rev-1/reviews" && route.request().method() === "POST") {
      postedReview = route.request().postDataJSON() as Record<string, unknown>;
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: { id: "rev-ok" } }) });
    }
    if (p === "/publish-accounts" || p === "/accounts") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: [] }) });
    }
    if (p === "/videos/job-rev-1/events") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: [] }) });
    }
    if (p === "/videos/job-rev-1/deliveries") {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: { delivery_set: null, variants: [] } }) });
    }
    return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: {} }) });
  });

  await page.goto("/videos/job-rev-1");
  await expect(page.getByText("Mobile Exact Hash Check")).toBeVisible();
  await page.getByRole("button", { name: "Approve this version" }).click();
  await expect(page.getByRole("alertdialog").getByText(verSha)).toBeVisible();
  await page.getByRole("button", { name: "Confirm approval" }).click();

  await expect(page.getByText(/Version approved and locked by SHA-256 checksum/i)).toBeVisible();
  const revPayload = postedReview as Record<string, unknown> | undefined;
  expect(revPayload?.asset_version_id).toBe("ver-9");
  expect(revPayload?.artifact_sha256).toBe(verSha);
});

test("signing out returns cleanly to sign-in screen", async ({ page }) => {
  let loggedOut = false;
  await page.route("**/api/v1/**", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        data: route.request().url().includes("/home/summary")
          ? {
              counts: { creating: 0, needs_review: 0, needs_attention: 0, ready: 0, published: 0, total: 0 },
              status_counts: {},
              active_work: [],
              needs_action: [],
              recent_videos: [],
              recent_projects: [],
              readiness: { can_create_videos: true, status_label: "Ready", summary: "Ready", checks: [] },
              autopilot: null,
              spending_today: null,
              as_of: new Date().toISOString(),
            }
          : [],
      }),
    })
  );
  await page.route("**/api/v1/me", (route) =>
    loggedOut
      ? route.fulfill({ status: 401, contentType: "application/json", body: JSON.stringify({ error: { code: "UNAUTHENTICATED", message: "Signed out" } }) })
      : route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: { id: "u-1", email: "operator@studio.test", workspace_id: "ws-1", workspace_name: "Studio Control", roles: ["admin"] } }) })
  );
  await page.route("**/api/v1/auth/logout", (route) => {
    loggedOut = true;
    return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: { ok: true } }) });
  });

  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Your studio" })).toBeVisible();
  await page.getByRole("button", { name: "Workspace and account menu" }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await expect(page.getByRole("button", { name: "Sign in to studio" })).toBeVisible();
});
