import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.modules.api_key.model import ApiKey


def generate_api_key() -> str:
    return "cg_live_" + secrets.token_urlsafe(32)


def hash_api_key(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


async def validate_api_key(db: AsyncSession, value: str) -> ApiKey:
    key = await db.scalar(select(ApiKey).where(ApiKey.key_hash == hash_api_key(value)))
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if (
        key is None
        or key.status != "active"
        or (key.expires_at and key.expires_at <= now)
    ):
        raise HTTPException(status_code=401, detail="API Key 无效或已过期")
    return key


async def create_api_key(
    db: AsyncSession,
    *,
    name: str,
    agent_ids: list[int],
    rate_limit_per_minute: int,
    expires_in_days: int | None,
    created_by: int,
) -> tuple[ApiKey, str]:
    value = generate_api_key()
    key = ApiKey(
        name=name,
        key_prefix=value[:12],
        key_hash=hash_api_key(value),
        agent_ids=agent_ids,
        rate_limit_per_minute=rate_limit_per_minute,
        status="active",
        expires_at=datetime.now(timezone.utc).replace(tzinfo=None)
        + timedelta(days=expires_in_days)
        if expires_in_days
        else None,
        created_by=created_by,
    )
    db.add(key)
    await db.commit()
    await db.refresh(key)
    return key, value


async def flush_usage(db, redis):
    """提交成功后仅扣除已写回数量，保留并发产生的增量。"""
    keys = (await db.scalars(select(ApiKey).with_for_update())).all()
    consumed = []
    for key in keys:
        counter = f"apikey:usage:{key.id}"
        count = int(await redis.get(counter) or 0)
        if count:
            key.usage_count += count
            consumed.append((counter, count))
        used = await redis.get(f"apikey:last-used:{key.id}")
        if used:
            key.last_used_at = datetime.fromisoformat(used)
    await db.commit()
    for counter, count in consumed:
        await redis.decrby(counter, count)
