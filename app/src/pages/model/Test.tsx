import { useLoadError } from '@/hooks/loadError';
import { useState, useEffect, useRef, useCallback } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { Send, ArrowLeft, Loader2, Brain, Wrench, Plus, Square } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { ScrollArea } from '@/components/ui/scroll-area';
import { apiModelService } from '@/services/api/model';
import type { ModelRead } from '@/services/api/model';
import { streamSSE, type StreamEvent } from '@/services/api/sse';

type ToolCall = {
  id: string;
  type: string;
  function: { name: string; arguments: string };
};

type ChatMessage = {
  role: 'user' | 'assistant';
  content: string;
  type: 'text' | 'tool_call' | 'tool_result' | 'thinking';
  reasoningContent?: string;
  usage?: { prompt_tokens?: number; completion_tokens?: number; total_tokens?: number };
  latencyMs?: number;
  toolCalls?: ToolCall[];
  toolResult?: { toolCallId: string; functionName: string; result: unknown };
};

export default function ModelTest() {
  const reportLoadError = useLoadError();
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const [model, setModel] = useState<ModelRead | null>(null);
  const [loading, setLoading] = useState(true);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [conversationId, setConversationId] = useState<number | null>(null);
  const [streaming, setStreaming] = useState(false);
  const [currentAssistantMessage, setCurrentAssistantMessage] = useState<string>('');
  const [currentReasoning, setCurrentReasoning] = useState('');
  const [currentToolCalls, setCurrentToolCalls] = useState<ToolCall[]>([]);
  const assistantRef = useRef('');
  const reasoningRef = useRef('');
  const toolCallsRef = useRef<ToolCall[]>([]);
  const usageRef = useRef<ChatMessage['usage']>(undefined);
  const latencyRef = useRef<number | undefined>(undefined);
  const streamErrorRef = useRef<string | null>(null);
  const controllerRef = useRef<AbortController | null>(null);

  const loadModel = useCallback(async () => {
    if (!id) return;
    try {
      setLoading(true);
      const data = await apiModelService.getModel(Number(id));
      setModel(data);
    } catch {
      reportLoadError();
    } finally {
      setLoading(false);
    }
  }, [id, reportLoadError]);
  useEffect(() => {
    void loadModel();
  }, [loadModel]);

  const handleSend = async () => {
    if (!input.trim() || sending || !model) return;

    const userMessage = {
      role: 'user' as const,
      content: input,
      type: 'text' as const,
    };
    setMessages((prev) => [...prev, userMessage]);
    setInput('');
    setSending(true);
    setStreaming(true);
    assistantRef.current = '';
    reasoningRef.current = '';
    toolCallsRef.current = [];
    usageRef.current = undefined;
    latencyRef.current = undefined;
    streamErrorRef.current = null;
    setCurrentAssistantMessage('');
    setCurrentReasoning('');
    setCurrentToolCalls([]);

    try {
      controllerRef.current = new AbortController();
      const requestBody = {
        message: input,
        model_id: Number(id),
        conversation_id: conversationId || undefined,
      };
      await streamSSE<StreamEvent>('/chat/stream', requestBody, {
        signal: controllerRef.current.signal,
        onError: (error) => {
          streamErrorRef.current = error.message;
        },
        onData: (data) => {
          if (data.conversation_id) setConversationId(data.conversation_id);
          const delta = data.choices?.[0]?.delta;
          if (delta?.content) {
            assistantRef.current += delta.content;
            setCurrentAssistantMessage(assistantRef.current);
          }
          if (delta?.reasoning_content) {
            reasoningRef.current += delta.reasoning_content;
            setCurrentReasoning(reasoningRef.current);
          }
          if (delta?.tool_calls) {
            toolCallsRef.current = delta.tool_calls as ToolCall[];
            setCurrentToolCalls(toolCallsRef.current);
          }
          if (data.usage) usageRef.current = data.usage;
          if (data.latency_ms !== undefined) latencyRef.current = data.latency_ms;
        },
      });
    } catch (error) {
      if (error instanceof Error && error.name !== 'AbortError') {
        streamErrorRef.current = error.message;
      }
    } finally {
      if (
        assistantRef.current ||
        reasoningRef.current ||
        toolCallsRef.current.length ||
        usageRef.current
      ) {
        setMessages((previous) => [
          ...previous,
          {
            role: 'assistant',
            content: assistantRef.current,
            type: toolCallsRef.current.length ? 'tool_call' : 'text',
            reasoningContent: reasoningRef.current || undefined,
            toolCalls: toolCallsRef.current.length ? toolCallsRef.current : undefined,
            usage: usageRef.current,
            latencyMs: latencyRef.current,
          },
        ]);
      }
      if (streamErrorRef.current) {
        setMessages((previous) => [
          ...previous,
          { role: 'assistant', content: streamErrorRef.current ?? '模型调用失败', type: 'text' },
        ]);
      }
      controllerRef.current = null;
      setSending(false);
      setStreaming(false);
    }
  };

  const startNewConversation = () => {
    controllerRef.current?.abort();
    setConversationId(null);
    setMessages([]);
    assistantRef.current = '';
    reasoningRef.current = '';
    toolCallsRef.current = [];
    usageRef.current = undefined;
    latencyRef.current = undefined;
    streamErrorRef.current = null;
    setCurrentAssistantMessage('');
    setCurrentReasoning('');
    setCurrentToolCalls([]);
  };

  if (loading) {
    return (
      <div className="p-6">
        <div className="flex items-center justify-center h-64">
          <Loader2 className="h-8 w-8 animate-spin" />
        </div>
      </div>
    );
  }

  if (!model) {
    return (
      <div className="p-6">
        <div className="text-center">
          <h2 className="text-xl font-semibold">模型不存在</h2>
          <Button onClick={() => navigate('/models')} className="mt-4">
            <ArrowLeft className="mr-2 h-4 w-4" />
            返回模型列表
          </Button>
        </div>
      </div>
    );
  }

  return (
    <div className="p-6 space-y-6">
      <div className="flex items-center gap-2">
        <Button variant="ghost" onClick={() => navigate('/models')}>
          <ArrowLeft className="mr-2 h-4 w-4" />
          返回模型列表
        </Button>
        <h1 className="text-3xl font-bold">模型测试 - {model.name}</h1>
      </div>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <CardTitle>与模型对话</CardTitle>
          <Button variant="outline" size="sm" onClick={startNewConversation} disabled={sending}>
            <Plus className="mr-2 h-4 w-4" />
            新对话
          </Button>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="border rounded-lg p-4">
            <h3 className="font-medium mb-2">模型信息</h3>
            <div className="grid grid-cols-2 gap-4 text-sm">
              <div>
                <span className="text-muted-foreground">模型ID:</span> {model.model_id}
              </div>
              <div>
                <span className="text-muted-foreground">供应商:</span> {model.provider_name}
              </div>
              <div>
                <span className="text-muted-foreground">状态:</span> {model.status}
              </div>
              <div>
                <span className="text-muted-foreground">上下文长度:</span>{' '}
                {model.context_length.toLocaleString()}
              </div>
            </div>
          </div>

          <div className="h-96 border rounded-lg overflow-hidden">
            <ScrollArea className="h-full p-4">
              {messages.length === 0 && !streaming ? (
                <div className="text-center text-muted-foreground py-12">开始与模型对话吧</div>
              ) : (
                messages.map((message, index) => (
                  <div
                    key={index}
                    className={`mb-4 ${message.role === 'user' ? 'text-right' : 'text-left'}`}
                  >
                    {message.role === 'user' ? (
                      <div className="inline-block max-w-[80%] p-3 rounded-lg bg-primary text-primary-foreground">
                        {message.content}
                      </div>
                    ) : (
                      <div className="inline-block max-w-[80%] p-3 rounded-lg bg-muted">
                        {message.type === 'thinking' && (
                          <div className="flex items-center gap-2 mb-2">
                            <Brain className="h-4 w-4 text-blue-500" />
                            <span className="text-sm text-blue-500">模型思考中...</span>
                          </div>
                        )}
                        {message.content && (
                          <div className="whitespace-pre-wrap">{message.content}</div>
                        )}
                        {message.reasoningContent && (
                          <details className="mt-2 text-sm text-muted-foreground">
                            <summary className="flex cursor-pointer items-center gap-2">
                              <Brain className="h-4 w-4" />
                              思考过程
                            </summary>
                            <div className="mt-2 whitespace-pre-wrap">
                              {message.reasoningContent}
                            </div>
                          </details>
                        )}
                        {message.type === 'tool_call' && message.toolCalls && (
                          <div className="mt-2 p-2 bg-gray-100 rounded">
                            <div className="flex items-center gap-2 mb-1">
                              <Wrench className="h-4 w-4 text-green-500" />
                              <span className="text-sm font-medium text-green-500">工具调用</span>
                            </div>
                            {message.toolCalls.map((toolCall, toolIndex) => (
                              <div key={toolIndex} className="text-sm mt-1">
                                <div>函数: {toolCall.function.name}</div>
                                <div className="mt-1 p-1 bg-gray-200 rounded text-xs">
                                  参数: {toolCall.function.arguments}
                                </div>
                              </div>
                            ))}
                          </div>
                        )}
                        {message.type === 'tool_result' && message.toolResult && (
                          <div className="mt-2 p-2 bg-gray-100 rounded">
                            <div className="flex items-center gap-2 mb-1">
                              <Wrench className="h-4 w-4 text-purple-500" />
                              <span className="text-sm font-medium text-purple-500">工具结果</span>
                            </div>
                            <div className="text-sm">
                              <div>函数: {message.toolResult.functionName}</div>
                              <div className="mt-1 p-1 bg-gray-200 rounded text-xs">
                                结果: {JSON.stringify(message.toolResult.result, null, 2)}
                              </div>
                            </div>
                          </div>
                        )}
                        {message.usage && (
                          <div className="mt-2 text-xs text-muted-foreground">
                            Token：输入 {message.usage.prompt_tokens ?? 0} / 输出{' '}
                            {message.usage.completion_tokens ?? 0} / 总计{' '}
                            {message.usage.total_tokens ?? 0}
                            {message.latencyMs !== undefined && ` · 耗时 ${message.latencyMs} ms`}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                ))
              )}
              {streaming && (
                <div className="text-left mb-4">
                  <div className="inline-block max-w-[80%] p-3 rounded-lg bg-muted">
                    {currentAssistantMessage && (
                      <div className="whitespace-pre-wrap">{currentAssistantMessage}</div>
                    )}
                    {currentReasoning && (
                      <details className="mb-2 text-sm text-muted-foreground" open>
                        <summary className="flex cursor-pointer items-center gap-2">
                          <Brain className="h-4 w-4" />
                          思考过程
                        </summary>
                        <div className="mt-2 whitespace-pre-wrap">{currentReasoning}</div>
                      </details>
                    )}
                    {currentToolCalls.length > 0 && (
                      <div className="mt-2 p-2 bg-gray-100 rounded">
                        <div className="flex items-center gap-2 mb-1">
                          <Wrench className="h-4 w-4 text-green-500" />
                          <span className="text-sm font-medium text-green-500">工具调用</span>
                        </div>
                        {currentToolCalls.map((toolCall, toolIndex) => (
                          <div key={toolIndex} className="text-sm mt-1">
                            <div>函数: {toolCall.function.name}</div>
                            <div className="mt-1 p-1 bg-gray-200 rounded text-xs">
                              参数: {toolCall.function.arguments}
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                    {!currentAssistantMessage && currentToolCalls.length === 0 && (
                      <div className="flex items-center gap-2">
                        <Loader2 className="h-4 w-4 animate-spin" />
                        <span>模型思考中...</span>
                      </div>
                    )}
                  </div>
                </div>
              )}
            </ScrollArea>
          </div>

          <div className="flex gap-2">
            <Input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="输入您的问题..."
              onKeyPress={(e) => e.key === 'Enter' && handleSend()}
              disabled={sending}
            />
            <Button onClick={handleSend} disabled={sending || !input.trim()}>
              <Send className="h-4 w-4" />
            </Button>
            {sending && (
              <Button variant="destructive" onClick={() => controllerRef.current?.abort()}>
                <Square className="mr-2 h-4 w-4" />
                停止
              </Button>
            )}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
