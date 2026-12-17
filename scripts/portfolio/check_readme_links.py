"""检查中英文 README 中本地链接和图片是否存在。"""

import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[2]
READMES = (ROOT / "README.md", ROOT / "README.en.md")
LINK = re.compile(r"!?\[[^\]]*\]\((<[^>]+>|[^\s)]+)(?:\s+[^)]*)?\)")


def main() -> int:
    checked = 0
    missing: list[str] = []
    for readme in READMES:
        content = readme.read_text(encoding="utf-8")
        for match in LINK.finditer(content):
            target = match.group(1).strip("<>")
            parsed = urlsplit(target)
            if parsed.scheme or parsed.netloc or target.startswith("#"):
                continue
            relative_path = unquote(parsed.path)
            if not relative_path:
                continue
            checked += 1
            resolved = (readme.parent / relative_path).resolve()
            if not resolved.exists():
                missing.append(f"{readme.relative_to(ROOT)}: {target}")

    if missing:
        print("Missing README targets:")
        print("\n".join(missing))
        return 1
    print(f"README relative targets checked: {checked}; missing: 0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
