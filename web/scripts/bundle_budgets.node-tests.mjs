import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { mkdtemp, mkdir, readFile, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { gzipSync } from 'node:zlib'
import { inspectProductionBundle } from './bundle_budgets.mjs'

async function fixture(t, entry = '/assets/main.js') {
  const root = await mkdtemp(join(tmpdir(), 'threatlens-bundle-budget-'))
  t.after(() => rm(root, { recursive: true, force: true }))
  await mkdir(join(root, 'assets'))
  await writeFile(join(root, 'index.html'), `<script type="module" src="${entry}"></script>`)
  await writeFile(join(root, 'assets/main.js'), 'console.log("bounded startup");')
  return root
}
const budgets = { gzip_level: 5, limits: { entry_gzip_bytes: 100, total_js_gzip_bytes: 200, total_css_gzip_bytes: 100 } }

test('inventories startup and lazy chunks with deterministic compressed bytes and hashes', async (t) => {
  const root = await fixture(t)
  await writeFile(join(root, 'assets/lazy.js'), 'export const lazy = true;')
  const first = await inspectProductionBundle(root, budgets)
  const second = await inspectProductionBundle(root, budgets)
  assert.deepEqual(first, second)
  assert.equal(first.assets.length, 2)
  assert.ok(first.measured.total_js_gzip_bytes > first.measured.entry_gzip_bytes)
  assert.match(first.assets[0].sha256, /^[a-f0-9]{64}$/)
})

test('rejects aggregate growth hidden behind a lazy import', async (t) => {
  const root = await fixture(t)
  await writeFile(join(root, 'assets/lazy.js'), randomBytes(1024).toString('base64'))
  await assert.rejects(inspectProductionBundle(root, budgets), /total_js_gzip_bytes/)
})

test('rejects module entries outside the supplied production directory', async (t) => {
  const root = await fixture(t, '../../private.js')
  await assert.rejects(inspectProductionBundle(root, budgets), /inside dist/)
})

test('requires correct precompressed sidecars for production-size assets', async (t) => {
  const root = await fixture(t)
  await writeFile(join(root, 'assets/main.js'), 'export const content = "bounded asset";\n'.repeat(100))
  await assert.rejects(inspectProductionBundle(root, { ...budgets, require_precompressed: true }), /Missing precompressed/)
  await writeFile(join(root, 'assets/main.js.gz'), gzipSync('Different asset content'))
  await assert.rejects(inspectProductionBundle(root, { ...budgets, require_precompressed: true }), /Precompressed asset differs/)
})

async function comparison(t, change = () => {}) {
  const root = await fixture(t)
  const artifacts = [false, true].map((candidate) => ({
    schema_version: 1, production_qualified: false, asset_index_sha256: (candidate ? 'b' : 'a').repeat(64),
    browser: '161.0.8219.4', node: process.version, viewport: { width: 1440, height: 1000 },
    scope: 'Synthetic read-only navigation fixture', compression: candidate,
    resource_limits: { 'cpu.max': '200000 100000', 'memory.max': '2147483648', 'pids.max': '512' },
    samples_per_cache_scenario: 3,
    measurements: ['cold', 'warm_reload'].flatMap((cache) => [0, 1, 2].map((sample) => ({
      scenario: 'diagnostic', cache, sample, app_ready_ms: sample === 2 ? 1000 : candidate ? 600 : 100,
      lcp: candidate ? 64 : 60, cls: 0.005, longTasks: [], resources: [{ transfer_bytes: candidate ? 300 : 1000 }],
    }))),
  }))
  change(...artifacts)
  const paths = ['before.json', 'after.json', 'comparison.json'].map((name) => join(root, name))
  await Promise.all(artifacts.map((artifact, index) => writeFile(paths[index], JSON.stringify(artifact))))
  const run = () => execFileSync(process.execPath,
    [fileURLToPath(new URL('./compare_loading_measurements.mjs', import.meta.url)), ...paths], { encoding: 'utf8', stdio: 'pipe' })
  return { run, result: async () => JSON.parse(await readFile(paths[2], 'utf8')) }
}

test('flags median readiness regressions even when p95 and native paint stay stable', async (t) => {
  const cli = await comparison(t)
  cli.run()
  const result = await cli.result()
  for (const row of result.scenarios) {
    assert.equal(row.transfer_reduction_pct, 70)
    assert.equal(row.candidate.app_ready_p95_ms, row.baseline.app_ready_p95_ms)
    assert.deepEqual(row.review_reasons, ['app_ready_p50_ms'])
    assert.equal(row.candidate.observed_lcp_p50_ms - row.baseline.observed_lcp_p50_ms, 4)
  }
  assert.match(result.readiness_scope, /expect polling/)
})

test('retains and flags native CPU tails without attributing them to load alone', async (t) => {
  const cli = await comparison(t, (before, after) => {
    for (const row of before.measurements) row.longTasks = [100]
    for (const row of after.measurements) row.longTasks = row.sample === 2 ? [100, 300] : [100]
  })
  cli.run()
  const result = await cli.result()
  assert.ok(result.scenarios.every((row) => row.review_reasons.includes('long_task_total_p95_ms')
    && row.review_reasons.includes('long_task_max_ms')))
  assert.match(result.native_observation_scope, /theme-toggle/)
})

test('rejects equally missing resource evidence and invalid complete-looking sample ranges', async (t) => {
  const absent = await comparison(t, (before, after) => {
    delete before.resource_limits
    delete after.resource_limits
  })
  assert.throws(absent.run, /bounded resource ceilings/)
  const indices = await comparison(t, (before, after) => {
    for (const row of [...before.measurements, ...after.measurements]) row.sample += 3
  })
  assert.throws(indices.run, /declared range/)
  for (const [field, diagnostic] of [['lcp', /native LCP/], ['cls', /layout-shift/], ['longTasks', /long-task/]]) {
    const missing = await comparison(t, (before, after) => {
      for (const row of [...before.measurements, ...after.measurements]) delete row[field]
    })
    assert.throws(missing.run, diagnostic)
  }
  const unavailable = await comparison(t, (before, after) => {
    for (const row of [...before.measurements, ...after.measurements]) row.lcp = null
  })
  unavailable.run()
  for (const row of (await unavailable.result()).scenarios) {
    assert.equal(row.candidate.observed_lcp_p50_ms, null)
    assert.ok(row.review_reasons.includes('lcp_observation_incomplete'))
  }
})
