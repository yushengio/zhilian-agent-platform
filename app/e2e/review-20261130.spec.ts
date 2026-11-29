import { expect, test, type Page } from '@playwright/test';

// 这是当前提交行为的取证，不代表下列 payload 已符合后端运行契约。
async function setup(page: Page) {
  const writes: Array<Record<string, unknown>> = [];
  await page.addInitScript(() => localStorage.setItem('access_token', 'synthetic-review'));
  await page.route('**/api/v1/**', async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace('/api/v1', '');
    if (request.method() === 'OPTIONS') {
      await route.fulfill({ status: 204 });
      return;
    }
    let data: unknown;
    if (path === '/models' && request.method() === 'POST') {
      const body = request.postDataJSON() as Record<string, unknown>;
      writes.push(body);
      data = { id: 1, ...body };
    } else if (path === '/auth/me/permissions')
      data = { permissions: ['model:read', 'model:create', 'model:update', 'provider:read'] };
    else if (path === '/providers')
      data = {
        items: [
          {
            id: 1,
            name: '合成供应商',
            type: 'local',
            endpoint: 'http://localhost:19999/v1',
            status: 'disconnected',
            model_count: 0,
            has_api_key: false,
          },
        ],
        total: 1,
        page: 1,
        page_size: 100,
      };
    else if (path === '/models') data = { items: [], total: 0, page: 1, page_size: 10 };
    else if (path === '/settings/public') data = { site_name: '续审' };
    else if (path === '/users/me') data = { id: 1, username: 'synthetic' };
    else if (path === '/alert-events/summary') data = { firing: 0, acknowledged: 0, resolved: 0 };
    else throw new Error('Unexpected synthetic request ' + path);
    await route.fulfill({ json: { code: 200, data } });
  });
  await page.goto('/models/create');
  await page.getByText('供应商 *', { exact: true }).locator('..').getByRole('combobox').click();
  await page.getByRole('option', { name: '合成供应商', exact: true }).click();
  await page.getByPlaceholder('如：GPT-4o', { exact: true }).fill('合成模型');
  await page.getByPlaceholder('如：gpt-4o', { exact: true }).fill('synthetic-model');
  return writes;
}

test('R09 取证：表单发送 function_calling，客户端要求 function_call', async ({ page }) => {
  const writes = await setup(page);
  await page.getByText('function_calling', { exact: true }).click();
  await page.getByRole('button', { name: '添加模型', exact: true }).click();
  await expect(page).toHaveURL(/\/models$/);
  expect(writes[0].capabilities).toContain('function_calling');
  expect(writes[0].capabilities).not.toContain('function_call');
});

test('R10 取证：M tokens 被写入 currency，价格未转换为每千 token', async ({ page }) => {
  const writes = await setup(page);
  await page.getByText('计价单位', { exact: true }).locator('..').getByRole('combobox').click();
  await page.getByRole('option', { name: 'M tokens', exact: true }).click();
  await page
    .getByText('输入价格 ($)', { exact: true })
    .locator('..')
    .getByRole('spinbutton')
    .fill('2');
  await page.getByRole('button', { name: '添加模型', exact: true }).click();
  await expect(page).toHaveURL(/\/models$/);
  expect(writes[0]).toMatchObject({ currency: 'M tokens', input_price: 2 });
});
