import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Plus, Trash2 } from 'lucide-react';
import usePromptEditor from './usePromptEditor';
export default function PromptVariables({ vm }: { vm: ReturnType<typeof usePromptEditor> }) {
  const { formData, removeVariable, newVar, setNewVar, addVariable } = vm;
  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-base">变量定义</CardTitle>
        <p className="text-xs text-muted-foreground">定义 Prompt 中使用的 {'{{变量}}'}</p>
      </CardHeader>
      <CardContent className="space-y-3">
        {formData.variables.length === 0 ? (
          <p className="text-sm text-muted-foreground text-center py-2">暂无变量</p>
        ) : (
          <div className="space-y-2">
            {formData.variables.map((v) => (
              <div
                key={v.name}
                className="flex items-center gap-2 p-2.5 border rounded-md text-sm bg-muted/30"
              >
                <code className="font-mono font-medium text-primary">{`{{${v.name}}}`}</code>
                <Badge variant="outline" className="text-xs">
                  {v.type}
                </Badge>
                {v.required && (
                  <Badge variant="outline" className="text-xs text-orange-600 border-orange-300">
                    必填
                  </Badge>
                )}
                <span className="text-muted-foreground flex-1 truncate">{v.description}</span>
                <Button variant="ghost" size="sm" onClick={() => removeVariable(v.name)}>
                  <Trash2 className="h-3.5 w-3.5" />
                </Button>
              </div>
            ))}
          </div>
        )}
        {/* 新增变量行 */}
        <div className="grid grid-cols-12 gap-2 pt-1">
          <Input
            className="col-span-3"
            placeholder="变量名"
            value={newVar.name}
            onChange={(e) => setNewVar((v) => ({ ...v, name: e.target.value }))}
          />
          <Select
            value={newVar.type}
            onValueChange={(v) => setNewVar((nv) => ({ ...nv, type: v }))}
          >
            <SelectTrigger className="col-span-3">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="string">string</SelectItem>
              <SelectItem value="number">number</SelectItem>
              <SelectItem value="boolean">boolean</SelectItem>
              <SelectItem value="text">text</SelectItem>
            </SelectContent>
          </Select>
          <Input
            className="col-span-5"
            placeholder="描述（必填）"
            value={newVar.description}
            onChange={(e) => setNewVar((v) => ({ ...v, description: e.target.value }))}
            onKeyDown={(e) => e.key === 'Enter' && (e.preventDefault(), addVariable())}
          />
          <Button type="button" variant="outline" className="col-span-1" onClick={addVariable}>
            <Plus className="h-4 w-4" />
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
