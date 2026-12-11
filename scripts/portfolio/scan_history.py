"""Git历史启发式密钥审计：仅输出提交、文件、规则，不输出命中内容。"""

import json
import re
import shutil
import subprocess
from pathlib import Path

RULES = {
    "openai-compatible-key": re.compile(r"\bsk-[A-Za-z0-9_-]{24,}\b"),
    "aws-access-key": re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    "github-token": re.compile(
        r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{50,})\b"
    ),
    "private-key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "jwt-literal": re.compile(
        r"\beyJ[A-Za-z0-9_-]{15,}\.eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{20,}\b"
    ),
    "secret-assignment": re.compile(
        r"""(?i)(?:api[_-]?key|access[_-]?token|secret[_-]?key|password)\s*[=:]\s*["']([A-Za-z0-9_+/=-]{24,})["']"""
    ),
}


def scan():
    findings = set()
    commit = ""
    path = ""
    # .env不在历史的元数据检查已先执行；排除所有dotenv路径，不读取其内容。
    command = [
        "git",
        "log",
        "--all",
        "-p",
        "--no-ext-diff",
        "--no-color",
        "--format=COMMIT:%H",
        "--",
        ".",
        ":(exclude).env",
        ":(exclude)**/.env",
        ":(exclude)**/.env.*",
        ":(exclude).env.*",
    ]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    for raw in process.stdout:
        line = raw.decode("utf-8", errors="replace").rstrip()
        if line.startswith("COMMIT:"):
            commit = line[7:]
            continue
        if line.startswith("+++ b/"):
            path = line[6:]
            continue
        if not line.startswith("+") or line.startswith("+++"):
            continue
        for rule, pattern in RULES.items():
            if pattern.search(line[1:]):
                findings.add((commit, path, rule))
    _, error = process.communicate()
    if process.returncode:
        raise RuntimeError("git历史扫描失败：" + error.decode(errors="replace"))
    result = {
        "scanner": "git log --all -p + heuristic regex",
        "gitleaks_available": bool(shutil.which("gitleaks")),
        "commit_count": int(
            subprocess.check_output(["git", "rev-list", "--all", "--count"])
        ),
        "findings": [
            {"commit": c, "file": p, "rule": r} for c, p, r in sorted(findings)
        ],
        "limitations": "启发式规则不证明无全部密钥；dotenv文件内容未读取",
    }
    target = Path(".cache/portfolio-history-scan.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    scan()
