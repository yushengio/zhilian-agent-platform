import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, expect, it, vi } from 'vitest';
import ModelCreate from './Create';

const api = vi.hoisted(() => ({
  getProviders: vi.fn(),
  getModel: vi.fn(),
  createModel: vi.fn(),
  updateModel: vi.fn(),
  reportError: vi.fn(),
}));
vi.mock('@/services/api/model', () => ({ apiModelService: api }));
vi.mock('@/hooks/loadError', () => ({ useLoadError: () => api.reportError }));
vi.mock('@/components/ui/switch', () => ({
  Switch: () => <input type="checkbox" />,
}));
vi.mock('@/components/ui/select', () => ({
  Select: ({
    value,
    onValueChange,
    children,
  }: {
    value: string;
    onValueChange: (value: string) => void;
    children: React.ReactNode;
  }) => (
    <select value={value} onChange={(event) => onValueChange(event.target.value)}>
      {children}
    </select>
  ),
  SelectTrigger: () => null,
  SelectValue: () => null,
  SelectContent: ({ children }: { children: React.ReactNode }) => <>{children}</>,
  SelectItem: ({ value, children }: { value: string; children: React.ReactNode }) => (
    <option value={value}>{children}</option>
  ),
}));

const model = {
  id: 7,
  name: 'priced',
  model_id: 'priced',
  provider_id: 1,
  capabilities: ['function_call'],
  context_length: 4096,
  input_price: 0.002,
  output_price: 0.004,
  currency: 'USD',
  is_default: false,
  description: null,
};
beforeEach(() => {
  vi.clearAllMocks();
  api.getProviders.mockResolvedValue({
    items: [
      { id: 1, name: 'supplier' },
      { id: 2, name: 'new supplier' },
    ],
  });
  api.getModel.mockResolvedValue(model);
  api.createModel.mockResolvedValue({});
  api.updateModel.mockResolvedValue({});
});
function mount(path = '/models/create') {
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/models/create" element={<ModelCreate />} />
        <Route path="/models/:id/edit" element={<ModelCreate />} />
        <Route path="/models" element={<p>model list</p>} />
      </Routes>
    </MemoryRouter>,
  );
}
function select(label: string) {
  return screen.getByText(label, { exact: true }).parentElement!.querySelector('select')!;
}
function price(label: string) {
  return screen.getByText(label, { exact: true }).parentElement!.querySelector('input')!;
}

it('sends real currency and converts a million-token quote to per-thousand prices', async () => {
  mount();
  await screen.findByText('supplier');
  fireEvent.change(screen.getByPlaceholderText('如：GPT-4o'), { target: { value: 'priced' } });
  fireEvent.change(screen.getByPlaceholderText('如：gpt-4o'), { target: { value: 'priced' } });
  fireEvent.change(select('供应商 *'), { target: { value: '1' } });
  fireEvent.change(select('计价单位'), { target: { value: 'M tokens' } });
  fireEvent.change(select('币种'), { target: { value: 'CNY' } });
  fireEvent.change(price('输入价格'), { target: { value: '2' } });
  fireEvent.change(price('输出价格'), { target: { value: '4' } });
  fireEvent.click(screen.getByRole('button', { name: /^添加模型$/ }));
  await waitFor(() =>
    expect(api.createModel).toHaveBeenCalledWith(
      expect.objectContaining({ currency: 'CNY', input_price: 0.002, output_price: 0.004 }),
    ),
  );
  expect(api.createModel.mock.calls[0][0]).not.toHaveProperty('price_unit');
});

it('unit switching preserves the saved rate and sends edited model identity', async () => {
  mount('/models/7/edit');
  await waitFor(() => expect(screen.getByPlaceholderText('如：GPT-4o')).toHaveValue('priced'));
  fireEvent.change(select('计价单位'), { target: { value: 'M tokens' } });
  expect(price('输入价格')).toHaveValue(2);
  expect(price('输出价格')).toHaveValue(4);
  fireEvent.change(screen.getByPlaceholderText('如：gpt-4o'), {
    target: { value: 'renamed-model' },
  });
  fireEvent.change(select('供应商 *'), { target: { value: '2' } });
  fireEvent.click(screen.getByRole('button', { name: '保存修改' }));
  await waitFor(() =>
    expect(api.updateModel).toHaveBeenCalledWith(
      7,
      expect.objectContaining({
        model_id: 'renamed-model',
        provider_id: 2,
        currency: 'USD',
        input_price: 0.002,
        output_price: 0.004,
      }),
    ),
  );
});

it('requires an explicit currency for historical token-unit configurations', async () => {
  api.getModel.mockResolvedValue({
    ...model,
    currency: 'M tokens',
    input_price: 2,
    output_price: 4,
  });
  mount('/models/7/edit');
  await screen.findByText(/历史配置缺少真实币种/);
  fireEvent.click(screen.getByRole('button', { name: '保存修改' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('请选择真实币种');
  expect(api.updateModel).not.toHaveBeenCalled();
});
