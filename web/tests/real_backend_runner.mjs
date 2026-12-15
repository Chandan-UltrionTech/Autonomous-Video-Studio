import { chromium } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'

const webUrl = process.env.AVS_WEB_URL
const email = process.env.AVS_LOGIN_EMAIL
const password = process.env.AVS_LOGIN_PASSWORD
const workspace = process.env.AVS_LOGIN_WORKSPACE
const doneJobId = process.env.AVS_DONE_JOB_ID
const screenshotDir = process.env.AVS_SCREENSHOT_DIR || ''

if (!webUrl || !email || !password || !workspace || !doneJobId) {
  console.error('Missing AVS_* runner arguments.')
  process.exit(2)
}

const pageErrors = []
const serverErrors = []
const clientErrors = []

const browser = await chromium.launch({ channel: 'msedge', headless: true })
let page
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  page = await context.newPage()

  page.on('pageerror', err => pageErrors.push(String(err)))
  page.on('response', res => {
    if (res.status() >= 500) {
      serverErrors.push(`${res.status()} ${res.url()}`)
    } else if (res.status() >= 400 && !res.url().endsWith('/api/v1/me')) {
      clientErrors.push(`${res.status()} ${res.url()}`)
    }
  })

  // 1. Login via redesigned Sign-in flow
  await page.goto(`${webUrl}/`, { waitUntil: 'networkidle' })
  await page.getByLabel('Workspace ID').fill(workspace)
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign in to studio' }).click()
  await page.getByRole('heading', { name: 'Your studio' }).waitFor({ timeout: 15000 })

  // 2. Navigate notifications via sidebar
  await page.getByRole('link', { name: /^Notifications/i }).first().click()
  await page.getByRole('heading', { name: 'Notifications' }).waitFor({ timeout: 10000 })

  // 3. Create video via redesigned 4-step workflow
  await page.getByRole('link', { name: 'Create video' }).first().click()
  await page.getByLabel(/Topic or video idea/i).fill('Real Backend Firefly Creator E2E')
  await page.getByRole('button', { name: /^Continue$/i }).click()

  // Step 2: Look & sound
  await page.getByText(/2\. Visual style/i).waitFor({ timeout: 10000 })
  await page.getByRole('button', { name: /^Continue$/i }).click()

  // Step 3: Production options (Studio preset + LangGraph v1)
  await page.getByText(/3\. Production engine/i).waitFor({ timeout: 10000 })
  await page.getByRole('button', { name: /Studio.*cap/i }).click()
  await page.getByRole('button', { name: /^Continue$/i }).click()

  // Step 4: Review & quote -> Create video
  await page.getByRole('button', { name: 'Calculate cost quote' }).click()
  await page.getByText(/Expected cost/i).waitFor({ timeout: 15000 })
  await page.getByRole('button', { name: /^Create video$/i }).click()
  await page.waitForURL(/\/(videos|jobs)\//, { timeout: 15000 })
  const createdUrl = page.url()

  // 4. Open completed video for real playback, safe zones, deliverables, and exact-hash approval
  await page.goto(`${webUrl}/videos/${encodeURIComponent(doneJobId)}`, { waitUntil: 'domcontentloaded' })
  const video = page.locator('video').first()
  await video.waitFor({ timeout: 15000 })
  await page.waitForFunction(
    () => {
      const el = document.querySelector('video')
      return Boolean(el && el.readyState >= 1 && el.videoWidth > 0 && el.videoHeight > 0)
    },
    null,
    { timeout: 15000 }
  )
  const dims = await video.evaluate(el => ({
    width: el.videoWidth,
    height: el.videoHeight,
    duration: el.duration,
  }))

  // Toggle safe-zone preview on final review player
  await page.getByRole('button', { name: 'Show safe zone' }).click()
  await page.getByLabel('Safe-zone overlay').first().waitFor({ timeout: 5000 })
  await page.getByRole('button', { name: 'Hide safe zone' }).click()

  // Check multi-platform delivery variant toggle if present
  const variantOverlayToggle = page.getByRole('checkbox', { name: 'Safe-zone overlay' }).first()
  const hasVariantCard = (await variantOverlayToggle.count()) > 0
  if (hasVariantCard) {
    await variantOverlayToggle.check()
    await page.getByLabel('Platform safe-zone guide').first().waitFor({ timeout: 5000 })
    await variantOverlayToggle.uncheck()
  }

  // Approve exact version via confirmation modal
  await page.getByRole('button', { name: 'Approve this version' }).click()
  await page.getByRole('button', { name: 'Confirm approval' }).click()
  await page.getByText(/Version approved and locked by SHA-256 checksum/i).waitFor({ timeout: 15000 })

  if (screenshotDir) {
    fs.mkdirSync(screenshotDir, { recursive: true })
    await page.screenshot({ path: path.join(screenshotDir, 'review_approved.png'), fullPage: true })
  }

  // 5. Usage & Settings pages
  await page.getByRole('link', { name: 'Usage & costs' }).click()
  await page.getByRole('heading', { name: 'Usage & costs' }).waitFor({ timeout: 10000 })
  if (screenshotDir) {
    await page.screenshot({ path: path.join(screenshotDir, 'usage_forecast.png'), fullPage: true })
  }

  await page.getByRole('link', { name: 'Settings' }).click()
  await page.getByRole('heading', { name: 'Settings' }).waitFor({ timeout: 10000 })

  // 6. Responsive mobile viewport overflow check
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto(`${webUrl}/videos/${encodeURIComponent(doneJobId)}`, { waitUntil: 'networkidle' })
  const scrollWidth = await page.evaluate(() => document.documentElement.scrollWidth)
  if (scrollWidth > 392) {
    throw new Error(`Mobile horizontal overflow detected: scrollWidth=${scrollWidth}`)
  }
  if (screenshotDir) {
    await page.screenshot({ path: path.join(screenshotDir, 'mobile_deliveries.png'), fullPage: true })
  }

  console.log(JSON.stringify({
    status: 'REAL_BROWSER_E2E_OK',
    createdUrl,
    doneJobId,
    videoDims: dims,
    hasVariantCard,
    mobileScrollWidth: scrollWidth,
  }))
} catch (err) {
  const bodySnippet = page ? await page.locator('body').innerText().catch(() => '') : ''
  console.error('DIAGNOSTICS:', JSON.stringify({ pageErrors, serverErrors, clientErrors, url: page?.url() ?? '', bodySnippet: bodySnippet.slice(0, 600) }))
  throw err
} finally {
  await browser.close()
}
