import { defineConfig } from '@playwright/test'

process.env.NO_PROXY = [process.env.NO_PROXY, '127.0.0.1', 'localhost'].filter(Boolean).join(',')

export default defineConfig({
  testDir: './tests',
  use: { baseURL: 'http://127.0.0.1:4174', channel: 'msedge' },
  webServer: {
    command: 'npm run dev -- --host 127.0.0.1 --port 4174 --strictPort --bypass-lock',
    url: 'http://127.0.0.1:4174',
    reuseExistingServer: !process.env.CI,
  },
})
