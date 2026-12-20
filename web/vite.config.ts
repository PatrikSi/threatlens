import { defineConfig, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'
import { readFile, readdir, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { gzipSync } from 'node:zlib'

function compressedPublicAssets(): Plugin {
  let directory = ''
  return {
    name: 'threatlens-compressed-public-assets',
    apply: 'build',
    configResolved: (config) => { directory = resolve(config.root, config.build.outDir, 'assets') },
    async closeBundle() {
      async function compress(path: string) {
        for (const entry of await readdir(path, { withFileTypes: true })) {
          const asset = resolve(path, entry.name)
          if (entry.isDirectory()) { await compress(asset); continue }
          if (!entry.isFile() || !/\.(js|css|svg|json|ttf)$/.test(entry.name)) continue
          const bytes = await readFile(asset)
          if (bytes.length < 1024) continue
          const compressed = gzipSync(bytes, { level: 5 })
          if (compressed.length < bytes.length) await writeFile(`${asset}.gz`, compressed)
        }
      }
      await compress(directory)
    },
  }
}

export default defineConfig({
  plugins: [react(), compressedPublicAssets()],
  server: {
    host: '0.0.0.0',
    port: 3000,
  },
})
