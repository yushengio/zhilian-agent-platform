import re
from collections.abc import Iterable


def next_version(versions: Iterable[str]) -> str:
    """在父资源锁内按历史最高序号递增，回滚不倒退发布序列。"""
    values = [
        tuple(map(int, match.groups()))
        for value in versions
        if (match := re.fullmatch(r"v(\d+)\.(\d+)", value or ""))
    ]
    major, minor = max(values, default=(0, 1))
    return f"v{major}.{minor + 1}"
