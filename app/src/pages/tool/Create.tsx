import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowLeft, Plus, Trash2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { apiToolService } from '@/services/api/tool';
import { toolSchema } from '@/lib/schemas';

interface ToolParameter {
  name: string;
  type: string;
  required: boolean;
  description: string;
}

const makeFunctionName = (name: string) =>
  name
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .slice(0, 64) || 'tool';

export default function ToolCreate() {
  const navigate = useNavigate();
  const [loading, setLoading] = useState(false);
  const [validationError, setValidationError] = useState('');
  const [formData, setFormData] = useState({
    name: '',
    description: '',
    type: 'http_api',
    function_name: '',
    config: {
      method: 'GET',
      url: '',
      headers: {} as Record<string, string>,
      timeout: 10000,
      body_template: null as string | null,
      max_response_chars: 4000,
    },
    parameters: [] as ToolParameter[],
  });
  const [functionNameTouched, setFunctionNameTouched] = useState(false);
  const [newHeader, setNewHeader] = useState({ key: '', value: '' });
  const [newParam, setNewParam] = useState<ToolParameter>({
    name: '',
    type: 'string',
    required: true,
    description: '',
  });

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setLoading(true);
      if (!/^[A-Za-z0-9_-]{1,64}$/.test(formData.function_name)) {
        setValidationError('函数名只允许字母、数字、下划线和连字符，长度为 1 到 64');
        return;
      }
      const function_definition = {
        name: formData.function_name,
        description: formData.description,
        parameters: {
          type: 'object',
          properties: formData.parameters.reduce<
            Record<string, { type: string; description: string }>
          >((acc, p) => {
            acc[p.name] = { type: p.type, description: p.description };
            return acc;
          }, {}),
          required: formData.parameters.filter((p) => p.required).map((p) => p.name),
        },
      };
      const validation = toolSchema.safeParse({
        name: formData.name,
        function_name: formData.function_name,
        description: formData.description,
        parameters: function_definition.parameters,
      });
      if (!validation.success) {
        setValidationError(validation.error.issues[0]?.message || '请检查工具配置');
        return;
      }
      setValidationError('');
      await apiToolService.createTool({
        name: formData.name,
        description: formData.description,
        type: formData.type,
        config: formData.config,
        function_definition,
      });
      navigate('/tools');
    } catch (error) {
      console.error('创建工具失败:', error);
    } finally {
      setLoading(false);
    }
  };

  const addHeader = () => {
    if (newHeader.key && newHeader.value) {
      setFormData({
        ...formData,
        config: {
          ...formData.config,
          headers: { ...formData.config.headers, [newHeader.key]: newHeader.value },
        },
      });
      setNewHeader({ key: '', value: '' });
    }
  };

  const removeHeader = (key: string) => {
    const headers = { ...formData.config.headers };
    delete headers[key];
    setFormData({ ...formData, config: { ...formData.config, headers } });
  };

  const addParameter = () => {
    if (newParam.name && newParam.description) {
      setFormData({ ...formData, parameters: [...formData.parameters, { ...newParam }] });
      setNewParam({ name: '', type: 'string', required: true, description: '' });
    }
  };

  return (
    <form onSubmit={handleSubmit} className="flex flex-col h-full">
      {validationError && (
        <p
          role="alert"
          className="absolute right-6 top-20 z-10 rounded bg-background p-2 text-sm text-destructive"
        >
          {validationError}
        </p>
      )}
      {/* header */}
      <div className="flex items-center justify-between px-6 py-4 border-b bg-white shrink-0">
        <div className="flex items-center gap-3">
          <Button type="button" variant="ghost" size="sm" onClick={() => navigate('/tools')}>
            <ArrowLeft className="h-4 w-4 mr-1" />
            返回
          </Button>
          <div>
            <h1 className="text-xl font-bold">注册工具</h1>
            <p className="text-xs text-muted-foreground">配置新的工具供 Agent 调用</p>
          </div>
        </div>
        <div className="flex gap-2">
          <Button type="button" variant="outline" onClick={() => navigate('/tools')}>
            取消
          </Button>
          <Button type="submit" disabled={loading}>
            {loading ? '创建中...' : '创建工具'}
          </Button>
        </div>
      </div>

      {/* 两栏 */}
      <div className="flex-1 overflow-hidden grid grid-cols-2 gap-0">
        {/* 左：基本信息 */}
        <div className="overflow-y-auto p-6 space-y-4 border-r">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-base">基本信息</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-1.5">
                <Label>工具名称 *</Label>
                <Input
                  value={formData.name}
                  onChange={(e) =>
                    setFormData({
                      ...formData,
                      name: e.target.value,
                      function_name: functionNameTouched
                        ? formData.function_name
                        : makeFunctionName(e.target.value),
                    })
                  }
                  placeholder="例如：天气查询"
                  required
                />
              </div>
              <div className="space-y-1.5">
                <Label>函数名 *</Label>
                <Input
                  value={formData.function_name}
                  onChange={(e) => {
                    setFunctionNameTouched(true);
                    setFormData({ ...formData, function_name: e.target.value });
                  }}
                  placeholder="weather_lookup"
                  required
                  maxLength={64}
                  pattern="[A-Za-z0-9_-]{1,64}"
                />
              </div>
              <div className="space-y-1.5">
                <Label>工具描述 *</Label>
                <Textarea
                  value={formData.description}
                  onChange={(e) => setFormData({ ...formData, description: e.target.value })}
                  placeholder="描述工具的功能和用途"
                  rows={4}
                  required
                />
              </div>
              <div className="space-y-1.5">
                <Label>工具类型 *</Label>
                <Select
                  value={formData.type}
                  onValueChange={(v) => setFormData({ ...formData, type: v })}
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="http_api">HTTP API</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </CardContent>
          </Card>
        </div>

        {/* 右：API配置 + 参数 */}
        <div className="overflow-y-auto p-6 space-y-4">
          {formData.type === 'http_api' && (
            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-base">HTTP API 配置</CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="grid grid-cols-4 gap-3">
                  <div className="space-y-1.5">
                    <Label>方法</Label>
                    <Select
                      value={formData.config.method}
                      onValueChange={(v) =>
                        setFormData({ ...formData, config: { ...formData.config, method: v } })
                      }
                    >
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="GET">GET</SelectItem>
                        <SelectItem value="POST">POST</SelectItem>
                        <SelectItem value="PUT">PUT</SelectItem>
                        <SelectItem value="DELETE">DELETE</SelectItem>
                        <SelectItem value="PATCH">PATCH</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="col-span-3 space-y-1.5">
                    <Label>请求 URL *</Label>
                    <Input
                      value={formData.config.url}
                      onChange={(e) =>
                        setFormData({
                          ...formData,
                          config: { ...formData.config, url: e.target.value },
                        })
                      }
                      placeholder="https://api.example.com/endpoint"
                    />
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div className="space-y-1.5">
                    <Label>超时（毫秒，1000–30000）</Label>
                    <Input
                      type="number"
                      min={1000}
                      max={30000}
                      value={formData.config.timeout}
                      onChange={(e) =>
                        setFormData({
                          ...formData,
                          config: { ...formData.config, timeout: parseInt(e.target.value) },
                        })
                      }
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label>最大响应字符（1–20000）</Label>
                    <Input
                      type="number"
                      min={1}
                      max={20000}
                      value={formData.config.max_response_chars}
                      onChange={(e) =>
                        setFormData({
                          ...formData,
                          config: {
                            ...formData.config,
                            max_response_chars: parseInt(e.target.value),
                          },
                        })
                      }
                    />
                  </div>
                </div>
                <div className="space-y-2">
                  <Label>请求头</Label>
                  {Object.entries(formData.config.headers).map(([key, value]) => (
                    <div key={key} className="flex gap-2">
                      <Input value={key} disabled className="flex-1" />
                      <Input value={value} disabled className="flex-1" />
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        onClick={() => removeHeader(key)}
                      >
                        <Trash2 className="h-4 w-4" />
                      </Button>
                    </div>
                  ))}
                  <div className="flex gap-2">
                    <Input
                      placeholder="Header名称"
                      value={newHeader.key}
                      onChange={(e) => setNewHeader({ ...newHeader, key: e.target.value })}
                      className="flex-1"
                    />
                    <Input
                      placeholder="Header值"
                      value={newHeader.value}
                      onChange={(e) => setNewHeader({ ...newHeader, value: e.target.value })}
                      className="flex-1"
                    />
                    <Button type="button" variant="outline" size="sm" onClick={addHeader}>
                      <Plus className="h-4 w-4" />
                    </Button>
                  </div>
                </div>
              </CardContent>
            </Card>
          )}

          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-base">参数定义</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              {formData.parameters.map((param, index) => (
                <div key={index} className="flex items-center gap-2 p-2 border rounded-lg text-sm">
                  <span className="font-medium w-24 truncate">{param.name}</span>
                  <span className="text-muted-foreground w-16">{param.type}</span>
                  <span className="text-muted-foreground w-10">
                    {param.required ? '必填' : '可选'}
                  </span>
                  <span className="text-muted-foreground flex-1 truncate">{param.description}</span>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={() =>
                      setFormData({
                        ...formData,
                        parameters: formData.parameters.filter((_, i) => i !== index),
                      })
                    }
                  >
                    <Trash2 className="h-4 w-4" />
                  </Button>
                </div>
              ))}
              <div className="grid grid-cols-5 gap-2">
                <Input
                  placeholder="参数名"
                  value={newParam.name}
                  onChange={(e) => setNewParam({ ...newParam, name: e.target.value })}
                />
                <Select
                  value={newParam.type}
                  onValueChange={(v) => setNewParam({ ...newParam, type: v })}
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="string">string</SelectItem>
                    <SelectItem value="number">number</SelectItem>
                    <SelectItem value="boolean">boolean</SelectItem>
                    <SelectItem value="object">object</SelectItem>
                    <SelectItem value="array">array</SelectItem>
                  </SelectContent>
                </Select>
                <Select
                  value={newParam.required ? 'true' : 'false'}
                  onValueChange={(v) => setNewParam({ ...newParam, required: v === 'true' })}
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="true">必填</SelectItem>
                    <SelectItem value="false">可选</SelectItem>
                  </SelectContent>
                </Select>
                <Input
                  placeholder="描述"
                  value={newParam.description}
                  onChange={(e) => setNewParam({ ...newParam, description: e.target.value })}
                />
                <Button type="button" variant="outline" onClick={addParameter}>
                  <Plus className="h-4 w-4 mr-1" />
                  添加
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      </div>
    </form>
  );
}
