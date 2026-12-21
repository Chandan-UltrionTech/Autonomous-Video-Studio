import { chromium, expect } from "@playwright/test";
import path from "node:path";

const [origin, slug, out] = process.argv.slice(2);
if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(origin)) throw new Error("Loopback fixture only");
const browser = await chromium.launch({ headless: true, ...(process.platform === "win32" ? {channel: "msedge"} : {}) });
try {
  const page = await browser.newPage();
  const external = [];
  await page.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.origin === origin || url.protocol === "data:" || url.protocol === "blob:") return route.continue();
    external.push(url.origin);
    return route.abort();
  });
  await page.goto(origin);
  await page.getByLabel("Workspace ID").fill(slug);
  await page.getByLabel("Email").fill("local@example.test");
  await page.getByLabel("Password", {exact:true}).fill("Local Voice Test 123");
  await page.getByRole("button", {name:"Sign in to studio"}).click();
  await page.getByRole("link", {name:"Open local drafting"}).waitFor();
  await expect(page.getByText("Connect providers", {exact:true})).toHaveCount(0);
  await page.getByRole("link", {name:"Create video"}).first().click();
  await page.getByText("Rehearse narration locally").click();
  await page.getByLabel("Narration lines").fill("One tiny lantern.\nFollow the glow.");
  const received = page.waitForResponse(r => r.url().endsWith("/voices/local-rehearsal"), {timeout:45000});
  await page.getByRole("button", {name:"Rehearse lines"}).click();
  const response = await received;
  if (!response.ok()) throw new Error(`Rehearsal failed ${response.status()} ${(await response.text()).slice(0,240)}`);
  const audio = page.locator('audio[aria-label="Local voice rehearsal"]');
  await audio.waitFor({timeout:8000}).catch(async error => {
    console.error((await page.locator("main").innerText()).slice(0,900));
    throw error;
  });
  const uploads = [];
  page.on("request", request => {
    if (request.method() === "POST" && request.postDataBuffer()?.includes("ftyp")) uploads.push(request.url());
  });
  const timing = page.getByRole("region", {name:"Caption timing"});
  await page.getByLabel("Local timing clip").setInputFiles(path.join(out, "timing.mp4"));
  await page.getByLabel("Preview aspect ratio").selectOption("16:9");
  await expect(page.getByText(/before the voice/)).toBeVisible();
  const video = timing.locator("video");
  await expect.poll(() => video.evaluate(el => el.readyState)).toBeGreaterThan(1);
  await audio.evaluate(player => { player.muted = true; return player.play(); });
  await expect.poll(() => audio.evaluate(player => player.currentTime)).toBeGreaterThan(0.1);
  await expect.poll(() => video.evaluate(el => el.currentTime)).toBeGreaterThan(0.05);
  await audio.evaluate(player => player.pause());
  await timing.getByRole("button", {name:/Seek to line 2/}).click();
  await expect(timing.getByTestId("caption-preview")).toHaveText("Follow the glow.");
  await expect.poll(() => video.evaluate(el => el.currentTime)).toBeGreaterThan(0.9);
  await page.setViewportSize({width:390,height:844});
  await timing.screenshot({path:path.join(out, "timing-mobile.png")});
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
  const record = timing.getByRole("button", {name:"Export timing video"});
  await record.click();
  await timing.getByRole("button", {name:"Cancel export"}).click();
  await record.click();
  const webm = timing.getByRole("link", {name:"Download WebM"});
  await expect(webm).toBeVisible({timeout:20000}).catch(async error => {
    const diagnostic = await timing.getByRole("alert").allTextContents();
    throw new Error("WebM export failed " + JSON.stringify(diagnostic) + " " + error.message.slice(0, 420));
  });
  const saved = page.waitForEvent("download");
  await webm.click();
  await (await saved).saveAs(path.join(out, "timing.webm"));
  await page.getByLabel("Preview aspect ratio").selectOption("1:1");
  await expect(webm).toHaveCount(0);
  await timing.getByRole("button", {name:"Remove clip"}).click();
  await expect(video).toHaveCount(0);
  expect(uploads).toEqual([]);
  for (const [name, file] of [["Download WAV", "voice.wav"], ["Download captions", "lines.srt"], ["Download WebVTT", "lines.vtt"]]) {
    const download = page.waitForEvent("download");
    await page.getByRole("link", {name}).click();
    await (await download).saveAs(path.join(out, file));
  }
  const toggle = page.getByRole("button", {name:"Turn off no-spend mode"});
  await toggle.click();
  await page.getByRole("dialog").screenshot({path:path.join(out, "spending-confirmation.png")});
  await page.getByRole("button", {name:"Keep protection on"}).click();
  await toggle.click();
  await page.getByRole("button", {name:"Allow charges for 15 minutes"}).click();
  const restore = page.getByRole("button", {name:"Turn on no-spend mode"});
  await expect(restore).toBeVisible();
  // The test static server serves the app shell at the root only.
  await page.goto(origin);
  await restore.click();
  await expect(toggle).toBeEnabled();
  await toggle.locator("..").screenshot({path:path.join(out, "spending-button.png")});
  expect(external).toEqual([]);
} finally {
  await browser.close();
}
