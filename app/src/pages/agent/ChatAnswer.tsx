import { Button } from '@/components/ui/button';
import { Copy, ThumbsDown, ThumbsUp } from 'lucide-react';
import ReactMarkdown, { defaultUrlTransform } from 'react-markdown';
import remarkGfm from 'remark-gfm';
import useAgentTest from './useAgentTest';

export default function ChatAnswer({
  vm,
  item,
  index,
}: {
  vm: ReturnType<typeof useAgentTest>;
  item: ReturnType<typeof useAgentTest>['messages'][number];
  index: number;
}) {
  const { markdownComponents, loading, messages, submitFeedback } = vm;
  return (
    <div
      className={`max-w-[88%] rounded-lg p-3 ${item.role === 'user' ? 'bg-primary text-primary-foreground' : 'bg-muted'}`}
    >
      {item.role === 'assistant' ? (
        <div className="prose prose-sm dark:prose-invert max-w-none">
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            components={markdownComponents}
            urlTransform={(url) => (url.startsWith('citation:') ? url : defaultUrlTransform(url))}
          >
            {(item.content || (loading && index === messages.length - 1 ? '…' : '')).replace(
              /\[(\d+)\]/g,
              '[$1](citation:$1)',
            )}
          </ReactMarkdown>
        </div>
      ) : (
        <p className="whitespace-pre-wrap text-sm">{item.content}</p>
      )}
      {item.role === 'assistant' && item.reasoning && (
        <details className="mt-2 text-xs text-muted-foreground">
          <summary>推理内容</summary>
          <p className="whitespace-pre-wrap pt-2">{item.reasoning}</p>
        </details>
      )}
      {item.role === 'assistant' && item.content && (
        <Button
          className="mt-2 h-7"
          size="sm"
          variant="ghost"
          onClick={() => void navigator.clipboard.writeText(item.content)}
        >
          <Copy className="mr-1 h-3 w-3" />
          复制
        </Button>
      )}
      {item.role === 'assistant' && item.id && (
        <div className="mt-2 flex gap-1">
          <Button
            size="sm"
            variant="ghost"
            aria-label="点赞回答"
            onClick={() => void submitFeedback(item, 'like')}
          >
            <ThumbsUp className={`h-4 w-4 ${item.feedback === 'like' ? 'text-primary' : ''}`} />
          </Button>
          <Button
            size="sm"
            variant="ghost"
            aria-label="点踩回答"
            onClick={() => void submitFeedback(item, 'dislike')}
          >
            <ThumbsDown
              className={`h-4 w-4 ${item.feedback === 'dislike' ? 'text-destructive' : ''}`}
            />
          </Button>
        </div>
      )}
    </div>
  );
}
