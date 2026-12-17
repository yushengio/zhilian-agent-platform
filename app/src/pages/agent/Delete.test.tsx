import { render, screen, fireEvent, waitFor, within, act } from '@testing-library/react';
import { it, expect, vi } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
const { getAgents, deleteAgent } = vi.hoisted(() => ({ getAgents: vi.fn(), deleteAgent: vi.fn() }));
vi.mock('@/services/api/agent', () => ({ apiAgentService: { getAgents, deleteAgent } }));
vi.mock('@/hooks/usePermission', () => ({
  usePermission: (code: string) => code === 'agent:delete',
}));
import AgentList from './List';
it('keeps rule warning open and never forces a different Agent', async () => {
  getAgents.mockResolvedValue({
    items: [
      { id: 1, name: 'A', status: 'inactive', success_rate: 0, call_count_7d: 0 },
      { id: 2, name: 'B', status: 'inactive', success_rate: 0, call_count_7d: 0 },
    ],
    total: 2,
  });
  deleteAgent.mockRejectedValue(new Error('该Agent有关联告警规则：规则A'));
  render(
    <MemoryRouter>
      <AgentList />
    </MemoryRouter>,
  );
  await screen.findByText('A');
  fireEvent.click(within(screen.getByText('A').closest('tr')!).getByRole('button'));
  fireEvent.click(screen.getByRole('button', { name: /^删除$/ }));
  expect(await screen.findByText(/该Agent有关联告警规则/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '取消' }));
  fireEvent.click(within(screen.getByText('B').closest('tr')!).getByRole('button'));
  fireEvent.click(screen.getByRole('button', { name: /^删除$/ }));
  await waitFor(() => expect(deleteAgent).toHaveBeenLastCalledWith(2, false));
});

it('keeps the deletion target locked while its response is pending', async () => {
  let rejectDelete: (error: Error) => void = () => undefined;
  getAgents.mockResolvedValue({
    items: [{ id: 1, name: 'A', status: 'inactive', success_rate: 0, call_count_7d: 0 }],
    total: 1,
  });
  deleteAgent.mockImplementationOnce(
    () =>
      new Promise((_, reject) => {
        rejectDelete = reject;
      }),
  );
  render(
    <MemoryRouter>
      <AgentList />
    </MemoryRouter>,
  );
  await screen.findByText('A');
  fireEvent.click(within(screen.getByText('A').closest('tr')!).getByRole('button'));
  fireEvent.click(screen.getByRole('button', { name: /^删除$/ }));
  expect(screen.getByRole('button', { name: '取消' })).toBeDisabled();
  fireEvent.keyDown(screen.getByRole('alertdialog'), { key: 'Escape' });
  expect(screen.getByRole('alertdialog')).toBeInTheDocument();
  await act(async () => rejectDelete(new Error('该Agent有关联告警规则：规则A')));
  expect(screen.getByRole('button', { name: '取消' })).toBeEnabled();
});
