import PromptEditorFields from './PromptEditorFields';
import PromptPreviewArea from './PromptPreviewArea';
import usePromptEditor from './usePromptEditor';
export default function PromptEditorLayout({ vm }: { vm: ReturnType<typeof usePromptEditor> }) {
  return (
    <div className="flex-1 overflow-hidden grid grid-cols-2 gap-0">
      {/* 左：表单 */}
      <PromptEditorFields vm={vm} />

      {/* 右：预览 & 测试 */}
      <PromptPreviewArea vm={vm} />
    </div>
  );
}
