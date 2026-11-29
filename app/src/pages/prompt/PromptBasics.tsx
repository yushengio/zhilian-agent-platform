import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Plus } from 'lucide-react';
import usePromptEditor from './usePromptEditor';
const CATEGORIES = [
  { value: 'customer-service', label: '客服' },
  { value: 'development', label: '开发' },
  { value: 'marketing', label: '营销' },
  { value: 'analysis', label: '分析' },
  { value: 'sales', label: '销售' },
  { value: 'technical', label: '技术' },
  { value: 'content', label: '内容' },
  { value: 'general', label: '通用' },
  { value: 'other', label: '其他' },
];

export default function PromptBasics({ vm }: { vm: ReturnType<typeof usePromptEditor> }) {
  const { formData, setFormData, removeTag, newTag, setNewTag, addTag } = vm;
  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-base">基本信息</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="space-y-1.5">
          <Label>
            名称 <span className="text-destructive">*</span>
          </Label>
          <Input
            value={formData.name}
            onChange={(e) => setFormData((f) => ({ ...f, name: e.target.value }))}
            placeholder="客服对话模板"
          />
        </div>
        <div className="space-y-1.5">
          <Label>描述</Label>
          <Input
            value={formData.description}
            onChange={(e) => setFormData((f) => ({ ...f, description: e.target.value }))}
            placeholder="简要描述此 Prompt 的用途"
          />
        </div>
        <div className="space-y-1.5">
          <Label>分类</Label>
          <Select
            value={formData.category}
            onValueChange={(v) => setFormData((f) => ({ ...f, category: v }))}
          >
            <SelectTrigger>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {CATEGORIES.map((c) => (
                <SelectItem key={c.value} value={c.value}>
                  {c.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-1.5">
          <Label>标签</Label>
          <div className="flex flex-wrap gap-1.5 mb-1.5">
            {formData.tags.map((tag) => (
              <Badge
                key={tag}
                variant="secondary"
                className="cursor-pointer gap-1"
                onClick={() => removeTag(tag)}
              >
                {tag} <span className="text-muted-foreground">×</span>
              </Badge>
            ))}
          </div>
          <div className="flex gap-2">
            <Input
              value={newTag}
              onChange={(e) => setNewTag(e.target.value)}
              placeholder="输入标签后回车"
              onKeyDown={(e) => e.key === 'Enter' && (e.preventDefault(), addTag())}
            />
            <Button type="button" variant="outline" size="sm" onClick={addTag}>
              <Plus className="h-4 w-4" />
            </Button>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
