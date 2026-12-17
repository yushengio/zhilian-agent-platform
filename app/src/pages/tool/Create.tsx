import { useEffect, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { apiToolService, type ToolRead } from '@/services/api/tool';
import { usePermission } from '@/hooks/usePermission';
import { toolSchema } from '@/lib/schemas';
import { datasourceService, type Datasource } from '@/services/api/datasource';

const initialConfig = {
  method: 'GET',
  url: '',
  headers: {},
  timeout: 10000,
  body_template: null,
  max_response_chars: 4000,
};
const initialParameters = { type: 'object', properties: {}, required: [] };
const formatJson = (value: unknown) => JSON.stringify(value, null, 2);
function normalizedOrigin(value: unknown): string {
  const url = new URL(String(value));
  url.hostname = url.hostname.replace(/\.$/, '');
  return url.origin;
}
function parseObject(value: string, field: string): Record<string, unknown> {
  const parsed: unknown = JSON.parse(value);
  if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
    throw new Error(`${field}必须是 JSON 对象`);
  }
  return parsed as Record<string, unknown>;
}
const makeFunctionName = (name: string) =>
  name
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .slice(0, 64) || 'tool';

export default function ToolCreate() {
  const { id } = useParams<{ id: string }>();
  const editing = id !== undefined;
  const allowed = usePermission(editing ? 'tool:update' : 'tool:create');
  const navigate = useNavigate();
  const [toolType, setToolType] = useState('http_api');
  const [datasources, setDatasources] = useState<Datasource[]>([]);
  const [sourceError, setSourceError] = useState('');
  const [original, setOriginal] = useState<ToolRead | null>(null);
  const [loadedId, setLoadedId] = useState<string | null>(null);
  const [loading, setLoading] = useState(editing);
  const [saving, setSaving] = useState(false);
  const [loadError, setLoadError] = useState('');
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [functionName, setFunctionName] = useState('');
  const [functionDescription, setFunctionDescription] = useState('');
  const [functionTouched, setFunctionTouched] = useState(false);
  const [configText, setConfigText] = useState(formatJson(initialConfig));
  const [parametersText, setParametersText] = useState(formatJson(initialParameters));
  const routeGeneration = useRef(0);
  const pendingSave = useRef<object | null>(null);

  useEffect(() => {
    let active = true;
    routeGeneration.current += 1;
    pendingSave.current = null;
    setSaving(false);
    setOriginal(null);
    setLoadedId(null);
    setLoadError('');
    setError('');
    if (!editing) {
      setToolType('http_api');
      setName('');
      setDescription('');
      setFunctionName('');
      setFunctionDescription('');
      setFunctionTouched(false);
      setConfigText(formatJson(initialConfig));
      setParametersText(formatJson(initialParameters));
      setLoading(false);
    } else if (allowed) {
      setLoading(true);
      const toolId = Number(id);
      if (!Number.isSafeInteger(toolId) || toolId <= 0) {
        setLoadError('工具不存在');
        setLoading(false);
      } else {
        apiToolService
          .getTool(toolId)
          .then((tool) => {
            if (!active) return;
            setOriginal(tool);
            setToolType(tool.type);
            setLoadedId(id);
            setName(tool.name);
            setDescription(tool.description ?? '');
            setFunctionName(String(tool.function_definition?.name ?? ''));
            setFunctionDescription(String(tool.function_definition?.description ?? ''));
            setFunctionTouched(true);
            setConfigText(formatJson(tool.config ?? initialConfig));
            setParametersText(
              formatJson(tool.function_definition?.parameters ?? initialParameters),
            );
          })
          .catch((reason) => {
            if (active) setLoadError(reason instanceof Error ? reason.message : '工具加载失败');
          })
          .finally(() => {
            if (active) setLoading(false);
          });
      }
    }
    return () => {
      active = false;
      routeGeneration.current += 1;
      pendingSave.current = null;
    };
  }, [id, editing, allowed, retry]);

  useEffect(() => {
    if (toolType !== 'db_query') return;
    let active = true;
    const load = async () => {
      const all: Datasource[] = [];
      let page = 1,
        total = Infinity;
      while (all.length < total) {
        const result = await datasourceService.list(page++, 100);
        all.push(...result.items);
        total = result.total;
        if (!result.items.length) break;
      }
      if (active) {
        setDatasources(all);
        setSourceError('');
      }
    };
    void load().catch(() => {
      if (active) setSourceError('数据源加载失败，请前往数据源管理检查权限与配置。');
    });
    return () => {
      active = false;
    };
  }, [toolType]);
  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!allowed || pendingSave.current || (editing && (!original || loadedId !== id || loading)))
      return;
    if (original?.type === 'builtin') return;
    const generation = routeGeneration.current;
    const request = {};
    // 同步占位阻止同一次渲染内重复提交；每次路由加载创建独立代际。
    pendingSave.current = request;
    const isCurrent = () =>
      routeGeneration.current === generation && pendingSave.current === request;
    setError('');
    try {
      const parameters = parseObject(parametersText, '参数');
      if (parameters.type !== 'object') throw new Error('参数 JSON Schema 的 type 必须为 object');
      const config = parseObject(configText, toolType === 'db_query' ? '数据库配置' : 'HTTP 配置');
      if (toolType === 'db_query') {
        if (!Number.isInteger(config.datasource_id) || Number(config.datasource_id) <= 0)
          throw new Error('请选择数据源');
        if (typeof config.sql !== 'string' || !/^\s*(SELECT|WITH)\b/i.test(config.sql))
          throw new Error('SQL 必须是 SELECT 或 WITH SELECT');
        if (
          !Number.isInteger(config.max_rows) ||
          Number(config.max_rows) < 1 ||
          Number(config.max_rows) > 1000
        )
          throw new Error('max_rows 必须为 1–1000');
        if (
          !Number.isInteger(config.timeout) ||
          Number(config.timeout) < 1000 ||
          Number(config.timeout) > 30000
        )
          throw new Error('超时必须为 1000–30000 毫秒');
      }
      const validation = toolSchema.safeParse({
        name,
        function_name: functionName,
        description,
        parameters,
      });
      if (!validation.success)
        throw new Error(validation.error.issues[0]?.message || '请检查工具配置');
      const function_definition = {
        name: functionName,
        description: functionDescription || description,
        parameters,
      };
      setSaving(true);
      if (editing && original) {
        const result = await apiToolService.updateTool(original.id, {
          name,
          description,
          config,
          function_definition,
        });
        if (isCurrent()) navigate(`/tools/${result.id}`);
      } else {
        const result = await apiToolService.createTool({
          name,
          description,
          type: toolType,
          config,
          function_definition,
        });
        if (isCurrent()) navigate(`/tools/${result.id}`);
      }
    } catch (reason) {
      if (isCurrent()) setError(reason instanceof Error ? reason.message : '保存失败，请重试');
    } finally {
      if (isCurrent()) {
        pendingSave.current = null;
        setSaving(false);
      }
    }
  };

  if (!allowed) return <div className="p-6">无权限访问</div>;
  if (editing && (loading || (!loadError && loadedId !== id)))
    return <div className="p-6">加载中...</div>;
  if (loadError)
    return (
      <div className="space-y-3 p-6">
        <p role="alert">{loadError}</p>
        <Button onClick={() => setRetry((value) => value + 1)}>重试</Button>
      </div>
    );
  if (original?.type === 'builtin')
    return <div className="p-6">内置工具由平台维护，不能在此修改配置。</div>;

  let config: Record<string, unknown> = {};
  let configValid = true;
  try {
    config = parseObject(configText, 'HTTP 配置');
  } catch {
    configValid = false;
  }
  const updateConfig = (field: string, value: unknown) =>
    setConfigText(formatJson({ ...config, [field]: value }));
  let originChanged = false;
  if (original && configValid && toolType === 'http_api') {
    try {
      originChanged = normalizedOrigin(original.config?.url) !== normalizedOrigin(config.url);
    } catch {
      originChanged = true;
    }
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-5 p-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">{editing ? '编辑工具' : '注册工具'}</h1>
        <div className="flex gap-2">
          <Button
            type="button"
            variant="outline"
            onClick={() => navigate(editing ? `/tools/${id}` : '/tools')}
          >
            取消
          </Button>
          <Button type="submit" disabled={saving}>
            {saving ? '保存中...' : editing ? '保存修改' : '创建工具'}
          </Button>
        </div>
      </div>
      {error && (
        <p role="alert" className="text-destructive">
          {error}
        </p>
      )}
      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>基本信息</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <label className="block space-y-2">
              工具名称
              <Input
                aria-label="工具名称"
                required
                value={name}
                onChange={(event) => {
                  setName(event.target.value);
                  if (!functionTouched) setFunctionName(makeFunctionName(event.target.value));
                }}
              />
            </label>
            <label className="block space-y-2">
              工具描述
              <Textarea
                aria-label="工具描述"
                value={description}
                onChange={(event) => setDescription(event.target.value)}
              />
            </label>
            <label className="block space-y-2">
              函数名
              <Input
                aria-label="函数名"
                required
                maxLength={64}
                value={functionName}
                onChange={(event) => {
                  setFunctionTouched(true);
                  setFunctionName(event.target.value);
                }}
              />
            </label>
            <label className="block space-y-2">
              函数描述
              <Textarea
                aria-label="函数描述"
                value={functionDescription}
                onChange={(event) => setFunctionDescription(event.target.value)}
                placeholder="留空时使用工具描述"
              />
            </label>
            <label className="block space-y-2">
              工具类型
              <select
                aria-label="工具类型"
                disabled={editing}
                className="ml-3 rounded border p-2"
                value={toolType}
                onChange={(event) => {
                  const kind = event.target.value;
                  setToolType(kind);
                  setConfigText(
                    formatJson(
                      kind === 'db_query'
                        ? {
                            datasource_id: 0,
                            sql: '',
                            max_rows: 100,
                            timeout: 10000,
                            max_response_chars: 4000,
                          }
                        : initialConfig,
                    ),
                  );
                }}
              >
                <option value="http_api">HTTP API</option>
                <option value="db_query">数据库查询</option>
              </select>
            </label>
            <p className="text-sm text-muted-foreground">启停状态通过工具列表管理。</p>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>{toolType === 'db_query' ? '数据库查询配置' : 'HTTP API 配置'}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {toolType === 'db_query' ? (
              <>
                {sourceError && <p role="alert">{sourceError}</p>}
                <label className="block space-y-2">
                  数据源
                  <select
                    aria-label="数据源"
                    className="ml-3 rounded border p-2"
                    disabled={!configValid}
                    value={Number(config.datasource_id ?? 0)}
                    onChange={(e) => updateConfig('datasource_id', Number(e.target.value))}
                  >
                    <option value={0}>请选择数据源</option>
                    {datasources.map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="block space-y-2">
                  SQL 模板
                  <Textarea
                    aria-label="SQL 模板"
                    disabled={!configValid}
                    value={String(config.sql ?? '')}
                    onChange={(e) => updateConfig('sql', e.target.value)}
                    placeholder="SELECT id FROM example WHERE name=:name"
                  />
                </label>
                <label className="block space-y-2">
                  最大行数
                  <Input
                    aria-label="最大行数"
                    type="number"
                    min={1}
                    max={1000}
                    disabled={!configValid}
                    value={Number(config.max_rows ?? 100)}
                    onChange={(e) => updateConfig('max_rows', Number(e.target.value))}
                  />
                </label>
              </>
            ) : (
              <>
                <label className="block space-y-2">
                  请求 URL
                  <Input
                    aria-label="请求 URL"
                    disabled={!configValid}
                    value={String(config.url ?? '')}
                    onChange={(event) => updateConfig('url', event.target.value)}
                  />
                </label>
                <label className="block space-y-2">
                  HTTP 方法
                  <select
                    aria-label="HTTP 方法"
                    className="rounded border p-2"
                    disabled={!configValid}
                    value={String(config.method ?? 'GET')}
                    onChange={(event) => updateConfig('method', event.target.value)}
                  >
                    {['GET', 'POST', 'PUT', 'PATCH', 'DELETE'].map((method) => (
                      <option key={method}>{method}</option>
                    ))}
                  </select>
                </label>
              </>
            )}
            <div className="grid grid-cols-2 gap-3">
              <label className="block space-y-2">
                超时（毫秒）
                <Input
                  aria-label="超时（毫秒）"
                  type="number"
                  min={1000}
                  max={30000}
                  disabled={!configValid}
                  value={Number(config.timeout ?? 10000)}
                  onChange={(event) => updateConfig('timeout', Number(event.target.value))}
                />
              </label>
              <label className="block space-y-2">
                最大响应字符
                <Input
                  aria-label="最大响应字符"
                  type="number"
                  min={1}
                  max={20000}
                  disabled={!configValid}
                  value={Number(config.max_response_chars ?? 4000)}
                  onChange={(event) =>
                    updateConfig('max_response_chars', Number(event.target.value))
                  }
                />
              </label>
            </div>
            <label className="block space-y-2">
              {toolType === 'db_query' ? '数据库配置 JSON' : 'HTTP 配置 JSON'}
              <Textarea
                aria-label={toolType === 'db_query' ? '数据库配置 JSON' : 'HTTP 配置 JSON'}
                className="min-h-72 font-mono"
                value={configText}
                onChange={(event) => setConfigText(event.target.value)}
              />
            </label>
            <p className="text-sm text-muted-foreground">
              {toolType === 'db_query'
                ? '管理员预设只读 SQL，:name 参数须在参数定义中声明；最终以后端解析与只读事务为准。'
                : '配置 method、url、headers、timeout（毫秒）、body_template 和 max_response_chars。保留 Header 的 ****** 表示同源地址下沿用原密钥，替换为新值可更新，删除键可移除。'}
            </p>
            {originChanged && (
              <p role="status" className="text-sm text-amber-600">
                目标协议、主机或端口已变化，旧 Header 密钥将清除；请在 JSON 中替换为新值。
              </p>
            )}
          </CardContent>
        </Card>
      </div>
      <Card>
        <CardHeader>
          <CardTitle>参数定义</CardTitle>
        </CardHeader>
        <CardContent>
          <label className="block space-y-2">
            参数 JSON Schema
            <Textarea
              aria-label="参数 JSON Schema"
              className="min-h-64 font-mono"
              value={parametersText}
              onChange={(event) => setParametersText(event.target.value)}
            />
          </label>
        </CardContent>
      </Card>
    </form>
  );
}
