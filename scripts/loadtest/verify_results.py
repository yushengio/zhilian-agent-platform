"""独立重算原始压测记录的分母、成功条件和分位数，防止报告口径漂移。"""

import argparse
import hashlib
import json
from pathlib import Path
from statistics import quantiles


def verify(path):
    result = json.loads(path.read_text(encoding="utf-8"))
    checked = 0
    for stage in result["stages"]:
        summary = stage["summary"]
        records = stage["requests"]
        successful = []
        for record in records:
            success = (
                record["http_status"] == 200
                and record["done"]
                and record["first_content_ms"] is not None
                and record["error"] is None
            )
            assert success == record["success"]
            assert record["total_ms"] >= 0
            if success:
                successful.append(record)
        assert summary["requests"] == len(records) and summary["successful"] == len(
            successful
        )
        assert summary["failed"] == len(records) - len(successful)
        assert (
            abs(summary["success_rate"] - len(successful) / len(records) * 100) < 1e-9
        )
        assert (
            abs(
                summary["completed_per_second"]
                - len(successful) / summary["elapsed_seconds"]
            )
            < 1e-9
        )
        for metric in ["first_byte_ms", "first_content_ms", "total_ms"]:
            values = [r[metric] for r in successful]
            if not values:
                expected = {"p50": None, "p95": None, "p99": None}
            elif len(values) == 1:
                expected = {name: round(values[0], 3) for name in ["p50", "p95", "p99"]}
            else:
                q = quantiles(values, n=100, method="inclusive")
                expected = {
                    "p50": round(q[49], 3),
                    "p95": round(q[94], 3),
                    "p99": round(q[98], 3),
                }
            assert summary[metric] == expected, (
                path,
                summary["scene"],
                summary["concurrency"],
                metric,
            )
        passed = (
            summary["success_rate"] >= 99
            and bool(successful)
            and summary["first_content_ms"]["p95"] <= 1800
        )
        assert passed == summary["capacity_pass"]
        assert any("cpu_percent" in r and "rss_bytes" in r for r in stage["resources"])
        checked += len(records)
    return {
        "file": path.name,
        "stages": len(result["stages"]),
        "requests_checked": checked,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "valid": True,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("results", type=Path, nargs="+")
    args = parser.parse_args()
    checks = [verify(path) for path in args.results]
    Path("docs/benchmarks/raw/verification.json").write_text(
        json.dumps(checks, indent=2), encoding="utf-8"
    )
    print(json.dumps(checks, indent=2))
