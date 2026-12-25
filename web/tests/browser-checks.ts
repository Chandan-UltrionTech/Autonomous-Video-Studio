import { expect, test as base } from "@playwright/test";

export { expect, type Locator, type Page } from "@playwright/test";

// Negative HTTP fixtures (expired sign-in, dropped discovery response) are
// browser network diagnostics. Track them separately from app console calls.
export const test = base.extend({
  page: async ({ page }, use, testInfo) => {
    const errors: string[] = [];
    page.on("pageerror", e => errors.push(e.message));
    page.on("console", msg => {
      if (msg.type() !== "error") return;
      const message = msg.text();
      if (message.startsWith("Failed to load resource:")) {
        const url = new URL(msg.location().url, page.url());
        testInfo.annotations.push({type: "resource-error", description: url.pathname});
        console.log("HTTP fixture", url.pathname, message);
        if ((["/api/v1/me", "/api/v1/auth/login"].includes(url.pathname) && message.includes("401")) ||
            (url.pathname === "/api/v1/connections" && message.includes("422")) ||
            (["/api/v1/autopilot/discover", "/api/v1/autopilot/discover/retained-discovery"].includes(url.pathname)
              && message.includes("net::ERR_FAILED"))) return;
      }
      errors.push(message);
    });
    await use(page);
    expect(errors, "Unexpected browser errors").toEqual([]);
  },
});
