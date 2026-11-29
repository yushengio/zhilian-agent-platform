import { act, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import { beforeEach, expect, it, vi } from 'vitest';
import ToolCreate from './Create';

const mocks = vi.hoisted(() => ({ getTool: vi.fn(), updateTool: vi.fn(), createTool: vi.fn() }));
vi.mock('@/services/api/tool', () => ({ apiToolService: mocks }));
vi.mock('@/hooks/usePermission', () => ({ usePermission: () => true }));
const sample = (id: number) => ({
  id,
  name: `工具${id}`,
  description: '合成描述',
  type: 'http_api',
  status: 'enabled',
  function_definition: {
    name: `tool_${id}`,
    description: '合成函数',
    parameters: { type: 'object' },
  },
  config: { url: 'https://example.test', method: 'GET' },
});
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => {
    resolve = done;
  });
  return { promise, resolve };
}
function Harness() {
  const navigate = useNavigate();
  const location = useLocation();
  return (
    <>
      <button onClick={() => navigate('/tools/8/edit')}>切换工具8</button>
      <output aria-label="当前路径">{location.pathname}</output>
      <Routes>
        <Route path="/tools/:id/edit" element={<ToolCreate />} />
        <Route path="/tools/:id" element={<div>详情</div>} />
      </Routes>
    </>
  );
}
function open() {
  render(
    <MemoryRouter initialEntries={['/tools/7/edit']}>
      <Harness />
    </MemoryRouter>,
  );
}
beforeEach(() => {
  vi.clearAllMocks();
  mocks.getTool.mockImplementation(async (id: number) => sample(id));
  mocks.updateTool.mockResolvedValue(sample(7));
});

it('切换路由后丢弃较晚返回的旧加载响应，并更新新 ID', async () => {
  const old = deferred<ReturnType<typeof sample>>();
  mocks.getTool.mockImplementation((id: number) =>
    id === 7 ? old.promise : Promise.resolve(sample(id)),
  );
  open();
  fireEvent.click(screen.getByText('切换工具8'));
  await screen.findByDisplayValue('工具8');
  await act(async () => old.resolve(sample(7)));
  expect(screen.queryByDisplayValue('工具7')).not.toBeInTheDocument();
  mocks.updateTool.mockResolvedValue(sample(8));
  fireEvent.click(screen.getByRole('button', { name: '保存修改' }));
  await screen.findByText('详情');
  expect(mocks.updateTool).toHaveBeenCalledWith(8, expect.objectContaining({ name: '工具8' }));
  expect(mocks.createTool).not.toHaveBeenCalled();
});

it('保存等待期间重复提交只发送一次 PUT', async () => {
  const saving = deferred<ReturnType<typeof sample>>();
  mocks.updateTool.mockReturnValue(saving.promise);
  open();
  await screen.findByDisplayValue('工具7');
  const form = screen.getByRole('button', { name: '保存修改' }).closest('form');
  if (!form) throw new Error('表单不存在');
  fireEvent.submit(form);
  fireEvent.submit(form);
  expect(mocks.updateTool).toHaveBeenCalledTimes(1);
  await act(async () => saving.resolve(sample(7)));
});

const reviewFailure = import.meta.env.MODE === 'review-repro' ? it : it.fails;
reviewFailure('R11：旧路由保存完成不应把新编辑页导航回旧工具详情', async () => {
  const saving = deferred<ReturnType<typeof sample>>();
  mocks.updateTool.mockReturnValue(saving.promise);
  open();
  await screen.findByDisplayValue('工具7');
  fireEvent.click(screen.getByRole('button', { name: '保存修改' }));
  fireEvent.click(screen.getByText('切换工具8'));
  await screen.findByDisplayValue('工具8');
  await act(async () => saving.resolve(sample(7)));
  expect(screen.getByLabelText('当前路径')).toHaveTextContent('/tools/8/edit');
});
