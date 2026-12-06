#!/usr/bin/env python3
"""Reversible, dry-run-by-default daily-driver installer for agent-kit (Python 3 stdlib only).

Reuses scripts/sync-adapters.py primitives for delimited managed rule blocks, preflight
validation, atomic replacement, ownership tracking, SHA-256 backups, and rollback.

Never modifies unrelated MCP/plugin settings, and keeps hooks strictly opt-in.
"""

from __future__ import annotations

import argparse
import importlib.util
import hashlib
import json
import os
import pathlib
import shlex
import shutil
import stat
import sys
import uuid
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent


def _load_sync_adapters():
    spec = importlib.util.spec_from_file_location("sync_adapters", REPO_ROOT / "scripts" / "sync-adapters.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sa = _load_sync_adapters()


def _load_toolchain():
    spec = importlib.util.spec_from_file_location("agent_kit_toolchain", REPO_ROOT / "scripts" / "toolchain.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tc = _load_toolchain()

HARNESS_SKILL_DIRS: dict[str, tuple[str, ...]] = {
    "claude-code": (".claude", "skills"),
    "codex": (".agents", "skills"),
    "opencode": (".config", "opencode", "skills"),
}

SHARED_ASSET_NAMES = ("contracts", "scripts", "rules", "schemas")

HOOK_SNIPPET_RELPATHS: dict[str, str] = {
    "claude-code": "adapters/claude-code/hook-snippet.json",
    "codex": "adapters/codex/hook-snippet.json",
    "opencode": "adapters/opencode/one-way-door-guard.ts",
}


def discover_repo_skills(repo_root: pathlib.Path = REPO_ROOT) -> list[pathlib.Path]:
    skills_dir = repo_root / "skills"
    if not skills_dir.is_dir():
        return []
    return sorted(p.parent for p in skills_dir.glob("*/SKILL.md"))


def _desired_symlinks(
    home: pathlib.Path,
    harnesses: list[str],
    repo_root: pathlib.Path,
    link_bin: bool = False,
) -> list[dict[str, str]]:
    resolved_repo = repo_root.resolve()
    desired: list[dict[str, str]] = []

    # Shared read-only contract/script/rule/schema links resolvable from any working directory
    assets_root = home / ".agents" / "agent-kit"
    for name in SHARED_ASSET_NAMES:
        src = resolved_repo / name
        if src.is_dir():
            desired.append({
                "path": str(assets_root / name),
                "link_target": str(src),
                "harness": "shared",
                "kind": "asset",
            })

    # Skill symlinks into verified non-duplicating harness skill directories
    skill_dirs = discover_repo_skills(resolved_repo)
    seen_targets: set[str] = set()
    for harness in harnesses:
        dest_root = home.joinpath(*HARNESS_SKILL_DIRS[harness])
        for sdir in skill_dirs:
            link_path = str(dest_root / sdir.name)
            if link_path in seen_targets:
                continue
            seen_targets.add(link_path)
            desired.append({
                "path": link_path,
                "link_target": str(sdir),
                "harness": harness,
                "kind": "skill",
            })

    # Optional harness-independent user-bin link to the repository-local launcher
    if link_bin:
        desired.append({
            "path": str(home / ".local" / "bin" / "agent-kit"),
            "link_target": str(resolved_repo / "bin" / "agent-kit"),
            "harness": "shared",
            "kind": "bin",
        })
    return desired


def plan_install(
    home: pathlib.Path,
    repo_root: pathlib.Path = REPO_ROOT,
    only: list[str] | None = None,
    ownership_path: pathlib.Path | None = None,
    prune_managed_broken: bool = False,
    with_hooks: bool = False,
    full_diff: bool = False,
    link_bin: bool = False,
) -> dict[str, Any]:
    harnesses = sa.normalize_harnesses(only)
    own_path = ownership_path or sa.default_ownership_path(home)
    ownership = sa.load_ownership_manifest(own_path)
    owned_links: dict[str, dict[str, Any]] = ownership.get("managed_symlinks", {})

    rule_plan = sa.plan_sync(
        home,
        repo_root=repo_root,
        only=harnesses,
        ownership_path=own_path,
        prune_managed_broken=prune_managed_broken,
        full_diff=full_diff,
        create_missing_parents=True,
    )

    desired = _desired_symlinks(home, harnesses, repo_root, link_bin=link_bin)
    desired_paths = {item["path"] for item in desired}
    create_symlinks: list[dict[str, str]] = []
    update_symlinks: list[dict[str, str]] = []
    collisions: list[dict[str, str]] = []
    already_linked: list[str] = []
    preexisting_unmanaged: list[str] = []
    drifted_managed: list[dict[str, str]] = []

    for item in desired:
        p = pathlib.Path(item["path"])
        target = item["link_target"]
        if p.is_symlink():
            cur = os.readlink(p)
            if cur == target:
                if item["kind"] == "bin" and item["path"] not in owned_links:
                    preexisting_unmanaged.append(item["path"])
                else:
                    already_linked.append(item["path"])
            elif item["path"] in owned_links:
                recorded = owned_links[item["path"]].get("link_target")
                if item["kind"] == "bin" and cur != recorded:
                    drifted_managed.append({**item, "previous_target": cur})
                else:
                    update_symlinks.append({**item, "previous_target": cur})
            else:
                collisions.append({
                    "path": item["path"],
                    "reason": f"existing non-owned symlink points to {cur!r}",
                })
        elif p.exists():
            collisions.append({
                "path": item["path"],
                "reason": "existing non-owned file or directory at target path",
            })
        else:
            create_symlinks.append(item)

    # Do not prune broken managed symlinks that are being re-linked by this install
    remove_broken_symlinks = [
        sym for sym in rule_plan["remove_broken_symlinks"] if sym["path"] not in desired_paths
    ]
    managed_broken_symlinks = [
        sym for sym in rule_plan["managed_broken_symlinks"] if sym["path"] not in desired_paths
    ]

    # Automatically prune obsolete managed logo-generator symlinks left by earlier installs
    # while never touching unrelated user-owned installations of the same skill.
    seen_remove_paths = {sym["path"] for sym in remove_broken_symlinks}
    for raw_path, meta in sorted(owned_links.items()):
        harness = meta.get("harness")
        if harness and harness in sa.HARNESS_RULE_RELPATHS and harness not in harnesses:
            continue
        if raw_path in desired_paths or raw_path in seen_remove_paths:
            continue
        p = pathlib.Path(raw_path)
        if meta.get("kind") == "skill" and p.name == "logo-generator" and p.is_symlink():
            actual_target = os.readlink(p)
            expected_target = meta.get("link_target")
            if expected_target is None or actual_target == expected_target:
                remove_broken_symlinks.append({
                    "path": raw_path,
                    "link_target": actual_target,
                    "owned": "true",
                    "obsolete": "true",
                })
                seen_remove_paths.add(raw_path)

    opt_in_hooks: list[dict[str, str]] = []
    if with_hooks:
        resolved_repo = repo_root.resolve()
        for h in harnesses:
            rel = HOOK_SNIPPET_RELPATHS.get(h)
            if rel and (resolved_repo / rel).is_file():
                opt_in_hooks.append({
                    "harness": h,
                    "snippet_path": str(resolved_repo / rel),
                    "note": "Review and merge into your harness config explicitly; installer does not rewrite MCP or plugin settings.",
                })

    return {
        "harnesses": harnesses,
        "repo_root": str(repo_root.resolve()),
        "ownership_path": str(own_path),
        "writes": rule_plan["writes"],
        "create_symlinks": create_symlinks,
        "update_symlinks": update_symlinks,
        "already_linked_count": len(already_linked),
        "preexisting_unmanaged_links": preexisting_unmanaged,
        "drifted_managed_links": drifted_managed,
        "collisions": collisions,
        "remove_broken_symlinks": remove_broken_symlinks,
        "managed_broken_symlinks": managed_broken_symlinks,
        "foreign_broken_symlinks": rule_plan["foreign_broken_symlinks"],
        "opt_in_hooks": opt_in_hooks,
    }


def _migration_snapshot(path: pathlib.Path) -> list[tuple[Any, ...]]:
    """Mirror _directory_matches_backup's entry set; keep the two aligned."""
    entries: list[tuple[Any, ...]] = []
    flags = os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_NOFOLLOW", 0)
    def scan(fd: int, relative: pathlib.Path) -> None:
        for name in sorted(os.listdir(fd)):
            rel = relative / name
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            mode = stat.S_IMODE(info.st_mode)
            if stat.S_ISLNK(info.st_mode):
                entries.append((str(rel), "symlink", mode, os.readlink(name, dir_fd=fd)))
            elif stat.S_ISDIR(info.st_mode):
                child = os.open(name, flags, dir_fd=fd)
                try:
                    current = os.fstat(child)
                    if (current.st_dev, current.st_ino) != (info.st_dev, info.st_ino):
                        raise RuntimeError(f"Skill changed while inspecting: {path / rel}")
                    entries.append((str(rel), "directory", mode, None))
                    scan(child, rel)
                finally:
                    os.close(child)
            elif stat.S_ISREG(info.st_mode):
                child = os.open(name, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0), dir_fd=fd)
                try:
                    current = os.fstat(child)
                    if not stat.S_ISREG(current.st_mode) or (current.st_dev, current.st_ino) != (info.st_dev, info.st_ino):
                        raise RuntimeError(f"Skill changed while inspecting: {path / rel}")
                    digest = hashlib.sha256()
                    with os.fdopen(child, "rb", closefd=False) as reader:
                        while chunk := reader.read(1024 * 1024):
                            digest.update(chunk)
                    if os.fstat(child).st_mtime_ns != current.st_mtime_ns:
                        raise RuntimeError(f"Skill changed while inspecting: {path / rel}")
                    entries.append((str(rel), "file", mode, digest.hexdigest()))
                finally:
                    os.close(child)
            else:
                raise ValueError(f"Unsupported skill entry: {path / rel}")
    root = os.open(path, flags)
    try:
        scan(root, pathlib.Path())
    finally:
        os.close(root)
    return entries


def _check_migration_ancestors(path: pathlib.Path, home: pathlib.Path) -> None:
    current = path.parent
    while True:
        if current.is_symlink():
            raise ValueError(f"Refusing migration through symlinked ancestor: {current}")
        if current == home or current == current.parent:
            break
        current = current.parent


def _target_identity(p: pathlib.Path) -> pathlib.Path:
    """Resolve the parent only, so a final symlink component is never followed."""
    return p.parent.resolve(strict=False) / p.name


def _within(parent: pathlib.Path, child: pathlib.Path) -> bool:
    return child == parent or parent in child.parents


def plan_migrate(home: pathlib.Path, repo_root: pathlib.Path = REPO_ROOT, **kwargs: Any) -> dict[str, Any]:
    plan = plan_install(home, repo_root=repo_root, **kwargs)
    desired = {item["path"]: item for item in _desired_symlinks(
        home, plan["harnesses"], repo_root, link_bin=kwargs.get("link_bin", False))}
    ownership = sa.load_ownership_manifest(pathlib.Path(plan["ownership_path"]))
    for item in desired.values():
        path = pathlib.Path(item["path"])
        if (item["kind"] == "skill" and item["path"] not in ownership["managed_symlinks"]
                and path.is_symlink() and os.readlink(path) == item["link_target"]):
            plan["collisions"].append({"path": item["path"], "reason": "existing non-owned symlink"})
    migrations = []
    reviewed = []
    for collision in plan["collisions"]:
        path = pathlib.Path(collision["path"])
        item = desired[path.as_posix()]
        result = {"path": str(path), "type": "unknown", "action": "refuse", "equivalence": "unknown", "reason": collision["reason"]}
        state: dict[str, Any] = {"path": str(path), "source": item["link_target"], "kind": item["kind"]}
        if item["kind"] != "skill":
            result["reason"] = "outside migration scope"
        else:
            try:
                _check_migration_ancestors(path, home)
                info = path.lstat()
                state["mode"] = stat.S_IMODE(info.st_mode)
                if stat.S_ISLNK(info.st_mode):
                    link = os.readlink(path)
                    state.update(type="symlink", link=link)
                    result["type"] = "absolute-symlink" if os.path.isabs(link) else "relative-symlink"
                    result["action"] = "replace"
                    try:
                        resolved = path.resolve(strict=True)
                        result["equivalence"] = "equivalent" if resolved == pathlib.Path(item["link_target"]).resolve(strict=True) else "different"
                    except (OSError, RuntimeError):
                        pass
                elif stat.S_ISDIR(info.st_mode):
                    result["type"] = "directory"
                    before = _migration_snapshot(path)
                    source = _migration_snapshot(pathlib.Path(item["link_target"]))
                    state.update(type="directory", entries=before, source_entries=source)
                    content = lambda rows: [(p, kind, mode, value) for p, kind, mode, value in rows]
                    result["equivalence"] = "equivalent" if content(before) == content(source) else "different"
                    result["action"] = "replace"
                elif stat.S_ISREG(info.st_mode):
                    state["type"] = "file"
                    result["type"] = "file"
                    result["reason"] = "regular files are unsupported"
                else:
                    state["type"] = "unsupported"
                    result["reason"] = "unsupported file type"
            except (OSError, ValueError) as exc:
                result["reason"] = str(exc)
        migrations.append(result)
        reviewed.append(state)
    plan["migrations"] = migrations
    payload = {"harnesses": plan["harnesses"], "repo_root": plan["repo_root"], "collisions": reviewed}
    plan["review_token"] = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return plan


def apply_install(
    home: pathlib.Path,
    backup_root: pathlib.Path,
    repo_root: pathlib.Path = REPO_ROOT,
    only: list[str] | None = None,
    ownership_path: pathlib.Path | None = None,
    prune_managed_broken: bool = False,
    with_hooks: bool = False,
    link_bin: bool = False,
    migrate: bool = False,
    review_token: str | None = None,
) -> dict[str, Any]:
    own_path = ownership_path or sa.default_ownership_path(home)
    planner = plan_migrate if migrate else plan_install
    plan = planner(
        home,
        repo_root=repo_root,
        only=only,
        ownership_path=own_path,
        prune_managed_broken=prune_managed_broken,
        with_hooks=with_hooks,
        link_bin=link_bin,
    )

    blocked = [item for item in plan.get("migrations", []) if item["action"] != "replace"] if migrate else plan["collisions"]
    if blocked:
        details = "; ".join(f"{c['path']} ({c['reason']})" for c in blocked)
        raise FileExistsError(f"Refusing install due to non-owned target collisions: {details}. Preview with --migrate --dry-run or move the existing target manually.")
    if migrate and (not review_token or review_token != plan["review_token"]):
        raise ValueError("Migration review token missing or changed; run --migrate --dry-run again")

    migrations = plan.get("migrations", [])
    migration_states: dict[str, Any] = {}
    if migrate:
        resolved_repo = repo_root.resolve(strict=False)
        own_location = _target_identity(own_path)
        protected = (
            ("ownership manifest", own_path),
            ("backup root", backup_root),
            ("repo root", repo_root),
        )
        for item in migrations:
            target = _target_identity(pathlib.Path(item["path"]))
            for label, path in protected:
                if _within(target, path.resolve(strict=False)):
                    raise ValueError(f"Refusing migration: {label} resolves inside target: {target}")
            if _within(target, own_location):
                raise ValueError(f"Refusing migration: ownership manifest path is inside target: {target}")
            if _within(resolved_repo, target):
                raise ValueError(f"Refusing migration: target is inside repo root: {target}")
        for path in [own_path, backup_root / "placeholder", *[pathlib.Path(w["target"]) for w in plan["writes"]],
                     *[pathlib.Path(s["path"]) for s in plan["create_symlinks"] + plan["update_symlinks"] + plan["remove_broken_symlinks"]],
                     *[pathlib.Path(m["path"]) for m in migrations]]:
            _check_migration_ancestors(path, home)
        for item in migrations:
            path = pathlib.Path(item["path"])
            if item["type"] == "directory":
                migration_states[str(path)] = (stat.S_IMODE(path.stat().st_mode), _migration_snapshot(path))
            else:
                migration_states[str(path)] = os.readlink(path)

    assembled = sa.assemble_rules(repo_root)
    block_sha = sa._sha256_bytes(sa.render_managed_block(assembled).encode("utf-8"))

    # Preflight EVERY rule write and symlink parent before touching disk
    staged_writes: list[dict[str, Any]] = []
    for w in plan["writes"]:
        target = pathlib.Path(w["target"])
        sa._preflight_write_target(target, allow_create_parent=True)
        if w.get("error"):
            raise ValueError(f"Preflight failed for {target}: {w['error']}")
        current = target.read_bytes().decode("utf-8") if target.is_file() else None
        merged = sa.merge_managed_block(current, assembled)
        merged_bytes = merged.encode("utf-8")
        staged_writes.append({
            "harness": w["harness"],
            "target": target,
            "existed": bool(w["exists"]),
            "expected_before_sha": w.get("before_sha256"),
            "after_bytes": merged_bytes,
            "after_sha": sa._sha256_bytes(merged_bytes),
        })

    for sym in [*plan["create_symlinks"], *plan["update_symlinks"]]:
        p = pathlib.Path(sym["path"])
        anc = p.parent
        while not anc.exists() and anc != anc.parent:
            anc = anc.parent
        if not anc.is_dir() or not os.access(anc, os.W_OK):
            raise PermissionError(f"Symlink ancestor directory is not writable: {anc}")

    for sym in plan["remove_broken_symlinks"]:
        p = pathlib.Path(sym["path"])
        if not os.access(p.parent, os.W_OK):
            raise PermissionError(f"Symlink parent directory is not writable: {p.parent}")

    ownership = sa.load_ownership_manifest(own_path)
    # Check if ownership manifest needs recording for already-linked entries
    desired = _desired_symlinks(home, plan["harnesses"], repo_root, link_bin=link_bin)
    unmanaged_paths = set(plan["preexisting_unmanaged_links"])
    missing_ownership_links = [
        item
        for item in desired
        if item["path"] not in ownership.get("managed_symlinks", {})
        and item["path"] not in unmanaged_paths
    ]

    if (
        not staged_writes
        and not plan["create_symlinks"]
        and not plan["update_symlinks"]
        and not plan["remove_broken_symlinks"]
        and not missing_ownership_links
        and not migrations
    ):
        return {
            "timestamp": None,
            "manifest_path": None,
            "applied_files": 0,
            "created_symlinks": 0,
            "updated_symlinks": 0,
            "removed_symlinks": 0,
            "preexisting_unmanaged_links": plan["preexisting_unmanaged_links"],
            "drifted_managed_links": plan["drifted_managed_links"],
            "foreign_broken_symlinks": plan["foreign_broken_symlinks"],
            "opt_in_hooks": plan["opt_in_hooks"],
            "migrated_skills": 0,
        }

    # TOCTOU verification before backup/mutation
    for item in staged_writes:
        sa._verify_unchanged_before_write(item["target"], item["existed"], item["expected_before_sha"])
    for sym in plan["update_symlinks"]:
        p = pathlib.Path(sym["path"])
        if not p.is_symlink() or os.readlink(p) != sym["previous_target"]:
            raise RuntimeError(f"Symlink target changed between planning and mutation: {p}")
    for sym in plan["create_symlinks"]:
        p = pathlib.Path(sym["path"])
        if p.exists() or p.is_symlink():
            raise RuntimeError(f"Symlink path appeared between planning and mutation: {p}")

    ts, bdir, files_dir = sa._create_backup_dir(backup_root)
    manifest: dict[str, Any] = {
        "timestamp": ts,
        "home": str(home),
        "operation": "migrate" if migrate else "install",
        "status": "in_progress",
        "files": [],
        "symlinks": [],
        "directories": [],
        "ownership_backup": None,
    }
    if own_path.is_file():
        own_bak = files_dir / "ownership.json"
        own_mode = sa._create_private_backup_file(own_path, own_bak)
        manifest["ownership_backup"] = {
            "target": str(own_path),
            "existed": True,
            "backup_file": str(own_bak),
            "sha256_before": sa._sha256_file(own_path),
            "mode_before": own_mode,
        }
    else:
        manifest["ownership_backup"] = {
            "target": str(own_path),
            "existed": False,
        }

    for idx, item in enumerate(staged_writes):
        target = item["target"]
        rec: dict[str, Any] = {
            "target": str(target),
            "harness": item["harness"],
            "existed": item["existed"],
            "applied": False,
            "sha256_after": item["after_sha"],
        }
        if item["existed"]:
            backup_file = files_dir / f"{idx:03d}_{target.name}"
            orig_mode = sa._create_private_backup_file(target, backup_file)
            rec["backup_file"] = str(backup_file)
            rec["sha256_before"] = sa._sha256_file(target)
            rec["mode_before"] = orig_mode
        manifest["files"].append(rec)

    update_records: list[tuple[dict[str, Any], dict[str, str]]] = []
    for sym in plan["update_symlinks"]:
        srec = {
            "path": sym["path"],
            "before_target": sym["previous_target"],
            "after_target": sym["link_target"],
            "applied": False,
        }
        manifest["symlinks"].append(srec)
        update_records.append((srec, sym))

    create_records: list[tuple[dict[str, Any], dict[str, str]]] = []
    for sym in plan["create_symlinks"]:
        srec = {
            "path": sym["path"],
            "before_target": None,
            "after_target": sym["link_target"],
            "applied": False,
        }
        manifest["symlinks"].append(srec)
        create_records.append((srec, sym))

    remove_records: list[tuple[dict[str, Any], dict[str, str]]] = []
    for sym in plan["remove_broken_symlinks"]:
        srec = {
            "path": sym["path"],
            "before_target": sym["link_target"],
            "after_target": None,
            "applied": False,
        }
        manifest["symlinks"].append(srec)
        remove_records.append((srec, sym))

    migration_records = []
    desired_by_path = {item["path"]: item for item in desired}
    for idx, item in enumerate(migrations):
        path = pathlib.Path(item["path"])
        desired_item = desired_by_path[str(path)]
        _check_migration_ancestors(path, home)
        if item["type"] == "directory":
            state = (stat.S_IMODE(path.stat().st_mode), _migration_snapshot(path))
            if state != migration_states[str(path)]:
                raise RuntimeError(f"Migration target changed before backup: {path}")
            record = sa._create_private_backup_directory(path, bdir / f"directory-{idx:03d}")
            record["after_target"] = desired_item["link_target"]
            record["staged_directory"] = str(path.parent / f".agent-kit-migration-{uuid.uuid4().hex}")
            if not sa._directory_matches_backup(path, record) or state != (stat.S_IMODE(path.stat().st_mode), _migration_snapshot(path)):
                raise RuntimeError(f"Migration target changed during backup: {path}")
            manifest["directories"].append(record)
        else:
            before = migration_states[str(path)]
            if not path.is_symlink() or os.readlink(path) != before:
                raise RuntimeError(f"Migration target changed before backup: {path}")
            record = {"path": str(path), "before_target": before, "after_target": desired_item["link_target"], "applied": False}
            manifest["symlinks"].append(record)
        migration_records.append((record, desired_item, item["type"]))

    manifest_path = bdir / "manifest.json"
    sa._write_manifest(manifest_path, manifest)

    if migrate:
        checked = plan_migrate(home, repo_root=repo_root, only=only, ownership_path=ownership_path,
                               prune_managed_broken=prune_managed_broken, with_hooks=with_hooks, link_bin=link_bin)
        if checked["review_token"] != review_token:
            manifest["status"] = "rolled_back"
            sa._write_manifest(manifest_path, manifest)
            raise RuntimeError("Migration targets changed after preview; run --migrate --dry-run again")

    try:
        for record, item, kind in migration_records:
            path = pathlib.Path(item["path"])
            _check_migration_ancestors(path, home)
            if kind == "directory":
                if not sa._directory_matches_backup(path, record):
                    raise RuntimeError(f"Migration target changed before replacement: {path}")
                os.rename(path, record["staged_directory"])
                path.symlink_to(item["link_target"])
            else:
                if not path.is_symlink() or os.readlink(path) != record["before_target"]:
                    raise RuntimeError(f"Migration target changed before replacement: {path}")
                sa._atomic_symlink_replace(path, item["link_target"])
                record["applied"] = True
            sa._write_manifest(manifest_path, manifest)
            ownership["managed_symlinks"][item["path"]] = {
                "harness": item["harness"], "kind": "skill", "link_target": item["link_target"],
            }

        # 1. Write rule blocks
        for rec, item in zip(manifest["files"], staged_writes):
            target = item["target"]
            sa._preflight_write_target(target, allow_create_parent=True)
            sa._verify_unchanged_before_write(target, item["existed"], rec.get("sha256_before"))
            sa._atomic_write_bytes(target, item["after_bytes"])
            actual_after = sa._sha256_file(target)
            rec["applied"] = True
            rec["sha256_after"] = actual_after
            sa._write_manifest(manifest_path, manifest)

            prev_meta = ownership["managed_files"].get(str(target), {})
            ownership["managed_files"][str(target)] = {
                "harness": item["harness"],
                "created_by_agent_kit": prev_meta.get("created_by_agent_kit", not item["existed"]),
                "block_sha256": block_sha,
                "file_sha256": actual_after,
            }

        # 2. Update owned symlinks atomically
        updated_count = 0
        for srec, sym in update_records:
            p = pathlib.Path(sym["path"])
            if not p.is_symlink() or os.readlink(p) != sym["previous_target"]:
                raise RuntimeError(f"Symlink target changed before update: {p}")
            sa._atomic_symlink_replace(p, sym["link_target"])
            srec["applied"] = True
            sa._write_manifest(manifest_path, manifest)
            ownership["managed_symlinks"][sym["path"]] = {
                "harness": sym["harness"],
                "kind": sym["kind"],
                "link_target": sym["link_target"],
            }
            updated_count += 1

        # 3. Create new symlinks
        created_count = 0
        for srec, sym in create_records:
            p = pathlib.Path(sym["path"])
            p.parent.mkdir(parents=True, exist_ok=True)
            p.symlink_to(sym["link_target"])
            srec["applied"] = True
            sa._write_manifest(manifest_path, manifest)
            ownership["managed_symlinks"][sym["path"]] = {
                "harness": sym["harness"],
                "kind": sym["kind"],
                "link_target": sym["link_target"],
            }
            created_count += 1

        # 4. Prune explicitly requested managed broken symlinks and obsolete managed skill links
        removed_broken = 0
        for srec, sym in remove_records:
            p = pathlib.Path(sym["path"])
            if p.is_symlink() and (not p.exists() or sym.get("obsolete") == "true"):
                if os.readlink(p) == sym["link_target"]:
                    p.unlink()
                    removed_broken += 1
            srec["applied"] = True
            ownership["managed_symlinks"].pop(str(p), None)
            sa._write_manifest(manifest_path, manifest)

        # Ensure already-linked entries pointing to this repo are recorded in ownership
        for item in missing_ownership_links:
            p = pathlib.Path(item["path"])
            if p.is_symlink() and os.readlink(p) == item["link_target"]:
                ownership["managed_symlinks"][item["path"]] = {
                    "harness": item["harness"],
                    "kind": item["kind"],
                    "link_target": item["link_target"],
                }

        ownership["repo_root"] = str(repo_root.resolve())
        sa.save_ownership_manifest(own_path, ownership)

    except BaseException as exc:
        if migrate:
            try:
                rolled_back = sa.rollback_sync(backup_root, ts, recover=True)
            except BaseException as rollback_error:
                raise RuntimeError(f"Migration failed: {exc}; rollback failed: {rollback_error}; backup: {bdir}") from exc
            if rolled_back.get("skipped"):
                skipped = ", ".join(rolled_back["skipped"])
                raise RuntimeError(
                    f"Migration failed: {exc}; left concurrently modified targets: {skipped}; backup: {bdir}"
                ) from exc
        raise

    manifest["status"] = "completed"
    sa._write_manifest(manifest_path, manifest)
    retained_directories = []
    for record, _, kind in migration_records:
        if kind == "directory":
            staged = pathlib.Path(record["staged_directory"])
            try:
                if sa._directory_matches_backup(staged, record):
                    shutil.rmtree(staged)
                else:
                    retained_directories.append(str(staged))
            except OSError:
                retained_directories.append(str(staged))
    return {
        "timestamp": ts,
        "manifest_path": str(manifest_path),
        "applied_files": sum(1 for r in manifest["files"] if r.get("applied")),
        "created_symlinks": created_count,
        "updated_symlinks": updated_count,
        "removed_symlinks": removed_broken,
        "preexisting_unmanaged_links": plan["preexisting_unmanaged_links"],
        "drifted_managed_links": plan["drifted_managed_links"],
        "foreign_broken_symlinks": plan["foreign_broken_symlinks"],
        "opt_in_hooks": plan["opt_in_hooks"],
        "migrated_skills": len(migration_records),
        **({"retained_migration_directories": retained_directories} if retained_directories else {}),
    }


def apply_uninstall(
    home: pathlib.Path,
    backup_root: pathlib.Path,
    only: list[str] | None = None,
    ownership_path: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Uninstall managed rule blocks and owned symlinks (shared assets removed only when no harness remains)."""
    own_path = ownership_path or sa.default_ownership_path(home)
    res = sa.apply_uninstall(home, backup_root, only=only, ownership_path=own_path)
    if own_path.is_file():
        ownership = sa.load_ownership_manifest(own_path)
        if "integrations" in ownership:
            tc.forget_harnesses(ownership, sa.normalize_harnesses(only))
            sa.save_ownership_manifest(own_path, ownership)
    return res


def apply_with_tools(
    home: pathlib.Path,
    backup_root: pathlib.Path,
    only: list[str] | None = None,
    ownership_path: pathlib.Path | None = None,
    env: dict[str, str] | None = None,
    **core: Any,
) -> dict[str, Any]:
    """Run the Tokless provider phase, then the core agent-kit phase. Not one atomic transaction."""
    harnesses = sa.normalize_harnesses(only)
    own_path = ownership_path or sa.default_ownership_path(home)

    # Phase 0: refuse core collisions and provider gaps before anything writes.
    plan = plan_install(home, only=harnesses, ownership_path=own_path, **core)
    if plan["collisions"]:
        details = "; ".join(f"{c['path']} ({c['reason']})" for c in plan["collisions"])
        raise FileExistsError(f"Refusing install due to non-owned target collisions: {details}. Preview with --migrate --dry-run or move the existing target manually.")
    for w in plan["writes"]:
        if w.get("error"):
            raise ValueError(f"Preflight failed for {w['target']}: {w['error']}")
        sa._preflight_write_target(pathlib.Path(w["target"]), allow_create_parent=True)
    pre = tc.preflight(home, harnesses, env=env)
    if not pre["ready"]:
        raise RuntimeError("Toolchain preflight failed, nothing changed: " + "; ".join(pre["blockers"]))

    def record(provider_phase: str, agent_kit_phase: str) -> None:
        ownership = sa.load_ownership_manifest(own_path)
        tc.record_expectation(ownership, pre, provider_phase, agent_kit_phase)
        sa.save_ownership_manifest(own_path, ownership)

    # Phase 1: provider. A failure may leave partial provider changes; agent-kit never reverts them.
    code = tc.run_provider(pre, home, env=env)
    if code != 0:
        record("failed", "not-started")
        return {
            "mode": "apply",
            "status": "incomplete",
            "toolchain": {**pre, "provider_exit": code},
            "detail": (f"tokless exited {code}; its changes may be partial and agent-kit did not start. "
                       "Read the provider output above, run 'tokless doctor', then re-run this command."),
        }
    record("applied", "pending")

    # Phase 2: core. Re-planned inside apply_install against post-provider files.
    try:
        res = apply_install(home, backup_root, only=harnesses, ownership_path=own_path, **core)
    except Exception:
        record("applied", "failed")
        raise
    record("applied", "applied")

    # Phase 3: report observed configuration, not claimed success.
    verify = run_doctor(home, only=harnesses, ownership_path=own_path, env=env)
    return {
        **res,
        "status": verify["status"],
        "toolchain": {**pre, "provider_exit": code, "verification": verify.get("toolchain")},
    }


def run_doctor(
    home: pathlib.Path,
    repo_root: pathlib.Path = REPO_ROOT,
    only: list[str] | None = None,
    ownership_path: pathlib.Path | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Validate installed rule blocks, managed symlinks, contract resolvability, and checkout health."""
    harnesses = sa.normalize_harnesses(only)
    own_path = ownership_path or sa.default_ownership_path(home)
    checks: list[dict[str, str]] = []

    if not own_path.is_file():
        return {
            "status": "fail",
            "ownership_path": str(own_path),
            "checks": [
                {
                    "severity": "FAIL",
                    "check": "ownership-manifest",
                    "detail": f"Ownership manifest not found at {own_path}; run './install.sh --apply' first.",
                }
            ],
            "foreign_broken_symlinks": [],
        }

    try:
        ownership = sa.load_ownership_manifest(own_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return {
            "status": "fail",
            "ownership_path": str(own_path),
            "checks": [{"severity": "FAIL", "check": "ownership-manifest", "detail": str(exc)}],
            "foreign_broken_symlinks": [],
        }

    recorded_root = ownership.get("repo_root")
    current_root = str(repo_root.resolve())
    if recorded_root and recorded_root != current_root:
        bin_linked = any(
            meta.get("kind") == "bin" for meta in ownership.get("managed_symlinks", {}).values()
        )
        recovery_harnesses = sorted({
            meta.get("harness")
            for group in ("managed_files", "managed_symlinks")
            for meta in ownership.get(group, {}).values()
            if meta.get("harness") in sa.HARNESS_RULE_RELPATHS
        })
        reinstall = "./install.sh --apply"
        if bin_linked:
            reinstall += " --link-bin"
        if recovery_harnesses != sorted(sa.HARNESS_RULE_RELPATHS):
            for harness in recovery_harnesses:
                reinstall += f" --only {harness}"
        if ownership_path is not None:
            reinstall += f" --ownership-file {shlex.quote(str(ownership_path))}"
        reinstall += f" --home {shlex.quote(str(home))}"
        checks.append({
            "severity": "FAIL",
            "check": "checkout-moved",
            "detail": (
                f"checkout moved: run {reinstall} from the active checkout "
                f"(recorded repo root {recorded_root}, current repo root {current_root})."
            ),
        })

    # 1. Check managed rule blocks
    managed_files = ownership.get("managed_files", {})
    checked_managed_files = 0
    for raw_path, meta in sorted(managed_files.items()):
        harness = meta.get("harness", "")
        if harness and harness not in harnesses:
            continue
        checked_managed_files += 1
        p = pathlib.Path(raw_path)
        if not p.is_file() or p.is_symlink():
            checks.append({
                "severity": "FAIL",
                "check": "managed-rule-file",
                "detail": f"Managed rule file missing or symlinked: {p}. Re-run './install.sh --apply'.",
            })
            continue
        try:
            span = sa._locate_managed_block(p.read_bytes().decode("utf-8"))
        except ValueError as exc:
            checks.append({
                "severity": "FAIL",
                "check": "managed-rule-delimiters",
                "detail": f"{p}: {exc}",
            })
            continue
        if span is None:
            checks.append({
                "severity": "FAIL",
                "check": "managed-rule-block",
                "detail": f"Managed agent-kit block missing from {p}. Re-run './install.sh --apply'.",
            })
        else:
            checks.append({
                "severity": "PASS",
                "check": "managed-rule-block",
                "detail": f"{p} ({harness}) managed block intact.",
            })

    # 2. Check managed skill & asset symlinks (detects moved/deleted checkout or target drift)
    managed_links = ownership.get("managed_symlinks", {})
    checked_managed_links = 0
    checked_harness_links = 0
    broken_managed = 0
    for raw_path, meta in sorted(managed_links.items()):
        harness = meta.get("harness", "")
        if harness in sa.HARNESS_RULE_RELPATHS and harness not in harnesses:
            continue
        checked_managed_links += 1
        if harness in harnesses:
            checked_harness_links += 1
        p = pathlib.Path(raw_path)
        if not p.is_symlink():
            checks.append({
                "severity": "FAIL",
                "check": "managed-symlink",
                "detail": f"Managed symlink missing or replaced: {p}. Re-run './install.sh --apply'.",
            })
            broken_managed += 1
            continue
        actual_target = os.readlink(p)
        expected_target = meta.get("link_target")
        if not p.exists():
            checks.append({
                "severity": "FAIL",
                "check": "broken-managed-symlink",
                "detail": (
                    f"Managed symlink {p} -> {actual_target} is broken (checkout moved or deleted). "
                    "Re-run './install.sh --apply' from the active agent-kit checkout or './install.sh --uninstall'."
                ),
            })
            broken_managed += 1
            continue
        if expected_target is not None and actual_target != expected_target:
            checks.append({
                "severity": "FAIL",
                "check": "managed-symlink-drift",
                "detail": (
                    f"Managed symlink {p} points to {actual_target!r}, expected {expected_target!r}. "
                    "Restore the recorded target, or reconcile ownership, then re-run './install.sh --apply'."
                ),
            })
            broken_managed += 1
            continue
        if meta.get("kind") == "skill" and not (p / "SKILL.md").is_file():
            checks.append({
                "severity": "FAIL",
                "check": "skill-integrity",
                "detail": f"Managed skill link {p} does not contain SKILL.md.",
            })
            broken_managed += 1

    if only is not None and checked_managed_files == 0 and checked_harness_links == 0:
        checks.append({
            "severity": "FAIL",
            "check": "harness-not-installed",
            "detail": f"No managed files or skill links tracked for {', '.join(harnesses)}. Run './install.sh --apply'.",
        })

    if checked_managed_links > 0 and broken_managed == 0:
        checks.append({
            "severity": "PASS",
            "check": "managed-symlinks",
            "detail": f"All managed skill and shared asset symlinks resolve cleanly ({checked_managed_links} checked).",
        })

    # 3. Verify shared contracts and validator resolvability from any working directory
    assets_root = home / ".agents" / "agent-kit"
    required_assets = [
        assets_root / "contracts" / "WORKFLOW.md",
        assets_root / "contracts" / "PLAN-FORMAT.md",
        assets_root / "scripts" / "validate-workflow.py",
    ]
    missing_assets = [str(a) for a in required_assets if not a.is_file()]
    if missing_assets:
        checks.append({
            "severity": "FAIL",
            "check": "shared-contracts",
            "detail": f"Shared contracts/scripts not resolvable: {', '.join(missing_assets)}. Re-run './install.sh --apply'.",
        })
    else:
        checks.append({
            "severity": "PASS",
            "check": "shared-contracts",
            "detail": f"Shared contracts and scripts resolvable under {assets_root}.",
        })

    # 4. Warn if Codex also has duplicate skills in ~/.codex/skills alongside ~/.agents/skills
    codex_legacy = home / ".codex" / "skills"
    agents_skills = home / ".agents" / "skills"
    if codex_legacy.is_dir() and agents_skills.is_dir():
        dup_names = sorted(
            {p.name for p in codex_legacy.iterdir()} & {p.name for p in agents_skills.iterdir()}
        )
        if dup_names:
            checks.append({
                "severity": "WARN",
                "check": "duplicate-skill-discovery",
                "detail": f"Skills present in both ~/.agents/skills and ~/.codex/skills: {', '.join(dup_names)}",
            })

    # 5. Report foreign broken symlinks without deleting
    _, foreign_broken = sa._scan_broken_symlinks(home, harnesses, ownership)
    if foreign_broken:
        checks.append({
            "severity": "WARN",
            "check": "foreign-broken-symlinks",
            "detail": f"Foreign broken symlinks detected (left untouched): {', '.join(x['path'] for x in foreign_broken)}",
        })

    # 6. Recorded --with-tools expectations: static evidence only, never repaired
    toolchain = tc.doctor(home, ownership, harnesses, env=env)
    severities = {c["severity"] for c in checks + (toolchain["checks"] if toolchain else [])}
    result = {
        "status": "fail" if "FAIL" in severities else "incomplete" if "UNVERIFIED" in severities else "ok",
        "ownership_path": str(own_path),
        "repo_root": ownership.get("repo_root"),
        "checks": checks,
        "foreign_broken_symlinks": foreign_broken,
    }
    if toolchain:
        result["toolchain"] = toolchain
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Reversible agent-kit installer (dry-run by default).")
    parser.add_argument("--home", type=pathlib.Path, default=pathlib.Path.home())
    parser.add_argument("--backup-root", type=pathlib.Path, help="Backup directory (default: <home>/.agents/backups)")
    parser.add_argument("--ownership-file", type=pathlib.Path, help="Ownership manifest path")
    parser.add_argument("--only", action="append", default=[], help="Limit to harness(es): claude-code, codex, opencode")
    parser.add_argument("--with-hooks", action="store_true", help="Report opt-in guardrail hook snippets without auto-editing configs")
    parser.add_argument("--prune-managed-broken", action="store_true", help="Remove broken symlinks owned by agent-kit")
    parser.add_argument("--full-diff", action="store_true", help="Include surrounding lines in dry-run diffs")
    parser.add_argument(
        "--link-bin",
        action="store_true",
        help="Create an owned symlink at <home>/.local/bin/agent-kit (default: off)",
    )
    parser.add_argument("--force", action="store_true", help="Allow --rollback to overwrite post-install edits")
    parser.add_argument("--migrate", action="store_true", help="Preview or replace colliding skill installations with a backup")
    parser.add_argument("--review-token", help="Token returned by --migrate --dry-run")
    parser.add_argument(
        "--with-tools",
        action="store_true",
        help="Also add RTK, ProjectMem, Context-Mode and CodeGraph through an installed tokless",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Preview install plan without modifying disk (default)")
    mode.add_argument("--apply", action="store_true", help="Install managed rule blocks, skill links, and shared contracts")
    mode.add_argument("--doctor", action="store_true", help="Validate installed state and checkout health")
    mode.add_argument("--uninstall", action="store_true", help="Remove managed rule blocks and owned symlinks")
    mode.add_argument("--rollback", metavar="TIMESTAMP", help="Restore exact prior state from backup timestamp")
    args = parser.parse_args(argv)

    backup_root = args.backup_root or (args.home / ".agents" / "backups")
    only = args.only or None

    try:
        if args.migrate and (args.rollback or args.doctor or args.uninstall):
            raise ValueError("--migrate requires --dry-run or --apply")
        if args.review_token and (not args.migrate or not args.apply):
            raise ValueError("--review-token requires --migrate --apply")
        if args.with_tools and (args.migrate or args.rollback or args.doctor or args.uninstall):
            raise ValueError("--with-tools requires a plain --dry-run or --apply install")
        if args.rollback:
            res = sa.rollback_sync(backup_root, args.rollback, force=args.force)
            print(json.dumps(res, indent=2))
            return 0
        if args.doctor:
            res = run_doctor(args.home, only=only, ownership_path=args.ownership_file)
            print(json.dumps(res, indent=2))
            return 0 if res["status"] == "ok" else 1
        if args.uninstall:
            res = apply_uninstall(args.home, backup_root, only=only, ownership_path=args.ownership_file)
            print(json.dumps(res, indent=2))
            return 0
        if args.apply and args.with_tools:
            res = apply_with_tools(
                args.home,
                backup_root,
                only=only,
                ownership_path=args.ownership_file,
                prune_managed_broken=args.prune_managed_broken,
                with_hooks=args.with_hooks,
                link_bin=args.link_bin,
            )
            print(json.dumps(res, indent=2))
            return 0 if res["status"] == "ok" else 1
        if args.apply:
            res = apply_install(
                args.home,
                backup_root,
                only=only,
                ownership_path=args.ownership_file,
                prune_managed_broken=args.prune_managed_broken,
                with_hooks=args.with_hooks,
                link_bin=args.link_bin,
                migrate=args.migrate,
                review_token=args.review_token,
            )
            print(json.dumps(res, indent=2))
            return 0

        planner = plan_migrate if args.migrate else plan_install
        plan = planner(
            args.home,
            only=only,
            ownership_path=args.ownership_file,
            prune_managed_broken=args.prune_managed_broken,
            with_hooks=args.with_hooks,
            full_diff=args.full_diff,
            link_bin=args.link_bin,
        )
        if args.with_tools:
            # Preview never invokes the provider: its own dry-run is not proven inert.
            pre = tc.preflight(args.home, plan["harnesses"])
            print(json.dumps({"mode": "dry-run", **plan, "toolchain": pre}, indent=2))
            return 0 if pre["ready"] else 1
        print(json.dumps({"mode": "dry-run", **plan}, indent=2))
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
