import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, expect, it, vi } from 'vitest';
import ToolCreate from './Create';

const mocks = vi.hoisted(() => ({
  getTool: vi.fn(),
  createTool: vi.fn(),
  updateTool: vi.fn(),
  allowed: true,
}));
vi.mock('@/services/api/tool', () => ({ apiToolService: mocks }));
vi.mock('@/hooks/usePermission', () => ({ usePermission: () => mocks.allowed }));
const parameters = {
  type: 'object',
  additionalProperties: false,
  properties: {
    payload: {
      type: 'object',
      properties: { tags: { type: 'array', items: { enum: ['a', 'b'] }, default: [] } },
    },
  },
};
const tool = {
  id: 7,
  name: '原工具',
  description: '原描述',
  type: 'http_api',
  status: 'enabled',
  function_definition: { name: 'existing-func', description: '独立函数描述', parameters },
  config: {
    method: 'POST',
    url: 'https://example.test',
    headers: { Authorization: '******' },
    timeout: 17000,
    body_template: { input: '{payload}' },
    max_response_chars: 888,
  },
};
function open(path = '/tools/7/edit') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/tools/:id/edit" element={<ToolCreate />} />
        <Route path="/tools/create" element={<ToolCreate />} />
        <Route path="/tools/:id" element={<div>更新后的原工具详情</div>} />
        <Route path="/tools" element={<div>工具列表</div>} />
      </Routes>
    </MemoryRouter>,
  );
}
beforeEach(() => {
  vi.clearAllMocks();
  mocks.allowed = true;
  mocks.getTool.mockResolvedValue(tool);
  mocks.updateTool.mockResolvedValue(tool);
  mocks.createTool.mockResolvedValue({ ...tool, id: 8 });
});
it('loads edit details and PUTs preserved configuration and schema without POST or status', async () => {
  open();
  expect(await screen.findByDisplayValue('原工具')).toBeInTheDocument();
  expect(screen.getByDisplayValue('existing-func')).toBeInTheDocument();
  expect(
    JSON.parse((screen.getByLabelText('参数 JSON Schema') as HTMLTextAreaElement).value),
  ).toEqual(parameters);
  fireEvent.change(screen.getByLabelText('工具名称'), { target: { value: '修改名称' } });
  fireEvent.change(screen.getByLabelText('工具描述'), { target: { value: '修改描述' } });
  fireEvent.click(screen.getByRole('button', { name: '保存修改' }));
  await screen.findByText('更新后的原工具详情');
  expect(mocks.updateTool).toHaveBeenCalledWith(7, {
    name: '修改名称',
    description: '修改描述',
    config: tool.config,
    function_definition: tool.function_definition,
  });
  expect(mocks.createTool).not.toHaveBeenCalled();
});
it('creates a new tool with POST and still handles validation', async () => {
  open('/tools/create');
  fireEvent.change(screen.getByLabelText('工具名称'), { target: { value: 'new_tool' } });
  fireEvent.change(screen.getByLabelText('工具描述'), { target: { value: '新工具说明' } });
  fireEvent.change(screen.getByLabelText('请求 URL'), {
    target: { value: 'https://example.test' },
  });
  fireEvent.click(screen.getByRole('button', { name: '创建工具' }));
  await waitFor(() => expect(mocks.createTool).toHaveBeenCalledOnce());
  expect(mocks.updateTool).not.toHaveBeenCalled();
});
it('blocks saving until loaded and keeps failed loads retryable', async () => {
  mocks.getTool.mockRejectedValue(new Error('工具不存在'));
  open();
  expect(await screen.findByRole('alert')).toHaveTextContent('工具不存在');
  expect(screen.queryByRole('button', { name: '保存修改' })).not.toBeInTheDocument();
  expect(mocks.updateTool).not.toHaveBeenCalled();
  mocks.getTool.mockResolvedValue(tool);
  fireEvent.click(screen.getByRole('button', { name: '重试' }));
  expect(await screen.findByDisplayValue('原工具')).toBeInTheDocument();
});
it('blocks builtin editing and unavailable permission', async () => {
  mocks.getTool.mockResolvedValue({ ...tool, type: 'builtin' });
  open();
  expect(await screen.findByText(/内置工具由平台维护/)).toBeInTheDocument();
  expect(mocks.updateTool).not.toHaveBeenCalled();
});
it('does not load or submit when write permission is absent', async () => {
  mocks.allowed = false;
  open();
  expect(await screen.findByText('无权限访问')).toBeInTheDocument();
  expect(mocks.getTool).not.toHaveBeenCalled();
});
it('retains entered values and shows save errors', async () => {
  mocks.updateTool.mockRejectedValue(new Error('保存失败，请重试'));
  open();
  await screen.findByDisplayValue('原工具');
  fireEvent.click(screen.getByRole('button', { name: '保存修改' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('保存失败，请重试');
  expect(screen.getByDisplayValue('原工具')).toBeInTheDocument();
});

it('cannot submit while original details are pending', async () => {
  let finish!: (value: typeof tool) => void;
  mocks.getTool.mockReturnValueOnce(
    new Promise((resolve) => {
      finish = resolve;
    }),
  );
  open();
  expect(await screen.findByText('加载中...')).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '保存修改' })).not.toBeInTheDocument();
  expect(mocks.updateTool).not.toHaveBeenCalled();
  finish(tool);
  expect(await screen.findByDisplayValue('原工具')).toBeInTheDocument();
});

it('explains that origin changes clear old header placeholders', async () => {
  open();
  await screen.findByDisplayValue('原工具');
  fireEvent.change(screen.getByLabelText('请求 URL'), {
    target: { value: 'https://different.test/path' },
  });
  expect(screen.getByRole('status')).toHaveTextContent('旧 Header 密钥将清除');
});

it('treats a trailing DNS dot and the default port as the same origin', async () => {
  open();
  await screen.findByDisplayValue('原工具');
  fireEvent.change(screen.getByLabelText('请求 URL'), {
    target: { value: 'https://EXAMPLE.test.:443/new' },
  });
  expect(screen.queryByRole('status')).not.toBeInTheDocument();
});
