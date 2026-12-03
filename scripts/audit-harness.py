#!/usr/bin/env python3
"""Read-only, JSONC-safe static harness configuration auditor (Python 3 stdlib only).

Distinguishes static configuration checks from unmeasured runtime KV-cache and tool-discovery
performance. Never modifies any file or transmits data externally.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
import tomllib
from typing import Any


def strip_jsonc(text: str) -> str:
    """Remove // and /* */ comments and trailing commas outside string literals."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_str = False
    escape = False

    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            i += 1
            continue

        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
        elif ch == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
        elif ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            closed = False
            while i + 1 < n:
                if text[i] == "*" and text[i + 1] == "/":
                    i += 2
                    closed = True
                    break
                i += 1
            if not closed:
                raise ValueError("Unclosed block comment in JSONC")
        else:
            out.append(ch)
            i += 1

    # Second pass: remove trailing commas before } or ] outside strings
    no_comments = "".join(out)
    final: list[str] = []
    in_str = False
    escape = False
    m = len(no_comments)
    j = 0
    while j < m:
        ch = no_comments[j]
        if in_str:
            final.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            j += 1
            continue
        if ch == '"':
            in_str = True
            final.append(ch)
            j += 1
        elif ch == ",":
            k = j + 1
            while k < m and no_comments[k] in " \t\r\n":
                k += 1
            if k < m and no_comments[k] in "}]":
                j += 1
            else:
                final.append(ch)
                j += 1
        else:
            final.append(ch)
            j += 1
    return "".join(final)


def parse_jsonc(path: pathlib.Path) -> Any:
    return json.loads(strip_jsonc(path.read_text(encoding="utf-8")))


def _scan_broken_symlinks(directory: pathlib.Path) -> list[str]:
    if not directory.is_dir():
        return []
    broken: list[str] = []
    for entry in sorted(directory.iterdir()):
        if entry.is_symlink() and not entry.exists():
            broken.append(entry.name)
    return broken


def audit_claude(home: pathlib.Path) -> dict[str, Any]:
    root = home / ".claude"
    findings: list[dict[str, str]] = []
    instructions = root / "CLAUDE.md"
    inst_bytes = instructions.stat().st_size if instructions.is_file() else 0
    if inst_bytes > 6000:
        findings.append({
            "severity": "WARN",
            "kind": "static",
            "check": "instruction-size",
            "detail": f"CLAUDE.md is {inst_bytes} bytes (>6000B); candidate for modular slimming (measure runtime impact before applying).",
        })

    broken = _scan_broken_symlinks(root / "skills")
    if broken:
        findings.append({
            "severity": "FAIL",
            "kind": "static",
            "check": "broken-symlinks",
            "detail": f"Broken skill symlinks in .claude/skills: {', '.join(broken)}",
        })

    settings_path = root / "settings.json"
    if settings_path.is_file():
        data = parse_jsonc(settings_path)
        enabled = [k for k, v in data.get("enabledPlugins", {}).items() if v]
        if any("frontend-design" in p for p in enabled):
            findings.append({
                "severity": "INFO",
                "kind": "static",
                "check": "aporia-precedence",
                "detail": "frontend-design plugin enabled (retain for unrelated projects; enforce upstream aporia-design precedence in Aporia-opted repos).",
            })
        if any("superpowers" in p for p in enabled):
            findings.append({
                "severity": "WARN",
                "kind": "static",
                "check": "workflow-overlap",
                "detail": "superpowers plugin overlaps personal 6-skill lifecycle.",
            })
        hooks = data.get("hooks", {})
        if "UserPromptSubmit" in hooks:
            findings.append({
                "severity": "WARN",
                "kind": "runtime-unmeasured",
                "check": "prompt-submit-hook",
                "detail": "UserPromptSubmit hook configured; measure actual Claude cache_read_input_tokens impact at runtime before concluding cache loss.",
            })
    return {"harness": "claude-code", "instruction_bytes": inst_bytes, "findings": findings}


def audit_codex(home: pathlib.Path) -> dict[str, Any]:
    root = home / ".codex"
    findings: list[dict[str, str]] = []
    instructions = root / "AGENTS.md"
    inst_bytes = instructions.stat().st_size if instructions.is_file() else 0
    if inst_bytes > 6000:
        findings.append({
            "severity": "WARN",
            "kind": "static",
            "check": "instruction-size",
            "detail": f"Codex AGENTS.md is {inst_bytes} bytes (>6000B).",
        })

    cfg_path = root / "config.toml"
    if cfg_path.is_file():
        cfg = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
        mcps = cfg.get("mcp_servers", {})
        for name, entry in sorted(mcps.items()):
            cmd_str = str(entry.get("command", ""))
            args_str = " ".join(str(a) for a in entry.get("args", []))
            env_str = " ".join(str(v) for v in entry.get("env", {}).values())
            if "/Downloads/" in cmd_str or "/Downloads/" in args_str or "/Downloads/" in env_str:
                findings.append({
                    "severity": "FAIL",
                    "kind": "static",
                    "check": "stale-downloads-path",
                    "detail": f"Codex MCP {name!r} references a /Downloads/ path.",
                })
        model_provider = cfg.get("model_provider")
        if isinstance(model_provider, str) and model_provider not in ("", "openai"):
            findings.append({
                "severity": "INFO",
                "kind": "runtime-unmeasured",
                "check": "proxy-cache",
                "detail": "Custom model_provider configured; measure actual Responses API cached_tokens ratio at runtime.",
            })
    hooks_path = root / "hooks.json"
    if hooks_path.is_file():
        hdata = parse_jsonc(hooks_path)
        if "UserPromptSubmit" in hdata.get("hooks", {}):
            findings.append({
                "severity": "WARN",
                "kind": "runtime-unmeasured",
                "check": "prompt-submit-hook",
                "detail": "Codex UserPromptSubmit hook present; verify runtime prefix stability separately from Claude Code.",
            })
    return {"harness": "codex", "instruction_bytes": inst_bytes, "findings": findings}


def audit_opencode(home: pathlib.Path) -> dict[str, Any]:
    root = home / ".config" / "opencode"
    findings: list[dict[str, str]] = []
    instructions = root / "AGENTS.md"
    inst_bytes = instructions.stat().st_size if instructions.is_file() else 0
    if inst_bytes > 6000:
        findings.append({
            "severity": "WARN",
            "kind": "static",
            "check": "instruction-size",
            "detail": f"OpenCode AGENTS.md is {inst_bytes} bytes (>6000B).",
        })

    cfg_path = root / "opencode.jsonc"
    if cfg_path.is_file():
        cfg = parse_jsonc(cfg_path)
        mcp = cfg.get("mcp", {})
        if isinstance(mcp, dict) and "servers" in mcp and isinstance(mcp["servers"], dict):
            dups = sorted(set(mcp.keys()) & set(mcp["servers"].keys()))
            findings.append({
                "severity": "FAIL",
                "kind": "static",
                "check": "nested-mcp-servers",
                "detail": f"opencode.jsonc has nested mcp.servers block (overlapping keys: {', '.join(dups) or 'none'}). Verify whether OpenCode ignores or double-spawns it at runtime.",
            })
        if "plugins" in cfg and "plugin" in cfg:
            findings.append({
                "severity": "FAIL",
                "kind": "static",
                "check": "dual-plugin-keys",
                "detail": "opencode.jsonc defines both 'plugins' (plural) and 'plugin' (singular).",
            })
        plugin_entries: list[Any] = []
        for pkey in ("plugins", "plugin"):
            pval = cfg.get(pkey)
            if isinstance(pval, list):
                plugin_entries.extend(pval)
            elif pval is not None:
                plugin_entries.append(pval)
        if any("opencode-dcp" in str(p) for p in plugin_entries):
            findings.append({
                "severity": "WARN",
                "kind": "runtime-unmeasured",
                "check": "dynamic-context-pruning",
                "detail": "opencode-dcp plugin configured; measure runtime KV-cache hit rate impact before judging.",
            })
    return {"harness": "opencode", "instruction_bytes": inst_bytes, "findings": findings}


def run_audit(home: pathlib.Path) -> dict[str, Any]:
    return {
        "note": "Static config checks only. Runtime tool-discovery and KV-cache metrics must be measured separately per harness.",
        "harnesses": [
            audit_claude(home),
            audit_codex(home),
            audit_opencode(home),
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only static harness configuration auditor.")
    parser.add_argument("--home", type=pathlib.Path, default=pathlib.Path.home(), help="Home directory to inspect (read-only)")
    parser.add_argument("--json", action="store_true", help="Output JSON")
    args = parser.parse_args(argv)

    report = run_audit(args.home)
    fail_count = sum(
        1 for h in report["harnesses"] for f in h["findings"] if f["severity"] == "FAIL"
    )
    if args.json:
        print(json.dumps(report, indent=2))
        return 1 if fail_count else 0

    print(report["note"])
    for h in report["harnesses"]:
        print(f"\n== {h['harness']} (instructions: {h['instruction_bytes']} B) ==")
        if not h["findings"]:
            print("  PASS: no static anomalies detected")
        for f in h["findings"]:
            print(f"  [{f['severity']} | {f['kind']}] {f['check']}: {f['detail']}")
    return 1 if fail_count else 0


if __name__ == "__main__":
    raise SystemExit(main())
