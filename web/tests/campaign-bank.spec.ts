import { expect, test } from "./browser-checks";

test("campaign bank filters, inspects original copy, and prepares a draft batch without starting jobs", async ({ page }) => {
  await page.route("**/api/v1/publish-accounts", route => route.fulfill({ json: { data: [] } }));
  await page.route("**/api/v1/me", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        data: {
          id: "u-1",
          email: "editor@ultrion.test",
          workspace_id: "ws-1",
          workspace_name: "Ultrion Tech",
          no_spend: true,
          roles: ["admin", "producer", "reviewer", "publisher"],
        },
      }),
    })
  );
  await page.route("**/api/v1/notifications**", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: [] }) })
  );
  await page.route("**/api/v1/notification-preferences", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data: { toasts: false } }) })
  );
  await page.route("**/api/v1/campaigns", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        data: [
          {
            id: "camp-1",
            campaign_key: "ultrion-tech-v1",
            name: "Ultrion Tech",
            audience: "Owners in India",
            region: "IN",
            timezone: "Asia/Kolkata",
            brand_name: "Ultrion Tech",
            approver_user_id: null,
            reply_owner_user_id: null,
          },
        ],
      }),
    })
  );
  await page.route("**/api/v1/campaigns/camp-1/ideas**", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        data: [
          {
            id: "idea-s1",
            bank_id: "S1",
            pillar: 1,
            format: "short",
            source_page: 2,
            source_mode: "script",
            current_revision_number: 2,
            evidence_status: "not_required",
            local_edited: true,
            eligible: true,
            required_footage: false,
            title: "Where does your team still copy and paste?",
            payload: { main_point: "Start with copying work." },
          },
          {
            id: "idea-s25",
            bank_id: "S25",
            pillar: 3,
            format: "short",
            source_page: 5,
            source_mode: "script",
            current_revision_number: 1,
            evidence_status: "awaiting_footage",
            local_edited: false,
            eligible: false,
            required_footage: true,
            title: "Can AI read this messy invoice?",
            payload: { main_point: "Doubtful fields go to a person." },
          },
        ],
      }),
    })
  );
  await page.route("**/api/v1/ideas/idea-s1", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        data: {
          id: "idea-s1",
          bank_id: "S1",
          pillar: 1,
          format: "short",
          source_page: 2,
          source_mode: "script",
          current_revision_number: 2,
          evidence_status: "not_required",
          local_edited: true,
          eligible: true,
          required_footage: false,
          title: "Where does your team still copy and paste?",
          payload: {
            main_point: "Updated main point",
            supplied_voiceover: "Think of one person in your office.",
            explicit_cta: "Message us PROCESS.",
          },
          original_revision: {
            revision_number: 1,
            payload: { main_point: "Start with the copying work, not with a tool." },
          },
        },
      }),
    })
  );
  await page.route("**/api/v1/campaigns/camp-1/ideas/prepare-batch", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        data: {
          count: 1,
          draft_only: true,
          total_expected_usd: 0.42,
          total_conservative_usd: 0.85,
          total_estimated_wall_seconds: 180,
          items: [
            {
              bank_id: "S1",
              status: "ready_for_draft",
              format: "short",
              duration_seconds: 45,
              estimate: { expected_usd: 0.42, estimated_wall_seconds: 180 },
              missing_requirements: [],
            },
          ],
        },
      }),
    })
  );

  await page.goto("/campaigns");
  await expect(page.getByRole("heading", { name: "Campaign bank" })).toBeVisible();
  await expect(page.getByText("S1")).toBeVisible();
  await expect(page.getByText("awaiting_footage")).toBeVisible();

  await page.getByText("Where does your team still copy and paste?").click();
  await expect(page.getByText("Think of one person in your office.")).toBeVisible();
  await expect(page.getByText("Original r1 main point")).toBeVisible();

  await page.getByLabel("Select S1 for draft batch").check();
  await page.getByRole("button", { name: "Prepare 1/5 drafts" }).click();
  await expect(page.getByText("Draft batch summary (draft-only)")).toBeVisible();
});
