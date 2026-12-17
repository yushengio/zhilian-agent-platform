import { expect, test, type Page } from '@playwright/test';

const now = '2026-11-29T10:00:00Z';
const agent = {
  id: 1,
  name: '只读助手',
  type: 'conversation',
  status: 'inactive',
  version: 'v1',
  config: {},
  call_count_7d: 0,
  success_rate: 0,
};
const knowledge = {
  id: 1,
  name: '只读知识库',
  description: '',
  document_count: 1,
  segment_count: 1,
  embedding_model: 'mock',
  embedding_dim: 4,
  chunk_method: 'fixed',
  chunk_size: 100,
  chunk_overlap: 10,
  retrieval_strategy: 'vector',
  top_k: 5,
  similarity_threshold: 0.5,
  status: 'active',
  created_at: now,
  updated_at: now,
};
const document = {
  id: 1,
  file_name: '测试文档.txt',
  status: 'failed',
  segment_count: 1,
  progress: 0,
  file_size: '10 B',
  uploaded_at: now,
  file_type: 'txt',
};
const version = {
  id: 1,
  version: 'v1',
  is_current: false,
  config: {},
  content: 'test',
  variables: [],
  created_at: now,
};
function paged(items: unknown[]) {
  return { items, total: items.length, page: 1, page_size: 20 };
}
async function mockApi(page: Page, permissions: string[]) {
  await page.addInitScript(() => localStorage.setItem('access_token', 'mock-review-only'));
  await page.route('**/api/v1/**', async (route) => {
    const path = new URL(route.request().url()).pathname.replace('/api/v1', '');
    if (route.request().method() === 'OPTIONS') {
      await route.fulfill({ status: 204 });
      return;
    }
    if (route.request().method() === 'DELETE' && path === '/models/1') {
      await route.fulfill({
        status: 409,
        json: { code: 409, message: '资源正被以下 Agent 引用，请先解除关联：只读助手' },
      });
      return;
    }
    const responses: Record<string, unknown> = {
      '/auth/me/permissions': { permissions },
      '/settings/public': { site_name: '智链 Agent' },
      '/users/me': { id: 1, username: 'readonly', email: 'mock@example.test' },
      '/agents/1': agent,
      '/agents/1/versions': [version],
      '/agents': paged([agent]),
      '/knowledge-bases/1': knowledge,
      '/knowledge-bases/1/documents': paged([document]),
      '/knowledge-bases/1/segments': paged([
        { id: 1, content: '只读分段', word_count: 4, token_count: 4, position: 0, hit_count: 0 },
      ]),
      '/tools/1': {
        id: 1,
        name: '只读工具',
        call_count_7d: 0,
        success_rate: 0,
        avg_latency: 0,
        type: 'http',
        status: 'enabled',
        function_definition: {
          name: 'mock',
          parameters: { type: 'object', properties: {}, required: [] },
        },
        config: { method: 'GET', url: 'https://mock.example.test' },
      },
      '/prompts/1/versions': [version],
      '/users/search': paged([
        { id: 1, username: 'readonly', email: 'a@test.test', is_active: true },
      ]),
      '/roles/search': paged([{ id: 1, code: 'readonly', name: '只读角色', permissions: [] }]),
      '/permissions/search': paged([{ id: 1, code: 'agent:read', name: '查看', description: '' }]),
      '/roles': [{ id: 1, code: 'readonly', name: '只读角色', permissions: [] }],
      '/permissions': [{ id: 1, code: 'agent:read', name: '查看', description: '' }],
      '/api-keys': paged([
        {
          id: 1,
          name: '只读Key',
          status: 'active',
          key_prefix: 'cg',
          agent_ids: [1],
          usage_count: 0,
          rate_limit_per_minute: 60,
          expires_at: null,
        },
      ]),
      '/models': paged([
        {
          id: 1,
          name: '被引用模型',
          model_id: 'mock',
          provider_name: 'mock',
          status: 'available',
          capabilities: [],
          context_length: 1000,
          input_price: 0,
          output_price: 0,
          currency: 'CNY',
        },
      ]),
    };
    await route.fulfill({ json: { code: 200, data: responses[path] ?? [] } });
  });
}

test('只读用户详情及系统列表隐藏写操作，创建路由拦截', async ({ page }) => {
  await mockApi(page, [
    'agent:read',
    'knowledge:read',
    'tool:read',
    'prompt:read',
    'user:read',
    'role:read',
    'permission:read',
    'apikey:read',
  ]);
  const pages = [
    ['/agents/1', '只读助手'],
    ['/knowledge/1', '只读知识库'],
    ['/knowledge/1/documents', '测试文档.txt'],
    ['/knowledge/1/segments', '只读分段'],
    ['/tools/1', '只读工具'],
    ['/prompts/1/versions', 'Prompt版本管理'],
    ['/system/users', '用户管理'],
    ['/system/roles', '角色管理'],
    ['/system/permissions', '权限管理'],
    ['/system/api-keys', '只读Key'],
  ];
  for (const [path, content] of pages) {
    await page.goto(path);
    await expect(page.getByText(content, { exact: true }).last()).toBeVisible();
    await expect(
      page.getByRole('button', {
        name: /^(编辑|启动|停止|发布|删除|上传.*|重试|回滚|保存.*|新建.*|创建.*|启用|停用|重置密码|分配.*)$/,
      }),
    ).toHaveCount(0);
  }
  await page.goto('/agents/create');
  await expect(page.getByText('无权限访问', { exact: true })).toBeVisible();
});

test('被引用模型删除失败后确认框显示引用名称', async ({ page }) => {
  await mockApi(page, ['model:read', 'model:delete']);
  await page.goto('/models');
  const row = page.getByRole('row').filter({ hasText: '被引用模型' });
  await row.getByRole('button', { name: '删除模型被引用模型', exact: true }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '删除', exact: true }).click();
  await expect(page.getByRole('alertdialog')).toContainText(
    '资源正被以下 Agent 引用，请先解除关联：只读助手',
  );
});

test('账户设置菜单指向个人中心，旧路由404', async ({ page }) => {
  await mockApi(page, []);
  await page.goto('/profile');
  await expect(page.getByText('个人资料', { exact: true })).toBeVisible();
  await page.getByText('admin@example.com', { exact: true }).click();
  await page.getByRole('menuitem', { name: '账户设置' }).click();
  await expect(page).toHaveURL(/\/profile$/);
  await page.goto('/settings');
  await expect(page.getByRole('heading', { name: '404' })).toBeVisible();
});

test('工具测试输入非法JSON时提示并且不发请求', async ({ page }) => {
  await mockApi(page, ['tool:read', 'tool:test']);
  const calls: string[] = [];
  page.on('request', (request) => {
    if (request.url().includes('/tools/1/test')) calls.push(request.url());
  });
  await page.goto('/tools/1');
  await page.getByRole('tab', { name: '测试' }).click();
  await page.getByRole('textbox').fill('{');
  await page.getByRole('button', { name: '执行测试' }).click();
  await expect(page.getByText('输入必须是有效的 JSON', { exact: true })).toBeVisible();
  expect(calls).toHaveLength(0);
});
