import asyncio
import hashlib
import json
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal

import anyio
from loguru import logger
from sqlalchemy import case, func, select, update
from sqlalchemy.orm import selectinload

from src.core.exceptions import BizException
from src.infra.database import AsyncSessionLocal
from src.infra.llm_client import (
    LLMOutputLimitError,
    LLMTarget,
    calculate_cost,
    chat_stream,
    resolve_target,
)
from src.modules.agent.model import Agent, AgentVersion
from src.modules.agent.schema import AgentConfigSchema
from src.modules.agent.variables import (
    prepare_variables,
    render_prompt,
    resolve_variables,
)
from src.modules.agent.version_snapshot import read_snapshot
from src.modules.conversation.model import Conversation, Message
from src.modules.knowledge.processing.parsers import count_tokens
from src.modules.knowledge.retrieval import RetrievedChunk, retrieve
from src.modules.model.model import LLMModel
from src.modules.tool.builtins.registry import BUILTINS, run_builtin
from src.modules.tool.executor import ToolExecutionResult, execute_tool
from src.modules.tool.model import Tool, ToolCallLog
from src.modules.usage.model import LLMUsageLog
from src.modules.usage.money import currency_key
from src.modules.usage.service import UsageContext


@dataclass
class RuntimeContext:
    agent_id: int
    agent_name: str
    agent_version: str
    user_id: int | None
    config: AgentConfigSchema
    target: LLMTarget
    conversation_id: int
    user_message_id: int
    history: list[dict]
    tools: list[Tool]
    source: str = "agent_debug"
    api_key_id: int | None = None
    rag_tool_allowed: bool = True
    variables: dict | None = None
    variable_warnings: list[str] = field(default_factory=list)


def _event(name: str, data: dict) -> str:
    return (
        f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"
    )


def _turn_groups(messages: list[dict]) -> list[list[dict]]:
    groups: list[list[dict]] = []
    for message in messages:
        if message.get("role") == "user":
            groups.append([message])
        elif groups:
            groups[-1].append(message)
    return groups


def _trim_history(
    messages: list[dict],
    max_turns: int,
    context_length: int,
    system: dict,
    current: dict,
) -> list[dict]:
    groups = _turn_groups(messages)[-max_turns:]
    # 每组只计一次数，保留 JSON 列表边界和分隔符的计数开销。
    base = count_tokens(json.dumps([system, current], ensure_ascii=False))
    weights = [
        count_tokens(json.dumps(group, ensure_ascii=False)[1:-1]) + count_tokens(", ")
        for group in groups
    ]
    total = base + sum(weights)
    first = 0
    while first < len(groups) and total > int(context_length * 0.8):
        total -= weights[first]
        first += 1
    return [item for group in groups[first:] for item in group]


async def prepare_agent_chat(
    db,
    agent_id: int,
    user_id: int | None,
    *,
    message: str,
    conversation_id: int | None,
    use_draft: bool,
    source: str = "debug",
    api_key_id: int | None = None,
    variables: dict | None = None,
) -> RuntimeContext:
    agent = await db.scalar(
        select(Agent).options(selectinload(Agent.versions)).where(Agent.id == agent_id)
    )
    if agent is None:
        raise BizException(code=45001, message="Agent 不存在")
    model_id = agent.model_id
    if use_draft:
        config_data = agent.config or {}
        version_name = agent.version
    else:
        published = await db.scalar(
            select(AgentVersion).where(
                AgentVersion.agent_id == agent_id, AgentVersion.is_current.is_(True)
            )
        )
        if published is None:
            raise BizException(code=45006, message="Agent 尚未发布版本")
        config_data, model_id, model_source = read_snapshot(
            published.config, agent.model_id
        )
        if model_source == "legacy_unknown":
            logger.warning(
                "历史Agent版本缺少模型快照，暂使用当前关联；修改草稿前将冻结当前值"
            )
        version_name = published.version
    config = AgentConfigSchema.model_validate(config_data)

    if model_id is None:
        model_id = await db.scalar(
            select(LLMModel.id)
            .where(LLMModel.is_default.is_(True), LLMModel.status == "available")
            .limit(1)
        )
    if model_id is None:
        raise BizException(code=45007, message="Agent 未配置模型且没有可用默认模型")
    target = await resolve_target(db, model_id)
    existing = None
    if conversation_id is not None:
        existing = await db.scalar(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.agent_id == agent_id,
                Conversation.user_id == user_id,
                Conversation.source == source,
                Conversation.api_key_id == api_key_id,
            )
        )
        if existing is None:
            raise BizException(code=45008, message="对话不存在或无权访问")

    if existing is not None:
        values = existing.variables
        if variables is not None:
            requested = resolve_variables(config.variables, variables)
            if requested != (values or {}):
                raise BizException(code=45011, message="会话变量不可修改，请新开会话")
        if values is None or not config.variables:
            rendered, warnings = config.system_prompt, []
        else:
            rendered, warnings = render_prompt(
                config.system_prompt, values, {v.name for v in config.variables}
            )
    else:
        rendered, values, warnings = prepare_variables(
            config.system_prompt, config.variables, variables
        )
    config = config.model_copy(update={"system_prompt": rendered})

    enabled_tools: list[Tool] = []
    rag_tool_status = await db.scalar(
        select(Tool.status).where(
            Tool.name == "knowledge_search", Tool.type == "builtin"
        )
    )
    if config.tools_enabled and config.tool_ids:
        enabled_tools = list(
            (
                await db.scalars(
                    select(Tool).where(
                        Tool.id.in_(config.tool_ids), Tool.status == "enabled"
                    )
                )
            ).all()
        )
    async with AsyncSessionLocal() as session:
        if conversation_id is None:
            conversation = Conversation(
                agent_id=agent.id,
                agent_name=agent.name,
                agent_version=version_name,
                user_id=user_id,
                source=source,
                api_key_id=api_key_id,
                title=message[:50],
                status="active",
                tags=[],
                variables=values,
            )
            session.add(conversation)
            await session.flush()
        else:
            conversation = await session.get(Conversation, conversation_id)
        user_message = Message(
            conversation_id=conversation.id,
            role="user",
            content=message,
            status="success",
        )
        session.add(user_message)
        await session.flush()
        if api_key_id is not None:
            session.expire(conversation, ["api_key_id"])
        conversation.message_count += 1
        conversation.last_message_at = datetime.now(timezone.utc).replace(tzinfo=None)
        await session.commit()
        conversation_id = conversation.id
        message_id = user_message.id
        history_records = list(
            (
                await session.scalars(
                    select(Message)
                    .where(
                        Message.conversation_id == conversation_id,
                        Message.id != message_id,
                    )
                    .order_by(Message.id)
                )
            ).all()
        )
        history = []
        replayable_calls = set()
        for index, item in enumerate(history_records):
            if item.role == "tool" and item.tool_call_id not in replayable_calls:
                continue
            if item.role != "tool":
                replayable_calls = set()
            payload = {"role": item.role, "content": item.content}
            if item.tool_calls:
                matched_results = set()
                for following in history_records[index + 1 :]:
                    if following.role != "tool":
                        break
                    matched_results.add(following.tool_call_id)
                # 中断时保留原始审计消息，SDK历史只回放已有结果的调用，不重执行缺失工具。
                complete = [
                    call
                    for call in item.tool_calls
                    if call.get("id") in matched_results
                ]
                if complete:
                    payload["tool_calls"] = complete
                    replayable_calls.update(call["id"] for call in complete)
            if item.tool_call_id:
                payload["tool_call_id"] = item.tool_call_id
            history.append(payload)

    return RuntimeContext(
        agent_id=agent_id,
        agent_name=agent.name,
        agent_version=version_name,
        user_id=user_id,
        config=config,
        target=target,
        conversation_id=conversation_id,
        user_message_id=message_id,
        history=history,
        tools=enabled_tools,
        source="agent_api" if source == "api" else "agent_debug",
        api_key_id=api_key_id,
        rag_tool_allowed=rag_tool_status != "disabled",
        variables=values,
        variable_warnings=warnings,
    )


def _tool_definitions(context: RuntimeContext, allow_tools: bool) -> list[dict] | None:
    definitions = (
        [
            {"type": "function", "function": item.function_definition}
            for item in context.tools
            if item.function_definition and item.status == "enabled"
        ]
        if context.config.tools_enabled and allow_tools
        else []
    )
    if (
        context.config.rag_enabled
        and context.config.knowledge_base_ids
        and allow_tools
        and context.rag_tool_allowed
        and not any(
            item["function"]["name"] == "knowledge_search" for item in definitions
        )
    ):
        definitions.append(
            {
                "type": "function",
                "function": {
                    "name": "knowledge_search",
                    **BUILTINS["knowledge_search"],
                },
            }
        )
    return definitions or None


@asynccontextmanager
async def _closing_stream(stream):
    """先关闭模型流并记录取消用量，再由运行时关联取消回复。"""
    try:
        yield stream
    finally:
        with anyio.CancelScope(shield=True):
            await stream.aclose()


async def _persist_tool_call(
    context: RuntimeContext,
    tool: Tool | None,
    name: str,
    call_id: str,
    arguments: dict,
    result: ToolExecutionResult,
    trace: list[dict],
) -> None:
    async with AsyncSessionLocal() as session:
        if tool:
            output = (
                result.output
                if isinstance(result.output, str)
                else json.dumps(result.output, ensure_ascii=False, default=str)
            )
            session.add(
                ToolCallLog(
                    tool_id=tool.id,
                    tool_name=tool.name,
                    source=context.source,
                    agent_id=context.agent_id,
                    conversation_id=context.conversation_id,
                    message_id=context.user_message_id,
                    arguments=arguments,
                    output=(output or "")[:4000],
                    success=result.success,
                    error_message=result.error,
                    latency_ms=result.latency_ms,
                )
            )
        session.add(
            Message(
                conversation_id=context.conversation_id,
                role="tool",
                content=(
                    result.output
                    if isinstance(result.output, str)
                    else json.dumps(result.output, ensure_ascii=False, default=str)
                )
                if result.success
                else result.error or "工具调用失败",
                tool_call_id=call_id,
                model_name=context.target.model_name,
                status="success" if result.success else "error",
                error_message=result.error,
            )
        )
        await session.execute(
            update(Conversation)
            .where(Conversation.id == context.conversation_id)
            .values(
                message_count=Conversation.message_count + 1,
                last_message_at=datetime.now(timezone.utc).replace(tzinfo=None),
            )
        )
        await session.commit()


async def _run_runtime_tool(
    context: RuntimeContext, tool: Tool | None, name: str, arguments: dict
) -> ToolExecutionResult:
    kwargs = {
        "knowledge_base_ids": context.config.knowledge_base_ids,
        "retrieval_strategy": context.config.retrieval_strategy,
        "similarity_threshold": context.config.similarity_threshold,
        "agent_id": context.agent_id,
        "user_id": context.user_id,
        "conversation_id": context.conversation_id,
        "message_id": context.user_message_id,
    }
    if name == "knowledge_search":
        async with AsyncSessionLocal() as db:
            try:
                from src.modules.tool.executor import validate_arguments

                validate_arguments(BUILTINS[name]["parameters"], arguments)
                result = await run_builtin(name, arguments, {**kwargs, "db": db})
                return ToolExecutionResult(True, output=result)
            except Exception as exc:
                return ToolExecutionResult(False, error=str(exc)[:500])
    if tool is not None:
        return await execute_tool(tool, arguments, {**kwargs, "db": None})
    try:
        from src.modules.tool.executor import validate_arguments

        validate_arguments(BUILTINS[name]["parameters"], arguments)
        return ToolExecutionResult(
            True, output=await run_builtin(name, arguments, kwargs)
        )
    except Exception as exc:
        return ToolExecutionResult(False, error=str(exc)[:500])


async def _sync_conversation_usage(session, conversation: Conversation) -> None:
    total_tokens, total_cost = (
        await session.execute(
            select(
                func.coalesce(func.sum(LLMUsageLog.total_tokens), 0),
                func.coalesce(
                    func.sum(
                        case(
                            (LLMUsageLog.currency == "CNY", LLMUsageLog.cost),
                            else_=0,
                        )
                    ),
                    0,
                ),
            ).where(LLMUsageLog.conversation_id == conversation.id)
        )
    ).one()
    conversation.total_tokens = int(total_tokens or 0)
    conversation.total_cost = Decimal(str(total_cost or 0))


async def _link_reply_usage(session, context: RuntimeContext, reply_id: int) -> None:
    # 用量先以提问 ID 落库，回复落库后在同一事务内绑定确切助手消息，避免并发轮次猜测。
    # 仅移动当前轮尚未绑定的 chat 记录；工具和检索继续关联原提问。
    await session.execute(
        update(LLMUsageLog)
        .where(
            LLMUsageLog.conversation_id == context.conversation_id,
            LLMUsageLog.message_id == context.user_message_id,
            LLMUsageLog.model_id == context.target.model_db_id,
            LLMUsageLog.source == context.source,
            LLMUsageLog.kind == "chat",
        )
        .values(message_id=reply_id)
    )


async def stream_agent_chat(context: RuntimeContext, message: str):
    started = time.perf_counter()
    finished = False
    trace: list[dict] = []
    prompt_tokens = completion_tokens = 0
    total_cost = Decimal("0")
    final_status = "success"
    final_message_id = context.user_message_id
    current_round_message_id: int | None = None
    partial_content = ""
    partial_reasoning = ""
    running_tool_tasks: set[asyncio.Task] = set()
    trace.append(
        {
            "event": "conversation",
            "timestamp": time.time(),
            "conversation_id": context.conversation_id,
            "message_id": context.user_message_id,
        }
    )
    try:
        yield _event(
            "conversation",
            {
                "conversation_id": context.conversation_id,
                "message_id": context.user_message_id,
                **({"variables": context.variables} if context.source == "agent_debug" else {}),
            },
        )
        if context.variable_warnings and context.source == "agent_debug":
            yield _event("debug", {"message": "提示词包含未定义的占位符，已原样保留", "undefined_variables": context.variable_warnings})
        async with asyncio.timeout(context.config.timeout):
            current = {"role": "user", "content": message}
            system_content = context.config.system_prompt
            retrieval_started = time.perf_counter()
            chunks: list[RetrievedChunk] = []
            if context.config.rag_enabled and context.config.knowledge_base_ids:
                async with AsyncSessionLocal() as db:
                    chunks = await retrieve(
                        db,
                        context.config.knowledge_base_ids,
                        message,
                        strategy=context.config.retrieval_strategy,
                        top_k=context.config.top_k,
                        similarity_threshold=context.config.similarity_threshold,
                        usage_ctx=UsageContext(
                            source=context.source,
                            user_id=context.user_id,
                            agent_id=context.agent_id,
                            conversation_id=context.conversation_id,
                            message_id=context.user_message_id,
                        ),
                        count_hits=True,
                    )
                    await db.commit()
            retrieval_latency = int((time.perf_counter() - retrieval_started) * 1000)
            if chunks:
                references = "\n\n参考资料：\n" + "\n".join(
                    f"[{index}] {chunk.document_name}：{chunk.content}"
                    for index, chunk in enumerate(chunks, 1)
                )
                system_content += (
                    references
                    + "\n\n请只依据参考资料回答；资料不足时明确说明不知道，并在引用处标注编号，如 [1]。"
                )
            retrieval_data = {
                "latency_ms": retrieval_latency,
                "chunks": [
                    {
                        "segment_id": chunk.segment_id,
                        "document_name": chunk.document_name,
                        "position": chunk.position,
                        "score": chunk.score,
                        "content": chunk.content[:200],
                    }
                    for chunk in chunks
                ],
            }
            trace.append(
                {"event": "retrieval", "timestamp": time.time(), **retrieval_data}
            )
            yield _event("retrieval", retrieval_data)
            system_message = {"role": "system", "content": system_content}
            history = await asyncio.to_thread(
                _trim_history,
                context.history,
                context.config.max_turns,
                context.target.context_length,
                system_message,
                current,
            )
            messages = [system_message, *history, current]
            tool_use_counts: dict[str, int] = {}
            for round_number in range(6):
                current_round_message_id = None
                partial_content = ""
                partial_reasoning = ""
                allow_tools = round_number < 5
                tools = _tool_definitions(context, allow_tools)
                round_text = ""
                round_reasoning = ""
                round_calls = None
                usage = {}
                call_latency = 0
                first_token_ms = None
                usage_ctx = UsageContext(
                    source=context.source,
                    user_id=context.user_id,
                    agent_id=context.agent_id,
                    conversation_id=context.conversation_id,
                    message_id=context.user_message_id,
                )
                usage_ctx.source = context.source
                async with _closing_stream(
                    chat_stream(
                        context.target,
                        messages,
                        tools=tools,
                        temperature=context.config.temperature,
                        max_tokens=context.config.max_tokens,
                        top_p=context.config.top_p,
                        timeout=context.config.timeout,
                        source=context.source,
                        usage_context=usage_ctx,
                    )
                ) as response_stream:
                    async for chunk in response_stream:
                        if chunk.content:
                            round_text += chunk.content
                            partial_content = round_text
                            yield _event("token", {"delta": chunk.content})
                        if chunk.reasoning_content:
                            round_reasoning += chunk.reasoning_content
                            partial_reasoning = round_reasoning
                            yield _event(
                                "reasoning", {"delta": chunk.reasoning_content}
                            )
                        if chunk.done:
                            round_calls = chunk.tool_calls
                            usage = chunk.usage or {}
                            call_latency = chunk.latency_ms or 0
                            first_token_ms = chunk.first_token_ms
                round_prompt = int(usage.get("prompt_tokens", 0))
                round_completion = int(usage.get("completion_tokens", 0))
                prompt_tokens += round_prompt
                completion_tokens += round_completion
                total_cost += calculate_cost(
                    round_prompt,
                    round_completion,
                    context.target.input_price,
                    context.target.output_price,
                )
                trace.append(
                    {
                        "event": "usage",
                        "timestamp": time.time(),
                        "round": round_number + 1,
                        "model": context.target.model_name,
                        "prompt_tokens": round_prompt,
                        "completion_tokens": round_completion,
                        "latency_ms": call_latency,
                        "first_token_ms": first_token_ms,
                    }
                )
                yield _event(
                    "usage",
                    {
                        "round": round_number + 1,
                        "model": context.target.model_name,
                        "prompt_tokens": round_prompt,
                        "completion_tokens": round_completion,
                        "latency_ms": call_latency,
                        "first_token_ms": first_token_ms,
                    },
                )
                if round_calls and not allow_tools:
                    round_calls = None
                    round_text = (
                        round_text or "已达到工具调用轮数上限，请根据当前信息直接回答。"
                    )
                    yield _event("token", {"delta": round_text})
                assistant = {"role": "assistant", "content": round_text}
                if round_calls:
                    assistant["tool_calls"] = round_calls
                messages.append(assistant)
                async with AsyncSessionLocal() as session:
                    assistant_record = Message(
                        conversation_id=context.conversation_id,
                        role="assistant",
                        content=round_text,
                        reasoning_content=round_reasoning or None,
                        tool_calls=round_calls,
                        model_name=context.target.model_name,
                        prompt_tokens=round_prompt,
                        completion_tokens=round_completion,
                        latency_ms=call_latency,
                        first_token_ms=first_token_ms,
                        cost=calculate_cost(
                            round_prompt,
                            round_completion,
                            context.target.input_price,
                            context.target.output_price,
                        )
                        if context.target.currency == "CNY"
                        else Decimal(0),
                        status="success",
                    )
                    session.add(assistant_record)
                    await session.flush()
                    final_message_id = assistant_record.id
                    await _link_reply_usage(session, context, final_message_id)
                    conversation = await session.get(
                        Conversation, context.conversation_id
                    )
                    conversation.message_count += 1
                    await _sync_conversation_usage(session, conversation)
                    conversation.last_message_at = datetime.now(timezone.utc).replace(
                        tzinfo=None
                    )
                    await session.commit()
                    current_round_message_id = final_message_id
                if not round_calls:
                    break
                prepared_calls = []
                pending_tasks = []
                for tool_call in round_calls:
                    call_id = tool_call.get("id") or "call"
                    function = tool_call.get("function", {})
                    name = function.get("name", "")
                    try:
                        arguments = json.loads(function.get("arguments") or "{}")
                        if not isinstance(arguments, dict):
                            raise ValueError("工具参数必须是 JSON 对象")
                    except Exception as exc:
                        arguments = {}
                        immediate_result = ToolExecutionResult(
                            False, error=f"工具参数格式错误: {exc}"
                        )
                        tool = None
                    else:
                        yield _event(
                            "tool_call",
                            {"id": call_id, "name": name, "arguments": arguments},
                        )
                        trace.append(
                            {
                                "event": "tool_call",
                                "timestamp": time.time(),
                                "id": call_id,
                                "name": name,
                                "arguments": arguments,
                            }
                        )
                        declared = {item["function"]["name"] for item in (tools or [])}
                        tool = (
                            next(
                                (
                                    item
                                    for item in context.tools
                                    if item.status == "enabled"
                                    and (item.function_definition or {}).get("name")
                                    == name
                                ),
                                None,
                            )
                            if context.config.tools_enabled
                            else None
                        )
                        if name not in declared or (
                            tool is None and name != "knowledge_search"
                        ):
                            immediate_result = ToolExecutionResult(
                                False, error="工具未绑定或不存在"
                            )
                        else:
                            digest = hashlib.sha256(
                                (
                                    name
                                    + json.dumps(
                                        arguments, sort_keys=True, ensure_ascii=False
                                    )
                                ).encode()
                            ).hexdigest()
                            tool_use_counts[digest] = tool_use_counts.get(digest, 0) + 1
                            if tool_use_counts[digest] >= 3:
                                immediate_result = ToolExecutionResult(
                                    False,
                                    error="检测到相同工具和参数重复调用，请停止并直接回答。",
                                )
                            else:
                                immediate_result = None
                                task = asyncio.create_task(
                                    _run_runtime_tool(context, tool, name, arguments)
                                )
                                running_tool_tasks.add(task)
                                task.add_done_callback(running_tool_tasks.discard)
                                pending_tasks.append(task)
                    prepared_calls.append(
                        (call_id, name, arguments, tool, immediate_result)
                    )
                executed_results = (
                    await asyncio.gather(*pending_tasks) if pending_tasks else []
                )
                result_iterator = iter(executed_results)
                for call_id, name, arguments, tool, immediate_result in prepared_calls:
                    result = (
                        immediate_result
                        if immediate_result is not None
                        else next(result_iterator)
                    )
                    trace_item = {
                        "event": "tool_result",
                        "timestamp": time.time(),
                        "id": call_id,
                        "name": name,
                        "success": result.success,
                        "output": str(result.output or result.error)[:1000],
                        "latency_ms": result.latency_ms,
                    }
                    trace.append(trace_item)
                    await _persist_tool_call(
                        context, tool, name, call_id, arguments, result, trace
                    )
                    yield _event(
                        "tool_result",
                        {
                            key: value
                            for key, value in trace_item.items()
                            if key not in {"event", "timestamp"}
                        },
                    )
                    tool_content = (
                        (
                            result.output
                            if isinstance(result.output, str)
                            else json.dumps(
                                result.output, ensure_ascii=False, default=str
                            )
                        )
                        if result.success
                        else result.error or "工具执行失败"
                    )
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call_id,
                            "content": tool_content,
                        }
                    )
            async with AsyncSessionLocal() as session:
                conversation = await session.get(Conversation, context.conversation_id)
                conversation.status = "completed"
                await _sync_conversation_usage(session, conversation)
                await session.commit()
            done = {
                "message_id": final_message_id,
                "total_tokens": prompt_tokens + completion_tokens,
                "cost": str(total_cost),
                "currency": currency_key(context.target.currency),
                "costs_by_currency": {
                    currency_key(context.target.currency): str(total_cost)
                },
                "latency_ms": int((time.perf_counter() - started) * 1000),
                "status": final_status,
            }
            trace.append({"event": "done", "timestamp": time.time(), **done})
            async with AsyncSessionLocal() as session:
                last_assistant = await session.get(Message, final_message_id)
                if last_assistant and last_assistant.role == "assistant":
                    last_assistant.trace = trace
                    await session.commit()
            finished = True
            yield _event("done", done)
    except (asyncio.CancelledError, GeneratorExit):
        if finished:
            raise
        with anyio.CancelScope(shield=True):
            tool_tasks = list(running_tool_tasks)
            for task in tool_tasks:
                task.cancel()
            await asyncio.gather(*tool_tasks, return_exceptions=True)
            final_status = "cancelled"
            async with AsyncSessionLocal() as session:
                last_assistant = (
                    await session.get(Message, current_round_message_id)
                    if current_round_message_id is not None
                    else None
                )
                if last_assistant is None:
                    last_assistant = Message(
                        conversation_id=context.conversation_id,
                        role="assistant",
                        content=partial_content,
                        reasoning_content=partial_reasoning or None,
                        model_name=context.target.model_name,
                        status="cancelled",
                        trace=trace,
                    )
                    session.add(last_assistant)
                    await session.flush()
                    final_message_id = last_assistant.id
                    await session.execute(
                        update(Conversation)
                        .where(
                            Conversation.id == context.conversation_id,
                        )
                        .values(message_count=Conversation.message_count + 1)
                    )
                else:
                    last_assistant.status = "cancelled"
                    last_assistant.trace = trace
                usage_totals = (
                    await session.execute(
                        select(
                            func.coalesce(func.sum(LLMUsageLog.prompt_tokens), 0),
                            func.coalesce(func.sum(LLMUsageLog.completion_tokens), 0),
                            func.coalesce(
                                func.sum(
                                    case(
                                        (
                                            LLMUsageLog.currency == "CNY",
                                            LLMUsageLog.cost,
                                        ),
                                        else_=0,
                                    )
                                ),
                                0,
                            ),
                        ).where(
                            LLMUsageLog.conversation_id == context.conversation_id,
                            LLMUsageLog.message_id == context.user_message_id,
                            LLMUsageLog.kind == "chat",
                        )
                    )
                ).one()
                if current_round_message_id is None:
                    last_assistant.prompt_tokens = int(usage_totals[0])
                    last_assistant.completion_tokens = int(usage_totals[1])
                    last_assistant.cost = usage_totals[2]
                await _link_reply_usage(session, context, last_assistant.id)
                conversation = await session.get(Conversation, context.conversation_id)
                if conversation:
                    conversation.status = "completed"
                    await _sync_conversation_usage(session, conversation)
                await session.commit()
        raise
    except Exception as exc:
        # 不捕获局部变量，避免渲染后的提示词和会话变量进入异常日志。
        logger.error(f"Agent 对话失败 agent_id={context.agent_id} type={type(exc).__name__}")
        final_status = "error"
        failed_usage = {}
        if isinstance(exc, LLMOutputLimitError):
            # 客户端已记录账单，但截断会跳过正常结束块，必须同步当轮消息和 SSE 用量。
            failed_chunk = exc.chunk
            failed_prompt = (failed_chunk.usage or {}).get("prompt_tokens", 0)
            failed_completion = (failed_chunk.usage or {}).get("completion_tokens", 0)
            failed_cost = calculate_cost(
                failed_prompt,
                failed_completion,
                context.target.input_price,
                context.target.output_price,
            )
            prompt_tokens += failed_prompt
            completion_tokens += failed_completion
            total_cost += failed_cost
            failed_usage = {
                "prompt_tokens": failed_prompt,
                "completion_tokens": failed_completion,
                "cost": failed_cost if context.target.currency == "CNY" else Decimal(0),
                "latency_ms": failed_chunk.latency_ms or 0,
                "first_token_ms": failed_chunk.first_token_ms,
            }
        error_message = (
            exc.message if isinstance(exc, BizException) else "对话处理失败，请稍后重试"
        )
        trace.append(
            {"event": "error", "timestamp": time.time(), "message": error_message}
        )
        async with AsyncSessionLocal() as session:
            conversation = await session.get(Conversation, context.conversation_id)
            if conversation:
                conversation.status = "error"
                await _sync_conversation_usage(session, conversation)
            last_assistant = await session.get(Message, final_message_id)
            if (
                failed_usage
                or last_assistant is None
                or last_assistant.role != "assistant"
            ):
                last_assistant = Message(
                    conversation_id=context.conversation_id,
                    role="assistant",
                    content=partial_content,
                    reasoning_content=partial_reasoning or None,
                    model_name=context.target.model_name,
                    status="error",
                    error_message=error_message,
                    trace=trace,
                    **failed_usage,
                )
                session.add(last_assistant)
                await session.flush()
                final_message_id = last_assistant.id
                if conversation:
                    conversation.message_count += 1
            else:
                last_assistant.status = "error"
                last_assistant.error_message = error_message
                last_assistant.trace = trace
            await _link_reply_usage(session, context, last_assistant.id)
            await session.commit()
        yield _event("error", {"message": error_message})
        yield _event(
            "done",
            {
                "message_id": final_message_id,
                "total_tokens": prompt_tokens + completion_tokens,
                "cost": str(total_cost),
                "currency": currency_key(context.target.currency),
                "costs_by_currency": {
                    currency_key(context.target.currency): str(total_cost)
                },
                "latency_ms": int((time.perf_counter() - started) * 1000),
                "status": "error",
            },
        )
