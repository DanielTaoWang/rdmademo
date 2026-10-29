import { defineConfig } from '@playwright/test'
import { fileURLToPath } from 'node:url'

const backend = fileURLToPath(new URL('../backend', import.meta.url))
const e2eConfig = fileURLToPath(new URL('./e2e/config.e2e.yaml', import.meta.url))

export default defineConfig({
  testDir: 'e2e',
  timeout: 30_000,
  use: { baseURL: 'http://127.0.0.1:5174' },
  webServer: [
    {
      command: 'uv run python mock_endpoint.py --port 28001 --ttft 0.2 --reasoning --hang-marker HANG-FOREVER',
      cwd: backend,
      port: 28001,
    },
    {
      command: 'uv run python mock_endpoint.py --port 28002 --ttft 2.5 --reasoning',
      cwd: backend,
      port: 28002,
    },
    {
      command: 'uv run uvicorn demo.main:app --port 28000',
      cwd: backend,
      port: 28000,
      env: { DEMO_CONFIG: e2eConfig },
    },
    {
      command: 'npx vite --host 127.0.0.1 --port 5174 --strictPort',
      port: 5174,
      env: { BACKEND_URL: 'http://127.0.0.1:28000' },
    },
  ],
})
