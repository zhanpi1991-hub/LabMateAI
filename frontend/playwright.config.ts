import { defineConfig, devices } from '@playwright/test'
import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'

// Separate ports and a throwaway data directory: the test never touches your workspace.
const API_PORT = 8765
const WEB_PORT = 5765
const dataDir = mkdtempSync(path.join(tmpdir(), 'labmate-e2e-'))
const python = process.platform === 'win32' ? '.venv\\Scripts\\python.exe' : '.venv/bin/python'

export default defineConfig({
  testDir: './e2e',
  workers: 1, // all tests share one backend database
  timeout: 120_000,
  expect: { timeout: 15_000 },
  reporter: 'list',
  use: {
    baseURL: `http://localhost:${WEB_PORT}`,
    // uses an installed browser; set E2E_CHANNEL=chrome (or "chromium" after `npx playwright install chromium`)
    channel: process.env.E2E_CHANNEL || 'msedge',
    trace: 'retain-on-failure',
    // no transitions mid-measurement; this also exercises the reduced-motion styles
    contextOptions: { reducedMotion: 'reduce' },
  },
  projects: [{ name: 'desktop', use: { ...devices['Desktop Chrome'], channel: process.env.E2E_CHANNEL || 'msedge' } }],
  webServer: [
    {
      command: `${python} -m uvicorn app.main:app --port ${API_PORT}`,
      cwd: '../backend',
      url: `http://127.0.0.1:${API_PORT}/api/health`,
      env: { DATA_DIR: dataDir, DATABASE_URL: '', LLM_PROVIDER: 'none', LABMATE_LIVE_AI: 'false', CORS_ORIGINS: `http://localhost:${WEB_PORT}` },
      reuseExistingServer: false,
    },
    {
      command: `npm run dev -- --port ${WEB_PORT} --strictPort --bypass-lock`,
      url: `http://localhost:${WEB_PORT}`,
      env: { API_PROXY_TARGET: `http://127.0.0.1:${API_PORT}` },
      reuseExistingServer: false,
    },
  ],
})
