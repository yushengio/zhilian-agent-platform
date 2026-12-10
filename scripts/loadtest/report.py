"""从保留原始结果生成报告表格，不调整成功或可承载口径。"""

import json
from pathlib import Path


def value(number):
    return "—" if number is None else f"{number:.1f}"


def update_report():
    root = Path("docs/benchmarks/raw")
    names = [
        "single-worker-before",
        "single-worker-after",
        "two-worker-after",
        "four-worker-target",
        "low-concurrency-after",
    ]
    tables = []
    runs = []
    for name in names:
        source = root / (name + ".json")
        if not source.exists():
            continue
        run = json.loads(source.read_text(encoding="utf-8"))
        runs.append((name, run))
        tables += [
            "",
            f"### {name}",
            "",
            "原始请求与资源样本：[" + name + ".json](raw/" + name + ".json)。",
            "",
            "| 场景 | 并发/峰值在途 | 成功/总数 | 成功率 | 首内容 P50/P95/P99 ms | 完成/秒 | 可承载 |",
            "|---|---:|---:|---:|---|---:|---|",
        ]
        for stage in run["stages"]:
            s = stage["summary"]
            p = s["first_content_ms"]
            tables.append(
                f"| {s['scene']} | {s['concurrency']}/{s['peak_inflight']} | {s['successful']}/{s['requests']} | {s['success_rate']:.2f}% | {value(p['p50'])}/{value(p['p95'])}/{value(p['p99'])} | {s['completed_per_second']:.3f} | {'是' if s['capacity_pass'] else '否'} |"
            )
        tables += [
            "",
            "| 场景/并发 | 首字节 P50/P95/P99 ms | 总耗时 P50/P95/P99 ms | CPU均值/峰值 % | RSS峰值 MiB |",
            "|---|---|---|---:|---:|",
        ]
        for stage in run["stages"]:
            s = stage["summary"]
            byte = s["first_byte_ms"]
            total = s["total_ms"]
            samples = [r for r in stage["resources"] if "cpu_percent" in r]
            cpu_mean = (
                sum(r["cpu_percent"] for r in samples) / len(samples) if samples else 0
            )
            cpu_peak = max((r["cpu_percent"] for r in samples), default=0)
            rss = max((r["rss_bytes"] for r in samples), default=0) / 1024**2
            tables.append(
                f"| {s['scene']}/{s['concurrency']} | {'/'.join(value(byte[k]) for k in ['p50', 'p95', 'p99'])} | {'/'.join(value(total[k]) for k in ['p50', 'p95', 'p99'])} | {cpu_mean:.1f}/{cpu_peak:.1f} | {rss:.1f} |"
            )
        tables += ["", "失败分布（没有失败记为无）：", ""]
        for stage in run["stages"]:
            s = stage["summary"]
            tables.append(
                f"- {s['scene']}/{s['concurrency']}："
                + (
                    ", ".join(f"{key}={count}" for key, count in s["errors"].items())
                    or "无"
                )
                + "。"
            )
    p = Path("docs/benchmarks/2026-12-压测报告.md")
    text = p.read_text(encoding="utf-8")
    a = text.index("完整阶梯为")
    b = text.index("\n## 瓶颈证据", a)
    text = (
        text[:a]
        + "完整阶梯为S1/S2各50、100、200、300；阶段之间顺序执行，排空后再进入下一级。补充配置/低并发按对应小节记录。\n"
        + "\n".join(tables)
        + "\n"
        + text[b:]
    )
    marker = "## 当前实测可引用表述"
    if marker in text:
        text = text[: text.index(marker)]
    text = text.rstrip() + "\n\n" + marker + "\n\n"
    for name, run in runs:
        if name == "single-worker-before":
            continue
        for scene in ["S1", "S2"]:
            if not any(stage["summary"]["scene"] == scene for stage in run["stages"]):
                continue
            passing = [
                s["summary"]
                for s in run["stages"]
                if s["summary"]["scene"] == scene and s["summary"]["capacity_pass"]
            ]
            if passing:
                best = max(passing, key=lambda s: s["concurrency"])
                text += f"- {name} / {scene}：本机{run['configuration']['workers']} worker、模拟模型首token800ms/30单元每秒/200输出条件下，在本次测过的阶梯中最高满足口径为{best['concurrency']}路，成功{best['successful']}/{best['requests']}（{best['success_rate']:.2f}%），首内容P95 {best['first_content_ms']['p95']:.1f}ms。\n"
            else:
                text += f"- {name} / {scene}：已测阶段没有满足该口径的并发点，不能声称可承载其最低阶梯。\n"
    p.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    update_report()
