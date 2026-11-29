import PermissionButton from '@/components/PermissionButton';
import { useCallback, useEffect, useState } from 'react';
import { Plus, Play, Trash2 } from 'lucide-react';
import { Input } from '@/components/ui/input';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { apiSystemService } from '@/services/api/system';
import type { BackendAlertEvent, BackendAlertRule, AlertRuleInput } from '@/services/types/system';
import { alertRuleSchema } from '@/lib/schemas';

const emptyRule = (): AlertRuleInput => ({
  name: '',
  metric: 'error_rate',
  scope_agent_id: null,
  operator: 'gt',
  threshold: 20,
  window_minutes: 30,
  min_samples: 10,
  severity: 'warning',
  enabled: true,
  cooldown_minutes: 60,
});
export default function SystemAlerts() {
  const [rules, setRules] = useState<BackendAlertRule[]>([]);
  const [events, setEvents] = useState<BackendAlertEvent[]>([]);
  const [rule, setRule] = useState<AlertRuleInput>(emptyRule());
  const [test, setTest] = useState<Record<number, string>>({});
  const [validationError, setValidationError] = useState('');
  const load = useCallback(async () => {
    try {
      const [r, e] = await Promise.all([
        apiSystemService.getAlertRules(),
        apiSystemService.getAlertEvents({ page: 1, page_size: 100 }),
      ]);
      setRules(r);
      setEvents(e.items);
    } catch (error) {
      console.error('加载告警失败', error);
    }
  }, []);
  useEffect(() => {
    let active = true;
    Promise.all([
      apiSystemService.getAlertRules(),
      apiSystemService.getAlertEvents({ page: 1, page_size: 100 }),
    ])
      .then(([r, e]) => {
        if (active) {
          setRules(r);
          setEvents(e.items);
        }
      })
      .catch((error) => console.error('加载告警失败', error));
    return () => {
      active = false;
    };
  }, []);
  const create = async () => {
    const validation = alertRuleSchema.safeParse({ ...rule, threshold: Number(rule.threshold) });
    if (!validation.success) {
      setValidationError(validation.error.issues[0]?.message || '请检查告警规则');
      return;
    }
    setValidationError('');
    try {
      await apiSystemService.createAlertRule(rule);
      setRule(emptyRule());
      await load();
    } catch (error) {
      alert(error instanceof Error ? error.message : '保存规则失败');
    }
  };
  const runTest = async (id: number) => {
    try {
      const result = await apiSystemService.testAlertRule(id);
      setTest((x) => ({
        ...x,
        [id]: `当前值 ${result.metric_value}，样本 ${result.samples}，${result.would_fire ? '满足触发条件' : '未达到触发条件'}`,
      }));
    } catch (error) {
      console.error(error);
    }
  };
  const toggleRule = async (item: BackendAlertRule) => {
    try {
      await apiSystemService.updateAlertRule(item.id, {
        ...item,
        threshold: Number(item.threshold),
        enabled: !item.enabled,
      });
      await load();
    } catch (error) {
      alert(error instanceof Error ? error.message : '更新规则失败');
    }
  };
  return (
    <div className="space-y-6 p-6">
      <div>
        <h1 className="text-3xl font-bold">告警规则</h1>
        <p className="text-muted-foreground">
          后台每 5 分钟评估启用规则；通知渠道可在后续扩展邮件或企业微信。
        </p>
      </div>
      <Tabs defaultValue="events">
        <TabsList>
          <TabsTrigger value="events">告警事件</TabsTrigger>
          <TabsTrigger value="rules">告警规则</TabsTrigger>
        </TabsList>
        <TabsContent value="events">
          <div className="grid gap-3">
            {events.map((item) => (
              <Card key={item.id}>
                <CardHeader>
                  <div className="flex justify-between">
                    <CardTitle className="text-base">{item.rule_name}</CardTitle>
                    <Badge>
                      {item.severity} · {item.status}
                    </Badge>
                  </div>
                </CardHeader>
                <CardContent>
                  <p>{item.message}</p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {new Date(item.created_at).toLocaleString('zh-CN')}
                  </p>
                  <div className="mt-3 flex gap-2">
                    {item.status === 'firing' && (
                      <PermissionButton
                        code="alert:manage"
                        size="sm"
                        onClick={() => void apiSystemService.acknowledgeAlert(item.id).then(load)}
                      >
                        确认
                      </PermissionButton>
                    )}
                    {item.status !== 'resolved' && (
                      <PermissionButton
                        code="alert:manage"
                        size="sm"
                        variant="outline"
                        onClick={() => void apiSystemService.resolveAlert(item.id).then(load)}
                      >
                        解决
                      </PermissionButton>
                    )}
                  </div>
                </CardContent>
              </Card>
            ))}
            {events.length === 0 && (
              <p className="p-8 text-center text-muted-foreground">暂无告警事件</p>
            )}
          </div>
        </TabsContent>
        <TabsContent value="rules" className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle>新建规则</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-2 md:grid-cols-4">
              {validationError && (
                <p role="alert" className="text-sm text-destructive md:col-span-4">
                  {validationError}
                </p>
              )}
              <Input
                placeholder="规则名称"
                value={rule.name}
                onChange={(e) => setRule({ ...rule, name: e.target.value })}
              />
              <select
                className="rounded border bg-background p-2"
                value={rule.metric}
                onChange={(e) => setRule({ ...rule, metric: e.target.value })}
              >
                <option value="error_rate">模型失败率（%）</option>
                <option value="avg_latency_ms">平均延迟（ms）</option>
                <option value="cost_daily">当日费用</option>
                <option value="dislike_rate">点踩率（%）</option>
                <option value="document_failed">文档失败数</option>
              </select>
              <select
                className="rounded border bg-background p-2"
                value={rule.operator}
                onChange={(e) =>
                  setRule({ ...rule, operator: e.target.value as AlertRuleInput['operator'] })
                }
              >
                <option value="gt">大于</option>
                <option value="gte">大于等于</option>
                <option value="lt">小于</option>
                <option value="lte">小于等于</option>
              </select>
              <Input
                type="number"
                placeholder="阈值"
                value={rule.threshold}
                onChange={(e) => setRule({ ...rule, threshold: Number(e.target.value) })}
              />
              <Input
                type="number"
                min={5}
                max={1440}
                value={rule.window_minutes}
                onChange={(e) => setRule({ ...rule, window_minutes: Number(e.target.value) })}
              />
              <Input
                type="number"
                min={1}
                value={rule.min_samples}
                onChange={(e) => setRule({ ...rule, min_samples: Number(e.target.value) })}
              />
              <select
                className="rounded border bg-background p-2"
                value={rule.severity}
                onChange={(e) =>
                  setRule({ ...rule, severity: e.target.value as AlertRuleInput['severity'] })
                }
              >
                <option value="info">提示</option>
                <option value="warning">警告</option>
                <option value="critical">严重</option>
              </select>
              <PermissionButton code="alert:manage" onClick={create} disabled={!rule.name.trim()}>
                <Plus className="mr-2 h-4 w-4" />
                创建规则
              </PermissionButton>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>已配置规则</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              {rules.map((item) => (
                <div
                  className="flex flex-wrap items-center justify-between gap-2 border-b pb-3"
                  key={item.id}
                >
                  <div>
                    <div className="font-medium">{item.name}</div>
                    <div className="text-sm text-muted-foreground">
                      {item.metric} {item.operator} {item.threshold} · {item.window_minutes} 分钟 ·
                      至少 {item.min_samples} 个样本 · {item.enabled ? '启用' : '停用'}
                    </div>
                    {test[item.id] && <p className="text-xs">{test[item.id]}</p>}
                  </div>
                  <div className="flex gap-2">
                    <PermissionButton
                      code="alert:manage"
                      size="sm"
                      variant="outline"
                      onClick={() => void runTest(item.id)}
                    >
                      <Play className="mr-1 h-3 w-3" />
                      测试
                    </PermissionButton>
                    <PermissionButton
                      code="alert:manage"
                      size="sm"
                      variant="outline"
                      onClick={() => void toggleRule(item)}
                    >
                      {item.enabled ? '停用' : '启用'}
                    </PermissionButton>
                    <PermissionButton
                      code="alert:manage"
                      size="sm"
                      variant="destructive"
                      onClick={() => void apiSystemService.deleteAlertRule(item.id).then(load)}
                    >
                      <Trash2 className="h-3 w-3" />
                    </PermissionButton>
                  </div>
                </div>
              ))}
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  );
}
