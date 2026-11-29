import asyncio

from cryptography.fernet import InvalidToken
from sqlalchemy import select

from src.infra.database import AsyncSessionLocal
from src.modules.provider.model import ModelProvider
from src.utils.crypto_utils import decrypt, encrypt, is_encrypted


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
                if provider.api_key == "":
                    provider.api_key = None
                    changed += 1
                    continue
                if is_encrypted(provider.api_key):
                    try:
                        if decrypt(provider.api_key) == "":
                            provider.api_key = None
                            changed += 1
                    except (InvalidToken, ValueError):
                        print(f"供应商 ID {provider.id} 的 API Key 无法解密，请重新填写；保留原值")
                else:
                    provider.api_key = encrypt(provider.api_key)
                    changed += 1
    return changed


async def main() -> None:
    print(f"已加密供应商 Key: {await encrypt_provider_keys()}")


if __name__ == "__main__":
    asyncio.run(main())
