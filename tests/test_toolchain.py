"""Fake-provider tests for `install --with-tools` and toolchain doctor checks.

The fake tokless only records argv/cwd/HOME and writes representative wiring. It proves agent-kit's
delegation, ordering and reporting; it does not prove anything about real Tokless behavior.
"""

import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import textwrap
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


inst = _load("agent_kit_install_tc", "scripts/install.py")
tc = inst.tc

FAKE_TOKLESS = textwrap.dedent('''\
    #!{python}
    import json, os, pathlib, sys
    args = sys.argv[1:]
    log = os.environ.get("FAKE_TOKLESS_LOG")
    if log:
        with open(log, "a") as f:
            f.write(json.dumps({{"argv": args, "cwd": os.getcwd(), "home": os.environ.get("HOME")}}) + "\\n")
    if args == ["--version"]:
        print(os.environ.get("FAKE_TOKLESS_VERSION", "1.0.19")); sys.exit(0)
    if args == ["--help"]:
        print("Flags:\\n  --agents <list>  x\\n  --tools <list>  x")
        if not os.environ.get("FAKE_TOKLESS_OLD"):
            print("  --add  x\\n  --no-project  x\\n  --no-self-update  x")
        sys.exit(0)
    print("provider progress line", file=sys.stderr)
    home = pathlib.Path(os.environ["HOME"])
    agents = args[args.index("--agents") + 1].split(",")
    if "claude" in agents:
        (home / ".claude").mkdir(parents=True, exist_ok=True)
        (home / ".claude.json").write_text(json.dumps({{"mcpServers": {{"codegraph": {{}}, "context-mode": {{}}, "projectmem": {{}}}}}}))
        (home / ".claude/settings.json").write_text(json.dumps({{"hooks": {{
            "PreToolUse": [{{"matcher": "Bash", "hooks": [{{"command": "tokless rtk-hook claude"}}]}}],
            "SessionStart": [{{"hooks": [{{"command": "tokless projectmem-hook claude"}}]}}]}}}}))
    if "codex" in agents:
        (home / ".codex").mkdir(parents=True, exist_ok=True)
        servers = ["context_mode", "projectmem"] + ([] if os.environ.get("FAKE_SKIP_CODEGRAPH") else ["codegraph"])
        (home / ".codex/config.toml").write_text("".join(f"[mcp_servers.{{s}}]\\ncommand = \\"x\\"\\n" for s in servers))
        (home / ".codex/hooks.json").write_text(json.dumps({{"hooks": {{
            "PreToolUse": [{{"hooks": [{{"command": "tokless rtk-hook codex"}}]}}],
            "SessionStart": [{{"hooks": [{{"command": "tokless projectmem-hook claude"}}]}}]}}}}))
    if "opencode2" in agents:
        d = home / ".config/opencode"
        (d / "plugins").mkdir(parents=True, exist_ok=True)
        (d / "opencode.jsonc").write_text('{{\\n  // v2\\n  "mcp": {{"servers": {{"codegraph": {{}}, "projectmem": {{}}}}}},\\n  "plugins": ["context-mode@2.2.7"]\\n}}\\n')
        (d / "plugins/tokless-rtk-v2.ts").write_text("x")
        (d / "plugins/projectmem-context-v2.ts").write_text("x")
    collide = os.environ.get("FAKE_COLLIDE")
    if collide:
        pathlib.Path(collide).parent.mkdir(parents=True, exist_ok=True)
        pathlib.Path(collide).write_text("foreign")
    sys.exit(int(os.environ.get("FAKE_TOKLESS_EXIT", "0")))
''')


class ToolchainTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = pathlib.Path(self.tmp.name)
        self.home = root / "home"
        self.home.mkdir()
        self.bin = root / "bin"
        self.bin.mkdir()
        self.log = root / "provider.log"
        self.backups = root / "backups"
        tok = self.bin / "tokless"
        tok.write_text(FAKE_TOKLESS.format(python=sys.executable))
        tok.chmod(0o755)
        oc = self.bin / "opencode"
        oc.write_text("#!/bin/sh\necho \"${FAKE_OPENCODE_VERSION:-2.4.5}\"\n")
        oc.chmod(0o755)
        self.env = {"PATH": f"{self.bin}{os.pathsep}/usr/bin{os.pathsep}/bin", "FAKE_TOKLESS_LOG": str(self.log)}

    def tearDown(self):
        self.tmp.cleanup()

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def installs(self):
        return [c for c in self.calls() if c["argv"] not in (["--version"], ["--help"])]

    def apply(self, only=None, **env):
        return inst.apply_with_tools(self.home, self.backups, only=only, env={**self.env, **env})

    def ownership(self):
        return json.loads((self.home / ".agents/agent-kit-ownership.json").read_text())

    def cli(self, *args, **env):
        return subprocess.run(
            [sys.executable, str(REPO / "scripts/install.py"), "--home", str(self.home), *args],
            capture_output=True, text=True, check=False,
            # CI runners set XDG_CONFIG_HOME outside the test home, which preflight rightly refuses.
            env={**{k: v for k, v in os.environ.items() if k not in tc.REDIRECT_ENV}, **self.env, **env},
        )


class TestDelegation(ToolchainTestCase):
    def test_plain_install_never_invokes_provider(self):
        self.assertEqual(self.cli().returncode, 0)
        self.assertEqual(self.cli("--apply").returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_preview_only_probes_and_writes_nothing(self):
        res = self.cli("--with-tools")
        self.assertEqual(res.returncode, 0, res.stderr)
        out = json.loads(res.stdout)
        self.assertTrue(out["toolchain"]["ready"])
        self.assertEqual(self.installs(), [])
        self.assertEqual(list(self.home.iterdir()), [])

    def test_exact_argv_cwd_and_home(self):
        res = self.apply(only=["codex", "codex"])
        self.assertEqual(res["status"], "ok", res)
        (call,) = self.installs()
        self.assertEqual(call["argv"], ["--tools", "rtk,projectmem,context-mode,codegraph", "--agents", "codex",
                                        "--add", "--no-project", "--no-self-update"])
        self.assertEqual(call["cwd"], str(self.home.resolve()))
        self.assertEqual(call["home"], str(self.home))

    def test_opencode_maps_by_major_version_not_directory(self):
        self.assertEqual(tc.preflight(self.home, ["opencode"], env=self.env)["harnesses"], {"opencode": "opencode2"})
        v1 = tc.preflight(self.home, ["opencode"], env={**self.env, "FAKE_OPENCODE_VERSION": "1.14.2"})
        self.assertEqual(v1["harnesses"], {"opencode": "opencode"})

    def test_invalid_harness_rejected(self):
        res = self.cli("--with-tools", "--only", "cursor")
        self.assertEqual(res.returncode, 1)
        self.assertIn("Unsupported harness", res.stderr)
        self.assertEqual(self.calls(), [])

    def test_missing_provider_refuses_before_writes(self):
        res = self.cli("--with-tools", "--apply", PATH="/usr/bin:/bin")
        self.assertEqual(res.returncode, 1)
        self.assertIn("tokless not found", res.stderr)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_provider_without_safe_flags_refuses(self):
        res = self.cli("--with-tools", "--apply", "--only", "codex", FAKE_TOKLESS_OLD="1")
        self.assertEqual(res.returncode, 1)
        self.assertIn("lacks --add, --no-project, --no-self-update", res.stderr)
        self.assertEqual(self.installs(), [])
        self.assertEqual(list(self.home.iterdir()), [])
        preview = self.cli("--with-tools", "--only", "codex", FAKE_TOKLESS_OLD="1")
        self.assertEqual(preview.returncode, 1)
        self.assertFalse(json.loads(preview.stdout)["toolchain"]["ready"])

    def test_redirect_outside_home_refuses(self):
        pre = tc.preflight(self.home, ["codex"], env={**self.env, "CODEX_HOME": "/elsewhere/.codex"})
        self.assertFalse(pre["ready"])
        self.assertIn("CODEX_HOME", pre["blockers"][0])
        inside = tc.preflight(self.home, ["codex"], env={**self.env, "CODEX_HOME": str(self.home / ".codex")})
        self.assertTrue(inside["ready"])

    def test_core_collision_refuses_before_provider(self):
        skill = self.home / ".agents/skills/quick-task"
        skill.mkdir(parents=True)
        with self.assertRaises(FileExistsError):
            self.apply(only=["codex"])
        self.assertEqual(self.installs(), [])

    def test_provider_failure_skips_core_and_records_partial(self):
        res = self.cli("--with-tools", "--apply", "--only", "codex", FAKE_TOKLESS_EXIT="3")
        self.assertEqual(res.returncode, 1)
        self.assertIn("provider progress line", res.stderr)
        out = json.loads(res.stdout)
        self.assertEqual((out["status"], out["toolchain"]["provider_exit"]), ("incomplete", 3))
        self.assertFalse((self.home / ".codex/AGENTS.md").exists())
        rec = self.ownership()["integrations"]["tokless"]
        self.assertEqual((rec["provider_phase"], rec["agent_kit_phase"]), ("failed", "not-started"))
        self.assertEqual(self.ownership()["managed_files"], {})

    def test_core_failure_after_provider_keeps_provider_changes(self):
        collide = self.home / ".agents/skills/quick-task"
        with self.assertRaises(FileExistsError):
            self.apply(only=["codex"], FAKE_COLLIDE=str(collide / "SKILL.md"))
        self.assertTrue((self.home / ".codex/config.toml").exists())
        rec = self.ownership()["integrations"]["tokless"]
        self.assertEqual((rec["provider_phase"], rec["agent_kit_phase"]), ("applied", "failed"))
        doctor = inst.run_doctor(self.home, ownership_path=None, env=self.env)
        self.assertEqual(doctor["status"], "fail")
        self.assertIn("toolchain-phase", {c["check"] for c in doctor["toolchain"]["checks"]})

    def test_repeated_only_runs_merge_and_uninstall_forgets(self):
        self.assertEqual(self.apply(only=["codex"])["status"], "ok")
        self.assertEqual(self.apply(only=["claude-code"])["status"], "ok")
        rec = self.ownership()["integrations"]["tokless"]
        self.assertEqual(rec["harnesses"], {"codex": "codex", "claude-code": "claude"})
        inst.apply_uninstall(self.home, self.backups, only=["codex"])
        self.assertEqual(self.ownership()["integrations"]["tokless"]["harnesses"], {"claude-code": "claude"})
        self.assertTrue((self.home / ".codex/config.toml").exists(), "uninstall must leave provider wiring")
        inst.apply_uninstall(self.home, self.backups)
        self.assertNotIn("integrations", self.ownership())

    def test_full_preset_verifies_every_pair(self):
        res = self.apply()
        self.assertEqual(res["status"], "ok", res)
        checks = res["toolchain"]["verification"]["checks"]
        self.assertEqual(len(checks), 12)
        self.assertTrue(all(c["severity"] == "PASS" for c in checks))
        self.assertFalse(res["toolchain"]["verification"]["runtime_probed"])


class TestDoctorEvidence(ToolchainTestCase):
    def test_core_only_doctor_has_no_toolchain_section(self):
        inst.apply_install(self.home, self.backups)
        res = inst.run_doctor(self.home, env=self.env)
        self.assertEqual(res["status"], "ok")
        self.assertNotIn("toolchain", res)

    def test_missing_codex_codegraph_is_precise_fail(self):
        res = self.apply(only=["codex"], FAKE_SKIP_CODEGRAPH="1")
        self.assertEqual(res["status"], "fail")
        failed = [(c["harness"], c["tool"]) for c in res["toolchain"]["verification"]["checks"] if c["severity"] != "PASS"]
        self.assertEqual(failed, [("codex", "codegraph")])

    def test_malformed_config_is_unverified_not_pass(self):
        self.apply(only=["codex"])
        (self.home / ".codex/config.toml").write_text("[mcp_servers.codegraph\n")
        res = inst.run_doctor(self.home, only=["codex"], env=self.env)
        self.assertEqual(res["status"], "incomplete")
        sev = {c["tool"]: c["severity"] for c in res["toolchain"]["checks"]}
        self.assertEqual(sev["codegraph"], "UNVERIFIED")
        self.assertEqual(sev["rtk"], "PASS")

    def test_doctor_is_read_only(self):
        self.apply()
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.home.rglob("*") if p.is_file() and not p.is_symlink()}
        inst.run_doctor(self.home, env=self.env)
        after = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.home.rglob("*") if p.is_file() and not p.is_symlink()}
        self.assertEqual(before, after)

    def test_opencode_v2_shares_v1_directory_and_honors_override(self):
        d, cfg = tc.opencode_config(self.home, {}, "opencode2")
        self.assertEqual(d, self.home / ".config/opencode")
        (self.home / ".config/opencode2").mkdir(parents=True)
        (self.home / ".config/opencode2/opencode2.jsonc").write_text("{}")
        d, cfg = tc.opencode_config(self.home, {}, "opencode2")
        self.assertEqual(cfg, self.home / ".config/opencode2/opencode2.jsonc")
        custom = self.home / "oc"
        d, _ = tc.opencode_config(self.home, {"OPENCODE_CONFIG_DIR_V2": str(custom)}, "opencode2")
        self.assertEqual(d, custom)

    def test_opencode_v2_wiring_passes_alongside_agent_kit_rules(self):
        res = self.apply(only=["opencode"])
        self.assertEqual(res["status"], "ok", res)
        agents_md = (self.home / ".config/opencode/AGENTS.md").read_text()
        self.assertIn("agent-kit:managed-rules:start", agents_md)
        self.assertFalse((self.home / ".config/opencode2").exists())


if __name__ == "__main__":
    unittest.main()
