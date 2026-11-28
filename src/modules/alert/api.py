from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.base_schema import PageResult, ResponseSchema
from src.core.deps import PageParams, get_current_user, require_permission
from src.core.exceptions import BizException
from src.infra.database import get_db
from src.modules.alert.model import AlertEvent, AlertRule
from src.modules.alert.service import calculate_metric
from src.modules.audit.service import audit_write_routes
from src.modules.user.model import User

router = APIRouter(tags=["告警管理"])


class RuleInput(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    metric: str
    scope_agent_id: int | None = None
    operator: str
    threshold: Decimal
    window_minutes: int = Field(default=30, ge=5, le=1440)
    min_samples: int = Field(default=10, ge=1)
    severity: str = "warning"
    enabled: bool = True
    cooldown_minutes: int = Field(default=60, ge=1, le=10080)


def _rule(rule):
    return {
        "id": rule.id,
        "name": rule.name,
        "metric": rule.metric,
        "scope_agent_id": rule.scope_agent_id,
        "operator": rule.operator,
        "threshold": str(rule.threshold),
        "window_minutes": rule.window_minutes,
        "min_samples": rule.min_samples,
        "severity": rule.severity,
        "enabled": rule.enabled,
        "cooldown_minutes": rule.cooldown_minutes,
    }


def _event(event):
    return {
        "id": event.id,
        "rule_id": event.rule_id,
        "rule_name": event.rule_name,
        "severity": event.severity,
        "metric_value": str(event.metric_value),
        "threshold": str(event.threshold),
        "message": event.message,
        "status": event.status,
        "acknowledged_by": event.acknowledged_by,
        "acknowledged_at": event.acknowledged_at,
        "resolved_at": event.resolved_at,
        "created_at": event.created_at,
    }


@router.get("/alert-rules", dependencies=[Depends(require_permission("alert:read"))])
async def rules(db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(AlertRule).order_by(AlertRule.id))).all()
    return ResponseSchema(data=[_rule(x) for x in rows])


@router.post("/alert-rules", dependencies=[Depends(require_permission("alert:manage"))])
async def create_rule(data: RuleInput, db: AsyncSession = Depends(get_db)):
    if (
        data.metric
        not in {
            "error_rate",
            "avg_latency_ms",
            "cost_daily",
            "dislike_rate",
            "document_failed",
        }
        or data.operator not in {"gt", "gte", "lt", "lte"}
        or data.severity not in {"info", "warning", "critical"}
    ):
        raise BizException(code=400, message="告警规则字段无效")
    rule = AlertRule(**data.model_dump())
    db.add(rule)
    await db.commit()
    await db.refresh(rule)
    return ResponseSchema(data=_rule(rule))


@router.put(
    "/alert-rules/{rule_id}", dependencies=[Depends(require_permission("alert:manage"))]
)
async def update_rule(
    rule_id: int, data: RuleInput, db: AsyncSession = Depends(get_db)
):
    rule = await db.get(AlertRule, rule_id)
    if rule is None:
        raise BizException(code=404, message="告警规则不存在")
    for key, value in data.model_dump().items():
        setattr(rule, key, value)
    await db.commit()
    return ResponseSchema(data=_rule(rule))


@router.delete(
    "/alert-rules/{rule_id}", dependencies=[Depends(require_permission("alert:manage"))]
)
async def delete_rule(rule_id: int, db: AsyncSession = Depends(get_db)):
    rule = await db.get(AlertRule, rule_id)
    if rule is None:
        raise BizException(code=404, message="告警规则不存在")
    await db.delete(rule)
    await db.commit()
    return ResponseSchema(message="告警规则已删除")


@router.post(
    "/alert-rules/{rule_id}/test",
    dependencies=[Depends(require_permission("alert:manage"))],
)
async def test_rule(rule_id: int, db: AsyncSession = Depends(get_db)):
    rule = await db.get(AlertRule, rule_id)
    if rule is None:
        raise BizException(code=404, message="告警规则不存在")
    value, samples = await calculate_metric(db, rule)
    from src.modules.alert.service import _matches

    return ResponseSchema(
        data={
            "metric_value": str(value),
            "samples": samples,
            "threshold": str(rule.threshold),
            "would_fire": samples >= rule.min_samples and _matches(rule, value),
        }
    )


@router.get(
    "/alert-events/summary", dependencies=[Depends(require_permission("alert:read"))]
)
async def event_summary(db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            select(AlertEvent.status, func.count()).group_by(AlertEvent.status)
        )
    ).all()
    counts = {status: count for status, count in rows}
    return ResponseSchema(
        data={
            status: counts.get(status, 0)
            for status in ("firing", "acknowledged", "resolved")
        }
    )


@router.get("/alert-events", dependencies=[Depends(require_permission("alert:read"))])
async def events(
    params: PageParams = Depends(),
    status: str | None = None,
    severity: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    query = select(AlertEvent)
    if status:
        query = query.where(AlertEvent.status == status)
    if severity:
        query = query.where(AlertEvent.severity == severity)
    total = await db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = (
        await db.scalars(
            query.order_by(AlertEvent.created_at.desc())
            .offset(params.offset)
            .limit(params.page_size)
        )
    ).all()
    return ResponseSchema(
        data=PageResult(
            items=[_event(x) for x in rows],
            total=total,
            page=params.page,
            page_size=params.page_size,
        )
    )


@router.post(
    "/alert-events/{event_id}/acknowledge",
    dependencies=[Depends(require_permission("alert:manage"))],
)
async def acknowledge(
    event_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    event = await db.get(AlertEvent, event_id)
    if event is None:
        raise BizException(code=404, message="告警事件不存在")
    if event.status == "firing":
        event.status = "acknowledged"
        event.acknowledged_by = user.id
        event.acknowledged_at = datetime.utcnow()
    await db.commit()
    return ResponseSchema(data=_event(event))


@router.post(
    "/alert-events/{event_id}/resolve",
    dependencies=[Depends(require_permission("alert:manage"))],
)
async def resolve(event_id: int, db: AsyncSession = Depends(get_db)):
    event = await db.get(AlertEvent, event_id)
    if event is None:
        raise BizException(code=404, message="告警事件不存在")
    event.status = "resolved"
    event.resolved_at = datetime.utcnow()
    await db.commit()
    return ResponseSchema(data=_event(event))


audit_write_routes(router, "alert")
