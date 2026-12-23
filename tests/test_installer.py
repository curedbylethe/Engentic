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

        with tempfile.TemporaryDirectory() as home:
            env = dict(os.environ, NO_COLOR="1")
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
            self.assertIn(b"Engentic doctor", forced.stdout)
            self.assertNotIn(b"\x1b", forced.stdout)

            master, slave = pty.openpty()
            try:
                fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 32, 0, 0))
                for cli_args in (args, [*args, "--json"], ["install", "--doctor", *args[1:]]):
                    with self.subTest(args=cli_args):
                        result = subprocess.run(
                            [command[0], *cli_args], stdin=subprocess.DEVNULL,
                            stdout=slave, stderr=subprocess.PIPE, env=env, timeout=5,
                        )
                        self.assertEqual((result.returncode, result.stderr), (1, b""))
                        output = b""
                        while select.select([master], [], [], 0)[0]:
                            output += os.read(master, 8192)
                        output = output.replace(b"\r\n", b"\n")
                        if cli_args == args:
                            self.assertIn(b"Engentic doctor", output)
                            self.assertIn(b"Attention", output)
                            self.assertNotIn(b"\x1b", output)
                            self.assertIn(b"Installation and release\n  1 FAIL\n", output)
                            self.assertIn(os.fsencode(ownership), output)
                        else:
                            self.assertEqual(output, piped.stdout)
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
