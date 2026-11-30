import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bot, Database, Wrench } from 'lucide-react';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { dashboardService } from '@/services/dashboard';
import { apiAuthService } from '@/services/api/auth';
import type {
  DashboardStats,
  TrendData,
  AgentRanking,
  Alert,
  ResourceUsage,
} from '@/services/types/dashboard';
import TrendChart from '@/components/charts/TrendChart';
import StatCard from '@/components/charts/StatCard';
import { formatMoney } from '@/services/types/analytics';

export default function Dashboard() {
  const [allowed, setAllowed] = useState<boolean | null>(null);
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [trends, setTrends] = useState<TrendData[]>([]);
  const [agents, setAgents] = useState<AgentRanking[]>([]);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [resources, setResources] = useState<ResourceUsage[]>([]);
  useEffect(() => {
    let mounted = true;
    void apiAuthService
      .getPermissions()
      .then(async (permissions) => {
        if (!mounted) return;
        const canRead = permissions.includes('analytics:read');
        setAllowed(canRead);
        if (!canRead) return;
        const values = await Promise.all([
          dashboardService.getDashboardStats(),
          dashboardService.getTrendData(),
          dashboardService.getTopAgents(),
          dashboardService.getRecentAlerts(),
          dashboardService.getResourceUsage(),
        ]);
        if (mounted) {
          setStats(values[0]);
          setTrends(values[1]);
          setAgents(values[2]);
          setAlerts(values[3]);
          setResources(values[4]);
        }
      })
      .catch(() => mounted && setAllowed(false));
    return () => {
      mounted = false;
    };
  }, []);
  if (allowed === null) return <div className="p-6">加载中...</div>;
  if (!allowed)
    return (
      <div className="space-y-5 p-6">
        <h1 className="text-3xl font-bold">欢迎使用辰光 Agent 平台</h1>
        <p className="text-muted-foreground">你可以从这些快捷入口开始工作。</p>
        <div className="flex flex-wrap gap-3">
          <Button asChild>
            <Link to="/agents">
              <Bot className="mr-2 h-4 w-4" />
              Agent 管理
            </Link>
          </Button>
          <Button asChild variant="outline">
            <Link to="/knowledge">
              <Database className="mr-2 h-4 w-4" />
              知识库
            </Link>
          </Button>
          <Button asChild variant="outline">
            <Link to="/tools">
              <Wrench className="mr-2 h-4 w-4" />
              工具管理
            </Link>
          </Button>
        </div>
      </div>
    );
  return (
    <div className="space-y-6 p-6">
      <div>
        <h1 className="text-3xl font-bold">工作台</h1>
        <p className="text-muted-foreground">平台今日用量和运行情况</p>
      </div>
      {stats && (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          <StatCard
            title="今日调用"
            value={stats.today_calls.toLocaleString()}
            compare={stats.today_calls_trend}
          />
          <StatCard
            title="今日 Tokens"
            value={stats.today_tokens.toLocaleString()}
            compare={stats.today_tokens_trend}
          />
          <StatCard
            title={`今日费用（${stats.currency ?? 'CNY'}）`}
            value={formatMoney(stats.today_cost, stats.currency ?? 'CNY')}
            compare={stats.today_cost_trend}
          />
          <StatCard
            title="运行中 Agent"
            value={`${stats.active_agent_count} / ${stats.agent_count}`}
            unit="个"
          />
        </div>
      )}
      {stats?.costs_by_currency && (
        <p className="flex flex-wrap gap-3 text-sm text-muted-foreground">
          其他币种费用（分别累计，不换汇）：
          {Object.entries(stats.costs_by_currency)
            .filter(([currency]) => currency !== (stats.currency ?? 'CNY'))
            .map(([currency, value]) => (
              <span key={currency}>{formatMoney(value, currency)}</span>
            ))}
        </p>
      )}
      <Card>
        <CardHeader>
          <CardTitle>最近 7 天调用与 Token</CardTitle>
        </CardHeader>
        <CardContent>
          <TrendChart
            data={trends.map((item) => ({ ...item }))}
            series={[
              { name: '调用次数', key: 'calls', type: 'bar' },
              { name: 'Token', key: 'tokens', type: 'line', yAxisIndex: 1 },
            ]}
          />
        </CardContent>
      </Card>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>高频 Agent</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {agents.map((item) => (
              <div
                key={item.agent_id}
                className="flex items-center justify-between border-b pb-2 text-sm"
              >
                <span>{item.agent_name}</span>
                <span>
                  {item.calls} 次 · 成功率 {(item.success_rate * 100).toFixed(1)}% ·{' '}
                  {item.avg_latency_ms} ms
                </span>
              </div>
            ))}
            {agents.length === 0 && <p className="text-sm text-muted-foreground">暂无调用记录</p>}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>最近异常</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {alerts.map((item, index) => (
              <Link
                key={`${item.time}-${index}`}
                to={item.link}
                className="block border-b pb-2 text-sm"
              >
                <span className={item.level === 'error' ? 'text-destructive' : 'text-amber-600'}>
                  {item.message}
                </span>
                <span className="ml-2 text-xs text-muted-foreground">
                  {new Date(item.time).toLocaleString('zh-CN')}
                </span>
              </Link>
            ))}
            {alerts.length === 0 && (
              <p className="text-sm text-muted-foreground">最近 24 小时没有异常</p>
            )}
          </CardContent>
        </Card>
      </div>
      <Card>
        <CardHeader>
          <CardTitle>资源使用</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-3 md:grid-cols-2 xl:grid-cols-5">
          {resources.map((item) => (
            <div key={item.name} className="rounded border p-3">
              <p className="text-sm text-muted-foreground">{item.name}</p>
              <p className="mt-1 font-semibold">
                {item.unit === 'CNY'
                  ? `¥${item.used.toFixed(4)} / ¥${(item.total ?? 0).toFixed(2)}`
                  : `${item.used.toLocaleString()} ${item.unit}`}
              </p>
              {item.unit === 'CNY' && (
                <p className="text-xs text-muted-foreground">
                  预算使用 {(item.percentage ?? 0).toFixed(1)}%
                </p>
              )}
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}
