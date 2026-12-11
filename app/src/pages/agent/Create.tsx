import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Switch } from '@/components/ui/switch';
import { Textarea } from '@/components/ui/textarea';
import { useLoadError } from '@/hooks/loadError';
import { agentSchema, getFieldValidationMessage } from '@/lib/schemas';
import type { AgentConfig, AgentRead } from '@/services/api/agent';
import { apiAgentService } from '@/services/api/agent';
import type { KnowledgeBaseRead } from '@/services/api/knowledge';
import { apiKnowledgeService } from '@/services/api/knowledge';
import type { ModelRead } from '@/services/api/model';
import { apiModelService } from '@/services/api/model';
import type { PromptRead } from '@/services/api/prompt';
import { apiPromptService } from '@/services/api/prompt';
import type { ToolRead } from '@/services/api/tool';
import { apiToolService } from '@/services/api/tool';
import { ArrowLeft } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import AgentVariablesEditor from './AgentVariablesEditor';

const DEFAULT_CONFIG: AgentConfig = {
  system_prompt: '',
  prompt_id: null,
  variables: [],
  temperature: 0.7,
  max_tokens: 4096,
  top_p: 1,
  rag_enabled: false,
  knowledge_base_ids: [],
  retrieval_strategy: 'hybrid',
  top_k: 5,
  similarity_threshold: 0.5,
  tools_enabled: false,
  tool_ids: [],
  welcome_message: '',
  suggested_questions: [],
  max_turns: 20,
  timeout: 60,
};

export default function AgentCreate() {
  const reportLoadError = useLoadError();
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const [loading, setLoading] = useState(false);
  const [validationError, setValidationError] = useState('');
  const [serverFieldError, setServerFieldError] = useState<{
    field: string;
    message: string;
  } | null>(null);
  const [formData, setFormData] = useState({
    name: '',
    description: '',
    type: 'conversational',
    model_id: undefined as number | undefined,
    config: DEFAULT_CONFIG,
  });
  const [knowledgeBases, setKnowledgeBases] = useState<KnowledgeBaseRead[]>([]);
  const [tools, setTools] = useState<ToolRead[]>([]);
  const [prompts, setPrompts] = useState<PromptRead[]>([]);
  const [models, setModels] = useState<ModelRead[]>([]);

  const loadOptions = useCallback(async () => {
    try {
      const [knowledgeResult, toolResult, promptResult, modelResult] = await Promise.all([
        apiKnowledgeService.getKnowledgeBases({ page: 1, page_size: 100 }),
        apiToolService.getTools({ page: 1, page_size: 100 }),
        apiPromptService.getPrompts({ page: 1, page_size: 100 }),
        apiModelService.getModels({ page: 1, page_size: 100 }),
      ]);
      setKnowledgeBases(knowledgeResult.items);
      setTools(toolResult.items.filter((tool) => tool.status === 'enabled'));
      setPrompts(promptResult.items);
      setModels(modelResult.items);
    } catch {
      reportLoadError();
    }
  }, [reportLoadError]);

  const loadAgent = useCallback(async () => {
    if (!id) return;
    try {
      const agent: AgentRead = await apiAgentService.getAgent(Number(id));
      setFormData({
        name: agent.name,
        description: agent.description ?? '',
        type: agent.type,
        model_id: agent.model_id ?? undefined,
        config: { ...DEFAULT_CONFIG, ...agent.config },
      });
    } catch {
      reportLoadError();
    }
  }, [id, reportLoadError]);
  useEffect(() => {
    void loadOptions();
    void loadAgent();
  }, [loadOptions, loadAgent]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setLoading(true);
      const payload = {
        name: formData.name,
        description: formData.description,
        type: formData.type,
        model_id: formData.model_id ?? null,
        config: formData.config,
      };
      const validation = agentSchema.safeParse(payload);
      if (!validation.success) {
        setValidationError(validation.error.issues[0]?.message || '请检查 Agent 配置');
        return;
      }
      setValidationError('');
      setServerFieldError(null);
      if (id) {
        await apiAgentService.updateAgent(Number(id), payload);
      } else {
        await apiAgentService.createAgent(payload);
      }
      navigate('/agents');
    } catch (error) {
      const fieldError = getFieldValidationMessage(error);
      if (fieldError) setServerFieldError(fieldError);
      else void 0;
    } finally {
      setLoading(false);
    }
  };

  const setConfig = (patch: Partial<typeof formData.config>) =>
    setFormData((f) => ({ ...f, config: { ...f.config, ...patch } }));
  const renderFieldError = (field: string) => {
    const normalizedField = serverFieldError?.field.replace(/^config\./, '');
    return normalizedField === field ? (
      <p role="alert" className="text-sm text-destructive">
        {serverFieldError?.message}
      </p>
    ) : null;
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
      {/* 顶部 header */}
      <div className="flex items-center justify-between px-6 py-4 border-b bg-white shrink-0">
        <div className="flex items-center gap-3">
          <Button type="button" variant="ghost" size="sm" onClick={() => navigate('/agents')}>
            <ArrowLeft className="h-4 w-4 mr-1" />
            返回
          </Button>
          <div>
            <h1 className="text-xl font-bold">{id ? '编辑' : '创建'} Agent</h1>
            <p className="text-xs text-muted-foreground">配置 AI Agent 基本信息与运行参数</p>
          </div>
        </div>
        <div className="flex gap-2">
          <Button type="button" variant="outline" onClick={() => navigate('/agents')}>
            取消
          </Button>
          <Button type="submit" disabled={loading}>
            {loading ? '保存中...' : id ? '保存修改' : '创建 Agent'}
          </Button>
        </div>
      </div>

      {/* 两栏内容区 */}
      <div className="flex-1 overflow-hidden grid grid-cols-2 gap-0">
        {/* 左栏：基本信息 */}
        <div className="overflow-y-auto p-6 space-y-4 border-r">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-base">基本信息</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-1.5">
                <Label>Agent 名称 *</Label>
                <Input
                  value={formData.name}
                  onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                  placeholder="例如：智能客服助手"
                  required
                />
                {renderFieldError('name')}
              </div>
              <div className="space-y-1.5">
                <Label>描述</Label>
                <Textarea
                  value={formData.description}
                  onChange={(e) => setFormData({ ...formData, description: e.target.value })}
                  placeholder="描述 Agent 的功能和用途"
                  rows={3}
                />
              </div>
              <div className="space-y-1.5">
                <Label>Agent 类型 *</Label>
                <Select
                  value={formData.type}
                  onValueChange={(v) => setFormData({ ...formData, type: v })}
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="conversational">对话型</SelectItem>
                    <SelectItem value="tool">工具型</SelectItem>
                    <SelectItem value="analytical">分析型</SelectItem>
                    <SelectItem value="creative">创作型</SelectItem>
                    <SelectItem value="workflow">工作流</SelectItem>
                  </SelectContent>
                </Select>
                {renderFieldError('type')}
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-base">高级配置</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-1.5">
                <Label>开场白</Label>
                <Textarea
                  value={formData.config.welcome_message}
                  onChange={(e) => setConfig({ welcome_message: e.target.value })}
                  placeholder="Agent 的第一句话"
                  rows={2}
                />
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div className="space-y-1.5">
                  <Label>对话轮数限制</Label>
                  <Input
                    type="number"
                    value={formData.config.max_turns}
                    onChange={(e) => setConfig({ max_turns: parseInt(e.target.value) })}
                  />
                  {renderFieldError('max_turns')}
                </div>
                <div className="space-y-1.5">
                  <Label>超时时间(秒)</Label>
                  <Input
                    type="number"
                    value={formData.config.timeout}
                    onChange={(e) => setConfig({ timeout: parseInt(e.target.value) })}
                  />
                  {renderFieldError('timeout')}
                </div>
              </div>
              <div className="space-y-1.5">
                <Label>建议问题（每行一个，最多 5 个）</Label>
                <Textarea
                  value={formData.config.suggested_questions.join('\n')}
                  onChange={(e) =>
                    setConfig({
                      suggested_questions: e.target.value
                        .split('\n')
                        .map((item) => item.trim())
                        .filter(Boolean)
                        .slice(0, 5),
                    })
                  }
                  rows={3}
                />
              </div>
            </CardContent>
          </Card>
        </div>

        {/* 右栏：模型 + RAG + 工具 */}
        <div className="overflow-y-auto p-6 space-y-4">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-base">模型配置</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-1.5">
                <Label>关联模型</Label>
                <Select
                  value={formData.model_id?.toString() ?? 'none'}
                  onValueChange={(value) =>
                    setFormData({
                      ...formData,
                      model_id: value === 'none' ? undefined : Number(value),
                    })
                  }
                >
                  <SelectTrigger>
                    <SelectValue placeholder="选择模型（可选）" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="none">不指定模型</SelectItem>
                    {models.map((model) => (
                      <SelectItem key={model.id} value={model.id.toString()}>
                        {model.name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                {renderFieldError('model_id')}
              </div>
              <div className="space-y-1.5">
                <Label>系统提示词</Label>
                <Textarea
                  value={formData.config.system_prompt}
                  onChange={(e) => setConfig({ system_prompt: e.target.value })}
                  placeholder="定义 Agent 的角色、任务和约束条件"
                  rows={5}
                />
                {renderFieldError('system_prompt')}
                <Select
                  value={formData.config.prompt_id?.toString() ?? 'none'}
                  onValueChange={(value) => {
                    const promptId = value === 'none' ? null : Number(value);
                    const prompt = prompts.find((item) => item.id === promptId);
                    setConfig({
                      prompt_id: promptId,
                      ...(prompt
                        ? {
                            system_prompt: prompt.content,
                            variables: prompt.variables.map((v) => ({ ...v })),
                          }
                        : {}),
                    });
                  }}
                >
                  <SelectTrigger>
                    <SelectValue placeholder="选择 Prompt 模板（可选）" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="none">不使用模板</SelectItem>
                    {prompts.map((prompt) => (
                      <SelectItem key={prompt.id} value={prompt.id.toString()}>
                        {prompt.name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <AgentVariablesEditor
                variables={formData.config.variables ?? []}
                onChange={(variables) => setConfig({ variables })}
              />
              <div className="grid grid-cols-3 gap-3">
                <div className="space-y-1.5">
                  <Label>Temperature</Label>
                  <Input
                    type="number"
                    min="0"
                    max="2"
                    step="0.1"
                    value={formData.config.temperature}
                    onChange={(e) => setConfig({ temperature: parseFloat(e.target.value) })}
                  />
                  {renderFieldError('temperature')}
                </div>
                <div className="space-y-1.5">
                  <Label>Max Tokens</Label>
                  <Input
                    type="number"
                    value={formData.config.max_tokens}
                    onChange={(e) => setConfig({ max_tokens: parseInt(e.target.value) })}
                  />
                  {renderFieldError('max_tokens')}
                </div>
                <div className="space-y-1.5">
                  <Label>Top P</Label>
                  <Input
                    type="number"
                    min="0"
                    max="1"
                    step="0.1"
                    value={formData.config.top_p}
                    onChange={(e) => setConfig({ top_p: parseFloat(e.target.value) })}
                  />
                  {renderFieldError('top_p')}
                </div>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-base">知识库配置 (RAG)</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex items-center justify-between">
                <Label>启用知识库检索</Label>
                <Switch
                  checked={formData.config.rag_enabled}
                  onCheckedChange={(v) => setConfig({ rag_enabled: v })}
                />
              </div>
              {formData.config.rag_enabled && (
                <div className="grid grid-cols-2 gap-4">
                  <div className="space-y-1.5">
                    <Label>检索策略</Label>
                    <Select
                      value={formData.config.retrieval_strategy}
                      onValueChange={(v) =>
                        setConfig({ retrieval_strategy: v as AgentConfig['retrieval_strategy'] })
                      }
                    >
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="vector">向量检索</SelectItem>
                        <SelectItem value="fulltext">全文检索</SelectItem>
                        <SelectItem value="hybrid">混合检索</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="space-y-1.5">
                    <Label>Top K</Label>
                    <Input
                      type="number"
                      value={formData.config.top_k}
                      onChange={(e) => setConfig({ top_k: parseInt(e.target.value) })}
                    />
                    {renderFieldError('top_k')}
                  </div>
                  <div className="space-y-1.5">
                    <Label>相似度阈值</Label>
                    <Input
                      type="number"
                      min="0"
                      max="1"
                      step="0.05"
                      value={formData.config.similarity_threshold}
                      onChange={(e) => setConfig({ similarity_threshold: Number(e.target.value) })}
                    />
                    {renderFieldError('similarity_threshold')}
                  </div>
                  <div className="col-span-2 space-y-1.5">
                    <Label>知识库</Label>
                    <select
                      multiple
                      className="min-h-24 w-full rounded-md border px-3 py-2 text-sm"
                      value={formData.config.knowledge_base_ids.map(String)}
                      onChange={(e) =>
                        setConfig({
                          knowledge_base_ids: Array.from(e.target.selectedOptions, (option) =>
                            Number(option.value),
                          ),
                        })
                      }
                    >
                      {knowledgeBases.map((knowledgeBase) => (
                        <option key={knowledgeBase.id} value={knowledgeBase.id}>
                          {knowledgeBase.name}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-base">工具配置</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="flex items-center justify-between">
                <Label>启用工具调用</Label>
                <Switch
                  checked={formData.config.tools_enabled}
                  onCheckedChange={(v) => setConfig({ tools_enabled: v })}
                />
              </div>
              {formData.config.tools_enabled && (
                <div className="space-y-1.5">
                  <Label>可用工具</Label>
                  <select
                    multiple
                    className="min-h-24 w-full rounded-md border px-3 py-2 text-sm"
                    value={formData.config.tool_ids.map(String)}
                    onChange={(e) =>
                      setConfig({
                        tool_ids: Array.from(e.target.selectedOptions, (option) =>
                          Number(option.value),
                        ),
                      })
                    }
                  >
                    {tools.map((tool) => (
                      <option key={tool.id} value={tool.id}>
                        {tool.name}
                      </option>
                    ))}
                  </select>
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </form>
  );
}
