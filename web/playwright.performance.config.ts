import { defineConfig } from '@playwright/test'

const port = Number(process.env.THREATLENS_PERFORMANCE_PORT ?? 4174)
export default defineConfig({
  testDir: './browser', testMatch: '**/*.performance.ts', workers: 1, retries: 0,
  timeout: 90_000, forbidOnly: true, outputDir: './test-results/performance',
  projects: [{ name: 'chromium', use: { browserName: 'chromium',
    launchOptions: { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE } } }],
  use: { baseURL: `http://127.0.0.1:${port}`, viewport: { width: 1440, height: 1000 } },
  webServer: {
    command: 'node scripts/serve_performance_bundle.mjs',
    url: `http://127.0.0.1:${port}/__performance/health`, reuseExistingServer: false,
  },
})
