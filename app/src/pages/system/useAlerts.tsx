import { useLoadError } from '@/hooks/loadError';
import { alertRuleSchema } from '@/lib/schemas';
import { apiAgentService, type AgentRead } from '@/services/api/agent';
import { apiSystemService } from '@/services/api/system';
import { formatMoney } from '@/services/types/analytics';
import type { AlertRuleInput, BackendAlertEvent, BackendAlertRule } from '@/services/types/system';
import { useCallback, useEffect, useRef, useState } from 'react';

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

export default function useAlerts() {
  const reportLoadError = useLoadError();
  const [rules, setRules] = useState<BackendAlertRule[]>([]);
  const [events, setEvents] = useState<BackendAlertEvent[]>([]);
  const [eventPage, setEventPage] = useState(1);
  const [eventTotal, setEventTotal] = useState(0);
  const [rule, setRule] = useState<AlertRuleInput>(emptyRule());
  const [editingId, setEditingId] = useState<number | null>(null);
  const [agents, setAgents] = useState<AgentRead[]>([]);
  const [agentsFailed, setAgentsFailed] = useState(false);
  const [test, setTest] = useState<Record<number, string>>({});
  const [validationError, setValidationError] = useState('');
  const requestId = useRef(0);

  const load = useCallback(async () => {
    const current = ++requestId.current;
    try {
      const [r, e] = await Promise.all([
        apiSystemService.getAlertRules(),
        apiSystemService.getAlertEvents({ page: eventPage, page_size: 20 }),
      ]);
      if (current !== requestId.current) return;
      setRules(r);
      setEvents(e.items);
      setEventTotal(e.total);
    } catch {
      if (current === requestId.current) reportLoadError();
    }
  }, [eventPage, reportLoadError]);

  const latestLoad = useRef(load);
  useEffect(() => {
    latestLoad.current = load;
    void load();
  }, [load]);
  const loadAgents = useCallback(async () => {
    setAgentsFailed(false);
    try {
      const all: AgentRead[] = [];
      for (let page = 1; ; page++) {
        const result = await apiAgentService.getAgents({ page, page_size: 100 });
        all.push(...result.items);
        if (all.length >= result.total || !result.items.length) break;
      }
      setAgents(all);
    } catch {
      setAgentsFailed(true);
    }
  }, []);
  useEffect(() => {
    void loadAgents();
  }, [loadAgents]);

  const cancelEdit = () => {
    setEditingId(null);
    setRule(emptyRule());
    setValidationError('');
  };
  const save = async () => {
    const payload = { ...rule, threshold: Number(rule.threshold) };
    const validation = alertRuleSchema.safeParse(payload);
    if (!validation.success) {
      setValidationError(validation.error.issues[0]?.message || '请检查告警规则');
      return;
    }
    setValidationError('');
    try {
      if (editingId === null) await apiSystemService.createAlertRule(payload);
      else await apiSystemService.updateAlertRule(editingId, payload);
      cancelEdit();
      await latestLoad.current();
    } catch {
      // API 客户端已显示具体错误。
    }
  };
  const edit = (item: BackendAlertRule) => {
    setEditingId(item.id);
    setRule({ ...item, threshold: Number(item.threshold) });
    setValidationError('');
  };
  const runTest = async (id: number) => {
    try {
      const result = await apiSystemService.testAlertRule(id);
      const currency =
        result.currency ??
        (rules.find((item) => item.id === id)?.metric === 'cost_daily' ? 'CNY' : undefined);
      const value = currency ? formatMoney(result.metric_value, currency) : result.metric_value;
      setTest((x) => ({
        ...x,
        [id]: `当前值 ${value}，样本 ${result.samples}，${result.would_fire ? '满足触发条件' : '未达到触发条件'}`,
      }));
    } catch {
      /* API 客户端已显示具体错误。 */
    }
  };
  const toggleRule = async (item: BackendAlertRule) => {
    try {
      await apiSystemService.updateAlertRule(item.id, {
        ...item,
        threshold: Number(item.threshold),
        enabled: !item.enabled,
      });
      await latestLoad.current();
    } catch {
      /* API 客户端已显示具体错误。 */
    }
  };
  const deleteRule = async (id: number) => {
    try {
      await apiSystemService.deleteAlertRule(id);
      await latestLoad.current();
    } catch {
      /* API 客户端已显示具体错误。 */
    }
  };
  const changeEventPage = (page: number) => setEventPage(page);
  const acknowledge = async (id: number) => {
    try {
      await apiSystemService.acknowledgeAlert(id);
      await latestLoad.current();
    } catch {
      /* API 客户端已显示具体错误。 */
    }
  };
  const resolve = async (id: number) => {
    try {
      await apiSystemService.resolveAlert(id);
      await latestLoad.current();
    } catch {
      /* API 客户端已显示具体错误。 */
    }
  };

  return {
    rules,
    events,
    eventPage,
    eventTotal,
    rule,
    setRule,
    editingId,
    agents,
    agentsFailed,
    test,
    validationError,
    load,
    loadAgents,
    save,
    edit,
    cancelEdit,
    runTest,
    toggleRule,
    deleteRule,
    changeEventPage,
    acknowledge,
    resolve,
  };
}
