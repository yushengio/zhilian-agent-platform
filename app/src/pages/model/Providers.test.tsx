import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, expect, it, vi } from 'vitest';
import Providers from './Providers';
const api = vi.hoisted(() => ({
  getProviders: vi.fn(),
  createProvider: vi.fn(),
  updateProvider: vi.fn(),
  testProviderConnection: vi.fn(),
}));
vi.mock('@/services/api/model', () => ({ apiModelService: api }));
vi.mock('@/hooks/usePermission', () => ({ usePermission: () => true }));
const legacy = {
  id: 1,
  name: 'legacy',
  type: 'anthropic',
  endpoint: 'old:not-a-url',
  description: '',
  has_api_key: true,
  status: 'disconnected',
  model_count: 0,
};
beforeEach(() => {
  vi.clearAllMocks();
  api.getProviders.mockResolvedValue({ items: [legacy], total: 1 });
  api.createProvider.mockResolvedValue({});
  api.updateProvider.mockResolvedValue({});
});
it('offers only the five implemented compatible types for new providers', async () => {
  render(
    <MemoryRouter>
      <Providers />
    </MemoryRouter>,
  );
  fireEvent.click(await screen.findByRole('button', { name: '添加供应商' }));
  expect(screen.getAllByRole('option').map((item) => item.getAttribute('value'))).toEqual([
    'openai',
    'deepseek',
    'aliyun',
    'local',
    'custom',
  ]);
  expect(screen.getByText(/local.*custom.*OpenAI 兼容/)).toBeInTheDocument();
});
it('preserves historical type while saving metadata and requires explicit migration for connection changes', async () => {
  render(
    <MemoryRouter>
      <Providers />
    </MemoryRouter>,
  );
  fireEvent.click(await screen.findByRole('button', { name: '编辑供应商legacy' }));
  expect(screen.getByText(/历史类型.*anthropic.*暂不支持/)).toBeInTheDocument();
  expect(screen.getByLabelText('API端点')).toBeDisabled();
  fireEvent.change(screen.getByLabelText('供应商名称'), { target: { value: 'renamed' } });
  fireEvent.click(screen.getByRole('button', { name: '保存' }));
  await waitFor(() => expect(api.updateProvider).toHaveBeenCalledWith(1, { name: 'renamed' }));
  expect(api.createProvider).not.toHaveBeenCalled();
});
it('sends explicit supported type and new connection on migration and displays failures', async () => {
  api.updateProvider.mockRejectedValue(new Error('端点不可访问'));
  render(
    <MemoryRouter>
      <Providers />
    </MemoryRouter>,
  );
  fireEvent.click(await screen.findByRole('button', { name: '编辑供应商legacy' }));
  fireEvent.change(screen.getByLabelText('类型'), { target: { value: 'custom' } });
  fireEvent.change(screen.getByLabelText('API端点'), {
    target: { value: 'https://example.test/v1' },
  });
  fireEvent.click(screen.getByRole('button', { name: '保存' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('端点不可访问');
  expect(api.updateProvider).toHaveBeenCalledWith(1, {
    type: 'custom',
    endpoint: 'https://example.test/v1',
  });
});
