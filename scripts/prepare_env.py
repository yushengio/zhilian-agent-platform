import argparse
import base64
import secrets
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="补全指定配置文件中的空缺安全配置")
    parser.add_argument("--env-file", default=".env")
    env_path = Path(parser.parse_args().env_file)
    if not env_path.exists():
        raise SystemExit("缺少 .env；请先从 .env.example 复制并填写必填项")
    lines = env_path.read_text(encoding="utf-8").splitlines()
    values = {}
    for line in lines:
        if line.strip() and not line.lstrip().startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    generated = {
        "JWT_SECRET_KEY": secrets.token_hex(32),
        "ENCRYPTION_KEY": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(
            "ascii"
        ),
        "MYSQL_ROOT_PASSWORD": secrets.token_urlsafe(32),
        "REDIS_PASSWORD": secrets.token_urlsafe(32),
        "MINIO_ROOT_PASSWORD": secrets.token_urlsafe(32),
    }
    changed = set()
    normalized = []
    for line in lines:
        if "=" not in line or line.lstrip().startswith("#"):
            normalized.append(line)
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key in generated and (
            not value.strip() or value.strip().startswith("replace-with-")
        ):
            normalized.append(f"{key}={generated[key]}")
            changed.add(key)
        else:
            normalized.append(line)
    env_path.write_text("\n".join(normalized) + "\n", encoding="utf-8")
    print(f"已生成空缺的安全配置项数量：{len(changed)}")
    required = (
        "DB_PASSWORD",
        "DEEPSEEK_API_KEY",
        "EMBEDDING_API_KEY",
        "ADMIN_PASSWORD",
    )
    missing = [
        key
        for key in required
        if not values.get(key)
        or values[key].startswith("replace-with-")
        or values[key].startswith("your-")
    ]
    if missing:
        print(
            "请在 .env 中填写必填配置项（仅显示变量名，不显示值）："
            + ", ".join(missing)
        )
        raise SystemExit(1)


if __name__ == "__main__":
    main()
