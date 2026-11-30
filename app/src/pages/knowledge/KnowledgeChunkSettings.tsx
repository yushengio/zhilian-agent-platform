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
import useKnowledgeDetail from './useKnowledgeDetail';
export default function KnowledgeChunkSettings({
  vm,
}: {
  vm: ReturnType<typeof useKnowledgeDetail>;
}) {
  const { configForm, setConfig } = vm;
  return (
    <div className="overflow-y-auto px-6 pb-6 space-y-4 border-r">
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">Embedding 模型</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="space-y-1.5">
            <Label>模型</Label>
            <Select
              value={configForm.embedding_model}
              onValueChange={(v) => setConfig('embedding_model', v)}
            >
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="qwen3.7-text-embedding-flash">
                  qwen3.7-text-embedding-flash
                </SelectItem>
              </SelectContent>
            </Select>
            <Label>向量维度</Label>
            <Select
              value={String(configForm.embedding_dim || 1024)}
              onValueChange={(v) => setConfig('embedding_dim', Number(v))}
            >
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {[256, 512, 768, 1024].map((dim) => (
                  <SelectItem key={dim} value={String(dim)}>
                    {dim}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </CardContent>
      </Card>
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">分段策略</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-1.5">
            <Label>分段方式</Label>
            <Select
              value={configForm.chunk_method}
              onValueChange={(v) => setConfig('chunk_method', v)}
            >
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="fixed">固定长度</SelectItem>
                <SelectItem value="sentence">按句子</SelectItem>
                <SelectItem value="paragraph">按段落</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div className="grid grid-cols-2 gap-4">
            <div className="space-y-1.5">
              <Label>分段大小（字符）</Label>
              <Input
                type="number"
                min={100}
                max={2000}
                value={configForm.chunk_size}
                onChange={(e) => setConfig('chunk_size', Number(e.target.value))}
              />
            </div>
            <div className="space-y-1.5">
              <Label>重叠大小（字符）</Label>
              <Input
                type="number"
                min={0}
                max={500}
                value={configForm.chunk_overlap}
                onChange={(e) => setConfig('chunk_overlap', Number(e.target.value))}
              />
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
