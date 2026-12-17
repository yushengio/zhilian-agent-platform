import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, expect, it, vi } from 'vitest';
const { getAgent, chat, getAgentVersions } = vi.hoisted(() => ({
  getAgent: vi.fn(),
  chat: vi.fn(),
  getAgentVersions: vi.fn(),
}));
vi.mock('@/services/api/agent', () => ({ apiAgentService: { getAgent, chat, getAgentVersions } }));
vi.mock('@/services/api/model', () => ({ apiModelService: { getModel: vi.fn() } }));
import AgentTest from './Test';
beforeEach(() => {
  Element.prototype.scrollTo = vi.fn();
  getAgent.mockResolvedValue({
    id: 1,
    name: '变量助手',
    config: {
      variables: [
        { name: 'customer', type: 'string', required: true },
        { name: 'enabled', type: 'boolean', required: true, default_value: 'false' },
      ],
    },
  });
  getAgentVersions.mockResolvedValue([]);
  chat.mockImplementation(async (_id, _body, onEvent) => {
    onEvent('conversation', {
      conversation_id: 7,
      variables: { customer: '张三', enabled: false },
    });
    onEvent('done', {});
  });
});
it('validates required variables, submits typed values and locks the started session', async () => {
  render(
    <MemoryRouter initialEntries={['/agents/1/test']}>
      <Routes>
        <Route path="/agents/:id/test" element={<AgentTest />} />
      </Routes>
    </MemoryRouter>,
  );
  await screen.findByText('测试对话：变量助手');
  fireEvent.change(screen.getByPlaceholderText('输入消息...'), { target: { value: '你好' } });
  fireEvent.click(screen.getByRole('button', { name: '发送' }));
  expect(chat).not.toHaveBeenCalled();
  expect(await screen.findByText('请填写变量 customer')).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('customer *'), { target: { value: '张三' } });
  fireEvent.click(screen.getByRole('button', { name: '发送' }));
  await waitFor(() => expect(chat).toHaveBeenCalled());
  expect(chat.mock.calls[0][1]).toMatchObject({ variables: { customer: '张三', enabled: false } });
  expect(screen.getByLabelText('customer *')).toBeDisabled();
  fireEvent.click(screen.getByRole('button', { name: '新对话' }));
  expect(screen.getByLabelText('customer *')).not.toBeDisabled();
});
