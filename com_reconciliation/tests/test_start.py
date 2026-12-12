import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def start(**env):
    clean = {k: v for k, v in os.environ.items() if k not in ("APP_PASSWORD", "LOCAL_DEV")}
    return subprocess.run([sys.executable, "-c", "import run"], cwd=ROOT, env={**clean, **env},
                          capture_output=True, text=True)


def test_refuses_to_start_without_a_password():
    out = start()
    assert out.returncode != 0 and "APP_PASSWORD" in out.stderr


def test_run_py_loads_the_web_app():
    assert start(APP_PASSWORD="test-password-1").returncode == 0
