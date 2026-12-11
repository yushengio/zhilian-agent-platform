import { expect, test } from '@playwright/test';
import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';

const api = process.env.E2E_API_BASE || 'http://127.0.0.1:8080/api/v1';
const captchaCode = 'E2E7';

test.use({ viewport: { width: 1440, height: 1050 } });

test('管理员创建知识库和 Agent 并完成流式对话', async ({ page }) => {
  const username = process.env.E2E_ADMIN_USERNAME || 'admin';
  const password = process.env.E2E_ADMIN_PASSWORD;
  if (!password) throw new Error('请设置 E2E_ADMIN_PASSWORD');

  await page.route('**/api/v1/captcha', async (route) => {
    await route.fulfill({
      json: { code: 200, message: 'success', data: { key: 'e2e-known', image: '' } },
    });
  });
  await page.goto('/login');
  await page.locator('#username').fill(username);
  await page.locator('#password').fill(password);
  await page.locator('#captcha').fill(captchaCode);
  await page.getByRole('button', { name: '登录' }).click();
  await expect(page).toHaveURL(/\/$/);
  await page.waitForTimeout(2_000);
  const screenshotDirectory = resolve(process.cwd(), '../docs/images');
  await mkdir(screenshotDirectory, { recursive: true });
  await page.screenshot({ path: resolve(screenshotDirectory, '01-workbench.png'), fullPage: true });

  const apiHelpers = await page.evaluate(
    async ({ apiBase }) => {
      const token = localStorage.getItem('access_token');
      if (!token) throw new Error('登录没有保存 access token');
      const response = await fetch(`${apiBase}/models?page=1&page_size=100`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      const body = await response.json();
      const models = body.data.items as Array<{ id: number; name: string; is_default: boolean }>;
      const model = models.find((item) => item.is_default) ?? models[0];
      if (!model) throw new Error('没有可用模型；先运行 scripts.seed_e2e.py');
      return { modelName: model.name };
    },
    { apiBase: api },
  );

  const knowledgeName = `E2E 知识库 ${Date.now()}`;
  await page.goto('/knowledge/create');
  await page.getByPlaceholder('产品知识库').fill(knowledgeName);
  await page.getByRole('button', { name: '创建', exact: true }).click();
  await expect(page).toHaveURL(/\/knowledge\/\d+$/);
  const knowledgeBaseId = Number(new URL(page.url()).pathname.split('/').at(-1));
  await page.locator('#doc-upload').setInputFiles({
    name: 'e2e.txt',
    mimeType: 'text/plain',
    buffer: Buffer.from('辰光 Agent 平台支持知识库检索和流式对话。'),
  });
  await expect(page.getByText('e2e.txt')).toBeVisible({ timeout: 10_000 });
  let documentReady = false;
  for (let attempt = 0; attempt < 60 && !documentReady; attempt += 1) {
    const documents = await page.evaluate(
      async ({ apiBase, knowledgeBaseId }) => {
        const token = localStorage.getItem('access_token');
        const response = await fetch(
          `${apiBase}/knowledge-bases/${knowledgeBaseId}/documents?page=1&page_size=100`,
          { headers: { Authorization: `Bearer ${token}` } },
        );
        const body = await response.json();
        return body.data as {
          items: Array<{ file_name: string; status: string; error_message?: string }>;
        };
      },
      { apiBase: api, knowledgeBaseId },
    );
    const doc = documents.items.find((item: { file_name: string }) => item.file_name === 'e2e.txt');
    if (doc?.status === 'failed') throw new Error(doc.error_message || '文档处理失败');
    documentReady = doc?.status === 'completed';
    if (!documentReady) await page.waitForTimeout(1_000);
  }
  expect(documentReady).toBe(true);

  const agentName = `E2E Agent ${Date.now()}`;
  await page.goto('/agents/create');
  await page.getByPlaceholder('例如：智能客服助手').fill(agentName);
  await page.getByText('关联模型').locator('..').getByRole('combobox').click();
  await page.getByRole('option', { name: apiHelpers.modelName }).click();
  await page.getByRole('switch').first().click();
  await page.locator('select[multiple]').first().selectOption(String(knowledgeBaseId));
  await page.getByRole('button', { name: '创建 Agent' }).click();
  await expect(page).toHaveURL('/agents');
  await page.getByText(agentName).click();
  await expect(page).toHaveURL(/\/agents\/\d+$/);
  const agentId = Number(new URL(page.url()).pathname.split('/').at(-1));
  await page.getByRole('button', { name: '测试对话' }).click();
  await expect(page).toHaveURL(`/agents/${agentId}/test`);
  const resources = { agentId, knowledgeBaseId, agentName };

  const answer = '这是辰光 Agent 平台的本地测试回答。';
  await page.evaluate(() => {
    Object.defineProperty(window, '__assistantTextSamples', {
      value: [] as string[],
      configurable: true,
    });
    const observer = new MutationObserver(() => {
      const messages = document.querySelectorAll('.prose');
      const current = messages.item(messages.length - 1)?.textContent || '';
      if (current) {
        const samples = (window as Window & { __assistantTextSamples: string[] })
          .__assistantTextSamples;
        samples.push(current);
      }
    });
    observer.observe(document.body, { subtree: true, childList: true, characterData: true });
  });
  await page.getByPlaceholder('输入消息...').fill('知识库里提到了什么？');
  await page.getByRole('button', { name: '发送' }).click();
  await expect(page.getByText(answer)).toBeVisible({ timeout: 30_000 });
  const streamedSamples = await page.evaluate(
    () => (window as Window & { __assistantTextSamples: string[] }).__assistantTextSamples,
  );
  expect(streamedSamples.some((sample) => sample.length > 0 && sample.length < answer.length)).toBe(
    true,
  );
  await page.screenshot({
    path: resolve(screenshotDirectory, '02-agent-chat.png'),
    fullPage: true,
  });
  await page.goto(`/knowledge/${resources.knowledgeBaseId}/test`);
  await expect(page.getByText(knowledgeName, { exact: true })).toBeVisible();
  await page.getByPlaceholder('输入查询内容...').fill('辰光 Agent 平台支持知识库检索和流式对话。');
  await page.getByRole('button', { name: '开始检索', exact: true }).click();
  await expect(page.getByRole('heading', { name: '检索结果', exact: true })).toBeVisible();
  await expect(
    page.getByText('辰光 Agent 平台支持知识库检索和流式对话。', { exact: true }),
  ).toBeVisible();
  await page.screenshot({
    path: resolve(screenshotDirectory, '03-knowledge-retrieval.png'),
    fullPage: true,
  });
  await page.goto('/conversations');
  await expect(page.getByText(resources.agentName).first()).toBeVisible({ timeout: 20_000 });
  const conversationId = await page.evaluate(
    async ({ apiBase, agentId }) => {
      const token = localStorage.getItem('access_token');
      const response = await fetch(
        `${apiBase}/conversations?page=1&page_size=100&agent_id=${agentId}`,
        { headers: { Authorization: `Bearer ${token}` } },
      );
      const body = await response.json();
      return body.data.items[0].id as number;
    },
    { apiBase: api, agentId: resources.agentId },
  );
  await page.goto(`/conversations/${conversationId}`);
  await expect(page.getByText(answer, { exact: true })).toBeVisible();
  await page.screenshot({
    path: resolve(screenshotDirectory, '04-conversation-detail.png'),
    fullPage: true,
  });
  await page.goto('/analytics/costs');
  await expect(page.getByRole('heading', { name: '费用统计' })).toBeVisible();
  await expect(page.getByText('总费用', { exact: true })).toBeVisible();
  await expect(page.locator('canvas').first()).toBeVisible();
  // 等待 ECharts 入场动画完成，避免把未绘制完的饼图交付为截图。
  await page.waitForTimeout(1500);
  await page.screenshot({
    path: resolve(screenshotDirectory, '05-cost-statistics.png'),
    fullPage: true,
  });
});
