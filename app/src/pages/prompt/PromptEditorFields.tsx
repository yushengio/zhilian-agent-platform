import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Textarea } from '@/components/ui/textarea';
import PromptBasics from './PromptBasics';
import PromptVariables from './PromptVariables';
import usePromptEditor from './usePromptEditor';
export default function PromptEditorFields({ vm }: { vm: ReturnType<typeof usePromptEditor> }) {
  const { formData, setFormData } = vm;
  return (
    <div className="overflow-y-auto p-6 space-y-4 border-r">
      {/* 基本信息 */}
      <PromptBasics vm={vm} />

      {/* Prompt 内容 */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">Prompt 内容</CardTitle>
          <p className="text-xs text-muted-foreground">使用 {'{{变量名}}'} 插入变量</p>
        </CardHeader>
        <CardContent>
          <Textarea
            value={formData.content}
            onChange={(e) => setFormData((f) => ({ ...f, content: e.target.value }))}
            className="min-h-[200px] font-mono text-sm resize-y"
            placeholder="在此输入 Prompt 内容..."
          />
        </CardContent>
      </Card>

      {/* 变量定义 */}
      <PromptVariables vm={vm} />
    </div>
  );
}
