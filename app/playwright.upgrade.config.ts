import { defineConfig, devices } from '@playwright/test';

// 页面交互全部使用合成 API，与后端测试分开验收。
export default defineConfig({
  testDir: './e2e',
  testMatch: ['prompt-variables.spec.ts', 'tool-upgrade.spec.ts'],
  workers: 1,
  timeout: 30000,
  reporter: 'list',
  use: { baseURL: 'http://localhost:5173', ...devices['Desktop Chrome'] },
});
