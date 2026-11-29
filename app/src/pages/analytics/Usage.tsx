import { useLoadError } from '@/hooks/loadError';
import { useEffect, useState } from 'react';
import { Input } from '@/components/ui/input';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { analyticsService } from '@/services/analytics';
import type { UsageStats } from '@/services/types/analytics';
import type { AnalyticsFilters } from '@/services/api/analytics';
import TrendChart from '@/components/charts/TrendChart';
import PieChart from '@/components/charts/PieChart';
import StatCard from '@/components/charts/StatCard';
import { formatCosts, formatMoney } from '@/services/types/analytics';

export default function AnalyticsUsage() {
  const reportLoadError = useLoadError();
  const [stats, setStats] = useState<UsageStats | null>(null);
  const [period, setPeriod] = useState('7d');
  const [agent, setAgent] = useState('');
  const [model, setModel] = useState('');
  const [currency, setCurrency] = useState('CNY');
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let active = true;
    const filters: AnalyticsFilters = {
      period,
      agent_id: agent ? Number(agent) : undefined,
      model_id: model ? Number(model) : undefined,
      currency,
    };
    analyticsService
      .getUsageStats(filters)
      .then((data) => active && setStats(data))
      .catch(() => reportLoadError())
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [period, agent, model, currency, reportLoadError]);
  return (
    <div className="space-y-6 p-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-3xl font-bold">用量统计</h1>
          <p className="mt-1 text-muted-foreground">调用、Token 与延迟趋势</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <select
            aria-label="费用币种"
            className="rounded border bg-background p-2"
            value={currency}
            onChange={(event) => setCurrency(event.target.value)}
          >
            {[
              ...new Set([
                'CNY',
                'USD',
                currency,
                ...Object.keys(stats?.overview.costs_by_currency ?? {}),
              ]),
            ].map((code) => (
              <option key={code} value={code}>
                {code === 'CNY'
                  ? 'CNY 人民币'
                  : code === 'USD'
                    ? 'USD 美元'
                    : code === 'UNKNOWN'
                      ? '未知币种（历史记录）'
                      : code}
              </option>
            ))}
          </select>
          <Select value={period} onValueChange={setPeriod}>
            <SelectTrigger className="w-36">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="today">今天</SelectItem>
              <SelectItem value="7d">最近 7 天</SelectItem>
              <SelectItem value="30d">最近 30 天</SelectItem>
              <SelectItem value="90d">最近 90 天</SelectItem>
            </SelectContent>
          </Select>
          <Input
            className="w-28"
            type="number"
            placeholder="Agent ID"
            value={agent}
            onChange={(e) => setAgent(e.target.value)}
          />
          <Input
            className="w-28"
            type="number"
            placeholder="模型 ID"
            value={model}
            onChange={(e) => setModel(e.target.value)}
          />
        </div>
      </div>
      {loading || !stats ? (
        <div className="p-10 text-center text-muted-foreground">加载中...</div>
      ) : (
        <>
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            <StatCard
              title="调用次数"
              value={stats.overview.total_calls.toLocaleString()}
              compare={stats.overview.compare?.total_calls}
            />
            <StatCard
              title="Token 总量"
              value={stats.overview.total_tokens.toLocaleString()}
              compare={stats.overview.compare?.total_tokens}
            />
            <StatCard
              title="总费用"
              value={formatMoney(stats.overview.total_cost, stats.overview.currency)}
              compare={stats.overview.compare?.total_cost}
            />
            <StatCard
              title="平均响应 / 首 Token"
              value={`${stats.overview.avg_latency_ms} / ${stats.overview.avg_first_token_ms}`}
              unit="ms"
            />
          </div>
          <p className="text-sm text-muted-foreground">
            按币种分别累计：
            {formatCosts(
              stats.overview.costs_by_currency,
              stats.overview.total_cost,
              stats.overview.currency,
            )}
            。 费用列币种：{stats.overview.currency}；调用次数和 Token 包含全部币种，不换汇。
          </p>
          <Card>
            <CardHeader>
              <CardTitle>每日调用量与 Token</CardTitle>
            </CardHeader>
            <CardContent>
              <TrendChart
                data={stats.daily.map((item) => ({
                  date: item.date,
                  calls: item.calls,
                  tokens: item.tokens,
                }))}
                series={[
                  { name: '调用量', key: 'calls', type: 'bar' },
                  { name: 'Tokens', key: 'tokens', type: 'line', yAxisIndex: 1 },
                ]}
              />
            </CardContent>
          </Card>
          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle>平均延迟</CardTitle>
              </CardHeader>
              <CardContent>
                <TrendChart
                  data={stats.daily.map((item) => ({
                    date: item.date,
                    avg_latency_ms: item.avg_latency_ms,
                  }))}
                  series={[{ name: '平均延迟 (ms)', key: 'avg_latency_ms' }]}
                  height={260}
                />
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>按来源分布</CardTitle>
              </CardHeader>
              <CardContent>
                <PieChart data={stats.by_source.map((x) => ({ name: x.source, value: x.calls }))} />
              </CardContent>
            </Card>
          </div>
          <Card>
            <CardHeader>
              <CardTitle>按 Agent 统计</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {stats.by_agent.map((item) => (
                <div className="flex justify-between border-b py-2 text-sm" key={item.agent_id}>
                  {item.agent_name}
                  <span>
                    {item.calls} 次 · {item.tokens.toLocaleString()} tokens ·{' '}
                    {formatMoney(item.cost, item.currency ?? stats.overview.currency)} ·{' '}
                    {(item.success_rate * 100).toFixed(1)}%
                  </span>
                </div>
              ))}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>按模型统计</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {stats.by_model.map((item) => (
                <div className="flex justify-between border-b py-2 text-sm" key={item.model_id}>
                  {item.model_name}
                  <span>
                    {item.calls} 次 · {item.tokens.toLocaleString()} tokens ·{' '}
                    {formatMoney(item.cost, item.currency ?? stats.overview.currency)} ·{' '}
                    {item.avg_latency_ms} ms
                  </span>
                </div>
              ))}
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
