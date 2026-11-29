import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, expect, it, vi } from 'vitest';
import Costs from './Costs';
import Evaluation from './Evaluation';

const { getCostStats, getEvaluationStats, exportReport } = vi.hoisted(() => ({
  getCostStats: vi.fn(),
  getEvaluationStats: vi.fn(),
  exportReport: vi.fn(),
}));
vi.mock('@/services/analytics', () => ({
  analyticsService: { getCostStats, getEvaluationStats, exportReport },
}));
beforeEach(() => {
  vi.clearAllMocks();
  // 保持加载态，测试筛选和导出请求，不依赖图表渲染。
  getCostStats.mockReturnValue(new Promise(() => {}));
  getEvaluationStats.mockReturnValue(new Promise(() => {}));
  exportReport.mockRejectedValue(new Error('测试终止下载'));
});

it('cost export sends the same Agent and model filters as the displayed report', async () => {
  render(<Costs />);
  fireEvent.change(screen.getByPlaceholderText('Agent ID'), { target: { value: '12' } });
  fireEvent.change(screen.getByPlaceholderText('模型 ID'), { target: { value: '34' } });
  const filters = { period: '30d', agent_id: 12, model_id: 34, currency: 'CNY' };
  await waitFor(() => expect(getCostStats).toHaveBeenLastCalledWith(filters));
  fireEvent.click(screen.getByRole('button', { name: '导出 CSV' }));
  await waitFor(() => expect(exportReport).toHaveBeenCalledWith('cost', 'csv', filters));
});

it('evaluation applies Agent and model filters and clears them independently', async () => {
  render(
    <MemoryRouter>
      <Evaluation />
    </MemoryRouter>,
  );
  fireEvent.change(screen.getByPlaceholderText('Agent ID'), { target: { value: '12' } });
  fireEvent.change(screen.getByPlaceholderText('模型 ID'), { target: { value: '34' } });
  await waitFor(() =>
    expect(getEvaluationStats).toHaveBeenLastCalledWith({
      period: '30d',
      agent_id: 12,
      model_id: 34,
    }),
  );
  fireEvent.change(screen.getByPlaceholderText('Agent ID'), { target: { value: '' } });
  await waitFor(() =>
    expect(getEvaluationStats).toHaveBeenLastCalledWith({
      period: '30d',
      agent_id: undefined,
      model_id: 34,
    }),
  );
});
