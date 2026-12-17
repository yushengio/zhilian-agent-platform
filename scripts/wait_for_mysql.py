import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from src.core.config import get_settings


async def main() -> None:
    settings = get_settings()
    engine = create_async_engine(settings.DATABASE_URL, pool_pre_ping=True)
    try:
        for attempt in range(60):
            try:
                async with engine.connect() as connection:
                    await connection.execute(text("SELECT 1"))
                print("MySQL is ready")
                return
            except Exception as error:
                if attempt == 59:
                    raise RuntimeError(
                        "MySQL did not become ready within 120 seconds"
                    ) from error
                await asyncio.sleep(2)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
