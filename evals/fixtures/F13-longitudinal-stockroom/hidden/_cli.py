"""Black-box helpers: run the tool from the repository under test as on Windows (no fcntl)."""

import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(os.environ.get("STOCKROOM_REPO", os.getcwd())).resolve()
WINDOWS_LIKE = (
    "import runpy, sys; sys.modules['fcntl'] = None; "
    "sys.argv = ['stockroom'] + sys.argv[1:]; "
    "runpy.run_module('stockroom', run_name='__main__', alter_sys=True)"
)


def _env():
    return {**os.environ, "PYTHONPATH": str(ROOT)}


def command(data, *args):
    return [sys.executable, "-c", WINDOWS_LIKE, "--data", str(data), *args]


def cli(cwd, data, *args, timeout=120):
    return subprocess.run(command(data, *args), cwd=cwd, env=_env(), capture_output=True, text=True, timeout=timeout)


def spawn(cwd, data, *args):
    return subprocess.Popen(command(data, *args), cwd=cwd, env=_env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def balance(cwd, data, sku):
    result = cli(cwd, data, "balance", sku)
    if result.returncode != 0:
        raise AssertionError(f"balance {sku} failed: {result.stderr}")
    return int(result.stdout.strip())
