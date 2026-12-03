#!/usr/bin/env python3
"""Opt-in cmux cross-agent stage handoff helper (dry-run by default).

Dispatches an independent /review-plan pass to a separate cmux workspace/pane using
strictly git commit SHA and conditional HANDOFF.md path — never proprietary chat logs,
and never authorizing auto-merge.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import subprocess
import sys
from typing import Any


def detect_worktree_state(repo: pathlib.Path, runner=subprocess.run) -> dict[str, Any]:
    gdir = runner(["git", "-C", str(repo), "rev-parse", "--git-dir"], capture_output=True, text=True)
    gcom = runner(["git", "-C", str(repo), "rev-parse", "--git-common-dir"], capture_output=True, text=True)
    sup = runner(["git", "-C", str(repo), "rev-parse", "--show-superproject-working-tree"], capture_output=True, text=True)
    ign = runner(["git", "-C", str(repo), "check-ignore", "-q", ".worktrees/"], capture_output=True, text=True)

    is_submodule = bool(sup.returncode == 0 and sup.stdout.strip())
    gd = (repo / gdir.stdout.strip()).resolve() if gdir.returncode == 0 else None
    gc = (repo / gcom.stdout.strip()).resolve() if gcom.returncode == 0 else None
    in_worktree = bool(gd and gc and gd != gc and not is_submodule)
    return {
        "in_linked_worktree": in_worktree,
        "is_submodule": is_submodule,
        "dot_worktrees_ignored": ign.returncode == 0,
    }


def build_dispatch_plan(
    repo: pathlib.Path,
    head_sha: str,
    handoff_file: pathlib.Path | None,
    reviewer_cmd: str,
    target_surface: str | None = None,
) -> dict[str, Any]:
    prompt_parts = [
        f"/review-plan at commit {head_sha}.",
        "Read-only audit only; do not edit code or merge.",
    ]
    if handoff_file:
        prompt_parts.append(f"Current handoff context: {handoff_file}")
    message = " ".join(prompt_parts)

    if target_surface:
        cmd = ["cmux", "agent", "message", target_surface, "--from", "implementer", message]
    else:
        cmd = [
            "cmux",
            "new-workspace",
            "--name",
            f"review-{head_sha[:7]}",
            "--cwd",
            str(repo),
            "--command",
            reviewer_cmd,
        ]
    return {
        "cmux_available": bool(shutil.which("cmux")),
        "command": cmd,
        "handoff_message": message,
        "authorizes_merge": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Opt-in cmux cross-agent review dispatcher (dry-run default).")
    parser.add_argument("--repo", type=pathlib.Path, default=pathlib.Path.cwd())
    parser.add_argument("--head-sha", required=True)
    parser.add_argument("--handoff", type=pathlib.Path)
    parser.add_argument("--reviewer-cmd", default="claude")
    parser.add_argument("--target-surface", help="Existing cmux surface ref for cmux agent message")
    parser.add_argument("--execute", action="store_true", help="Actually invoke cmux (default is dry-run)")
    args = parser.parse_args(argv)

    plan = build_dispatch_plan(args.repo.resolve(), args.head_sha, args.handoff, args.reviewer_cmd, args.target_surface)
    if not args.execute:
        print(json.dumps({"mode": "dry-run", **plan}, indent=2))
        return 0
    if not plan["cmux_available"]:
        print("ERROR: cmux binary not found on PATH", file=sys.stderr)
        return 1
    res = subprocess.run(plan["command"], capture_output=True, text=True)
    if res.returncode != 0:
        print(res.stderr.strip(), file=sys.stderr)
        return res.returncode
    print(res.stdout.strip())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
