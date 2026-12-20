import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { lstat, readFile, readdir } from 'node:fs/promises'
import { dirname, extname, relative, resolve, sep } from 'node:path'
import { fileURLToPath } from 'node:url'
import { gunzipSync, gzipSync } from 'node:zlib'

const directory = dirname(fileURLToPath(import.meta.url))
export const defaultBudgets = JSON.parse(await readFile(resolve(directory, 'bundle-budgets.json'), 'utf8'))

/** Count every lazy chunk as well as startup JS; splitting cannot evade the total budget. */
export async function inspectProductionBundle(distDirectory, budgets = defaultBudgets) {
  const root = resolve(distDirectory)
  const html = await readFile(resolve(root, 'index.html'), 'utf8')
  const source = html.match(/<script\b[^>]*type=["']module["'][^>]*src=["']([^"']+)["']/)?.[1]
  assert.ok(source, 'Production HTML must reference its module entry')
  const entry = resolve(root, source.replace(/^\/+/, ''))
  assert.ok(entry.startsWith(`${root}${sep}`), 'Module entry must remain inside dist/')
  const assets = []
  async function visit(path) {
    const stat = await lstat(path)
    assert.ok(!stat.isSymbolicLink(), 'Production assets must not contain symlinks')
    if (stat.isDirectory()) {
      for (const child of (await readdir(path)).sort()) await visit(resolve(path, child))
    } else if (['.js', '.css', '.ttf'].includes(extname(path))) {
      const bytes = await readFile(path)
      const compressed = gzipSync(bytes, { level: budgets.gzip_level })
      let compressedBytes = compressed.length
      if (budgets.require_precompressed && bytes.length >= 1024 && compressed.length < bytes.length) {
        let encoded
        try { encoded = await readFile(`${path}.gz`) }
        catch { throw new Error(`Missing precompressed public asset: ${relative(root, path)}`) }
        assert.deepEqual(gunzipSync(encoded, { maxOutputLength: 5_000_000 }), bytes,
          `Precompressed asset differs from its source: ${relative(root, path)}`)
        compressedBytes = encoded.length
      }
      assets.push({
        path: relative(root, path).split(sep).join('/'),
        bytes: bytes.length,
        gzip_bytes: compressedBytes,
        sha256: createHash('sha256').update(bytes).digest('hex'),
      })
    }
  }
  await visit(resolve(root, 'assets'))
  const main = assets.find((asset) => asset.path === relative(root, entry).split(sep).join('/'))
  assert.ok(main, 'Production module entry must be an inventoried JS asset')
  const measured = {
    entry_gzip_bytes: main.gzip_bytes,
    total_js_gzip_bytes: assets.filter((asset) => asset.path.endsWith('.js')).reduce((n, asset) => n + asset.gzip_bytes, 0),
    total_css_gzip_bytes: assets.filter((asset) => asset.path.endsWith('.css')).reduce((n, asset) => n + asset.gzip_bytes, 0),
    total_font_bytes: assets.filter((asset) => asset.path.endsWith('.ttf')).reduce((n, asset) => n + asset.bytes, 0),
    total_font_gzip_bytes: assets.filter((asset) => asset.path.endsWith('.ttf')).reduce((n, asset) => n + asset.gzip_bytes, 0),
  }
  if (budgets.font_sha256) assert.deepEqual(assets.filter((asset) => asset.path.endsWith('.ttf')).map((asset) => asset.sha256).sort(),
    budgets.font_sha256.slice().sort(), 'Bundled fonts changed; review copyright, license and byte budgets before updating the asset pins')
  for (const [metric, limit] of Object.entries(budgets.limits)) {
    assert.ok(Number.isSafeInteger(limit) && limit > 0, `Invalid bundle budget: ${metric}`)
    assert.ok(measured[metric] <= limit,
      `Compressed bundle budget exceeded: ${metric}=${measured[metric]} bytes, limit=${limit}; review the measured change before updating budgets`)
  }
  return { schema_version: 1, gzip_level: budgets.gzip_level, measured, limits: budgets.limits, assets }
}
