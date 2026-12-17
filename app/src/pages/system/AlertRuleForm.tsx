import PermissionButton from '@/components/PermissionButton';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import type { AlertRuleInput } from '@/services/types/system';
import { Plus, Save, X } from 'lucide-react';
import useAlerts from './useAlerts';

export default function AlertRuleForm({ vm }: { vm: ReturnType<typeof useAlerts> }) {
  const {
    validationError,
    rule,
    setRule,
    save,
    editingId,
    cancelEdit,
    agents,
    agentsFailed,
    loadAgents,
  } = vm;
  return (
    <Card>
      <CardHeader>
        <CardTitle>{editingId === null ? '新建规则' : '编辑规则'}</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-2 md:grid-cols-4">
        {validationError && (
          <p role="alert" className="text-sm text-destructive md:col-span-4">
            {validationError}
          </p>
        )}
        {agentsFailed && (
          <p role="status" className="md:col-span-4">
            Agent 列表加载失败，现有规则仍可管理。
            <Button variant="link" onClick={() => void loadAgents()}>
              重试
            </Button>
          </p>
        )}
        <label className="space-y-1 text-sm">
          规则名称
          <Input
            aria-label="规则名称"
            placeholder="规则名称"
            value={rule.name}
            onChange={(e) => setRule({ ...rule, name: e.target.value })}
          />
        </label>
        <label className="space-y-1 text-sm">
          指标
          <select
            aria-label="指标"
            className="rounded border bg-background p-2"
            value={rule.metric}
            onChange={(e) =>
              setRule({ ...rule, metric: e.target.value as AlertRuleInput['metric'] })
            }
          >
            <option value="error_rate">模型失败率（%）</option>
            <option value="avg_latency_ms">平均延迟（ms）</option>
            <option value="cost_daily">当日费用（CNY）</option>
            <option value="dislike_rate">点踩率（%）</option>
            <option value="document_failed">文档失败数</option>
          </select>
        </label>
        <label className="space-y-1 text-sm">
          比较方式
          <select
            aria-label="比较方式"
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
        </label>
        <label className="space-y-1 text-sm">
          阈值
          <Input
            aria-label="阈值"
            type="number"
            placeholder="阈值"
            value={rule.threshold}
            onChange={(e) =>
              setRule({ ...rule, threshold: e.target.value === '' ? '' : Number(e.target.value) })
            }
          />
        </label>
        <label className="space-y-1 text-sm">
          Agent 范围
          <select
            aria-label="Agent 范围"
            className="rounded border bg-background p-2"
            value={rule.scope_agent_id ?? ''}
            onChange={(e) =>
              setRule({ ...rule, scope_agent_id: e.target.value ? Number(e.target.value) : null })
            }
          >
            <option value="">全部 Agent</option>
            {rule.scope_agent_id !== null &&
              !agents.some((agent) => agent.id === rule.scope_agent_id) && (
                <option value={rule.scope_agent_id}>Agent #{rule.scope_agent_id}</option>
              )}
            {agents.map((agent) => (
              <option key={agent.id} value={agent.id}>
                {agent.name}
              </option>
            ))}
          </select>
        </label>
        <label className="space-y-1 text-sm">
          统计窗口（分钟）
          <Input
            aria-label="统计窗口（分钟）"
            type="number"
            min={5}
            max={1440}
            value={rule.window_minutes}
            onChange={(e) => setRule({ ...rule, window_minutes: Number(e.target.value) })}
          />
        </label>
        <label className="space-y-1 text-sm">
          最小样本数
          <Input
            aria-label="最小样本数"
            type="number"
            min={1}
            value={rule.min_samples}
            onChange={(e) => setRule({ ...rule, min_samples: Number(e.target.value) })}
          />
        </label>
        <label className="space-y-1 text-sm">
          冷却时间（分钟）
          <Input
            aria-label="冷却时间（分钟）"
            type="number"
            min={1}
            max={10080}
            value={rule.cooldown_minutes}
            onChange={(e) => setRule({ ...rule, cooldown_minutes: Number(e.target.value) })}
          />
        </label>
        <label className="space-y-1 text-sm">
          严重级别
          <select
            aria-label="严重级别"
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
        </label>
        <p className="text-xs text-muted-foreground md:col-span-4">
          当日费用仅统计 CNY，按北京时间统计，不换汇且不受最小样本数限制；文档失败数的 Agent
          范围限定为该 Agent 当前关联的知识库。
        </p>
        <PermissionButton
          code="alert:manage"
          onClick={() => void save()}
          disabled={!rule.name.trim()}
        >
          {editingId === null ? (
            <Plus className="mr-2 h-4 w-4" />
          ) : (
            <Save className="mr-2 h-4 w-4" />
          )}
          {editingId === null ? '创建规则' : '保存规则'}
        </PermissionButton>
        {editingId !== null && (
          <Button variant="outline" onClick={cancelEdit}>
            <X className="mr-2 h-4 w-4" />
            取消编辑
          </Button>
        )}
      </CardContent>
    </Card>
  );
}
