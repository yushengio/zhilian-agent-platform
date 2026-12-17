import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, expect, it, vi } from 'vitest';
import AgentVersions from './Versions';
import PromptVersions from '../prompt/Versions';

const mocks = vi.hoisted(() => ({
  agentList: vi.fn(),
  promptList: vi.fn(),
  agentRollback: vi.fn(),
  promptRollback: vi.fn(),
  report: vi.fn(),
}));
vi.mock('@/services/api/agent', () => ({
  apiAgentService: { getAgentVersions: mocks.agentList, rollbackAgent: mocks.agentRollback },
}));
vi.mock('@/services/api/prompt', () => ({
  apiPromptService: { getPromptVersions: mocks.promptList, rollbackPrompt: mocks.promptRollback },
}));
vi.mock('@/hooks/loadError', () => ({ useLoadError: () => mocks.report }));
vi.mock('@/hooks/useConfirm', () => ({ useConfirm: () => ({ confirm: async () => true }) }));
vi.mock('@/hooks/usePermission', () => ({ usePermission: () => true }));
beforeEach(() => {
  vi.clearAllMocks();
  const versions = [7, 8].map((id) => ({
    id,
    version: 'v0.3',
    is_current: false,
    config: {},
    variables: [],
    content: 'synthetic',
    model_selection_source: 'legacy_unknown',
  }));
  mocks.agentList.mockResolvedValue(versions);
  mocks.promptList.mockResolvedValue(versions);
  mocks.agentRollback.mockResolvedValue({});
  mocks.promptRollback.mockResolvedValue({});
});
it.each(['agent', 'prompt'])(
  'uses the precise ID when historical %s version labels repeat',
  async (kind) => {
    render(
      <MemoryRouter initialEntries={['/versions/1']}>
        <Routes>
          <Route
            path="/versions/:id"
            element={kind === 'agent' ? <AgentVersions /> : <PromptVersions />}
          />
        </Routes>
      </MemoryRouter>,
    );
    const buttons = await screen.findAllByRole('button', { name: '回滚' });
    fireEvent.click(buttons[0]);
    await waitFor(() =>
      expect(kind === 'agent' ? mocks.agentRollback : mocks.promptRollback).toHaveBeenCalledWith(
        1,
        7,
      ),
    );
  },
);
