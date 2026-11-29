import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { getAgent, chat } = vi.hoisted(() => ({ getAgent: vi.fn(), chat: vi.fn() }));
vi.mock('@/services/api/agent', () => ({ apiAgentService: { getAgent, chat } }));
vi.mock('@/services/api/model', () => ({ apiModelService: { getModel: vi.fn() } }));

import AgentTest from './Test';

describe('Agent citations', () => {
  beforeEach(() => {
    Element.prototype.scrollTo = vi.fn();
    getAgent.mockResolvedValue({ id: 1, name: '引用助手', config: {} });
    chat.mockImplementation(async (_id, _payload, onEvent) => {
      onEvent('retrieval', {
        chunks: [
          {
            segment_id: 1,
            content: '用于悬停的知识库资料',
            document_name: 'guide.txt',
            position: 0,
            score: 0.9,
          },
        ],
      });
      onEvent('token', { delta: '回答 [1]。 [危险链接](javascript:alert%281%29)' });
      onEvent('done', {});
    });
  });

  it('shows a source tooltip while filtering unsafe markdown URLs', async () => {
    render(
      <MemoryRouter initialEntries={['/agents/1/test']}>
        <Routes>
          <Route path="/agents/:id/test" element={<AgentTest />} />
        </Routes>
      </MemoryRouter>,
    );
    await screen.findByText('测试对话：引用助手');
    fireEvent.change(screen.getByPlaceholderText('输入消息...'), { target: { value: '引用问题' } });
    fireEvent.click(screen.getByRole('button', { name: '发送' }));
    expect(await screen.findByTitle('用于悬停的知识库资料')).toHaveTextContent('1');
    expect(screen.getByText('危险链接')).not.toHaveAttribute(
      'href',
      expect.stringContaining('javascript:'),
    );
  });
});
