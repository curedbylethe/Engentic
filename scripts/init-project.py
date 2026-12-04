#!/usr/bin/env python3
"""Bounded, read-only project discovery for agent-kit (Python 3.11+ stdlib only).

Inspects a repository using allowlisted manifests, CI text lines, and docs, then emits one
versioned JSON proposal on stdout. Diagnostics and errors are written to stderr only.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import pathlib
import posixpath
import re
import secrets
import stat
import subprocess
import sys
import tomllib
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SCHEMA_VERSION = 1
OVERLAY_RELPATH = ".agents/workflow.md"

MAX_SCAN_DEPTH = 2
MAX_MANIFESTS = 200
MAX_FILE_BYTES = 256 * 1024
MAX_CI_CANDIDATES = 20

SKIP_DIRS = frozenset({
    ".git",
    "node_modules",
    "vendor",
    "target",
    ".venv",
    "dist",
    "build",
})

MANIFEST_NAMES = frozenset({
    "package.json",
    "tsconfig.json",
    "pyproject.toml",
    "Cargo.toml",
    "go.mod",
    "go.work",
    "Makefile",
    "justfile",
})

DOC_NAMES = frozenset({
    "CONTRIBUTING.md",
    "AGENTS.md",
    "README.md",
})

CI_WORKFLOW_DIRS = frozenset({
    ".github/workflows",
    ".gitea/workflows",
})

VALID_FORGES = frozenset({"github", "gitea", "unknown"})
VALID_LANGUAGES = frozenset({"javascript", "python", "rust", "go"})
VALID_STATUSES = frozenset({"no-overlay-needed", "proposed"})

BRANCH_PREFIX_ORDER = ("feat/", "fix/", "chore/", "refactor/", "docs/", "test/")
FAST_LOOP_COMMANDS = frozenset({"pytest", "cargo test", "go test ./..."})

CI_RUN_RE = re.compile(r"^\s*(?:-\s+)?run:\s*(.+)$")
SAFE_CI_CMD_RE = re.compile(
    r"^(?:"
    r"(?:npm|pnpm)\s+(?:ci|test|run\s+(?:test|build|lint|check|bench|benchmark))"
    r"|yarn\s+(?:test|build|lint|check|bench|benchmark)"
    r"|pytest"
    r"|python3?\s+-m\s+(?:unittest|pytest)"
    r"|ruff\s+check\s+\."
    r"|cargo\s+(?:test|build|clippy|bench)"
    r"|go\s+(?:test|vet|build)\s+\./\.\.\."
    r"|(?:make|just)\s+(?:test|build|lint|check|bench|benchmark)"
    r")$"
)
BENCHMARK_CMD_RE = re.compile(r"\b(?:bench|benchmark)\b", re.IGNORECASE)
BRANCH_PREFIX_RE = re.compile(r"\b(feat/|fix/|chore/|refactor/|docs/|test/)")
CONVENTIONAL_COMMITS_RE = re.compile(r"Conventional Commits")
GO_MODULE_RE = re.compile(r"^\s*module\s+\S+")
GO_VERSION_RE = re.compile(r"^\s*go\s+\S+")
GO_WORK_USE_RE = re.compile(r"^\s*use(?:\s|\()")
MAKEFILE_TARGET_RE = re.compile(r"^(test|build|lint|check)\s*:")
JUSTFILE_TARGET_RE = re.compile(r"^(test|build|lint|check)(?:\s+[^:]*)?:")
FORGE_GITEA_RE = re.compile(r"\bForge:\s*Gitea\b", re.IGNORECASE)
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _load_validate_workflow():
    prev_dont_write_bytecode = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec = importlib.util.spec_from_file_location(
            "validate_workflow", REPO_ROOT / "scripts" / "validate-workflow.py"
        )
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.dont_write_bytecode = prev_dont_write_bytecode


_vw = _load_validate_workflow()
parse_remote_identity = _vw.parse_remote_identity


def _is_forbidden_name(name: str) -> bool:
    low = name.lower()
    if "secret" in low:
        return True
    if low.startswith(".env"):
        return True
    if low in {".npmrc", ".pypirc"}:
        return True
    if low.endswith(".pem") or low.endswith(".key"):
        return True
    if low.startswith("id_") or low.startswith("credentials"):
        return True
    return False


def _is_forbidden_relpath(rel_posix: str) -> bool:
    parts = pathlib.PurePosixPath(rel_posix).parts
    return any(_is_forbidden_name(part) for part in parts)


def _is_safe_rel_posix(path_str: str, allow_dot: bool = False) -> bool:
    if not isinstance(path_str, str) or not path_str:
        return False
    if "\\" in path_str or path_str.startswith("/"):
        return False
    if path_str == ".":
        return allow_dot
    norm = posixpath.normpath(path_str)
    if norm != path_str:
        return False
    parts = pathlib.PurePosixPath(path_str).parts
    if any(p in {".", ".."} for p in parts):
        return False
    return True


def _run_git(args: list[str], cwd: pathlib.Path) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None


def _read_overlay_forge_hint(root: pathlib.Path) -> str | None:
    overlay_dir = root / ".agents"
    if overlay_dir.is_symlink() or not overlay_dir.is_dir():
        return None
    overlay_path = overlay_dir / "workflow.md"
    if overlay_path.is_symlink() or not overlay_path.is_file():
        return None
    try:
        if overlay_path.stat(follow_symlinks=False).st_size > MAX_FILE_BYTES:
            return None
        text = overlay_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None

    in_tracker = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("## "):
            in_tracker = stripped.lower() == "## tracker"
            continue
        if in_tracker and FORGE_GITEA_RE.search(stripped):
            return "gitea"
    return None


def classify_forge(
    identity: dict[str, str],
    root: pathlib.Path | None = None,
) -> tuple[str, list[dict[str, str]], list[dict[str, Any]]]:
    """Classify forge kind from host and optional existing overlay Tracker section.

    Returns (forge_kind, unknowns, conflicts).
    """
    host = (identity.get("host") or "").strip().lower()
    unknowns: list[dict[str, str]] = []
    conflicts: list[dict[str, Any]] = []
    overlay_hint = _read_overlay_forge_hint(root) if root is not None else None

    if host == "github.com":
        if overlay_hint == "gitea":
            conflicts.append({
                "id": "forge-mismatch",
                "detail": "Origin host github.com conflicts with Forge: Gitea in .agents/workflow.md.",
                "evidence": [OVERLAY_RELPATH],
            })
        return "github", unknowns, conflicts

    if overlay_hint == "gitea":
        return "gitea", unknowns, conflicts

    if host:
        unknowns.append({
            "id": "unknown-forge",
            "detail": f"Unrecognized forge host '{host}'; declare Forge in .agents/workflow.md.",
        })
    return "unknown", unknowns, conflicts


def _compute_checkout_id(repo_root: pathlib.Path) -> str:
    """Opaque SHA-256 identifier bound to the resolved local checkout root."""
    return hashlib.sha256(os.fsencode(os.path.realpath(repo_root))).hexdigest()


def discover_git_identity(
    root: pathlib.Path,
    verbose: bool = False,
) -> tuple[pathlib.Path, bool, dict[str, str], list[dict[str, str]], list[dict[str, Any]]]:
    """Discover git toplevel, origin remote identity, and forge classification."""
    unknowns: list[dict[str, str]] = []
    resolved_root = root.resolve()
    empty_identity = {
        "forge": "unknown",
        "host": "",
        "owner": "",
        "repo": "",
        "canonical_id": "",
        "checkout_id": _compute_checkout_id(resolved_root),
    }

    top = _run_git(["rev-parse", "--show-toplevel"], cwd=resolved_root)
    if top is None:
        unknowns.append({
            "id": "git-unavailable",
            "detail": "git executable is not available; repository identity not detected.",
        })
        return resolved_root, False, empty_identity, unknowns, []

    if top.returncode != 0 or not top.stdout.strip():
        unknowns.append({
            "id": "not-git-repo",
            "detail": "Directory is not a git repository.",
        })
        return resolved_root, False, empty_identity, unknowns, []

    repo_root = pathlib.Path(top.stdout.strip()).resolve()
    empty_identity["checkout_id"] = _compute_checkout_id(repo_root)
    if verbose:
        print("diag: git repository detected", file=sys.stderr)

    remote_res = _run_git(["remote", "get-url", "origin"], cwd=repo_root)
    if remote_res is None or remote_res.returncode != 0 or not remote_res.stdout.strip():
        unknowns.append({
            "id": "missing-remote",
            "detail": "No git origin remote detected.",
        })
        forge, forge_unknowns, forge_conflicts = classify_forge(empty_identity, repo_root)
        empty_identity["forge"] = forge
        return repo_root, True, empty_identity, unknowns + forge_unknowns, forge_conflicts

    raw_remote = remote_res.stdout.strip()
    try:
        parsed = parse_remote_identity(raw_remote)
    except ValueError:
        # Never echo raw_remote or exception message (may contain embedded credentials).
        unknowns.append({
            "id": "unparseable-remote",
            "detail": "Origin remote URL could not be parsed into a canonical identity.",
        })
        forge, forge_unknowns, forge_conflicts = classify_forge(empty_identity, repo_root)
        empty_identity["forge"] = forge
        return repo_root, True, empty_identity, unknowns + forge_unknowns, forge_conflicts

    identity = {
        "forge": "unknown",
        "host": parsed["host"],
        "owner": parsed["owner"],
        "repo": parsed["repo"],
        "canonical_id": parsed["canonical_id"],
        "checkout_id": _compute_checkout_id(repo_root),
    }
    forge, forge_unknowns, forge_conflicts = classify_forge(identity, repo_root)
    identity["forge"] = forge
    return repo_root, True, identity, unknowns + forge_unknowns, forge_conflicts


def _scan_allowlisted_files(
    root: pathlib.Path,
    verbose: bool = False,
) -> tuple[list[tuple[str, pathlib.Path]], list[dict[str, str]]]:
    """Bounded os.scandir traversal collecting allowlisted relative POSIX paths."""
    found: list[tuple[str, pathlib.Path]] = []
    unknowns: list[dict[str, str]] = []
    cap_hit = False

    def _walk(current: pathlib.Path, rel_dir: str, depth: int) -> None:
        nonlocal cap_hit
        if cap_hit:
            return
        try:
            with os.scandir(current) as it:
                entries = sorted(it, key=lambda e: e.name)
        except OSError:
            return

        subdirs: list[tuple[str, pathlib.Path]] = []
        for entry in entries:
            if cap_hit:
                break
            if entry.is_symlink():
                continue
            name = entry.name
            if _is_forbidden_name(name):
                continue

            rel_posix = name if not rel_dir else f"{rel_dir}/{name}"
            if _is_forbidden_relpath(rel_posix):
                continue

            try:
                is_dir = entry.is_dir(follow_symlinks=False)
                is_file = entry.is_file(follow_symlinks=False)
            except OSError:
                continue

            if is_dir:
                if name in SKIP_DIRS:
                    continue
                if depth < MAX_SCAN_DEPTH:
                    subdirs.append((rel_posix, pathlib.Path(entry.path)))
                continue

            if not is_file:
                continue

            is_manifest = name in MANIFEST_NAMES
            is_root_doc = depth == 0 and name in DOC_NAMES
            is_ci = rel_dir in CI_WORKFLOW_DIRS and name.endswith(".yml")

            if is_manifest or is_root_doc or is_ci:
                if len(found) >= MAX_MANIFESTS:
                    cap_hit = True
                    break
                found.append((rel_posix, pathlib.Path(entry.path)))

        for sub_rel, sub_path in subdirs:
            if cap_hit:
                break
            _walk(sub_path, sub_rel, depth + 1)

    _walk(root, "", 0)

    if cap_hit:
        unknowns.append({
            "id": "scan-cap",
            "detail": f"Reached manifest scan cap ({MAX_MANIFESTS} files); deeper or remaining manifests skipped.",
        })
        if verbose:
            print(f"diag: scan cap reached ({MAX_MANIFESTS})", file=sys.stderr)

    found.sort(key=lambda item: item[0])
    return found, unknowns


def _read_bounded_file(
    rel_posix: str,
    full_path: pathlib.Path,
) -> tuple[bytes | None, dict[str, Any] | None, dict[str, str] | None]:
    if _is_forbidden_relpath(rel_posix):
        return None, None, None
    try:
        if full_path.is_symlink():
            return None, None, None
        st = full_path.stat(follow_symlinks=False)
        if st.st_size > MAX_FILE_BYTES:
            return None, None, {
                "id": "file-too-large",
                "detail": f"Skipped {rel_posix}: exceeds {MAX_FILE_BYTES} byte limit.",
            }
        raw = full_path.read_bytes()
    except OSError:
        return None, None, {
            "id": "unreadable-file",
            "detail": f"Could not read {rel_posix}.",
        }

    evidence = {
        "path": rel_posix,
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }
    return raw, evidence, None


def _eco_root_of(rel_posix: str) -> str:
    parent = posixpath.dirname(rel_posix)
    return parent if parent else "."


def _register_ecosystem(
    ecosystems: dict[tuple[str, str], dict[str, Any]],
    language: str,
    eco_root: str,
    manifest: str,
    marker: str | None = None,
) -> None:
    key = (language, eco_root)
    rec = ecosystems.setdefault(
        key,
        {
            "language": language,
            "root": eco_root,
            "manifests": [],
            "workspace_markers": [],
        },
    )
    if manifest not in rec["manifests"]:
        rec["manifests"].append(manifest)
    if marker and marker not in rec["workspace_markers"]:
        rec["workspace_markers"].append(marker)


def _discover_package_json(
    rel_posix: str,
    text: str,
    ecosystems: dict[tuple[str, str], dict[str, Any]],
    verification: list[dict[str, str]],
    unknowns: list[dict[str, str]],
) -> None:
    eco_root = _eco_root_of(rel_posix)
    _register_ecosystem(ecosystems, "javascript", eco_root, rel_posix)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        unknowns.append({
            "id": "malformed-manifest",
            "detail": f"Malformed JSON in {rel_posix}.",
        })
        return

    if not isinstance(data, dict):
        unknowns.append({
            "id": "malformed-manifest",
            "detail": f"Expected JSON object in {rel_posix}.",
        })
        return

    if data.get("workspaces"):
        _register_ecosystem(ecosystems, "javascript", eco_root, rel_posix, marker="workspaces")

    scripts = data.get("scripts")
    if isinstance(scripts, dict):
        for script_key in ("test", "build", "lint"):
            val = scripts.get(script_key)
            if isinstance(val, str) and val.strip():
                cmd = "npm test" if script_key == "test" else f"npm run {script_key}"
                verification.append({
                    "command": cmd,
                    "source": f"{rel_posix}:scripts.{script_key}",
                    "confidence": "candidate",
                })


def _discover_pyproject_toml(
    rel_posix: str,
    text: str,
    ecosystems: dict[tuple[str, str], dict[str, Any]],
    verification: list[dict[str, str]],
    unknowns: list[dict[str, str]],
) -> None:
    eco_root = _eco_root_of(rel_posix)
    _register_ecosystem(ecosystems, "python", eco_root, rel_posix)
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        unknowns.append({
            "id": "malformed-manifest",
            "detail": f"Malformed TOML in {rel_posix}.",
        })
        return

    tool = data.get("tool")
    if isinstance(tool, dict):
        pytest_cfg = tool.get("pytest")
        if isinstance(pytest_cfg, dict) and "ini_options" in pytest_cfg:
            verification.append({
                "command": "pytest",
                "source": f"{rel_posix}:tool.pytest.ini_options",
                "confidence": "candidate",
            })
        if "ruff" in tool:
            verification.append({
                "command": "ruff check .",
                "source": f"{rel_posix}:tool.ruff",
                "confidence": "candidate",
            })


def _discover_cargo_toml(
    rel_posix: str,
    text: str,
    ecosystems: dict[tuple[str, str], dict[str, Any]],
    verification: list[dict[str, str]],
    unknowns: list[dict[str, str]],
) -> None:
    eco_root = _eco_root_of(rel_posix)
    _register_ecosystem(ecosystems, "rust", eco_root, rel_posix)
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        unknowns.append({
            "id": "malformed-manifest",
            "detail": f"Malformed TOML in {rel_posix}.",
        })
        return

    workspace = data.get("workspace")
    if isinstance(workspace, dict):
        _register_ecosystem(ecosystems, "rust", eco_root, rel_posix, marker="workspace")
        if workspace.get("members"):
            _register_ecosystem(ecosystems, "rust", eco_root, rel_posix, marker="workspace.members")

    verification.append({
        "command": "cargo test",
        "source": rel_posix,
        "confidence": "candidate",
    })
    if data.get("bench"):
        verification.append({
            "command": "cargo bench",
            "source": f"{rel_posix}:bench",
            "confidence": "candidate",
        })


def _discover_go_mod(
    rel_posix: str,
    text: str,
    ecosystems: dict[tuple[str, str], dict[str, Any]],
    verification: list[dict[str, str]],
    unknowns: list[dict[str, str]],
) -> None:
    eco_root = _eco_root_of(rel_posix)
    _register_ecosystem(ecosystems, "go", eco_root, rel_posix)
    has_directive = False
    for line in text.splitlines():
        if GO_MODULE_RE.match(line) or GO_VERSION_RE.match(line):
            has_directive = True
            break
    if not has_directive:
        unknowns.append({
            "id": "malformed-manifest",
            "detail": f"Missing module or go directive in {rel_posix}.",
        })
        return
    verification.append({
        "command": "go test ./...",
        "source": rel_posix,
        "confidence": "candidate",
    })


def _discover_go_work(
    rel_posix: str,
    text: str,
    ecosystems: dict[tuple[str, str], dict[str, Any]],
) -> None:
    eco_root = _eco_root_of(rel_posix)
    marker = "use" if any(GO_WORK_USE_RE.match(line) for line in text.splitlines()) else None
    _register_ecosystem(ecosystems, "go", eco_root, rel_posix, marker=marker)


def _discover_task_runner(
    rel_posix: str,
    name: str,
    text: str,
    verification: list[dict[str, str]],
) -> None:
    pattern = MAKEFILE_TARGET_RE if name == "Makefile" else JUSTFILE_TARGET_RE
    runner = "make" if name == "Makefile" else "just"
    seen: set[str] = set()
    for line in text.splitlines():
        m = pattern.match(line)
        if not m:
            continue
        target = m.group(1)
        if target in seen:
            continue
        seen.add(target)
        verification.append({
            "command": f"{runner} {target}",
            "source": f"{rel_posix}:{target}",
            "confidence": "candidate",
        })


def _discover_ci_file(
    rel_posix: str,
    text: str,
    verification: list[dict[str, str]],
    unknowns: list[dict[str, str]],
    ci_count: int,
) -> int:
    omitted_unrecognized = False
    for line in text.splitlines():
        if ci_count >= MAX_CI_CANDIDATES:
            break
        m = CI_RUN_RE.match(line)
        if not m:
            continue
        cmd = m.group(1).strip()
        if not cmd or "${{" in cmd:
            continue
        if cmd in {"|", ">", "|-", ">-", "|+", ">+"}:
            continue
        if len(cmd) >= 2 and cmd[0] == cmd[-1] and cmd[0] in {"'", '"'}:
            cmd = cmd[1:-1].strip()
        if not cmd or "${{" in cmd:
            continue
        normalized = " ".join(cmd.split())
        if not SAFE_CI_CMD_RE.match(normalized):
            omitted_unrecognized = True
            continue
        verification.append({
            "command": normalized,
            "source": rel_posix,
            "confidence": "candidate",
        })
        ci_count += 1
    if omitted_unrecognized:
        unknowns.append({
            "id": "ci-unrecognized-steps",
            "detail": f"Unrecognized inline CI step commands omitted; inspect {rel_posix} locally.",
        })
    return ci_count


def _discover_doc(
    rel_posix: str,
    text: str,
    branch_prefixes: list[dict[str, str]],
    seen_prefixes: set[tuple[str, str]],
    commit_style: dict[str, str] | None,
) -> dict[str, str] | None:
    if rel_posix not in {"CONTRIBUTING.md", "AGENTS.md"}:
        return commit_style
    for m in BRANCH_PREFIX_RE.finditer(text):
        prefix = m.group(1)
        key = (prefix, rel_posix)
        if key not in seen_prefixes:
            seen_prefixes.add(key)
            branch_prefixes.append({"prefix": prefix, "source": rel_posix})
    if commit_style is None and CONVENTIONAL_COMMITS_RE.search(text):
        commit_style = {
            "value": "Conventional Commits",
            "source": rel_posix,
            "confidence": "candidate",
        }
    return commit_style


def _source_relpath(source: str) -> str:
    last_slash = source.rfind("/")
    last_colon = source.rfind(":")
    if last_colon > last_slash:
        return source[:last_colon]
    return source


def _is_root_manifest_source(source: str) -> bool:
    rel = _source_relpath(source)
    return bool(rel) and "/" not in rel and _is_safe_rel_posix(rel)


def _is_fast_loop_candidate(item: dict[str, Any]) -> bool:
    cmd = item.get("command", "")
    source = item.get("source", "")
    if not isinstance(cmd, str) or not isinstance(source, str):
        return False
    if source.endswith(":scripts.test") or source.endswith(":tool.pytest.ini_options"):
        return True
    return cmd in FAST_LOOP_COMMANDS


def _is_outside_gate_candidate(item: dict[str, Any]) -> bool:
    cmd = item.get("command", "")
    if not isinstance(cmd, str):
        return False
    return bool(BENCHMARK_CMD_RE.search(cmd))


def _classify_verification_candidates(
    verification: list[dict[str, Any]],
) -> tuple[list[str], list[str], list[str], list[str]]:
    """Classify verification candidates into (gate_cmds, fast_loop_cmds, outside_gate_cmds, gate_evidence)."""
    gate_cmds: list[str] = []
    seen_gate: set[str] = set()
    gate_evidence: set[str] = set()
    fast_loop_cmds: list[str] = []
    seen_fast: set[str] = set()
    outside_gate_cmds: list[str] = []
    seen_outside: set[str] = set()

    for item in verification:
        if not isinstance(item, dict):
            continue
        cmd = item.get("command")
        source = item.get("source")
        if not isinstance(cmd, str) or not cmd or not isinstance(source, str) or not source:
            continue

        if not _is_root_manifest_source(source):
            continue

        if _is_outside_gate_candidate(item):
            if cmd not in seen_outside:
                seen_outside.add(cmd)
                outside_gate_cmds.append(cmd)
            continue

        if cmd not in seen_gate:
            seen_gate.add(cmd)
            gate_cmds.append(cmd)
        rel = _source_relpath(source)
        if _is_safe_rel_posix(rel):
            gate_evidence.add(rel)

        if _is_fast_loop_candidate(item) and cmd not in seen_fast:
            seen_fast.add(cmd)
            fast_loop_cmds.append(cmd)

    return gate_cmds, fast_loop_cmds, sorted(outside_gate_cmds), sorted(gate_evidence)


def render_overlay(proposal: dict[str, Any]) -> str | None:
    """Render minimal deterministic `.agents/workflow.md` overlay from a proposal, or None."""
    sections: list[str] = []

    # 1. Tracker
    identity = proposal.get("identity") or {}
    forge = identity.get("forge", "unknown")
    host = identity.get("host", "")
    owner = identity.get("owner", "")
    repo = identity.get("repo", "")
    if forge == "github" and owner and repo:
        sections.append(f"## Tracker\n\n- Forge: GitHub (`{owner}/{repo}`)")
    elif forge == "gitea" and host and owner and repo:
        sections.append(f"## Tracker\n\n- Forge: Gitea (`https://{host}/{owner}/{repo}`)")

    # 2. Verification (omit Performance per G4; omit Escalate/Review rules/Docs/Design/Outward actions)
    candidates = proposal.get("candidates") or {}
    verification = candidates.get("verification") or []
    gate_cmds, fast_loop_cmds, outside_gate_cmds, _ = _classify_verification_candidates(verification)

    verif_lines: list[str] = []
    gate_cmd = gate_cmds[0] if len(gate_cmds) == 1 else None
    if gate_cmd:
        verif_lines.append(f"- Gate: `{gate_cmd}`")
    if len(fast_loop_cmds) == 1 and fast_loop_cmds[0] != gate_cmd:
        verif_lines.append(f"- Fast loop: `{fast_loop_cmds[0]}`")
    if outside_gate_cmds:
        formatted_outside = ", ".join(f"`{cmd}`" for cmd in outside_gate_cmds)
        verif_lines.append(f"- Outside gate: {formatted_outside}")
    if verif_lines:
        sections.append("## Verification\n\n" + "\n".join(verif_lines))

    # 7. Conventions (Escalate, Review rules, Docs, Design omitted: no discoverable evidence)
    conv_lines: list[str] = []
    raw_prefixes = candidates.get("branch_prefixes") or []
    prefix_set = {
        item["prefix"]
        for item in raw_prefixes
        if isinstance(item, dict) and isinstance(item.get("prefix"), str) and item["prefix"]
    }
    if prefix_set:
        ordered = [p for p in BRANCH_PREFIX_ORDER if p in prefix_set]
        extras = sorted(p for p in prefix_set if p not in BRANCH_PREFIX_ORDER)
        formatted_prefixes = ", ".join(f"`{p}`" for p in ordered + extras)
        conv_lines.append(f"- Branch prefixes: {formatted_prefixes}")

    commit_style = candidates.get("commit_style")
    if isinstance(commit_style, dict) and commit_style.get("value") == "Conventional Commits":
        conv_lines.append("- Commit style: Conventional Commits")

    if conv_lines:
        sections.append("## Conventions\n\n" + "\n".join(conv_lines))

    if not sections:
        return None
    return "\n\n".join(sections).replace("\r\n", "\n") + "\n"


def compute_digests(proposal: dict[str, Any]) -> dict[str, str | None]:
    """Compute SHA-256 digests for overlay text and canonical proposal JSON."""
    overlay = proposal.get("overlay")
    overlay_sha256: str | None = None
    if isinstance(overlay, dict) and isinstance(overlay.get("text"), str):
        overlay_sha256 = hashlib.sha256(overlay["text"].encode("utf-8")).hexdigest()

    body = {k: v for k, v in proposal.items() if k != "proposal_digest"}
    if isinstance(overlay, dict) and overlay_sha256 is not None:
        body["overlay"] = {**overlay, "sha256": overlay_sha256}

    canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    proposal_digest = hashlib.sha256(canonical).hexdigest()
    return {
        "overlay_sha256": overlay_sha256,
        "proposal_digest": proposal_digest,
    }


def build_proposal(root: pathlib.Path, verbose: bool = False) -> dict[str, Any]:
    """Run bounded read-only discovery on root and return a validated proposal dict."""
    resolved = root.resolve()
    repo_root, is_git, identity, unknowns, conflicts = discover_git_identity(resolved, verbose=verbose)

    overlay_path = repo_root / ".agents" / "workflow.md"
    has_overlay = (
        not (repo_root / ".agents").is_symlink()
        and not overlay_path.is_symlink()
        and overlay_path.is_file()
    )

    scanned, scan_unknowns = _scan_allowlisted_files(repo_root, verbose=verbose)
    unknowns.extend(scan_unknowns)

    ecosystems: dict[tuple[str, str], dict[str, Any]] = {}
    ci_files: list[str] = []
    docs: list[str] = []
    verification: list[dict[str, str]] = []
    branch_prefixes: list[dict[str, str]] = []
    seen_prefixes: set[tuple[str, str]] = set()
    commit_style: dict[str, str] | None = None
    evidence: list[dict[str, Any]] = []
    ci_count = 0

    for rel_posix, full_path in scanned:
        raw, ev, read_unknown = _read_bounded_file(rel_posix, full_path)
        if read_unknown is not None:
            unknowns.append(read_unknown)
        if raw is None or ev is None:
            continue

        evidence.append(ev)
        text = raw.decode("utf-8", errors="replace")
        parent_dir = posixpath.dirname(rel_posix)
        name = posixpath.basename(rel_posix)

        if parent_dir in CI_WORKFLOW_DIRS and name.endswith(".yml"):
            ci_files.append(rel_posix)
            ci_count = _discover_ci_file(rel_posix, text, verification, unknowns, ci_count)
        elif parent_dir == "" and name in DOC_NAMES:
            docs.append(rel_posix)
            commit_style = _discover_doc(rel_posix, text, branch_prefixes, seen_prefixes, commit_style)
        elif name == "package.json":
            _discover_package_json(rel_posix, text, ecosystems, verification, unknowns)
        elif name == "tsconfig.json":
            _register_ecosystem(ecosystems, "javascript", _eco_root_of(rel_posix), rel_posix)
        elif name == "pyproject.toml":
            _discover_pyproject_toml(rel_posix, text, ecosystems, verification, unknowns)
        elif name == "Cargo.toml":
            _discover_cargo_toml(rel_posix, text, ecosystems, verification, unknowns)
        elif name == "go.mod":
            _discover_go_mod(rel_posix, text, ecosystems, verification, unknowns)
        elif name == "go.work":
            _discover_go_work(rel_posix, text, ecosystems)
        elif name in {"Makefile", "justfile"}:
            _discover_task_runner(rel_posix, name, text, verification)

    eco_list = [
        {
            "language": rec["language"],
            "root": rec["root"],
            "manifests": sorted(rec["manifests"]),
            "workspace_markers": sorted(rec["workspace_markers"]),
        }
        for _, rec in sorted(ecosystems.items())
    ]

    # Always note that forge labels cannot be discovered offline.
    unknowns.append({
        "id": "labels",
        "detail": "Forge labels need network access.",
    })

    if not eco_list:
        unknowns.append({
            "id": "unsupported-project",
            "detail": "No supported ecosystem manifests detected.",
        })
    else:
        is_monorepo = any(eco["workspace_markers"] or eco["root"] != "." for eco in eco_list)
        if is_monorepo:
            unknowns.append({
                "id": "monorepo",
                "detail": "Monorepo or workspace layout detected; confirm root vs per-package verification scope.",
            })

        languages = sorted({eco["language"] for eco in eco_list})
        if len(languages) > 1:
            eco_manifests = sorted({m for eco in eco_list for m in eco["manifests"]})
            conflicts.append({
                "id": "multiple-ecosystems",
                "detail": f"Multiple ecosystems detected ({', '.join(languages)}).",
                "evidence": eco_manifests,
            })

    gate_cmds, _, _, gate_evidence = _classify_verification_candidates(verification)
    if len(gate_cmds) >= 2:
        shown = ", ".join(gate_cmds[:5])
        suffix = f" (+{len(gate_cmds) - 5} more)" if len(gate_cmds) > 5 else ""
        conflicts.append({
            "id": "competing-verification-candidates",
            "detail": f"Multiple competing verification candidates detected ({shown}{suffix}); Gate omitted.",
            "evidence": gate_evidence,
        })

    proposal: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "status": "no-overlay-needed",
        "identity": identity,
        "facts": {
            "root": ".",
            "is_git": is_git,
            "has_overlay": has_overlay,
            "ecosystems": eco_list,
            "ci_files": sorted(ci_files),
            "docs": sorted(docs),
        },
        "candidates": {
            "verification": verification,
            "branch_prefixes": branch_prefixes,
            "commit_style": commit_style,
        },
        "unknowns": unknowns,
        "conflicts": conflicts,
        "evidence": sorted(evidence, key=lambda e: e["path"]),
        "overlay": None,
        "proposal_digest": None,
    }

    overlay_text = render_overlay(proposal)
    if overlay_text:
        proposal["status"] = "proposed"
        proposal["overlay"] = {
            "text": overlay_text,
            "sha256": hashlib.sha256(overlay_text.encode("utf-8")).hexdigest(),
        }
    else:
        proposal["status"] = "no-overlay-needed"
        proposal["overlay"] = None

    digests = compute_digests(proposal)
    proposal["proposal_digest"] = digests["proposal_digest"]
    return proposal


def validate_proposal(
    data: Any,
    *,
    check_digests: bool = True,
    check_evidence_paths: bool = True,
) -> list[str]:
    """Validate proposal document shape and safety invariants. Returns a list of errors."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["Proposal root must be a JSON object."]

    sv = data.get("schema_version")
    if isinstance(sv, bool) or sv != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION}.")

    status = data.get("status")
    if not isinstance(status, str) or status not in VALID_STATUSES:
        errors.append(f"Invalid status: {status!r}.")

    identity = data.get("identity")
    if not isinstance(identity, dict):
        errors.append("identity must be an object.")
    else:
        forge = identity.get("forge")
        if not isinstance(forge, str) or forge not in VALID_FORGES:
            errors.append(f"Invalid identity.forge: {forge!r}.")
        for field in ("host", "owner", "repo", "canonical_id"):
            if not isinstance(identity.get(field), str):
                errors.append(f"identity.{field} must be a string.")
        checkout_id = identity.get("checkout_id")
        if not isinstance(checkout_id, str) or not SHA256_RE.match(checkout_id):
            errors.append("identity.checkout_id must be a 64-char hex sha256.")

    facts = data.get("facts")
    if not isinstance(facts, dict):
        errors.append("facts must be an object.")
    else:
        if facts.get("root") != ".":
            errors.append("facts.root must be '.'.")
        for bfield in ("is_git", "has_overlay"):
            if not isinstance(facts.get(bfield), bool):
                errors.append(f"facts.{bfield} must be a boolean.")
        ecos = facts.get("ecosystems")
        if not isinstance(ecos, list):
            errors.append("facts.ecosystems must be a list.")
        else:
            for idx, eco in enumerate(ecos):
                if not isinstance(eco, dict):
                    errors.append(f"facts.ecosystems[{idx}] must be an object.")
                    continue
                lang = eco.get("language")
                if not isinstance(lang, str) or lang not in VALID_LANGUAGES:
                    errors.append(f"facts.ecosystems[{idx}].language invalid.")
                if not _is_safe_rel_posix(eco.get("root", ""), allow_dot=True):
                    errors.append(f"facts.ecosystems[{idx}].root must be a safe relative POSIX path.")
                manifests = eco.get("manifests")
                if not isinstance(manifests, list) or not all(
                    _is_safe_rel_posix(m) for m in manifests
                ):
                    errors.append(f"facts.ecosystems[{idx}].manifests must contain safe relative paths.")
                markers = eco.get("workspace_markers")
                if not isinstance(markers, list) or not all(isinstance(m, str) for m in markers):
                    errors.append(f"facts.ecosystems[{idx}].workspace_markers must be a list of strings.")
        for lfield in ("ci_files", "docs"):
            items = facts.get(lfield)
            if not isinstance(items, list) or not all(_is_safe_rel_posix(p) for p in items):
                errors.append(f"facts.{lfield} must be a list of safe relative POSIX paths.")

    candidates = data.get("candidates")
    if not isinstance(candidates, dict):
        errors.append("candidates must be an object.")
    else:
        verif = candidates.get("verification")
        if not isinstance(verif, list):
            errors.append("candidates.verification must be a list.")
        else:
            for idx, item in enumerate(verif):
                if not isinstance(item, dict):
                    errors.append(f"candidates.verification[{idx}] must be an object.")
                    continue
                if not isinstance(item.get("command"), str) or not item["command"]:
                    errors.append(f"candidates.verification[{idx}].command must be non-empty.")
                if not isinstance(item.get("source"), str) or not item["source"]:
                    errors.append(f"candidates.verification[{idx}].source must be non-empty.")
                if item.get("confidence") != "candidate":
                    errors.append(f"candidates.verification[{idx}].confidence must be 'candidate'.")

        prefixes = candidates.get("branch_prefixes")
        if not isinstance(prefixes, list):
            errors.append("candidates.branch_prefixes must be a list.")
        else:
            for idx, item in enumerate(prefixes):
                if not isinstance(item, dict):
                    errors.append(f"candidates.branch_prefixes[{idx}] must be an object.")
                    continue
                if not isinstance(item.get("prefix"), str) or not item["prefix"]:
                    errors.append(f"candidates.branch_prefixes[{idx}].prefix must be non-empty.")
                if not isinstance(item.get("source"), str) or not item["source"]:
                    errors.append(f"candidates.branch_prefixes[{idx}].source must be non-empty.")

        cstyle = candidates.get("commit_style")
        if cstyle is not None:
            if not isinstance(cstyle, dict):
                errors.append("candidates.commit_style must be an object or null.")
            else:
                if not isinstance(cstyle.get("value"), str) or not cstyle["value"]:
                    errors.append("candidates.commit_style.value must be non-empty.")
                if not isinstance(cstyle.get("source"), str) or not cstyle["source"]:
                    errors.append("candidates.commit_style.source must be non-empty.")
                if cstyle.get("confidence") != "candidate":
                    errors.append("candidates.commit_style.confidence must be 'candidate'.")

    unknowns = data.get("unknowns")
    if not isinstance(unknowns, list):
        errors.append("unknowns must be a list.")
    else:
        for idx, item in enumerate(unknowns):
            if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"] or not isinstance(item.get("detail"), str) or not item["detail"]:
                errors.append(f"unknowns[{idx}] must have non-empty id and detail.")

    conflicts = data.get("conflicts")
    if not isinstance(conflicts, list):
        errors.append("conflicts must be a list.")
    else:
        for idx, item in enumerate(conflicts):
            if not isinstance(item, dict):
                errors.append(f"conflicts[{idx}] must be an object.")
                continue
            if not isinstance(item.get("id"), str) or not item["id"]:
                errors.append(f"conflicts[{idx}].id must be non-empty.")
            if not isinstance(item.get("detail"), str) or not item["detail"]:
                errors.append(f"conflicts[{idx}].detail must be non-empty.")
            ev = item.get("evidence")
            if not isinstance(ev, list) or not all(_is_safe_rel_posix(p) for p in ev):
                errors.append(f"conflicts[{idx}].evidence must be a list of safe relative POSIX paths.")

    evidence = data.get("evidence")
    if not isinstance(evidence, list):
        errors.append("evidence must be a list.")
    else:
        for idx, item in enumerate(evidence):
            if not isinstance(item, dict):
                errors.append(f"evidence[{idx}] must be an object.")
                continue
            path = item.get("path")
            if check_evidence_paths:
                if not isinstance(path, str) or not _is_safe_rel_posix(path) or _is_forbidden_relpath(path):
                    errors.append(f"evidence[{idx}].path must be a safe non-secret relative POSIX path.")
            else:
                if not isinstance(path, str) or not path:
                    errors.append(f"evidence[{idx}].path must be a non-empty string.")
            nbytes = item.get("bytes")
            if isinstance(nbytes, bool) or not isinstance(nbytes, int) or nbytes < 0:
                errors.append(f"evidence[{idx}].bytes must be a non-negative integer.")
            digest = item.get("sha256")
            if not isinstance(digest, str) or not SHA256_RE.fullmatch(digest):
                errors.append(f"evidence[{idx}].sha256 must be a 64-character lowercase hex digest.")

    overlay = data.get("overlay")
    overlay_valid = False
    if status == "proposed":
        if not isinstance(overlay, dict):
            errors.append("overlay must be an object when status is 'proposed'.")
        else:
            text = overlay.get("text")
            sha = overlay.get("sha256")
            if not isinstance(text, str) or not text:
                errors.append("overlay.text must be a non-empty string.")
            elif "\r" in text or not text.endswith("\n") or text.endswith("\n\n"):
                errors.append("overlay.text must use LF newlines and end with a single trailing newline.")
            if not isinstance(sha, str) or not SHA256_RE.fullmatch(sha):
                errors.append("overlay.sha256 must be a 64-character lowercase hex digest.")
            elif isinstance(text, str) and text:
                if check_digests:
                    expected_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
                    if sha != expected_sha:
                        errors.append("overlay.sha256 does not match overlay.text.")
                    else:
                        overlay_valid = True
                else:
                    overlay_valid = True
    elif status == "no-overlay-needed":
        if overlay is not None:
            errors.append("overlay must be null when status is 'no-overlay-needed'.")
        else:
            overlay_valid = True
    elif overlay is not None and not isinstance(overlay, dict):
        errors.append("overlay must be null or an object.")

    proposal_digest = data.get("proposal_digest")
    if not isinstance(proposal_digest, str) or not SHA256_RE.fullmatch(proposal_digest):
        errors.append("proposal_digest must be a 64-character lowercase hex digest.")
    elif check_digests and overlay_valid:
        expected_digest = compute_digests(data)["proposal_digest"]
        if proposal_digest != expected_digest:
            errors.append("proposal_digest does not match canonical proposal contents.")

    return errors


def _apply_result(
    status: str,
    reason: str | None,
    overlay_sha256: str | None = None,
) -> dict[str, Any]:
    return {
        "mode": "apply",
        "status": status,
        "reason": reason,
        "path": OVERLAY_RELPATH,
        "overlay_sha256": overlay_sha256,
    }


def _verify_evidence_fresh(repo_root: pathlib.Path, evidence: list[dict[str, Any]]) -> bool:
    for item in evidence:
        rel_path = item.get("path")
        expected_sha = item.get("sha256")
        if not isinstance(rel_path, str) or not _is_safe_rel_posix(rel_path) or _is_forbidden_relpath(rel_path):
            return False
        if not isinstance(expected_sha, str) or not SHA256_RE.fullmatch(expected_sha):
            return False

        parts = pathlib.PurePosixPath(rel_path).parts
        current = repo_root
        for idx, part in enumerate(parts):
            current = current / part
            try:
                st = os.lstat(current)
            except OSError:
                return False
            if stat.S_ISLNK(st.st_mode):
                return False
            if idx < len(parts) - 1:
                if not stat.S_ISDIR(st.st_mode):
                    return False
            else:
                if not stat.S_ISREG(st.st_mode):
                    return False
                if st.st_size > MAX_FILE_BYTES:
                    return False

        try:
            resolved_file = current.resolve()
        except OSError:
            return False
        if resolved_file == repo_root or not resolved_file.is_relative_to(repo_root):
            return False

        try:
            flags = os.O_RDONLY
            if hasattr(os, "O_NOFOLLOW"):
                flags |= os.O_NOFOLLOW
            fd = os.open(current, flags)
            try:
                with os.fdopen(fd, "rb") as fh:
                    fd = -1
                    raw = fh.read(MAX_FILE_BYTES + 1)
            finally:
                if fd != -1:
                    os.close(fd)
        except OSError:
            return False

        if len(raw) > MAX_FILE_BYTES:
            return False
        if hashlib.sha256(raw).hexdigest() != expected_sha:
            return False

    # Re-scan current allowlisted discovery evidence so newly added relevant files
    # also invalidate the reviewed proposal.
    current_paths, _ = _scan_allowlisted_files(repo_root)
    current_map: dict[str, str] = {}
    for rel_posix, full_path in current_paths:
        _, ev, _ = _read_bounded_file(rel_posix, full_path)
        if ev is not None:
            current_map[ev["path"]] = ev["sha256"]

    recorded_map = {item["path"]: item["sha256"] for item in evidence}
    if current_map != recorded_map:
        return False

    return True


def _dir_matches_entry(root_fd: int, name: str, expected_st: os.stat_result) -> bool:
    """Confirm `name` under `root_fd` still refers to the same non-symlink directory inode."""
    try:
        cur_st = os.lstat(name, dir_fd=root_fd)
    except OSError:
        return False
    return (
        stat.S_ISDIR(cur_st.st_mode)
        and not stat.S_ISLNK(cur_st.st_mode)
        and cur_st.st_dev == expected_st.st_dev
        and cur_st.st_ino == expected_st.st_ino
    )


def apply_proposal(proposal_path: pathlib.Path | str, root: pathlib.Path | str) -> dict[str, Any]:
    """Re-validate a reviewed proposal and atomically create .agents/workflow.md."""
    p_path = pathlib.Path(proposal_path)
    root_path = pathlib.Path(root)

    # 1. parse-error
    try:
        raw_text = p_path.read_text(encoding="utf-8")
        data = json.loads(raw_text)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return _apply_result("refused", "parse-error")
    if not isinstance(data, dict):
        return _apply_result("refused", "parse-error")

    overlay_obj = data.get("overlay")
    stored_overlay_sha = (
        overlay_obj.get("sha256")
        if isinstance(overlay_obj, dict) and isinstance(overlay_obj.get("sha256"), str)
        else None
    )

    # 2. schema-mismatch
    if validate_proposal(data, check_digests=False, check_evidence_paths=False):
        return _apply_result("refused", "schema-mismatch", stored_overlay_sha)

    # 3. digest-mismatch
    digests = compute_digests(data)
    if isinstance(overlay_obj, dict):
        if overlay_obj.get("sha256") != digests["overlay_sha256"]:
            return _apply_result("refused", "digest-mismatch", stored_overlay_sha)
    if data.get("proposal_digest") != digests["proposal_digest"]:
        return _apply_result("refused", "digest-mismatch", stored_overlay_sha)

    # Fresh repository root and identity discovery (never cached across propose/apply).
    repo_root, _, fresh_identity, _, _ = discover_git_identity(root_path.resolve())

    # 4. evidence-stale
    if not _verify_evidence_fresh(repo_root, data["evidence"]):
        return _apply_result("refused", "evidence-stale", stored_overlay_sha)

    # 5. identity-mismatch
    prop_identity = data["identity"]
    for field in ("host", "owner", "repo", "canonical_id", "checkout_id"):
        if prop_identity.get(field) != fresh_identity.get(field):
            return _apply_result("refused", "identity-mismatch", stored_overlay_sha)

    # 6 & 7. Open repo_root and .agents with no-follow directory FDs so every
    # check, temp write, hard-link, and cleanup stays bound to the validated inode.
    dir_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_CLOEXEC", 0)
    nofollow_dir_flags = dir_flags | getattr(os, "O_NOFOLLOW", 0)

    root_fd = -1
    agents_fd = -1
    created_agents_dir = False
    created_dest = False
    temp_name: str | None = None
    try:
        try:
            root_fd = os.open(repo_root, dir_flags)
        except OSError:
            return _apply_result("refused", "unsafe-path", stored_overlay_sha)

        try:
            agents_fd = os.open(".agents", nofollow_dir_flags, dir_fd=root_fd)
        except FileNotFoundError:
            agents_fd = -1
        except OSError:
            return _apply_result("refused", "unsafe-path", stored_overlay_sha)

        if agents_fd != -1:
            try:
                os.lstat("workflow.md", dir_fd=agents_fd)
                return _apply_result("refused", "overlay-exists", stored_overlay_sha)
            except FileNotFoundError:
                pass
            except OSError:
                return _apply_result("refused", "unsafe-path", stored_overlay_sha)

        # 9. no-overlay (checked before touching disk)
        if data["status"] == "no-overlay-needed" or not isinstance(overlay_obj, dict):
            return _apply_result("refused", "no-overlay", None)

        overlay_bytes = overlay_obj["text"].encode("utf-8")
        overlay_sha256 = overlay_obj["sha256"]

        # 8. Atomic create-only write bound to validated agents_fd
        if agents_fd == -1:
            try:
                os.mkdir(".agents", 0o755, dir_fd=root_fd)
                created_agents_dir = True
            except FileExistsError:
                pass
            except OSError:
                return _apply_result("refused", "unsafe-path", overlay_sha256)

            try:
                agents_fd = os.open(".agents", nofollow_dir_flags, dir_fd=root_fd)
            except OSError:
                return _apply_result("refused", "unsafe-path", overlay_sha256)

            if created_agents_dir:
                os.fchmod(agents_fd, 0o755)
            else:
                try:
                    os.lstat("workflow.md", dir_fd=agents_fd)
                    return _apply_result("refused", "overlay-exists", overlay_sha256)
                except FileNotFoundError:
                    pass
                except OSError:
                    return _apply_result("refused", "unsafe-path", overlay_sha256)

        try:
            agents_stat = os.fstat(agents_fd)
            candidate_temp = f".workflow.md.tmp.{os.getpid()}.{secrets.token_hex(8)}"
            file_flags = (
                os.O_CREAT
                | os.O_EXCL
                | os.O_WRONLY
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_CLOEXEC", 0)
            )
            fd = os.open(candidate_temp, file_flags, 0o644, dir_fd=agents_fd)
            temp_name = candidate_temp
            try:
                os.fchmod(fd, 0o644)
                temp_stat = os.fstat(fd)
                with os.fdopen(fd, "wb") as fh:
                    fd = -1
                    fh.write(overlay_bytes)
                    fh.flush()
                    os.fsync(fh.fileno())
            finally:
                if fd != -1:
                    os.close(fd)

            if not _dir_matches_entry(root_fd, ".agents", agents_stat):
                return _apply_result("refused", "unsafe-path", overlay_sha256)

            try:
                os.link(temp_name, "workflow.md", src_dir_fd=agents_fd, dst_dir_fd=agents_fd)
            except FileExistsError:
                return _apply_result("refused", "destination-created", overlay_sha256)
        except OSError:
            return _apply_result("refused", "unsafe-path", overlay_sha256)

        if not _dir_matches_entry(root_fd, ".agents", agents_stat):
            try:
                linked_st = os.lstat("workflow.md", dir_fd=agents_fd)
                if (
                    linked_st.st_dev == temp_stat.st_dev
                    and linked_st.st_ino == temp_stat.st_ino
                ):
                    os.unlink("workflow.md", dir_fd=agents_fd)
            except OSError:
                pass
            return _apply_result("refused", "unsafe-path", overlay_sha256)

        created_dest = True
    finally:
        if temp_name is not None and agents_fd != -1:
            try:
                os.unlink(temp_name, dir_fd=agents_fd)
            except FileNotFoundError:
                pass
        if agents_fd != -1:
            os.close(agents_fd)
        if created_agents_dir and not created_dest and root_fd != -1:
            try:
                os.rmdir(".agents", dir_fd=root_fd)
            except OSError:
                pass
        if root_fd != -1:
            os.close(root_fd)

    return _apply_result("created", None, overlay_sha256)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Bounded project discovery and atomic overlay apply for agent-kit."
    )
    parser.add_argument(
        "--root",
        default=".",
        help="Target repository directory (default: current working directory).",
    )
    parser.add_argument(
        "--apply",
        metavar="FILE",
        help="Apply a reviewed proposal JSON file to create .agents/workflow.md.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Emit diagnostic messages to stderr.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = pathlib.Path(args.root)
    if not root.exists():
        print(f"ERROR: Root path does not exist: {args.root}", file=sys.stderr)
        return 1
    if not root.is_dir():
        print(f"ERROR: Root path is not a directory: {args.root}", file=sys.stderr)
        return 1

    if args.apply is not None:
        result = apply_proposal(pathlib.Path(args.apply), root)
        print(json.dumps(result, indent=2))
        return 0 if result["status"] == "created" else 1

    proposal = build_proposal(root, verbose=args.verbose)
    errors = validate_proposal(proposal)
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1

    print(json.dumps(proposal, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
