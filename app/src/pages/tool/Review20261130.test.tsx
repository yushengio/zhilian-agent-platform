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
  let reject!: (reason: Error) => void;
  const promise = new Promise<T>((done, fail) => {
    resolve = done;
    reject = fail;
  });
  return { promise, resolve, reject };
}
function Harness() {
  const navigate = useNavigate();
  const location = useLocation();
  return (
    <>
      <button onClick={() => navigate('/tools/8/edit')}>切换工具8</button>
      <button onClick={() => navigate('/tools/7/edit')}>切换工具7</button>
      <button onClick={() => navigate('/elsewhere')}>离开编辑页</button>
      <output aria-label="当前路径">{location.pathname}</output>
      <Routes>
        <Route path="/tools/:id/edit" element={<ToolCreate />} />
        <Route path="/tools/:id" element={<div>详情</div>} />
        <Route path="/elsewhere" element={<div>其他页面</div>} />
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
  vi.resetAllMocks();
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

it('R11：旧路由保存完成不应把新编辑页导航回旧工具详情', async () => {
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

it('旧保存失败不能把错误显示到新工具，且新工具可以立即保存', async () => {
  const first = deferred<ReturnType<typeof sample>>();
  mocks.updateTool.mockReturnValueOnce(first.promise).mockResolvedValueOnce(sample(8));
  open();
  await screen.findByDisplayValue('工具7');
  fireEvent.click(screen.getByRole('button', { name: '保存修改' }));
  fireEvent.click(screen.getByText('切换工具8'));
  await screen.findByDisplayValue('工具8');
  expect(screen.getByRole('button', { name: '保存修改' })).toBeEnabled();
  await act(async () => first.reject(new Error('旧工具保存失败')));
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '保存修改' }));
  await screen.findByText('详情');
  expect(mocks.updateTool.mock.calls.map((call) => call[0])).toEqual([7, 8]);
  expect(screen.getByLabelText('当前路径')).toHaveTextContent('/tools/8');
});

it.each(['success', 'failure'] as const)(
  '旧保存%s的finally不能解锁新工具的待保存请求',
  async (result) => {
    const first = deferred<ReturnType<typeof sample>>();
    const second = deferred<ReturnType<typeof sample>>();
    mocks.updateTool.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise);
    open();
    await screen.findByDisplayValue('工具7');
    fireEvent.click(screen.getByRole('button', { name: '保存修改' }));
    fireEvent.click(screen.getByText('切换工具8'));
    await screen.findByDisplayValue('工具8');
    fireEvent.click(screen.getByRole('button', { name: '保存修改' }));
    expect(mocks.updateTool).toHaveBeenCalledTimes(2);
    await act(async () => {
      if (result === 'success') first.resolve(sample(7));
      else first.reject(new Error('过期错误'));
    });
    expect(screen.getByLabelText('当前路径')).toHaveTextContent('/tools/8/edit');
    expect(screen.getByRole('button', { name: '保存中...' })).toBeDisabled();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    const form = screen.getByRole('button', { name: '保存中...' }).closest('form');
    if (!form) throw new Error('表单不存在');
    fireEvent.submit(form);
    expect(mocks.updateTool).toHaveBeenCalledTimes(2);
    await act(async () => second.resolve(sample(8)));
    expect(screen.getByLabelText('当前路径')).toHaveTextContent('/tools/8');
  },
);

it('同ID保存失败保留输入且可重试，成功后正常导航', async () => {
  mocks.updateTool.mockRejectedValueOnce(new Error('请重试')).mockResolvedValueOnce(sample(7));
  open();
  await screen.findByDisplayValue('工具7');
  fireEvent.change(screen.getByLabelText('工具名称'), { target: { value: '修改后名称' } });
  fireEvent.click(screen.getByRole('button', { name: '保存修改' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('请重试');
  expect(screen.getByDisplayValue('修改后名称')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '保存修改' }));
  await screen.findByText('详情');
  expect(mocks.updateTool).toHaveBeenCalledTimes(2);
  expect(mocks.updateTool.mock.calls[1]).toEqual([
    7,
    expect.objectContaining({ name: '修改后名称' }),
  ]);
});

it('返回相同ID的新一代编辑页不会接受离开前保存回调', async () => {
  const saving = deferred<ReturnType<typeof sample>>();
  mocks.updateTool.mockReturnValueOnce(saving.promise);
  open();
  await screen.findByDisplayValue('工具7');
  fireEvent.click(screen.getByRole('button', { name: '保存修改' }));
  fireEvent.click(screen.getByText('切换工具8'));
  await screen.findByDisplayValue('工具8');
  fireEvent.click(screen.getByText('切换工具7'));
  await screen.findByDisplayValue('工具7');
  await act(async () => saving.resolve(sample(7)));
  expect(screen.getByLabelText('当前路径')).toHaveTextContent('/tools/7/edit');
  expect(screen.getByRole('button', { name: '保存修改' })).toBeEnabled();
});

it.each(['success', 'failure'] as const)('卸载后保存%s不导航、不影响新页面', async (result) => {
  const saving = deferred<ReturnType<typeof sample>>();
  mocks.updateTool.mockReturnValueOnce(saving.promise);
  open();
  await screen.findByDisplayValue('工具7');
  fireEvent.click(screen.getByRole('button', { name: '保存修改' }));
  fireEvent.click(screen.getByText('离开编辑页'));
  await screen.findByText('其他页面');
  await act(async () => {
    if (result === 'success') saving.resolve(sample(7));
    else saving.reject(new Error('卸载后失败'));
  });
  expect(screen.getByLabelText('当前路径')).toHaveTextContent('/elsewhere');
  expect(screen.getByText('其他页面')).toBeInTheDocument();
});
