import PermissionButton from '@/components/PermissionButton';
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
import { Loader2, Save } from 'lucide-react';
import useKnowledgeDetail from './useKnowledgeDetail';
export default function KnowledgeRetrievalSettings({
  vm,
}: {
  vm: ReturnType<typeof useKnowledgeDetail>;
}) {
  const { configForm, setConfig, handleSaveConfig, configSaving, reindexRequired, handleReindex } =
    vm;
  return (
    <div className="overflow-y-auto px-6 pb-6 space-y-4">
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">检索策略</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-1.5">
            <Label>检索方式</Label>
            <Select
              value={configForm.retrieval_strategy}
              onValueChange={(v) => setConfig('retrieval_strategy', v)}
            >
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="vector">向量检索</SelectItem>
                <SelectItem value="fulltext">全文检索</SelectItem>
                <SelectItem value="hybrid">混合检索</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div className="grid grid-cols-2 gap-4">
            <div className="space-y-1.5">
              <Label>Top K</Label>
              <Input
                type="number"
                min={1}
                max={20}
                value={configForm.top_k}
                onChange={(e) => setConfig('top_k', Number(e.target.value))}
              />
            </div>
            <div className="space-y-1.5">
              <Label>相似度阈值</Label>
              <Input
                type="number"
                min={0}
                max={1}
                step={0.05}
                value={configForm.similarity_threshold}
                onChange={(e) => setConfig('similarity_threshold', Number(e.target.value))}
              />
            </div>
          </div>
        </CardContent>
      </Card>
      <PermissionButton code="knowledge:update" onClick={handleSaveConfig} disabled={configSaving}>
        {configSaving ? (
          <Loader2 className="h-4 w-4 mr-2 animate-spin" />
        ) : (
          <Save className="h-4 w-4 mr-2" />
        )}
        保存配置
      </PermissionButton>
      {reindexRequired && (
        <div className="space-y-2 rounded border border-amber-300 bg-amber-50 p-3">
          <p>
            &#x914d;&#x7f6e;&#x5df2;&#x4fee;&#x6539;&#xff0c;&#x9700;&#x8981;&#x91cd;&#x5efa;&#x7d22;&#x5f15;&#x540e;&#x751f;&#x6548;
          </p>
          <PermissionButton code="knowledge:update" onClick={handleReindex}>
            &#x7acb;&#x5373;&#x91cd;&#x5efa;
          </PermissionButton>
        </div>
      )}
    </div>
  );
}
