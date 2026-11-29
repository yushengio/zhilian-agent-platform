import { useLoadError } from '@/hooks/loadError';
import { alertRuleSchema } from '@/lib/schemas';
import { apiSystemService } from '@/services/api/system';
import type { AlertRuleInput, BackendAlertEvent, BackendAlertRule } from '@/services/types/system';
import { useCallback, useEffect, useState } from 'react';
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
    } catch {
      reportLoadError();
    }
  }, [reportLoadError]);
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
      .catch(() => reportLoadError());
    return () => {
      active = false;
    };
  }, [reportLoadError]);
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
    } catch {
      void 0;
    }
  };
  const runTest = async (id: number) => {
    try {
      const result = await apiSystemService.testAlertRule(id);
      setTest((x) => ({
        ...x,
        [id]: `当前值 ${result.metric_value}，样本 ${result.samples}，${result.would_fire ? '满足触发条件' : '未达到触发条件'}`,
      }));
    } catch {
      void 0;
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
    } catch {
      void 0;
    }
  };
  return {
    rules,
    setRules,
    events,
    setEvents,
    rule,
    setRule,
    test,
    setTest,
    validationError,
    setValidationError,
    load,
    create,
    runTest,
    toggleRule,
  };
}
