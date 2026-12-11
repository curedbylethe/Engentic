"""Exercise the Go CLI with an offline provider in a disposable home."""

import hashlib
import http.server
import json
import pathlib
import platform
import sys
import tempfile
import textwrap
import threading
import unittest

from cli_test_support import REPO, run_cli


FAKE_TOKLESS = textwrap.dedent('''\
    import json, os, pathlib, sys
    args = sys.argv[1:]
    log = os.environ.get("FAKE_TOKLESS_LOG")
    if log:
        with open(log, "a") as f:
            f.write(json.dumps({"argv": args, "cwd": os.getcwd(), "home": os.environ.get("HOME")}) + "\\n")
    if args == ["--version"]:
        print(os.environ.get("FAKE_TOKLESS_VERSION", "1.0.19")); sys.exit(0)
    if args == ["--help"]:
        print("Flags:\\n  --agents <list>  x\\n  --tools <list>  x")
        if not os.environ.get("FAKE_TOKLESS_OLD"):
            print("  --add  x\\n  --no-project  x\\n  --no-self-update  x")
        sys.exit(0)
    print("provider stdout line")
    print("provider progress line", file=sys.stderr)
    home = pathlib.Path(os.environ["HOME"])
    agents = args[args.index("--agents") + 1].split(",")
    def server_commands(agent):
        host = "claude-code" if agent == "claude" else agent
        return {
            "codegraph": ["run-mcp", "--agent", agent, "codegraph", "serve", "--mcp"],
            "context-mode": ["run-mcp", "--context-mode", "--ctx-agent", host, "context-mode"],
            "projectmem": ["run-mcp", "--tool", "projectmem", "pjm-mcp"],
        }
    if "claude" in agents:
        (home / ".claude").mkdir(parents=True, exist_ok=True)
        servers = {name: {"type": "stdio", "command": "tokless", "args": argv}
                   for name, argv in server_commands("claude").items()}
        (home / ".claude.json").write_text(json.dumps({"mcpServers": servers}))
        (home / ".claude/settings.json").write_text(json.dumps({"hooks": {
            "PreToolUse": [{"matcher": "Bash", "hooks": [{"command": "tokless rtk-hook claude"}]}],
            "SessionStart": [{"hooks": [{"command": "tokless projectmem-hook claude"}]}]}}))
    if "codex" in agents:
        (home / ".codex").mkdir(parents=True, exist_ok=True)
        servers = server_commands("codex")
        if os.environ.get("FAKE_SKIP_CODEGRAPH"):
            del servers["codegraph"]
        (home / ".codex/config.toml").write_text("".join(
            f'[mcp_servers.{name.replace("-", "_")}]\\ncommand = "tokless"\\nargs = {json.dumps(argv)}\\n'
            for name, argv in servers.items()))
        (home / ".codex/hooks.json").write_text(json.dumps({"hooks": {
            "PreToolUse": [{"hooks": [{"command": "tokless rtk-hook codex"}]}],
            "SessionStart": [{"hooks": [{"command": "tokless projectmem-hook claude"}]}]}}))
    if "opencode2" in agents and os.environ.get("FAKE_OPENCODE_VERSION", "2.4.5").startswith("2."):
        d = home / ".config/opencode"
        (d / "plugins").mkdir(parents=True, exist_ok=True)
        commands = server_commands("opencode2")
        servers = {name: {"type": "local", "command": ["tokless", *commands[name]], "disabled": False}
                   for name in ("codegraph", "projectmem")}
        (d / "opencode.jsonc").write_text("// v2\\n" + json.dumps({
            "mcp": {"servers": servers}, "plugins": ["context-mode@2.2.7"]}))
        (d / "plugins/tokless-rtk-v2.ts").write_text("x")
        (d / "plugins/projectmem-context-v2.ts").write_text("x")
    collide = os.environ.get("FAKE_COLLIDE")
    if collide:
        pathlib.Path(collide).parent.mkdir(parents=True, exist_ok=True)
        pathlib.Path(collide).write_text("foreign")
    sys.exit(int(os.environ.get("FAKE_TOKLESS_EXIT", "0")))
''')


class TestToolchainCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name).resolve()
        self.home = root / "home"
        self.home.mkdir()
        self.bin = root / "bin"
        self.bin.mkdir()
        self.log = root / "provider.log"
        tokless = self.bin / "tokless"
        tokless.write_text(f"#!{sys.executable}\n" + FAKE_TOKLESS)
        tokless.chmod(0o755)
        opencode = self.bin / "opencode"
        opencode.write_text('#!/bin/sh\necho "${FAKE_OPENCODE_VERSION:-2.4.5}"\n')
        opencode.chmod(0o755)
        self.env = {"PATH": str(self.bin), "HOME": str(root), "FAKE_TOKLESS_LOG": str(self.log)}

    def cli(self, command, *args, input=None, **env):
        kwargs = {} if input is None else {"input": input}
        return run_cli(command, "--home", str(self.home), *args, cwd=REPO, env={**self.env, **env}, **kwargs)

    def report(self, command, *args, exit_code=0, **env):
        result = self.cli(command, *args, **env)
        self.assertEqual(result.returncode, exit_code, result.stderr + result.stdout)
        return json.loads(result.stdout)

    def apply(self, *args, **kwargs):
        return self.report("install", "--with-tools", "--apply", *args, **kwargs)

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def installs(self):
        return [c for c in self.calls() if c["argv"] not in (["--version"], ["--help"])]

    def ownership(self):
        return json.loads((self.home / ".agents/engentic-ownership.json").read_text())

    def test_plain_install_and_doctor_leave_provider_alone(self):
        self.report("install")
        self.report("install", "--apply")
        self.assertNotIn("toolchain", self.report("doctor"))
        self.assertEqual(self.calls(), [])

    def test_preview_only_probes(self):
        preview = self.report("install", "--with-tools")
        self.assertTrue(preview["toolchain"]["ready"])
        self.assertEqual(preview["toolchain"]["harnesses"]["opencode"], "opencode2")
        self.assertEqual(self.installs(), [])
        self.assertEqual(list(self.home.iterdir()), [])

    def test_opencode_v1_skipped_by_tokless_and_reported_after_core_install(self):
        env = {"FAKE_OPENCODE_VERSION": "1.14.2"}
        preview = self.report("install", "--with-tools", "--only", "opencode", **env)
        self.assertTrue(preview["toolchain"]["ready"])
        self.assertEqual(preview["toolchain"]["harnesses"], {"opencode": "opencode2"})
        self.assertEqual(self.installs(), [])
        self.assertEqual(list(self.home.iterdir()), [])
        result = self.apply("--only", "opencode", exit_code=1, **env)
        self.assertEqual(result["toolchain"]["provider_exit"], 0)
        self.assertEqual(len(self.installs()), 1)
        self.assertTrue((self.home / ".config/opencode/AGENTS.md").exists())
        self.assertFalse((self.home / ".config/opencode/plugins/tokless-rtk-v2.ts").exists())
        self.assertTrue(any(check["severity"] == "FAIL" and check["harness"] == "opencode"
                            for check in result["toolchain"]["verification"]["checks"]))

    def test_missing_tokless_with_opencode_v1_offers_bootstrap(self):
        fakebin = self.home / "fakebin"
        fakebin.mkdir()
        opencode = fakebin / "opencode"
        opencode.write_text('#!/bin/sh\necho "${FAKE_OPENCODE_VERSION:-2.4.5}"\n')
        opencode.chmod(0o755)
        result = self.cli(
            "install", "--with-tools", "--apply", "--only", "opencode",
            PATH=str(fakebin), FAKE_OPENCODE_VERSION="1.14.2", input="n\n",
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("Tokless not installed", result.stderr)
        self.assertIn("Install the latest Tokless", result.stderr)
        self.assertFalse((self.home / ".local").exists())

    def test_missing_tokless_with_redirect_blocker_never_prompts(self):
        result = self.cli(
            "install", "--with-tools", "--apply", "--only", "codex",
            PATH="", CODEX_HOME=str(self.home.parent), input="y\n",
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("CODEX_HOME", result.stderr)
        self.assertNotIn("Install the latest Tokless", result.stderr)
        self.assertFalse((self.home / ".local").exists())

    def test_missing_provider_unsafe_flags_and_redirect_refuse_before_apply(self):
        for env, reason in (({"PATH": ""}, "tokless"), ({"FAKE_TOKLESS_OLD": "1"}, "--no-project"),
                            ({"CODEX_HOME": str(self.home.parent)}, "CODEX_HOME")):
            with self.subTest(env=env):
                preview = self.report("install", "--with-tools", "--only", "codex", exit_code=1, **env)
                self.assertFalse(preview["toolchain"]["ready"])
                self.assertIn(reason, " ".join(preview["toolchain"]["blockers"]))
                result = self.cli("install", "--with-tools", "--apply", "--only", "codex", input="", **env)
                self.assertEqual(result.returncode, 1)
                self.assertIn(reason, result.stderr)
                self.assertEqual(self.installs(), [])
                self.assertEqual(list(self.home.iterdir()), [])

    def test_bootstrap_declined_or_eof_installs_nothing(self):
        for answer in ("n\n", "", "maybe\n"):
            with self.subTest(answer=answer):
                result = self.cli("install", "--with-tools", "--apply", "--only", "codex",
                                  PATH="", input=answer)
                self.assertEqual(result.returncode, 1)
                self.assertIn("Install the latest Tokless", result.stderr)
                self.assertIn("Tokless not installed", result.stderr)
                self.assertEqual(list(self.home.iterdir()), [])

    def test_below_required_version_preview_never_prompts_or_downloads(self):
        preview = self.report("install", "--with-tools", "--only", "codex", exit_code=1,
                              FAKE_TOKLESS_VERSION="1.0.18")
        self.assertFalse(preview["toolchain"]["ready"])
        self.assertIn("required version 1.0.19", " ".join(preview["toolchain"]["blockers"]))
        self.assertEqual(self.installs(), [])
        self.assertEqual(list(self.home.iterdir()), [])
        self.assertFalse((self.home / ".local").exists())

    @unittest.skipIf(sys.platform.startswith("win"), "fake provider is a POSIX script")
    def test_bootstrap_approved_installs_verified_latest_and_applies(self):
        fake = (f"#!{sys.executable}\n" + FAKE_TOKLESS).encode()
        system = platform.system().lower()
        arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
        asset = f"tokless-{system}-{arch}" if system != "windows" else "tokless-windows-x64.exe"
        sums = f"{hashlib.sha256(fake).hexdigest()}  {asset}\n".encode()

        class Release(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path.endswith("/SHA256SUMS"):
                    body = sums
                elif self.path.endswith("/" + asset):
                    body = fake
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Release)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            result = self.cli(
                "install", "--with-tools", "--apply", "--only", "codex",
                PATH="", ENGENTIC_TOKLESS_RELEASE_BASE=f"http://127.0.0.1:{server.server_address[1]}",
                input="y\n",
            )
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("Install the latest Tokless", result.stderr)
        installed = self.home / ".local/bin/tokless"
        self.assertTrue(installed.is_file())
        record = json.loads((self.home / ".local/share/tokless/install.json").read_text())
        self.assertEqual(record["method"], "engentic")
        self.assertEqual(self.ownership()["integrations"]["tokless"]["desired_tools"],
                         ["rtk", "projectmem", "context-mode", "codegraph"])
        self.assertTrue((self.home / ".codex/config.toml").is_file())

    def test_bootstrap_approved_overrides_outdated_path_tokless(self):
        fake = (f"#!{sys.executable}\n" + FAKE_TOKLESS).encode()
        system = platform.system().lower()
        arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
        asset = f"tokless-{system}-{arch}" if system != "windows" else "tokless-windows-x64.exe"
        sums = f"{hashlib.sha256(fake).hexdigest()}  {asset}\n".encode()

        class Release(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path.endswith("/SHA256SUMS"):
                    body = sums
                elif self.path.endswith("/" + asset):
                    body = fake
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Release)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        outdated_dir = self.home / "outdated-bin"
        outdated_dir.mkdir()
        outdated = outdated_dir / "tokless"
        outdated.write_bytes(fake.replace(b'"1.0.19"', b'"1.0.18"'))
        outdated.chmod(0o755)
        try:
            result = self.cli(
                "install", "--with-tools", "--apply", "--only", "codex",
                PATH=str(outdated_dir),
                ENGENTIC_TOKLESS_RELEASE_BASE=f"http://127.0.0.1:{server.server_address[1]}",
                input="y\n",
            )
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("below the required version 1.0.19", result.stderr)
        self.assertTrue((self.home / ".local/bin/tokless").is_file())
        self.assertEqual(self.ownership()["integrations"]["tokless"]["desired_tools"],
                         ["rtk", "projectmem", "context-mode", "codegraph"])

    def test_invalid_harness_and_existing_collision_refuse_before_install(self):
        result = self.cli("install", "--with-tools", "--only", "cursor")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cursor", result.stderr)
        self.assertEqual(self.calls(), [])
        skill = self.home / ".agents/skills/quick-task"
        skill.mkdir(parents=True)
        self.assertEqual(self.cli("install", "--with-tools", "--apply", "--only", "codex").returncode, 1)
        self.assertEqual(self.installs(), [])
        self.assertFalse((self.home / ".agents/engentic-ownership.json").exists())

    def test_default_symlink_redirects_refuse_before_apply(self):
        outside = self.home.parent / "outside"
        outside.mkdir()
        for name in (".codex", ".codex/config.toml", ".config"):
            with self.subTest(path=name):
                redirect = self.home / name
                target = outside / ("config.toml" if name.endswith(".toml") else "")
                redirect.parent.mkdir(parents=True, exist_ok=True)
                redirect.symlink_to(target)
                try:
                    result = self.cli("install", "--with-tools", "--apply", "--only", "codex")
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("outside --home", result.stderr)
                    self.assertEqual(self.installs(), [])
                    self.assertEqual(list(outside.iterdir()), [])
                finally:
                    redirect.unlink()

    def test_provider_failure_routes_output_and_retry_completes(self):
        result = self.cli("install", "--with-tools", "--apply", "--only", "codex", FAKE_TOKLESS_EXIT="3")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("provider progress line", result.stderr)
        self.assertIn("provider stdout line", result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual((report["status"], report["toolchain"]["provider_exit"]), ("incomplete", 3))
        self.assertFalse((self.home / ".codex/AGENTS.md").exists())
        record = self.ownership()["integrations"]["tokless"]
        self.assertEqual((record["provider_phase"], record["engentic_phase"]), ("failed", "not-started"))
        self.assertFalse(self.ownership()["managed_files"])
        self.assertEqual(self.apply("--only", "codex")["status"], "ok")
        self.assertEqual(self.report("doctor", "--only", "codex")["status"], "ok")

    def test_core_failure_keeps_provider_evidence_and_retry_completes(self):
        collision = self.home / ".agents/skills/quick-task/SKILL.md"
        result = self.cli("install", "--with-tools", "--apply", "--only", "codex", FAKE_COLLIDE=str(collision))
        self.assertEqual(result.returncode, 1)
        self.assertTrue((self.home / ".codex/config.toml").exists())
        self.assertEqual(collision.read_text(), "foreign")
        record = self.ownership()["integrations"]["tokless"]
        self.assertEqual((record["provider_phase"], record["engentic_phase"]), ("applied", "failed"))
        doctor = self.report("doctor", "--only", "codex", exit_code=1)
        self.assertIn("toolchain-phase", {c.get("check") for c in doctor["toolchain"]["checks"]})
        collision.unlink()
        collision.parent.rmdir()
        self.assertEqual(self.apply("--only", "codex")["status"], "ok")

    def test_filtered_install_and_uninstall_preserve_other_harnesses_and_provider_files(self):
        self.apply("--only", "codex", "--only", "codex")
        call, = self.installs()
        self.assertEqual(call["argv"], ["--tools", "rtk,projectmem,context-mode,codegraph", "--agents", "codex",
                                        "--add", "--no-project", "--no-self-update"])
        self.assertEqual((call["cwd"], call["home"]), (str(self.home), str(self.home)))
        self.apply("--only", "claude-code")
        self.assertEqual(self.ownership()["integrations"]["tokless"]["harnesses"], {"codex": "codex", "claude-code": "claude"})
        self.report("uninstall", "--only", "codex")
        self.assertEqual(self.ownership()["integrations"]["tokless"]["harnesses"], {"claude-code": "claude"})
        self.assertTrue((self.home / ".codex/config.toml").exists())
        self.report("uninstall")
        self.assertNotIn("tokless", self.ownership().get("integrations", {}))
        self.assertTrue((self.home / ".claude.json").exists())
        self.assertEqual(len(self.installs()), 2)

    def test_full_install_verifies_twelve_pairs_and_doctor_is_read_only(self):
        verification = self.apply()["toolchain"]["verification"]
        self.assertEqual(len(verification["checks"]), 12)
        self.assertTrue(all(c["severity"] == "PASS" for c in verification["checks"]))
        self.assertFalse(verification["runtime_probed"])
        self.assertIn("engentic:managed-rules:start", (self.home / ".config/opencode/AGENTS.md").read_text())

        def snapshot():
            return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.home.rglob("*")
                    if not p.is_symlink() and p.is_file()}

        before = snapshot()
        self.assertEqual(self.report("doctor")["status"], "ok")
        self.assertEqual(before, snapshot())
        self.assertEqual(len(self.installs()), 1)

    def test_doctor_distinguishes_missing_and_unreadable_wiring(self):
        report = self.apply("--only", "codex", exit_code=1, FAKE_SKIP_CODEGRAPH="1")
        self.assertEqual(report["status"], "fail")
        checks = report["toolchain"]["verification"]["checks"]
        self.assertEqual([(c["harness"], c["tool"]) for c in checks if c["severity"] != "PASS"],
                         [("codex", "codegraph")])
        (self.home / ".codex/config.toml").write_text("[mcp_servers.codegraph\n")
        report = self.report("doctor", "--only", "codex", exit_code=1)
        self.assertEqual(report["status"], "incomplete")
        severity = {c["tool"]: c["severity"] for c in report["toolchain"]["checks"]}
        self.assertEqual(severity["codegraph"], "UNVERIFIED")
        self.assertEqual(severity["rtk"], "PASS")
