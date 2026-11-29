import { useEffect, useRef, useState, type ReactNode } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import ReactMarkdown, { defaultUrlTransform } from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { ArrowLeft, Copy, Loader2, Plus, Send, Square, ThumbsDown, ThumbsUp } from 'lucide-react';
import { apiAgentService } from '@/services/api/agent';
import { conversationService } from '@/services/conversation';
import type { AgentChatEvent, AgentRead } from '@/services/api/agent';
import { apiModelService } from '@/services/api/model';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Badge } from '@/components/ui/badge';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';

type ChatMessage = {
  role: 'user' | 'assistant';
  content: string;
  reasoning?: string;
  id?: number;
  feedback?: 'like' | 'dislike' | null;
};

export default function AgentTest() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const agentId = Number(id);
  const [agent, setAgent] = useState<AgentRead | null>(null);
  const [modelName, setModelName] = useState('默认模型');
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [conversationId, setConversationId] = useState<number | null>(null);
  const [useDraft, setUseDraft] = useState(true);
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

  useEffect(() => {
    if (!Number.isInteger(agentId)) return;
    apiAgentService
      .getAgent(agentId)
      .then(setAgent)
      .catch((error) => console.error('加载 Agent 失败:', error));
    return () => abortRef.current?.abort();
  }, [agentId]);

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
    if (event === 'conversation' && data.conversation_id) setConversationId(data.conversation_id);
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
    if (event === 'error') alert(data.message || '对话失败');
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
    const comment = feedback === 'dislike' ? window.prompt('请填写点踩原因（可选）') : undefined;
    if (feedback === 'dislike' && comment === null) return;
    try {
      await conversationService.feedback(message.id, { feedback, comment: comment || undefined });
      setMessages((current) =>
        current.map((item) => (item.id === message.id ? { ...item, feedback } : item)),
      );
    } catch (error) {
      alert(error instanceof Error ? error.message : '提交反馈失败');
    }
  };

  const sendMessage = async (value = input) => {
    const message = value.trim();
    if (!message || loading) return;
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
        { message, conversation_id: conversationId, use_draft: useDraft },
        handleEvent,
        controller.signal,
      );
      setLoading(false);
    } catch (error) {
      if (!controller.signal.aborted)
        alert(error instanceof Error ? error.message : 'Agent 请求失败');
      setLoading(false);
    }
  };

  const newConversation = () => {
    abortRef.current?.abort();
    setConversationId(null);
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

  if (!agent) return <div className="p-6">加载 Agent 中...</div>;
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

  return (
    <div className="flex h-full flex-col p-6 gap-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <Button variant="ghost" size="sm" onClick={() => navigate(`/agents/${agentId}`)}>
            <ArrowLeft className="mr-2 h-4 w-4" />
            返回 Agent
          </Button>
          <div>
            <h1 className="text-xl font-bold">测试对话：{agent.name}</h1>
            <p className="text-sm text-muted-foreground">模型：{modelName}</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Button
            variant={useDraft ? 'default' : 'outline'}
            size="sm"
            onClick={() => setUseDraft(true)}
          >
            草稿配置
          </Button>
          <Button
            variant={!useDraft ? 'default' : 'outline'}
            size="sm"
            onClick={() => setUseDraft(false)}
          >
            已发布版本
          </Button>
          <Button variant="outline" size="sm" onClick={newConversation}>
            <Plus className="mr-1 h-4 w-4" />
            新对话
          </Button>
        </div>
      </div>

      <div className="grid min-h-0 flex-1 grid-cols-2 gap-4">
        <Card className="flex min-h-0 flex-col">
          <CardHeader>
            <CardTitle className="text-base">对话</CardTitle>
          </CardHeader>
          <CardContent className="flex min-h-0 flex-1 flex-col gap-3">
            <div ref={scrollRef} className="flex-1 space-y-3 overflow-y-auto rounded border p-4">
              {messages.length === 0 && agent.config?.welcome_message && (
                <p className="text-sm text-muted-foreground">{agent.config.welcome_message}</p>
              )}
              {messages.map((item, index) => (
                <div
                  key={`${index}-${item.role}`}
                  className={`flex ${item.role === 'user' ? 'justify-end' : 'justify-start'}`}
                >
                  <div
                    className={`max-w-[88%] rounded-lg p-3 ${item.role === 'user' ? 'bg-primary text-primary-foreground' : 'bg-muted'}`}
                  >
                    {item.role === 'assistant' ? (
                      <div className="prose prose-sm dark:prose-invert max-w-none">
                        <ReactMarkdown
                          remarkPlugins={[remarkGfm]}
                          components={markdownComponents}
                          urlTransform={(url) =>
                            url.startsWith('citation:') ? url : defaultUrlTransform(url)
                          }
                        >
                          {(
                            item.content || (loading && index === messages.length - 1 ? '…' : '')
                          ).replace(/\[(\d+)\]/g, '[$1](citation:$1)')}
                        </ReactMarkdown>
                      </div>
                    ) : (
                      <p className="whitespace-pre-wrap text-sm">{item.content}</p>
                    )}
                    {item.role === 'assistant' && item.reasoning && (
                      <details className="mt-2 text-xs text-muted-foreground">
                        <summary>推理内容</summary>
                        <p className="whitespace-pre-wrap pt-2">{item.reasoning}</p>
                      </details>
                    )}
                    {item.role === 'assistant' && item.content && (
                      <Button
                        className="mt-2 h-7"
                        size="sm"
                        variant="ghost"
                        onClick={() => void navigator.clipboard.writeText(item.content)}
                      >
                        <Copy className="mr-1 h-3 w-3" />
                        复制
                      </Button>
                    )}
                    {item.role === 'assistant' && item.id && (
                      <div className="mt-2 flex gap-1">
                        <Button
                          size="sm"
                          variant="ghost"
                          aria-label="点赞回答"
                          onClick={() => void submitFeedback(item, 'like')}
                        >
                          <ThumbsUp
                            className={`h-4 w-4 ${item.feedback === 'like' ? 'text-primary' : ''}`}
                          />
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          aria-label="点踩回答"
                          onClick={() => void submitFeedback(item, 'dislike')}
                        >
                          <ThumbsDown
                            className={`h-4 w-4 ${item.feedback === 'dislike' ? 'text-destructive' : ''}`}
                          />
                        </Button>
                      </div>
                    )}
                  </div>
                </div>
              ))}
            </div>
            {agent.config?.suggested_questions?.length ? (
              <div className="flex flex-wrap gap-2">
                {agent.config.suggested_questions.map((question) => (
                  <Button
                    key={question}
                    size="sm"
                    variant="outline"
                    disabled={loading}
                    onClick={() => void sendMessage(question)}
                  >
                    {question}
                  </Button>
                ))}
              </div>
            ) : null}
            <div className="flex gap-2">
              <Input
                value={input}
                onChange={(event) => setInput(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && !event.shiftKey) {
                    event.preventDefault();
                    void sendMessage();
                  }
                }}
                placeholder="输入消息..."
                disabled={loading}
              />
              {loading ? (
                <Button
                  aria-label="停止生成"
                  variant="destructive"
                  onClick={() => abortRef.current?.abort()}
                >
                  <Square className="h-4 w-4" />
                </Button>
              ) : (
                <Button
                  aria-label="发送"
                  onClick={() => void sendMessage()}
                  disabled={!input.trim()}
                >
                  <Send className="h-4 w-4" />
                </Button>
              )}
            </div>
          </CardContent>
        </Card>

        <Card className="min-h-0 overflow-hidden">
          <CardHeader>
            <CardTitle className="text-base">调试面板</CardTitle>
          </CardHeader>
          <CardContent className="h-[calc(100%-4rem)] overflow-y-auto">
            <Tabs defaultValue="reasoning">
              <TabsList className="grid w-full grid-cols-4">
                <TabsTrigger value="reasoning">推理链路</TabsTrigger>
                <TabsTrigger value="knowledge">知识检索</TabsTrigger>
                <TabsTrigger value="tools">工具调用</TabsTrigger>
                <TabsTrigger value="raw">原始响应</TabsTrigger>
              </TabsList>
              <TabsContent value="reasoning" className="space-y-3">
                {rawEvents
                  .filter((item) =>
                    ['conversation', 'retrieval', 'reasoning', 'usage', 'done', 'error'].includes(
                      item.event,
                    ),
                  )
                  .map((item, index) => (
                    <div key={index} className="rounded border p-3 text-sm">
                      <div className="flex justify-between">
                        <Badge variant="outline">{item.event}</Badge>
                        <span className="text-muted-foreground">
                          {item.data.latency_ms ?? ''} ms
                        </span>
                      </div>
                      <pre className="mt-2 whitespace-pre-wrap text-xs">
                        {JSON.stringify(item.data, null, 2)}
                      </pre>
                    </div>
                  ))}
                <div className="pt-3 text-sm text-muted-foreground">
                  {doneStats
                    ? `本轮总计 ${doneStats.total_tokens ?? 0} tokens · 费用 ${doneStats.cost ?? '0'} · 耗时 ${doneStats.latency_ms ?? 0} ms`
                    : lastUsage
                      ? `最近一轮 token：${lastUsage.prompt_tokens ?? 0} 输入 / ${lastUsage.completion_tokens ?? 0} 输出`
                      : '等待模型响应'}
                </div>
              </TabsContent>
              <TabsContent value="knowledge" className="space-y-2">
                {retrieval?.length ? (
                  retrieval.map((chunk, index) => (
                    <div
                      key={chunk.segment_id}
                      title={chunk.content}
                      className="rounded border p-3"
                    >
                      <div className="flex justify-between text-sm font-medium">
                        <span>
                          [{index + 1}] {chunk.document_name} · 第 {chunk.position + 1} 段
                        </span>
                        <Badge>{chunk.score.toFixed(3)}</Badge>
                      </div>
                      <p className="mt-2 text-sm text-muted-foreground">{chunk.content}</p>
                    </div>
                  ))
                ) : (
                  <p className="py-6 text-center text-sm text-muted-foreground">
                    本轮没有检索到资料
                  </p>
                )}
              </TabsContent>
              <TabsContent value="tools" className="space-y-2">
                {toolEvents.length ? (
                  toolEvents.map((tool, index) => (
                    <div key={`${tool.id}-${index}`} className="rounded border p-3">
                      <div className="flex items-center justify-between">
                        <span className="font-medium">{tool.name}</span>
                        <Badge variant={tool.success === false ? 'destructive' : 'secondary'}>
                          {tool.success === undefined ? '调用中' : tool.success ? '成功' : '失败'}
                        </Badge>
                      </div>
                      <pre className="mt-2 whitespace-pre-wrap text-xs">
                        {JSON.stringify(
                          {
                            arguments: tool.arguments,
                            output: tool.output,
                            latency_ms: tool.latency_ms,
                          },
                          null,
                          2,
                        )}
                      </pre>
                    </div>
                  ))
                ) : (
                  <p className="py-6 text-center text-sm text-muted-foreground">未调用工具</p>
                )}
              </TabsContent>
              <TabsContent value="raw">
                <pre className="max-h-[60vh] overflow-auto rounded bg-muted p-3 text-xs">
                  {JSON.stringify(rawEvents, null, 2)}
                </pre>
              </TabsContent>
            </Tabs>
            {loading && (
              <div className="mt-3 flex items-center gap-2 text-xs text-muted-foreground">
                <Loader2 className="h-3 w-3 animate-spin" />
                正在生成
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
