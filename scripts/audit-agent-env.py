#!/usr/bin/env python3
"""Read-only agent environment auditor delegating process detection to watch-out-kitty (wok).

- Process, CPU, memory, tree, detached, abandonment, generation, worker, and detached
  dev_service detection are owned by watch-out-kitty (`wok`). Never re-implemented here.
- Future agent/MCP process-role heuristics belong upstream in:
  watch-out-kitty/crates/syswatch-core/src/service_role.rs
- This script adds only git worktree inventories and .codegraph/ lock/status checks.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import subprocess
import sys
from typing import Any


def query_wok(runner=subprocess.run) -> dict[str, Any]:
    wok_bin = shutil.which("wok")
    if not wok_bin:
        return {"available": False, "online": False, "status": "wok binary not found on PATH", "suggestions": ""}

    st = runner([wok_bin, "status"], capture_output=True, text=True)
    if st.returncode != 0:
        msg = (st.stderr or st.stdout).strip() or "wok offline"
        return {"available": True, "online": False, "status": msg, "suggestions": ""}

    sug = runner([wok_bin, "suggestions"], capture_output=True, text=True)
    return {
        "available": True,
        "online": True,
        "status": st.stdout.strip(),
        "suggestions": sug.stdout.strip() if sug.returncode == 0 else (sug.stderr or "").strip(),
    }


def scan_repo_worktrees(repo: pathlib.Path, runner=subprocess.run) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "repo": repo.name,
        "worktrees": [],
        "extra_worktree_dirs": [],
        "codegraph_index": (repo / ".codegraph" / "codegraph.db").is_file(),
        "codegraph_locks": [],
    }
    if not (repo / ".git").exists():
        return entry

    wt = runner(["git", "-C", str(repo), "worktree", "list", "--porcelain"], capture_output=True, text=True)
    if wt.returncode == 0:
        cur: dict[str, str] = {}
        for line in wt.stdout.splitlines():
            if not line.strip():
                if cur:
                    entry["worktrees"].append(cur)
                    cur = {}
            elif " " in line:
                k, v = line.split(" ", 1)
                cur[k] = v
            else:
                cur[line] = "true"
        if cur:
            entry["worktrees"].append(cur)

    for rel in (".worktrees", "worktrees", ".claude/worktrees"):
        d = repo / rel
        if d.is_dir():
            children = sorted(c.name for c in d.iterdir() if not c.name.startswith("."))
            if children:
                entry["extra_worktree_dirs"].append({"dir": rel, "entries": children})

    cg_dir = repo / ".codegraph"
    if cg_dir.is_dir():
        lock_names: set[str] = set()
        for pat in ("*lock*", "*.pid", "*.sock"):
            for p in cg_dir.glob(pat):
                lock_names.add(p.name)
        entry["codegraph_locks"] = sorted(lock_names)

    return entry


def run_env_audit(repos: list[pathlib.Path], runner=subprocess.run) -> dict[str, Any]:
    return {
        "read_only": True,
        "wok": query_wok(runner=runner),
        "repos": [scan_repo_worktrees(r, runner=runner) for r in repos],
        "upstream_process_note": "Add new agent/MCP process-role heuristics upstream in watch-out-kitty/crates/syswatch-core/src/service_role.rs.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only wok + git worktree + Codegraph lock audit.")
    parser.add_argument("repos", nargs="*", type=pathlib.Path, default=[pathlib.Path.cwd()], help="Repositories to inspect")
    parser.add_argument("--json", action="store_true", help="Output JSON")
    args = parser.parse_args(argv)

    report = run_env_audit([r.resolve() for r in args.repos])
    if args.json:
        print(json.dumps(report, indent=2))
        return 0

    wok = report["wok"]
    print(f"== watch-out-kitty (wok) :: online={wok['online']} ==")
    print(f"  status: {wok['status']}")
    if wok["suggestions"]:
        print(f"  suggestions:\n{wok['suggestions']}")

    for r in report["repos"]:
        print(f"\n== repo: {r['repo']} ==")
        print(f"  linked worktrees: {len(r['worktrees'])}")
        for extra in r["extra_worktree_dirs"]:
            print(f"  worktree dir {extra['dir']}: {', '.join(extra['entries'])}")
        print(f"  codegraph.db present: {r['codegraph_index']}; locks: {r['codegraph_locks'] or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
