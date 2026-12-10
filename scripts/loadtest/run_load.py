"""真实HTTP SSE闭环压测；成功与失败分开统计，原始请求可复核。"""

import argparse
import asyncio
import hashlib
import json
import platform
import subprocess
import time
from collections import Counter
from pathlib import Path

import httpx
import psutil


def percentiles(values):
    values = sorted(v for v in values if v is not None)
    if not values:
        return {"p50": None, "p95": None, "p99": None}

    def percentile(fraction):
        position = (len(values) - 1) * fraction
        low = int(position)
        high = min(low + 1, len(values) - 1)
        return round(values[low] + (values[high] - values[low]) * (position - low), 3)

    return {
        name: percentile(fraction)
        for name, fraction in [("p50", 0.5), ("p95", 0.95), ("p99", 0.99)]
    }


def summarize(records, elapsed):
    successful = [r for r in records if r["success"]]
    return {
        "requests": len(records),
        "successful": len(successful),
        "failed": len(records) - len(successful),
        "success_rate": len(successful) / len(records) * 100 if records else 0,
        "completed_per_second": len(successful) / elapsed if elapsed else 0,
        "elapsed_seconds": elapsed,
        "errors": dict(
            Counter(r.get("error", "unknown") for r in records if not r["success"])
        ),
        **{
            metric: percentiles(r.get(metric) for r in successful)
            for metric in ["first_byte_ms", "first_content_ms", "total_ms"]
        },
    }


async def one_request(client, url, key, scene, index, timeout=150):
    started = time.perf_counter()
    record = {
        "index": index,
        "scene": scene,
        "http_status": None,
        "first_byte_ms": None,
        "first_content_ms": None,
        "total_ms": None,
        "done": False,
        "success": False,
        "error": None,
        "conversation_id": None,
    }
    buffer = ""
    try:
        async with asyncio.timeout(timeout):
            async with client.stream(
                "POST",
                url,
                headers={"Authorization": "Bearer " + key},
                json={"message": "loadtest:" + scene, "stream": True},
            ) as response:
                record["http_status"] = response.status_code
                if response.status_code != 200:
                    record["error"] = f"http_{response.status_code}"
                    body = await response.aread()
                    if body:
                        record["first_byte_ms"] = (time.perf_counter() - started) * 1000
                else:
                    async for chunk in response.aiter_text():
                        now = (time.perf_counter() - started) * 1000
                        if chunk and record["first_byte_ms"] is None:
                            record["first_byte_ms"] = now
                        buffer += chunk.replace("\r\n", "\n")
                        while "\n\n" in buffer:
                            frame, buffer = buffer.split("\n\n", 1)
                            event = next(
                                (
                                    line[7:]
                                    for line in frame.splitlines()
                                    if line.startswith("event: ")
                                ),
                                None,
                            )
                            raw = "\n".join(
                                line[6:]
                                for line in frame.splitlines()
                                if line.startswith("data: ")
                            )
                            if not raw:
                                continue
                            data = json.loads(raw)
                            if event == "conversation":
                                record["conversation_id"] = data.get("conversation_id")
                            if (
                                event == "token"
                                and data.get("delta")
                                and record["first_content_ms"] is None
                            ):
                                record["first_content_ms"] = now
                            if event == "done":
                                record["done"] = True
                            if event == "error":
                                record["error"] = "sse_error"
                        if len(buffer) > 1024 * 1024:
                            raise ValueError("SSE frame too large")
                    if buffer.strip():
                        record["error"] = record["error"] or "incomplete_frame"
    except TimeoutError:
        record["error"] = "timeout"
    except Exception as exc:
        record["error"] = type(exc).__name__
        chain = []
        cause = exc
        for _ in range(4):
            chain.append(
                {
                    "type": type(cause).__name__,
                    "errno": getattr(cause, "errno", None),
                    "winerror": getattr(cause, "winerror", None),
                }
            )
            cause = cause.__cause__
            if cause is None:
                break
        record["error_chain"] = chain
    record["total_ms"] = (time.perf_counter() - started) * 1000
    record["success"] = (
        record["http_status"] == 200
        and record["done"]
        and record["first_content_ms"] is not None
        and record["error"] is None
    )
    if not record["success"] and not record["error"]:
        record["error"] = "missing_done_or_content"
    return record


async def sample_process(pid, samples, stop):
    processes = {}
    root = psutil.Process(pid)
    while not stop.is_set():
        try:
            current = [root, *root.children(recursive=True)]
            cpu = rss = 0
            for process in current:
                if process.pid not in processes:
                    processes[process.pid] = process
                    process.cpu_percent()
                tracked = processes[process.pid]
                cpu += tracked.cpu_percent()
                rss += tracked.memory_info().rss
            samples.append(
                {
                    "time": time.time(),
                    "cpu_percent": cpu,
                    "rss_bytes": rss,
                    "processes": len(current),
                }
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            samples.append({"time": time.time(), "error": "process_unavailable"})
        try:
            await asyncio.wait_for(stop.wait(), 0.5)
        except TimeoutError:
            pass


async def run_stage(
    client, base, manifest, scene, concurrency, duration, ramp, backend_pid
):
    started = time.perf_counter()
    deadline = started + ramp + duration
    records = []
    samples = []
    stop = asyncio.Event()
    active = peak = 0
    monitor = (
        asyncio.create_task(sample_process(backend_pid, samples, stop))
        if backend_pid
        else None
    )

    async def worker(number):
        nonlocal active, peak
        await asyncio.sleep(ramp * number / concurrency)
        index = 0
        while time.perf_counter() < deadline:
            active += 1
            peak = max(peak, active)
            try:
                record = await one_request(
                    client,
                    f"{base}/api/v1/open/agents/{manifest['agents'][scene]}/chat",
                    manifest["keys"][number % len(manifest["keys"])],
                    scene,
                    number * 100000 + index,
                )
                records.append(record)
            finally:
                active -= 1
            index += 1

    try:
        await asyncio.gather(*(worker(i) for i in range(concurrency)))
    finally:
        stop.set()
        if monitor:
            await monitor
    elapsed = time.perf_counter() - started
    summary = summarize(records, elapsed)
    summary.update(
        scene=scene,
        concurrency=concurrency,
        peak_inflight=peak,
        duration_seconds=duration,
        ramp_seconds=ramp,
        capacity_pass=summary["success_rate"] >= 99
        and summary["first_content_ms"]["p95"] is not None
        and summary["first_content_ms"]["p95"] <= 1800,
    )
    return {"summary": summary, "requests": records, "resources": samples}


def hardware():
    cpu = platform.processor()
    if platform.system() == "Windows":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            ) as key:
                cpu = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
        except OSError:
            pass
    return {
        "cpu": cpu,
        "physical_cores": psutil.cpu_count(logical=False),
        "logical_cores": psutil.cpu_count(),
        "memory_bytes": psutil.virtual_memory().total,
        "os": platform.platform(),
        "python": platform.python_version(),
    }


def markdown(result):
    lines = [
        "# 压测原始汇总",
        "",
        "可承载口径：成功率 ≥99% 且成功请求首内容 P95 ≤1800ms。吞吐分母含爬坡及排空。",
        "",
        "| 场景 | 并发 | 成功/请求 | 成功率 | 首内容 P50/P95/P99 ms | 完成/秒 | 可承载 |",
        "|---|---:|---:|---:|---|---:|---|",
    ]
    for stage in result["stages"]:
        s = stage["summary"]
        p = s["first_content_ms"]
        lines.append(
            f"| {s['scene']} | {s['concurrency']} | {s['successful']}/{s['requests']} | {s['success_rate']:.2f}% | {p['p50']}/{p['p95']}/{p['p99']} | {s['completed_per_second']:.3f} | {'是' if s['capacity_pass'] else '否'} |"
        )
    return "\n".join(lines) + "\n"


async def main(args):
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    if manifest.get("database") != "chenguang_test" or manifest.get("redis_db") != 15:
        raise RuntimeError("manifest隔离信息错误")
    if args.base not in {"http://127.0.0.1:8090", "http://localhost:8090"}:
        raise RuntimeError("仅允许压测专用8090后端")
    async with httpx.AsyncClient(trust_env=False, timeout=3) as probe:
        mock = (
            await probe.get(manifest["mock_url"].removesuffix("/v1") + "/health")
        ).json()["config"]
    result = {
        "provenance": {
            "git_head": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], text=True
            ).strip(),
            "runtime_sha256": hashlib.sha256(
                Path("src/modules/agent/runtime.py").read_bytes()
            ).hexdigest(),
        },
        "hardware": hardware(),
        "configuration": {
            "workers": args.workers,
            "pool_size": 10,
            "max_overflow": 20,
            "mock_first_token_ms": mock["first_token_ms"],
            "mock_tokens_per_second": mock["tokens_per_second"],
            "mock_output_tokens": mock["output_tokens"],
            "mock_error_rate": mock["error_rate"],
            "database": "chenguang_test",
            "redis_db": 15,
        },
        "stages": [],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    async with httpx.AsyncClient(
        timeout=150,
        limits=httpx.Limits(
            max_connections=max(args.concurrency) * 2,
            max_keepalive_connections=max(args.concurrency),
        ),
        trust_env=False,
    ) as client:
        for scene in args.scenes:
            for concurrency in args.concurrency:
                stage = await run_stage(
                    client,
                    args.base,
                    manifest,
                    scene,
                    concurrency,
                    args.duration,
                    args.ramp,
                    args.backend_pid,
                )
                result["stages"].append(stage)
                args.output.write_text(
                    json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                args.output.with_suffix(".md").write_text(
                    markdown(result), encoding="utf-8"
                )
                print(json.dumps(stage["summary"], ensure_ascii=False), flush=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--manifest", type=Path, default=Path(".cache/loadtest/manifest.json")
    )
    parser.add_argument("--base", default="http://127.0.0.1:8090")
    parser.add_argument(
        "--concurrency", type=int, nargs="+", default=[50, 100, 200, 300]
    )
    parser.add_argument(
        "--scenes", nargs="+", choices=["S1", "S2"], default=["S1", "S2"]
    )
    parser.add_argument("--duration", type=float, default=30)
    parser.add_argument("--ramp", type=float, default=3)
    parser.add_argument("--backend-pid", type=int)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("docs/benchmarks/raw/single-worker-before.json"),
    )
    asyncio.run(main(parser.parse_args()))
