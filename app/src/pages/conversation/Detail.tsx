import ConversationView from './ConversationView';
import useConversationDetail from './useConversationDetail';
export default function ConversationDetail() {
  const vm = useConversationDetail();
  const { conversation } = vm;
  if (vm.loading || !conversation) return <div className="p-6">加载中...</div>;
  return <ConversationView vm={vm} />;
}
