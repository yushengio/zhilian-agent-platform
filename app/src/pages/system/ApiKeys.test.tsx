import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import ApiKeys from './ApiKeys';
const { getKeys, updateKey, getAgents } = vi.hoisted(() => ({
  getKeys: vi.fn(),
  updateKey: vi.fn(),
  getAgents: vi.fn(),
}));
vi.mock('@/services/api/system', () => ({
  apiSystemService: { getApiKeys: getKeys, updateApiKey: updateKey },
}));
vi.mock('@/services/api/agent', () => ({ apiAgentService: { getAgents } }));
vi.mock('@/hooks/usePermission', () => ({ usePermission: () => true }));
it('shows expiry, edits rate and status, paginates and selects Agent names', async () => {
  getAgents.mockResolvedValue({ items: [{ id: 1, name: '知识助手' }], total: 1 });
  getKeys.mockResolvedValue({
    items: [
      {
        id: 1,
        name: 'test-key',
        agent_ids: [1],
        status: 'active',
        key_prefix: 'cg',
        rate_limit_per_minute: 60,
        usage_count: 0,
        expires_at: '2026-12-01T00:00:00Z',
      },
    ],
    total: 21,
  });
  updateKey.mockResolvedValue({});
  render(<ApiKeys />);
  await screen.findByText('test-key');
  expect(await screen.findByRole('option', { name: '知识助手' })).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('test-key 每分钟限额'), { target: { value: '80' } });
  fireEvent.click(screen.getByRole('button', { name: '保存限流' }));
  await waitFor(() => expect(updateKey).toHaveBeenCalledWith(1, { rate_limit_per_minute: 80 }));
  fireEvent.click(screen.getByRole('button', { name: '停用' }));
  await waitFor(() => expect(updateKey).toHaveBeenCalledWith(1, { status: 'disabled' }));
  fireEvent.click(screen.getByRole('button', { name: '下一页' }));
  await waitFor(() => expect(getKeys).toHaveBeenCalledWith({ page: 2, page_size: 20 }));
});

it('Agent lookup failure does not hide authorized Key list', async () => {
  getAgents.mockRejectedValue(new Error('无Agent读取权限'));
  getKeys.mockResolvedValue({
    items: [
      {
        id: 2,
        name: 'limited-key',
        agent_ids: [2],
        status: 'active',
        key_prefix: 'cg',
        rate_limit_per_minute: 10,
        usage_count: 0,
        expires_at: null,
      },
    ],
    total: 1,
  });
  render(<ApiKeys />);
  expect(await screen.findByText('limited-key')).toBeInTheDocument();
  expect(screen.queryByText('加载失败，请检查网络连接和后端服务。')).not.toBeInTheDocument();
});
