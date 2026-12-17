import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { TabsContent } from '@/components/ui/tabs';
import useKnowledgeDetail from './useKnowledgeDetail';
export default function KnowledgeOverview({ vm }: { vm: ReturnType<typeof useKnowledgeDetail> }) {
  const { kb, statusBadge } = vm;
  if (!kb) return null;
  return (
    <TabsContent value="overview" className="flex-1 overflow-y-auto px-6 pb-6 mt-4 space-y-4">
      <div className="grid grid-cols-4 gap-4">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">文档数</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">{kb.document_count}</div>
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">分段数</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">{kb.segment_count.toLocaleString()}</div>
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Embedding 模型</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-sm font-medium">{kb.embedding_model}</div>
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">状态</CardTitle>
          </CardHeader>
          <CardContent>{statusBadge(kb.status)}</CardContent>
        </Card>
      </div>
      <Card>
        <CardHeader>
          <CardTitle>详细信息</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          {[
            [
              '分段方式',
              kb.chunk_method === 'fixed'
                ? '固定长度'
                : kb.chunk_method === 'sentence'
                  ? '按句子'
                  : '按段落',
            ],
            ['分段大小', `${kb.chunk_size} tokens`],
            ['重叠大小', `${kb.chunk_overlap} tokens`],
            [
              '检索策略',
              kb.retrieval_strategy === 'vector'
                ? '向量检索'
                : kb.retrieval_strategy === 'fulltext'
                  ? '全文检索'
                  : '混合检索',
            ],
            ['Top K', String(kb.top_k)],
            ['相似度阈值', String(kb.similarity_threshold)],
            ['创建人', kb.created_by || '-'],
            ['创建时间', new Date(kb.created_at).toLocaleString('zh-CN')],
            ['更新时间', new Date(kb.updated_at).toLocaleString('zh-CN')],
            [
              '最后索引时间',
              kb.last_indexed_at ? new Date(kb.last_indexed_at).toLocaleString('zh-CN') : '-',
            ],
          ].map(([label, value]) => (
            <div key={label} className="flex justify-between py-1 border-b last:border-0">
              <span className="text-muted-foreground">{label}</span>
              <span>{value}</span>
            </div>
          ))}
        </CardContent>
      </Card>
    </TabsContent>
  );
}
