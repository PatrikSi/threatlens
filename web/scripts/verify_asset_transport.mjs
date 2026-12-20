import assert from 'node:assert/strict'
import { request as httpRequest } from 'node:http'
import { createHash } from 'node:crypto'
import { gunzipSync } from 'node:zlib'
import { writeFile } from 'node:fs/promises'

const [target, output] = process.argv.slice(2)
assert.ok(target, 'Usage: node scripts/verify_asset_transport.mjs http://127.0.0.1:PORT [OUTPUT.json]')
const base = new URL(target)
assert.ok(base.protocol === 'http:' && base.port && Number(base.port) > 0
  && ['127.0.0.1', '[::1]'].includes(base.hostname)
  && base.pathname === '/' && !base.username && !base.password && !base.search && !base.hash,
'Asset transport probes require an explicit isolated loopback HTTP origin on a non-default port')

function read(path, encoding, uploadControl = false, extraHeaders = {}) {
  return new Promise((resolve, reject) => {
    const request = httpRequest(new URL(path, base), { method: uploadControl ? 'POST' : 'GET',
      headers: { 'accept-encoding': encoding, ...extraHeaders, ...(uploadControl ? { 'content-length': '2000000' } : {}) }, timeout: 10_000 }, (response) => {
      const chunks = []
      let bytes = 0
      response.on('data', (chunk) => {
        bytes += chunk.length
        if (bytes > 5_000_000) { request.destroy(new Error('Probe response exceeds byte limit')); return }
        chunks.push(chunk)
      })
      response.on('end', () => resolve({ status: response.statusCode, headers: response.headers,
        rawHeaders: response.rawHeaders, body: Buffer.concat(chunks) }))
      response.on('error', reject)
    })
    request.on('timeout', () => request.destroy(new Error('Asset transport probe timed out')))
    request.on('error', reject)
    request.end()
  })
}
const html = await read('/', 'gzip')
assert.equal(html.status, 200)
assert.equal(html.headers['content-encoding'], undefined, 'HTML must remain outside asset compression')
assert.match(html.headers['cache-control'] ?? '', /no-store/)
const asset = html.body.toString().match(/<script\b[^>]*type=["']module["'][^>]*src=["']([^"']+)["']/)?.[1]
assert.ok(asset?.startsWith('/assets/') && !asset.includes('..'), 'Expected a local fingerprinted module asset')
const plain = await read(asset, 'identity')
const compressed = await read(asset, 'gzip')
assert.equal(plain.status, 200)
assert.equal(compressed.status, 200)
assert.equal(plain.headers['content-encoding'], undefined)
assert.equal(compressed.headers['content-encoding'], 'gzip')
assert.match(compressed.headers.vary ?? '', /accept-encoding/i)
assert.match(compressed.headers['cache-control'] ?? '', /public.*max-age=31536000.*immutable/)
assert.deepEqual(gunzipSync(compressed.body, { maxOutputLength: 5_000_000 }), plain.body, 'Gzip must preserve exact asset content')
assert.ok(compressed.body.length < plain.body.length, 'Compression must reduce actual wire bytes')
const partial = await read(asset, 'identity', false, { range: 'bytes=0-31' })
assert.equal(partial.status, 206)
assert.equal(partial.body.length, 32)
assert.ok(plain.headers.etag, 'Actual static responses must support validation')
const unchanged = await read(asset, 'identity', false, { 'if-none-match': plain.headers.etag })
assert.equal(unchanged.status, 304)
for (const response of [plain, compressed, partial, unchanged]) {
  assert.equal(response.headers['cache-control'], 'public, max-age=31536000, immutable')
  assert.equal(response.rawHeaders.filter((value, index) => index % 2 === 0 && value.toLowerCase() === 'cache-control').length, 1)
}
const stylesheet = html.body.toString().match(/<link\b[^>]*rel=["']stylesheet["'][^>]*href=["']([^"']+)["']/)?.[1]
assert.ok(stylesheet?.startsWith('/assets/') && !stylesheet.includes('..'))
const css = await read(stylesheet, 'identity')
const fonts = [...new Set(css.body.toString().match(/\/assets\/[A-Za-z0-9._-]+\.ttf/g) ?? [])]
assert.equal(fonts.length, 5, 'All five unchanged fonts must use fingerprinted asset URLs')
const font = await read(fonts[0], 'identity')
const compressedFont = await read(fonts[0], 'gzip')
assert.equal(font.status, 200)
assert.equal(compressedFont.status, 200)
assert.equal(compressedFont.headers['content-encoding'], 'gzip')
assert.equal(font.headers['cache-control'], 'public, max-age=31536000, immutable')
assert.deepEqual(gunzipSync(compressedFont.body, { maxOutputLength: 5_000_000 }), font.body)
const apiControlPath = process.env.THREATLENS_ASSET_PROBE_API_PATH ?? '/api/v1/auth/registration-settings'
assert.ok(apiControlPath.startsWith('/api/v1/') && !apiControlPath.includes('..'), 'Invalid local API control path')
const api = await read(apiControlPath, 'gzip')
const apiControl = process.env.THREATLENS_ASSET_PROBE_API_STATUS ?? '200'
const expectedApiStatuses = apiControl === 'unavailable' ? [502, 504] : [Number(apiControl)]
assert.ok(expectedApiStatuses.every((status) => [200, 502, 504].includes(status)), 'Invalid explicit API control status')
assert.ok(expectedApiStatuses.includes(api.status), 'Isolated API control status differs from the declared positive/negative case')
assert.equal(api.headers['content-encoding'], undefined, 'API responses must remain outside asset compression')
const privateCases = [api, await read('/api/v1', 'gzip'), await read('/api/not-a-route', 'gzip'),
  await read('/api/v1/auth/registration-settings', 'gzip', true), await read('/assets/threatlens-missing-fixture.js', 'gzip')]
assert.deepEqual(privateCases.slice(1).map((response) => response.status), [308, 404, 413, 404])
for (const response of privateCases) {
  assert.equal(response.headers['cache-control'], 'no-store', 'Private/error responses must have one authoritative no-store policy')
  for (const header of ['cache-control', 'x-request-id']) {
    assert.equal(response.rawHeaders.filter((value, index) => index % 2 === 0 && value.toLowerCase() === header).length,
      1, `Expected one ${header} on private/error response ${response.status}`)
  }
}
const theme = await read('/theme-init.js', 'gzip')
assert.equal(theme.status, 200)
assert.equal(theme.headers['cache-control'], 'no-cache, max-age=0, must-revalidate')
const result = { schema_version: 1, asset, raw_bytes: plain.body.length,
  gzip_bytes: compressed.body.length, reduction_pct: 100 * (1 - compressed.body.length / plain.body.length),
  decoded_sha256: createHash('sha256').update(plain.body).digest('hex'),
  html_compressed: false, api_compressed: false, api_control_bytes: api.body.length,
  private_statuses: privateCases.map((response) => response.status), theme_revalidation: true,
  immutable_statuses: [plain.status, partial.status, unchanged.status], missing_asset_no_store: true,
  fingerprinted_font_count: fonts.length, font_control: { path: fonts[0], raw_bytes: font.body.length,
    gzip_bytes: compressedFont.body.length, decoded_sha256: createHash('sha256').update(font.body).digest('hex') },
  qualification: 'Actual HTTP transport probe; caller must identify the isolated image/configuration under test.' }
if (output) await writeFile(output, `${JSON.stringify(result, null, 2)}\n`)
console.log(JSON.stringify(result))
