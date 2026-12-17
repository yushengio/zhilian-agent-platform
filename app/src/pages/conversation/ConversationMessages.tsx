import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import ConversationMessage from './ConversationMessage';
import useConversationDetail from './useConversationDetail';
export default function ConversationMessages({
  vm,
}: {
  vm: ReturnType<typeof useConversationDetail>;
}) {
  const { conversation } = vm;
  if (!conversation) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle>对话消息</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        {conversation.messages.map((message) => (
          <ConversationMessage key={message.id} vm={vm} message={message} />
        ))}
      </CardContent>
    </Card>
  );
}
