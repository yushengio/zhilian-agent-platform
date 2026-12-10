import { Button } from '@/components/ui/button';
import { ArrowLeft, Plus } from 'lucide-react';
import AgentChatWorkspace from './AgentChatWorkspace';
import useAgentTest from './useAgentTest';
import AgentVariableInputs from './AgentVariableInputs';
export default function AgentTest() {
  const vm = useAgentTest();
  const { navigate, agentId, agent, modelName, useDraft, setUseDraft, newConversation } = vm;
  if (!agent) return <div className="p-6">加载 Agent 中...</div>;
  return (
    <div className="flex h-full flex-col p-6 gap-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <Button variant="ghost" size="sm" onClick={() => navigate(`/agents/${agentId}`)}>
            <ArrowLeft className="mr-2 h-4 w-4" />
            返回 Agent
          </Button>
          <div>
            <h1 className="text-xl font-bold">测试对话：{agent.name}</h1>
            <p className="text-sm text-muted-foreground">模型：{modelName}</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Button
            variant={useDraft ? 'default' : 'outline'}
            disabled={vm.loading || vm.conversationId !== null}
            size="sm"
            onClick={() => setUseDraft(true)}
          >
            草稿配置
          </Button>
          <Button
            variant={!useDraft ? 'default' : 'outline'}
            disabled={vm.loading || vm.conversationId !== null}
            size="sm"
            onClick={() => setUseDraft(false)}
          >
            已发布版本
          </Button>
          <Button variant="outline" size="sm" onClick={newConversation}>
            <Plus className="mr-1 h-4 w-4" />
            新对话
          </Button>
        </div>
      </div>

      <AgentVariableInputs
        definitions={vm.variableDefinitions}
        values={vm.variableValues}
        locked={vm.loading || vm.conversationId !== null}
        onChange={(name, value) =>
          vm.setVariableValues((current) => ({ ...current, [name]: value }))
        }
        error={vm.variableError}
      />
      <AgentChatWorkspace vm={vm} />
    </div>
  );
}
