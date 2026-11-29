from datetime import date, datetime, timedelta, timezone

from sqlalchemy import and_, case, delete, func, insert, or_, select, text, true
from sqlalchemy.ext.asyncio import AsyncSession

from src.modules.analytics.model import UsageDailyStat
from src.modules.usage.model import LLMUsageLog
from src.modules.usage.money import SUPPORTED_CURRENCIES, currency_key

DIMENSIONS = ("date", "source", "kind", "agent_id", "model_id", "user_id")
MEASURES = (
    "call_count",
    "success_count",
    "error_count",
    "prompt_tokens",
    "completion_tokens",
    "total_tokens",
    "cost",
    "latency_ms_sum",
    "first_token_ms_sum",
    "first_token_count",
)


async def _protected_legacy_groups(db, date_from, date_to):
    existing = list(
        (
            await db.scalars(
                select(UsageDailyStat)
                .where(UsageDailyStat.stat_date.between(date_from, date_to))
                .with_for_update()
            )
        ).all()
    )
    groups = {}
    for row in existing:
        record = normalize_record(row)
        key = tuple(record[field] for field in DIMENSIONS)
        groups.setdefault(key, []).append((row, record))
    unknown = {
        key: rows
        for key, rows in groups.items()
        if any(row.currency == "UNKNOWN" for row, _ in rows)
    }
    if not unknown:
        return [], []
    raw = list(
        (
            await db.scalars(
                select(LLMUsageLog).where(
                    LLMUsageLog.created_at
                    >= datetime.combine(date_from, datetime.min.time())
                    - timedelta(hours=8),
                    LLMUsageLog.created_at
                    < datetime.combine(date_to + timedelta(days=1), datetime.min.time())
                    - timedelta(hours=8),
                )
            )
        ).all()
    )
    raw_totals = {}
    for row in raw:
        record = normalize_record(row)
        key = tuple(record[field] for field in DIMENSIONS)
        if key in unknown:
            totals = raw_totals.setdefault(key, {field: 0 for field in MEASURES})
            for field in MEASURES:
                totals[field] += record[field] or 0
    protected = []
    protected_ids = []
    for key, rows in unknown.items():
        expected = {
            field: sum((record[field] or 0 for _, record in rows), 0)
            for field in MEASURES
        }
        # 没有完整明细证据时保留整组，不能删除未知总额或以部分明细覆盖、双算。
        if raw_totals.get(key) != expected:
            protected.append(key)
            protected_ids.extend(row.id for row, _ in rows)
    return protected, protected_ids


async def rebuild_daily_stats(
    date_from: date, date_to: date, db: AsyncSession | None = None
):
    """幂等重建北京时间自然日汇总；时间戳列以 UTC 保存。"""
    own = db is None
    if own:
        from src.infra.database import AsyncSessionLocal

        db = AsyncSessionLocal()
    assert db is not None
    try:
        protected, protected_ids = await _protected_legacy_groups(
            db, date_from, date_to
        )
        await db.execute(
            delete(UsageDailyStat).where(
                UsageDailyStat.stat_date.between(date_from, date_to),
                UsageDailyStat.id.not_in(protected_ids),
            )
        )
        # MySQL 时区表未必安装，固定加 8 小时转换到 Asia/Shanghai 日期。
        local_date = func.date(
            func.date_add(LLMUsageLog.created_at, text("INTERVAL 8 HOUR"))
        )
        currency = case(
            (
                LLMUsageLog.currency.in_(sorted(SUPPORTED_CURRENCIES)),
                LLMUsageLog.currency,
            ),
            else_="UNKNOWN",
        )
        excluded = []
        for day, source, kind, agent_id, model_id, user_id in protected:
            utc_start = datetime.combine(day, datetime.min.time()) - timedelta(hours=8)
            excluded.append(
                and_(
                    LLMUsageLog.created_at >= utc_start,
                    LLMUsageLog.created_at < utc_start + timedelta(days=1),
                    LLMUsageLog.source == source,
                    LLMUsageLog.kind == kind,
                    func.coalesce(LLMUsageLog.agent_id, 0) == agent_id,
                    func.coalesce(LLMUsageLog.model_id, 0) == model_id,
                    func.coalesce(LLMUsageLog.user_id, 0) == user_id,
                )
            )
        stmt = insert(UsageDailyStat).from_select(
            [
                "stat_date",
                "source",
                "kind",
                "agent_id",
                "model_id",
                "user_id",
                "model_name",
                "currency",
                "call_count",
                "success_count",
                "error_count",
                "prompt_tokens",
                "completion_tokens",
                "total_tokens",
                "cost",
                "latency_ms_sum",
                "first_token_ms_sum",
                "first_token_count",
            ],
            select(
                local_date,
                LLMUsageLog.source,
                LLMUsageLog.kind,
                func.coalesce(LLMUsageLog.agent_id, 0),
                func.coalesce(LLMUsageLog.model_id, 0),
                func.coalesce(LLMUsageLog.user_id, 0),
                func.max(LLMUsageLog.model_name),
                currency,
                func.count(),
                func.sum(case((LLMUsageLog.status == "success", 1), else_=0)),
                func.sum(case((LLMUsageLog.status == "error", 1), else_=0)),
                func.sum(LLMUsageLog.prompt_tokens),
                func.sum(LLMUsageLog.completion_tokens),
                func.sum(LLMUsageLog.total_tokens),
                func.sum(LLMUsageLog.cost),
                func.sum(LLMUsageLog.latency_ms),
                func.sum(func.coalesce(LLMUsageLog.first_token_ms, 0)),
                func.sum(case((LLMUsageLog.first_token_ms.is_not(None), 1), else_=0)),
            )
            .where(
                LLMUsageLog.created_at
                >= datetime.combine(date_from, datetime.min.time())
                - timedelta(hours=8),
                LLMUsageLog.created_at
                < datetime.combine(date_to + timedelta(days=1), datetime.min.time())
                - timedelta(hours=8),
                ~or_(*excluded) if excluded else true(),
            )
            .group_by(
                local_date,
                LLMUsageLog.source,
                LLMUsageLog.kind,
                func.coalesce(LLMUsageLog.agent_id, 0),
                func.coalesce(LLMUsageLog.model_id, 0),
                func.coalesce(LLMUsageLog.user_id, 0),
                currency,
            ),
        )
        await db.execute(stmt)
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    finally:
        if own:
            await db.close()


async def aggregate_range(
    db: AsyncSession,
    start: date,
    end: date,
    *,
    agent_id: int | None = None,
    model_id: int | None = None,
):
    today = (datetime.now(timezone.utc) + timedelta(hours=8)).date()
    records = []
    historical_end = min(end, today - timedelta(days=1))
    if start <= historical_end:
        query = select(UsageDailyStat).where(
            UsageDailyStat.stat_date.between(start, historical_end)
        )
        if agent_id is not None:
            query = query.where(UsageDailyStat.agent_id == agent_id)
        if model_id is not None:
            query = query.where(UsageDailyStat.model_id == model_id)
        records.extend((await db.scalars(query)).all())
    if end >= today:
        # 今日始终直接读原始日志，让统计在下一次后台汇总前也保持实时。
        start_utc = datetime.combine(
            max(start, today), datetime.min.time()
        ) - timedelta(hours=8)
        end_utc = datetime.combine(
            today + timedelta(days=1), datetime.min.time()
        ) - timedelta(hours=8)
        query = select(LLMUsageLog).where(
            LLMUsageLog.created_at >= start_utc, LLMUsageLog.created_at < end_utc
        )
        if agent_id is not None:
            query = query.where(LLMUsageLog.agent_id == agent_id)
        if model_id is not None:
            query = query.where(LLMUsageLog.model_id == model_id)
        records.extend((await db.scalars(query)).all())
    return records


def normalize_record(row):
    if isinstance(row, LLMUsageLog):
        local_date = (
            row.created_at.replace(tzinfo=timezone.utc) + timedelta(hours=8)
        ).date()
        return {
            "date": local_date,
            "source": row.source,
            "kind": row.kind,
            "agent_id": row.agent_id or 0,
            "model_id": row.model_id or 0,
            "user_id": row.user_id or 0,
            "model_name": row.model_name,
            "call_count": 1,
            "success_count": int(row.status == "success"),
            "error_count": int(row.status == "error"),
            "cancelled_count": int(row.status == "cancelled"),
            "prompt_tokens": row.prompt_tokens,
            "completion_tokens": row.completion_tokens,
            "total_tokens": row.total_tokens,
            "cost": row.cost,
            "currency": currency_key(row.currency),
            "latency_ms_sum": row.latency_ms,
            "first_token_ms_sum": row.first_token_ms or 0,
            "first_token_count": int(row.first_token_ms is not None),
        }
    return {
        "date": row.stat_date,
        "cancelled_count": row.call_count - row.success_count - row.error_count,
        "currency": currency_key(row.currency),
        **{
            k: getattr(row, k)
            for k in (
                "source",
                "kind",
                "agent_id",
                "model_id",
                "user_id",
                "model_name",
                "call_count",
                "success_count",
                "error_count",
                "prompt_tokens",
                "completion_tokens",
                "total_tokens",
                "cost",
                "latency_ms_sum",
                "first_token_ms_sum",
                "first_token_count",
            )
        },
    }


async def refresh_daily_stats():
    """补齐上次汇总日至今的缺口，首次运行最多回填 366 天。"""
    from src.infra.database import AsyncSessionLocal

    today = (datetime.now(timezone.utc) + timedelta(hours=8)).date()
    async with AsyncSessionLocal() as db:
        latest = await db.scalar(select(func.max(UsageDailyStat.stat_date)))
    earliest = today - timedelta(days=365)
    start = max(earliest, min(latest, today)) if latest else earliest
    await rebuild_daily_stats(start, today)
