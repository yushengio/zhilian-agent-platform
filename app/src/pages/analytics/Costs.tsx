import { useLoadError } from '@/hooks/loadError';
import { useEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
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
import type { CostStats } from '@/services/types/analytics';
import type { AnalyticsFilters } from '@/services/api/analytics';
import { formatMoney } from '@/services/types/analytics';
import TrendChart from '@/components/charts/TrendChart';
import PieChart from '@/components/charts/PieChart';
import StatCard from '@/components/charts/StatCard';

export default function AnalyticsCosts() {
  const reportLoadError = useLoadError();
  const [stats, setStats] = useState<CostStats | null>(null);
  const [period, setPeriod] = useState('30d');
  const [agent, setAgent] = useState('');
  const [model, setModel] = useState('');
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let active = true;
    const filters: AnalyticsFilters = {
      period,
      agent_id: agent ? Number(agent) : undefined,
      model_id: model ? Number(model) : undefined,
    };
    analyticsService
      .getCostStats(filters)
      .then((data) => active && setStats(data))
      .catch(() => reportLoadError())
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [period, agent, model, reportLoadError]);
  const exportCsv = async () => {
    try {
      const file = await analyticsService.exportReport('cost', 'csv', {
        period,
        agent_id: agent ? Number(agent) : undefined,
        model_id: model ? Number(model) : undefined,
      });
      const url = URL.createObjectURL(file.blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = file.filename;
      link.click();
      URL.revokeObjectURL(url);
    } catch {
      void 0;
    }
  };
  return (
    <div className="space-y-6 p-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-3xl font-bold">费用统计</h1>
          <p className="mt-1 text-muted-foreground">费用构成、预算使用和月度预测</p>
        </div>
        <div className="flex flex-wrap gap-2">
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
          <Button variant="outline" onClick={exportCsv}>
            导出 CSV
          </Button>
        </div>
      </div>
      {loading || !stats ? (
        <div className="p-10 text-center text-muted-foreground">加载中...</div>
      ) : (
        <>
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            <StatCard
              title="总费用"
              value={formatMoney(stats.overview.total_cost)}
              compare={stats.overview.compare}
            />
            <StatCard title="对话费用" value={formatMoney(stats.overview.chat_cost)} />
            <StatCard title="向量化费用" value={formatMoney(stats.overview.embedding_cost)} />
            <StatCard
              title="预算使用"
              value={`${(stats.budget.used_ratio * 100).toFixed(1)}%`}
              unit={` / ${formatMoney(stats.budget.monthly_budget)}`}
            />
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle>每日费用</CardTitle>
              </CardHeader>
              <CardContent>
                <TrendChart
                  data={stats.daily.map((item) => ({
                    ...item,
                    chat: Number(item.chat),
                    embedding: Number(item.embedding),
                  }))}
                  series={[
                    { name: '对话', key: 'chat', type: 'bar', stack: 'cost' },
                    { name: '向量化', key: 'embedding', type: 'bar', stack: 'cost' },
                  ]}
                />
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>模型费用占比</CardTitle>
              </CardHeader>
              <CardContent>
                <PieChart
                  data={stats.by_model.map((x) => ({ name: x.model_name, value: Number(x.cost) }))}
                />
              </CardContent>
            </Card>
          </div>
          <Card>
            <CardHeader>
              <CardTitle>月度预测</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-2 sm:grid-cols-3">
              <p>本月累计：{formatMoney(stats.forecast.month_to_date)}</p>
              <p>预计月末：{formatMoney(stats.forecast.projected_month)}</p>
              <p className="text-muted-foreground">{stats.forecast.method}</p>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
