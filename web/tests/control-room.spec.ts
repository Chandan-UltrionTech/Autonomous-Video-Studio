import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'

const serverEnvelope = (data: unknown) => ({ data, request_id: 'isolated-test' })
const now = '2026-12-11T09:00:00Z'
async function signedIn(page: Page) {
  await page.route('**/api/v1/**', route => {
    const pathname = new URL(route.request().url()).pathname
    if (pathname === '/api/v1/me') return route.fulfill({ json: serverEnvelope({
      id: 'operator', email: 'operator@example.test', roles: ['admin'], workspace_id: 'test', workspace_name: 'Test workspace',
    }) })
    if (pathname === '/api/v1/templates') return route.fulfill({ json: serverEnvelope([
      { id: 'motion_graphics', label: 'Motion graphics', status: 'ready', voice_ids: [] },
    ]) })
    return route.fulfill({ json: serverEnvelope([]) })
  })
}

test('an unauthenticated operator can reach the sign-in form by keyboard', async ({ page }) => {
  await page.route('**/api/v1/me', route => route.fulfill({
    status: 401,
    json: { error: { code: 'AUTH_REQUIRED', message: 'Sign in first.' } },
  }))
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Sign in to Studio' })).toBeVisible()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('textbox', { name: 'Email' })).toBeFocused()
})

test('the Studio preset submits its applied portrait configuration', async ({ page }) => {
  await signedIn(page)
  await page.route('**/api/v1/providers', route => route.fulfill({ json: serverEnvelope([{
    provider_id: 'openai_agents', stage: 'production', label: 'OpenAI Agents', status: 'untested', models: [],
    limits: { default_model: 'gpt-6-sol', model_reasoning_efforts: { 'gpt-6-sol': ['low', 'medium'] } },
  }]) }))
  await page.route('**/api/v1/videos', route => route.fulfill({ status: 202, json: serverEnvelope({ job_id: 'new-video' }) }))
  await page.route('**/api/v1/videos/new-video', route => route.fulfill({ json: serverEnvelope({
    id: 'new-video', topic: 'Firefly signals', status: 'queued', entry_mode: 'manual', created_at: now, updated_at: now,
  }) }))
  await page.goto('/create')
  await page.getByRole('textbox', { name: 'Topic', exact: true }).fill('Firefly signals')
  await page.getByRole('combobox', { name: 'Production provider', exact: true }).selectOption('openai_agents')
  await page.locator('[name="stage2_model"]').fill('gpt-6-sol')
  await page.getByRole('combobox', { name: 'Coding agent reasoning effort', exact: true }).selectOption('low')
  await page.getByRole('radio', { name: 'Studio' }).check()
  const sent = page.waitForRequest(request => request.url().endsWith('/api/v1/videos') && request.method() === 'POST')
  await page.getByRole('button', { name: 'Queue video' }).click()
  const submission = await sent
  expect(submission.headers()['x-studio-request']).toBe('1')
  expect(submission.headers()['idempotency-key']).toBeTruthy()
  expect(submission.postDataJSON()).toMatchObject({
    topic: 'Firefly signals', stage3: { approval_required: true },
    stage2: { provider: 'openai_agents', model: 'gpt-6-sol', reasoning_effort: 'low' },
    generation: { preset: 'studio', render: { width: 1080, height: 1920, fps: 30, concurrency: 4, caption: true } },
  })
  await expect(page.getByRole('heading', { name: 'Firefly signals' })).toBeVisible()
})

test('a mobile reviewer sends the exact version digest and approved account', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await signedIn(page)
  await page.route('**/api/v1/publish-accounts', route => route.fulfill({ json: serverEnvelope([
    { id: 'destination', platform: 'youtube', status: 'ready', name: 'Review test channel' },
  ]) }))
  const sha256 = 'c'.repeat(64)
  await page.route('**/api/v1/videos/review-job', route => route.fulfill({ json: serverEnvelope({
    id: 'review-job', topic: 'Firefly signals', status: 'awaiting_review', entry_mode: 'manual', created_at: now, updated_at: now,
    active_version_id: 'version-one', versions: [{ id: 'version-one', number: 1, sha256, created_at: now, qa: { passed: true }, artifacts: [] }],
  }) }))
  await page.route('**/api/v1/videos/review-job/reviews', route => route.fulfill({ json: serverEnvelope({ id: 'recorded-review' }) }))
  await page.goto('/jobs/review-job')
  await expect(page.getByRole('region', { name: 'Review decision' })).toBeVisible()
  await page.getByRole('checkbox', { name: /Review test channel/ }).check()
  await page.getByRole('checkbox', { name: /I confirm this exact version/ }).check()
  const sent = page.waitForRequest(request => request.url().endsWith('/reviews') && request.method() === 'POST')
  await page.getByRole('button', { name: 'Approve version' }).click()
  expect((await sent).postDataJSON()).toMatchObject({
    decision: 'approve', asset_version_id: 'version-one', artifact_sha256: sha256, confirm_publish_policy: true,
    metadata: { title: 'Firefly signals', privacy: 'private', account_ids: ['destination'] },
  })
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
})

test('signing out clears the visible workspace and returns to sign-in', async ({ page }) => {
  await signedIn(page)
  let signedOut = false
  await page.route('**/api/v1/me', route => signedOut ? route.fulfill({
    status: 401, json: { error: { code: 'AUTH_REQUIRED', message: 'Sign in first.' } },
  }) : route.fallback())
  await page.route('**/api/v1/auth/logout', route => {
    signedOut = true
    return route.fulfill({ json: serverEnvelope({ signed_out: true }) })
  })
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Overview', exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Sign out', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Sign in to Studio' })).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Studio navigation' })).not.toBeVisible()
})
