import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  timeout: 120_000,
  retries: process.env.CI ? 1 : 0,
  reporter: 'list',
  use: {
    baseURL: 'http://localhost:5173',
    trace: 'retain-on-failure',
    ...devices['Desktop Chrome'],
  },
  webServer: [
    {
      command: 'python -m uvicorn src.main:app --host 127.0.0.1 --port 8080',
      cwd: '..',
      url: 'http://127.0.0.1:8080/health',
      env: {
        ...process.env,
        DB_NAME: 'chenguang_test',
        REDIS_DB: '15',
        LLM_FAKE_MODE: 'true',
        APP_ENV: 'test',
        APP_DEBUG: 'false',
        ADMIN_PASSWORD: process.env.E2E_ADMIN_PASSWORD || '',
        DEEPSEEK_API_KEY: '',
        EMBEDDING_API_KEY: '',
        JWT_SECRET_KEY:
          process.env.E2E_JWT_SECRET || 'test-e2e-secret-key-0123456789abcdef0123456789abcdef',
        VITE_API_BASE: process.env.E2E_API_BASE || 'http://127.0.0.1:8080/api/v1',
      },
      reuseExistingServer: !process.env.CI,
      timeout: 90_000,
    },
    {
      command: 'npm run dev -- --host 127.0.0.1',
      url: 'http://localhost:5173',
      env: {
        ...process.env,
        VITE_API_BASE: process.env.E2E_API_BASE || 'http://127.0.0.1:8080/api/v1',
      },
      reuseExistingServer: !process.env.CI,
      timeout: 30_000,
    },
  ],
});
