import { TabsContent } from '@/components/ui/tabs';
import KnowledgeSettingsForm from './KnowledgeSettingsForm';
import useKnowledgeDetail from './useKnowledgeDetail';
export default function KnowledgeSettingsPanel({
  vm,
}: {
  vm: ReturnType<typeof useKnowledgeDetail>;
}) {
  return (
    <TabsContent value="config" className="flex-1 overflow-hidden mt-4">
      <KnowledgeSettingsForm vm={vm} />
    </TabsContent>
  );
}
