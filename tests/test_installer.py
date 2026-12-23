import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

from cli_test_support import resolve_binary, run_installer as _run_installer


class TestInstaller(unittest.TestCase):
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
                        _, _, path_block = output.partition(b"\n    Path")
                        first, *continuations = path_block.split(b"\n    Command", 1)[0].splitlines()
                        indent = len(b"    Path") + len(first) - len(first.lstrip(b" "))
                        path = first.lstrip(b" ") + b"".join(line[indent:] for line in continuations)
                        self.assertEqual(path, os.fsencode(ownership))
                        for line in output.decode().splitlines():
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
