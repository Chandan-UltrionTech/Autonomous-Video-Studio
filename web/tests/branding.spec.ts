import { expect, test, type Locator } from "./browser-checks";
import { PRODUCT_NAME } from "../src/branding";

async function expectLogo(container: Locator, size: number) {
  const logo = container.locator('img[src$="/logo.svg"]');
  await expect(logo).toBeVisible();
  await expect(logo).toHaveAttribute("alt", "");
  await expect(logo).toHaveAttribute("width", String(size));
  await expect(logo).toHaveAttribute("height", String(size));
  await expect.poll(() => logo.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
}

for (const colorScheme of ["light", "dark"] as const) {
  test(`sign-in and favicon assets resolve on deep links with ${colorScheme} browser preference`, async ({ page }) => {
    await page.emulateMedia({ colorScheme });
    await page.route("**/api/v1/me", route => route.fulfill({
      status: 401,
      json: { error: { code: "UNAUTHENTICATED", message: "Sign in" } },
    }));

    for (const path of ["/login", "/videos/example"]) {
      await page.goto(path);
      await expect(page.getByRole("heading", { name: PRODUCT_NAME })).toBeVisible();
      await expect(page).toHaveTitle(PRODUCT_NAME);
      await expectLogo(page.locator("body"), 64);
      await expect(page.locator('link[rel="icon"]')).toHaveCount(2);
    }

    const modern = page.locator('link[rel="icon"][type="image/svg+xml"]');
    const fallback = page.locator('link[rel="icon"][sizes="16x16 32x32 48x48"]');
    const touch = page.locator('link[rel="apple-touch-icon"][sizes="180x180"]');
    const assets = await Promise.all([modern, fallback, touch].map(async link => {
      const href = await link.getAttribute("href");
      const response = await page.request.get(new URL(href!, page.url()).href);
      expect(response.ok()).toBe(true);
      return response;
    }));
    expect(assets[0].headers()["content-type"]).toContain("image/svg+xml");
    expect(assets[1].headers()["content-type"]).toMatch(/image\/.*icon/);
    expect(assets[2].headers()["content-type"]).toContain("image/png");
    const master = await page.request.get("/logo.svg");
    expect(await assets[0].body()).toEqual(await master.body());
  });
}

test("desktop sidebar and compact navigation expose the branded home link", async ({ page }) => {
  await page.route("**/api/v1/**", route => route.fulfill({
    json: {
      data: new URL(route.request().url()).pathname.endsWith("/me")
        ? { id: "brand-tester", email: "brand@studio.test", workspace_name: "Brand review", roles: ["producer"] }
        : [],
    },
  }));
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/videos");
  const sidebar = page.getByRole("complementary", { name: "Studio sidebar" });
  const home = (container: Locator) => container.getByRole("link", { name: `${PRODUCT_NAME} home` });
  await expectLogo(home(sidebar), 36);
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to main content" })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(home(sidebar)).toBeFocused();
  await expect(home(sidebar)).toHaveCSS("outline-style", "solid");

  for (const width of [768, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await expect(sidebar).toBeHidden();
    const header = page.getByRole("banner");
    await expectLogo(home(header), 32);
    const createLink = header.getByRole("link", { name: "Create video" });
    if (width === 390) {
      await expect(createLink).toBeHidden();
    } else {
      await expect(createLink).toBeVisible();
    }
    const menu = page.getByRole("button", { name: "Open navigation menu" });
    await menu.click();
    const drawer = page.getByRole("dialog", { name: "Navigation" });
    await expectLogo(home(drawer), 32);
    await expect(drawer.getByRole("navigation", { name: "Primary studio navigation" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(drawer).toBeHidden();
  }
});
