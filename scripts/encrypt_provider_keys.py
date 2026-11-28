import asyncio

from cryptography.fernet import InvalidToken
from sqlalchemy import select

from src.infra.database import AsyncSessionLocal
from src.modules.provider.model import ModelProvider
from src.utils.crypto_utils import decrypt, encrypt


async def encrypt_provider_keys() -> int:
    changed = 0
    async with AsyncSessionLocal() as session:
        async with session.begin():
            providers = (
                await session.scalars(
                    select(ModelProvider).where(ModelProvider.api_key.is_not(None))
                )
            ).all()
            for provider in providers:
                try:
                    decrypt(provider.api_key)
                except (InvalidToken, ValueError):
                    provider.api_key = encrypt(provider.api_key)
                    changed += 1
    return changed


async def main() -> None:
    print(f"已加密供应商 Key: {await encrypt_provider_keys()}")


if __name__ == "__main__":
    asyncio.run(main())
