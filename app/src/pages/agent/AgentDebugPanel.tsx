import { Badge } from '@/components/ui/badge';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Loader2 } from 'lucide-react';
import useAgentTest from './useAgentTest';
import { formatCosts } from '@/services/types/analytics';
export default function AgentDebugPanel({ vm }: { vm: ReturnType<typeof useAgentTest> }) {
  const { rawEvents, doneStats, lastUsage, retrieval, toolEvents, loading } = vm;
  return (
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
                [
                  'conversation',
                  'retrieval',
                  'reasoning',
                  'usage',
                  'done',
                  'error',
                  'debug',
                ].includes(item.event),
              )
              .map((item, index) => (
                <div key={index} className="rounded border p-3 text-sm">
                  <div className="flex justify-between">
                    <Badge variant="outline">{item.event}</Badge>
                    <span className="text-muted-foreground">{item.data.latency_ms ?? ''} ms</span>
                  </div>
                  <pre className="mt-2 whitespace-pre-wrap text-xs">
                    {JSON.stringify(item.data, null, 2)}
                  </pre>
                </div>
              ))}
            <div className="pt-3 text-sm text-muted-foreground">
              {doneStats
                ? `本轮总计 ${doneStats.total_tokens ?? 0} tokens · 费用 ${formatCosts(doneStats.costs_by_currency, doneStats.cost ?? '0', doneStats.currency)} · 耗时 ${doneStats.latency_ms ?? 0} ms`
                : lastUsage
                  ? `最近一轮 token：${lastUsage.prompt_tokens ?? 0} 输入 / ${lastUsage.completion_tokens ?? 0} 输出`
                  : '等待模型响应'}
            </div>
          </TabsContent>
          <TabsContent value="knowledge" className="space-y-2">
            {retrieval?.length ? (
              retrieval.map((chunk, index) => (
                <div key={chunk.segment_id} title={chunk.content} className="rounded border p-3">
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
              <p className="py-6 text-center text-sm text-muted-foreground">本轮没有检索到资料</p>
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
  );
}
