"""只读采集测试库连接状态，不输出SQL正文或连接凭据。"""

import argparse
import asyncio
import json
from pathlib import Path

from scripts.loadtest.environment import assert_isolated, configure


async def main(output):
    settings = assert_isolated()
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    try:
        async with engine.connect() as db:
            rows = (
                (
                    await db.execute(
                        text(
                            "SELECT COMMAND,STATE,COUNT(*) AS connections FROM information_schema.PROCESSLIST WHERE DB='chenguang_test' AND ID<>CONNECTION_ID() GROUP BY COMMAND,STATE"
                        )
                    )
                )
                .mappings()
                .all()
            )
            transactions = await db.scalar(
                text(
                    "SELECT COUNT(*) FROM information_schema.INNODB_TRX t JOIN information_schema.PROCESSLIST p ON t.trx_mysql_thread_id=p.ID WHERE p.DB='chenguang_test'"
                )
            )
        result = {
            "database": "chenguang_test",
            "states": [dict(row) for row in rows],
            "open_transactions": transactions,
        }
        output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(result, ensure_ascii=False))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    configure()
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("docs/benchmarks/raw/current-connection-diagnostic.json"),
    )
    args = parser.parse_args()
    asyncio.run(main(args.output))
