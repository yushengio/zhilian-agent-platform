"""可复核的字段/页面步骤与手写源码行数统计，不生成人工耗时。"""

import json
from pathlib import Path

COMMON = [
    ("工具创建页填写并保存", ["工具名称", "工具描述", "请求 URL", "参数 JSON Schema"]),
    ("工具详情测试页执行一次", ["测试参数 JSON"]),
    ("工具列表启用工具", []),
    (
        "Agent 创建页填写并保存",
        ["Agent 名称", "模型选择", "系统提示词", "启用工具", "工具选择"],
    ),
    ("Agent 详情发布版本", []),
    ("Agent 详情启动", []),
    ("Agent 测试页验证流式及历史", ["测试消息"]),
]


def measure():
    root = Path(__file__).parent / "baseline"
    files = {
        name: sum(
            1
            for line in (root / name).read_text(encoding="utf-8-sig").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        )
        for name in ["app.py", "storage.py", "rag.py"]
    }
    result = {}
    for scene in ["E1", "E2"]:
        steps = list(COMMON)
        source = ["app.py", "storage.py"]
        if scene == "E2":
            steps = [
                ("知识库创建页保存", ["知识库名称"]),
                ("文档页上传合成文本", ["文本文件"]),
                *steps,
            ]
            steps[5] = (steps[5][0], [*steps[5][1], "启用 RAG", "知识库选择"])
            source.append("rag.py")
        result[scene] = {
            "platform": {
                "steps": [
                    {"action": action, "fields": fields} for action, fields in steps
                ],
                "page_steps": len(steps),
                "fields": sum(len(fields) for _, fields in steps),
                "code_lines": 0,
            },
            "manual": {
                "files": {name: files[name] for name in source},
                "file_count": len(source),
                "code_lines": sum(files[name] for name in source),
            },
        }
    return result


if __name__ == "__main__":
    payload = measure()
    target = Path("docs/benchmarks/raw/efficiency-counts.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))
