import { expect, test, type Page } from '@playwright/test';

// 全部业务请求由合成 API 接管，验证页面到后端的正确契约。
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

test('R09 修复：表单发送客户端使用的 function_call', async ({ page }) => {
  const writes = await setup(page);
  await page.getByText('function_call', { exact: true }).click();
  await page.getByRole('button', { name: '添加模型', exact: true }).click();
  await expect(page).toHaveURL(/\/models$/);
  expect(writes[0].capabilities).toContain('function_call');
  expect(writes[0].capabilities).not.toContain('function_calling');
});

test('R10 修复：百万报价正确转换为每千并保留真实币种', async ({ page }) => {
  const writes = await setup(page);
  await page.getByText('计价单位', { exact: true }).locator('..').getByRole('combobox').click();
  await page.getByRole('option', { name: 'M tokens', exact: true }).click();
  await page.getByText('输入价格', { exact: true }).locator('..').getByRole('spinbutton').fill('2');
  await page.getByRole('button', { name: '添加模型', exact: true }).click();
  await expect(page).toHaveURL(/\/models$/);
  expect(writes[0]).toMatchObject({ currency: 'USD', input_price: 0.002 });
  expect(writes[0]).not.toHaveProperty('price_unit');
});

for (const oldResult of ['success', 'failure'] as const) {
  test(`R11 修复：旧保存${oldResult}不抢新路由或解锁新保存`, async ({ page }) => {
    const tools = new Map(
      [7, 8].map((id) => [
        id,
        {
          id,
          name: `合成工具${id}`,
          description: '合成描述',
          type: 'http_api',
          status: 'enabled',
          config: {
            url: 'https://example.test/tool',
            method: 'GET',
            headers: { Authorization: '******' },
          },
          function_definition: {
            name: `tool_${id}`,
            description: '合成函数',
            parameters: { type: 'object' },
          },
          call_count_7d: 0,
          success_rate: 0,
          avg_latency: 0,
          created_by: 'synthetic',
        },
      ]),
    );
    const writes: number[] = [];
    const releases = new Map<number, () => void>();
    const finished = new Set<number>();
    await page.addInitScript(() => localStorage.setItem('access_token', 'synthetic-route-save'));
    await page.route('**/api/v1/**', async (route) => {
      const request = route.request();
      const path = new URL(request.url()).pathname.replace('/api/v1', '');
      if (request.method() === 'OPTIONS') {
        await route.fulfill({ status: 204 });
        return;
      }
      let data: unknown;
      const toolId = Number(path.match(/^\/tools\/(7|8)$/)?.[1]);
      if (toolId && request.method() === 'PUT') {
        writes.push(toolId);
        await new Promise<void>((resolve) => releases.set(toolId, resolve));
        if (toolId === 7 && oldResult === 'failure') {
          await route.fulfill({ json: { code: 44001, message: '旧工具保存失败' } });
          finished.add(toolId);
          return;
        }
        const payload = request.postDataJSON() as Record<string, unknown>;
        const tool = tools.get(toolId);
        if (!tool) throw new Error('合成工具不存在');
        Object.assign(tool, payload);
        data = tool;
      } else if (toolId) data = tools.get(toolId);
      else if (path === '/auth/me/permissions')
        data = { permissions: ['tool:read', 'tool:update'] };
      else if (path === '/settings/public') data = { site_name: '路由保存验收' };
      else if (path === '/users/me') data = { id: 1, username: 'synthetic' };
      else if (path === '/alert-events/summary') data = { firing: 0, acknowledged: 0, resolved: 0 };
      else throw new Error(`Unexpected synthetic request ${request.method()} ${path}`);
      await route.fulfill({ json: { code: 200, data } });
      if (request.method() === 'PUT') finished.add(toolId);
    });
    try {
      await page.goto('/tools/7/edit');
      await page.getByLabel('工具名称', { exact: true }).fill('旧工具已合法保存');
      await page.getByRole('button', { name: '保存修改', exact: true }).click();
      await expect.poll(() => writes).toEqual([7]);
      // 模拟同一文档内的 SPA 路由切换，保留正在等待的 PUT 和组件实例。
      await page.evaluate(() => {
        window.history.pushState({}, '', '/tools/8/edit');
        window.dispatchEvent(new PopStateEvent('popstate'));
      });
      await expect(page.getByLabel('工具名称', { exact: true })).toHaveValue('合成工具8');
      await page.getByRole('button', { name: '保存修改', exact: true }).click();
      await expect.poll(() => writes).toEqual([7, 8]);
      releases.get(7)?.();
      await expect.poll(() => finished.has(7)).toBe(true);
      await expect(page).toHaveURL(/\/tools\/8\/edit$/);
      await expect(page.getByRole('button', { name: '保存中...', exact: true })).toBeDisabled();
      await expect(page.locator('form [role="alert"]')).toHaveCount(0);
      releases.get(8)?.();
      await expect(page).toHaveURL(/\/tools\/8$/);
      await expect(page.getByRole('heading', { name: '合成工具8', exact: true })).toBeVisible();
      if (oldResult === 'success') expect(tools.get(7)?.name).toBe('旧工具已合法保存');
      expect(writes).toEqual([7, 8]);
    } finally {
      for (const release of releases.values()) release();
    }
  });
}
