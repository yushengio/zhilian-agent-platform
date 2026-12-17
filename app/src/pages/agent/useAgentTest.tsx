import { Button } from '@/components/ui/button';
import { useLoadError } from '@/hooks/loadError';
import { useConfirm } from '@/hooks/useConfirm';
import type { AgentChatEvent, AgentRead, AgentConfig } from '@/services/api/agent';
import { apiAgentService } from '@/services/api/agent';
import { apiModelService } from '@/services/api/model';
import { conversationService } from '@/services/conversation';
import { Copy } from 'lucide-react';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { toast } from 'sonner';
type ChatMessage = {
  role: 'user' | 'assistant';
  content: string;
  reasoning?: string;
  id?: number;
  feedback?: 'like' | 'dislike' | null;
};
export default function useAgentTest() {
  const reportLoadError = useLoadError();
  const { ask } = useConfirm();
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const agentId = Number(id);
  const [agent, setAgent] = useState<AgentRead | null>(null);
  const [modelName, setModelName] = useState('默认模型');
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [conversationId, setConversationId] = useState<number | null>(null);
  const [useDraft, setUseDraft] = useState(true);
  const [publishedConfig, setPublishedConfig] = useState<AgentConfig | null>(null);
  const [configLoading, setConfigLoading] = useState(false);
  const [variableValues, setVariableValues] = useState<Record<string, string>>({});
  const [variableError, setVariableError] = useState('');
  const variableDefinitions = (useDraft ? agent?.config : publishedConfig)?.variables ?? [];
  const [loading, setLoading] = useState(false);
  const [retrieval, setRetrieval] = useState<AgentChatEvent['chunks']>([]);
  const [toolEvents, setToolEvents] = useState<
    Array<{
      id?: string;
      name?: string;
      arguments?: unknown;
      output?: unknown;
      success?: boolean;
      latency_ms?: number;
    }>
  >([]);
  const [usage, setUsage] = useState<AgentChatEvent[]>([]);
  const [doneStats, setDoneStats] = useState<AgentChatEvent | null>(null);
  const [rawEvents, setRawEvents] = useState<Array<{ event: string; data: AgentChatEvent }>>([]);
  const abortRef = useRef<AbortController | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const configRequestRef = useRef(0);
  const changeConfig = (draft: boolean) => {
    const token = ++configRequestRef.current;
    setUseDraft(draft);
    setVariableValues({});
    setVariableError('');
    setConfigLoading(!draft);
    if (draft) return;
    apiAgentService
      .getAgentVersions(agentId)
      .then((versions) => {
        if (configRequestRef.current === token)
          setPublishedConfig(versions.find((v) => v.is_current)?.config ?? null);
      })
      .catch(() => {
        if (configRequestRef.current === token) reportLoadError();
      })
      .finally(() => {
        if (configRequestRef.current === token) setConfigLoading(false);
      });
  };
  useEffect(() => {
    if (!Number.isInteger(agentId)) return;
    apiAgentService
      .getAgent(agentId)
      .then(setAgent)
      .catch(() => reportLoadError());
    return () => abortRef.current?.abort();
  }, [agentId, reportLoadError]);
  useEffect(() => {
    if (agent?.model_id)
      apiModelService
        .getModel(agent.model_id)
        .then((model) => setModelName(model.name))
        .catch(() => setModelName(`模型 #${agent.model_id}`));
  }, [agent?.model_id]);
  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [messages]);
  const handleEvent = (event: string, data: AgentChatEvent) => {
    setRawEvents((current) => [...current, { event, data }]);
    if (event === 'conversation' && data.conversation_id) {
      setConversationId(data.conversation_id);
      if (data.variables)
        setVariableValues(
          Object.fromEntries(
            Object.entries(data.variables).map(([name, value]) => [name, String(value)]),
          ),
        );
    }
    if (event === 'retrieval') setRetrieval(data.chunks || []);
    if (event === 'reasoning' && data.delta) {
      setMessages((current) =>
        current.map((message, index) =>
          index === current.length - 1 && message.role === 'assistant'
            ? { ...message, reasoning: `${message.reasoning || ''}${data.delta}` }
            : message,
        ),
      );
    }
    if (event === 'token' && data.delta) {
      setMessages((current) =>
        current.map((message, index) =>
          index === current.length - 1 && message.role === 'assistant'
            ? { ...message, content: message.content + data.delta }
            : message,
        ),
      );
    }
    if (event === 'tool_call')
      setToolEvents((current) => [
        ...current,
        { id: data.id, name: data.name, arguments: data.arguments },
      ]);
    if (event === 'tool_result')
      setToolEvents((current) => {
        const index = current.findIndex((item) => item.id === data.id);
        if (index < 0)
          return [
            ...current,
            {
              id: data.id,
              name: data.name,
              output: data.output,
              success: data.success,
              latency_ms: data.latency_ms,
            },
          ];
        return current.map((item, itemIndex) =>
          itemIndex === index
            ? { ...item, output: data.output, success: data.success, latency_ms: data.latency_ms }
            : item,
        );
      });
    if (event === 'usage') setUsage((current) => [...current, data]);
    if (event === 'error') toast.error(data.message || '对话失败');
    if (event === 'done') {
      setDoneStats(data);
      setMessages((current) =>
        current.map((message, index) =>
          index === current.length - 1 && message.role === 'assistant'
            ? { ...message, id: data.message_id }
            : message,
        ),
      );
      setLoading(false);
    }
  };
  const submitFeedback = async (message: ChatMessage, feedback: 'like' | 'dislike') => {
    if (!message.id) return;
    const comment = feedback === 'dislike' ? await ask('请填写点踩原因（可选）') : undefined;
    if (feedback === 'dislike' && comment === null) return;
    try {
      await conversationService.feedback(message.id, { feedback, comment: comment || undefined });
      setMessages((current) =>
        current.map((item) => (item.id === message.id ? { ...item, feedback } : item)),
      );
    } catch {
      /* apiClient 已提示一次错误。 */
    }
  };
  const sendMessage = async (value = input) => {
    const message = value.trim();
    if (!message || loading || configLoading) return;
    const variables: Record<string, string | number | boolean> = {};
    if (conversationId === null) {
      if (!useDraft && !publishedConfig) {
        toast.error('Agent 尚未发布版本');
        return;
      }
      for (const v of variableDefinitions) {
        const value = variableValues[v.name] ?? v.default_value ?? '';
        if (value === '') {
          if (v.required) {
            setVariableError(`请填写变量 ${v.name}`);
            return;
          }
          continue;
        }
        if (v.type === 'number' && !Number.isFinite(Number(value))) {
          setVariableError(`变量 ${v.name} 必须为数字`);
          return;
        }
        variables[v.name] =
          v.type === 'number' ? Number(value) : v.type === 'boolean' ? value === 'true' : value;
      }
    }
    setVariableError('');
    setInput('');
    setLoading(true);
    setMessages((current) => [
      ...current,
      { role: 'user', content: message },
      { role: 'assistant', content: '' },
    ]);
    setRetrieval([]);
    setToolEvents([]);
    setUsage([]);
    setDoneStats(null);
    setRawEvents([]);
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      await apiAgentService.chat(
        agentId,
        {
          message,
          conversation_id: conversationId,
          use_draft: useDraft,
          ...(conversationId === null && variableDefinitions.length ? { variables } : {}),
        },
        handleEvent,
        controller.signal,
      );
      setLoading(false);
    } catch (error) {
      if (!controller.signal.aborted)
        toast.error(error instanceof Error ? error.message : 'Agent 请求失败');
      setLoading(false);
    }
  };
  const newConversation = () => {
    abortRef.current?.abort();
    setConversationId(null);
    setVariableValues({});
    setVariableError('');
    setMessages(
      agent?.config?.welcome_message
        ? [{ role: 'assistant', content: agent.config.welcome_message }]
        : [],
    );
    setRetrieval([]);
    setToolEvents([]);
    setUsage([]);
    setDoneStats(null);
    setRawEvents([]);
  };
  const lastUsage = usage.at(-1);
  const markdownComponents = {
    a: ({ href, children }: { href?: string; children?: ReactNode }) => {
      if (href?.startsWith('citation:')) {
        const citationIndex = Number(href.slice('citation:'.length)) - 1;
        const source = retrieval?.[citationIndex];
        return (
          <span
            className="cursor-help rounded bg-primary/10 px-1 text-primary"
            title={source?.content || '未找到对应资料'}
          >
            {children}
          </span>
        );
      }
      return (
        <a href={href} target="_blank" rel="noreferrer" className="text-primary underline">
          {children}
        </a>
      );
    },
    code: ({ children, className }: { children?: ReactNode; className?: string }) => {
      const code = String(children ?? '').replace(/\n$/, '');
      return className ? (
        <div className="overflow-hidden rounded border">
          <div className="flex justify-end border-b p-1">
            <Button
              size="sm"
              variant="ghost"
              className="h-6"
              onClick={() => void navigator.clipboard.writeText(code)}
            >
              <Copy className="mr-1 h-3 w-3" />
              复制代码
            </Button>
          </div>
          <pre className="overflow-auto p-3 text-xs">
            <code className={className}>{code}</code>
          </pre>
        </div>
      ) : (
        <code className="rounded bg-background px-1">{children}</code>
      );
    },
  };
  return {
    ask,
    id,
    navigate,
    agentId,
    agent,
    setAgent,
    modelName,
    setModelName,
    messages,
    setMessages,
    input,
    setInput,
    conversationId,
    setConversationId,
    useDraft,
    variableDefinitions,
    variableValues,
    setVariableValues,
    variableError,
    configLoading,
    setUseDraft: changeConfig,
    loading,
    setLoading,
    retrieval,
    setRetrieval,
    toolEvents,
    setToolEvents,
    usage,
    setUsage,
    doneStats,
    setDoneStats,
    rawEvents,
    setRawEvents,
    abortRef,
    scrollRef,
    handleEvent,
    submitFeedback,
    sendMessage,
    newConversation,
    lastUsage,
    markdownComponents,
  };
}
