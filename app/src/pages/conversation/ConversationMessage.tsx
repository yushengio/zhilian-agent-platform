import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Textarea } from '@/components/ui/textarea';
import { Activity, Bot, ThumbsDown, ThumbsUp, User } from 'lucide-react';
import useConversationDetail from './useConversationDetail';
import { formatCosts } from '@/services/types/analytics';

export default function ConversationMessage({
  vm,
  message,
}: {
  vm: ReturnType<typeof useConversationDetail>;
  message: NonNullable<
    ReturnType<typeof useConversationDetail>['conversation']
  >['messages'][number];
}) {
  const { feedback, setCommentId, commentId, showTrace, comment, setComment, traceId, trace } = vm;
  return (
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
      {message.role === 'assistant' && (
        <p className="mt-2 text-xs text-muted-foreground">
          费用：{formatCosts(message.costs_by_currency, message.cost, message.currency)}
        </p>
      )}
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
            onClick={() => feedback(message.id, message.feedback === 'like' ? null : 'like')}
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
            <span className="text-xs text-muted-foreground">反馈：{message.feedback_comment}</span>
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
  );
}
