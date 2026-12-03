import { chromium, expect } from '@playwright/test'
import fs from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { createHash } from 'node:crypto'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..')
const output = path.join(root, 'docs/screenshots')
await fs.mkdir(output, { recursive: true })
const browser = await chromium.launch()
const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 1, colorScheme: 'light', reducedMotion: 'reduce' })
const page = await context.newPage()
const app = process.env.READLOOPS_URL || 'http://127.0.0.1:8080'
const prometheus = process.env.PROMETHEUS_URL || 'http://127.0.0.1:9090'
const monitoringOnly = process.argv.includes('--monitoring-only')
const manifestPath = path.join(output, 'manifest.json')
const previous = monitoringOnly ? JSON.parse(await fs.readFile(manifestPath, 'utf8')) : null
const captures = previous ? previous.captures.filter(item => item.filename !== 'prometheus-targets.png')
  .map(item => ({ ...item, captured_at: item.captured_at || previous.captured_at })) : []
let targetEvidence = []
async function waitForHealthyTargets() {
  // Require a successful scrape after this check starts, not an old UP value.
  const started = Date.now()
  await expect.poll(async () => {
    const response = await context.request.get(`${prometheus}/api/v1/targets`, { timeout: 5000 })
    if (!response.ok()) return false
    const data = await response.json()
    const targets = data.data?.activeTargets || []
    targetEvidence = targets.filter(target => ['readloops', 'prometheus'].includes(target.labels.job))
      .map(target => ({ job: target.labels.job, health: target.health, scrape_url: target.scrapeUrl,
        last_error: target.lastError, last_scrape: target.lastScrape }))
    return data.status === 'success' && ['readloops', 'prometheus'].every(job => {
      const matches = targetEvidence.filter(target => target.job === job)
      return matches.length === 1 && matches[0].health === 'up' && !matches[0].last_error
        && Date.parse(matches[0].last_scrape) >= started
    })
  }, { timeout: 60000, intervals: [1000, 2000], message: 'Both monitoring targets must complete fresh successful scrapes' }).toBe(true)
}
let demoSession
async function capture(filename, caption) {
  await page.evaluate(() => document.fonts.ready)
  await page.screenshot({ path: path.join(output, filename), fullPage: true, animations: 'disabled' })
  const bytes = await fs.readFile(path.join(output, filename))
  captures.push({ filename, caption, captured_at: new Date().toISOString(), url: page.url(), sha256: createHash('sha256').update(bytes).digest('hex') })
}
try {
  if (!monitoringOnly) {
    const health = await (await context.request.get(`${app}/api/health`)).json()
    if (health.pilot) throw new Error('Do not capture a pilot participant interface.')
    for (const language of ['en', 'el']) {
      const sessions = await (await context.request.get(`${app}/api/sessions?language=${language}`)).json()
      if (sessions.length) throw new Error('Use a clean demonstration database, not a learner profile, for release screenshots.')
    }
    await page.goto(app)
    await page.getByRole('heading', { name: 'Let’s read.' }).waitFor()
    await page.locator('.passage-choice').first().waitFor()
    await capture('readloops-english.png', 'English passage selection in the actual local container app.')
    await page.getByRole('button', { name: /Ελληνικά/ }).click()
    await page.getByRole('heading', { name: 'Το μικρό βιβλιοπωλείο' }).waitFor()
    const created = page.waitForResponse(response => response.url().endsWith('/api/sessions') && response.request().method() === 'POST')
    await page.locator('.passage-list').getByRole('button', { name: 'Read', exact: true }).first().click()
    demoSession = (await (await created).json()).id
    await page.getByRole('heading', { name: 'Read aloud' }).waitFor()
    await capture('readloops-greek.png', 'Greek practice passage before recording. No microphone or learner data used.')
  }
  await waitForHealthyTargets()
  await page.goto(`${prometheus}/targets`)
  await page.getByText('readloops', { exact: true }).first().waitFor()
  await expect(page.getByRole('cell', { name: /^up$/i })).toHaveCount(2, { timeout: 30000 })
  await expect(page.getByRole('cell', { name: /^down$/i })).toHaveCount(0)
  await expect(page.getByText('Error scraping target:', { exact: false })).toHaveCount(0)
  await capture('prometheus-targets.png', 'Prometheus scraping the live ReadLoops application and itself.')
  captures[captures.length - 1].verified_targets = targetEvidence
  await fs.writeFile(manifestPath, JSON.stringify({ captured_at: new Date().toISOString(), browser: browser.version(), viewport: { width: 1440, height: 1000 }, device_scale_factor: 1, full_page: true, tool: 'Playwright, real rendered desktop pages; no image compositing', captures }, null, 2))
  console.log(JSON.stringify(captures.map(({ filename, caption }) => ({ filename, caption })), null, 2))
} finally {
  if (demoSession) await context.request.delete(`${app}/api/sessions/${demoSession}`)
  await browser.close()
}
