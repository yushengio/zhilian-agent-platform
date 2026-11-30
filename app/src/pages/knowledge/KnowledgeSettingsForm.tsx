import KnowledgeChunkSettings from './KnowledgeChunkSettings';
import KnowledgeRetrievalSettings from './KnowledgeRetrievalSettings';
import useKnowledgeDetail from './useKnowledgeDetail';
export default function KnowledgeSettingsForm({
  vm,
}: {
  vm: ReturnType<typeof useKnowledgeDetail>;
}) {
  return (
    <div className="grid grid-cols-2 h-full gap-0">
      <KnowledgeChunkSettings vm={vm} />
      <KnowledgeRetrievalSettings vm={vm} />
    </div>
  );
}
