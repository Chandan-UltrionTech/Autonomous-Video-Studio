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
  await page.goto(origin+"/campaigns");
  await page.getByRole("button",{name:"Create Ultrion Tech campaign"}).click();
  await page.getByRole("button",{name:"Preview seed"}).click();
  await expect(page.getByText(/48 new/)).toBeVisible();
  await page.getByRole("button",{name:"Apply reviewed import"}).click();
  await expect(page.getByRole("checkbox",{name:/for draft batch/})).toHaveCount(48,{timeout:15000});
  for(const id of ["S1","S3","S15","S33","L1"])
    await page.getByLabel("Select "+id+" for draft batch",{exact:true}).check();
  await page.getByRole("button",{name:"Prepare 5/5 drafts"}).click();
  await expect(page.getByText(/390s ·/)).toBeVisible({timeout:15000});
  await page.getByRole("link",{name:"Weekly outcomes"}).click();
  await expect(page.getByText("Friday outcome review")).toBeVisible({timeout:15000});
  await capture("outcomes");
  await page.getByLabel("Week containing").fill("2026-12-22");
  await page.getByText(/Profile readiness/).click();
  await page.getByLabel("Free 20-minute call").check();
  await page.getByRole("button",{name:"Save profile checks"}).click();
  await expect(page.getByText(/1\/5 confirmed/)).toBeVisible();
  await page.getByText("Reply team and business hours").click();
  await page.getByRole("combobox",{name:"Owner",exact:true}).selectOption({label:"editor@example.test"});
  await page.getByLabel("Holidays (").fill("2026-12-23");
  await page.getByRole("button",{name:"Save reply policy"}).click();
  await expect(page.getByText("Changes saved")).toBeVisible();
  await page.getByLabel("Contact reference", {exact:false}).fill("fixture-1");
  await page.getByLabel("Received (IST)").fill("2026-12-22T10:00");
  await page.getByRole("button",{name:"Save enquiry"}).click();
  await expect(page.getByText("Enquiry recorded")).toBeVisible();
  await expect(page.getByText("1 unknown source")).toBeVisible();
  await expect(page.getByRole("combobox",{name:"Assigned to"}).locator("option:checked")).toHaveText("editor@example.test");
  await expect(page.getByText(/^Due 24/)).toBeVisible();
  await page.getByLabel("First reply (IST)").fill("2026-12-22T11:30");
  await page.getByRole("button",{name:"Save follow-up"}).click();
  await expect(page.getByText(/^Replied /)).toBeVisible();
  await page.getByLabel("Issue date").fill("2026-12-22");
  await page.getByLabel("Platform",{exact:true}).fill("fixture");
  await page.getByLabel("Bank ID").fill("S1");
  await page.getByLabel("Resolution").fill("Resumed locally");
  await page.getByLabel("Evidence reference").fill("fixture-only");
  await page.getByLabel("Symptom").fill("Render paused");
  await page.getByLabel("Minutes lost").fill("7");
  await page.getByRole("button",{name:"Log incident"}).click();
  await expect(page.getByText(/Render paused · 7 min/)).toBeVisible();
  await page.goto(origin+"/campaigns");
  for (const bank of ["S26","S27","S28","S29","S30","S31","S32","L5","L6","S25"]) {
    await page.getByRole("cell", {name:bank, exact:true}).click();
    await expect(page.getByRole("heading",{name:new RegExp("^"+bank+" ·")})).toBeVisible();
    await expect(page.getByText(/Draft blocked\./)).toBeVisible();
    await expect(page.getByRole("button", {name:"Open production draft"})).toBeDisabled();
  }
  await expect(page.getByText("No authorised videos in saved projects.")).toBeVisible();
  await expect(page.getByRole("button", {name:"Open production draft"})).toBeDisabled();
  await page.getByRole("button", {name:"Verify recording coverage"}).click();
  await expect(page.getByText(/No product screen recording/)).toBeVisible();
  await capture("s25-blocked");
  await page.getByRole("cell", {name:"L1", exact:true}).click();
  await page.getByRole("button", {name:"Open production draft"}).click();
  await expect(page.getByLabel("Topic or video idea")).toHaveValue(/How to pick your first AI project/i);
  await capture("create-l1");
} finally {
  await browser.close();
}
