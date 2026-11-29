import Pagination from '@/components/Pagination';
import { TabsContent } from '@/components/ui/tabs';
import KnowledgeDocumentTable from './KnowledgeDocumentTable';
import useKnowledgeDetail from './useKnowledgeDetail';
const PAGE_SIZE = 5;
export default function KnowledgeDocumentsPanel({
  vm,
}: {
  vm: ReturnType<typeof useKnowledgeDetail>;
}) {
  const { docPage, docTotal, setDocPage } = vm;
  return (
    <TabsContent value="documents" className="flex-1 overflow-y-auto px-6 pb-6 mt-4">
      <KnowledgeDocumentTable vm={vm} />
      <div className="mt-4">
        <Pagination page={docPage} total={docTotal} pageSize={PAGE_SIZE} onChange={setDocPage} />
      </div>
    </TabsContent>
  );
}
