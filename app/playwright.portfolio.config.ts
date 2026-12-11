import { defineConfig, devices } from '@playwright/test';

// 复用主流程用例，仅连接独立 Docker 假模型演示，不启动或复用开发后端。
export default defineConfig({
  testDir: './e2e',
  testMatch: 'main-flow.spec.ts',
  workers: 1,
  timeout: 120000,
  reporter: 'list',
  use: {
    baseURL: 'http://localhost:8089',
    ...devices['Desktop Chrome'],
    trace: 'retain-on-failure',
  },
});
