import { defineConfig } from '@playwright/test'

const passkeys = process.env.THREATLENS_BROWSER_PASSKEYS === 'true'
const baseURL = process.env.THREATLENS_BROWSER_BASE_URL
if (!baseURL || !process.env.THREATLENS_BROWSER_CONTROL_TOKEN) {
  throw new Error('Use web/browser/server/run.py; real-server tests cannot target an existing deployment')
}

if (passkeys && !/^https:\/\/localhost:\d+$/.test(baseURL)) {
  throw new Error('The passkey suite requires a disposable HTTPS loopback service')
}
export default defineConfig({
  testDir: './browser/server', workers: 1,
  testMatch: passkeys ? '**/passkeys.browser.ts' : '**/*.browser.ts',
  testIgnore: passkeys ? [] : ['**/passkeys.browser.ts'],
  forbidOnly: Boolean(process.env.CI), retries: 0, timeout: 45_000,
  outputDir: passkeys ? './test-results/real-server-passkeys'
    : process.env.THREATLENS_BROWSER_AI_PROVIDERS === 'true'
    ? './test-results/real-server-ai-providers'
    : './test-results/real-server',
  use: { baseURL, ignoreHTTPSErrors: passkeys, viewport: { width: 1440, height: 1000 }, trace: 'retain-on-failure' },
  projects: ['chromium', 'firefox', 'webkit'].map((browserName) => ({
    name: browserName, use: { browserName: browserName as 'chromium' | 'firefox' | 'webkit' },
  })),
  webServer: {
    command: 'npx vite --config vite.browser-server.config.ts', url: baseURL,
    ignoreHTTPSErrors: passkeys,
    env: { VITE_API_BASE_URL: '/api/v1' }, reuseExistingServer: false,
  },
})
