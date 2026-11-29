import ListState from '@/components/ListState';
import Pagination from '@/components/Pagination';
import PermissionButton from '@/components/PermissionButton';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Table, TableBody, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { apiKeySchema } from '@/lib/schemas';
import { apiAgentService, type AgentRead } from '@/services/api/agent';
import { apiSystemService } from '@/services/api/system';
import type { ApiKey, CreatedApiKey } from '@/services/types/system';
import { useCallback, useEffect, useState } from 'react';
import ApiKeyRow from './ApiKeyRow';

export default function ApiKeys() {
  const [items, setItems] = useState<ApiKey[]>([]);
  const [agentFailed, setAgentFailed] = useState(false);
  const [agents, setAgents] = useState<AgentRead[]>([]);
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [name, setName] = useState('');
  const [ids, setIds] = useState<string[]>([]);
  const [rate, setRate] = useState(60);
  const [expires, setExpires] = useState('');
  const [created, setCreated] = useState<CreatedApiKey | null>(null);
  const [error, setError] = useState('');
  const load = useCallback(async () => {
    setLoading(true);
    setFailed(false);
    try {
      const result = await apiSystemService.getApiKeys({ page, page_size: 20 });
      setItems(result.items);
      setTotal(result.total);
    } catch {
      setFailed(true);
    } finally {
      setLoading(false);
    }
  }, [page]);
  useEffect(() => {
    void load();
  }, [load]);
  const loadAgents = useCallback(async () => {
    setAgentFailed(false);
    try {
      const all: AgentRead[] = [];
      let p = 1;
      while (true) {
        const result = await apiAgentService.getAgents({ page: p, page_size: 100 });
        all.push(...result.items);
        if (all.length >= result.total || !result.items.length) break;
        p++;
      }
      setAgents(all);
    } catch {
      setAgentFailed(true);
    }
  }, []);
  useEffect(() => {
    void loadAgents();
  }, [loadAgents]);
  const create = async () => {
    const payload = {
      name,
      agent_ids: ids.map(Number),
      rate_limit_per_minute: rate,
      expires_in_days: expires ? Number(expires) : null,
    };
    const validation = apiKeySchema.safeParse(payload);
    if (!validation.success) {
      setError(validation.error.issues[0]?.message || '配置无效');
      return;
    }
    setError('');
    try {
      setCreated(await apiSystemService.createApiKey(payload));
      setName('');
      setIds([]);
      await load();
    } catch {
      /* 接口已提示。 */
    }
  };
  const names = new Map(agents.map((agent) => [agent.id, agent.name]));
  return (
    <div className="space-y-6 p-6">
      <h1 className="text-3xl font-bold">API Key 管理</h1>
      {agentFailed && (
        <p role="status">
          Agent名称加载失败，现有Key仍可管理。
          <Button variant="link" onClick={() => void loadAgents()}>
            重试名称加载
          </Button>
        </p>
      )}
      <Card>
        <CardHeader>
          <CardTitle>创建 API Key</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-3 md:grid-cols-4">
          {error && <p role="alert">{error}</p>}
          <Input placeholder="用途说明" value={name} onChange={(e) => setName(e.target.value)} />
          <label>
            Agent 范围（留空表示全部）
            <select
              aria-label="Agent范围"
              multiple
              value={ids}
              onChange={(e) => setIds(Array.from(e.target.selectedOptions, (o) => o.value))}
            >
              {agents.map((agent) => (
                <option key={agent.id} value={agent.id}>
                  {agent.name}
                </option>
              ))}
            </select>
          </label>
          <Input
            aria-label="新Key每分钟限额"
            type="number"
            min={1}
            max={10000}
            value={rate}
            onChange={(e) => setRate(Number(e.target.value))}
          />
          <Input
            placeholder="有效天数（可选）"
            type="number"
            min={1}
            value={expires}
            onChange={(e) => setExpires(e.target.value)}
          />
          <PermissionButton
            code="apikey:create"
            onClick={() => void create()}
            disabled={!name.trim()}
          >
            创建
          </PermissionButton>
        </CardContent>
      </Card>
      {created && (
        <Card>
          <CardHeader>
            <CardTitle>请立即复制完整 Key</CardTitle>
          </CardHeader>
          <CardContent>
            <Input readOnly value={created.key} />
            <Button onClick={() => void navigator.clipboard.writeText(created.key)}>复制</Button>
            <Button onClick={() => setCreated(null)}>关闭</Button>
          </CardContent>
        </Card>
      )}
      <Card>
        <CardHeader>
          <CardTitle>已创建的 Key</CardTitle>
        </CardHeader>
        <CardContent>
          {loading || failed || !items.length ? (
            <ListState
              state={loading ? 'loading' : failed ? 'error' : 'empty'}
              onRetry={() => {
                void load();
                void loadAgents();
              }}
            />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  {['名称', '前缀', 'Agent范围', '限流', '状态', '过期时间', '调用数', '操作'].map(
                    (label) => (
                      <TableHead key={label}>{label}</TableHead>
                    ),
                  )}
                </TableRow>
              </TableHeader>
              <TableBody>
                {items.map((item) => (
                  <ApiKeyRow key={item.id} item={item} names={names} onSaved={load} />
                ))}
              </TableBody>
            </Table>
          )}
          <Pagination page={page} total={total} pageSize={20} onChange={setPage} />
        </CardContent>
      </Card>
    </div>
  );
}
