"""用真实 pytest 子进程验证临时目录隔离与失败退出码。"""

import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize("passes", [True, False])
def test_temp_directory_isolated_and_cleanup_preserves_test_exit_code(tmp_path, passes):
    root = Path(__file__).resolve().parents[1]
    sandbox = tmp_path / "isolated-pytest"
    sandbox.mkdir()
    stale = sandbox / ".cache" / "pytest-temp"
    stale.mkdir(parents=True)
    sentinel = stale / "previous-run.txt"
    sentinel.write_text("保留其他运行的文件", encoding="utf-8")
    (sandbox / "conftest.py").write_text(
        "from test.conftest import pytest_configure\n", encoding="utf-8"
    )
    (sandbox / "test_sample.py").write_text(
        "def test_sample(tmp_path):\n"
        "    (tmp_path / 'sample.txt').write_text('synthetic')\n"
        f"    assert {passes!r}\n",
        encoding="utf-8",
    )
    process = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--rootdir", str(sandbox),
         "--confcutdir", str(sandbox), "-o", "addopts=", "-o", "cache_dir=.cache/cache"],
        cwd=sandbox,
        env={**os.environ, "SETTINGS_ENV_FILE": "none",
             "PYTHONPATH": str(root), "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
        capture_output=True,
        text=True,
        timeout=45,
    )
    assert process.returncode == (0 if passes else 1), process.stdout + process.stderr
    assert sentinel.read_text(encoding="utf-8") == "保留其他运行的文件"
    assert not list((sandbox / ".cache" / "pytest-runs").iterdir())
