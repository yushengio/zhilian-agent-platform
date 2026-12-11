import { test, expect, type Page } from '@playwright/test';
import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
const source = {
  id: 1,
  name: '演示数据源',
  host: 'db.example',
  port: 3306,
  database: 'report',
  username: 'readonly',
  password: '******',
  status: 'enabled',
};
async function setup(page: Page) {
  const writes: Array<{ method: string; path: string; body: Record<string, unknown> }> = [];
  let rows = [{ ...source }];
  await page.addInitScript(() => localStorage.setItem('access_token', 'synthetic-upgrade'));
  await page.route('**/api/v1/**', async (route) => {
    const request = route.request(),
      path = new URL(request.url()).pathname.replace('/api/v1', '');
    if (request.method() === 'OPTIONS') {
      await route.fulfill({ status: 204 });
      return;
    }
    let data: unknown = {};
    if (path === '/tool-datasources') {
      if (request.method() === 'POST') {
        const body = request.postDataJSON() as Record<string, unknown>;
        writes.push({ method: 'POST', path, body });
        rows.push({ ...source, ...body, id: 2, password: '******' });
        data = rows.at(-1);
      } else data = { items: rows, total: rows.length, page: 1, page_size: 20 };
    } else if (/^\/tool-datasources\/\d+\/test$/.test(path))
      data = { success: true, message: '只读连接测试成功' };
    else if (/^\/tool-datasources\/\d+$/.test(path)) {
      const id = Number(path.split('/').at(-1));
      if (request.method() === 'DELETE') {
        rows = rows.filter((row) => row.id !== id);
        writes.push({ method: 'DELETE', path, body: {} });
      } else {
        const body = request.postDataJSON() as Record<string, unknown>;
        writes.push({ method: 'PUT', path, body });
        rows = rows.map((row) => (row.id === id ? { ...row, ...body, password: '******' } : row));
        data = rows.find((row) => row.id === id);
      }
    } else if (path === '/tools' && request.method() === 'POST') {
      const body = request.postDataJSON() as Record<string, unknown>;
      writes.push({ method: 'POST', path, body });
      data = { id: 9, ...body };
    } else if (path === '/tools/9')
      data = {
        id: 9,
        name: '演示查询',
        type: 'db_query',
        status: 'disabled',
        config: {
          datasource_id: 1,
          sql: 'SELECT id FROM example WHERE name=:name',
          max_rows: 100,
          timeout: 10000,
        },
        function_definition: {
          name: 'demo_query',
          description: '示例',
          parameters: { type: 'object' },
        },
        call_count_7d: 0,
        success_rate: 0,
        avg_latency: 0,
      };
    else if (path === '/auth/me/permissions')
      data = {
        permissions: [
          'tool:read',
          'tool:create',
          'tool:update',
          'tool:test',
          'datasource:read',
          'datasource:create',
          'datasource:update',
          'datasource:delete',
          'datasource:test',
        ],
      };
    else if (path === '/settings/public') data = { site_name: '智链 Agent 平台' };
    else if (path === '/users/me') data = { id: 1, username: 'demo' };
    await route.fulfill({ json: { code: 200, data } });
  });
  return writes;
}
test('db_query 创建与详情标签（API 模拟）', async ({ page }) => {
  const writes = await setup(page);
  const screenshotDirectory = resolve(process.cwd(), '../docs/images');
  await mkdir(screenshotDirectory, { recursive: true });
  await page.goto('/tools/create');
  await page.getByLabel('工具类型', { exact: true }).selectOption('db_query');
  await page.getByLabel('工具名称', { exact: true }).fill('demo_query');
  await page.getByLabel('工具描述', { exact: true }).fill('演示数据库查询');
  await page.getByLabel('数据源', { exact: true }).selectOption('1');
  await page
    .getByLabel('SQL 模板', { exact: true })
    .fill('SELECT id FROM example WHERE name=:name');
  const parameters = {
    type: 'object',
    properties: { name: { type: 'string' } },
    required: ['name'],
    additionalProperties: false,
  };
  await page.getByLabel('参数 JSON Schema', { exact: true }).fill(JSON.stringify(parameters));
  await page.setViewportSize({ width: 1280, height: 1100 });
  await page.locator('main').evaluate((element) => {
    element.scrollTop = 0;
  });
  await page.screenshot({
    path: resolve(screenshotDirectory, '07-db-query-tool.png'),
    fullPage: true,
  });
  await page.getByRole('button', { name: '创建工具', exact: true }).click();
  await expect(page).toHaveURL(/\/tools\/9$/);
  expect(writes[0].body).toMatchObject({
    type: 'db_query',
    config: { datasource_id: 1, max_rows: 100, timeout: 10000 },
    function_definition: { parameters },
  });
  await expect(page.getByText('数据库查询', { exact: true }).first()).toBeVisible();
});
test('数据源创建编辑连接测试删除（API 模拟）', async ({ page }) => {
  const writes = await setup(page);
  await page.goto('/tools/datasources');
  await expect(page.getByText('演示数据源', { exact: true })).toBeVisible();
  const screenshotDirectory = resolve(process.cwd(), '../docs/images');
  await mkdir(screenshotDirectory, { recursive: true });
  await page.screenshot({
    path: resolve(screenshotDirectory, '08-tool-datasources.png'),
    fullPage: true,
  });
  await page.getByRole('button', { name: '创建数据源', exact: true }).click();
  for (const [name, value] of [
    ['名称', '新增演示源'],
    ['主机', 'db.example'],
    ['数据库', 'report'],
    ['用户名', 'readonly'],
    ['密码', 'synthetic-demo-password'],
  ])
    await page.getByLabel(name, { exact: true }).fill(value);
  await page.getByRole('button', { name: '保存数据源', exact: true }).click();
  await expect(page.getByText('新增演示源', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: '编辑 新增演示源', exact: true }).click();
  await expect(page.getByLabel('密码', { exact: true })).toHaveValue('******');
  await page.getByLabel('名称', { exact: true }).fill('改名演示源');
  await page.getByRole('button', { name: '保存数据源', exact: true }).click();
  await expect(page.getByText('改名演示源', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: '测试 改名演示源', exact: true }).click();
  await expect(page.getByText('只读连接测试成功', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: '删除 改名演示源', exact: true }).click();
  await page.getByRole('button', { name: '确认', exact: true }).click();
  await expect(page.getByText('改名演示源', { exact: true })).toHaveCount(0);
  expect(writes.find((w) => w.method === 'PUT')?.body.password).toBe('******');
});
