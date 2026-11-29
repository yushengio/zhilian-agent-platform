"""旧模型配置修复：显式数据库、逐记录币种映射、无密钥计划和比较后写入回滚。"""

import argparse
import asyncio
import json
import os
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select

from src.modules.model.capabilities import normalize_capabilities
from src.modules.model.model import LLMModel
from src.modules.model.schema import ModelUpdate
from src.modules.usage.money import SUPPORTED_CURRENCIES

FIELDS = ("capabilities", "currency", "input_price", "output_price")
TOKEN_UNITS = {"K tokens", "1K tokens", "M tokens"}


def _snapshot(row):
    return {
        "capabilities": row.capabilities,
        "currency": row.currency,
        "input_price": str(Decimal(str(row.input_price)).quantize(Decimal("0.000001"))),
        "output_price": str(
            Decimal(str(row.output_price)).quantize(Decimal("0.000001"))
        ),
    }


async def build_plan(db, currency_map=None):
    """只读取模型配置字段；未知真实币种必须逐记录明确提供，不能从供应商猜测。"""
    currency_map = currency_map or {}
    if not isinstance(currency_map, dict):
        raise ValueError("币种映射必须是逐模型 ID 的 JSON 对象")
    for currency in currency_map.values():
        ModelUpdate(currency=currency)
    rows = (
        await db.execute(
            select(
                LLMModel.id, *(getattr(LLMModel, field) for field in FIELDS)
            ).order_by(LLMModel.id)
        )
    ).all()
    known_ids = {str(row.id) for row in rows}
    if set(currency_map) - known_ids:
        raise ValueError("币种映射包含不存在的模型 ID")
    plan = {
        "format": 1,
        "database": db.get_bind().url.database,
        "changes": [],
        "unresolved": [],
    }
    for row in rows:
        before = _snapshot(row)
        after = dict(before)
        if (
            row.currency in SUPPORTED_CURRENCIES
            and currency_map.get(str(row.id), row.currency) != row.currency
        ):
            raise ValueError(f"模型 {row.id} 已有真实币种，不能通过历史修复更换币种")
        if row.capabilities:
            after["capabilities"] = ",".join(
                normalize_capabilities(row.capabilities.split(","))
            )
        if row.currency not in SUPPORTED_CURRENCIES:
            currency = currency_map.get(str(row.id))
            if currency is None:
                plan["unresolved"].append(
                    {"id": row.id, "reason": "旧报价缺少真实币种，请显式提供映射"}
                )
            elif row.currency not in TOKEN_UNITS:
                # 无法确定旧分母时不自动重标价格，需人工核对后通过模型接口修正。
                raise ValueError(f"模型 {row.id} 的历史报价分母未知，不能自动修复")
            else:
                ModelUpdate(currency=currency)
                after["currency"] = currency
                divisor = Decimal(1000) if row.currency == "M tokens" else Decimal(1)
                for field in ("input_price", "output_price"):
                    value = Decimal(before[field]) / divisor
                    validated = ModelUpdate(**{field: value})
                    after[field] = str(
                        getattr(validated, field).quantize(Decimal("0.000001"))
                    )
        if before != after:
            plan["changes"].append({"id": row.id, "before": before, "after": after})
    return plan


def _validate_entry(entry):
    if (
        set(entry) != {"id", "before", "after"}
        or not isinstance(entry["id"], int)
        or entry["id"] <= 0
    ):
        raise ValueError("计划条目格式错误")
    for side in ("before", "after"):
        if not isinstance(entry[side], dict) or set(entry[side]) != set(FIELDS):
            raise ValueError("计划只能包含模型能力、币种和报价字段")
        value = entry[side]
        if value["capabilities"] is not None and (
            not isinstance(value["capabilities"], str)
            or len(value["capabilities"]) > 500
        ):
            raise ValueError("计划能力字段无效")
        if (
            not isinstance(value["currency"], str)
            or not 1 <= len(value["currency"]) <= 10
        ):
            raise ValueError("计划币种字段无效")
        ModelUpdate(
            input_price=value["input_price"], output_price=value["output_price"]
        )
    before, after = entry["before"], entry["after"]
    expected = dict(before)
    if before["capabilities"]:
        expected["capabilities"] = ",".join(
            normalize_capabilities(before["capabilities"].split(","))
        )
    if before["currency"] != after["currency"]:
        if before["currency"] not in TOKEN_UNITS:
            raise ValueError("计划不能变更已知币种或未知报价分母")
        ModelUpdate(currency=after["currency"])
        expected["currency"] = after["currency"]
        divisor = Decimal(1000) if before["currency"] == "M tokens" else Decimal(1)
        for field in ("input_price", "output_price"):
            expected[field] = str(
                (Decimal(before[field]) / divisor).quantize(Decimal("0.000001"))
            )
    if expected != after:
        raise ValueError("计划中的改动不符合能力规范化及报价换算规则")


async def apply_plan(db, plan, *, reverse=False):
    """全部校验并持有行锁后才修改；已达到目标的条目可重复执行。由调用方提交事务。"""
    if (
        set(plan) != {"format", "database", "changes", "unresolved"}
        or plan["format"] != 1
        or not isinstance(plan["changes"], list)
    ):
        raise ValueError("不支持的计划格式")
    if plan["database"] != db.get_bind().url.database:
        raise ValueError("计划数据库与当前目标不一致，拒绝跨库应用")
    entries = sorted(plan["changes"], key=lambda item: item["id"])
    if len({entry["id"] for entry in entries}) != len(entries):
        raise ValueError("计划包含重复模型 ID")
    pending = []
    for entry in entries:
        _validate_entry(entry)
        row = await db.scalar(
            select(LLMModel)
            .where(LLMModel.id == entry["id"])
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if row is None:
            raise ValueError(f"模型 {entry['id']} 已删除，拒绝继续")
        source, target = (
            (entry["after"], entry["before"])
            if reverse
            else (entry["before"], entry["after"])
        )
        current = _snapshot(row)
        if current == target:
            continue
        if current != source:
            raise ValueError(f"模型 {row.id} 配置已变化，拒绝覆盖；请重新调查")
        pending.append((row, target))
    for row, target in pending:
        row.capabilities = target["capabilities"]
        row.currency = target["currency"]
        row.input_price = Decimal(target["input_price"])
        row.output_price = Decimal(target["output_price"])
    await db.flush()
    return len(pending)


async def _main(args):
    # 必须由调用者明确选择数据库；不默认连接开发库，不直接读取或修改根配置文件。
    os.environ["DB_NAME"] = args.database
    from src.core.config import get_settings
    from src.infra.database import AsyncSessionLocal, engine

    if get_settings().DB_NAME != args.database:
        raise ValueError("数据库配置与显式目标不一致")
    plan_path = Path(args.plan)
    try:
        async with AsyncSessionLocal() as db:
            if args.action == "dry-run":
                mapping = (
                    json.loads(Path(args.currency_map).read_text(encoding="utf-8"))
                    if args.currency_map
                    else {}
                )
                plan = await build_plan(db, mapping)
                # 独占创建，防止覆盖既有回滚快照。
                with plan_path.open("x", encoding="utf-8") as output:
                    json.dump(plan, output, ensure_ascii=False, indent=2)
                print(
                    f"调查完成：{len(plan['changes'])} 项可修复，{len(plan['unresolved'])} 项币种待确认；尚未写入数据库"
                )
            else:
                plan = json.loads(plan_path.read_text(encoding="utf-8"))
                count = await apply_plan(db, plan, reverse=args.action == "rollback")
                await db.commit()
                print(f"{args.action} 完成：{count} 个模型；历史账单未修改")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("dry-run", "apply", "rollback"))
    parser.add_argument(
        "--database", required=True, choices=("chenguang", "chenguang_test")
    )
    parser.add_argument("--plan", required=True, help="无密钥 JSON 计划/回滚快照路径")
    parser.add_argument(
        "--currency-map", help='dry-run 使用的逐模型 ID 映射，例如 {"123":"CNY"}'
    )
    asyncio.run(_main(parser.parse_args()))
