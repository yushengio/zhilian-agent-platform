import argparse
import asyncio
from datetime import date

from src.modules.analytics.service import rebuild_daily_stats


async def main():
    parser = argparse.ArgumentParser(description="重建每日用量汇总")
    parser.add_argument(
        "--from", dest="date_from", type=date.fromisoformat, required=True
    )
    parser.add_argument("--to", dest="date_to", type=date.fromisoformat, required=True)
    args = parser.parse_args()
    if args.date_to < args.date_from:
        parser.error("--to 不能早于 --from")
    await rebuild_daily_stats(args.date_from, args.date_to)
    print(f"日用量汇总已重建：{args.date_from} 至 {args.date_to}")


if __name__ == "__main__":
    asyncio.run(main())
