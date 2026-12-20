import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def run_python(*args, cwd=None, stdin=None):
    env = {"PYTHONPATH": str(ROOT), "PYTHONNOUSERSITE": "1"}
    if os.name == "nt":
        env["SystemRoot"] = os.environ["SystemRoot"]
    return subprocess.run(
        [sys.executable, "-B", *args],
        cwd=cwd or ROOT,
        env=env, input=stdin, capture_output=True, encoding="utf-8", timeout=15,
    )


def run_cli(*args, cwd=None):
    return run_python("-m", "pa", *args, cwd=cwd)
