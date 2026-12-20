import { createHash } from 'node:crypto'
import { readFile, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { expect, test } from '@playwright/test'

type Rect = { x: number; y: number; width: number; height: number }
type LayoutObservation = {
  shifts: Array<{ time_ms: number; value: number; recent_input: boolean; sources: Array<{
    selector: string; text: string; previous: Rect; current: Rect
  }> }>
  snapshots: Array<{ time_ms: number; fonts: string; sections: Array<{ selector: string; rect: Rect }> }>
}
declare global { interface Window { __researchLayout: LayoutObservation } }

test('diagnoses research detail layout shifts with bounded native source observations', async ({ browser, baseURL }, info) => {
  test.setTimeout(45_000)
  expect(new URL(baseURL!).hostname).toBe('127.0.0.1')
  const health = await fetch(`${baseURL}/__performance/health`)
  expect(await health.text()).toBe('isolated-synthetic-performance-fixture-v1')
  const samples = []
  for (let sample = 0; sample < 2; sample += 1) {
    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, serviceWorkers: 'block' })
    try {
      await context.addCookies([{ name: 'tl-performance-auth', value: '1', url: baseURL! }])
      const page = await context.newPage()
      const unexpected: string[] = []
      page.on('pageerror', (error) => unexpected.push(error.message))
      page.on('request', (request) => {
        if (new URL(request.url()).origin !== baseURL) unexpected.push(request.url())
      })
      await page.addInitScript(() => {
        const observations: LayoutObservation = { shifts: [], snapshots: [] }
        window.__researchLayout = observations
        const rect = (value: DOMRectReadOnly) => ({ x: value.x, y: value.y, width: value.width, height: value.height })
        const selector = (node: Node | null) => {
          const element = node instanceof Element ? node : node?.parentElement
          if (!element) return 'removed'
          const id = element.id ? `#${element.id}` : ''
          const label = element.getAttribute('aria-labelledby')
          return `${element.tagName.toLowerCase()}${id}${label ? `[aria-labelledby="${label}"]` : ''}.${Array.from(element.classList).slice(0, 3).join('.')}`
        }
        new PerformanceObserver((list) => {
          for (const value of list.getEntries()) {
            const shift = value as PerformanceEntry & { value: number; hadRecentInput: boolean; sources: Array<{
              node: Node | null; previousRect: DOMRectReadOnly; currentRect: DOMRectReadOnly
            }> }
            observations.shifts.push({ time_ms: shift.startTime, value: shift.value, recent_input: shift.hadRecentInput,
              sources: shift.sources.map((source) => ({ selector: selector(source.node),
                text: source.node?.textContent?.trim().slice(0, 160) ?? '',
                previous: rect(source.previousRect), current: rect(source.currentRect) })) })
          }
        }).observe({ type: 'layout-shift', buffered: true })
        const selectors = ['main', 'main h1', '[aria-labelledby="research-runs-heading"]',
          '[aria-labelledby="research-run-heading"]', '[aria-labelledby="research-question-heading"]',
          '#research-start-help', 'main [role="status"]']
        let count = 0
        const timer = setInterval(() => {
          observations.snapshots.push({ time_ms: performance.now(), fonts: document.fonts.status,
            sections: selectors.flatMap((query) => Array.from(document.querySelectorAll(query)).map((element) => ({
              selector: query, rect: rect(element.getBoundingClientRect()),
            }))) })
          if (++count >= 30) clearInterval(timer)
        }, 50)
      })
      for (const cache of ['cold', 'warm_reload']) {
        await page.goto('/research/performance-session', { waitUntil: 'domcontentloaded' })
        await expect(page.getByRole('heading', { name: 'Research findings', exact: true })).toBeVisible()
        await page.waitForTimeout(1600)
        const measured = await page.evaluate(() => ({ ...window.__researchLayout,
          layout_shift_supported: PerformanceObserver.supportedEntryTypes.includes('layout-shift'),
          resources: (performance.getEntriesByType('resource') as PerformanceResourceTiming[]).map((entry) => ({
            path: new URL(entry.name).pathname, start_ms: entry.startTime, response_end_ms: entry.responseEnd,
          })) }))
        expect(unexpected).toEqual([])
        samples.push({ sample, cache, ...measured,
          cls: measured.shifts.reduce((total, shift) => total + (shift.recent_input ? 0 : shift.value), 0) })
        await page.screenshot({ path: info.outputPath(`research-layout-${sample}-${cache}.png`), fullPage: true })
      }
    } finally { await context.close() }
  }
  const output = process.env.THREATLENS_RESEARCH_LAYOUT_OUTPUT ?? info.outputPath('research-layout.json')
  const index = await readFile(resolve(process.env.THREATLENS_PERFORMANCE_DIST ?? 'dist', 'index.html'))
  await writeFile(output, `${JSON.stringify({ schema_version: 1, production_qualified: false,
    scope: 'Bounded synthetic initial research-detail layout; native shift sources; no field Web Vitals or universal loading claim',
    browser: browser.version(), node: process.version,
    asset_index_sha256: createHash('sha256').update(index).digest('hex'),
    viewport: { width: 1440, height: 1000 },
    resource_limits: Object.fromEntries(await Promise.all(['cpu.max', 'memory.max', 'pids.max'].map(async (name) => {
      try { return [name, (await readFile(`/sys/fs/cgroup/${name}`, 'utf8')).trim()] }
      catch { return [name, 'unavailable'] }
    }))), samples }, null, 2)}\n`)
  await info.attach('research-layout-sources', { path: output, contentType: 'application/json' })
  for (const sample of samples) {
    expect(sample.layout_shift_supported, 'The regression requires native layout-shift observations').toBe(true)
    expect(sample.cls, `Initial research layout, sample ${sample.sample} ${sample.cache}`).toBeLessThanOrEqual(0.1)
  }
})
