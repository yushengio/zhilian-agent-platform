import { defineConfig, devices } from '@playwright/test';

// 全部API由测试拦截，不启动后端、不接触开发库或真实模型。
export default defineConfig({
  testDir: './e2e',
  testMatch: ['review-10.spec.ts', 'business-repairs.spec.ts', 'review-20261130.spec.ts'],
  workers: 1,
  timeout: 30000,
  reporter: 'list',
  use: { baseURL: 'http://localhost:5173', ...devices['Desktop Chrome'] },
});
