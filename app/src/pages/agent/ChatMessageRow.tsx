import ChatAnswer from './ChatAnswer';
import useAgentTest from './useAgentTest';
export default function ChatMessageRow({
  vm,
  item,
  index,
}: {
  vm: ReturnType<typeof useAgentTest>;
  item: ReturnType<typeof useAgentTest>['messages'][number];
  index: number;
}) {
  return (
    <div
      key={`${index}-${item.role}`}
      className={`flex ${item.role === 'user' ? 'justify-end' : 'justify-start'}`}
    >
      <ChatAnswer vm={vm} item={item} index={index} />
    </div>
  );
}
