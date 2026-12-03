#!/usr/bin/env python3
"""Reversible, dry-run-by-default adapter sync tool with SHA-256 backup and rollback.

Defaults to --dry-run (modifies zero files). Applying changes to live global harness
configs requires explicit --apply invocation, preflights every target before writing,
persists the recovery manifest before mutating live files, and refuses rollback over
post-sync edits unless --force is explicitly passed.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import pathlib
import shutil
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent


def _sha256_file(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def assemble_rules(repo_root: pathlib.Path = REPO_ROOT) -> str:
    parts = []
    for name in ("core.md", "style.md", "tools.md"):
        p = repo_root / "rules" / name
        if p.is_file():
            parts.append(p.read_text(encoding="utf-8").strip())
    return "\n\n".join(parts) + "\n"


def _preflight_write_target(target: pathlib.Path) -> None:
    if target.is_dir():
        raise IsADirectoryError(f"Sync target is a directory, not a file: {target}")
    if target.exists() and not target.is_file():
        raise OSError(f"Sync target is not a regular file: {target}")
    if not target.parent.is_dir():
        raise FileNotFoundError(f"Target parent directory does not exist: {target.parent}")
    if target.exists():
        if not os.access(target, os.W_OK):
            raise PermissionError(f"Sync target is not writable: {target}")
    else:
        if not os.access(target.parent, os.W_OK):
            raise PermissionError(f"Target parent directory is not writable: {target.parent}")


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
            if t.is_dir():
                writes.append({
                    "target": str(t),
                    "exists": True,
                    "error": "target is a directory",
                    "before_bytes": 0,
                    "after_bytes": len(assembled.encode("utf-8")),
                })
                continue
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


def _write_manifest(manifest_path: pathlib.Path, manifest: dict[str, Any]) -> None:
    tmp = manifest_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, manifest_path)


def apply_sync(
    home: pathlib.Path,
    backup_root: pathlib.Path,
    repo_root: pathlib.Path = REPO_ROOT,
) -> dict[str, Any]:
    plan = plan_sync(home, repo_root=repo_root)
    assembled = assemble_rules(repo_root)
    assembled_bytes = assembled.encode("utf-8")
    expected_after_sha = _sha256_bytes(assembled_bytes)

    # Preflight EVERY target and symlink parent before touching any file on disk.
    for w in plan["writes"]:
        _preflight_write_target(pathlib.Path(w["target"]))
    for sym in plan["remove_broken_symlinks"]:
        p = pathlib.Path(sym["path"])
        if not os.access(p.parent, os.W_OK):
            raise PermissionError(f"Symlink parent directory is not writable: {p.parent}")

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
        "status": "in_progress",
        "files": [],
        "removed_symlinks": [],
    }

    # Stage all backups and persist recovery manifest BEFORE mutating any live target.
    for idx, w in enumerate(plan["writes"]):
        target = pathlib.Path(w["target"])
        rec: dict[str, Any] = {
            "target": str(target),
            "existed": target.is_file(),
            "applied": False,
            "sha256_after": expected_after_sha,
        }
        if target.is_file():
            backup_file = files_dir / f"{idx:03d}_{target.name}"
            shutil.copy2(target, backup_file)
            rec["backup_file"] = str(backup_file)
            rec["sha256_before"] = _sha256_file(target)
        manifest["files"].append(rec)

    manifest_path = bdir / "manifest.json"
    _write_manifest(manifest_path, manifest)

    for rec in manifest["files"]:
        target = pathlib.Path(rec["target"])
        target.write_bytes(assembled_bytes)
        rec["applied"] = True
        rec["sha256_after"] = _sha256_file(target)
        _write_manifest(manifest_path, manifest)

    for sym in plan["remove_broken_symlinks"]:
        p = pathlib.Path(sym["path"])
        if p.is_symlink():
            p.unlink()
            manifest["removed_symlinks"].append(sym)
            _write_manifest(manifest_path, manifest)

    manifest["status"] = "completed"
    _write_manifest(manifest_path, manifest)
    return {
        "timestamp": ts,
        "manifest_path": str(manifest_path),
        "applied_files": sum(1 for r in manifest["files"] if r.get("applied")),
        "removed_symlinks": len(manifest["removed_symlinks"]),
    }


def rollback_sync(
    backup_root: pathlib.Path,
    timestamp: str,
    force: bool = False,
) -> dict[str, Any]:
    manifest_path = backup_root / timestamp / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Backup manifest not found: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    # Preflight every rollback entry before modifying any live file.
    applied_records = [r for r in manifest["files"] if r.get("applied", True)]
    for rec in applied_records:
        target = pathlib.Path(rec["target"])
        if rec["existed"]:
            bf = pathlib.Path(rec["backup_file"])
            if not bf.is_file() or _sha256_file(bf) != rec["sha256_before"]:
                raise ValueError(f"Backup checksum mismatch for {bf}")
        if not force:
            expected_after = rec.get("sha256_after")
            if not target.is_file():
                raise ValueError(
                    f"Refusing rollback: {target} was removed or replaced after sync (pass --force to overwrite)"
                )
            if expected_after and _sha256_file(target) != expected_after:
                raise ValueError(
                    f"Refusing rollback: {target} was modified after sync (pass --force to overwrite)"
                )

    restored_files = 0
    for rec in applied_records:
        target = pathlib.Path(rec["target"])
        if rec["existed"]:
            bf = pathlib.Path(rec["backup_file"])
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

    return {
        "timestamp": timestamp,
        "restored_files": restored_files,
        "restored_symlinks": restored_symlinks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Reversible adapter sync (dry-run by default).")
    parser.add_argument("--home", type=pathlib.Path, default=pathlib.Path.home())
    parser.add_argument("--backup-root", type=pathlib.Path, help="Backup directory (default: <home>/.agents/backups)")
    parser.add_argument("--force", action="store_true", help="Allow --rollback to overwrite post-sync edits")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Preview changes without modifying disk (default)")
    mode.add_argument("--apply", action="store_true", help="Apply changes with SHA-256 timestamped backup")
    mode.add_argument("--rollback", metavar="TIMESTAMP", help="Restore exact state from backup timestamp")
    args = parser.parse_args(argv)

    backup_root = args.backup_root or (args.home / ".agents" / "backups")

    if args.rollback:
        res = rollback_sync(backup_root, args.rollback, force=args.force)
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
