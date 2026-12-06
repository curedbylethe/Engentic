"""Optional Tokless-provided toolchain for `install --with-tools` and `doctor` (Python 3 stdlib only).

Tokless owns acquiring and wiring RTK, ProjectMem, Context-Mode and CodeGraph. This module only
checks that the installed provider exposes a safe additive operation, runs it, records what was
expected, and reads harness configuration back without repairing anything.
"""

from __future__ import annotations

import datetime
import importlib.util
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tomllib
from typing import Any, Callable

PROVIDER = "tokless"
TOOLS = ("rtk", "projectmem", "context-mode", "codegraph")
# Without all three, Tokless v1.0.18 unwires unselected tools, narrows its saved selection,
# initializes ProjectMem in the working directory, and may self-update before writing.
# Tokless ignores unknown flags, so capability comes from --help, never from passing the flag.
REQUIRED_FLAGS = ("--add", "--no-project", "--no-self-update")
# Tokless reads these to locate harness configuration; values outside --home would escape it.
REDIRECT_ENV = (
    "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME",
    "OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_DIR_V2",
)
PROBE_TIMEOUT = 15
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

Runner = Callable[..., subprocess.CompletedProcess]


def _strip_jsonc():
    spec = importlib.util.spec_from_file_location(
        "agent_kit_audit_harness", pathlib.Path(__file__).resolve().parent / "audit-harness.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.strip_jsonc


strip_jsonc = _strip_jsonc()


def provider_env(home: pathlib.Path, env: dict[str, str] | None = None) -> dict[str, str]:
    out = dict(os.environ if env is None else env)
    out["HOME"] = str(home)
    return out


def _probe(argv: list[str], env: dict[str, str], run: Runner) -> str | None:
    try:
        res = run(argv, capture_output=True, text=True, timeout=PROBE_TIMEOUT,
                  stdin=subprocess.DEVNULL, env=env, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return ANSI_RE.sub("", res.stdout or "") if res.returncode == 0 else None


def probe_provider(env: dict[str, str], run: Runner = subprocess.run) -> dict[str, Any]:
    """Read-only provider check: locate tokless and read --version and --help only."""
    exe = shutil.which(PROVIDER, path=env.get("PATH"))
    if not exe:
        return {"path": None, "version": None, "missing_flags": list(REQUIRED_FLAGS)}
    version = _probe([exe, "--version"], env, run)
    help_text = _probe([exe, "--help"], env, run) or ""
    missing = [f for f in REQUIRED_FLAGS if not re.search(rf"(?m)^\s*{re.escape(f)}\b", help_text)]
    return {"path": exe, "version": (version or "").strip() or None, "missing_flags": missing}


def opencode_provider_id(env: dict[str, str], run: Runner = subprocess.run) -> str | None:
    """Tokless uses `opencode2` for OpenCode v2 commands and schema; the config directory may be shared."""
    exe = shutil.which("opencode", path=env.get("PATH"))
    out = _probe([exe, "--version"], env, run) if exe else None
    match = re.search(r"(\d+)\.\d+", out or "")
    if not match:
        return None
    return "opencode2" if int(match.group(1)) >= 2 else "opencode"


def preflight(home: pathlib.Path, harnesses: list[str], env: dict[str, str] | None = None,
              run: Runner = subprocess.run) -> dict[str, Any]:
    """Return the provider operation and every reason it cannot run yet. Never writes."""
    penv = provider_env(home, env)
    blockers: list[str] = []
    resolved_home = home.resolve()
    for key in REDIRECT_ENV:
        value = penv.get(key)
        if value and not pathlib.Path(value).expanduser().resolve().is_relative_to(resolved_home):
            blockers.append(f"{key}={value} is outside --home {home}; unset it or choose a matching --home")

    provider = probe_provider(penv, run)
    if not provider["path"]:
        blockers.append("tokless not found on PATH; install it first: https://github.com/HoangP8/tokless")
    elif provider["missing_flags"]:
        blockers.append(
            f"tokless {provider['version'] or '(unknown version)'} lacks {', '.join(provider['missing_flags'])}; "
            "without them it can unwire other tools, initialize ProjectMem in the current repository, "
            "or update itself before writing. See docs/CLI.md (Optional toolchain) for the required upstream change "
            "and the manual alternative"
        )

    agents: dict[str, str] = {}
    for harness in harnesses:
        if harness == "opencode":
            agent = opencode_provider_id(penv, run)
            if agent is None:
                blockers.append("cannot read the OpenCode major version from `opencode --version`; "
                                "install OpenCode or select other harnesses with --only")
                continue
            agents[harness] = agent
        else:
            agents[harness] = {"claude-code": "claude", "codex": "codex"}[harness]

    argv = [provider["path"] or PROVIDER, "--tools", ",".join(TOOLS),
            "--agents", ",".join(agents.values()), *REQUIRED_FLAGS]
    return {
        "provider": PROVIDER,
        "provider_path": provider["path"],
        "provider_version": provider["version"],
        "harnesses": agents,
        "tools": list(TOOLS),
        "command": argv,
        "cwd": str(home),
        "ready": not blockers,
        "blockers": blockers,
    }


def run_provider(pre: dict[str, Any], home: pathlib.Path, env: dict[str, str] | None = None,
                 run: Runner = subprocess.run) -> int:
    """Run the additive provider operation with closed stdin; its output goes to stderr unchanged."""
    res = run(pre["command"], stdin=subprocess.DEVNULL, stdout=sys.stderr, stderr=sys.stderr,
              cwd=str(home), env=provider_env(home, env), check=False)
    return res.returncode


def record_expectation(ownership: dict[str, Any], pre: dict[str, Any], provider_phase: str,
                       agent_kit_phase: str) -> dict[str, Any]:
    """Merge this run into ownership['integrations']['tokless'] without dropping other harnesses."""
    rec = ownership.setdefault("integrations", {}).setdefault(PROVIDER, {"mode": "with-tools", "harnesses": {}})
    rec["desired_tools"] = list(TOOLS)
    rec["harnesses"].update(pre["harnesses"])
    rec["provider_version_effective"] = pre["provider_version"]
    rec["provider_phase"] = provider_phase
    rec["agent_kit_phase"] = agent_kit_phase
    rec["recorded_at"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return rec


def forget_harnesses(ownership: dict[str, Any], harnesses: list[str]) -> None:
    rec = ownership.get("integrations", {}).get(PROVIDER)
    if not rec:
        return
    for harness in harnesses:
        rec.get("harnesses", {}).pop(harness, None)
    if not rec.get("harnesses"):
        ownership["integrations"].pop(PROVIDER)
        if not ownership["integrations"]:
            ownership.pop("integrations")


# ---- read-only doctor evidence (paths and keys mirror Tokless v1.0.18 wiring) ----

class Unreadable(Exception):
    def __init__(self, path: pathlib.Path, reason: str):
        super().__init__(f"{path}: {reason}")
        self.path = path


def _load(path: pathlib.Path, kind: str) -> Any:
    """Return parsed config, None when absent, or raise Unreadable."""
    if not path.exists():
        return None
    try:
        raw = path.read_bytes()
        if kind == "toml":
            return tomllib.loads(raw.decode("utf-8"))
        text = raw.decode("utf-8")
        return json.loads(strip_jsonc(text) if kind == "jsonc" else text)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise Unreadable(path, type(exc).__name__) from exc


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _hook_commands(cfg: Any, event: str) -> list[str]:
    groups = _dict(_dict(cfg).get("hooks")).get(event)
    out: list[str] = []
    for group in groups if isinstance(groups, list) else []:
        for hook in _dict(group).get("hooks") or []:
            cmd = _dict(hook).get("command")
            if isinstance(cmd, str):
                out.append(cmd)
    return out


def _has_hook(cfg: Any, event: str, needle: str) -> bool:
    return any(needle in cmd for cmd in _hook_commands(cfg, event))


def opencode_config(home: pathlib.Path, env: dict[str, str], agent: str) -> tuple[pathlib.Path, pathlib.Path]:
    """Resolve (config dir, config file) the way Tokless does; v2 falls back to the shared v1 directory."""
    def expand(p: str) -> pathlib.Path:
        return pathlib.Path(p).expanduser()

    xdg = env.get("XDG_CONFIG_HOME")
    v1_dir = expand(env["OPENCODE_CONFIG_DIR"]) if env.get("OPENCODE_CONFIG_DIR") else (
        expand(xdg) / "opencode" if xdg else home / ".config" / "opencode")
    if agent == "opencode2":
        names = ("opencode2.jsonc", "opencode2.json", "opencode2.config.json", "opencode.jsonc", "opencode.json", "config.json")
        if env.get("OPENCODE_CONFIG_DIR_V2"):
            d = expand(env["OPENCODE_CONFIG_DIR_V2"])
        else:
            candidates = [expand(xdg) / "opencode2" if xdg else home / ".config" / "opencode2", home / ".opencode2"]
            d = next((c for c in candidates if any((c / n).exists() for n in names)), None) \
                or next((c for c in candidates if c.exists()), None) or v1_dir
    else:
        names = ("opencode.jsonc", "opencode.json", "config.json")
        d = v1_dir
        if env.get("OPENCODE_CONFIG"):
            return d, expand(env["OPENCODE_CONFIG"])
    return d, next((d / n for n in names if (d / n).exists()), d / names[0])


def _evidence(home: pathlib.Path, harness: str, agent: str, env: dict[str, str]) -> dict[str, Callable[[], tuple[bool, pathlib.Path]]]:
    if harness == "claude-code":
        d = pathlib.Path(env["CLAUDE_CONFIG_DIR"]).expanduser() if env.get("CLAUDE_CONFIG_DIR") else home / ".claude"
        gjson = d / ".claude.json" if env.get("CLAUDE_CONFIG_DIR") else home / ".claude.json"
        settings = d / "settings.json"

        def mcp(name: str) -> Callable[[], tuple[bool, pathlib.Path]]:
            return lambda: (name in _dict(_dict(_load(gjson, "json")).get("mcpServers")), gjson)

        return {
            "rtk": lambda: (_has_hook(_load(settings, "json"), "PreToolUse", "rtk-hook"), settings),
            "codegraph": mcp("codegraph"),
            "context-mode": mcp("context-mode"),
            "projectmem": lambda: (mcp("projectmem")()[0]
                                   and _has_hook(_load(settings, "json"), "SessionStart", "projectmem-hook"), gjson),
        }
    if harness == "codex":
        d = pathlib.Path(env["CODEX_HOME"]).expanduser() if env.get("CODEX_HOME") else home / ".codex"
        config, hooks = d / "config.toml", d / "hooks.json"

        def servers() -> dict[str, Any]:
            return _dict(_dict(_load(config, "toml")).get("mcp_servers"))

        return {
            "rtk": lambda: (_has_hook(_load(hooks, "json"), "PreToolUse", "rtk-hook"), hooks),
            "codegraph": lambda: ("codegraph" in servers(), config),
            "context-mode": lambda: ("context_mode" in servers() or "context-mode" in servers(), config),
            "projectmem": lambda: ("projectmem" in servers()
                                   and _has_hook(_load(hooks, "json"), "SessionStart", "projectmem-hook"), config),
        }
    d, config = opencode_config(home, env, agent)
    v2 = agent == "opencode2"
    plugins = d / "plugins"

    def mcp_has(name: str) -> bool:
        mcp = _dict(_dict(_load(config, "jsonc")).get("mcp"))
        return name in (_dict(mcp.get("servers")) if v2 else mcp) or name in mcp

    def plugin_listed(prefix: str) -> bool:
        cfg = _dict(_load(config, "jsonc"))
        entries = [*(cfg.get("plugins") or []), *(cfg.get("plugin") or [])]
        return any(isinstance(e, str) and e.startswith(prefix) for e in entries)

    return {
        "rtk": lambda: ((plugins / ("tokless-rtk-v2.ts" if v2 else "rtk.ts")).is_file(), plugins),
        "codegraph": lambda: (mcp_has("codegraph"), config),
        "context-mode": lambda: (plugin_listed("context-mode"), config),
        "projectmem": lambda: (mcp_has("projectmem") and any(plugins.glob("projectmem-context*.ts")), config),
    }


def doctor(home: pathlib.Path, ownership: dict[str, Any], harnesses: list[str],
           env: dict[str, str] | None = None) -> dict[str, Any] | None:
    """Static per-harness evidence for recorded expectations; None when no preset was recorded."""
    rec = ownership.get("integrations", {}).get(PROVIDER)
    if not rec:
        return None
    env = dict(os.environ if env is None else env)
    checks: list[dict[str, str]] = []
    if rec.get("provider_phase") != "applied" or rec.get("agent_kit_phase") != "applied":
        checks.append({
            "severity": "FAIL", "check": "toolchain-phase", "harness": "", "tool": "",
            "detail": (f"Last --with-tools run: provider {rec.get('provider_phase')}, agent-kit "
                       f"{rec.get('agent_kit_phase')}. Provider changes may be partial; re-run "
                       "'agent-kit install --with-tools --apply' after resolving the reported failure."),
        })
    for harness, agent in sorted(rec.get("harnesses", {}).items()):
        if harness not in harnesses:
            continue
        for tool, probe in _evidence(home, harness, agent, env).items():
            try:
                ok, path = probe()
                severity = "PASS" if ok else "FAIL"
                detail = "configured (static check)" if ok else "expected wiring missing; re-run 'agent-kit install --with-tools --apply'"
            except Unreadable as exc:
                severity, path, detail = "UNVERIFIED", exc.path, f"unreadable config ({exc})"
            checks.append({"severity": severity, "check": "toolchain", "harness": harness, "tool": tool,
                           "evidence": str(path), "detail": detail})
    return {
        "expected": True,
        "provider": PROVIDER,
        "provider_version": rec.get("provider_version_effective"),
        "provider_phase": rec.get("provider_phase"),
        "agent_kit_phase": rec.get("agent_kit_phase"),
        "runtime_probed": False,
        "checks": checks,
    }
