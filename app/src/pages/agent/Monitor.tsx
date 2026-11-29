import StatCard from '@/components/charts/StatCard';
import TrendChart from '@/components/charts/TrendChart';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { useLoadError } from '@/hooks/loadError';
import { analyticsService } from '@/services/analytics';
import type { EvaluationStats, UsageStats } from '@/services/types/analytics';
import { formatCosts } from '@/services/types/analytics';
import { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';

export default function AgentMonitor() {
  const reportLoadError = useLoadError();
  const { id } = useParams<{ id: string }>();
  const [usage, setUsage] = useState<UsageStats | null>(null);
  const [evaluation, setEvaluation] = useState<EvaluationStats | null>(null);
  useEffect(() => {
    if (!id) return;
    Promise.all([
      analyticsService.getUsageStats({ period: '30d', agent_id: Number(id) }),
      analyticsService.getEvaluationStats({ period: '30d', agent_id: Number(id) }),
    ])
      .then(([u, e]) => {
        setUsage(u);
        setEvaluation(e);
      })
      .catch(() => reportLoadError());
  }, [id, reportLoadError]);
  if (!usage || !evaluation) return <div className="p-6">加载中...</div>;
  return (
    <div className="space-y-6 p-6">
      <div>
        <h1 className="text-2xl font-bold">
          {usage.by_agent[0]?.agent_name || `Agent #${id}`} 监控
        </h1>
        <p className="text-muted-foreground">最近 30 天运行情况</p>
      </div>
      <div className="grid gap-4 md:grid-cols-4">
        <StatCard title="调用次数" value={usage.overview.total_calls} />
        <StatCard title="成功率" value={`${(usage.overview.success_rate * 100).toFixed(1)}%`} />
        <StatCard title="平均延迟" value={usage.overview.avg_latency_ms} unit="ms" />
        <StatCard
          title="总费用（分币种）"
          value={formatCosts(
            usage.overview.costs_by_currency,
            usage.overview.total_cost,
            usage.overview.currency,
          )}
        />
      </div>
      <Card>
        <CardHeader>
          <CardTitle>调用趋势与响应时间</CardTitle>
        </CardHeader>
        <CardContent>
          <TrendChart
            data={usage.daily.map((item) => ({
              date: item.date,
              calls: item.calls,
              avg_latency_ms: item.avg_latency_ms,
            }))}
            series={[
              { name: '调用次数', key: 'calls', type: 'bar' },
              { name: '延迟 (ms)', key: 'avg_latency_ms', yAxisIndex: 1 },
            ]}
          />
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>反馈概览</CardTitle>
        </CardHeader>
        <CardContent>
          点赞率 {(evaluation.overview.like_rate * 100).toFixed(1)}% · 反馈{' '}
          {evaluation.overview.feedback_count} 条 · 错误率{' '}
          {(evaluation.overview.error_rate * 100).toFixed(1)}%
        </CardContent>
      </Card>
    </div>
  );
}
