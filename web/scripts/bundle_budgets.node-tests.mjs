import assert from 'node:assert/strict'
import { randomBytes } from 'node:crypto'
import { mkdtemp, mkdir, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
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
