import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Textarea } from '@/components/ui/textarea';
import usePromptEditor from './usePromptEditor';
export default function PromptPreview({ vm }: { vm: ReturnType<typeof usePromptEditor> }) {
  const { previewContent, formData, testValues, setTestValues } = vm;
  return (
    <Card className="h-full flex flex-col">
      <CardHeader className="pb-3 shrink-0">
        <CardTitle className="text-base">预览 / 测试</CardTitle>
      </CardHeader>
      <CardContent className="flex-1 min-h-0">
        <Tabs defaultValue="preview" className="h-full flex flex-col">
          <TabsList className="grid w-full grid-cols-2 shrink-0">
            <TabsTrigger value="preview">渲染预览</TabsTrigger>
            <TabsTrigger value="test">填写变量</TabsTrigger>
          </TabsList>

          <TabsContent value="preview" className="flex-1 overflow-y-auto mt-3">
            <div className="p-4 border rounded-lg bg-muted/50 min-h-[200px]">
              <pre className="text-sm whitespace-pre-wrap leading-relaxed">
                {previewContent || '（内容为空）'}
              </pre>
            </div>
            {formData.variables.length > 0 && (
              <p className="text-xs text-muted-foreground mt-2">
                提示：在「填写变量」标签页输入测试值，预览将实时更新
              </p>
            )}
          </TabsContent>

          <TabsContent value="test" className="space-y-3 mt-3 overflow-y-auto">
            {formData.variables.length === 0 ? (
              <p className="text-sm text-muted-foreground text-center py-8">
                在左侧「变量定义」中添加变量后，可在此填写测试值
              </p>
            ) : (
              formData.variables.map((v) => (
                <div key={v.name} className="space-y-1.5">
                  <Label className="flex items-center gap-1.5">
                    <code className="text-xs font-mono text-primary">{`{{${v.name}}}`}</code>
                    <span className="text-muted-foreground text-xs">— {v.description}</span>
                    {v.required && <span className="text-destructive text-xs">*</span>}
                  </Label>
                  {v.type === 'text' ? (
                    <Textarea
                      placeholder={v.default_value ?? `输入 ${v.name}`}
                      value={testValues[v.name] ?? ''}
                      onChange={(e) => setTestValues((tv) => ({ ...tv, [v.name]: e.target.value }))}
                      className="text-sm"
                      rows={3}
                    />
                  ) : (
                    <Input
                      placeholder={v.default_value ?? `输入 ${v.name}`}
                      value={testValues[v.name] ?? ''}
                      onChange={(e) => setTestValues((tv) => ({ ...tv, [v.name]: e.target.value }))}
                    />
                  )}
                </div>
              ))
            )}
          </TabsContent>
        </Tabs>
      </CardContent>
    </Card>
  );
}
