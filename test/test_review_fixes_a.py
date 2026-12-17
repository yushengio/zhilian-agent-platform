"""R01 的 origin 和只写凭据保留契约。"""

import pytest

from src.modules.tool.service import ToolService
from src.utils.crypto_utils import decrypt, encrypt


@pytest.mark.parametrize(
    "url,retained",
    [
        ("https://EXAMPLE.test:443/new-path?q=x", True),
        ("https://example.test./new-path", True),
        ("http://example.test/path", False),
        ("https://other.test/path", False),
        ("https://example.test:444/path", False),
    ],
)
def test_header_mask_only_retains_cipher_for_same_origin(url, retained):
    cipher = encrypt("synthetic-key")
    result = ToolService._encrypt_headers(
        {"url": url, "headers": {"Authorization": "******"}},
        {"url": "https://example.test/path", "headers": {"Authorization": cipher}},
    )
    assert ("Authorization" in result["headers"]) is retained
    if retained:
        assert result["headers"]["Authorization"] == cipher


def test_new_key_and_header_deletion_after_origin_change():
    previous = {
        "url": "https://example.test/old",
        "headers": {"Authorization": encrypt("old-synthetic")},
    }
    updated = ToolService._encrypt_headers(
        {"url": "https://new.test/", "headers": {"Authorization": "new-synthetic"}},
        previous,
    )
    assert decrypt(updated["headers"]["Authorization"]) == "new-synthetic"
    removed = ToolService._encrypt_headers(
        {"url": "https://new.test/", "headers": {}}, previous
    )
    assert removed["headers"] == {}


def test_mask_without_previous_cipher_is_not_a_new_credential():
    with pytest.raises(ValueError, match="占位符"):
        ToolService._encrypt_headers(
            {"url": "https://example.test/", "headers": {"Authorization": "******"}}
        )
