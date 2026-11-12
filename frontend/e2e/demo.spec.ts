import { expect, test } from '@playwright/test'

const cached = '[data-lane="cached"]'
const uncached = '[data-lane="uncached"]'

test.beforeEach(async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('combobox', { name: 'document' })).toHaveValue('a-ready')
})

test('a preset question streams in both lanes and the cached lane answers first', async ({ page }) => {
  await page.getByRole('button', { name: '這篇在講什麼?' }).click()

  // The question appears once, in its own box, above one answer box per lane.
  await expect(page.locator('.turn .question')).toHaveText('這篇在講什麼?')
  await expect(page.locator(`${cached} .question, ${uncached} .question`)).toHaveCount(0)
  await expect(page.locator(`${cached} .content`)).toBeVisible()
  // TTFT shows with the first token, while the answer is still streaming (about 1 s more).
  await expect(page.locator(`${cached} .ttft`)).toBeVisible({ timeout: 300 })
  await expect(page.locator(`${uncached} .content`)).toHaveCount(0)
  await expect(page.locator(`${uncached} .loading`)).toBeVisible()

  await expect(page.locator(`${cached} .ttft`)).toHaveText(/^首字 0\.\d\d s$/)
  await expect(page.locator(`${uncached} .ttft`)).toHaveText(/^首字 2\.\d\d s$/, { timeout: 10_000 })
  await expect(page.locator(`${cached} .reasoning`)).not.toHaveAttribute('open')
})

test('switching to English translates the interface and preset questions', async ({ page }) => {
  await page.getByRole('button', { name: 'English' }).click()

  await expect(page.getByPlaceholder('Ask a question')).toBeVisible()
  await expect(page.getByRole('option', { name: 'Test document' })).toBeAttached()
  await page.getByRole('button', { name: 'What is this about?' }).click()
  await expect(page.locator(`${cached} .lane-title`)).toHaveText('RDMA Remote Cache')
})

test('every turn adds a question box and a row of fixed-height answer boxes', async ({ page }) => {
  for (const question of ['First', 'Second']) {
    await page.getByPlaceholder('輸入提問').fill(question)
    await page.getByRole('button', { name: '送出' }).click()
    await expect(page.locator(`.turn:last-child ${uncached} .ttft`)).toBeVisible({ timeout: 10_000 })
  }

  await expect(page.locator('.turn .question')).toHaveText(['First', 'Second'])
  await expect(page.locator(`.turn:first-child ${cached} .content`)).toBeVisible()
  const heights = await page.locator('.answer-card').evaluateAll((cards) => cards.map((c) => c.clientHeight))
  expect(heights).toHaveLength(4)
  expect(new Set(heights).size).toBe(1)
})

test('a document still warming up cannot be selected', async ({ page }) => {
  const option = page.getByRole('option', { name: /永遠準備中/ })
  await expect(option).toHaveText('永遠準備中 (準備中)')
  await expect(option).toBeDisabled()
})

test('new conversation clears both lanes', async ({ page }) => {
  await page.getByPlaceholder('輸入提問').fill('Hello')
  await page.getByRole('button', { name: '送出' }).click()
  await expect(page.locator('.turn')).toHaveCount(1)

  await page.getByRole('button', { name: '新對話' }).click()

  await expect(page.locator('.turn')).toHaveCount(0)
  await expect(page.getByRole('button', { name: '這篇在講什麼?' })).toBeEnabled()
})

test('each lane shows its machine hardware, and an unreachable monitor says so', async ({ page }) => {
  const remote = page.locator('.hardware-card[data-lane="cached"]')
  await expect(remote.locator('.hardware-title')).toContainText('(快取大小: 3.1 GB)')
  await expect(remote.locator('[data-metric="gpu"]')).toContainText('44.0 / 48.0 GiB')
  await expect(remote.locator('[data-metric="gpu"]')).toContainText('RTX 6000 Ada')
  await expect(remote.locator('[data-metric="cpu"]')).toContainText('12.5%')
  await expect(remote.locator('[data-metric="memory"]')).toContainText('32.2 / 125.6 GiB')
  await expect(remote.locator('[data-metric="ssd"]')).toContainText('20.5 / 870.0 GiB')

  const other = page.locator('.hardware-card[data-lane="uncached"]')
  await expect(other.locator('.hardware-title')).not.toContainText('快取大小')
  await expect(other).toContainText('監控連不上', { timeout: 5_000 })
})
