from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.base_schema import PageResult, ResponseSchema
from src.core.deps import PageParams, require_permission
from src.infra.chat_limits import ChatLease, chat_quota
from src.infra.database import get_db
from src.modules.agent.runtime import prepare_agent_chat, stream_agent_chat
from src.modules.agent.schema import (
    AgentChatRequest,
    AgentCreate,
    AgentRead,
    AgentUpdate,
    AgentVersionRead,
    PublishRequest,
    RollbackRequest,
)
from src.modules.agent.service import AgentService
from src.modules.audit.service import audit_write_routes
from src.modules.user.model import User

router = APIRouter(prefix="/agents", tags=["Agent管理"])


def get_agent_service(db: AsyncSession = Depends(get_db)) -> AgentService:
    return AgentService(db)


@router.post(
    "",
    response_model=ResponseSchema[AgentRead],
    summary="创建Agent",
    dependencies=[Depends(require_permission("agent:create"))],
)
async def create_agent(
    data: AgentCreate,
    svc: AgentService = Depends(get_agent_service),
):
    result = await svc.create_agent(data)
    return ResponseSchema(data=result)


@router.get(
    "",
    response_model=ResponseSchema[PageResult[AgentRead]],
    summary="Agent列表",
    dependencies=[Depends(require_permission("agent:read"))],
)
async def list_agents(
    params: PageParams = Depends(),
    svc: AgentService = Depends(get_agent_service),
):
    page_result = await svc.list_agents(params)
    return ResponseSchema(data=page_result)


@router.get(
    "/{agent_id}",
    response_model=ResponseSchema[AgentRead],
    summary="Agent详情",
    dependencies=[Depends(require_permission("agent:read"))],
)
async def get_agent(
    agent_id: int,
    svc: AgentService = Depends(get_agent_service),
):
    result = await svc.get_agent(agent_id)
    return ResponseSchema(data=result)


@router.put(
    "/{agent_id}",
    response_model=ResponseSchema[AgentRead],
    summary="更新Agent",
    dependencies=[Depends(require_permission("agent:update"))],
)
async def update_agent(
    agent_id: int,
    data: AgentUpdate,
    svc: AgentService = Depends(get_agent_service),
):
    result = await svc.update_agent(agent_id, data)
    return ResponseSchema(data=result)


@router.delete(
    "/{agent_id}",
    response_model=ResponseSchema,
    summary="删除Agent",
    dependencies=[Depends(require_permission("agent:delete"))],
)
async def delete_agent(
    agent_id: int,
    force: bool = False,
    svc: AgentService = Depends(get_agent_service),
):
    await svc.delete_agent(agent_id, force=force)
    return ResponseSchema(message="删除成功")


@router.post(
    "/{agent_id}/start",
    response_model=ResponseSchema[AgentRead],
    summary="启动Agent",
    dependencies=[Depends(require_permission("agent:start"))],
)
async def start_agent(
    agent_id: int,
    svc: AgentService = Depends(get_agent_service),
):
    result = await svc.start_agent(agent_id)
    return ResponseSchema(data=result)


@router.post(
    "/{agent_id}/stop",
    response_model=ResponseSchema[AgentRead],
    summary="停止Agent",
    dependencies=[Depends(require_permission("agent:stop"))],
)
async def stop_agent(
    agent_id: int,
    svc: AgentService = Depends(get_agent_service),
):
    result = await svc.stop_agent(agent_id)
    return ResponseSchema(data=result)


@router.post(
    "/{agent_id}/publish",
    response_model=ResponseSchema[AgentRead],
    summary="发布版本",
    dependencies=[Depends(require_permission("agent:publish"))],
)
async def publish_agent(
    agent_id: int,
    data: PublishRequest,
    svc: AgentService = Depends(get_agent_service),
):
    result = await svc.publish(agent_id, data)
    return ResponseSchema(data=result)


@router.get(
    "/{agent_id}/versions",
    response_model=ResponseSchema[list[AgentVersionRead]],
    summary="版本列表",
    dependencies=[Depends(require_permission("agent:read"))],
)
async def get_versions(
    agent_id: int,
    svc: AgentService = Depends(get_agent_service),
):
    results = await svc.get_versions(agent_id)
    return ResponseSchema(data=results)


@router.post(
    "/{agent_id}/rollback",
    response_model=ResponseSchema[AgentRead],
    summary="回滚版本",
    dependencies=[Depends(require_permission("agent:rollback"))],
)
async def rollback_agent(
    agent_id: int,
    data: RollbackRequest,
    svc: AgentService = Depends(get_agent_service),
):
    result = await svc.rollback(agent_id, data)
    return ResponseSchema(data=result)


@router.post(
    "/{agent_id}/chat",
    summary="Agent 流式对话",
    dependencies=[Depends(require_permission("agent:debug"))],
)
async def chat_with_agent(
    agent_id: int,
    data: AgentChatRequest,
    lease: ChatLease = Depends(chat_quota),
    user: User = Depends(require_permission("agent:debug")),
    svc: AgentService = Depends(get_agent_service),
):
    context = await prepare_agent_chat(
        svc.repo.db,
        agent_id,
        user.id,
        message=data.message,
        conversation_id=data.conversation_id,
        use_draft=data.use_draft,
        variables=data.variables,
        source="debug",
    )
    return StreamingResponse(
        lease.wrap(stream_agent_chat(context, data.message)),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


audit_write_routes(router, "agent")
