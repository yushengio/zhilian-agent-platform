import ChatPanel from './ChatPanel';
import AgentDebugPanel from './AgentDebugPanel';
import useAgentTest from './useAgentTest';
export default function AgentChatWorkspace({ vm }: { vm: ReturnType<typeof useAgentTest> }) {
  const { agent } = vm;
  if (!agent) return null;
  return (
    <div className="grid min-h-0 flex-1 grid-cols-2 gap-4">
      <ChatPanel vm={vm} />

      <AgentDebugPanel vm={vm} />
    </div>
  );
}
