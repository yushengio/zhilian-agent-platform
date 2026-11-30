import PromptPreview from './PromptPreview';
import usePromptEditor from './usePromptEditor';
export default function PromptPreviewArea({ vm }: { vm: ReturnType<typeof usePromptEditor> }) {
  return (
    <div className="overflow-y-auto p-6">
      <PromptPreview vm={vm} />
    </div>
  );
}
