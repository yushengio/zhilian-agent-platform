import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, expect, it, vi } from 'vitest';
const mocks = vi.hoisted(() => ({
  getTools: vi.fn(),
  getTool: vi.fn(),
  createTool: vi.fn(),
  updateTool: vi.fn(),
  list: vi.fn(),
  create: vi.fn(),
  update: vi.fn(),
  remove: vi.fn(),
  test: vi.fn(),
}));
vi.mock('@/services/api/tool', () => ({ apiToolService: mocks }));
vi.mock('@/services/api/datasource', () => ({ datasourceService: mocks }));
vi.mock('@/hooks/usePermission', () => ({ usePermission: () => true }));
vi.mock('@/hooks/useConfirm', () => ({ useConfirm: () => ({ confirm: async () => true }) }));
import ToolCreate from './Create';
import Datasources from './Datasources';
beforeEach(() => {
  vi.clearAllMocks();
  mocks.list.mockResolvedValue({
    items: [
      {
        id: 1,
        name: '演示源',
        host: 'db.example',
        port: 3306,
        database: 'report',
        username: 'reader',
        password: '******',
        status: 'enabled',
      },
    ],
    total: 1,
    page: 1,
    page_size: 20,
  });
  mocks.createTool.mockResolvedValue({ id: 9 });
  mocks.update.mockResolvedValue({ id: 1 });
  mocks.test.mockResolvedValue({ success: true, message: '只读连接测试成功' });
});
it('submits db_query fields with full schema preserved', async () => {
  render(
    <MemoryRouter initialEntries={['/tools/create']}>
      <Routes>
        <Route path="/tools/create" element={<ToolCreate />} />
        <Route path="/tools/9" element={<div>saved</div>} />
      </Routes>
    </MemoryRouter>,
  );
  fireEvent.change(screen.getByLabelText('工具类型'), { target: { value: 'db_query' } });
  await screen.findByRole('option', { name: '演示源' });
  fireEvent.change(screen.getByLabelText('工具名称'), { target: { value: 'query' } });
  fireEvent.change(screen.getByLabelText('工具描述'), { target: { value: '示例查询' } });
  fireEvent.change(screen.getByLabelText('数据源'), { target: { value: '1' } });
  fireEvent.change(screen.getByLabelText('SQL 模板'), {
    target: { value: 'SELECT id FROM example WHERE name=:name' },
  });
  const parameters = {
    type: 'object',
    properties: { name: { type: 'string', enum: ['a', 'b'] } },
    required: ['name'],
    additionalProperties: false,
  };
  fireEvent.change(screen.getByLabelText('参数 JSON Schema'), {
    target: { value: JSON.stringify(parameters) },
  });
  fireEvent.click(screen.getByRole('button', { name: '创建工具' }));
  await screen.findByText('saved');
  expect(mocks.createTool.mock.calls[0][0]).toMatchObject({
    type: 'db_query',
    config: {
      datasource_id: 1,
      sql: 'SELECT id FROM example WHERE name=:name',
      max_rows: 100,
      timeout: 10000,
    },
    function_definition: { parameters },
  });
});
it('lists, edits masked password, tests and deletes datasources', async () => {
  render(
    <MemoryRouter>
      <Datasources />
    </MemoryRouter>,
  );
  await screen.findByText('演示源');
  fireEvent.click(screen.getByRole('button', { name: '编辑 演示源' }));
  expect(screen.getByLabelText('密码')).toHaveValue('******');
  fireEvent.change(screen.getByLabelText('名称'), { target: { value: '新名称' } });
  fireEvent.click(screen.getByRole('button', { name: '保存数据源' }));
  await waitFor(() =>
    expect(mocks.update).toHaveBeenCalledWith(
      1,
      expect.objectContaining({ name: '新名称', password: '******' }),
    ),
  );
  await waitFor(() =>
    expect(screen.queryByRole('button', { name: '保存数据源' })).not.toBeInTheDocument(),
  );
  await waitFor(() => expect(mocks.list).toHaveBeenCalledTimes(2));
  fireEvent.click(screen.getByRole('button', { name: '测试 演示源' }));
  await screen.findByText('只读连接测试成功');
  fireEvent.click(screen.getByRole('button', { name: '删除 演示源' }));
  await waitFor(() => expect(mocks.remove).toHaveBeenCalledWith(1));
});
