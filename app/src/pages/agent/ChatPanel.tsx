import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Send, Square } from 'lucide-react';
import ChatHistory from './ChatHistory';
import useAgentTest from './useAgentTest';
export default function ChatPanel({ vm }: { vm: ReturnType<typeof useAgentTest> }) {
  const { agent, loading, sendMessage, input, setInput, abortRef } = vm;
  if (!agent) return null;
  return (
    <Card className="flex min-h-0 flex-col">
      <CardHeader>
        <CardTitle className="text-base">对话</CardTitle>
      </CardHeader>
      <CardContent className="flex min-h-0 flex-1 flex-col gap-3">
        <ChatHistory vm={vm} />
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
            <Button aria-label="发送" onClick={() => void sendMessage()} disabled={!input.trim()}>
              <Send className="h-4 w-4" />
            </Button>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
