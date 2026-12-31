"""Check scheduling, local cache invalidation and gate failure propagation."""

import contextlib
import io
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def test_ids(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from test_ids(test)
        else:
            yield test.id()


class TestRunTests(unittest.TestCase):
    def setUp(self):
        self.runner = runpy.run_path(str(ROOT / "scripts/run-tests.py"))
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def test_queue_matches_discovery(self):
        serial = unittest.TestLoader().discover(str(ROOT / "tests"))
        jobs = list(self.runner["modules"]())
        self.assertTrue(self.runner["CACHEABLE"] <= {name for name, _ in jobs})
        self.assertCountEqual(
            [case for _, suite in jobs for case in test_ids(suite)], test_ids(serial)
        )

    def test_local_cache_only_reuses_success_without_skips(self):
        run = self.runner["run"]
        cache = self.root / "marker"
        inputs = self.root / "evals/baselines"
        inputs.mkdir(parents=True)
        record = inputs / "record.json"
        record.write_text("before")
        calls = []

        def execute(job):
            calls.append(job[0])
            return job[0], ok, 1, skips, ""

        with patch.dict(run.__globals__, TESTS=self.root / "tests", CACHEABLE={"pure"},
                        modules=lambda: [("pure", None), ("cli", None)], run_module=execute), \
                contextlib.redirect_stderr(io.StringIO()):
            for ok, skips in [(False, 0), (True, 1)]:
                self.assertEqual(run(1, cache), ok)
                self.assertFalse(cache.exists())
            ok, skips = True, 0
            self.assertTrue(run(1, cache))
            calls.clear()
            self.assertTrue(run(1, cache))
            self.assertEqual(calls, ["cli"])
            calls.clear()
            self.assertTrue(run(1))
            self.assertEqual(calls, ["pure", "cli"])
            record.write_text("after")
            calls.clear()
            self.assertTrue(run(1, cache))
            self.assertEqual(calls, ["pure", "cli"])

    def test_gate_waits_for_each_group_and_propagates_failures(self):
        for command in ("go", "python3", "sqlite3", "install.sh"):
            path = self.root / command
            path.write_text("""#!/bin/sh
case "$0" in
    */install.sh) if [ -n "${XDG_CONFIG_HOME:-}${CODEX_HOME:-}" ]; then
        echo "harness config env leaked" >&2
        exit 1
    fi ;;
esac
echo "$*" >> calls
if [ "$1" = build ]; then
    cp "$0" "$3"
fi
[ "$1" != "$FAIL" ]
""")
            path.chmod(0o755)
        scripts = self.root / "scripts"
        scripts.mkdir()
        (scripts / "verify-release-binary.sh").write_text("exit 0")
        (self.root / "VERSION").write_text("1")
        for fail in ("", "vet", "test", "scripts/run-tests.py", "validate", "--apply"):
            with self.subTest(fail=fail):
                (self.root / "calls").write_text("")
                result = subprocess.run(
                    ["sh", ROOT / "scripts/verify.sh", "--ci"], cwd=self.root,
                    env=dict(
                        os.environ,
                        PATH=f"{self.root}:{os.environ['PATH']}",
                        FAIL=fail,
                        XDG_CONFIG_HOME=str(self.root / "host-config"),
                        CODEX_HOME=str(self.root / "host-codex"),
                    ),
                )
                self.assertEqual(result.returncode == 0, not fail)
                calls = (self.root / "calls").read_text().splitlines()
                self.assertIn("vet ./...", calls)
                self.assertIn("scripts/run-tests.py", calls)
                self.assertIn("validate check-skills skills/", calls)
                if fail != "vet":
                    self.assertIn("test -race -count=1 ./...", calls)
