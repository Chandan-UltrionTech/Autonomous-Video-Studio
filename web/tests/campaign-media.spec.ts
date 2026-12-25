import { expect, test } from "./browser-checks";

test("review screen keeps phone inspection honest and displays campaign bank safely on small screen", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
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
            audience: "India SME owners",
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
            payload: { main_point: "Real screen recording required." },
          },
        ],
      }),
    })
  );
  await page.goto("/campaigns");
  await expect(page.getByText("S25")).toBeVisible();
  await expect(page.getByText("awaiting_footage")).toBeVisible();
  if (process.env.AVS_SCREENSHOT_DIR) {
    for (const width of [390, 1440]) {
      await page.setViewportSize({width, height: 844});
      await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
      await page.screenshot({path: `${process.env.AVS_SCREENSHOT_DIR}/campaign-${width}.png`, fullPage: true});
    }
  }
});
