import { createHash } from "node:crypto";
import { writeFileSync } from "node:fs";
import { chromium, expect } from "@playwright/test";
const [origin, workspace] = process.argv.slice(2);
if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(origin)) throw Error("Local scratch server required");
const browser = await chromium.launch({channel: "msedge", headless:true});
try {
  const page = await browser.newPage({serviceWorkers:"block"});
  async function capture(name) {
    if (!process.env.AVS_SCREENSHOT_DIR) return;
    for (const width of [390, 1440]) {
      await page.setViewportSize({width, height: 900});
      await page.evaluate(() => window.scrollTo(0,0));
      await page.screenshot({path: `${process.env.AVS_SCREENSHOT_DIR}/${name}-${width}.png`, fullPage:true});
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
      if (overflow > 0) console.warn(name, width, "overflow", overflow);
    }
  }
  await page.route("**/*", route => new URL(route.request().url()).origin === origin
    ? route.continue() : route.abort());
  page.on("pageerror", error => console.error(error.message));
  page.on("response", r => {if(r.status()>=400) console.error(r.status(), new URL(r.url()).pathname)});
  page.setDefaultTimeout(15000);
  await page.goto(origin);
  await page.getByRole("textbox",{name:"Workspace",exact:true}).fill(workspace);
  await page.getByLabel("Email").fill("editor@example.test");
  await page.getByLabel("Password",{exact:true}).fill("local-only-fake-password!");
  await Promise.all([page.waitForResponse(r=>r.url().endsWith("/auth/login") && r.ok()),
    page.getByRole("button",{name:"Sign in",exact:true}).click()]);
  const [master, demo] = process.argv.slice(4);
  const hashes = [];
  for (const start of [90, 210]) {
    await page.goto(origin+"/videos/"+master);
    await page.getByLabel("In point (seconds)").fill(String(start));
    await page.getByLabel("Out point (seconds)").fill(String(start+45));
    await page.getByLabel("Portrait framing").selectOption("reflow_table");
    await page.getByLabel("Captions", {exact:true}).selectOption("burn_in");
    await page.getByLabel(/Opening subtitle/).fill("Check the total");
    if (start === 90) await capture("cut-editor");
    await page.getByRole("button",{name:"Save cut draft"}).click();
    await page.getByRole("button",{name:"Render saved cut"}).click();
    await page.getByRole("link",{name:"Inspect child version"}).click({timeout:30000});
    await expect(page.getByText("Check the total").first()).toBeVisible();
    const href = await page.getByRole("link",{name:"Download MP4"}).first().getAttribute("href");
    const url = new URL(href, origin);
    expect(url.origin).toBe(origin);
    const response = await page.request.get(url.href, {maxRedirects:0});
    expect(response.status()).toBe(200);
    expect(response.headers()["content-disposition"]).toContain("attachment");
    hashes.push(createHash("sha256").update(await response.body()).digest("hex"));
  }
  writeFileSync(process.argv[6], hashes.join("\n"), {flag:"wx"});
  await page.goto(origin+"/videos/"+demo);
  await expect(page.getByText(/invoice_input.*extracted_fields.*uncertain_field.*human_check/)).toBeVisible();
  for (const side of ["Original recording","Final video"]) {
    const frame = page.getByRole("img",{name:new RegExp(side+" at")});
    await frame.scrollIntoViewIfNeeded();
    await expect.poll(()=>frame.evaluate(img=>img.naturalWidth)).toBeGreaterThan(0);
  }
  await capture("s25-comparison");
  await page.goto(origin+"/publishing");
  await expect(page.getByText(/1 of 2 releases verified/)).toBeVisible();
  await expect(page.getByText(/Remote ID yt-existing/)).toBeVisible();
  await expect(page.getByRole("link",{name:"Reconnect channel"}).first()).toBeVisible();
  await capture("publishing");
  await page.close();
} finally {
  await browser.close();
}
