import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import ToolDetail from './Detail';
import ToolList from './List';
const api = vi.hoisted(() => ({ getTool: vi.fn(), getTools: vi.fn() }));
vi.mock('@/services/api/tool', () => ({ apiToolService: api }));
vi.mock('@/hooks/usePermission', () => ({ usePermission: () => true }));
it.each([100, 50, 0])(
  'shows %s percent consistently in tool detail, list and summary',
  async (rate) => {
    const tool = {
      id: 1,
      name: 'rate-tool',
      type: 'http_api',
      status: 'disabled',
      description: '',
      call_count_7d: 2,
      success_rate: rate,
      avg_latency: 10,
      created_by: 'test',
      config: null,
      function_definition: null,
    };
    api.getTool.mockResolvedValue(tool);
    api.getTools.mockResolvedValue({ items: [tool], total: 1, page: 1, page_size: 5 });
    const detail = render(
      <MemoryRouter initialEntries={['/tools/1']}>
        <Routes>
          <Route path="/tools/:id" element={<ToolDetail />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByText(rate.toFixed(1) + '%')).toBeInTheDocument();
    detail.unmount();
    render(
      <MemoryRouter>
        <ToolList />
      </MemoryRouter>,
    );
    await waitFor(() => expect(screen.getAllByText(rate.toFixed(1) + '%')).toHaveLength(2));
  },
);
