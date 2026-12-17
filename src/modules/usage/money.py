"""费用只在同币种内求和，旧错误标签保留为未知币种。"""

from collections import defaultdict
from decimal import Decimal

SUPPORTED_CURRENCIES = frozenset(
    {"CNY", "USD", "EUR", "GBP", "JPY", "HKD", "AUD", "CAD", "CHF", "SGD"}
)


def currency_key(value: str | None) -> str:
    return value if value in SUPPORTED_CURRENCIES else "UNKNOWN"


def costs_by_currency(records) -> dict[str, str]:
    totals = defaultdict(lambda: Decimal(0))
    for row in records:
        totals[currency_key(row.get("currency"))] += Decimal(str(row.get("cost") or 0))
    return {key: str(value) for key, value in sorted(totals.items())}
