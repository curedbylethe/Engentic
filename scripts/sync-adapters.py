#!/usr/bin/env python3
"""Reversible, dry-run-by-default adapter sync tool with SHA-256 backup and rollback.

Defaults to --dry-run (modifies zero files). Applying changes to live global harness
configs requires explicit --apply invocation and writes a timestamped backup snapshot
with SHA-256 checksums so --rollback <timestamp> restores exact pre-change state.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import pathlib
import shutil
import sys
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent


def _sha256_file(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def assemble_rules(repo_root: pathlib.Path = REPO_ROOT) -> str:
    parts = []
    for name in ("core.md", "style.md", "tools.md"):
        p = repo_root / "rules" / name
        if p.is_file():
            parts.append(p.read_text(encoding="utf-8").strip())
    return "\n\n".join(parts) + "\n"


def plan_sync(home: pathlib.Path, repo_root: pathlib.Path = REPO_ROOT) -> dict[str, Any]:
    """Compute exact file writes and broken-symlink removals without mutating disk."""
    assembled = assemble_rules(repo_root)
    rule_targets = [
        home / ".claude" / "CLAUDE.md",
        home / ".codex" / "AGENTS.md",
        home / ".config" / "opencode" / "AGENTS.md",
    ]
    writes: list[dict[str, Any]] = []
    for t in rule_targets:
        if t.parent.exists():
            current = t.read_text(encoding="utf-8") if t.is_file() else None
            if current != assembled:
                writes.append({
                    "target": str(t),
                    "exists": t.is_file(),
                    "before_bytes": len(current.encode("utf-8")) if current is not None else 0,
                    "after_bytes": len(assembled.encode("utf-8")),
                })

    broken_symlinks: list[dict[str, str]] = []
    claude_skills = home / ".claude" / "skills"
    if claude_skills.is_dir():
        for entry in sorted(claude_skills.iterdir()):
            if entry.is_symlink() and not entry.exists():
                broken_symlinks.append({
                    "path": str(entry),
                    "link_target": os.readlink(entry),
                })

    return {
        "assembled_rules_bytes": len(assembled.encode("utf-8")),
        "writes": writes,
        "remove_broken_symlinks": broken_symlinks,
        "retained_for_unrelated_projects": ["frontend-design"],
    }


def apply_sync(
    home: pathlib.Path,
    backup_root: pathlib.Path,
    repo_root: pathlib.Path = REPO_ROOT,
) -> dict[str, Any]:
    plan = plan_sync(home, repo_root=repo_root)
    assembled = assemble_rules(repo_root)
    base_ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    ts = base_ts
    bdir = backup_root / ts
    backup_root.mkdir(parents=True, exist_ok=True)
    suffix = 0
    while True:
        try:
            bdir.mkdir(exist_ok=False)
            break
        except FileExistsError:
            suffix += 1
            ts = f"{base_ts}_{suffix}"
            bdir = backup_root / ts
    files_dir = bdir / "files"
    files_dir.mkdir(exist_ok=False)

    manifest: dict[str, Any] = {
        "timestamp": ts,
        "home": str(home),
        "files": [],
        "removed_symlinks": [],
    }

    for idx, w in enumerate(plan["writes"]):
        target = pathlib.Path(w["target"])
        rec: dict[str, Any] = {"target": str(target), "existed": target.is_file()}
        if target.is_file():
            backup_file = files_dir / f"{idx:03d}_{target.name}"
            shutil.copy2(target, backup_file)
            rec["backup_file"] = str(backup_file)
            rec["sha256_before"] = _sha256_file(target)
        target.write_text(assembled, encoding="utf-8")
        rec["sha256_after"] = _sha256_file(target)
        manifest["files"].append(rec)

    for sym in plan["remove_broken_symlinks"]:
        p = pathlib.Path(sym["path"])
        if p.is_symlink():
            p.unlink()
            manifest["removed_symlinks"].append(sym)

    manifest_path = bdir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {"timestamp": ts, "manifest_path": str(manifest_path), "applied_files": len(manifest["files"]), "removed_symlinks": len(manifest["removed_symlinks"])}


def rollback_sync(backup_root: pathlib.Path, timestamp: str) -> dict[str, Any]:
    manifest_path = backup_root / timestamp / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Backup manifest not found: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    restored_files = 0
    for rec in manifest["files"]:
        target = pathlib.Path(rec["target"])
        if rec["existed"]:
            bf = pathlib.Path(rec["backup_file"])
            if _sha256_file(bf) != rec["sha256_before"]:
                raise ValueError(f"Backup checksum mismatch for {bf}")
            shutil.copy2(bf, target)
            if _sha256_file(target) != rec["sha256_before"]:
                raise ValueError(f"Post-restore checksum mismatch for {target}")
            restored_files += 1
        elif target.exists():
            target.unlink()
            restored_files += 1

    restored_symlinks = 0
    for sym in manifest["removed_symlinks"]:
        p = pathlib.Path(sym["path"])
        if not p.exists() and not p.is_symlink():
            p.symlink_to(sym["link_target"])
            restored_symlinks += 1

    return {"timestamp": timestamp, "restored_files": restored_files, "restored_symlinks": restored_symlinks}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Reversible adapter sync (dry-run by default).")
    parser.add_argument("--home", type=pathlib.Path, default=pathlib.Path.home())
    parser.add_argument("--backup-root", type=pathlib.Path, help="Backup directory (default: <home>/.agents/backups)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Preview changes without modifying disk (default)")
    mode.add_argument("--apply", action="store_true", help="Apply changes with SHA-256 timestamped backup")
    mode.add_argument("--rollback", metavar="TIMESTAMP", help="Restore exact state from backup timestamp")
    args = parser.parse_args(argv)

    backup_root = args.backup_root or (args.home / ".agents" / "backups")

    if args.rollback:
        res = rollback_sync(backup_root, args.rollback)
        print(json.dumps(res, indent=2))
        return 0
    if args.apply:
        res = apply_sync(args.home, backup_root)
        print(json.dumps(res, indent=2))
        return 0

    plan = plan_sync(args.home)
    print(json.dumps({"mode": "dry-run", **plan}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
