import assert from 'node:assert/strict'
import { readFile, writeFile } from 'node:fs/promises'

const [baselinePath, candidatePath, outputPath] = process.argv.slice(2)
assert.ok(baselinePath && candidatePath && outputPath,
  'Usage: node scripts/compare_loading_measurements.mjs BASELINE.json CANDIDATE.json OUTPUT.json')
const baseline = JSON.parse(await readFile(baselinePath, 'utf8'))
const candidate = JSON.parse(await readFile(candidatePath, 'utf8'))
for (const artifact of [baseline, candidate]) {
  assert.equal(artifact.schema_version, 1)
  assert.equal(artifact.production_qualified, false)
  assert.ok(Array.isArray(artifact.measurements) && artifact.measurements.length > 0)
  assert.ok(Number.isInteger(artifact.samples_per_cache_scenario)
    && artifact.samples_per_cache_scenario >= 3 && artifact.samples_per_cache_scenario <= 20)
  assert.match(artifact.asset_index_sha256, /^[a-f0-9]{64}$/)
  assert.ok(typeof artifact.browser === 'string' && artifact.browser.trim(), 'Record the actual browser build')
  assert.match(artifact.node, /^v\d+\.\d+\.\d+$/, 'Record the actual Node runtime')
  assert.ok(typeof artifact.scope === 'string' && artifact.scope.trim(), 'Record the measurement scope')
  assert.ok(Number.isSafeInteger(artifact.viewport?.width) && artifact.viewport.width > 0
    && Number.isSafeInteger(artifact.viewport?.height) && artifact.viewport.height > 0, 'Record the viewport')
  assert.equal(typeof artifact.compression, 'boolean', 'Record the public compression setting')
  const limits = artifact.resource_limits
  assert.ok(limits && typeof limits === 'object', 'Record bounded resource ceilings')
  assert.match(limits['cpu.max'], /^[1-9]\d* [1-9]\d*$/, 'CPU quota must be observed and bounded')
  assert.ok(limits['cpu.max'].split(' ').every((value) => Number.isSafeInteger(Number(value))),
    'CPU quota and period must be exact finite observations')
  for (const key of ['memory.max', 'pids.max']) {
    assert.match(limits[key], /^[1-9]\d*$/, `${key} must be observed and bounded`)
    assert.ok(Number.isSafeInteger(Number(limits[key])), `${key} must be an exact finite ceiling`)
  }
}
assert.equal(baseline.browser, candidate.browser, 'Compare the same browser build')
assert.equal(baseline.node, candidate.node, 'Compare the same Node runtime')
assert.deepEqual(baseline.viewport, candidate.viewport, 'Compare the same viewport')
assert.equal(baseline.scope, candidate.scope, 'Compare the same measurement contract')
assert.deepEqual(baseline.resource_limits, candidate.resource_limits, 'Compare the same recorded resource ceilings')

function percentile(values, proportion) {
  assert.ok(values.length > 0, 'A percentile needs observations')
  assert.ok(values.every((n) => Number.isFinite(n) && n >= 0), 'Measurements must be finite and nonnegative')
  return values.slice().sort((a, b) => a - b)[Math.max(0, Math.ceil(values.length * proportion) - 1)]
}
function grouped(artifact) {
  const groups = new Map()
  for (const measurement of artifact.measurements) {
    assert.ok(typeof measurement.scenario === 'string' && measurement.scenario.trim()
      && !measurement.scenario.includes(':') && ['cold', 'warm_reload'].includes(measurement.cache))
    assert.ok(Number.isInteger(measurement.sample) && measurement.sample >= 0
      && measurement.sample < artifact.samples_per_cache_scenario, 'Sample indices must cover the declared range')
    assert.ok(measurement.lcp === null || Number.isFinite(measurement.lcp) && measurement.lcp >= 0,
      'Record a finite native LCP or an explicit unavailable value')
    assert.ok(Number.isFinite(measurement.cls) && measurement.cls >= 0, 'Record native layout-shift observations')
    assert.ok(Array.isArray(measurement.longTasks)
      && measurement.longTasks.every((n) => Number.isFinite(n) && n >= 0), 'Record native long-task observations')
    assert.ok(Array.isArray(measurement.resources))
    assert.ok(measurement.resources.every((row) => Number.isFinite(row.transfer_bytes) && row.transfer_bytes >= 0))
    const key = `${measurement.scenario}:${measurement.cache}`
    const rows = groups.get(key) ?? []
    assert.ok(!rows.some((row) => row.sample === measurement.sample), `Duplicate measurement: ${key}/${measurement.sample}`)
    rows.push(measurement)
    groups.set(key, rows)
  }
  for (const [key, rows] of groups) assert.equal(rows.length, artifact.samples_per_cache_scenario, `Incomplete samples: ${key}`)
  for (const row of artifact.measurements) {
    assert.ok(groups.has(`${row.scenario}:cold`) && groups.has(`${row.scenario}:warm_reload`),
      'Every scenario needs both cold and warm cache observations')
  }
  return groups
}
const before = grouped(baseline)
const after = grouped(candidate)
assert.deepEqual([...before.keys()].sort(), [...after.keys()].sort(), 'Compare identical scenarios/cache states')
const scenarios = []
for (const [key, rows] of before) {
  const other = after.get(key)
  assert.equal(rows.length, other.length, `Sample count differs for ${key}`)
  assert.ok(rows.length >= 3, `At least three paired samples required for ${key}`)
  function summarize(values) {
    const ready = values.map((value) => value.app_ready_ms)
    const transfer = values.map((value) => value.resources.reduce((n, resource) => n + resource.transfer_bytes, 0))
    const paints = values.flatMap((value) => value.lcp === null ? [] : [value.lcp])
    const tasks = values.map((value) => value.longTasks.reduce((sum, duration) => sum + duration, 0))
    return { samples: values.length, app_ready_p50_ms: percentile(ready, 0.5),
      app_ready_p95_ms: percentile(ready, 0.95), transfer_p50_bytes: percentile(transfer, 0.5),
      observed_lcp_samples: paints.length, observed_lcp_p50_ms: paints.length ? percentile(paints, 0.5) : null,
      observed_lcp_p95_ms: paints.length ? percentile(paints, 0.95) : null,
      observed_cls_p95: percentile(values.map((value) => value.cls), 0.95),
      long_task_total_p50_ms: percentile(tasks, 0.5), long_task_total_p95_ms: percentile(tasks, 0.95),
      long_task_max_ms: Math.max(...values.flatMap((value) => value.longTasks), 0) }
  }
  const a = summarize(rows)
  const b = summarize(other)
  const reasons = []
  if (a.observed_lcp_samples !== a.samples || b.observed_lcp_samples !== b.samples) reasons.push('lcp_observation_incomplete')
  for (const metric of ['app_ready_p50_ms', 'app_ready_p95_ms', 'observed_lcp_p50_ms', 'observed_lcp_p95_ms']) {
    if (a[metric] !== null && b[metric] !== null && b[metric] > a[metric] * 1.2 + 150) reasons.push(metric)
  }
  for (const metric of ['long_task_total_p95_ms', 'long_task_max_ms']) {
    if (b[metric] > a[metric] * 1.2 + 100) reasons.push(metric)
  }
  if (b.observed_cls_p95 > 0.1) reasons.push('observed_cls_over_budget')
  scenarios.push({ scenario: key, baseline: a, candidate: b,
    transfer_reduction_pct: a.transfer_p50_bytes ? 100 * (1 - b.transfer_p50_bytes / a.transfer_p50_bytes) : null,
    app_ready_p50_change_ms: b.app_ready_p50_ms - a.app_ready_p50_ms,
    latency_review_required: reasons.some((reason) => reason.startsWith('app_ready_') || reason.startsWith('observed_lcp_')),
    review_required: reasons.length > 0, review_reasons: reasons })
}
const result = { schema_version: 1, production_qualified: false,
  qualification: 'Controlled synthetic navigation comparison. Small-sample tail latency requires review; no SLA or field Web Vitals claim.',
  readiness_scope: 'Automation wall time includes expect polling and two animation frames; target-visible timestamps are not instrumented.',
  native_observation_scope: 'LCP is native paint timing; long tasks include navigation and, for authenticated views, two subsequent theme-toggle smoke clicks. Task start times were not captured.',
  native_support_limit: 'The original harness did not record supported entry types. Empty long-task arrays mean no recorded events, not proof of no CPU blocking in an unsupported engine.',
  review_thresholds: { readiness_and_lcp: '20 percent plus 150ms', long_task_tail: '20 percent plus 100ms', observed_cls_p95: 0.1 },
  baseline_asset_index_sha256: baseline.asset_index_sha256,
  candidate_asset_index_sha256: candidate.asset_index_sha256,
  browser: candidate.browser, node: candidate.node,
  scenarios }
await writeFile(outputPath, `${JSON.stringify(result, null, 2)}\n`)
console.log(`Compared ${scenarios.length} scenarios/cache states; ${scenarios.filter((row) => row.review_required).length} results require review.`)
