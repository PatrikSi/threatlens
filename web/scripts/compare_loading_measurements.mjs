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
  assert.ok(Number.isInteger(artifact.samples_per_cache_scenario) && artifact.samples_per_cache_scenario >= 3)
  assert.match(artifact.asset_index_sha256, /^[a-f0-9]{64}$/)
}
assert.equal(baseline.browser, candidate.browser, 'Compare the same browser build')
assert.equal(baseline.node, candidate.node, 'Compare the same Node runtime')
assert.deepEqual(baseline.viewport, candidate.viewport, 'Compare the same viewport')
assert.equal(baseline.scope, candidate.scope, 'Compare the same measurement contract')
assert.deepEqual(baseline.resource_limits, candidate.resource_limits, 'Compare the same recorded resource ceilings')

function percentile(values, proportion) {
  assert.ok(values.every((n) => Number.isFinite(n) && n >= 0), 'Measurements must be finite and nonnegative')
  return values.slice().sort((a, b) => a - b)[Math.max(0, Math.ceil(values.length * proportion) - 1)]
}
function grouped(artifact) {
  const groups = new Map()
  for (const measurement of artifact.measurements) {
    assert.ok(typeof measurement.scenario === 'string' && ['cold', 'warm_reload'].includes(measurement.cache))
    assert.ok(Number.isInteger(measurement.sample) && measurement.sample >= 0)
    assert.ok(Array.isArray(measurement.resources))
    assert.ok(measurement.resources.every((row) => Number.isFinite(row.transfer_bytes) && row.transfer_bytes >= 0))
    const key = `${measurement.scenario}:${measurement.cache}`
    const rows = groups.get(key) ?? []
    assert.ok(!rows.some((row) => row.sample === measurement.sample), `Duplicate measurement: ${key}/${measurement.sample}`)
    rows.push(measurement)
    groups.set(key, rows)
  }
  for (const [key, rows] of groups) assert.equal(rows.length, artifact.samples_per_cache_scenario, `Incomplete samples: ${key}`)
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
    return { samples: values.length, app_ready_p50_ms: percentile(ready, 0.5),
      app_ready_p95_ms: percentile(ready, 0.95), transfer_p50_bytes: percentile(transfer, 0.5) }
  }
  const a = summarize(rows)
  const b = summarize(other)
  scenarios.push({ scenario: key, baseline: a, candidate: b,
    transfer_reduction_pct: a.transfer_p50_bytes ? 100 * (1 - b.transfer_p50_bytes / a.transfer_p50_bytes) : null,
    app_ready_p50_change_ms: b.app_ready_p50_ms - a.app_ready_p50_ms,
    latency_review_required: b.app_ready_p95_ms > a.app_ready_p95_ms * 1.2 + 150 })
}
const result = { schema_version: 1, production_qualified: false,
  qualification: 'Controlled synthetic navigation comparison. Small-sample tail latency requires review; no SLA or field Web Vitals claim.',
  baseline_asset_index_sha256: baseline.asset_index_sha256,
  candidate_asset_index_sha256: candidate.asset_index_sha256,
  browser: candidate.browser, node: candidate.node,
  scenarios }
await writeFile(outputPath, `${JSON.stringify(result, null, 2)}\n`)
console.log(`Compared ${scenarios.length} scenarios/cache states; ${scenarios.filter((row) => row.latency_review_required).length} latency results require review.`)
