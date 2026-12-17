from datetime import datetime, timedelta, timezone

import jwt
import pytest

from src.core.config import get_settings
from src.utils.jwt_utils import ALGORITHM, encode_jwt, verify_jwt


def test_encode_jwt():
    token = encode_jwt({"sub": "123", "username": "test-user"})
    assert token


def test_verify_jwt():
    token = encode_jwt({"sub": "123", "username": "test-user"})
    payload = verify_jwt(token)
    assert (
        jwt.decode(token, get_settings().JWT_SECRET_KEY, algorithms=[ALGORITHM])["sub"]
        == "123"
    )
    assert payload["sub"] == "123"
    assert payload["username"] == "test-user"


def test_verify_jwt_rejects_expired_token():
    token = jwt.encode(
        {"sub": "123", "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
        get_settings().JWT_SECRET_KEY,
        algorithm=ALGORITHM,
    )
    with pytest.raises(Exception):
        verify_jwt(token)
