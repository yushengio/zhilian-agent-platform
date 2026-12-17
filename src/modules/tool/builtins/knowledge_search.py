from .base import Builtin, parameters


class KnowledgeSearch(Builtin):
    name = "knowledge_search"
    description = "在当前 Agent 绑定的知识库中检索资料。"
    parameters = parameters(
        {
            "query": {"type": "string", "maxLength": 4000},
            "top_k": {"type": "integer", "minimum": 1, "maximum": 10, "default": 5},
        },
        ["query"],
    )

    async def run(self, args, ctx):
        kb_ids = ctx.get("knowledge_base_ids") or args.get("knowledge_base_ids") or []
        if not kb_ids:
            return "当前 Agent 没有绑定知识库。"
        db = ctx.get("db")
        if db is None:
            raise ValueError("检索知识库需要数据库上下文")
        from src.modules.knowledge.retrieval import retrieve
        from src.modules.usage.service import UsageContext

        chunks = await retrieve(
            db,
            kb_ids,
            args["query"],
            strategy=ctx.get("retrieval_strategy", "hybrid"),
            top_k=min(10, max(1, int(args.get("top_k", 5)))),
            similarity_threshold=ctx.get("similarity_threshold", 0.5),
            usage_ctx=UsageContext(
                source="embedding_query",
                user_id=ctx.get("user_id"),
                agent_id=ctx.get("agent_id"),
                conversation_id=ctx.get("conversation_id"),
                message_id=ctx.get("message_id"),
            ),
            count_hits=True,
        )
        if not chunks:
            return "没有找到相关资料。"
        return "\n".join(
            f"[{index}] {chunk.document_name} 第 {chunk.position + 1} 段：{chunk.content}"
            for index, chunk in enumerate(chunks, 1)
        )
