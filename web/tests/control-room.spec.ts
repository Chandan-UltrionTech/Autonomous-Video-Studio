import { expect, test, type Page } from "./browser-checks";

const TINY_PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
  "base64"
);

async function mockAuth(page: Page, roles: string[] = ["admin", "producer", "reviewer", "publisher"], noSpend = false) {
  await page.route("**/api/v1/publish-accounts", route => route.fulfill({ json: { data: [] } }));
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
          no_spend: noSpend,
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
  await page.getByRole("textbox", {name: "Workspace", exact: true}).fill("studio-alpha");
  await page.getByLabel("Email").fill("operator@studio.test");
  await page.getByLabel("Password", { exact: true }).fill("wrong-password");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Tab");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();

  await expect(page.getByRole("alert")).toContainText("Invalid email or password.");
  // Workspace and email values survive failed login
  await expect(page.getByRole("textbox", {name: "Workspace", exact: true})).toHaveValue("studio-alpha");
  await expect(page.getByLabel("Email")).toHaveValue("operator@studio.test");
});

test("workspace reference reuse pins the selected digest and confirms rights", async ({ page }) => {
  const source = { id: "library-item", label: "Coastal light", role: "source", mime: "image/png",
    url: "/api/v1/projects/source/media/library-item", project_name: "Coastal series", project_id: "source",
    sha256: "a".repeat(64), license: "CC-BY-4.0" };
  await mockAuth(page);
  let reuseCount = 0;
  let retained = false;
  const version = { id: "version-1", name: "coast", number: 1, family_id: "series" };
  await page.route("**/api/v1/**", async route => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    if (path.endsWith("/projects/library-target")) {
      await route.fulfill({ json: { data: { id: "library-target", name: "Target", output_formats: ["9:16"] } } });
    } else if (path.endsWith("/projects/library-target/media")) {
      await route.fulfill({ json: { data: { assets: [], upload_ready: false } } });
    } else if (path.endsWith("/production-library/assets")) {
      expect(url.searchParams.get("q")).toBe("coast");
      await route.fulfill({ json: { data: { items: [retained ? { ...source, version } : source], has_more: false } } });
    } else if (path.endsWith("/library-item/versions")) {
      expect(route.request().postDataJSON()).toEqual({ name: "coast", expected_sha256: source.sha256, confirm_reuse_rights: true });
      retained = true;
      await route.fulfill({ status: 201, json: { data: version } });
    } else if (path.endsWith("/library-item/reuse")) {
      reuseCount++;
      expect(route.request().postDataJSON()).toEqual({ schema_version: "1.0", project_id: "library-target",
        expected_sha256: source.sha256, confirm_reuse_rights: true });
      await route.fulfill({ status: 201, json: { data: source } });
    } else if (path.endsWith("/media/library-item")) {
      await route.fulfill({ contentType: "image/png", body: TINY_PNG });
    } else if (path.endsWith("/me")) {
      await route.fallback();
    } else {
      await route.fulfill({ json: { data: [] } });
    }
  });
  await page.goto("/projects/library-target?tab=references");
  await page.getByText("Reuse a workspace reference").click();
  await page.getByLabel("Reference name").fill("coast");
  await page.getByRole("button", { name: "Search workspace references" }).click();
  await expect(page.getByText("Coastal series · CC-BY-4.0")).toBeVisible();
  await page.getByRole("button", { name: "Use in this project" }).click();
  expect(reuseCount).toBe(0);
  await page.getByRole("button", { name: "Confirm reuse rights and add" }).click();
  await expect(page.getByText("Added Coastal light to project references.")).toBeVisible();
  expect(reuseCount).toBe(1);
  await page.getByRole("button", { name: "Save in production library" }).click();
  await page.getByLabel("Library name").fill("coast");
  expect(retained).toBe(false);
  await page.getByRole("button", { name: "Confirm rights and retain version" }).click();
  await expect(page.getByText("coast v1")).toBeVisible();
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

test("discovery reconnects to the same operation after a lost status request", async ({ page }) => {
  let posts = 0;
  let polls = 0;
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/autopilot/discover")) {
      posts += 1;
      await route.fulfill({ status: 202, json: { data: { id: "retained-discovery", status: "queued" } } });
    } else if (path.endsWith("/autopilot/discover/retained-discovery")) {
      polls += 1;
      if (polls === 1) {
        await route.abort("failed");
      } else {
        await route.fulfill({ json: { data: { id: "retained-discovery", status: "completed", candidates: [] } } });
      }
    } else {
      await route.fulfill({ json: { data: [] } });
    }
  });
  await mockAuth(page);
  await page.goto("/create");
  await page.getByRole("radio", { name: /Find an idea for me/ }).click();
  await page.getByRole("button", { name: "Find verified topics" }).click();
  await expect.poll(() => polls).toBe(1);
  await page.getByRole("button", { name: "Check discovery results" }).click();
  await expect(page.getByText("No source-backed ideas matched this search.")).toBeVisible();
  expect(posts).toBe(1);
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
            compatible_providers: ["openai"], approval_status: "pending_review", security_warnings: [],
            file_manifest: ["SKILL.md", "references/pacing.md", "scripts/helper.py"] } }],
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
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.getByRole("dialog").getByRole("status")).toContainText("Timing imported for review");
  await page.getByRole("button", { name: "Done" }).click();
  await page.getByText("Package files (3)", { exact: true }).click();
  await expect(page.getByText("scripts/helper.py", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "Download complete package" })).toHaveAttribute(
    "href", "/api/v1/skills/skill-a/download?version_id=version-a",
  );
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

test("GitHub import offers pinned skill choices and a recoverable failure", async ({ page }) => {
  const commit = "c".repeat(40);
  const repository = "https://github.com/owner/skills";
  const selected = `${repository}/blob/${commit}/skills/shot-director/SKILL.md`;
  const submissions: { source: string; key?: string }[] = [];
  await page.route("**/api/v1/**", async (route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    let data: unknown = [];
    if (path.endsWith("/skills/library")) {
      data = { built_in: [], my_skills: [], team_skills: [], project_assignments: [] };
    } else if (path.endsWith("/skills/import-source")) {
      submissions.push({ source: req.postDataJSON().source, key: req.headers()["idempotency-key"] });
      return route.fulfill({ status: 202, json: { data: { id: `import-${submissions.length}`, status: "queued" } } });
    } else if (path.endsWith("/skills/import-source/import-1")) {
      data = { status: "completed", result: { repository, commit, choices: [
        { path: "skills/shot-director/SKILL.md", source: selected },
        { path: "skills/still-to-film/SKILL.md", source: `${repository}/blob/${commit}/skills/still-to-film/SKILL.md` },
      ] } };
    } else if (path.endsWith("/skills/import-source/import-2")) {
      data = { status: "failed", error: { message: "GitHub could not be reached. Try again." } };
    } else if (path.endsWith("/skills/import-source/import-3")) {
      data = { status: "completed", result: { name: "Shot Director", version_id: "version-1", commit, approval_status: "flagged" } };
    }
    return route.fulfill({ json: { data } });
  });
  await mockAuth(page);
  await page.goto("/skills");
  await page.getByRole("button", { name: "Import from GitHub" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("GitHub URL or skills command").fill(repository);
  await dialog.getByRole("button", { name: "Continue" }).click();
  await expect(dialog.getByRole("status")).toContainText("multiple skills");
  await expect(dialog.getByRole("button", { name: "Import selected skill" })).toBeDisabled();
  await dialog.getByLabel("Choose a skill").selectOption({ label: "skills/shot-director/SKILL.md" });
  await dialog.getByRole("button", { name: "Import selected skill" }).click();
  await expect(dialog.getByRole("alert")).toContainText("GitHub could not be reached");
  await dialog.getByRole("button", { name: "Try again" }).click();
  await expect(dialog.getByRole("status")).toContainText("Shot Director imported for review");
  await expect(dialog.getByText(/blocked it from use/)).toBeVisible();
  expect(submissions.map(({ source }) => source)).toEqual([repository, selected, selected]);
  expect(submissions.every(({ key }) => Boolean(key))).toBe(true);
  expect(new Set(submissions.map(({ key }) => key)).size).toBe(3);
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

for (const withReview of [false, true]) {
test(withReview ? "custom workflow submits an opted-in independent script review" :
  "create workflow preserves draft steps, opens accessible style preview modal, and submits with quote", async ({ page }) => {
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
  if (withReview) {
    await page.getByRole("radio", { name: /Customize everything/ }).click();
    await page.getByRole("tab", { name: "Workflow & skills" }).click();
    await page.getByText(/Independent script review/).click();
  }
  await page.getByRole("button", { name: /^Continue$/i }).click();

  await page.getByRole("button", { name: "Calculate cost quote" }).click();
  await expect(page.getByText("$0.65")).toBeVisible();
  await page.getByRole("button", { name: /^Create video$/i }).click();
  await page.waitForURL("**/videos/job-studio-1");

  const sub = capturedSubmission as Record<string, unknown> | undefined;
  expect(sub).toBeTruthy();
  expect(Boolean((sub?.execution as { script_review?: boolean })?.script_review)).toBe(withReview);
  const gen = (sub?.generation ?? {}) as { preset?: string; render?: { width?: number; height?: number } };
  expect(gen.preset).toBe("studio");
  expect(gen.render?.width).toBe(1080);
  expect(gen.render?.height).toBe(1920);
});

}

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
              { id: "ver-9", number: 1, sha256: verSha, qa: { passed: true, analysis: { integrated_loudness_lufs: -16.3, true_peak_dbtp: -1.5 }, creative_qa: {
                coverage: { samples: [], audio: "measured_levels", budget_limited: true, full_av_review: false },
              } }, artifacts: [{ id: "a1", kind: "video", sha256: verSha, bytes: 1024, url: "/api/v1/artifacts/preview.png" }], metadata: { title: "Mobile Release Cut", privacy: "private" }, created_at: new Date().toISOString() },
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
  await expect(page.getByText("Technical QA passed")).toBeVisible();
  await expect(page.getByText("-16.3 LUFS")).toBeVisible();
  await expect(page.getByText("-1.5 dBTP")).toBeVisible();
  await expect(page.getByRole("link", { name: "Evidence ZIP" })).toHaveAttribute(
    "href", "/api/v1/videos/job-rev-1/versions/ver-9/evidence"
  );
  await expect(page.getByText(/remaining budget could not cover frame-based creative review/)).toBeVisible();
  await page.getByRole("button", { name: "Approve this version" }).click();
  await expect(page.getByRole("alertdialog").getByText(verSha)).toBeVisible();
  // Keep the route fixture alive through the post-review query invalidation.
  const refresh = page.waitForResponse(response =>
    Boolean(postedReview) && new URL(response.url()).pathname === "/api/v1/videos/job-rev-1"
    && response.request().method() === "GET");
  await page.getByRole("button", { name: "Confirm approval" }).click();
  expect((await refresh).status()).toBe(200);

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
  await expect(page.getByRole("button", { name: "Sign in", exact: true })).toBeVisible();
});

test("director chooses a concept and inspects retained review and asset rights", async ({ page }) => {
  let chosen = "";
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    let data: unknown = [];
    if (route.request().resourceType() === "eventsource") {
      return route.fulfill({ status: 200, contentType: "text/event-stream", body: ": fixture heartbeat\n\n" });
    }
    if (path.endsWith("/videos/cp2")) {
      data = { id: "cp2", project_id: "proj-1", display_title: "Fireflies", topic: "Fireflies",
        status: chosen ? "generating" : "awaiting_plan_review", entry_mode: "manual", versions: [], reviews: [], usage: [],
        created_at: new Date().toISOString(), updated_at: new Date().toISOString(),
        applied: { cp2: { concepts: [{ id: "c1", premise: "A chemical heist", opening_event: "A light goes out" }],
          feasible_ids: ["c1"], choices_sha256: "a".repeat(64), concept_choice: chosen,
          committed_runtime: { runtime: "manim", adapter_version: "0.19.0" }, best_candidate_id: "a",
          candidates: { a: { sha256: "b".repeat(64), full_av_review: false, limitations: ["Audio unavailable"], reason: "Higher score",
            repair_plan: [{ criterion: "motion", window: [8, 13], scene_ids: ["s2"], instruction: "Time the reveal to the spoken phrase.",
              estimated_cost_usd: 0.42, confidence: 0.9 }] } } } } };
    }
    if (path.endsWith("/concept-choice")) chosen = route.request().postDataJSON().concept_id;
    if (path.endsWith("/compound-assets")) data = [{ id: "mascot", name: "Lumi", kind: "character", number: 3,
      rights: { license: "user_owned", allowed_uses: ["production"] }, compatibility: { runtimes: ["web_canvas"] } }];
    if (path.endsWith("/production-run") || path.endsWith("/progress")) data = null;
    if (path.endsWith("/deliveries")) data = { deliveries: [] };
    await route.fulfill({ json: { data } });
  });
  await mockAuth(page);
  await page.goto("/videos/cp2");
  await page.getByRole("button", { name: "Choose this concept" }).click();
  await expect(page.getByText("Selected concept", { exact: true })).toBeVisible();
  expect(chosen).toBe("c1");
  await expect(page.getByText("Runtime plan")).toBeVisible();
  await expect(page.getByText("Audio unavailable")).toBeVisible();
  await expect(page.getByText("Manim 0.19.0")).toBeVisible();
  await page.getByText("Proposed repairs (1)").click();
  await expect(page.getByText("0:08 to 0:13 (motion)")).toBeVisible();
  await expect(page.getByText("Time the reveal to the spoken phrase.")).toBeVisible();
  await expect(page.getByText("Estimated cost $0.42 · Critic confidence 90%")).toBeVisible();
  await page.getByText("Compound asset library").click();
  await expect(page.getByText("Lumi · v3")).toBeVisible();
  await expect(page.getByText("user_owned · production")).toBeVisible();
});

test("a lost discovery POST response reuses the saved operation key", async ({ page }) => {
  const attempts: string[] = [];
  await page.route("**/api/v1/**", async (route) => {
    if (!route.request().url().endsWith("/autopilot/discover")) return route.fulfill({ json: { data: [] } });
    const key = route.request().headers()["idempotency-key"];
    attempts.push(key);
    if (attempts.length === 1) {
      expect(await page.evaluate(() => Object.values(sessionStorage))).toContain(key);
      return route.abort("failed");
    }
    await route.fulfill({ json: { data: { id: "retained", status: "completed", candidates: [] } } });
  });
  await mockAuth(page);
  await page.goto("/create");
  await page.getByRole("radio", { name: /Find an idea for me/ }).click();
  await page.getByRole("button", { name: "Find verified topics" }).click();
  await expect(page.getByText("No source-backed ideas matched this search.")).toBeVisible();
  expect(attempts).toHaveLength(2);
  expect(new Set(attempts).size).toBe(1);
});

test("no-spend mode explains provider and queue restrictions", async ({ page }) => {
  await page.route("**/api/v1/**", route => route.fulfill({ json: { data: [] } }));
  await mockAuth(page, ["admin"], true);
  await page.goto("/create");
  await expect(page.getByText("No-spend mode.", { exact: true })).toBeVisible();
  await expect(page.getByText(/autopilot runs and publishing are paused/)).toBeVisible();
  await page.route("**/api/v1/voices/local-rehearsal", route => {
    expect(route.request().postDataJSON().text).toBe("A short line.");
    return route.fulfill({ json: { data: {
      voice: "Fixture voice", duration_seconds: 1.5, wav_base64: "UklGRg==", warnings: [],
      cues: [{ text: "A short line.", start_seconds: 0, end_seconds: 1.5 }], srt: "1\n00:00:00,000 --> 00:00:01,500\nA short line."
    } } });
  });
  await page.getByText("Rehearse narration locally").click();
  const script = page.getByLabel("Narration lines");
  await script.fill("A short line.");
  await page.getByRole("button", { name: "Rehearse lines" }).click();
  await expect(page.getByText(/Fixture voice/)).toBeVisible();
  await expect(page.getByRole("link", { name: "Download captions" })).toHaveAttribute("download", "rehearsal.srt");
  await script.fill("Another take.");
  await expect(page.getByRole("link", { name: "Download WAV" })).toHaveCount(0);
  await page.goto("/autopilot");
  await expect(page.getByRole("button", { name: "Discover topics now" })).toBeDisabled();
});


test("admin can cancel, temporarily allow charges and restore protection", async ({ page }) => {
  await page.route("**/api/v1/**", route => route.fulfill({ json: { data: [] } }));
  await mockAuth(page, ["admin"], true);
  let revision = 0;
  let protectedMode = true;
  const identity = () => ({ id: "u-1", email: "admin@example.test", workspace_id: "ws-1",
    workspace_name: "Studio", roles: ["admin"], no_spend: protectedMode,
    spending_control: { revision, expires_at: protectedMode ? null : new Date(Date.now()+900000).toISOString() } });
  await page.route("**/api/v1/me", route => route.fulfill({json: {data: identity()}}));
  await page.route("**/api/v1/settings/no-spend", route => {
    const body = route.request().postDataJSON();
    expect(body).toEqual({schema_version:"1.0.0", revision, no_spend: !protectedMode, accept_charges: protectedMode});
    revision++;
    protectedMode = body.no_spend;
    return route.fulfill({json:{data:identity()}});
  });
  await page.goto("/create");
  const off = page.getByRole("button", { name: "Turn off no-spend mode" });
  await off.click();
  await page.getByRole("button", { name: "Keep protection on" }).click();
  expect(revision).toBe(0);
  await off.click();
  await page.getByRole("button", { name: "Allow charges for 15 minutes" }).click();
  await expect(page.getByText(/Protection resumes/)).toBeVisible();
  await page.getByRole("button", { name: "Turn on no-spend mode" }).click();
  await expect(off).toBeVisible();
  expect(revision).toBe(2);
});

test("connections split routes /connections/ai, /connections/social, and forwards ?tab=publish", async ({ page }) => {
  await mockAuth(page);
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/me")) return route.fallback();
    if (path.endsWith("/providers")) {
      return route.fulfill({
        json: {
          data: [
            { provider_id: "openai", stage: "research", label: "OpenAI", status: "ready", capabilities: {} },
            { provider_id: "youtube", stage: "publish", label: "YouTube", status: "missing", capabilities: {} },
          ],
        },
      });
    }
    if (path.endsWith("/providers/readiness")) {
      return route.fulfill({ json: { data: { can_create_videos: true, status_label: "Ready", summary: "OK", checks: [] } } });
    }
    if (path.endsWith("/schedules/global")) {
      return route.fulfill({
        json: {
          data: {
            shorts: { id: "s1", workspace_id: "ws-1", format_class: "shorts", enabled: true, timezone: "UTC", release_windows: ["10:00", "16:00"], active_days: [0, 1, 2, 3, 4, 5, 6], daily_cap: 2, min_spacing_minutes: 180, updated_at: null },
            long_form: { id: "l1", workspace_id: "ws-1", format_class: "long_form", enabled: true, timezone: "UTC", release_windows: ["18:00"], active_days: [0, 2, 4], daily_cap: 1, min_spacing_minutes: 720, updated_at: null },
          },
        },
      });
    }
    return route.fulfill({ json: { data: [] } });
  });

  await page.goto("/connections/ai");
  await expect(page.getByRole("heading", { name: "AI Models" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "OpenAI" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "YouTube" })).toHaveCount(0);

  await page.goto("/connections?tab=publish");
  await expect(page).toHaveURL(/\/connections\/social/);
  await expect(page.getByRole("heading", { name: "Social Accounts", exact: true })).toBeVisible();
});

test("GlobalSchedulesPanel saves separate Shorts and Long-Form schedules", async ({ page }) => {
  await mockAuth(page);
  const saved: Record<string, unknown> = {};
  const schedules = {
    shorts: { id: "s1", workspace_id: "ws-1", format_class: "shorts", enabled: true, timezone: "UTC", release_windows: ["10:00"], active_days: [0, 1, 2, 3, 4, 5, 6], daily_cap: 2, min_spacing_minutes: 180, updated_at: null },
    long_form: { id: "l1", workspace_id: "ws-1", format_class: "long_form", enabled: true, timezone: "UTC", release_windows: ["18:00"], active_days: [0, 1, 2, 3, 4, 5, 6], daily_cap: 1, min_spacing_minutes: 720, updated_at: null },
  };
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/me")) return route.fallback();
    if (path.endsWith("/schedules/global") && route.request().method() === "GET") {
      return route.fulfill({ json: { data: schedules } });
    }
    if (path.endsWith("/schedules/global/shorts") && route.request().method() === "PUT") {
      saved.shorts = route.request().postDataJSON();
      return route.fulfill({ json: { data: { ...schedules.shorts, ...(saved.shorts as object) } } });
    }
    if (path.endsWith("/schedules/global/long_form") && route.request().method() === "PUT") {
      saved.long_form = route.request().postDataJSON();
      return route.fulfill({ json: { data: { ...schedules.long_form, ...(saved.long_form as object) } } });
    }
    return route.fulfill({ json: { data: [] } });
  });

  await page.goto("/connections/social");
  await expect(page.getByText("Shorts release schedule (9:16)")).toBeVisible();
  await expect(page.getByText("Long-Form release schedule (16:9)")).toBeVisible();

  await page.getByRole("button", { name: "Save Shorts schedule" }).click();
  await page.getByRole("button", { name: "Save Long-Form schedule" }).click();
  await expect.poll(() => Boolean(saved.shorts && saved.long_form)).toBe(true);
});

test("multi-channel YouTube OAuth selection and account limit updates work", async ({ page }) => {
  await mockAuth(page);
  let selectedPayload: unknown = null;
  let patchedPayload: unknown = null;
  const connected = [
    {
      id: "acc-1",
      platform: "youtube",
      name: "Main Science",
      status: "ready",
      remote_account_id: "UCaaaaaaaaaaaaaaaaaaaaaa",
      oauth_grant_id: "grant12345678",
      daily_publish_cap: 2,
      default_format: "shorts",
      last_verified_at: "2026-12-21T00:00:00Z",
    },
  ];
  await page.route("**/api/v1/**", async (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    if (path.endsWith("/me")) return route.fallback();
    if (path.endsWith("/publish-accounts/youtube/pending")) {
      return route.fulfill({
        json: {
          data: {
            platform: "youtube",
            oauth_grant_id: "grant12345678",
            expires_at: "2099-01-01T00:00:00Z",
            channels: [
              { remote_account_id: "UCaaaaaaaaaaaaaaaaaaaaaa", name: "Main Science", handle: "@mainsci", eligible: true },
              { remote_account_id: "UCbbbbbbbbbbbbbbbbbbbbbb", name: "Deep Dives", handle: "@deepdives", eligible: true },
            ],
          },
        },
      });
    }
    if (path.endsWith("/publish-accounts/youtube/select")) {
      selectedPayload = route.request().postDataJSON();
      return route.fulfill({ json: { data: connected } });
    }
    if (path.endsWith("/publish-accounts/acc-1") && route.request().method() === "PATCH") {
      patchedPayload = route.request().postDataJSON();
      return route.fulfill({ json: { data: { ...connected[0], ...(patchedPayload as object) } } });
    }
    if (path.endsWith("/publish-accounts")) {
      return route.fulfill({ json: { data: selectedPayload ? connected : [] } });
    }
    if (path.endsWith("/schedules/global")) {
      return route.fulfill({
        json: {
          data: {
            shorts: { id: "s1", workspace_id: "ws-1", format_class: "shorts", enabled: true, timezone: "UTC", release_windows: ["10:00"], active_days: [0, 1, 2, 3, 4, 5, 6], daily_cap: 2, min_spacing_minutes: 180, updated_at: null },
            long_form: { id: "l1", workspace_id: "ws-1", format_class: "long_form", enabled: true, timezone: "UTC", release_windows: ["18:00"], active_days: [0, 1, 2, 3, 4, 5, 6], daily_cap: 1, min_spacing_minutes: 720, updated_at: null },
          },
        },
      });
    }
    return route.fulfill({ json: { data: [] } });
  });

  await page.goto("/connections/social?oauth_platform=youtube&oauth_result=select_channels&selection_id=sel-token-123456");
  await expect(page.getByText("Select YouTube channels to connect")).toBeVisible();
  await page.getByRole("button", { name: "Connect 2 selected channel(s)" }).click();
  await expect.poll(() => Boolean(selectedPayload)).toBe(true);
  await expect(page.getByText("Main Science")).toBeVisible();
  await page.getByRole("button", { name: "Save limits" }).click();
  await expect.poll(() => Boolean(patchedPayload)).toBe(true);
});

test("Autopilot rule builder submits target_account_ids and format_class", async ({ page }) => {
  await mockAuth(page);
  const captured: { rule: Record<string, unknown> | null } = { rule: null };
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/me")) return route.fallback();
    if (path.endsWith("/publish-accounts")) {
      return route.fulfill({
        json: {
          data: [
            { id: "acc-yt-1", platform: "youtube", name: "Studio YT", status: "ready", remote_account_id: "UCaaaaaaaaaaaaaaaaaaaaaa" },
          ],
        },
      });
    }
    if (path.endsWith("/autopilot/rules") && route.request().method() === "POST") {
      captured.rule = route.request().postDataJSON();
      return route.fulfill({ status: 201, json: { data: { id: "rule-1", ...(captured.rule as object) } } });
    }
    if (path.endsWith("/providers/readiness")) {
      return route.fulfill({ json: { data: { can_create_videos: true, status_label: "Ready", summary: "OK", checks: [] } } });
    }
    return route.fulfill({ json: { data: [] } });
  });

  await page.goto("/autopilot");
  await page.getByRole("button", { name: "New recurring rule" }).click();
  await page.getByLabel("Rule name").fill("Daily Science Shorts");
  await page.getByLabel("Format class").selectOption("long_form");
  await page.getByText("Studio YT (youtube)").click();
  await page.getByLabel("Daily cap for Studio YT").fill("2");
  await page.getByRole("button", { name: "Create Autopilot rule" }).click();

  await expect.poll(() => captured.rule).not.toBeNull();
  expect(captured.rule?.target_account_ids).toEqual(["acc-yt-1"]);
  expect(captured.rule?.format_class).toBe("long_form");
  expect(captured.rule?.per_account_daily_cap).toEqual({ "acc-yt-1": 2 });
});
