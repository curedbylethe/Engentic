import json
import os
import pathlib
import shlex
import subprocess
import sys
import tempfile
import unittest

from cli_test_support import REPO, resolve_binary, run_cli, run_installer as _run_installer


class TestInstaller(unittest.TestCase):
    def test_legacy_hook_doctor_migration(self):
        with tempfile.TemporaryDirectory() as home:
            root = pathlib.Path(home)
            env = dict(os.environ, HOME=home, USERPROFILE=home,
                       CLAUDE_CONFIG_DIR="claude custom", CODEX_HOME="codex custom",
                       OPENCODE_CONFIG_DIR_V2="opencode custom", XDG_CONFIG_HOME="xdg custom")
            targets = {
                "claude-code": ("claude custom/settings.json", "claude-posix.json"),
                "codex": ("codex custom/hooks.json", "codex.json"),
                "opencode": ("opencode custom/plugins/engentic-one-way-door-guard.ts", "opencode-v0.7.2.ts"),
            }
            scope = ["--home", home]

            help_output = run_cli("install", "--help", env=env, check=True).stdout
            self.assertRegex(help_output, r"--with-hooks\s+Deprecated")
            installed = run_cli("install", *scope, "--apply", "--with-hooks", env=env, check=True)
            self.assertEqual(json.loads(installed.stdout)["opt_in_hooks"], [])
            self.assertIn("has been retired", installed.stderr)

            before = {}
            for harness, (target, snippet) in targets.items():
                path = root / target
                self.assertFalse(path.exists(), path)
                path.parent.mkdir(parents=True, exist_ok=True)
                data = (REPO / "tests" / "testdata" / "legacy-hooks" / snippet).read_bytes()
                path.write_bytes(data)
                before[harness] = (path, data)
            guide = (
                "https://github.com/curedbylethe/Engentic/blob/main/"
                "docs/SECURITY-MODEL.md#migrating-from-the-legacy-safety-hook"
            )
            cleanup = "engentic hook remove --apply"
            doctor = run_cli("doctor", *scope, "--json", env=env, check=True)
            report = json.loads(doctor.stdout)
            self.assertEqual(report["status"], "ok")
            warnings = {item["harness"]: item for item in report["checks"]
                        if item["check"] == "legacy-safety-hook"}
            self.assertEqual(set(warnings), set(before))
            for harness, (path, data) in before.items():
                warning = warnings[harness]
                self.assertEqual(warning["severity"], "WARN")
                self.assertEqual(warning["location"], str(path))
                self.assertEqual(warning["command"], cleanup)
                self.assertEqual(warning["guide"], guide)
                self.assertIn("native harness permissions", warning["action"])
                self.assertEqual(path.read_bytes(), data)

            rendered = run_cli("doctor", *scope, "--text", env=env, check=True).stdout
            for path, _ in before.values():
                self.assertIn(f"{path}\n", rendered)
            self.assertIn(f"{cleanup}\n", rendered)
            self.assertIn(f"{guide}\n", rendered)

            with tempfile.TemporaryDirectory() as other_home:
                # The command must point to the inspected home, not the home of the process.
                other_env = dict(env, HOME=other_home, USERPROFILE=other_home)
                scoped_args = [*scope, "--only", "claude-code"]
                doctor = run_cli("doctor", *scoped_args, "--json", env=other_env, check=True)
                scoped_warning = next(item for item in json.loads(doctor.stdout)["checks"]
                                      if item["check"] == "legacy-safety-hook")
                self.assertEqual(shlex.split(scoped_warning["command"]),
                                 cleanup.split() + ["--home", home, "--only", "claude-code"])

                # A path refusal in Codex must not block verified Claude cleanup.
                refused = pathlib.Path(other_home) / "hooks.json"
                refused.write_text("{}", encoding="utf-8")
                refused_env = dict(env, CODEX_HOME=other_home)
                doctor = run_cli("doctor", *scope, "--json", env=refused_env, check=True)
                scoped_warning = next(item for item in json.loads(doctor.stdout)["checks"]
                                      if item["check"] == "legacy-safety-hook" and item["harness"] == "claude-code")
                self.assertEqual(scoped_warning["command"], cleanup + " --only claude-code")
                run_cli(*shlex.split(scoped_warning["command"])[1:], env=refused_env, check=True)
                self.assertEqual(refused.read_text(encoding="utf-8"), "{}")
                for harness in ("codex", "opencode"):
                    path, data = before[harness]
                    self.assertEqual(path.read_bytes(), data)

            run_cli("hook", "remove", "--apply", *scope, env=env, check=True)
            doctor = run_cli("doctor", *scope, "--json", env=env, check=True)
            self.assertFalse(any(item["check"].startswith("legacy-safety-hook")
                                 for item in json.loads(doctor.stdout)["checks"]))
            self.assertFalse(before["opencode"][0].exists())

    @unittest.skipUnless(sys.platform in {"darwin", "linux"}, "requires a Unix PTY")
    def test_doctor_selects_format_from_stdout(self):
        import fcntl
        import pty
        import select
        import struct
        import termios
        import time
        import unicodedata

        with tempfile.TemporaryDirectory() as home:
            env = dict(os.environ, TERM="xterm-256color", LC_ALL="en_US.UTF-8", NO_COLOR="1")
            ownership = str(pathlib.Path(home) / ("界" * 24 + "  ownership.json"))
            args = ["doctor", "--home", home, "--only", "codex", "--ownership-file", ownership]
            command = [resolve_binary(), *args]
            piped = subprocess.run(command, capture_output=True, env=env, timeout=5)
            self.assertEqual(piped.returncode, 1)
            self.assertEqual(piped.stderr, b"")
            self.assertEqual(json.loads(piped.stdout)["status"], "fail")
            with tempfile.TemporaryFile() as redirected:
                result = subprocess.run(command, stdout=redirected, stderr=subprocess.PIPE, env=env, timeout=5)
                self.assertEqual((result.returncode, result.stderr), (1, b""))
                redirected.seek(0)
                self.assertEqual(redirected.read(), piped.stdout)
            forced = subprocess.run([*command, "--text"], capture_output=True, env=env, timeout=5)
            self.assertEqual((forced.returncode, forced.stderr), (1, b""))
            self.assertIn(b"ENGENTIC / DOCTOR", forced.stdout)
            self.assertIn(b"x Installation requires attention", forced.stdout)
            self.assertNotIn(b"\x1b", forced.stdout)
            self.assertIn(os.fsencode(ownership) + b"\n", forced.stdout)

            master, slave = pty.openpty()
            try:
                def capture(cli_args, width, tty_env):
                    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, width, 0, 0))
                    chunks = []
                    with subprocess.Popen(
                        [command[0], *cli_args], stdin=subprocess.DEVNULL,
                        stdout=slave, stderr=subprocess.PIPE, env=tty_env,
                    ) as process:
                        deadline = time.monotonic() + 5
                        try:
                            while process.poll() is None or select.select([master], [], [], 0)[0]:
                                self.assertLess(time.monotonic(), deadline)
                                if select.select([master], [], [], 0.1)[0]:
                                    chunks.append(os.read(master, 8192))
                            _, stderr = process.communicate(timeout=1)
                            self.assertEqual((process.returncode, stderr), (1, b""))
                        finally:
                            if process.poll() is None:
                                process.kill()
                    return b"".join(chunks).replace(b"\r\n", b"\n")

                for cli_args in ([*args, "--json"], ["install", "--doctor", *args[1:]]):
                    self.assertEqual(capture(cli_args, 60, dict(env, NO_COLOR="")), piped.stdout)
                for width in (60, 80, 100, 120):
                    with self.subTest(width=width):
                        output = capture(args, width, env)
                        self.assertIn("✕ Installation requires attention".encode(), output)
                        self.assertIn(b"FAILURES", output)
                        self.assertNotIn(b"\x1b", output)
                        path_line = b"    " + os.fsencode(ownership)
                        self.assertIn(os.fsencode(ownership) + b"\n", output)
                        for line in output.decode().splitlines():
                            if os.fsencode(line) == path_line:
                                continue
                            cells = sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in line)
                            self.assertLessEqual(cells, width, line)
                        styled = capture(args, width, dict(env, NO_COLOR=""))
                        self.assertIn("\x1b[1;31m✕".encode(), styled)
                dumb = capture(args, 40, dict(env, TERM="dumb", NO_COLOR=""))
                self.assertIn(b"x Installation requires attention", dumb)
                self.assertNotIn(b"\x1b", dumb)
                self.assertNotIn("✕".encode(), dumb)
                self.assertIn(b"Installation & release\n    1 failed\n", dumb)
            finally:
                os.close(master)
                os.close(slave)

    @unittest.skipUnless(sys.platform in {"darwin", "linux"}, "requires Unix inline setup")
    def test_setup_restores_terminal_on_sigterm(self):
        import fcntl
        import pty
        import select
        import signal
        import struct
        import termios

        with tempfile.TemporaryDirectory() as home:
            bin_dir = pathlib.Path(home) / "bin"
            bin_dir.mkdir()
            (bin_dir / "codex").touch(mode=0o700)
            master, slave = pty.openpty()
            try:
                fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
                saved = termios.tcgetattr(slave)
                env = dict(os.environ, HOME=home, PATH=str(bin_dir), TERM="xterm")
                with subprocess.Popen(
                    [resolve_binary()], stdin=slave, stdout=slave, stderr=slave, env=env
                ) as setup:
                    try:
                        output = b""
                        while b"[x] codex" not in output:
                            self.assertTrue(select.select([master], [], [], 5)[0], output)
                            output += os.read(master, 8192)
                        self.assertFalse(termios.tcgetattr(slave)[3] & termios.ICANON)
                        setup.terminate()
                        self.assertEqual(setup.wait(timeout=5), 128 + signal.SIGTERM)
                        restored = termios.tcgetattr(slave)
                        # The kernel can set PENDIN when canonical input resumes.
                        pending = getattr(termios, "PENDIN", 0)
                        restored[3] &= ~pending
                        saved[3] &= ~pending
                        self.assertEqual(restored, saved)
                    finally:
                        if setup.poll() is None:
                            setup.kill()
            finally:
                os.close(master)
                os.close(slave)

    def test_shell_entrypoint_dry_run_and_only_cli(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = pathlib.Path(td)
            p = _run_installer("--dry-run", "--only", "codex", "--home", str(home), use_wrapper=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            data = json.loads(p.stdout)
            self.assertEqual(data["mode"], "dry-run")
            self.assertEqual(data["harnesses"], ["codex"])
            self.assertFalse((home / ".codex").exists())
