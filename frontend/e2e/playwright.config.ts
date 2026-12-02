import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: '.',
  timeout: 120_000,
  use: {
    baseURL: process.env.E2E_BASE_URL ?? 'http://localhost:5173',
    // Uses the locally installed Chrome so no browser download is needed; set E2E_CHANNEL= to use bundled Chromium.
    channel: process.env.E2E_CHANNEL ?? 'chrome',
    viewport: { width: 1280, height: 900 },
    trace: 'retain-on-failure',
  },
  reporter: [['list']],
})
