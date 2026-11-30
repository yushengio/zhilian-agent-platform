import { useLoadError } from '@/hooks/loadError';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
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
import type { EvaluationStats } from '@/services/types/analytics';
import TrendChart from '@/components/charts/TrendChart';
import StatCard from '@/components/charts/StatCard';

export default function AnalyticsEvaluation() {
  const reportLoadError = useLoadError();
  const [stats, setStats] = useState<EvaluationStats | null>(null);
  const [period, setPeriod] = useState('30d');
  const [agent, setAgent] = useState('');
  const [model, setModel] = useState('');
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let active = true;
    analyticsService
      .getEvaluationStats({
        period,
        agent_id: agent ? Number(agent) : undefined,
        model_id: model ? Number(model) : undefined,
      })
      .then((data) => active && setStats(data))
      .catch(() => reportLoadError())
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [period, agent, model, reportLoadError]);
  return (
    <div className="space-y-6 p-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-3xl font-bold">效果评估</h1>
          <p className="mt-1 text-muted-foreground">根据用户反馈与对话状态统计</p>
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
        </div>
      </div>
      {loading || !stats ? (
        <div className="p-10 text-center text-muted-foreground">加载中...</div>
      ) : (
        <>
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            <StatCard title="有效反馈" value={stats.overview.feedback_count} />
            <StatCard title="点赞率" value={`${(stats.overview.like_rate * 100).toFixed(1)}%`} />
            <StatCard
              title="标注覆盖率"
              value={`${(stats.overview.annotation_coverage * 100).toFixed(1)}%`}
            />
            <StatCard title="错误率" value={`${(stats.overview.error_rate * 100).toFixed(1)}%`} />
          </div>
          <Card>
            <CardHeader>
              <CardTitle>每日点赞率</CardTitle>
            </CardHeader>
            <CardContent>
              <TrendChart
                data={stats.daily.map((item) => ({ ...item }))}
                series={[{ name: '点赞率', key: 'like_rate' }]}
              />
            </CardContent>
          </Card>
          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle>Agent 反馈与错误率</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                {stats.by_agent.map((item) => (
                  <div key={item.agent_id} className="flex justify-between border-b pb-2 text-sm">
                    <span>
                      {item.agent_name}
                      {item.needs_attention && (
                        <span className="ml-2 text-destructive">需要关注</span>
                      )}
                    </span>
                    <span>
                      {item.feedback_count} 条反馈 · 点赞 {(item.like_rate * 100).toFixed(1)}% ·
                      错误 {(item.error_rate * 100).toFixed(1)}%
                    </span>
                  </div>
                ))}
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>常用标签</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                {stats.top_tags.map((item) => (
                  <div key={item.tag} className="flex justify-between text-sm">
                    <span>{item.tag}</span>
                    <span>{item.count}</span>
                  </div>
                ))}
              </CardContent>
            </Card>
          </div>
          <Card>
            <CardHeader>
              <CardTitle>最近点踩</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              {stats.recent_dislikes.map((item) => (
                <Link
                  key={item.message_id}
                  to={`/conversations/${item.conversation_id}`}
                  className="block rounded border p-3 text-sm hover:bg-muted"
                >
                  <div className="font-medium">
                    {item.agent_name} · 对话 #{item.conversation_id}
                  </div>
                  <p className="mt-1">{item.comment || '未填写原因'}</p>
                  <p className="mt-1 text-muted-foreground">{item.content_preview}</p>
                </Link>
              ))}
              {stats.recent_dislikes.length === 0 && (
                <p className="text-sm text-muted-foreground">暂无点踩记录</p>
              )}
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
