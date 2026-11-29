import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import ConversationMessages from './ConversationMessages';
import useConversationDetail from './useConversationDetail';
export default function ConversationAnnotation({
  vm,
}: {
  vm: ReturnType<typeof useConversationDetail>;
}) {
  const { conversation, satisfaction, setSatisfaction, tags, setTags, saveAnnotation } = vm;
  if (!conversation) return null;
  return (
    <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
      <ConversationMessages vm={vm} />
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
  );
}
