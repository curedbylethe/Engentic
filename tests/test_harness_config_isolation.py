"""Regression tests for harness config env isolation in smoke scripts and helpers."""

import os
import pathlib
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from cli_test_support import REPO, run_cli


class TestHarnessConfigIsolation(unittest.TestCase):
    def test_release_smoke_isolates_harness_config_homes(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            fake = root / "fake-engentic"
            fake.write_text("""#!/bin/sh
if [ "$1" = "--version" ]; then
    echo 1
    exit 0
fi
for var in HOME XDG_CONFIG_HOME CODEX_HOME; do
    eval "value=\\$$var"
    case "$value" in
        "$FORBIDDEN"*) echo "$var leaked: $value" >&2; exit 1 ;;
    esac
done
""", encoding="utf-8")
            fake.chmod(0o755)
            env = dict(
                os.environ,
                HOME=str(root / "host-home"),
                XDG_CONFIG_HOME=str(root / "host-config"),
                CODEX_HOME=str(root / "host-codex"),
                FORBIDDEN=str(root / "host-"),
            )
            result = subprocess.run(
                ["sh", str(REPO / "scripts/verify-release-binary.sh"), str(fake), "1"],
                capture_output=True, text=True, env=env,
            )
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_run_cli_ignores_ambient_harness_config_homes(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            home = root / "home"
            host_config = root / "host-config"
            host_codex = root / "host-codex"
            with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(host_config), "CODEX_HOME": str(host_codex)}):
                result = run_cli("install", "--apply", "--home", str(home), "--only", "opencode")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((home / ".config/opencode/AGENTS.md").is_file())
            self.assertFalse(host_config.exists())
