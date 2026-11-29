import PermissionButton from '@/components/PermissionButton';
import { useEffect, useState } from 'react';
import { Copy, Plus, Trash2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { apiSystemService } from '@/services/api/system';
import type { ApiKey, CreatedApiKey } from '@/services/types/system';
import { apiKeySchema } from '@/lib/schemas';

export default function SystemApiKeys() {
  const [items, setItems] = useState<ApiKey[]>([]);
  const [name, setName] = useState('');
  const [agentIds, setAgentIds] = useState('');
  const [rate, setRate] = useState(60);
  const [expires, setExpires] = useState('');
  const [created, setCreated] = useState<CreatedApiKey | null>(null);
  const [loading, setLoading] = useState(true);
  const [validationError, setValidationError] = useState('');
  const load = async () => {
    try {
      const result = await apiSystemService.getApiKeys({ page: 1, page_size: 100 });
      setItems(result.items);
    } catch (e) {
      console.error('加载 API Key 失败', e);
    } finally {
      setLoading(false);
    }
  };
  useEffect(() => {
    void load();
  }, []);
  const create = async () => {
    const payload = {
      name,
      agent_ids: agentIds
        .split(',')
        .map((x) => Number(x.trim()))
        .filter(Boolean),
      rate_limit_per_minute: rate,
      expires_in_days: expires ? Number(expires) : null,
    };
    const validation = apiKeySchema.safeParse(payload);
    if (!validation.success) {
      setValidationError(validation.error.issues[0]?.message || '请检查 API Key 配置');
      return;
    }
    setValidationError('');
    try {
      const result = await apiSystemService.createApiKey(payload);
      setCreated(result);
      setName('');
      setAgentIds('');
      await load();
    } catch (e) {
      alert(e instanceof Error ? e.message : '创建失败');
    }
  };
  const remove = async (id: number) => {
    if (!window.confirm('删除后使用此 Key 的调用将立即失效。确认删除？')) return;
    try {
      await apiSystemService.deleteApiKey(id);
      await load();
    } catch (e) {
      alert(e instanceof Error ? e.message : '删除失败');
    }
  };
  return (
    <div className="space-y-6 p-6">
      <div>
        <h1 className="text-3xl font-bold">API Key 管理</h1>
        <p className="text-muted-foreground">为外部系统配置 Agent 调用凭证</p>
      </div>
      <Card>
        <CardHeader>
          <CardTitle>创建 API Key</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-3 md:grid-cols-4">
          {validationError && (
            <p role="alert" className="text-sm text-destructive md:col-span-4">
              {validationError}
            </p>
          )}
          <Input placeholder="用途说明" value={name} onChange={(e) => setName(e.target.value)} />
          <Input
            placeholder="Agent ID（逗号分隔，留空表示全部）"
            value={agentIds}
            onChange={(e) => setAgentIds(e.target.value)}
          />
          <Input
            type="number"
            min={1}
            max={10000}
            value={rate}
            onChange={(e) => setRate(Number(e.target.value))}
          />
          <div className="flex gap-2">
            <Input
              type="number"
              min={1}
              placeholder="有效天数（可选）"
              value={expires}
              onChange={(e) => setExpires(e.target.value)}
            />
            <PermissionButton code="apikey:create" onClick={create} disabled={!name.trim()}>
              <Plus className="mr-1 h-4 w-4" />
              创建
            </PermissionButton>
          </div>
        </CardContent>
      </Card>
      {created && (
        <Card className="border-primary">
          <CardHeader>
            <CardTitle>请立即复制完整 Key</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <p className="text-sm text-muted-foreground">关闭或离开页面后无法再次查看完整 Key。</p>
            <div className="flex gap-2">
              <Input readOnly value={created.key} />
              <Button
                variant="outline"
                onClick={() => void navigator.clipboard.writeText(created.key)}
              >
                <Copy className="mr-2 h-4 w-4" />
                复制
              </Button>
              <Button variant="ghost" onClick={() => setCreated(null)}>
                关闭
              </Button>
            </div>
          </CardContent>
        </Card>
      )}
      <Card>
        <CardHeader>
          <CardTitle>已创建的 Key</CardTitle>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>名称</TableHead>
                <TableHead>前缀</TableHead>
                <TableHead>Agent 范围</TableHead>
                <TableHead>限流</TableHead>
                <TableHead>状态</TableHead>
                <TableHead>调用数</TableHead>
                <TableHead>操作</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {loading ? (
                <TableRow>
                  <TableCell colSpan={7}>加载中...</TableCell>
                </TableRow>
              ) : (
                items.map((item) => (
                  <TableRow key={item.id}>
                    <TableCell>{item.name}</TableCell>
                    <TableCell className="font-mono">{item.key_prefix}…</TableCell>
                    <TableCell>
                      {item.agent_ids.length ? item.agent_ids.join(', ') : '全部已启动 Agent'}
                    </TableCell>
                    <TableCell>{item.rate_limit_per_minute}/分钟</TableCell>
                    <TableCell>
                      <Badge variant={item.status === 'active' ? 'default' : 'secondary'}>
                        {item.status}
                      </Badge>
                    </TableCell>
                    <TableCell>{item.usage_count}</TableCell>
                    <TableCell>
                      <PermissionButton
                        code="apikey:delete"
                        size="sm"
                        variant="destructive"
                        onClick={() => void remove(item.id)}
                      >
                        <Trash2 className="h-4 w-4" />
                      </PermissionButton>
                    </TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  );
}
