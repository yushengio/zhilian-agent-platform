"""启动独立mock/后端、准备数据、执行阶梯，退出时仅清理本次子进程。"""

import argparse
import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import psutil

from scripts.loadtest.environment import assert_isolated, configure


async def ready(url, process, timeout=45):
    started = time.monotonic()
    async with httpx.AsyncClient(trust_env=False, timeout=2) as client:
        while time.monotonic() - started < timeout:
            if process.poll() is not None:
                raise RuntimeError(f"子进程已退出 {process.returncode}")
            try:
                response = await client.get(url)
                if response.status_code == 200:
                    return response.json()
            except httpx.HTTPError:
                pass
            await asyncio.sleep(0.5)
    raise TimeoutError("压测专用服务启动超时")


def stop(process):
    if process.poll() is not None:
        return
    try:
        root = psutil.Process(process.pid)
        children = root.children(recursive=True)
        for child in children:
            child.terminate()
        root.terminate()
        _, alive = psutil.wait_procs([root, *children], timeout=5)
        for item in alive:
            item.kill()
        process.wait(timeout=5)
    except psutil.NoSuchProcess:
        pass


async def main(args):
    configure()
    assert_isolated()
    from scripts.loadtest.prepare import prepare
    from src.infra.database import engine
    from src.infra.redis_cache import _redis_client

    directory = Path(".cache/loadtest")
    directory.mkdir(parents=True, exist_ok=True)
    # 已占用端口直接拒绝；从不停止未知服务。
    async with httpx.AsyncClient(trust_env=False, timeout=1) as client:
        for port in [8090, 8091]:
            try:
                await client.get(f"http://127.0.0.1:{port}/health")
            except httpx.HTTPError:
                continue
            raise RuntimeError(f"端口{port}已有服务，不覆盖")
    processes = []
    logs = []
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        for name, cmd in [
            (
                "mock",
                [
                    "-m",
                    "uvicorn",
                    "scripts.loadtest.mock_llm:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    "8091",
                    "--no-access-log",
                ],
            ),
            (
                "backend",
                [
                    "-m",
                    "uvicorn",
                    "scripts.loadtest.backend:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    "8090",
                    "--workers",
                    str(args.workers),
                    "--no-access-log",
                ],
            ),
        ]:
            handle = (directory / f"{args.label}-{name}.log").open(
                "w", encoding="utf-8"
            )
            logs.append(handle)
            process = subprocess.Popen(
                [sys.executable, *cmd],
                stdout=handle,
                stderr=subprocess.STDOUT,
                env=dict(os.environ),
                creationflags=flags,
            )
            processes.append(process)
            if name == "mock":
                mock = await ready("http://127.0.0.1:8091/health", process)
                summary = await prepare(directory / "manifest.json")
                print("prepared " + json.dumps(summary), flush=True)
            else:
                await ready("http://127.0.0.1:8090/health", process)
        state = {
            "mock_pid": processes[0].pid,
            "backend_pid": processes[1].pid,
            "workers": args.workers,
            "mock": mock,
            "database": "chenguang_test",
            "redis_db": 15,
        }
        (directory / f"{args.label}-processes.json").write_text(
            json.dumps(state, indent=2), encoding="utf-8"
        )
        # 先验证单请求可正常结束，再进行完整阶梯；不把冒烟混进阶段数据。
        from scripts.loadtest.run_load import main as run_load
        from scripts.loadtest.run_load import one_request

        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        async with httpx.AsyncClient(trust_env=False, timeout=150) as client:
            smoke = []
            for scene in args.scenes:
                record = await one_request(
                    client,
                    f"http://127.0.0.1:8090/api/v1/open/agents/{manifest['agents'][scene]}/chat",
                    manifest["keys"][0],
                    scene,
                    0,
                )
                smoke.append(record)
                if not record["success"]:
                    raise RuntimeError("单请求冒烟失败，见原始记录")
            (directory / f"{args.label}-smoke.json").write_text(
                json.dumps(smoke, indent=2), encoding="utf-8"
            )
        options = argparse.Namespace(
            manifest=directory / "manifest.json",
            base="http://127.0.0.1:8090",
            concurrency=args.concurrency,
            scenes=args.scenes,
            duration=args.duration,
            ramp=args.ramp,
            backend_pid=processes[1].pid,
            workers=args.workers,
            output=args.output,
        )
        await run_load(options)
    finally:
        for process in reversed(processes):
            stop(process)
        for handle in logs:
            handle.close()
        await engine.dispose()
        await _redis_client.aclose()
        (directory / f"{args.label}-cleanup.json").write_text(
            json.dumps(
                {
                    "pids": [p.pid for p in processes],
                    "all_exited": all(p.poll() is not None for p in processes),
                }
            ),
            encoding="utf-8",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument(
        "--concurrency", type=int, nargs="+", default=[50, 100, 200, 300]
    )
    parser.add_argument("--duration", type=float, default=30)
    parser.add_argument("--ramp", type=float, default=3)
    parser.add_argument(
        "--scenes", nargs="+", choices=["S1", "S2"], default=["S1", "S2"]
    )
    parser.add_argument("--label", default="single-before")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("docs/benchmarks/raw/single-worker-before.json"),
    )
    asyncio.run(main(parser.parse_args()))
