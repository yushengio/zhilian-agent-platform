import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { ArrowLeft, Download } from 'lucide-react';
import ConversationAnnotation from './ConversationAnnotation';
import useConversationDetail from './useConversationDetail';
import { formatCosts } from '@/services/types/analytics';
export default function ConversationView({ vm }: { vm: ReturnType<typeof useConversationDetail> }) {
  const { navigate, conversation, exportAs } = vm;
  if (!conversation) return null;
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
            {formatCosts(
              conversation.costs_by_currency,
              conversation.total_cost,
              conversation.currency,
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">平均延迟</CardTitle>
          </CardHeader>
          <CardContent className="text-2xl font-bold">{conversation.avg_latency_ms} ms</CardContent>
        </Card>
      </div>
      <ConversationAnnotation vm={vm} />
    </div>
  );
}
