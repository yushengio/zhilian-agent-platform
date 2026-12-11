import { test, expect } from '@playwright/test';
import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';

test('变量必填、默认布尔值、提交和会话锁定（API 模拟）', async ({ page }) => {
  const writes: Record<string, unknown>[] = [];
  await page.addInitScript(() => localStorage.setItem('access_token', 'synthetic-upgrade'));
  await page.route('**/api/v1/**', async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace('/api/v1', '');
    if (request.method() === 'OPTIONS') {
      await route.fulfill({ status: 204 });
      return;
    }
    if (path.endsWith('/chat')) {
      writes.push(request.postDataJSON() as Record<string, unknown>);
      await route.fulfill({
        contentType: 'text/event-stream',
        body: 'event: conversation\ndata: {"conversation_id":7,"variables":{"customer":"演示客户","enabled":false}}\n\nevent: token\ndata: {"delta":"演示回答"}\n\nevent: done\ndata: {"message_id":8}\n\n',
      });
      return;
    }
    let data: unknown = {};
    if (path === '/agents/1')
      data = {
        id: 1,
        name: '变量演示助手',
        config: {
          variables: [
            { name: 'customer', type: 'string', required: true, description: '客户名称' },
            { name: 'enabled', type: 'boolean', required: true, default_value: 'false' },
          ],
        },
      };
    else if (path === '/auth/me/permissions') data = { permissions: ['agent:read', 'agent:debug'] };
    else if (path === '/settings/public') data = { site_name: '辰光 Agent 平台' };
    else if (path === '/users/me') data = { id: 1, username: 'demo' };
    await route.fulfill({ json: { code: 200, data } });
  });
  await page.goto('/agents/1/test');
  await page.getByPlaceholder('输入消息...').fill('你好');
  await page.getByRole('button', { name: '发送', exact: true }).click();
  await expect(page.getByText('请填写变量 customer')).toBeVisible();
  expect(writes).toHaveLength(0);
  await page.getByLabel('customer *', { exact: true }).fill('演示客户');
  await page.getByRole('button', { name: '发送', exact: true }).click();
  await expect(page.getByText('演示回答', { exact: true })).toBeVisible();
  const screenshotDirectory = resolve(process.cwd(), '../docs/images');
  await mkdir(screenshotDirectory, { recursive: true });
  await page.screenshot({
    path: resolve(screenshotDirectory, '06-prompt-variables.png'),
    fullPage: true,
  });
  expect(writes[0].variables).toEqual({ customer: '演示客户', enabled: false });
  await expect(page.getByLabel('customer *', { exact: true })).toBeDisabled();
  await page.getByRole('button', { name: '新对话', exact: true }).click();
  await expect(page.getByLabel('customer *', { exact: true })).toBeEnabled();
});
