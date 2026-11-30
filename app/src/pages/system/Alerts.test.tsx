import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import Alerts from './Alerts';

const mocks = vi.hoisted(() => ({
  getAlertRules: vi.fn(),
  getAlertEvents: vi.fn(),
  updateAlertRule: vi.fn(),
  deleteAlertRule: vi.fn(),
  acknowledgeAlert: vi.fn(),
  resolveAlert: vi.fn(),
  getAgents: vi.fn(),
  testAlertRule: vi.fn(),
  confirm: vi.fn(),
}));
vi.mock('@/services/api/system', () => ({ apiSystemService: mocks }));
vi.mock('@/services/api/agent', () => ({ apiAgentService: { getAgents: mocks.getAgents } }));
vi.mock('@/hooks/usePermission', () => ({ usePermission: () => true }));
vi.mock('@/hooks/useConfirm', () => ({ useConfirm: () => ({ confirm: mocks.confirm }) }));

const rule = {
  id: 1,
  name: '费用上限',
  metric: 'cost_daily',
  scope_agent_id: null,
  operator: 'gt',
  threshold: '20',
  window_minutes: 30,
  min_samples: 10,
  severity: 'warning',
  enabled: true,
  cooldown_minutes: 60,
};
beforeEach(() => {
  vi.clearAllMocks();
  mocks.getAlertRules.mockResolvedValue([rule]);
  mocks.getAlertEvents.mockImplementation(({ page }) =>
    Promise.resolve({
      items: [
        {
          id: page,
          rule_name: `事件第${page}页`,
          severity: 'warning',
          status: 'firing',
          message: '费用超限',
          created_at: '2026-11-29T00:00:00Z',
        },
      ],
      total: 125,
    }),
  );
  mocks.getAgents.mockResolvedValue({ items: [{ id: 7, name: '知识助手' }], total: 1 });
  mocks.updateAlertRule.mockResolvedValue({});
  mocks.acknowledgeAlert.mockResolvedValue({});
  mocks.resolveAlert.mockResolvedValue({});
  mocks.confirm.mockResolvedValue(true);
});

it('daily-cost preview explicitly labels CNY without combining other currencies', async () => {
  mocks.testAlertRule.mockResolvedValue({
    metric_value: '8',
    samples: 2,
    threshold: '20',
    would_fire: false,
    currency: 'CNY',
  });
  render(<Alerts />);
  await userEvent.click(screen.getByRole('tab', { name: '告警规则' }));
  await screen.findByText('费用上限');
  fireEvent.click(screen.getByRole('button', { name: '测试' }));
  expect(await screen.findByText('当前值 ¥8.0000，样本 2，未达到触发条件')).toBeInTheDocument();
});

it('edits a rule with threshold, Agent scope and cooldown', async () => {
  render(<Alerts />);
  await userEvent.click(screen.getByRole('tab', { name: '告警规则' }));
  await screen.findByText('费用上限');
  fireEvent.click(screen.getByRole('button', { name: '编辑' }));
  fireEvent.change(screen.getByLabelText('规则名称'), { target: { value: '新的费用上限' } });
  fireEvent.change(screen.getByLabelText('阈值'), { target: { value: '80' } });
  fireEvent.change(screen.getByLabelText('Agent 范围'), { target: { value: '7' } });
  fireEvent.change(screen.getByLabelText('冷却时间（分钟）'), { target: { value: '120' } });
  fireEvent.click(screen.getByRole('button', { name: '保存规则' }));
  await waitFor(() =>
    expect(mocks.updateAlertRule).toHaveBeenCalledWith(
      1,
      expect.objectContaining({
        name: '新的费用上限',
        threshold: 80,
        scope_agent_id: 7,
        cooldown_minutes: 120,
      }),
    ),
  );
  expect(await screen.findByRole('button', { name: '创建规则' })).toBeInTheDocument();
});

it('loads events beyond the first 100 entries', async () => {
  render(<Alerts />);
  await screen.findByText('事件第1页');
  for (let page = 2; page <= 7; page++) {
    fireEvent.click(screen.getByRole('button', { name: '下一页' }));
    expect(await screen.findByText(`事件第${page}页`)).toBeInTheDocument();
  }
  expect(mocks.getAlertEvents).toHaveBeenLastCalledWith({ page: 7, page_size: 20 });
});

it('keeps rules visible if optional Agent lookup fails and confirms deletion', async () => {
  mocks.getAgents.mockRejectedValue(new Error('无权限'));
  mocks.confirm.mockResolvedValue(false);
  render(<Alerts />);
  await userEvent.click(screen.getByRole('tab', { name: '告警规则' }));
  expect(await screen.findByText('费用上限')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '删除费用上限' }));
  await waitFor(() => expect(mocks.confirm).toHaveBeenCalled());
  expect(mocks.deleteAlertRule).not.toHaveBeenCalled();
});

it('handles rejected event actions without an unhandled promise', async () => {
  mocks.acknowledgeAlert.mockRejectedValue(new Error('请求失败'));
  render(<Alerts />);
  await screen.findByText('事件第1页');
  fireEvent.click(screen.getByRole('button', { name: '确认' }));
  await waitFor(() => expect(mocks.acknowledgeAlert).toHaveBeenCalledWith(1));
  expect(screen.getByText('事件第1页')).toBeInTheDocument();
});

it.each(['确认', '解决'])(
  'keeps the current event page when a pending %s finishes',
  async (action) => {
    let finish!: () => void;
    const pending = new Promise<void>((resolve) => {
      finish = resolve;
    });
    const mutation = action === '确认' ? mocks.acknowledgeAlert : mocks.resolveAlert;
    mutation.mockReturnValueOnce(pending);
    render(<Alerts />);
    await screen.findByText('事件第1页');
    fireEvent.click(screen.getByRole('button', { name: action }));
    fireEvent.click(screen.getByRole('button', { name: '下一页' }));
    await screen.findByText('事件第2页');
    await act(async () => {
      finish();
      await pending;
    });
    expect(mocks.getAlertEvents).toHaveBeenLastCalledWith({ page: 2, page_size: 20 });
    expect(screen.getByText('事件第2页')).toBeInTheDocument();
  },
);
