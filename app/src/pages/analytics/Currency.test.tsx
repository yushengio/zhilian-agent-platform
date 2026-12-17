import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, expect, it, vi } from 'vitest';
import Costs from './Costs';
import Usage from './Usage';
import Dashboard from '../Dashboard';
import Conversations from '../conversation/List';
import { formatMoney } from '@/services/types/analytics';

const { getCostStats, getUsageStats, exportReport, getDashboardStats, getConversations } =
  vi.hoisted(() => ({
    getCostStats: vi.fn(),
    getUsageStats: vi.fn(),
    exportReport: vi.fn(),
    getDashboardStats: vi.fn(),
    getConversations: vi.fn(),
  }));
vi.mock('@/services/analytics', () => ({
  analyticsService: { getCostStats, getUsageStats, exportReport },
}));
vi.mock('@/services/dashboard', () => ({
  dashboardService: {
    getDashboardStats,
    getTrendData: async () => [],
    getTopAgents: async () => [],
    getRecentAlerts: async () => [],
    getResourceUsage: async () => [],
  },
}));
vi.mock('@/services/api/auth', () => ({
  apiAuthService: {
    getPermissions: async () => ['analytics:read'],
  },
}));
vi.mock('@/services/conversation', () => ({
  conversationService: {
    getConversations,
    getTags: async () => [],
  },
}));
vi.mock('@/components/charts/TrendChart', () => ({ default: () => <div /> }));
vi.mock('@/components/charts/PieChart', () => ({ default: () => <div /> }));

beforeEach(() => {
  vi.clearAllMocks();
  getCostStats.mockReturnValue(new Promise(() => {}));
  getUsageStats.mockReturnValue(new Promise(() => {}));
  exportReport.mockRejectedValue(new Error('测试不下载'));
});

it('usage currency selection is sent without changing the all-currency call counts', async () => {
  render(<Usage />);
  fireEvent.change(screen.getByLabelText('费用币种'), { target: { value: 'USD' } });
  await waitFor(() =>
    expect(getUsageStats).toHaveBeenLastCalledWith({
      period: '7d',
      agent_id: undefined,
      model_id: undefined,
      currency: 'USD',
    }),
  );
});

it('other recorded currencies and unknown historical costs remain selectable', async () => {
  getCostStats.mockResolvedValue({
    currency: 'CNY',
    overview: {
      total_cost: '0',
      chat_cost: '0',
      embedding_cost: '0',
      compare: null,
      costs_by_currency: { EUR: '3', UNKNOWN: '9' },
    },
    daily: [],
    by_model: [],
    by_agent: [],
    forecast: { month_to_date: '0', projected_month: '0', method: '测试' },
    budget: { monthly_budget: '8', used_ratio: 0, currency: 'CNY' },
  });
  render(<Costs />);
  expect(await screen.findByRole('option', { name: 'EUR' })).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('费用币种'), { target: { value: 'UNKNOWN' } });
  await waitFor(() =>
    expect(getCostStats).toHaveBeenLastCalledWith(expect.objectContaining({ currency: 'UNKNOWN' })),
  );
});

it('currency selection applies equally to cost report and CSV export', async () => {
  render(<Costs />);
  fireEvent.change(screen.getByLabelText('费用币种'), { target: { value: 'USD' } });
  await waitFor(() =>
    expect(getCostStats).toHaveBeenLastCalledWith({
      period: '30d',
      agent_id: undefined,
      model_id: undefined,
      currency: 'USD',
    }),
  );
  fireEvent.click(screen.getByRole('button', { name: '导出 CSV' }));
  expect(exportReport).toHaveBeenLastCalledWith('cost', 'csv', {
    period: '30d',
    agent_id: undefined,
    model_id: undefined,
    currency: 'USD',
  });
});

it('cost report uses its actual currency while budget remains CNY', async () => {
  getCostStats.mockResolvedValue({
    currency: 'USD',
    overview: {
      total_cost: '2',
      chat_cost: '1.5',
      embedding_cost: '0.5',
      compare: null,
      costs_by_currency: { CNY: '3', USD: '2' },
    },
    daily: [],
    by_model: [],
    by_agent: [],
    forecast: { month_to_date: '2', projected_month: '4', method: '测试' },
    budget: { monthly_budget: '8', used_ratio: 0.375, currency: 'CNY' },
  });
  render(<Costs />);
  expect(await screen.findByText('USD 2.0000')).toBeInTheDocument();
  expect(screen.getByText('USD 1.5000')).toBeInTheDocument();
  expect(screen.getByText('USD 0.5000')).toBeInTheDocument();
  expect(screen.getByText('预算使用（CNY）')).toBeInTheDocument();
  expect(screen.getByText('/ ¥8.0000')).toBeInTheDocument();
});

it('dashboard exposes separate currency totals instead of hiding non-CNY spending', async () => {
  getDashboardStats.mockResolvedValue({
    today_calls: 2,
    today_tokens: 10,
    today_cost: '3',
    currency: 'CNY',
    costs_by_currency: { CNY: '3', USD: '2' },
    agent_count: 1,
    active_agent_count: 1,
    today_calls_trend: null,
    today_tokens_trend: null,
    today_cost_trend: null,
  });
  render(
    <MemoryRouter>
      <Dashboard />
    </MemoryRouter>,
  );
  expect(await screen.findByText('USD 2.0000')).toBeInTheDocument();
  expect(screen.getByText('¥3.0000')).toBeInTheDocument();
  expect(screen.queryByText('¥5.0000')).not.toBeInTheDocument();
});

it('conversation list displays original currency buckets and labels unknown legacy costs', async () => {
  const base = {
    agent_name: '测试',
    agent_id: 1,
    agent_version: 'v1',
    user_id: 1,
    user_name: '用户',
    source: 'debug',
    status: 'completed',
    message_count: 1,
    total_tokens: 10,
    avg_latency_ms: 0,
    satisfaction: null,
    tags: [],
    has_error: false,
    has_negative_feedback: false,
    created_at: '2026-11-30T00:00:00',
    last_message_at: null,
  };
  getConversations.mockResolvedValue({
    items: [
      {
        ...base,
        id: 1,
        title: '混币',
        total_cost: '2',
        currency: 'CNY',
        costs_by_currency: { CNY: '2', USD: '1' },
      },
      {
        ...base,
        id: 2,
        title: '旧账单',
        total_cost: '9',
        currency: 'UNKNOWN',
        costs_by_currency: { UNKNOWN: '9' },
      },
    ],
    total: 2,
    page: 1,
    page_size: 20,
  });
  render(
    <MemoryRouter>
      <Conversations />
    </MemoryRouter>,
  );
  expect(await screen.findByText('¥2.0000 + USD 1.0000')).toBeInTheDocument();
  expect(screen.getByText('未知币种 9.0000')).toBeInTheDocument();
  expect(screen.queryByText('¥9.0000')).not.toBeInTheDocument();
});

it('unknown legacy currency is never presented as CNY', () => {
  expect(formatMoney('9', 'UNKNOWN')).toBe('未知币种 9.0000');
});
