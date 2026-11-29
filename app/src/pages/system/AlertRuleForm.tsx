import PermissionButton from '@/components/PermissionButton';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import type { AlertRuleInput } from '@/services/types/system';
import { Plus } from 'lucide-react';
import useAlerts from './useAlerts';

export default function AlertRuleForm({ vm }: { vm: ReturnType<typeof useAlerts> }) {
  const { validationError, rule, setRule, create } = vm;
  return (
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
  );
}
