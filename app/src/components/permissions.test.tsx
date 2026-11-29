import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
vi.mock('@/hooks/usePermission', () => ({ usePermission: () => false }));
import AgentDetail from '@/pages/agent/Detail';
vi.mock('@/services/api/agent', () => ({
  apiAgentService: {
    getAgent: vi.fn().mockResolvedValue({
      id: 1,
      name: '只读助手',
      status: 'inactive',
      call_count_7d: 0,
      success_rate: 0,
      version: 'v1',
      config: {},
    }),
    getAgentVersions: vi.fn().mockResolvedValue([]),
  },
}));
import RequirePermission from './RequirePermission';

describe('只读权限', () => {
  it('详情页不展示编辑和启动', async () => {
    render(
      <MemoryRouter initialEntries={['/agents/1']}>
        <Routes>
          <Route path="/agents/:id" element={<AgentDetail />} />
        </Routes>
      </MemoryRouter>,
    );
    await screen.findByText('只读助手');
    expect(screen.queryByRole('button', { name: '编辑' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '启动' })).not.toBeInTheDocument();
  });
  it('直接访问创建页显示无权限', () => {
    render(
      <RequirePermission code="agent:create">
        <div>创建Agent表单</div>
      </RequirePermission>,
    );
    expect(screen.getByText('无权限访问')).toBeInTheDocument();
    expect(screen.queryByText('创建Agent表单')).not.toBeInTheDocument();
  });
});
