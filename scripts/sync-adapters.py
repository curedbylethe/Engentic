#!/usr/bin/env python3
"""Reversible, dry-run-by-default adapter sync tool with managed blocks, ownership tracking,
SHA-256 backups, and rollback.

Defaults to --dry-run (modifies zero files). Applying changes to live global harness
configs requires explicit --apply invocation, preflights every target before writing,
preserves all user-owned content outside delimited agent-kit blocks, tracks managed
ownership in an ownership manifest, leaves foreign symlinks untouched, checks for
concurrent changes between planning and mutation, persists a full recovery manifest
before any live write, writes via atomic temp-file replacement preserving permissions,
and reconciles interrupted entries by SHA-256 during --rollback while refusing to
overwrite post-sync edits unless --force is passed.
"""

from __future__ import annotations

import argparse
import datetime
import difflib
import errno
import hashlib
import json
import os
import pathlib
import re
import shutil
import stat
import sys
import tempfile
import uuid
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent

MANAGED_START = "<!-- agent-kit:managed-rules:start -->"
MANAGED_END = "<!-- agent-kit:managed-rules:end -->"
OWNERSHIP_SCHEMA_VERSION = 1

HARNESS_ALIASES = {
    "claude": "claude-code",
    "claude-code": "claude-code",
    "codex": "codex",
    "opencode": "opencode",
}

HARNESS_RULE_RELPATHS: dict[str, tuple[str, ...]] = {
    "claude-code": (".claude", "CLAUDE.md"),
    "codex": (".codex", "AGENTS.md"),
    "opencode": (".config", "opencode", "AGENTS.md"),
}

HARNESS_SKILL_SCAN_RELPATHS: dict[str, tuple[str, ...]] = {
    "claude-code": (".claude", "skills"),
    "codex": (".agents", "skills"),
    "opencode": (".config", "opencode", "skills"),
}


def normalize_harnesses(only: list[str] | None) -> list[str]:
    if not only:
        return list(HARNESS_RULE_RELPATHS.keys())
    selected: list[str] = []
    for raw in only:
        key = HARNESS_ALIASES.get(raw.strip().lower())
        if not key:
            supported = ", ".join(sorted(HARNESS_RULE_RELPATHS.keys()))
            raise ValueError(f"Unsupported harness {raw!r}; expected one of: {supported}")
        if key not in selected:
            selected.append(key)
    return selected


def default_ownership_path(home: pathlib.Path) -> pathlib.Path:
    return home / ".agents" / "agent-kit-ownership.json"


def _sha256_file(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _chmod_best_effort(path: pathlib.Path, mode: int) -> None:
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def _create_private_backup_file(src: pathlib.Path, dst: pathlib.Path) -> int:
    """Copy src bytes into a newly created owner-only (0600) backup file; return src permission bits."""
    orig_mode = stat.S_IMODE(src.stat().st_mode)
    data = src.read_bytes()
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(dst, flags, 0o600)
    try:
        try:
            os.fchmod(fd, 0o600)
        except (AttributeError, OSError):
            pass
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        _chmod_best_effort(dst, 0o600)
    except BaseException:
        if dst.exists() or dst.is_symlink():
            try:
                dst.unlink()
            except OSError:
                pass
        raise
    return orig_mode


def _atomic_write_bytes(
    target: pathlib.Path,
    data: bytes,
    mode_source: pathlib.Path | None = None,
    mode: int | None = None,
) -> None:
    """Atomically write bytes to target using a sibling temp file and os.replace."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    tmp_path = pathlib.Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        if mode is not None:
            _chmod_best_effort(tmp_path, stat.S_IMODE(mode))
        elif mode_source is not None and mode_source.is_file():
            shutil.copystat(mode_source, tmp_path)
        elif target.is_file() and not target.is_symlink():
            shutil.copystat(target, tmp_path)
        os.replace(tmp_path, target)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _is_real_dir(path: pathlib.Path) -> bool:
    """Return True only for an actual directory, never for a symlink pointing to a directory."""
    return path.is_dir() and not path.is_symlink()


def _replace_directory(source: pathlib.Path, target: pathlib.Path) -> None:
    """Replace a directory entry, including a symlink entry."""
    try:
        os.replace(source, target)
    except OSError as exc:
        # macOS rejects rename of a directory over a symlink with ENOTDIR.
        # shortcut: rename the symlink aside so a failed second replace can put it back;
        # upgrade when the platform supports an atomic swap.
        if exc.errno != errno.ENOTDIR or not target.is_symlink():
            raise
        aside = target.with_name(f".{target.name}.agent-kit-replace-{uuid.uuid4().hex}")
        os.rename(target, aside)
        try:
            os.replace(source, target)
        except BaseException:
            os.rename(aside, target)
            raise
        aside.unlink()


def _create_private_backup_directory(target: pathlib.Path, backup: pathlib.Path) -> dict[str, Any]:
    """Copy a directory without following links and preserve its entry metadata."""
    entries: list[dict[str, Any]] = []
    flags = os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_NOFOLLOW", 0)
    root_fd = os.open(target, flags)
    try:
        backup.mkdir(mode=0o700)
        os.chmod(backup, 0o700)

        def copy_dir(fd: int, relative: pathlib.Path) -> None:
            for name in sorted(os.listdir(fd)):
                path = relative / name
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                mode = stat.S_IMODE(info.st_mode)
                dest = backup / path
                rec: dict[str, Any] = {"path": str(path), "mode": mode}
                if stat.S_ISDIR(info.st_mode):
                    child = os.open(name, flags, dir_fd=fd)
                    try:
                        current = os.fstat(child)
                        if (current.st_dev, current.st_ino) != (info.st_dev, info.st_ino):
                            raise OSError(f"Backup source changed: {target / path}")
                        dest.mkdir(mode=0o700)
                        os.chmod(dest, 0o700)
                        rec["type"] = "directory"
                        entries.append(rec)
                        copy_dir(child, path)
                    finally:
                        os.close(child)
                elif stat.S_ISREG(info.st_mode):
                    source = os.open(name, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0), dir_fd=fd)
                    try:
                        current = os.fstat(source)
                        if not stat.S_ISREG(current.st_mode) or (current.st_dev, current.st_ino) != (info.st_dev, info.st_ino):
                            raise OSError(f"Backup source changed type: {target / path}")
                        out = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
                        with os.fdopen(out, "wb") as writer, os.fdopen(source, "rb", closefd=False) as reader:
                            os.fchmod(writer.fileno(), 0o600)
                            shutil.copyfileobj(reader, writer)
                            writer.flush()
                            os.fsync(writer.fileno())
                    finally:
                        os.close(source)
                    rec["type"] = "file"
                    rec["sha256"] = _sha256_file(dest)
                    entries.append(rec)
                elif stat.S_ISLNK(info.st_mode):
                    rec.update(type="symlink", link_target=os.readlink(name, dir_fd=fd))
                    os.symlink(rec["link_target"], dest)
                    entries.append(rec)
                else:
                    raise OSError(f"Unsupported backup entry: {target / path}")

        copy_dir(root_fd, pathlib.Path())
        return {"target": str(target), "backup_dir": str(backup),
                "mode_before": stat.S_IMODE(os.fstat(root_fd).st_mode), "entries": entries}
    finally:
        os.close(root_fd)


def _restore_backup_directory(rec: dict[str, Any]) -> None:
    """Stage a complete directory before replacing the current target."""
    target = pathlib.Path(rec["target"])
    backup = pathlib.Path(rec["backup_dir"])
    staged_path = rec.get("staged_directory")
    if staged_path:
        original = pathlib.Path(staged_path)
        if _directory_matches_backup(original, rec) and (target.is_symlink() or not target.exists()):
            _replace_directory(original, target)
            return
    stage = pathlib.Path(tempfile.mkdtemp(prefix=f".{target.name}.", dir=target.parent))
    try:
        for item in rec["entries"]:
            relative = pathlib.Path(item["path"])
            if relative.is_absolute() or ".." in relative.parts or not relative.parts:
                raise ValueError(f"Invalid backup entry: {relative}")
            dest = stage / relative
            if item["type"] == "directory":
                dest.mkdir(mode=0o700)
            elif item["type"] == "file":
                fd = os.open(backup / relative, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
                with os.fdopen(fd, "rb") as source, dest.open("xb") as out:
                    shutil.copyfileobj(source, out)
                    out.flush()
                    os.fsync(out.fileno())
                os.chmod(dest, item["mode"])
            elif item["type"] == "symlink":
                os.symlink(item["link_target"], dest)
            else:
                raise ValueError(f"Invalid backup entry type: {item['type']}")
        for item in reversed(rec["entries"]):
            if item["type"] == "directory":
                os.chmod(stage / item["path"], item["mode"])
        os.chmod(stage, rec["mode_before"])
        if _is_real_dir(target):
            shutil.rmtree(target)
        elif target.is_file() and not target.is_symlink():
            target.unlink()
        _replace_directory(stage, target)
    finally:
        if stage.exists():
            os.chmod(stage, 0o700)
            for root, dirs, _ in os.walk(stage, followlinks=False):
                for name in dirs:
                    child = pathlib.Path(root) / name
                    if not child.is_symlink():
                        os.chmod(child, 0o700)
            shutil.rmtree(stage)


def _directory_matches_backup(target: pathlib.Path, rec: dict[str, Any]) -> bool:
    expected = {entry["path"]: entry for entry in rec["entries"]}
    found: set[str] = set()
    flags = os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_NOFOLLOW", 0)

    def scan(fd: int, relative: pathlib.Path) -> bool:
        for name in os.listdir(fd):
            rel = relative / name
            key = str(rel)
            item = expected.get(key)
            if item is None:
                return False
            found.add(key)
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if item["type"] == "symlink":
                if not stat.S_ISLNK(info.st_mode) or os.readlink(name, dir_fd=fd) != item["link_target"]:
                    return False
                continue
            if stat.S_IMODE(info.st_mode) != item["mode"]:
                return False
            if item["type"] == "directory" and stat.S_ISDIR(info.st_mode):
                child = os.open(name, flags, dir_fd=fd)
                try:
                    current = os.fstat(child)
                    if (current.st_dev, current.st_ino) != (info.st_dev, info.st_ino) or not scan(child, rel):
                        return False
                finally:
                    os.close(child)
            elif item["type"] == "file" and stat.S_ISREG(info.st_mode):
                child = os.open(name, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0), dir_fd=fd)
                try:
                    current = os.fstat(child)
                    if not stat.S_ISREG(current.st_mode) or (current.st_dev, current.st_ino) != (info.st_dev, info.st_ino):
                        return False
                    with os.fdopen(child, "rb", closefd=False) as reader:
                        digest = hashlib.file_digest(reader, "sha256").hexdigest()
                    if digest != item["sha256"] or os.fstat(child).st_mtime_ns != current.st_mtime_ns:
                        return False
                finally:
                    os.close(child)
            else:
                return False
        return True

    try:
        fd = os.open(target, flags)
        try:
            return (stat.S_IMODE(os.fstat(fd).st_mode) == rec["mode_before"]
                    and scan(fd, pathlib.Path()) and found == set(expected))
        finally:
            os.close(fd)
    except OSError:
        return False


def _atomic_symlink_replace(target: pathlib.Path, link_target: str) -> None:
    """Atomically create or replace a symlink using a sibling temp symlink and os.replace."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.parent / f".{target.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        os.symlink(link_target, tmp_path)
        os.replace(tmp_path, target)
    except BaseException:
        if tmp_path.is_symlink() or tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _should_include_shared_symlinks(
    ownership: dict[str, Any],
    selected_harnesses: list[str],
    only: list[str] | None,
) -> bool:
    """Include harness=='shared' symlinks only on full uninstall or when removing the last installed harness."""
    if only is None:
        return True
    installed_harnesses = {
        meta.get("harness")
        for meta in ownership.get("managed_files", {}).values()
        if meta.get("harness") in HARNESS_RULE_RELPATHS
    } | {
        meta.get("harness")
        for meta in ownership.get("managed_symlinks", {}).values()
        if meta.get("harness") in HARNESS_RULE_RELPATHS
    }
    return not (installed_harnesses - set(selected_harnesses))


def assemble_rules(repo_root: pathlib.Path = REPO_ROOT) -> str:
    parts = []
    for name in ("core.md", "style.md", "tools.md"):
        p = repo_root / "rules" / name
        if p.is_file():
            parts.append(p.read_text(encoding="utf-8").strip())
    return "\n\n".join(parts) + "\n"


def render_managed_block(assembled_rules: str) -> str:
    body = assembled_rules.strip()
    return f"{MANAGED_START}\n{body}\n{MANAGED_END}"


def _first_line_ending(text: str) -> str:
    match = re.search(r"\r\n?|\n", text)
    return match[0] if match else "\n"


def _locate_managed_block(text: str) -> tuple[int, int] | None:
    """Return (start_offset, end_offset) of the managed block or None if absent.

    Raises ValueError on duplicate, unclosed, reversed, or inline/malformed markers.
    """
    start_count = text.count(MANAGED_START)
    end_count = text.count(MANAGED_END)
    if start_count == 0 and end_count == 0:
        return None
    if start_count != 1 or end_count != 1:
        raise ValueError(
            f"Malformed or duplicate agent-kit delimiters (start={start_count}, end={end_count})"
        )

    lines = text.splitlines(keepends=True)
    start_line_idx: int | None = None
    end_line_idx: int | None = None
    offsets: list[tuple[int, int]] = []
    pos = 0
    for idx, line in enumerate(lines):
        next_pos = pos + len(line)
        offsets.append((pos, next_pos))
        stripped = line.strip()
        if MANAGED_START in line:
            if stripped != MANAGED_START:
                raise ValueError("Malformed agent-kit start delimiter: must occupy its own line")
            start_line_idx = idx
        if MANAGED_END in line:
            if stripped != MANAGED_END:
                raise ValueError("Malformed agent-kit end delimiter: must occupy its own line")
            end_line_idx = idx
        pos = next_pos

    if start_line_idx is None or end_line_idx is None or start_line_idx >= end_line_idx:
        raise ValueError("Malformed agent-kit delimiters: end delimiter precedes start delimiter")

    start_off = offsets[start_line_idx][0]
    end_line = lines[end_line_idx]
    end_off = offsets[end_line_idx][1]
    if end_line.endswith("\r\n"):
        end_off -= 2
    elif end_line.endswith(("\r", "\n")):
        end_off -= 1
    return (start_off, end_off)


def merge_managed_block(existing: str | None, assembled_rules: str) -> str:
    """Insert or replace only the delimited agent-kit block, preserving all outside text."""
    block = render_managed_block(assembled_rules)
    if existing is None or existing == "":
        return block + "\n"

    span = _locate_managed_block(existing)
    start_off, end_off = span or (0, len(existing))
    line_ending = _first_line_ending(existing[start_off:end_off])
    block = block.replace("\n", line_ending)
    if span is not None:
        return existing[:start_off] + block + existing[end_off:]

    if existing.endswith(line_ending * 2):
        sep = ""
    elif existing.endswith(line_ending):
        sep = line_ending
    else:
        sep = line_ending * 2
    return existing + sep + block + line_ending


def strip_managed_block(existing: str) -> tuple[str, bool]:
    """Remove only the delimited agent-kit block, preserving user content outside it."""
    span = _locate_managed_block(existing)
    if span is None:
        return existing, False
    start_off, end_off = span
    before = existing[:start_off]
    after = existing[end_off:]
    if after.startswith("\r\n"):
        after = after[2:]
    elif after.startswith(("\r", "\n")):
        after = after[1:]

    if after or not before.strip():
        return before + after, True

    # An appended block and its separator share the trailing blank lines.
    prefix = before.rstrip("\r\n")
    return prefix + _first_line_ending(before[len(prefix):]), True


def build_unified_diff(target: pathlib.Path, before: str, after: str, full_diff: bool = False) -> str:
    """Build unified diff. Defaults to 0 context lines so unrelated user lines are not printed."""
    context = 3 if full_diff else 0
    lines = list(
        difflib.unified_diff(
            before.splitlines(keepends=True),
            after.splitlines(keepends=True),
            fromfile=f"a/{target.name}",
            tofile=f"b/{target.name}",
            n=context,
        )
    )
    return "".join(lines)


class NewerOwnershipManifestError(ValueError):
    """The ownership manifest requires a newer agent-kit checkout."""


def load_ownership_manifest(path: pathlib.Path) -> dict[str, Any]:
    if not path.is_file():
        return {
            "version": OWNERSHIP_SCHEMA_VERSION,
            "repo_root": str(REPO_ROOT),
            "managed_files": {},
            "managed_symlinks": {},
        }
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Invalid ownership manifest (expected JSON object): {path}")
    version = data.setdefault("version", OWNERSHIP_SCHEMA_VERSION)
    if isinstance(version, (int, float)) and version > OWNERSHIP_SCHEMA_VERSION:
        raise NewerOwnershipManifestError(
            f"Ownership manifest {path} uses version {version}, but this checkout supports "
            f"version {OWNERSHIP_SCHEMA_VERSION}. Use a newer agent-kit checkout."
        )
    data.setdefault("managed_files", {})
    data.setdefault("managed_symlinks", {})
    return data


def save_ownership_manifest(path: pathlib.Path, manifest: dict[str, Any]) -> None:
    _atomic_write_bytes(path, (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8"), mode=0o600)


def _preflight_write_target(target: pathlib.Path, allow_create_parent: bool = False) -> None:
    if target.is_symlink():
        raise OSError(f"Refusing to overwrite symlinked rule target: {target} -> {os.readlink(target)}")
    if target.is_dir():
        raise IsADirectoryError(f"Sync target is a directory, not a file: {target}")
    if target.exists() and not target.is_file():
        raise OSError(f"Sync target is not a regular file: {target}")
    if not target.parent.is_dir():
        if not allow_create_parent:
            raise FileNotFoundError(f"Target parent directory does not exist: {target.parent}")
        # Walk up to nearest existing ancestor and verify writability
        anc = target.parent
        while not anc.exists() and anc != anc.parent:
            anc = anc.parent
        if not anc.is_dir() or not os.access(anc, os.W_OK):
            raise PermissionError(f"Target ancestor directory is not writable: {anc}")
        return
    if not os.access(target.parent, os.W_OK):
        raise PermissionError(f"Target parent directory is not writable: {target.parent}")
    if target.exists() and not os.access(target, os.W_OK):
        raise PermissionError(f"Sync target is not writable: {target}")


def _scan_broken_symlinks(
    home: pathlib.Path,
    harnesses: list[str],
    ownership: dict[str, Any],
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Return (managed_broken, foreign_broken) across selected harnesses and ownership records."""
    owned_links: dict[str, dict[str, Any]] = ownership.get("managed_symlinks", {})
    managed_broken: list[dict[str, str]] = []
    foreign_broken: list[dict[str, str]] = []
    seen_paths: set[str] = set()

    # Check owned symlinks first (scoped by harness if harness recorded)
    for raw_path, meta in sorted(owned_links.items()):
        harness = meta.get("harness")
        if harness and harness in HARNESS_RULE_RELPATHS and harness not in harnesses:
            continue
        p = pathlib.Path(raw_path)
        seen_paths.add(str(p))
        if p.is_symlink() and not p.exists():
            managed_broken.append({
                "path": str(p),
                "link_target": os.readlink(p),
                "owned": "true",
            })

    # Scan harness skill directories for any additional broken symlinks (report foreign only)
    for harness in harnesses:
        rel = HARNESS_SKILL_SCAN_RELPATHS.get(harness)
        if not rel:
            continue
        skills_dir = home.joinpath(*rel)
        if not skills_dir.is_dir():
            continue
        for entry in sorted(skills_dir.iterdir()):
            key = str(entry)
            if key in seen_paths:
                continue
            if entry.is_symlink() and not entry.exists():
                seen_paths.add(key)
                rec = {
                    "path": key,
                    "link_target": os.readlink(entry),
                    "harness": harness,
                }
                if key in owned_links:
                    managed_broken.append(rec)
                else:
                    foreign_broken.append(rec)

    return managed_broken, foreign_broken


def plan_sync(
    home: pathlib.Path,
    repo_root: pathlib.Path = REPO_ROOT,
    only: list[str] | None = None,
    ownership_path: pathlib.Path | None = None,
    prune_managed_broken: bool = False,
    full_diff: bool = False,
    create_missing_parents: bool = False,
) -> dict[str, Any]:
    """Compute exact delimited-block file writes and broken-symlink findings without mutating disk."""
    harnesses = normalize_harnesses(only)
    assembled = assemble_rules(repo_root)
    block = render_managed_block(assembled)
    own_path = ownership_path or default_ownership_path(home)
    ownership = load_ownership_manifest(own_path)

    writes: list[dict[str, Any]] = []
    for harness in harnesses:
        t = home.joinpath(*HARNESS_RULE_RELPATHS[harness])
        if not t.parent.exists() and not create_missing_parents:
            continue
        if t.is_symlink():
            writes.append({
                "harness": harness,
                "target": str(t),
                "exists": t.exists(),
                "symlink_target": os.readlink(t),
                "error": "target is a symlink",
                "before_bytes": t.stat().st_size if t.is_file() else 0,
                "after_bytes": len(block.encode("utf-8")) + 1,
            })
            continue
        if t.is_dir():
            writes.append({
                "harness": harness,
                "target": str(t),
                "exists": True,
                "error": "target is a directory",
                "before_bytes": 0,
                "after_bytes": len(block.encode("utf-8")) + 1,
            })
            continue

        current = t.read_bytes().decode("utf-8") if t.is_file() else None
        try:
            merged = merge_managed_block(current, assembled)
        except ValueError as exc:
            writes.append({
                "harness": harness,
                "target": str(t),
                "exists": t.is_file(),
                "error": str(exc),
                "before_bytes": len(current.encode("utf-8")) if current is not None else 0,
                "after_bytes": 0,
            })
            continue

        if current != merged:
            before_str = current or ""
            before_bytes = before_str.encode("utf-8")
            after_bytes = merged.encode("utf-8")
            writes.append({
                "harness": harness,
                "target": str(t),
                "exists": t.is_file(),
                "before_bytes": len(before_bytes),
                "after_bytes": len(after_bytes),
                "before_sha256": _sha256_bytes(before_bytes) if t.is_file() else None,
                "after_sha256": _sha256_bytes(after_bytes),
                "diff": build_unified_diff(t, before_str, merged, full_diff=full_diff),
            })

    managed_broken, foreign_broken = _scan_broken_symlinks(home, harnesses, ownership)
    remove_broken = list(managed_broken) if prune_managed_broken else []

    return {
        "harnesses": harnesses,
        "assembled_rules_bytes": len(assembled.encode("utf-8")),
        "managed_block_bytes": len(block.encode("utf-8")),
        "ownership_path": str(own_path),
        "writes": writes,
        "remove_broken_symlinks": remove_broken,
        "managed_broken_symlinks": managed_broken,
        "foreign_broken_symlinks": foreign_broken,
        "retained_for_unrelated_projects": ["frontend-design"],
    }


def _write_manifest(manifest_path: pathlib.Path, manifest: dict[str, Any]) -> None:
    _atomic_write_bytes(manifest_path, (json.dumps(manifest, indent=2) + "\n").encode("utf-8"), mode=0o600)


def _create_backup_dir(backup_root: pathlib.Path) -> tuple[str, pathlib.Path, pathlib.Path]:
    base_ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    ts = base_ts
    bdir = backup_root / ts
    backup_root.mkdir(parents=True, exist_ok=True)
    _chmod_best_effort(backup_root, 0o700)
    suffix = 0
    while True:
        try:
            bdir.mkdir(mode=0o700, exist_ok=False)
            _chmod_best_effort(bdir, 0o700)
            break
        except FileExistsError:
            suffix += 1
            ts = f"{base_ts}_{suffix}"
            bdir = backup_root / ts
    files_dir = bdir / "files"
    files_dir.mkdir(mode=0o700, exist_ok=False)
    _chmod_best_effort(files_dir, 0o700)
    return ts, bdir, files_dir


def _verify_unchanged_before_write(target: pathlib.Path, existed: bool, expected_before_sha: str | None) -> None:
    if existed:
        if not target.is_file() or target.is_symlink():
            raise RuntimeError(f"Target changed between planning and mutation (no longer a regular file): {target}")
        if _sha256_file(target) != expected_before_sha:
            raise RuntimeError(f"Target changed between planning and mutation: {target}")
    else:
        if target.exists() or target.is_symlink():
            raise RuntimeError(f"Target appeared between planning and mutation: {target}")


def apply_sync(
    home: pathlib.Path,
    backup_root: pathlib.Path,
    repo_root: pathlib.Path = REPO_ROOT,
    only: list[str] | None = None,
    ownership_path: pathlib.Path | None = None,
    prune_managed_broken: bool = False,
    create_missing_parents: bool = False,
    planned_writes_override: dict[str, str | None] | None = None,
) -> dict[str, Any]:
    own_path = ownership_path or default_ownership_path(home)
    plan = plan_sync(
        home,
        repo_root=repo_root,
        only=only,
        ownership_path=own_path,
        prune_managed_broken=prune_managed_broken,
        create_missing_parents=create_missing_parents,
    )
    assembled = assemble_rules(repo_root)
    block_sha = _sha256_bytes(render_managed_block(assembled).encode("utf-8"))

    # Preflight EVERY target, delimiter validity, and symlink parent before touching disk.
    staged_writes: list[dict[str, Any]] = []
    for w in plan["writes"]:
        target = pathlib.Path(w["target"])
        _preflight_write_target(target, allow_create_parent=create_missing_parents)
        if w.get("error"):
            raise ValueError(f"Preflight failed for {target}: {w['error']}")
        current = target.read_bytes().decode("utf-8") if target.is_file() else None
        merged = merge_managed_block(current, assembled)
        merged_bytes = merged.encode("utf-8")
        expected_before = (
            planned_writes_override[str(target)]
            if planned_writes_override is not None and str(target) in planned_writes_override
            else w.get("before_sha256")
        )
        staged_writes.append({
            "harness": w["harness"],
            "target": target,
            "existed": bool(w["exists"]),
            "expected_before_sha": expected_before,
            "after_bytes": merged_bytes,
            "after_sha": _sha256_bytes(merged_bytes),
        })

    for sym in plan["remove_broken_symlinks"]:
        p = pathlib.Path(sym["path"])
        if not os.access(p.parent, os.W_OK):
            raise PermissionError(f"Symlink parent directory is not writable: {p.parent}")

    if not staged_writes and not plan["remove_broken_symlinks"]:
        return {
            "timestamp": None,
            "manifest_path": None,
            "applied_files": 0,
            "removed_symlinks": 0,
            "foreign_broken_symlinks": plan["foreign_broken_symlinks"],
            "managed_broken_symlinks": plan["managed_broken_symlinks"],
        }

    # Verify TOCTOU before creating backup or writing anything
    for item in staged_writes:
        _verify_unchanged_before_write(item["target"], item["existed"], item["expected_before_sha"])

    ownership = load_ownership_manifest(own_path)
    ts, bdir, files_dir = _create_backup_dir(backup_root)

    manifest: dict[str, Any] = {
        "timestamp": ts,
        "home": str(home),
        "operation": "sync",
        "status": "in_progress",
        "files": [],
        "symlinks": [],
        "ownership_backup": None,
    }

    # Back up ownership manifest if present so rollback restores ownership state too
    if own_path.is_file():
        own_bak = files_dir / "ownership.json"
        own_mode = _create_private_backup_file(own_path, own_bak)
        manifest["ownership_backup"] = {
            "target": str(own_path),
            "existed": True,
            "backup_file": str(own_bak),
            "sha256_before": _sha256_file(own_path),
            "mode_before": own_mode,
        }
    else:
        manifest["ownership_backup"] = {
            "target": str(own_path),
            "existed": False,
        }

    # Stage all file backups and planned symlink removals BEFORE mutating any live target.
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
            orig_mode = _create_private_backup_file(target, backup_file)
            rec["backup_file"] = str(backup_file)
            rec["sha256_before"] = _sha256_file(target)
            rec["mode_before"] = orig_mode
        manifest["files"].append(rec)

    for sym in plan["remove_broken_symlinks"]:
        manifest["symlinks"].append({
            "path": sym["path"],
            "before_target": sym["link_target"],
            "after_target": None,
            "applied": False,
        })

    manifest_path = bdir / "manifest.json"
    _write_manifest(manifest_path, manifest)

    for rec, item in zip(manifest["files"], staged_writes):
        target = item["target"]
        _preflight_write_target(target, allow_create_parent=create_missing_parents)
        _verify_unchanged_before_write(target, item["existed"], rec.get("sha256_before"))
        _atomic_write_bytes(target, item["after_bytes"])
        actual_after = _sha256_file(target)
        rec["applied"] = True
        rec["sha256_after"] = actual_after
        _write_manifest(manifest_path, manifest)

        prev_meta = ownership["managed_files"].get(str(target), {})
        ownership["managed_files"][str(target)] = {
            "harness": item["harness"],
            "created_by_agent_kit": prev_meta.get("created_by_agent_kit", not item["existed"]),
            "block_sha256": block_sha,
            "file_sha256": actual_after,
        }

    for sym in manifest["symlinks"]:
        p = pathlib.Path(sym["path"])
        if p.is_symlink() and not p.exists():
            p.unlink()
        sym["applied"] = True
        ownership["managed_symlinks"].pop(str(p), None)
        _write_manifest(manifest_path, manifest)

    ownership["repo_root"] = str(repo_root.resolve())
    save_ownership_manifest(own_path, ownership)

    manifest["status"] = "completed"
    _write_manifest(manifest_path, manifest)
    return {
        "timestamp": ts,
        "manifest_path": str(manifest_path),
        "applied_files": sum(1 for r in manifest["files"] if r.get("applied")),
        "removed_symlinks": sum(1 for s in manifest["symlinks"] if s.get("applied") and s.get("after_target") is None),
        "foreign_broken_symlinks": plan["foreign_broken_symlinks"],
        "managed_broken_symlinks": [] if prune_managed_broken else plan["managed_broken_symlinks"],
    }


def plan_uninstall(
    home: pathlib.Path,
    only: list[str] | None = None,
    ownership_path: pathlib.Path | None = None,
    full_diff: bool = False,
) -> dict[str, Any]:
    """Compute exact managed-block removals and owned-symlink removals without mutating disk."""
    harnesses = normalize_harnesses(only)
    own_path = ownership_path or default_ownership_path(home)
    ownership = load_ownership_manifest(own_path)

    file_actions: list[dict[str, Any]] = []
    candidate_targets: list[tuple[str, pathlib.Path]] = []
    seen_files: set[str] = set()
    for raw_path, meta in sorted(ownership.get("managed_files", {}).items()):
        harness = meta.get("harness", "")
        if harness and harness not in harnesses:
            continue
        seen_files.add(raw_path)
        candidate_targets.append((harness, pathlib.Path(raw_path)))
    for harness in harnesses:
        t = home.joinpath(*HARNESS_RULE_RELPATHS[harness])
        if str(t) not in seen_files and t.is_file() and not t.is_symlink():
            candidate_targets.append((harness, t))

    for harness, target in candidate_targets:
        if not target.exists() and not target.is_symlink():
            continue
        if target.is_symlink():
            file_actions.append({
                "harness": harness,
                "target": str(target),
                "action": "error",
                "error": "target is a symlink",
            })
            continue
        if not target.is_file():
            continue
        current = target.read_bytes().decode("utf-8")
        try:
            remaining, had_block = strip_managed_block(current)
        except ValueError as exc:
            file_actions.append({
                "harness": harness,
                "target": str(target),
                "action": "error",
                "error": str(exc),
            })
            continue
        if not had_block:
            continue
        meta = ownership.get("managed_files", {}).get(str(target), {})
        created_by_us = bool(meta.get("created_by_agent_kit", False))
        delete_file = created_by_us and not remaining.strip()
        file_actions.append({
            "harness": harness,
            "target": str(target),
            "action": "delete" if delete_file else "strip_block",
            "before_sha256": _sha256_bytes(current.encode("utf-8")),
            "after_sha256": None if delete_file else _sha256_bytes(remaining.encode("utf-8")),
            "before_bytes": len(current.encode("utf-8")),
            "after_bytes": 0 if delete_file else len(remaining.encode("utf-8")),
            "diff": build_unified_diff(target, current, "" if delete_file else remaining, full_diff=full_diff),
        })

    include_shared = _should_include_shared_symlinks(ownership, harnesses, only)
    remove_symlinks: list[dict[str, str]] = []
    skipped_symlinks: list[dict[str, str]] = []
    prune_stale_symlinks: list[dict[str, str]] = []
    for raw_path, meta in sorted(ownership.get("managed_symlinks", {}).items()):
        harness = meta.get("harness")
        if harness == "shared" and not include_shared:
            continue
        if harness and harness in HARNESS_RULE_RELPATHS and harness not in harnesses:
            continue
        p = pathlib.Path(raw_path)
        if not p.is_symlink():
            if not p.exists():
                prune_stale_symlinks.append({
                    "path": raw_path,
                    "link_target": str(meta.get("link_target") or ""),
                    "kind": meta.get("kind", "symlink"),
                })
            else:
                skipped_symlinks.append({
                    "path": raw_path,
                    "reason": "path is no longer a symlink",
                })
            continue
        actual_target = os.readlink(p)
        expected_target = meta.get("link_target")
        if expected_target is not None and actual_target != expected_target:
            skipped_symlinks.append({
                "path": raw_path,
                "reason": f"symlink target changed ({actual_target!r} != {expected_target!r})",
            })
            continue
        remove_symlinks.append({
            "path": raw_path,
            "link_target": actual_target,
            "kind": meta.get("kind", "symlink"),
        })

    return {
        "harnesses": harnesses,
        "include_shared": include_shared,
        "ownership_path": str(own_path),
        "file_actions": file_actions,
        "remove_symlinks": remove_symlinks,
        "prune_stale_symlinks": prune_stale_symlinks,
        "skipped_symlinks": skipped_symlinks,
    }


def apply_uninstall(
    home: pathlib.Path,
    backup_root: pathlib.Path,
    only: list[str] | None = None,
    ownership_path: pathlib.Path | None = None,
) -> dict[str, Any]:
    own_path = ownership_path or default_ownership_path(home)
    plan = plan_uninstall(home, only=only, ownership_path=own_path)

    for act in plan["file_actions"]:
        if act.get("error"):
            raise ValueError(f"Uninstall preflight failed for {act['target']}: {act['error']}")
        _preflight_write_target(pathlib.Path(act["target"]))
    for sym in plan["remove_symlinks"]:
        p = pathlib.Path(sym["path"])
        if not os.access(p.parent, os.W_OK):
            raise PermissionError(f"Symlink parent directory is not writable: {p.parent}")

    if not plan["file_actions"] and not plan["remove_symlinks"] and not plan["prune_stale_symlinks"]:
        return {
            "timestamp": None,
            "manifest_path": None,
            "updated_files": 0,
            "removed_files": 0,
            "removed_symlinks": 0,
            "skipped_symlinks": plan["skipped_symlinks"],
        }

    ownership = load_ownership_manifest(own_path)
    ts, bdir, files_dir = _create_backup_dir(backup_root)

    manifest: dict[str, Any] = {
        "timestamp": ts,
        "home": str(home),
        "operation": "uninstall",
        "status": "in_progress",
        "files": [],
        "symlinks": [],
        "ownership_backup": None,
    }
    if own_path.is_file():
        own_bak = files_dir / "ownership.json"
        own_mode = _create_private_backup_file(own_path, own_bak)
        manifest["ownership_backup"] = {
            "target": str(own_path),
            "existed": True,
            "backup_file": str(own_bak),
            "sha256_before": _sha256_file(own_path),
            "mode_before": own_mode,
        }
    else:
        manifest["ownership_backup"] = {
            "target": str(own_path),
            "existed": False,
        }

    for idx, act in enumerate(plan["file_actions"]):
        target = pathlib.Path(act["target"])
        backup_file = files_dir / f"{idx:03d}_{target.name}"
        orig_mode = _create_private_backup_file(target, backup_file)
        manifest["files"].append({
            "target": str(target),
            "existed": True,
            "action": act["action"],
            "applied": False,
            "backup_file": str(backup_file),
            "sha256_before": _sha256_file(target),
            "sha256_after": act["after_sha256"],
            "mode_before": orig_mode,
        })

    for sym in plan["remove_symlinks"]:
        manifest["symlinks"].append({
            "path": sym["path"],
            "before_target": sym["link_target"],
            "after_target": None,
            "applied": False,
        })

    manifest_path = bdir / "manifest.json"
    _write_manifest(manifest_path, manifest)

    updated_files = 0
    removed_files = 0
    for rec in manifest["files"]:
        target = pathlib.Path(rec["target"])
        _verify_unchanged_before_write(target, True, rec["sha256_before"])
        current = target.read_bytes().decode("utf-8")
        remaining, _ = strip_managed_block(current)
        if rec["action"] == "delete":
            target.unlink()
            removed_files += 1
        else:
            _atomic_write_bytes(target, remaining.encode("utf-8"))
            rec["sha256_after"] = _sha256_file(target)
            updated_files += 1
        rec["applied"] = True
        ownership["managed_files"].pop(str(target), None)
        _write_manifest(manifest_path, manifest)

    for sym in manifest["symlinks"]:
        p = pathlib.Path(sym["path"])
        if p.is_symlink() and os.readlink(p) == sym["before_target"]:
            p.unlink()
        sym["applied"] = True
        ownership["managed_symlinks"].pop(str(p), None)
        _write_manifest(manifest_path, manifest)

    for stale in plan["prune_stale_symlinks"]:
        ownership["managed_symlinks"].pop(stale["path"], None)

    if own_path.is_file() or ownership["managed_files"] or ownership["managed_symlinks"]:
        save_ownership_manifest(own_path, ownership)

    manifest["status"] = "completed"
    _write_manifest(manifest_path, manifest)
    return {
        "timestamp": ts,
        "manifest_path": str(manifest_path),
        "updated_files": updated_files,
        "removed_files": removed_files,
        "removed_symlinks": sum(1 for s in manifest["symlinks"] if s.get("applied") and s.get("after_target") is None),
        "skipped_symlinks": plan["skipped_symlinks"],
    }


def _normalize_manifest_symlinks(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """Return unified single-record-per-path before/after symlink transactions (supporting legacy manifests)."""
    if "symlinks" in manifest:
        raw = manifest["symlinks"]
        if not isinstance(raw, list):
            raise ValueError("Malformed backup manifest: 'symlinks' must be a list")
        seen: set[str] = set()
        records: list[dict[str, Any]] = []
        for idx, item in enumerate(raw):
            if not isinstance(item, dict) or not isinstance(item.get("path"), str) or not item["path"]:
                raise ValueError(f"Malformed symlink transaction at symlinks[{idx}]")
            path = item["path"]
            if path in seen:
                raise ValueError(f"Duplicate symlink transaction for path {path!r}")
            seen.add(path)
            before_target = item.get("before_target")
            after_target = item.get("after_target")
            if before_target is None and after_target is None:
                raise ValueError(f"Symlink transaction for {path!r} missing both before_target and after_target")
            records.append({
                "path": path,
                "before_target": before_target,
                "after_target": after_target,
                "applied": bool(item.get("applied", False)),
            })
        return records

    # Backward compatibility for older manifests using removed_symlinks + created_symlinks
    merged: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for sym in manifest.get("removed_symlinks", []):
        path = sym["path"]
        if path not in merged:
            merged[path] = {
                "path": path,
                "before_target": sym["link_target"],
                "after_target": None,
                "applied": bool(sym.get("removed", False)),
            }
            order.append(path)
        else:
            merged[path]["before_target"] = sym["link_target"]
            merged[path]["applied"] = merged[path]["applied"] or bool(sym.get("removed", False))

    for sym in manifest.get("created_symlinks", []):
        path = sym["path"]
        if path not in merged:
            merged[path] = {
                "path": path,
                "before_target": None,
                "after_target": sym["link_target"],
                "applied": bool(sym.get("created", False)),
            }
            order.append(path)
        else:
            merged[path]["after_target"] = sym["link_target"]
            merged[path]["applied"] = merged[path]["applied"] or bool(sym.get("created", False))

    return [merged[p] for p in order]


def _parse_backup_timestamp(ts: str) -> tuple[str, int]:
    """Parse '<base>_<suffix>' or '<base>' backup timestamps for exact chronological comparison."""
    parts = ts.rsplit("_", 1)
    if len(parts) == 2 and parts[1].isdigit() and parts[0].endswith("Z"):
        return parts[0], int(parts[1])
    return ts, 0


def rollback_sync(
    backup_root: pathlib.Path,
    timestamp: str,
    force: bool = False,
    recover: bool = False,
) -> dict[str, Any]:
    skipped: list[str] = []
    manifest_path = backup_root / timestamp / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Backup manifest not found: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    op_label = manifest.get("operation", "sync")
    completed = manifest.get("status") == "completed"

    if manifest.get("status") == "rolled_back":
        raise ValueError(f"Backup {timestamp!r} was already rolled back")

    # Enforce reverse-chronological rollback so older backups cannot clobber
    # ownership metadata or remove shared assets required by newer operations.
    target_ts = str(manifest.get("timestamp") or timestamp)
    target_key = _parse_backup_timestamp(target_ts)
    target_home = manifest.get("home")
    if op_label == "migrate" and target_home:
        home_path = pathlib.Path(target_home)
        paths = ([rec["target"] for rec in manifest.get("files", [])]
                 + [rec["target"] for rec in manifest.get("directories", [])]
                 + [rec["path"] for rec in _normalize_manifest_symlinks(manifest)])
        own = manifest.get("ownership_backup") or {}
        if own.get("target"):
            paths.append(own["target"])
        for raw in paths:
            parent = pathlib.Path(raw).parent
            while True:
                if parent.is_symlink():
                    raise ValueError(f"Refusing rollback through symlinked ancestor: {parent}")
                if parent == home_path or parent == parent.parent:
                    break
                parent = parent.parent
    newer_pending: list[tuple[tuple[str, int], str]] = []
    if backup_root.is_dir():
        for entry in backup_root.iterdir():
            if not entry.is_dir() or entry.name == timestamp:
                continue
            other_manifest_path = entry / "manifest.json"
            if not other_manifest_path.is_file():
                continue
            other = json.loads(other_manifest_path.read_text(encoding="utf-8"))
            if other.get("status") == "rolled_back":
                continue
            other_home = other.get("home")
            if target_home and other_home and other_home != target_home:
                continue
            other_ts = str(other.get("timestamp") or entry.name)
            other_key = _parse_backup_timestamp(other_ts)
            if other_key > target_key:
                newer_pending.append((other_key, entry.name))

    if newer_pending:
        newer_pending.sort(reverse=True)
        newer_names = ", ".join(name for _, name in newer_pending)
        raise ValueError(
            f"Refusing out-of-order rollback of {timestamp!r}: newer backup(s) must be rolled back "
            f"first in reverse-chronological order ({newer_names})"
        )

    # Preflight ownership backup integrity before mutating anything on disk
    own_bak = manifest.get("ownership_backup")
    if isinstance(own_bak, dict) and own_bak.get("target"):
        ownership_paths = [pathlib.Path(own_bak["target"])]
        if own_bak.get("existed"):
            own_bf = pathlib.Path(own_bak["backup_file"])
            if not own_bf.is_file() or _sha256_file(own_bf) != own_bak.get("sha256_before"):
                raise ValueError(f"Backup checksum mismatch for ownership backup {own_bf}")
            ownership_paths.append(own_bf)
        for path in ownership_paths:
            try:
                load_ownership_manifest(path)
            except NewerOwnershipManifestError:
                raise
            except ValueError:
                # Rollback also repairs malformed ownership manifests.
                pass

    directories_to_restore = []
    for rec in manifest.get("directories", []):
        target = pathlib.Path(rec["target"])
        backup = pathlib.Path(rec["backup_dir"])
        if not _is_real_dir(backup):
            raise ValueError(f"Directory backup missing: {backup}")
        for item in rec["entries"]:
            rel = pathlib.Path(item["path"])
            if rel.is_absolute() or ".." in rel.parts or not rel.parts:
                raise ValueError(f"Invalid backup entry: {rel}")
            parent = backup
            for part in rel.parts[:-1]:
                parent = parent / part
                if not _is_real_dir(parent):
                    raise ValueError(f"Invalid backup directory: {parent}")
            path = backup / rel
            if item["type"] == "file":
                if path.is_symlink() or not path.is_file() or _sha256_file(path) != item["sha256"]:
                    raise ValueError(f"Backup checksum mismatch for {path}")
            elif item["type"] == "directory":
                if not _is_real_dir(path):
                    raise ValueError(f"Invalid backup directory: {path}")
            elif item["type"] == "symlink":
                if not path.is_symlink() or os.readlink(path) != item["link_target"]:
                    raise ValueError(f"Invalid backup symlink: {path}")
            else:
                raise ValueError(f"Invalid backup entry type: {item['type']}")
        if _directory_matches_backup(target, rec):
            continue
        if target.is_symlink() and os.readlink(target) == rec.get("after_target"):
            directories_to_restore.append(rec)
        elif not target.exists() and not target.is_symlink() and not completed:
            directories_to_restore.append(rec)
        elif force:
            directories_to_restore.append(rec)
        else:
            if recover:
                skipped.append(str(target))
                continue
            raise ValueError(f"Refusing rollback: {target} was modified after {op_label} (pass --force to overwrite)")

    # Reconcile every planned file entry against saved before/after hashes so an
    # interruption right after os.replace (before applied=true persisted) still rolls back.
    files_to_restore: list[dict[str, Any]] = []
    for rec in manifest["files"]:
        target = pathlib.Path(rec["target"])
        existed = bool(rec["existed"])
        before_sha = rec.get("sha256_before")
        after_sha = rec.get("sha256_after")

        if existed:
            bf = pathlib.Path(rec["backup_file"])
            if not bf.is_file() or _sha256_file(bf) != before_sha:
                raise ValueError(f"Backup checksum mismatch for {bf}")
            if target.is_file() and not target.is_symlink():
                current_sha = _sha256_file(target)
                if current_sha == before_sha:
                    continue
                if current_sha == after_sha or force:
                    files_to_restore.append(rec)
                    continue
                if recover:
                    skipped.append(str(target))
                    continue
                raise ValueError(
                    f"Refusing rollback: {target} was modified after {op_label} (pass --force to overwrite)"
                )
            if not target.exists() and not target.is_symlink() and after_sha is None:
                # Deleted during uninstall; safe to restore
                files_to_restore.append(rec)
                continue
            if force and not _is_real_dir(target):
                files_to_restore.append(rec)
                continue
            if recover:
                skipped.append(str(target))
                continue
            raise ValueError(
                f"Refusing rollback: {target} was removed or replaced after {op_label} (pass --force to overwrite)"
            )
        else:
            if not target.exists() and not target.is_symlink():
                continue
            if target.is_file() and not target.is_symlink():
                current_sha = _sha256_file(target)
                if current_sha == after_sha or force:
                    files_to_restore.append(rec)
                    continue
            if force and not _is_real_dir(target):
                files_to_restore.append(rec)
                continue
            if recover:
                skipped.append(str(target))
                continue
            raise ValueError(
                f"Refusing rollback: {target} was modified after {op_label} (pass --force to overwrite)"
            )

    # Reconcile unified before/after symlink transactions (create, replace, or remove).
    symlink_actions: list[tuple[dict[str, Any], str]] = []
    for sym in _normalize_manifest_symlinks(manifest):
        p = pathlib.Path(sym["path"])
        before_target = sym["before_target"]
        after_target = sym["after_target"]
        applied = bool(sym.get("applied", False))
        is_sym = p.is_symlink()
        absent = (not is_sym) and (not p.exists())
        cur_target = os.readlink(p) if is_sym else None
        real_dir = _is_real_dir(p)

        if before_target is None and after_target is not None:
            # Created symlink -> rollback removes it
            if absent:
                continue
            if is_sym and cur_target == after_target:
                symlink_actions.append((sym, "remove"))
                continue
            if force and not real_dir:
                symlink_actions.append((sym, "remove"))
                continue
            if recover:
                skipped.append(str(p))
                continue
            raise ValueError(
                f"Refusing rollback: {p} was modified after {op_label} (pass --force to overwrite)"
            )
        elif before_target is not None and after_target is None:
            # Removed symlink -> rollback restores before_target
            if is_sym and cur_target == before_target:
                continue
            if absent:
                symlink_actions.append((sym, "restore"))
                continue
            if force and not real_dir:
                symlink_actions.append((sym, "restore"))
                continue
            if recover:
                skipped.append(str(p))
                continue
            raise ValueError(
                f"Refusing rollback: {p} was replaced after {op_label} (pass --force to overwrite)"
            )
        else:
            # Replaced symlink (before_target -> after_target) -> rollback restores before_target
            if is_sym and cur_target == before_target:
                continue
            if is_sym and cur_target == after_target:
                symlink_actions.append((sym, "restore"))
                continue
            if absent and (not completed or not applied):
                symlink_actions.append((sym, "restore"))
                continue
            if force and not real_dir:
                symlink_actions.append((sym, "restore"))
                continue
            if recover:
                skipped.append(str(p))
                continue
            raise ValueError(
                f"Refusing rollback: {p} was modified after {op_label} (pass --force to overwrite)"
            )

    manifest["status"] = "rolling_back"
    _write_manifest(manifest_path, manifest)

    for rec in directories_to_restore:
        _restore_backup_directory(rec)

    restored_files = 0
    for rec in files_to_restore:
        target = pathlib.Path(rec["target"])
        if rec["existed"]:
            bf = pathlib.Path(rec["backup_file"])
            mode_before = rec.get("mode_before")
            if mode_before is not None:
                _atomic_write_bytes(target, bf.read_bytes(), mode=int(mode_before))
            else:
                _atomic_write_bytes(target, bf.read_bytes(), mode_source=bf)
            if _sha256_file(target) != rec["sha256_before"]:
                raise ValueError(f"Post-restore checksum mismatch for {target}")
            restored_files += 1
        elif target.exists() or target.is_symlink():
            target.unlink()
            restored_files += 1

    restored_symlinks = 0
    removed_created_symlinks = 0
    for sym, action in symlink_actions:
        p = pathlib.Path(sym["path"])
        if action == "restore":
            _atomic_symlink_replace(p, sym["before_target"])
            restored_symlinks += 1
        else:
            if p.is_symlink() or p.is_file():
                p.unlink()
                removed_created_symlinks += 1

    if isinstance(own_bak, dict) and own_bak.get("target"):
        own_target = pathlib.Path(own_bak["target"])
        if own_bak.get("existed"):
            bf = pathlib.Path(own_bak["backup_file"])
            own_mode_before = own_bak.get("mode_before")
            if own_mode_before is not None:
                _atomic_write_bytes(own_target, bf.read_bytes(), mode=int(own_mode_before))
            else:
                _atomic_write_bytes(own_target, bf.read_bytes(), mode_source=bf)
        elif own_target.is_file():
            own_target.unlink()

    manifest["status"] = "rolled_back"
    manifest["rolled_back_at"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    _write_manifest(manifest_path, manifest)

    result = {
        "timestamp": timestamp,
        "restored_files": restored_files,
        "restored_directories": len(directories_to_restore),
        "restored_symlinks": restored_symlinks,
        "removed_created_symlinks": removed_created_symlinks,
    }
    if skipped:
        result["skipped"] = skipped
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Reversible adapter sync (dry-run by default).")
    parser.add_argument("--home", type=pathlib.Path, default=pathlib.Path.home())
    parser.add_argument("--backup-root", type=pathlib.Path, help="Backup directory (default: <home>/.agents/backups)")
    parser.add_argument("--ownership-file", type=pathlib.Path, help="Ownership manifest path")
    parser.add_argument("--only", action="append", default=[], help="Limit to specific harness(es): claude-code, codex, opencode")
    parser.add_argument("--prune-managed-broken", action="store_true", help="Remove broken symlinks owned by agent-kit")
    parser.add_argument("--full-diff", action="store_true", help="Include surrounding file context lines in dry-run diffs")
    parser.add_argument("--force", action="store_true", help="Allow --rollback to overwrite post-sync edits")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Preview changes without modifying disk (default)")
    mode.add_argument("--apply", action="store_true", help="Apply managed-block changes with SHA-256 backup")
    mode.add_argument("--uninstall", action="store_true", help="Remove managed rule blocks and owned symlinks")
    mode.add_argument("--rollback", metavar="TIMESTAMP", help="Restore exact state from backup timestamp")
    args = parser.parse_args(argv)

    backup_root = args.backup_root or (args.home / ".agents" / "backups")
    only = args.only or None

    try:
        if args.rollback:
            res = rollback_sync(backup_root, args.rollback, force=args.force)
            print(json.dumps(res, indent=2))
            return 0
        if args.uninstall:
            res = apply_uninstall(args.home, backup_root, only=only, ownership_path=args.ownership_file)
            print(json.dumps(res, indent=2))
            return 0
        if args.apply:
            res = apply_sync(
                args.home,
                backup_root,
                only=only,
                ownership_path=args.ownership_file,
                prune_managed_broken=args.prune_managed_broken,
            )
            print(json.dumps(res, indent=2))
            return 0

        plan = plan_sync(
            args.home,
            only=only,
            ownership_path=args.ownership_file,
            prune_managed_broken=args.prune_managed_broken,
            full_diff=args.full_diff,
        )
        print(json.dumps({"mode": "dry-run", **plan}, indent=2))
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
