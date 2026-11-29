import { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, Download, User, Bot, Activity, ThumbsDown, ThumbsUp } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { conversationService } from '@/services/conversation';
import type {
  ConversationDetail as ConversationData,
  TraceStep,
} from '@/services/types/conversation';

function download(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export default function ConversationDetail() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const [conversation, setConversation] = useState<ConversationData | null>(null);
  const [loading, setLoading] = useState(true);
  const [traceId, setTraceId] = useState<number | null>(null);
  const [trace, setTrace] = useState<TraceStep[]>([]);
  const [tags, setTags] = useState('');
  const [satisfaction, setSatisfaction] = useState<'positive' | 'negative' | ''>('');
  const [commentId, setCommentId] = useState<number | null>(null);
  const [comment, setComment] = useState('');
  useEffect(() => {
    if (!id) return;
    conversationService
      .getConversation(id)
      .then((data) => {
        setConversation(data);
        setTags(data.tags.join(', '));
        setSatisfaction(data.satisfaction || '');
      })
      .catch((error) => console.error('加载对话失败:', error))
      .finally(() => setLoading(false));
  }, [id]);
  const showTrace = async (messageId: number) => {
    if (traceId === messageId) {
      setTraceId(null);
      return;
    }
    try {
      setTrace(await conversationService.getTraceSteps(messageId));
      setTraceId(messageId);
    } catch (error) {
      console.error('加载执行链路失败:', error);
    }
  };
  const saveAnnotation = async () => {
    if (!conversation) return;
    try {
      await conversationService.annotate(conversation.id, {
        satisfaction: satisfaction || null,
        tags: tags
          .split(',')
          .map((x) => x.trim())
          .filter(Boolean),
      });
      setConversation({
        ...conversation,
        tags: tags
          .split(',')
          .map((x) => x.trim())
          .filter(Boolean),
        satisfaction: satisfaction || null,
      });
    } catch (error) {
      alert(error instanceof Error ? error.message : '保存标注失败');
    }
  };
  const exportAs = async (format: 'json' | 'markdown') => {
    try {
      const file = await conversationService.exportConversation(id!, format);
      download(file.blob, file.filename);
    } catch (error) {
      console.error('导出失败:', error);
    }
  };
  const feedback = async (messageId: number, value: 'like' | 'dislike' | null) => {
    try {
      await conversationService.feedback(messageId, {
        feedback: value,
        comment: value === 'dislike' ? comment || undefined : undefined,
      });
      const updated = await conversationService.getConversation(id!);
      setConversation(updated);
      setCommentId(null);
      setComment('');
    } catch (error) {
      alert(error instanceof Error ? error.message : '提交反馈失败');
    }
  };
  if (loading || !conversation) return <div className="p-6">加载中...</div>;
  return (
    <div className="space-y-6 p-6">
      <div className="flex items-start justify-between">
        <div className="flex items-center gap-3">
          <Button variant="ghost" onClick={() => navigate('/conversations')}>
            <ArrowLeft className="mr-2 h-4 w-4" />
            返回
          </Button>
          <div>
            <h1 className="text-2xl font-bold">
              {conversation.title || `对话 #${conversation.id}`}
            </h1>
            <p className="text-sm text-muted-foreground">
              {conversation.agent_name} · {conversation.user_name || '已删除用户'} ·{' '}
              {new Date(conversation.created_at).toLocaleString('zh-CN')}
            </p>
          </div>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" onClick={() => exportAs('json')}>
            <Download className="mr-2 h-4 w-4" />
            导出 JSON
          </Button>
          <Button variant="outline" onClick={() => exportAs('markdown')}>
            导出 Markdown
          </Button>
        </div>
      </div>
      <div className="grid gap-4 md:grid-cols-4">
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">消息数</CardTitle>
          </CardHeader>
          <CardContent className="text-2xl font-bold">{conversation.message_count}</CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Token 消耗</CardTitle>
          </CardHeader>
          <CardContent className="text-2xl font-bold">
            {conversation.total_tokens.toLocaleString()}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">费用</CardTitle>
          </CardHeader>
          <CardContent className="text-2xl font-bold">
            ¥{Number(conversation.total_cost).toFixed(4)}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">平均延迟</CardTitle>
          </CardHeader>
          <CardContent className="text-2xl font-bold">{conversation.avg_latency_ms} ms</CardContent>
        </Card>
      </div>
      <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
        <Card>
          <CardHeader>
            <CardTitle>对话消息</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            {conversation.messages.map((message) => (
              <div key={message.id} className="rounded-lg border p-4">
                <div className="mb-2 flex items-center gap-2 text-sm font-medium">
                  {message.role === 'user' ? (
                    <User className="h-4 w-4" />
                  ) : message.role === 'assistant' ? (
                    <Bot className="h-4 w-4" />
                  ) : (
                    <Activity className="h-4 w-4" />
                  )}
                  {message.role} · {new Date(message.created_at).toLocaleString('zh-CN')}
                  <Badge variant={message.status === 'error' ? 'destructive' : 'outline'}>
                    {message.status}
                  </Badge>
                </div>
                <p className="whitespace-pre-wrap text-sm">{message.content}</p>
                {message.tool_calls && (
                  <pre className="mt-2 overflow-auto rounded bg-muted p-2 text-xs">
                    {JSON.stringify(message.tool_calls, null, 2)}
                  </pre>
                )}
                {message.role === 'assistant' && (
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() =>
                        feedback(message.id, message.feedback === 'like' ? null : 'like')
                      }
                    >
                      <ThumbsUp className="mr-1 h-4 w-4" />
                      {message.feedback === 'like' ? '已点赞' : '点赞'}
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => {
                        if (message.feedback === 'dislike') feedback(message.id, null);
                        else setCommentId(commentId === message.id ? null : message.id);
                      }}
                    >
                      <ThumbsDown className="mr-1 h-4 w-4" />
                      {message.feedback === 'dislike' ? '已点踩' : '点踩'}
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => showTrace(message.id)}>
                      执行链路
                    </Button>
                    {message.feedback_comment && (
                      <span className="text-xs text-muted-foreground">
                        反馈：{message.feedback_comment}
                      </span>
                    )}
                  </div>
                )}
                {commentId === message.id && (
                  <div className="mt-2 flex gap-2">
                    <Textarea
                      value={comment}
                      maxLength={500}
                      placeholder="点踩原因（可选）"
                      onChange={(e) => setComment(e.target.value)}
                    />
                    <Button onClick={() => feedback(message.id, 'dislike')}>提交</Button>
                  </div>
                )}
                {traceId === message.id && (
                  <div className="mt-3 space-y-2 border-l-2 pl-4">
                    {trace.map((step, index) => (
                      <div key={`${step.type}-${index}`} className="rounded bg-muted/50 p-3">
                        <div className="flex justify-between font-medium">
                          <span>{step.name}</span>
                          <Badge variant="outline">{step.duration_ms} ms</Badge>
                        </div>
                        <div className="text-xs text-muted-foreground">{step.type}</div>
                        <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap text-xs">
                          {JSON.stringify(step.detail, null, 2)}
                        </pre>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>会话标注</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <label className="block text-sm">
              满意度
              <select
                className="mt-1 w-full rounded-md border bg-background p-2"
                value={satisfaction}
                onChange={(e) => setSatisfaction(e.target.value as 'positive' | 'negative' | '')}
              >
                <option value="">未标注</option>
                <option value="positive">满意</option>
                <option value="negative">不满意</option>
              </select>
            </label>
            <label className="block text-sm">
              标签（逗号分隔）
              <Input
                className="mt-1"
                value={tags}
                maxLength={250}
                placeholder="已解决, 需跟进"
                onChange={(e) => setTags(e.target.value)}
              />
            </label>
            <Button onClick={saveAnnotation}>保存标注</Button>
            <div className="flex flex-wrap gap-1">
              {conversation.tags.map((tag) => (
                <Badge variant="outline" key={tag}>
                  {tag}
                </Badge>
              ))}
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
