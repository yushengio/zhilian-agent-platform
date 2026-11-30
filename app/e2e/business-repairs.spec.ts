import { expect, test, type Page } from '@playwright/test';

const parameters = {
  type: 'object',
  additionalProperties: false,
  properties: {
    payload: {
      type: 'array',
      items: { type: 'object', properties: { kind: { enum: ['a', 'b'], default: 'a' } } },
    },
  },
};
const config = {
  method: 'POST',
  url: 'https://example.test/tool',
  headers: { Authorization: '******' },
  timeout: 17000,
  body_template: { input: '{payload}' },
  max_response_chars: 888,
};
function sampleTool(rate = 100) {
  return {
    id: 7,
    name: '合成工具',
    description: '管理描述',
    type: 'http_api',
    status: 'enabled',
    function_definition: { name: 'synthetic-func', description: '函数描述', parameters },
    config,
    call_count_7d: 2,
    success_rate: rate,
    avg_latency: 10,
    created_by: 'synthetic',
  };
}
async function mockApi(
  page: Page,
  options: { rate?: number; missing?: boolean; builtin?: boolean; readonly?: boolean } = {},
) {
  let tool = sampleTool(options.rate);
  if (options.builtin) tool = { ...tool, type: 'builtin' };
  let provider = {
    id: 1,
    name: '历史供应商',
    type: 'anthropic',
    endpoint: 'legacy:unsupported',
    description: '',
    has_api_key: true,
    status: 'disconnected',
    model_count: 0,
  };
  const writes: Array<{ method: string; path: string; body: Record<string, unknown> }> = [];
  let providerFailure = false;
  await page.addInitScript(() => localStorage.setItem('access_token', 'synthetic-browser-only'));
  await page.route('**/api/v1/**', async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace('/api/v1', '');
    const method = request.method();
    if (method === 'OPTIONS') {
      await route.fulfill({ status: 204 });
      return;
    }
    const payload =
      method === 'POST' || method === 'PUT'
        ? (request.postDataJSON() as Record<string, unknown>)
        : {};
    if (['POST', 'PUT', 'DELETE'].includes(method)) writes.push({ method, path, body: payload });
    if (path === '/tools/7' && options.missing) {
      await route.fulfill({ json: { code: 44002, message: '工具不存在' } });
      return;
    }
    if (path === '/tools/7' && method === 'PUT') tool = { ...tool, ...payload };
    if (path === '/tools' && method === 'POST') tool = { ...tool, ...payload };
    if (path === '/providers/1' && method === 'PUT') {
      if (providerFailure) {
        await route.fulfill({ json: { code: 40004, message: '端点不可访问' } });
        return;
      }
      provider = { ...provider, ...payload };
    }
    const responses: Record<string, unknown> = {
      '/auth/me/permissions': {
        permissions: options.readonly
          ? ['tool:read']
          : [
              'tool:read',
              'tool:create',
              'tool:update',
              'provider:read',
              'provider:create',
              'provider:update',
              'provider:test',
              'provider:delete',
            ],
      },
      '/settings/public': { site_name: '合成验收' },
      '/users/me': { id: 1, username: 'synthetic', email: 'browser@example.test' },
      '/alert-events/summary': { firing: 0, acknowledged: 0, resolved: 0 },
      '/tools': method === 'POST' ? tool : { items: [tool], total: 1, page: 1, page_size: 5 },
      '/tools/7': tool,
      '/providers': { items: [provider], total: 1, page: 1, page_size: 5 },
      '/providers/1': provider,
    };
    if (!(path in responses)) throw new Error('Unexpected API request ' + method + ' ' + path);
    await route.fulfill({ json: { code: 200, data: responses[path] } });
  });
  return {
    writes,
    failProvider: () => {
      providerFailure = true;
    },
  };
}
test('工具编辑回填并只PUT，创建仍POST，复杂配置与启用状态保留', async ({ page }) => {
  const { writes } = await mockApi(page);
  await page.goto('/tools/7/edit');
  await expect(page.getByRole('heading', { name: '编辑工具' })).toBeVisible();
  await expect(page.getByLabel('工具名称', { exact: true })).toHaveValue('合成工具');
  await expect(page.getByLabel('函数名', { exact: true })).toHaveValue('synthetic-func');
  expect(JSON.parse(await page.getByLabel('HTTP 配置 JSON').inputValue())).toEqual(config);
  expect(JSON.parse(await page.getByLabel('参数 JSON Schema').inputValue())).toEqual(parameters);
  await page.getByLabel('工具名称', { exact: true }).fill('更新原工具');
  await page.getByLabel('工具描述', { exact: true }).fill('更新描述');
  await page.getByRole('button', { name: '保存修改' }).click();
  await expect(page).toHaveURL(/\/tools\/7$/);
  await expect(page.getByRole('heading', { name: '更新原工具' })).toBeVisible();
  expect(writes).toHaveLength(1);
  expect(writes[0]).toMatchObject({
    method: 'PUT',
    path: '/tools/7',
    body: { name: '更新原工具', config, function_definition: sampleTool().function_definition },
  });
  expect(writes[0].body).not.toHaveProperty('status');
  await page.goto('/tools/create');
  await page.getByLabel('工具名称', { exact: true }).fill('new_synthetic');
  await page.getByLabel('工具描述', { exact: true }).fill('新建合成描述');
  await page.getByLabel('请求 URL').fill('https://example.test/new');
  await page.getByRole('button', { name: '创建工具', exact: true }).click();
  await expect(page).toHaveURL(/\/tools\/7$/);
  expect(writes.filter((write) => write.method === 'POST' && write.path === '/tools')).toHaveLength(
    1,
  );
});
for (const state of ['missing', 'readonly', 'builtin'] as const) {
  test('工具编辑阻止写入 ' + state, async ({ page }) => {
    const { writes } = await mockApi(page, { [state]: true });
    await page.goto('/tools/7/edit');
    await expect(
      state === 'missing'
        ? page.getByRole('alert')
        : page.getByText(
            state === 'missing'
              ? '工具不存在'
              : state === 'readonly'
                ? '无权限访问'
                : '内置工具由平台维护，不能在此修改配置。',
            { exact: true },
          ),
    ).toBeVisible();
    await expect(page.getByRole('button', { name: '保存修改' })).toHaveCount(0);
    expect(writes).toHaveLength(0);
  });
}
for (const rate of [100, 50, 0]) {
  test('工具列表详情百分比一致 ' + rate, async ({ page }) => {
    await mockApi(page, { rate });
    await page.goto('/tools');
    await expect(page.getByRole('row').filter({ hasText: '合成工具' })).toContainText(
      rate.toFixed(1) + '%',
    );
    await page.goto('/tools/7');
    await expect(page.getByText(rate.toFixed(1) + '%', { exact: true })).toBeVisible();
    await expect(page.getByText((rate * 100).toFixed(1) + '%', { exact: true })).toHaveCount(
      rate === 0 ? 1 : 0,
    );
  });
}
test('供应商支持范围、历史管理、显式迁移和错误提示', async ({ page }) => {
  const { writes, failProvider } = await mockApi(page);
  await page.goto('/models/providers');
  await expect(page.getByText(/历史类型 anthropic 暂不支持调用/)).toBeVisible();
  await page.getByRole('button', { name: '添加供应商' }).click();
  expect(
    await page
      .getByLabel('类型', { exact: true })
      .locator('option')
      .evaluateAll((options) => options.map((option) => option.getAttribute('value'))),
  ).toEqual(['openai', 'deepseek', 'aliyun', 'local', 'custom']);
  await page.getByRole('button', { name: '取消', exact: true }).click();
  await page.getByRole('button', { name: '测试供应商历史供应商' }).click();
  await expect(
    page.getByText('暂不支持该历史供应商类型，请先调整为支持的 OpenAI 兼容类型'),
  ).toBeVisible();
  expect(writes).toHaveLength(0);
  await page.getByRole('button', { name: '编辑供应商历史供应商' }).click();
  await expect(page.getByLabel('API端点', { exact: true })).toBeDisabled();
  await page.getByLabel('供应商名称', { exact: true }).fill('历史重命名');
  await page.getByRole('button', { name: '保存', exact: true }).click();
  await expect(page.getByRole('button', { name: '编辑供应商历史重命名' })).toBeVisible();
  expect(writes[0].body).toEqual({ name: '历史重命名' });
  await page.getByRole('button', { name: '编辑供应商历史重命名' }).click();
  await page.getByLabel('类型', { exact: true }).selectOption('custom');
  await page.getByLabel('API端点', { exact: true }).fill('https://example.test/v1');
  failProvider();
  await page.getByRole('button', { name: '保存', exact: true }).click();
  await expect(page.getByRole('alert').filter({ hasText: '端点不可访问' })).toBeVisible();
  expect(writes[1].body).toEqual({ type: 'custom', endpoint: 'https://example.test/v1' });
});
