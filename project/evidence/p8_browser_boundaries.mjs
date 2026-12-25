import { chromium, expect } from "../../web/node_modules/@playwright/test/index.mjs";
const [origin, workspace] = process.argv.slice(2);
if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(origin)) throw Error("Local scratch server required");
const browser = await chromium.launch({channel: "msedge", headless:true});
try {
  const page = await browser.newPage({serviceWorkers:"block"});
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

let unexpectedWrites = 0;
for(const sim of [true,false]){
 const section=sim?"usage":"autopilot";
 await page.goto(origin+(sim?"/usage?tab=forecasts":"/autopilot"));
 if(!sim){
  await page.getByRole("button",{name:"New recurring rule"}).click();
  await page.getByLabel("Rule name").fill("Scratch boundary");
  await page.route("**/api/v1/autopilot/**",r=>{
    if (r.request().method()==="GET") return r.continue();
    unexpectedWrites++;
    return r.abort();
  });
 }
 const input=page.getByLabel(sim?"Target duration (seconds)":"Duration (seconds, server-validated)");
 const button=page.getByRole("button",{name:sim?/Simulate monthly/:/Create Autopilot rule/});
 await page.getByRole("checkbox",{name:/YouTube Standard/}).check();
 for(const name of [/YouTube Shorts/,/Instagram Reels/]) await page.getByRole("checkbox",{name}).uncheck();
 const responses=[];
 page.on("response",r=>{if(r.url().endsWith("/usage/scenarios"))responses.push(r.status())});
 const loaded=page.waitForResponse(r=>r.url().endsWith("/production-profiles")&&r.ok());
 await input.fill("390");await loaded;
 await page.getByRole("checkbox",{name:/Instagram Reels/}).check();
 await button.click();
 await page.getByText(sim?/For long estimates/:/Long programs require/).first().waitFor();
 expect(responses.length).toBe(0);
 await page.getByRole("checkbox",{name:/Instagram Reels/}).uncheck();
 for(const n of [300,181,390,299,420,421,180]){
  await input.fill(String(n));
  if(!sim&&n===180){expect(await input.evaluate(x=>x.checkValidity())).toBe(true);console.log(section,n,"valid local input");continue;}
  if(!sim&&n===421){expect(await input.evaluate(x=>x.validity.rangeOverflow)).toBe(true);console.log(section,n,"native overflow");continue;}
  if(sim && [180,300,390,420].includes(n)){
   const result=page.waitForResponse(r=>r.url().endsWith("/usage/scenarios"));
   await button.click();
   const r=await result;
   const data=await r.json();
   console.log(section,n,r.status(),data.data?.assumptions?.duration_seconds,data.error?.message);
   expect(r.ok()).toBe(true);
   expect(data.data.assumptions.duration_seconds).toBe(n);
   continue;
  }
  const count=responses.length;
  await button.click();
  await page.getByText(sim?/For long estimates/:([300,390,420].includes(n)?/Long-form chapter assembly/:/Long programs require/)).first().waitFor();
  expect(responses.length).toBe(count);
  console.log(section,n,"blocked");
 }
}
expect(unexpectedWrites).toBe(0);
await page.setViewportSize({width:390,height:844});
await page.goto(origin+"/videos/"+process.argv[4]);
const start=page.getByLabel("In point (seconds)");
const end=page.getByLabel("Out point (seconds)");
await start.fill("210");
await end.fill("230");
const save=page.getByRole("button",{name:"Save cut draft"});
await save.focus();
await page.keyboard.press("Enter");
await expect(page.getByText(/Vertical cuts must be/)).toBeVisible();
await end.fill("255");
await page.getByLabel("Portrait framing").selectOption("center_crop");
await page.getByLabel(/Opening subtitle/).fill("How to choose");
const preview=page.getByLabel("Portrait excerpt");
await expect(preview).toBeVisible();
await expect.poll(()=>preview.evaluate(v=>v.readyState)).toBeGreaterThan(0);
const rect=await preview.boundingBox();
expect(rect.x).toBeGreaterThanOrEqual(0);
expect(rect.x+rect.width).toBeLessThanOrEqual(390);
expect(rect.width/rect.height).toBeCloseTo(9/16,2);
await preview.evaluate(async v=>{v.muted=true;await v.play()});
await expect.poll(()=>preview.evaluate(v=>v.currentTime)).toBeGreaterThan(210);
await preview.evaluate(v=>v.pause());
await expect(page.getByText("How to choose",{exact:true})).toBeVisible();
await save.focus();
await page.keyboard.press("Enter");
await expect(page.getByText(/Cut draft saved/)).toBeVisible();
const picker=page.getByLabel("Authorised project image");
await expect(picker.locator("option")).toHaveCount(2);
await picker.selectOption({index:1});
await expect.poll(()=>page.getByAltText("Proposed thumbnail").evaluate(img=>img.naturalWidth)).toBe(1280);
await page.getByRole("button",{name:"Use thumbnail and request fresh approval"}).click();
await expect.poll(()=>page.getByAltText("Current thumbnail for review").evaluate(img=>img.naturalWidth)).toBe(1280);
await page.goto(origin+"/campaigns/outcomes?campaign="+encodeURIComponent(process.argv[5]));
const more = page.getByRole("button",{name:/Load older enquiries/});
const rows = page.locator("p").filter({hasText:/History sample/});
await expect(rows).toHaveCount(200);
await expect(rows.first()).toContainText("History sample 200");
await expect(rows.last()).toContainText("History sample 001");
await more.focus();
await page.keyboard.press("Enter");
await expect(rows).toHaveCount(201);
await expect(rows.last()).toContainText("History sample 000");
await expect(more).toHaveCount(0);
console.log("390px keyboard, decoded portrait preview, opening subtitle and cut draft passed");
} finally {await browser.close();}
