import { createHash } from 'node:crypto'
import { readFile, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { expect, test, type Page } from '@playwright/test'
import { createWindowLayout } from '../src/pages/dashboardSavedViews'
import { getDashboardStorageKeys } from '../src/pages/dashboardStorage'

type Observations = { lcp: number | null; cls: number; longTasks: number[];
  interactions: Array<{ name: string; duration_ms: number; interaction_id: number }> }
declare global { interface Window { __loadingObservations: Observations } }
const scenarios: Array<{ name: string; path: string; authenticated: boolean; panels?: number; ready: (page: Page) => Promise<void> }> = [
  { name: 'login', path: '/login', authenticated: false,
    ready: async (page) => { await expect(page.getByRole('heading', { name: 'Analyst Login', exact: true })).toBeVisible() } },
  { name: 'dashboard', path: '/', authenticated: true,
    ready: async (page) => { await expect(page.getByRole('region', { name: 'RSS Panel 1 dashboard panel' })).toContainText('Synthetic intelligence article 1') } },
  { name: 'dashboard_12_panels', path: '/', authenticated: true, panels: 12,
    ready: async (page) => {
      await expect(page.getByRole('region', { name: /RSS Panel \d+ dashboard panel/ })).toHaveCount(12)
      await expect(page.getByRole('region', { name: 'RSS Panel 12 dashboard panel' })).toContainText('Synthetic intelligence article 1')
    } },
  { name: 'report_library', path: '/reporting', authenticated: true,
    ready: async (page) => { await expect(page.getByRole('button', { name: /^Threat assessment/ }).first()).toBeVisible() } },
  { name: 'report_detail', path: '/reporting/markdown-report', authenticated: true,
    ready: async (page) => { await expect(page.getByRole('heading', { name: 'Operational assessment', exact: true })).toBeVisible() } },
  { name: 'research_library', path: '/research', authenticated: true,
    ready: async (page) => { await expect(page.getByRole('link', { name: /Synthetic research session/ })).toBeVisible() } },
  { name: 'research_detail', path: '/research/performance-session', authenticated: true,
    ready: async (page) => { await expect(page.getByRole('heading', { name: 'Research findings', exact: true })).toBeVisible() } },
  { name: 'statistics', path: '/stats', authenticated: true,
    ready: async (page) => { await expect(page.getByRole('heading', { name: 'Feed Share (30d)', exact: true })).toBeVisible() } },
]

test('measures exact production assets with real cold/warm browser cache and synthetic read-only APIs', async ({ browser, baseURL }, info) => {
  test.setTimeout(180_000)
  const samples = Number(process.env.THREATLENS_PERFORMANCE_SAMPLES ?? 3)
  expect(Number.isInteger(samples) && samples >= 1 && samples <= 20).toBe(true)
  expect(new URL(baseURL!).hostname).toBe('127.0.0.1')
  const health = await fetch(`${baseURL}/__performance/health`)
  expect(await health.text()).toBe('isolated-synthetic-performance-fixture-v1')
  const measurements = []
  for (const scenario of scenarios) {
    for (let sample = 0; sample < samples; sample += 1) {
      const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, serviceWorkers: 'block' })
      try {
        if (scenario.authenticated) await context.addCookies([{ name: 'tl-performance-auth', value: '1', url: baseURL! }])
        if (scenario.panels) {
          const windows = Array.from({ length: scenario.panels }, (_, index) => ({
            ...createWindowLayout('rss', index + 1, 1440, 1000), id: `performance-panel-${index}`,
          }))
          await context.addInitScript(({ key, windows }) => localStorage.setItem(key, JSON.stringify(windows)),
            { key: getDashboardStorageKeys('performance-analyst').windows, windows })
        }
        const page = await context.newPage()
        const unexpected: string[] = []
        page.on('pageerror', (error) => unexpected.push(`pageerror: ${error.message}`))
        page.on('response', (response) => {
          if (response.status() === 501) unexpected.push(new URL(response.url()).pathname)
        })
        page.on('request', (request) => {
          if (new URL(request.url()).origin !== baseURL) unexpected.push(request.url())
        })
        await page.addInitScript(() => {
          const observations: Observations = { lcp: null, cls: 0, longTasks: [], interactions: [] }
          window.__loadingObservations = observations
          for (const type of ['largest-contentful-paint', 'layout-shift', 'longtask', 'event']) {
            if (!PerformanceObserver.supportedEntryTypes.includes(type)) continue
            new PerformanceObserver((list) => {
              for (const entry of list.getEntries()) {
                if (type === 'largest-contentful-paint') observations.lcp = entry.startTime
                if (type === 'longtask') observations.longTasks.push(entry.duration)
                if (type === 'event') {
                  const event = entry as PerformanceEntry & { interactionId: number }
                  if (event.interactionId) observations.interactions.push({ name: entry.name,
                    duration_ms: entry.duration, interaction_id: event.interactionId })
                }
                if (type === 'layout-shift') {
                  const shift = entry as PerformanceEntry & { hadRecentInput: boolean; value: number }
                  if (!shift.hadRecentInput) observations.cls += shift.value
                }
              }
            }).observe({ type, buffered: true, ...(type === 'event' ? { durationThreshold: 16 } : {}) })
          }
        })
        for (const cache of ['cold', 'warm_reload']) {
          const started = performance.now()
          await page.goto(`${baseURL}${scenario.path}`, { waitUntil: 'domcontentloaded' })
          await scenario.ready(page)
          await page.evaluate(() => new Promise<void>((done) => requestAnimationFrame(() => requestAnimationFrame(() => done()))))
          const readyMs = performance.now() - started
          if (scenario.authenticated) {
            const theme = page.getByRole('button', { name: /mode\. Switch to/ })
            await theme.click()
            await theme.click()
            await page.evaluate(() => new Promise<void>((done) => requestAnimationFrame(() => requestAnimationFrame(() => done()))))
          }
          const observed = await page.evaluate(() => {
            const resources = (performance.getEntriesByType('resource') as PerformanceResourceTiming[]).map((entry) => ({
              path: new URL(entry.name).pathname, type: entry.initiatorType,
              transfer_bytes: entry.transferSize, encoded_body_bytes: entry.encodedBodySize,
              decoded_body_bytes: entry.decodedBodySize, duration_ms: entry.duration,
            }))
            return { ...window.__loadingObservations, resources }
          })
          expect(unexpected, 'All benchmark reads must use explicit local fixtures').toEqual([])
          measurements.push({ scenario: scenario.name, sample, cache, app_ready_ms: readyMs, ...observed })
        }
      } finally { await context.close() }
    }
  }
  const root = resolve(process.env.THREATLENS_PERFORMANCE_DIST ?? 'dist')
  const index = await readFile(resolve(root, 'index.html'))
  const artifact = { schema_version: 1, production_qualified: false,
    scope: 'Production browser assets; read-only synthetic HTTP API fixtures; no field Web Vitals or backend capacity claim',
    asset_index_sha256: createHash('sha256').update(index).digest('hex'),
    browser: browser.version(), node: process.version, viewport: { width: 1440, height: 1000 },
    resource_limits: Object.fromEntries(await Promise.all(['cpu.max', 'memory.max', 'pids.max'].map(async (name) => {
      try { return [name, (await readFile(`/sys/fs/cgroup/${name}`, 'utf8')).trim()] }
      catch { return [name, 'unavailable'] }
    }))),
    compression: process.env.THREATLENS_PERFORMANCE_COMPRESSION === 'true', samples_per_cache_scenario: samples,
    measurements }
  const output = process.env.THREATLENS_PERFORMANCE_OUTPUT ?? info.outputPath('measurements.json')
  await writeFile(output, `${JSON.stringify(artifact, null, 2)}\n`)
  await info.attach('loading-measurements', { path: output, contentType: 'application/json' })
})
