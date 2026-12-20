import { createServer } from 'node:http'
import { readFile, realpath } from 'node:fs/promises'
import { dirname, extname, resolve, sep } from 'node:path'
import { fileURLToPath } from 'node:url'
import { gzipSync } from 'node:zlib'

import { performanceResponse } from './performance-fixtures.mjs'

const directory = dirname(fileURLToPath(import.meta.url))
const root = await realpath(process.env.THREATLENS_PERFORMANCE_DIST ?? resolve(directory, '../dist'))
const port = Number(process.env.THREATLENS_PERFORMANCE_PORT ?? 4174)
if (!Number.isSafeInteger(port) || port < 1024 || port > 65535) throw new Error('Invalid isolated performance port')
const compress = process.env.THREATLENS_PERFORMANCE_COMPRESSION === 'true'
const types = { '.js': 'application/javascript', '.css': 'text/css', '.svg': 'image/svg+xml',
  '.html': 'text/html', '.ttf': 'font/ttf', '.woff2': 'font/woff2', '.png': 'image/png', '.ico': 'image/x-icon' }
const server = createServer(async (request, response) => {
  try {
    const url = new URL(request.url, `http://127.0.0.1:${port}`)
    if (request.method !== 'GET' && request.method !== 'HEAD') {
      response.writeHead(405, { 'cache-control': 'no-store' }).end()
      return
    }
    if (url.pathname === '/__performance/health') {
      response.writeHead(200, { 'cache-control': 'no-store' }).end('isolated-synthetic-performance-fixture-v1')
      return
    }
    if (url.pathname.startsWith('/api/')) {
      const path = url.pathname.replace(/^\/api\/v1/, '')
      const authenticated = /(?:^|;\s*)tl-performance-auth=1(?:;|$)/.test(request.headers.cookie ?? '')
      const publicRead = ['/auth/registration-settings', '/auth/oidc/settings'].includes(path)
      const value = performanceResponse(path, url.searchParams)
      const status = !authenticated && !publicRead ? 401 : path.startsWith('/workspace/') ? 503 : value === undefined ? 501 : 200
      response.writeHead(status, { 'content-type': 'application/json', 'cache-control': 'no-store' })
        .end(JSON.stringify(status === 200 ? value : { detail: `Synthetic fixture read: ${status}` }))
      return
    }
    const relative = decodeURIComponent(url.pathname).replace(/^\/+/, '')
    let path = resolve(root, relative || 'index.html')
    if (!path.startsWith(`${root}${sep}`)) throw new Error('Asset escapes dist/')
    try { path = await realpath(path) } catch {
      if (extname(path)) { response.writeHead(404, { 'cache-control': 'no-store' }).end(); return }
      path = resolve(root, 'index.html')
    }
    if (!path.startsWith(`${root}${sep}`)) throw new Error('Resolved asset escapes dist/')
    let body = await readFile(path)
    const hashedAsset = url.pathname.startsWith('/assets/')
    const headers = { 'content-type': types[extname(path)] ?? 'application/octet-stream',
      'cache-control': hashedAsset ? 'public, max-age=31536000, immutable' : 'no-store',
      'content-security-policy': "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-src 'none'; font-src 'self'" }
    const compressible = compress && hashedAsset && body.length >= 1024 && ['.js', '.css', '.svg', '.json', '.ttf'].includes(extname(path))
    if (compressible) headers.vary = 'Accept-Encoding'
    if (compressible && /\bgzip\b/.test(request.headers['accept-encoding'] ?? '')) {
      try { body = await readFile(`${path}.gz`) }
      catch { body = gzipSync(body, { level: 5 }) }
      headers['content-encoding'] = 'gzip'
    }
    headers['content-length'] = String(body.length)
    response.writeHead(200, headers).end(request.method === 'HEAD' ? undefined : body)
  } catch {
    response.writeHead(400, { 'cache-control': 'no-store' }).end()
  }
})
server.listen(port, '127.0.0.1')
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => server.close(() => process.exit(0)))
