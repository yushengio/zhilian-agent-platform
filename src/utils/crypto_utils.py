from cryptography.fernet import Fernet

from src.core.config import get_settings


def _fernet() -> Fernet:
    key = get_settings().ENCRYPTION_KEY
    if not key:
        raise RuntimeError(
            "ENCRYPTION_KEY 未配置；请使用 Fernet.generate_key() 生成密钥"
        )
    try:
        return Fernet(key.encode("utf-8"))
    except (ValueError, TypeError) as exc:
        raise RuntimeError("ENCRYPTION_KEY 不是合法的 Fernet 密钥") from exc


def encrypt(plain: str) -> str:
    return _fernet().encrypt(plain.encode("utf-8")).decode("utf-8")


def decrypt(token: str) -> str:
    return _fernet().decrypt(token.encode("utf-8")).decode("utf-8")


def is_encrypted(value: str) -> bool:
    """仅识别 Fernet 格式，不把换密钥后的合法密文误当作明文。"""
    import base64
    import binascii

    if not isinstance(value, str) or not value.startswith("gAAAA"):
        return False
    try:
        raw = base64.b64decode(value.encode("ascii"), altchars=b"-_", validate=True)
        return len(raw) >= 73 and raw[0] == 0x80
    except (ValueError, UnicodeError, binascii.Error):
        return False
