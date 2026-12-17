import ChatMessageRow from './ChatMessageRow';
import useAgentTest from './useAgentTest';
export default function ChatHistory({ vm }: { vm: ReturnType<typeof useAgentTest> }) {
  const { scrollRef, messages, agent } = vm;
  if (!agent) return null;
  return (
    <div ref={scrollRef} className="flex-1 space-y-3 overflow-y-auto rounded border p-4">
      {messages.length === 0 && agent.config?.welcome_message && (
        <p className="text-sm text-muted-foreground">{agent.config.welcome_message}</p>
      )}
      {messages.map((item, index) => (
        <ChatMessageRow key={`${index}-${item.role}`} vm={vm} item={item} index={index} />
      ))}
    </div>
  );
}
