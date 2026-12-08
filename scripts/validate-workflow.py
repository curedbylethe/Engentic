#!/usr/bin/env python3
"""Deterministic workflow, plan, skill, and typed artifact validator (Python 3 stdlib only).

Note: Declarative schemas/*.schema.json files exist for editor ergonomics; this script
implements explicit typed structural checks in Python stdlib rather than full JSON Schema
Draft 2020-12 validation.
"""

from __future__ import annotations

import argparse
import ctypes
import errno
import json
import os
import pathlib
import posixpath
import re
import subprocess
import sys
import tempfile
import urllib.parse
from typing import Any, Mapping

HYGIENE_RE = re.compile(
    r"(~/|/Users/|/home/|\.opencode|REVIEW-|STAGE-[0-9]|GAPS\.md|OPEN-QUESTIONS|\b[GQ]-[0-9]+\b|\b[A-Z][A-Z0-9]+-[0-9]{1,6}\b)"
)
ALLOWED_PUBLIC_TOKENS = {"SHA-256", "UTF-8", "CC-BY", "ASCII-7", "ISO-8601"}

REQUIRED_STAGE_HEADINGS = [
    "Scope",
    "Acceptance criteria covered",
    "Dependencies",
    "Gaps resolved here",
    "Context",
    "Verification",
    "What the agent must not do",
    "Definition of done",
    "Open questions carried",
]


SAFE_SEGMENT_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,99}$")
SAFE_HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?$")
SAFE_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,79}$")
LINEAR_KEY_RE = re.compile(r"^[A-Z][A-Z0-9]*-[0-9]+$")


def git_plan_identity(repo_root: pathlib.Path) -> dict[str, str]:
    """Find the root commit or the explicitly pinned repository identity."""
    hint = "Pin Repo-ID under ## Identity in .agents/workflow.md"

    def git(*args: str) -> subprocess.CompletedProcess[str]:
        try:
            return subprocess.run(["git", "-C", str(repo_root), *args], capture_output=True, text=True, timeout=30)
        except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
            raise ValueError(f"Git is missing or unavailable. {hint}.") from exc

    top = git("rev-parse", "--show-toplevel")
    if top.returncode:
        raise ValueError(f"Not a git repository. {hint}.")
    overlay = pathlib.Path(top.stdout.strip()) / ".agents" / "workflow.md"
    pin = None
    if overlay.is_file():
        section = re.search(r"(?ms)^## Identity\s*$\n(.*?)(?=^## |\Z)", overlay.read_text(encoding="utf-8"))
        if section:
            match = re.search(r"(?m)^\s*(?:-\s*)?Repo-ID:\s*(.*?)\s*$", section.group(1))
            if match:
                pin = match.group(1)
                if not re.fullmatch(r"[0-9a-f]{40}", pin):
                    raise ValueError("Invalid Repo-ID pin; expected 40 lowercase hex characters.")
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir")
    if common.returncode:
        common = git("rev-parse", "--git-common-dir")
    common_path = pathlib.Path(common.stdout.strip())
    if not common_path.is_absolute():
        common_path = repo_root / common_path
    common_path = common_path.resolve()
    name = common_path.parent.name if common_path.name == ".git" else common_path.name.removesuffix(".git")
    name = re.sub(r"[^a-z0-9._-]", "-", name.lower()).strip("._-")[:100] or "repo"
    if pin:
        repo_id, source = pin, "pinned"
    else:
        shallow = git("rev-parse", "--is-shallow-repository")
        if shallow.stdout.strip() == "true":
            raise ValueError(f"Shallow repository; run git fetch --unshallow. {hint}.")
        root = git("rev-list", "--first-parent", "--max-parents=0", "HEAD")
        lines = root.stdout.splitlines()
        if root.returncode or not lines or not re.fullmatch(r"[0-9a-f]{40}", lines[-1]):
            raise ValueError(f"Repository has no usable root commit. {hint}.")
        repo_id, source = lines[-1], "git"
    return {"repo_id": repo_id, "root12": repo_id[:12], "name": name, "source": source}


def _validate_path_segment(seg: str, label: str) -> str:
    low = seg.strip().lower()
    if not low or low in {".", ".."} or ".." in low or "/" in low or "\\" in low:
        raise ValueError(f"Unsafe {label} path segment: {seg!r}")
    if not SAFE_SEGMENT_RE.fullmatch(low):
        raise ValueError(f"Invalid {label} path segment: {seg!r}")
    return low


def parse_remote_identity(remote_url: str) -> dict[str, Any]:
    """Parse an SSH or HTTP(S) git remote URL into canonical safe forge/owner/repo components."""
    if not isinstance(remote_url, str) or not remote_url.strip():
        raise ValueError("Remote URL must be a non-empty string")
    raw = remote_url.strip()
    if any(ch.isspace() or ord(ch) < 32 for ch in raw):
        raise ValueError(f"Malformed remote URL (whitespace or control characters): {remote_url!r}")

    scheme = ""
    host = ""
    port: int | None = None
    path_str = ""

    if "://" in raw:
        parsed = urllib.parse.urlsplit(raw)
        scheme = parsed.scheme.lower()
        if scheme not in {"http", "https", "ssh", "git"}:
            raise ValueError(f"Unsupported remote URL scheme {scheme!r}: {remote_url!r}")
        if not parsed.hostname:
            raise ValueError(f"Remote URL missing host: {remote_url!r}")
        host = parsed.hostname.lower()
        try:
            port = parsed.port
        except ValueError as exc:
            raise ValueError(f"Invalid port in remote URL {remote_url!r}") from exc
        path_str = parsed.path
    else:
        # SCP-like syntax: [user@]host:owner/repo[.git]
        m = re.fullmatch(r"(?:[^@/:]+@)?([^:/]+):(.+)", raw)
        if not m:
            raise ValueError(f"Malformed git remote URL: {remote_url!r}")
        scheme = "ssh"
        host = m.group(1).lower()
        path_str = m.group(2)

    if not SAFE_HOST_RE.fullmatch(host) or ".." in host:
        raise ValueError(f"Unsafe or malformed remote host: {host!r}")

    default_ports = {"http": 80, "https": 443, "ssh": 22, "git": 9418}
    host_dir = host if (port is None or default_ports.get(scheme) == port) else f"{host}_{port}"

    cleaned_path = path_str.strip("/")
    if cleaned_path.lower().endswith(".git"):
        cleaned_path = cleaned_path[:-4]
    cleaned_path = cleaned_path.strip("/")
    parts = cleaned_path.split("/") if cleaned_path else []
    if len(parts) < 2:
        raise ValueError(f"Remote URL must include owner and repository segments: {remote_url!r}")

    safe_parts = [_validate_path_segment(part, "remote") for part in parts]
    owner_segments = safe_parts[:-1]
    repo = safe_parts[-1]
    return {
        "host": host,
        "host_dir": host_dir,
        "owner_segments": owner_segments,
        "owner": "/".join(owner_segments),
        "repo": repo,
        "canonical_id": f"{host_dir}/{'/'.join(owner_segments)}/{repo}",
    }


def resolve_plan_root(
    home: pathlib.Path | None = None,
    env: Mapping[str, str] | None = None,
) -> pathlib.Path:
    """Resolve <plan-root> per WORKFLOW.md section 0 precedence."""
    environ = os.environ if env is None else env
    override = environ.get("AGENT_KIT_PLAN_DIR", "").strip()
    if override:
        return pathlib.Path(override).expanduser()
    h = (home or pathlib.Path.home()).expanduser()
    return h / ".agents" / "plans"


def _parse_forge_issue_ref(issue_ref: str) -> dict[str, Any]:
    """Parse and strictly validate a forge issue reference, preserving embedded repo identity."""
    if not isinstance(issue_ref, str) or not issue_ref.strip():
        raise ValueError("Issue reference must be a non-empty string")
    ref = issue_ref.strip()
    if any(ch.isspace() or ord(ch) < 32 for ch in ref):
        raise ValueError(f"Malformed issue reference (whitespace or control characters): {issue_ref!r}")

    # 1. Bare issue number: #123 or 123
    m = re.fullmatch(r"#?([0-9]+)", ref)
    if m:
        num = int(m.group(1))
        if num > 0:
            return {
                "kind": "bare",
                "number": num,
                "identity": None,
                "owner_segments": None,
                "repo": None,
            }
        raise ValueError(f"Issue number must be positive: {issue_ref!r}")

    # 2. Full issue/PR URL: http(s)://host[:port]/owner[/sub...]/repo/(issues|pulls|pull)/N
    if "://" in ref:
        parsed = urllib.parse.urlsplit(ref)
        scheme = parsed.scheme.lower()
        if scheme not in {"http", "https"}:
            raise ValueError(f"Unsupported issue URL scheme {scheme!r}: {issue_ref!r}")
        if not parsed.hostname:
            raise ValueError(f"Issue URL missing host: {issue_ref!r}")
        host = parsed.hostname.lower()
        if not SAFE_HOST_RE.fullmatch(host) or ".." in host:
            raise ValueError(f"Unsafe or malformed issue URL host: {host!r}")
        try:
            port = parsed.port
        except ValueError as exc:
            raise ValueError(f"Invalid port in issue URL {issue_ref!r}") from exc
        default_ports = {"http": 80, "https": 443}
        host_dir = host if (port is None or default_ports.get(scheme) == port) else f"{host}_{port}"

        raw_path = parsed.path.strip("/")
        raw_parts = raw_path.split("/") if raw_path else []
        if not raw_parts or any(not part or part in {".", ".."} for part in raw_parts):
            raise ValueError(f"Unsafe or malformed issue URL path: {issue_ref!r}")

        if (
            len(raw_parts) >= 5
            and raw_parts[-3] == "-"
            and raw_parts[-2].lower() in {"issues", "merge_requests"}
            and re.fullmatch(r"[0-9]+", raw_parts[-1])
        ):
            repo_parts = raw_parts[:-3]
            num = int(raw_parts[-1])
        elif (
            len(raw_parts) >= 4
            and raw_parts[-2].lower() in {"issues", "pulls", "pull"}
            and re.fullmatch(r"[0-9]+", raw_parts[-1])
        ):
            repo_parts = raw_parts[:-2]
            num = int(raw_parts[-1])
        else:
            raise ValueError(f"Unrecognized issue URL path structure: {issue_ref!r}")

        if num <= 0:
            raise ValueError(f"Issue number must be positive: {issue_ref!r}")
        if len(repo_parts) < 2:
            raise ValueError(f"Issue URL must include owner and repository segments: {issue_ref!r}")

        safe_parts = [_validate_path_segment(part, "issue URL") for part in repo_parts]
        owner_segments = safe_parts[:-1]
        repo = safe_parts[-1]
        ident = {
            "host": host,
            "host_dir": host_dir,
            "owner_segments": owner_segments,
            "owner": "/".join(owner_segments),
            "repo": repo,
            "canonical_id": f"{host_dir}/{'/'.join(owner_segments)}/{repo}",
        }
        return {
            "kind": "url",
            "number": num,
            "identity": ident,
            "owner_segments": owner_segments,
            "repo": repo,
        }

    # 3. Qualified repo reference: owner[/sub...]/repo#N
    if "#" in ref:
        if ref.count("#") != 1:
            raise ValueError(f"Malformed qualified issue reference: {issue_ref!r}")
        repo_part, num_str = ref.split("#", 1)
        if not re.fullmatch(r"[0-9]+", num_str):
            raise ValueError(f"Invalid issue number in qualified reference: {issue_ref!r}")
        num = int(num_str)
        if num <= 0:
            raise ValueError(f"Issue number must be positive: {issue_ref!r}")
        if not repo_part or repo_part.startswith("/") or repo_part.endswith("/") or "//" in repo_part or "\\" in repo_part:
            raise ValueError(f"Malformed repository qualifier in issue reference: {issue_ref!r}")
        raw_parts = repo_part.split("/")
        if len(raw_parts) < 2:
            raise ValueError(f"Qualified issue reference must include owner and repository: {issue_ref!r}")
        safe_parts = [_validate_path_segment(part, "issue reference") for part in raw_parts]
        return {
            "kind": "qualified",
            "number": num,
            "identity": None,
            "owner_segments": safe_parts[:-1],
            "repo": safe_parts[-1],
        }

    raise ValueError(f"Unrecognized issue reference: {issue_ref!r}")


def _parse_forge_issue_number(issue_ref: str) -> int:
    return _parse_forge_issue_ref(issue_ref)["number"]


def _extract_header_field(md_path: pathlib.Path, field: str) -> str | None:
    if not md_path.is_file():
        return None
    prefix = f"{field.lower()}:"
    for line in md_path.read_text(encoding="utf-8", errors="replace").splitlines()[:25]:
        stripped = line.strip()
        if stripped.lower().startswith(prefix):
            return stripped.split(":", 1)[1].strip()
    return None


def _remote_identity_or_none(remote_url: str | None) -> dict[str, Any] | None:
    if remote_url:
        try:
            return parse_remote_identity(remote_url)
        except ValueError:
            pass
    return None


def _detect_origin_remote(repo_root: pathlib.Path) -> str | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(repo_root), "remote", "get-url", "origin"],
            capture_output=True, text=True, timeout=30,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    remote = result.stdout.strip()
    return remote if result.returncode == 0 and _remote_identity_or_none(remote) else None


def _legacy_issue_matches(
    recorded: str | None,
    issue_num: int,
    expected_ident: dict[str, Any] | None = None,
    recorded_repo: str | None = None,
) -> bool:
    if not recorded:
        return False
    try:
        parsed = _parse_forge_issue_ref(recorded)
    except ValueError:
        return False
    if parsed["number"] != issue_num:
        return False
    if expected_ident is not None:
        if parsed["kind"] == "url":
            if parsed["identity"]["canonical_id"] != expected_ident["canonical_id"]:
                return False
        elif parsed["kind"] == "qualified":
            if (
                parsed["owner_segments"] != expected_ident["owner_segments"]
                or parsed["repo"] != expected_ident["repo"]
            ):
                return False
        elif recorded_repo and recorded_repo.lower() != "none":
            recorded_ident = _remote_identity_or_none(recorded_repo)
            return bool(recorded_ident and recorded_ident["canonical_id"] == expected_ident["canonical_id"])
    return True



def plan_namespace(plan_root: pathlib.Path, identity: dict[str, str], new_identity: bool = False) -> pathlib.Path:
    matches = sorted(p for p in plan_root.glob(f"*-{identity['root12']}") if p.is_dir())
    if len(matches) > 1:
        raise ValueError(f"Multiple namespaces match repository identity: {', '.join(map(str, matches))}")
    if matches:
        return matches[0]
    if identity['source'] != 'pinned' and not new_identity:
        for sibling in plan_root.glob(f"{identity['name']}-*"):
            if sibling.is_dir() and re.fullmatch(rf"{re.escape(identity['name'])}-[0-9a-f]{{12}}", sibling.name):
                raise ValueError(f"History root changed from {sibling.name[-12:]} to {identity['root12']}; pin Repo-ID under ## Identity in .agents/workflow.md or pass --new-identity.")
    return plan_root / f"{identity['name']}-{identity['root12']}"


def resolve_plan_path(plan_root: pathlib.Path, issue_ref: str | None = None, remote_url: str | None = None,
                      lane: str = 'plan', free_text_slug: str | None = None, discover_legacy: bool = True,
                      repo_root: pathlib.Path | None = None, new_identity: bool = False) -> dict[str, Any]:
    if lane not in {'plan', 'fastlane', 'research'}:
        raise ValueError(f"Unsupported lane {lane!r}")
    if lane == 'research' and issue_ref is not None:
        raise ValueError('Standalone research uses --lane research --slug <slug> without --issue; planning-local research belongs in issue-<N>/RESEARCH.md')
    if issue_ref and LINEAR_KEY_RE.fullmatch(issue_ref.strip()):
        key = issue_ref.strip()
        path = plan_root / (f'PR-{key}' if lane == 'plan' else f'FASTLANE/{key}.md')
        return {'kind': 'linear', 'lane': lane, 'path': str(path), 'canonical_path': str(path), 'source': 'canonical', 'issue': key}
    checkout = repo_root or pathlib.Path.cwd()
    git_identity = git_plan_identity(checkout)
    namespace = plan_namespace(plan_root, git_identity, new_identity)
    remote = parse_remote_identity(remote_url) if remote_url is not None else None
    parsed = _parse_forge_issue_ref(issue_ref) if issue_ref else None
    ident = remote
    if parsed and parsed['kind'] == 'url':
        ident = parsed['identity']
    elif parsed and parsed['kind'] == 'qualified':
        if remote is None:
            raise ValueError('Qualified issue reference requires a remote to identify the forge')
        ident = dict(remote, owner_segments=parsed['owner_segments'], owner='/'.join(parsed['owner_segments']), repo=parsed['repo'])
        ident['canonical_id'] = f"{ident['host_dir']}/{ident['owner']}/{ident['repo']}"
    identity = dict(git_identity)
    if ident:
        identity.update(ident)
    matches_remote = ident['canonical_id'] == remote['canonical_id'] if ident and remote else None
    if parsed:
        number = parsed['number']
        filename = f'issue-{number}'
        canonical = namespace / filename if lane == 'plan' else namespace / 'FASTLANE' / f'{filename}.md'
        issue = f'#{number}'
        issue_header = f"{ident['owner']}/{ident['repo']}#{number}" if ident else issue
        kind = 'forge'
    else:
        if not free_text_slug or not SAFE_SLUG_RE.fullmatch(free_text_slug) or re.fullmatch(r'issue-[0-9]+', free_text_slug):
            raise ValueError(f'Unsafe or invalid slug: {free_text_slug!r}')
        canonical = namespace / free_text_slug if lane == 'plan' else namespace / ('FASTLANE' if lane == 'fastlane' else 'RESEARCH') / f'{free_text_slug}.md'
        kind = 'forge-research' if lane == 'research' else 'forge-free-text'
    metadata = canonical / 'README.md' if lane == 'plan' else canonical
    if canonical.exists():
        recorded_id = _extract_header_field(metadata, 'Repo-ID')
        if recorded_id and recorded_id != git_identity['repo_id']:
            raise ValueError('Plan Repo-ID does not match the current repository identity')
        if parsed:
            recorded_issue = _extract_header_field(metadata, 'Issue') or _extract_header_field(metadata, 'Source')
            if not _legacy_issue_matches(recorded_issue, number, ident, _extract_header_field(metadata, 'Repo')):
                raise ValueError('Plan issue belongs to another repository; use --slug for a separate plan')
    selected, source = canonical, 'canonical'
    if not canonical.exists() and discover_legacy and ident:
        old_root = plan_root.joinpath(ident['host_dir'], *ident['owner_segments'], ident['repo'])
        old = []
        if parsed:
            old.append((old_root / f'PR-{number}' if lane == 'plan' else old_root / 'FASTLANE' / f'PR-{number}.md', 'legacy-namespaced'))
            old.append((plan_root / f"PR-{ident['repo']}-{number}" if lane == 'plan' else plan_root / 'FASTLANE' / f"{ident['repo']}-{number}.md", 'legacy'))
        elif lane == 'fastlane':
            old.append((old_root / 'FASTLANE' / f'{free_text_slug}.md', 'legacy-namespaced'))
            old.append((plan_root / 'FASTLANE' / f"{ident['repo']}-{free_text_slug}.md", 'legacy'))
        for candidate, candidate_source in old:
            if not candidate.exists():
                continue
            meta = candidate / 'README.md' if lane == 'plan' else candidate
            recorded_repo = _extract_header_field(meta, 'Repo')
            recorded_issue = _extract_header_field(meta, 'Issue') or _extract_header_field(meta, 'Source')
            if not recorded_repo or parse_remote_identity(recorded_repo)['canonical_id'] != ident['canonical_id'] or (parsed and not _legacy_issue_matches(recorded_issue, number, ident)):
                raise ValueError(f'Legacy plan {candidate} has a missing or mismatched repository or issue')
            selected, source = candidate, candidate_source
            break
    result = {'kind': kind, 'lane': lane, 'path': str(selected), 'canonical_path': str(canonical), 'source': source, 'identity': identity, 'matches_remote': matches_remote}
    if parsed:
        result.update(issue=issue, issue_header=issue_header)
    return result


def discover_plan_by_branch(plan_root: pathlib.Path, branch: str, remote_url: str | None,
                            repo_root: pathlib.Path | None = None, new_identity: bool = False) -> pathlib.Path | None:
    identity = git_plan_identity(repo_root or pathlib.Path.cwd())
    namespace = plan_namespace(plan_root, identity, new_identity)
    ident = parse_remote_identity(remote_url) if remote_url else None
    candidates = []
    directories = list(namespace.iterdir()) if namespace.is_dir() else []
    if ident:
        old_root = plan_root.joinpath(ident['host_dir'], *ident['owner_segments'], ident['repo'])
        directories += list(old_root.glob('PR-*')) + list(plan_root.glob(f"PR-{ident['repo']}-*"))
        directories += [path for path in plan_root.glob('PR-*') if LINEAR_KEY_RE.fullmatch(path.name[3:])]
    for directory in directories:
        branch_file = directory / 'BRANCH'
        if not directory.is_dir() or not branch_file.is_file() or branch_file.read_text(encoding='utf-8').strip() != branch.strip():
            continue
        metadata = directory / 'README.md'
        recorded_id = _extract_header_field(metadata, 'Repo-ID')
        wrong_id = bool(recorded_id and recorded_id != identity['repo_id'])
        recorded_repo = _extract_header_field(metadata, 'Repo')
        if directory.parent != namespace:
            recorded_ident = _remote_identity_or_none(recorded_repo)
            if wrong_id or not recorded_ident or recorded_ident['canonical_id'] != ident['canonical_id']:
                continue
        elif wrong_id:
            raise ValueError('Plan Repo-ID does not match the current repository identity')
        issue_match = re.fullmatch(r'issue-([1-9][0-9]*)', directory.name)
        if directory.parent == namespace and ident and issue_match and not _legacy_issue_matches(
            _extract_header_field(metadata, 'Issue'), int(issue_match[1]), ident, recorded_repo
        ):
            raise ValueError('Plan issue belongs to another repository; use --slug for a separate plan')
        if directory not in candidates:
            candidates.append(directory)
    if len(candidates) > 1:
        raise ValueError(f"Ambiguous plan directories match branch {branch!r}: {', '.join(map(str, candidates))}")
    return candidates[0] if candidates else None


def _rename_no_replace(source: pathlib.Path, target: pathlib.Path) -> None:
    """Rename atomically without replacing a destination, or fail closed."""
    if os.name == "nt":
        os.rename(source, target)
        return
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin" and hasattr(libc, "renamex_np"):
        rename = libc.renamex_np
        rename.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        result = rename(os.fsencode(source), os.fsencode(target), 4)  # RENAME_EXCL
    elif sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
        rename = libc.renameat2
        rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        result = rename(-100, os.fsencode(source), -100, os.fsencode(target), 1)  # RENAME_NOREPLACE
    else:
        raise OSError(errno.ENOTSUP, "Atomic no-replace rename is unavailable")
    if result:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(target))


def migrate_plans(plan_root: pathlib.Path, repo_root: pathlib.Path, remote_url: str | None,
                  apply: bool = False) -> list[dict[str, str]]:
    if remote_url is None:
        return []
    ident = parse_remote_identity(remote_url)
    identity = git_plan_identity(repo_root)
    namespace = plan_namespace(plan_root, identity)
    old_root = plan_root.joinpath(ident["host_dir"], *ident["owner_segments"], ident["repo"])
    candidates: list[tuple[pathlib.Path, pathlib.Path, int | None]] = []
    for source in sorted(old_root.glob("PR-*")):
        match = re.fullmatch(r"PR-([1-9][0-9]*)", source.name)
        if match and source.is_dir():
            candidates.append((source, namespace / f"issue-{match[1]}", int(match[1])))
    for source in sorted((old_root / "FASTLANE").glob("*.md")):
        match = re.fullmatch(r"PR-([1-9][0-9]*)\.md", source.name)
        if match or SAFE_SLUG_RE.fullmatch(source.stem):
            candidates.append((source, namespace / "FASTLANE" / (f"issue-{match[1]}.md" if match else source.name), int(match[1]) if match else None))
    for source in sorted((old_root / "RESEARCH").glob("*.md")):
        candidates.append((source, namespace / "RESEARCH" / source.name, None))
    for source in sorted(plan_root.glob(f"PR-{ident['repo']}-*")):
        match = re.fullmatch(rf"PR-{re.escape(ident['repo'])}-([1-9][0-9]*)", source.name)
        if match and source.is_dir():
            candidates.append((source, namespace / f"issue-{match[1]}", int(match[1])))
    for source in sorted((plan_root / "FASTLANE").glob(f"{ident['repo']}-*.md")):
        match = re.fullmatch(rf"{re.escape(ident['repo'])}-([1-9][0-9]*)\.md", source.name)
        if match:
            candidates.append((source, namespace / "FASTLANE" / f"issue-{match[1]}.md", int(match[1])))

    checked = []
    target_counts: dict[pathlib.Path, int] = {}
    for source, target, number in candidates:
        meta = source / "README.md" if source.is_dir() else source
        action = "move"
        source_parts = [source] + [plan_root / part for part in source.relative_to(plan_root).parents]
        target_parts = [target] + [plan_root / part for part in target.relative_to(plan_root).parents]
        if any(path.is_symlink() for path in [meta, *source_parts, *target_parts]):
            action = "symlink-refused"
        else:
            recorded_repo = _extract_header_field(meta, "Repo")
            recorded_ident = _remote_identity_or_none(recorded_repo)
            repo_matches = bool(recorded_ident and recorded_ident["canonical_id"] == ident["canonical_id"])
            if source.parent in {plan_root, plan_root / "FASTLANE"} and not repo_matches:
                continue
            recorded_issue = _extract_header_field(meta, "Issue") or _extract_header_field(meta, "Source")
            recorded_id = _extract_header_field(meta, "Repo-ID")
            recorded_target = _extract_header_field(meta, "Target") if source.parent == old_root / "RESEARCH" else None
            if not recorded_repo and recorded_target:
                target_repo, separator, revision = recorded_target.rpartition("@")
                if (not separator or not re.fullmatch(r"[0-9a-fA-F]{7,64}", revision)
                        or target_repo.lower() != f"{ident['owner']}/{ident['repo']}"):
                    action = "repo-mismatch"
            elif not recorded_repo:
                action = "missing-repo-header"
            elif not repo_matches:
                action = "repo-mismatch"
            if action == "move" and recorded_id and recorded_id != identity["repo_id"]:
                action = "identity-mismatch"
            if action == "move" and number and not _legacy_issue_matches(recorded_issue, number, ident):
                action = "issue-mismatch"
        checked.append((source, target, action))
        if action == "move":
            target_counts[target] = target_counts.get(target, 0) + 1
    results = []
    for source, target, action in checked:
        if action == "move":
            if target_counts[target] > 1:
                action = "target-collision"
            elif os.path.lexists(target):
                action = "target-exists"
        if action == "move" and apply:
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                _rename_no_replace(source, target)
                moved_meta = target / "README.md" if target.is_dir() else target
                if not _extract_header_field(moved_meta, "Repo-ID"):
                    content = moved_meta.read_bytes()
                    fd, temporary = tempfile.mkstemp(dir=moved_meta.parent, prefix=".repo-id-")
                    try:
                        with os.fdopen(fd, "wb") as writer:
                            writer.write(f"Repo-ID: {identity['repo_id']}\n".encode() + content)
                        os.chmod(temporary, moved_meta.stat().st_mode & 0o777)
                        os.replace(temporary, moved_meta)
                    finally:
                        if os.path.exists(temporary):
                            os.unlink(temporary)
                action = "moved"
            except OSError as exc:
                action = f"failed: {exc.strerror or exc}"
        results.append({"from": str(source), "to": str(target), "action": action})
    return results


def lint_upstream_text(text: str) -> list[str]:
    violations: list[str] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for match in HYGIENE_RE.finditer(line):
            token = match.group(0)
            if token not in ALLOWED_PUBLIC_TOKENS:
                violations.append(f"line {lineno}: forbidden local/internal token {token!r}")
    return violations


STAGE_FILENAME_RE = re.compile(r"^STAGE-(\d{2})-[A-Za-z0-9][A-Za-z0-9._-]*\.md$")
STAGE_TOKEN_RE = re.compile(r"^(?:stage[-\s]*)?(\d+)(?:-[A-Za-z0-9._-]+(?:\.md)?)?$", re.I)


def _extract_stage_id(path: pathlib.Path) -> str:
    m = re.match(r"^STAGE-(\d+)", path.name)
    return f"STAGE-{int(m.group(1)):02d}" if m else path.stem


def _normalize_ownership_path(raw: str) -> str:
    cleaned = raw.strip().replace("\\", "/")
    norm = posixpath.normpath(cleaned)
    while norm.startswith("./"):
        norm = norm[2:]
    return norm


STAGE_CITATION_LOCATOR_RE = re.compile(r"(?:#L\d+(?:-L?\d+)?|:\d+(?:-\d+)?)$")
STAGE_CITATION_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
STAGE_CITATION_DRIVE_RE = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\)")
STAGE_CITATION_GLOB_RE = re.compile(r"[*?\[\]{}]")
CONTEXT_HEADINGS = {"context", "context the implementing agent needs"}


def _stage_path_candidate(raw: str, repo_root: pathlib.Path) -> str | None:
    """Normalize a backticked stage citation to a checkout-relative path, or None when it is not a path."""
    text = raw.strip()
    if not text or "<" in text or ">" in text:
        return None
    text = STAGE_CITATION_LOCATOR_RE.sub("", text).strip()
    if not text or STAGE_CITATION_SCHEME_RE.match(text) or STAGE_CITATION_DRIVE_RE.match(text):
        return None
    if text.startswith(("/", "~", "\\")):
        return None
    if STAGE_CITATION_GLOB_RE.search(text):
        return None
    if any(ch.isspace() for ch in text):
        # Only `./` spans may contain spaces. A `./` command invocation is not a path:
        # skip it when an argument is a flag or when its first token already exists.
        if not text.startswith("./"):
            return None
        first, *rest = text.split()
        if any(token.startswith("-") for token in rest):
            return None
        if first[2:] and (repo_root / first[2:]).exists():
            return None
    norm = posixpath.normpath(text.replace("\\", "/"))
    while norm.startswith("./"):
        norm = norm[2:]
    if not norm or norm == "." or norm == ".." or norm.startswith("../"):
        return None
    # Commands, flags and prose spans are not paths. A reportable missing path always has a
    # separator, because a missing root-level basename passes on its existing parent.
    if "/" not in norm:
        return None
    return norm


def _check_stage_citations(stage_name: str, lines: list[str], repo_root: pathlib.Path) -> list[str]:
    errors: list[str] = []
    reported: set[tuple[int, str]] = set()
    context_level: int | None = None
    fence: str | None = None
    for lineno, line in enumerate(lines, 1):
        marker = line.lstrip()[:3]
        if marker in {"```", "~~~"}:
            fence = None if marker == fence else (fence or marker)
            continue
        if fence is not None:
            continue
        heading = re.match(r"^(#+)\s+(.*)$", line)
        if heading:
            level = len(heading.group(1))
            title = heading.group(2).strip().lower()
            if context_level is not None and level <= context_level:
                context_level = None
            if title in CONTEXT_HEADINGS:
                context_level = level
            continue

        citations: list[str] = []
        ownership = re.search(r"`([^`]+)`.*\b(?:exclusive|shared)\b", line, re.I)
        if ownership:
            citations.append(ownership.group(1))
        if context_level is not None:
            citations.extend(re.findall(r"`([^`]+)`", line))

        for raw in citations:
            candidate = _stage_path_candidate(raw, repo_root)
            if candidate is None:
                continue
            key = (lineno, raw)
            if key in reported:
                continue
            reported.add(key)
            target = repo_root / candidate
            if target.exists() or target.parent.is_dir():
                continue
            errors.append(
                f"{stage_name}:{lineno}: cited repository path {raw!r} does not resolve under {repo_root}"
            )
    return errors


def _parse_dep_clause(clause: str) -> tuple[set[str], str | None]:
    """Parse a documented 'requires:' or 'required by:' clause strictly."""
    text = clause.strip().strip("*`").rstrip(".").strip()
    if not text or text.lower() in {"none", "n/a", "-", "stage none", "stages none"}:
        return set(), None

    prefixed = False
    m_prefix = re.match(r"^stages?\s+(.+)$", text, re.I)
    if m_prefix:
        prefixed = True
        body = m_prefix.group(1).strip()
    else:
        body = text

    parts = [p.strip().strip("`*") for p in re.split(r"\s*(?:,|\band\b)\s*", body, flags=re.I)]
    if not parts or any(not p for p in parts):
        return set(), f"Malformed dependency declaration: {clause!r}"

    deps: set[str] = set()
    for idx, part in enumerate(parts):
        if not prefixed and idx == 0 and re.fullmatch(r"\d+", part):
            return set(), f"Malformed dependency declaration (expected 'stage N' or 'STAGE-NN'): {clause!r}"
        m = STAGE_TOKEN_RE.fullmatch(part)
        if not m:
            return set(), f"Malformed dependency declaration (unrecognized token {part!r}): {clause!r}"
        deps.add(f"STAGE-{int(m.group(1)):02d}")
    return deps, None


def _detect_cycle(graph: dict[str, set[str]]) -> list[str]:
    visited: dict[str, int] = {}
    cycles: list[str] = []

    def dfs(node: str, stack: list[str]) -> None:
        visited[node] = 1
        for dep in sorted(graph.get(node, ())):
            if dep not in graph:
                raise ValueError(f"Unknown stage dependency {dep!r} referenced by {node!r}")
            state = visited.get(dep, 0)
            if state == 1:
                idx = stack.index(dep) if dep in stack else 0
                cycles.append(" -> ".join(stack[idx:] + [dep]))
            elif state == 0:
                dfs(dep, stack + [dep])
        visited[node] = 2

    for n in sorted(graph):
        if visited.get(n, 0) == 0:
            dfs(n, [n])
    return cycles


def _transitive_reach(graph: dict[str, set[str]]) -> dict[str, set[str]]:
    reach: dict[str, set[str]] = {}
    for start in graph:
        seen: set[str] = set()
        stack = list(graph.get(start, ()))
        while stack:
            cur = stack.pop()
            if cur not in seen:
                seen.add(cur)
                stack.extend(graph.get(cur, ()))
        reach[start] = seen
    return reach


def _check_readme_stage_index(
    readme_text: str,
    stage_files_by_id: dict[str, pathlib.Path],
) -> list[str]:
    errors: list[str] = []
    has_stage_section = bool(re.search(r"^#+\s+.*stages?\b", readme_text, re.I | re.M))
    mentioned_ids: set[str] = set()
    mentioned_filenames: set[str] = set()
    omitted_stage_00 = False

    for line in readme_text.splitlines():
        if re.search(r"\bSTAGE-00\b", line) and re.search(r"\b(omitted|omit|none|not needed|no prerequisites)\b", line, re.I):
            omitted_stage_00 = True
            continue
        for fm in re.finditer(r"\b(STAGE-\d{2}-[A-Za-z0-9._-]+\.md)\b", line):
            fname = fm.group(1)
            mentioned_filenames.add(fname)
            mentioned_ids.add(fname[:8])
        for sm in re.finditer(r"\b(STAGE-\d{2})\b", line):
            mentioned_ids.add(sm.group(1))

    if not has_stage_section and not mentioned_ids:
        return errors

    actual_filenames = {p.name for p in stage_files_by_id.values()}
    for fname in sorted(mentioned_filenames):
        if fname not in actual_filenames:
            errors.append(f"README.md stage index references missing file {fname!r}")

    for sid in sorted(mentioned_ids):
        if sid == "STAGE-00" and omitted_stage_00 and sid not in stage_files_by_id:
            continue
        if sid not in stage_files_by_id:
            errors.append(f"README.md stage index references nonexistent stage {sid}")

    for sid, sf in sorted(stage_files_by_id.items()):
        if sid not in mentioned_ids:
            errors.append(f"README.md stage index is missing {sid} ({sf.name})")

    return errors


def check_plan_dir(plan_dir: pathlib.Path, repo_root: pathlib.Path | None = None) -> list[str]:
    errors: list[str] = []
    if not plan_dir.is_dir():
        return [f"Plan directory does not exist: {plan_dir}"]
    if repo_root is not None and not repo_root.is_dir():
        return [f"Repository root is not a directory: {repo_root}"]

    readme = plan_dir / "README.md"
    readme_text = readme.read_text(encoding="utf-8") if readme.is_file() else ""
    if not readme.is_file():
        errors.append("Missing required plan file: README.md")
    # GAPS.md and OPEN-QUESTIONS.md may be omitted when the README states the plan has none.
    # The declaration must be a whole line: `Gaps: none` or `Open questions: none` (case-insensitive, optional period).
    for req, marker in (("GAPS.md", "gaps"), ("OPEN-QUESTIONS.md", "open questions")):
        declared_none = re.search(rf"^{marker}:[ \t]*none\.?[ \t]*$", readme_text, re.I | re.M)
        exists = (plan_dir / req).is_file()
        if not exists and not declared_none:
            errors.append(f"Missing required plan file: {req} (or README line '{marker.capitalize()}: none')")
        elif exists and declared_none:
            errors.append(f"Contradictory plan state: {req} exists but README says '{marker.capitalize()}: none'; "
                          f"delete the README line, the file takes precedence")

    if readme.is_file():
        head = "\n".join(readme_text.splitlines()[:10])
        repo_id = _extract_header_field(readme, "Repo-ID")
        if "Repo:" not in head and "Repo-ID:" not in head:
            errors.append("README.md missing 'Repo:' or 'Repo-ID:' header")
        if repo_id is not None and not re.fullmatch(r"[0-9a-f]{40}", repo_id):
            errors.append("README.md has invalid 'Repo-ID:' header")
        if "Issue:" not in head:
            errors.append("README.md missing 'Issue:' header")

    # Pass 1: discover all STAGE-* files and detect malformed filenames or duplicate numeric IDs
    raw_stage_entries = sorted(p for p in plan_dir.glob("STAGE-*") if p.is_file())
    stage_files: list[pathlib.Path] = []
    id_to_files: dict[str, list[pathlib.Path]] = {}
    for sf in raw_stage_entries:
        if not STAGE_FILENAME_RE.fullmatch(sf.name):
            errors.append(f"Malformed stage filename {sf.name!r} (expected STAGE-NN-<slug>.md)")
            continue
        sid = _extract_stage_id(sf)
        id_to_files.setdefault(sid, []).append(sf)
        stage_files.append(sf)

    if not stage_files:
        errors.append("No STAGE-NN-*.md files found")
        return errors

    unique_stage_files: dict[str, pathlib.Path] = {}
    for sid, files in sorted(id_to_files.items()):
        if len(files) > 1:
            names = ", ".join(f.name for f in files)
            errors.append(f"Duplicate stage ID {sid}: {names}")
        unique_stage_files[sid] = files[0]

    if readme_text:
        errors.extend(_check_readme_stage_index(readme_text, unique_stage_files))

    valid_ids = set(unique_stage_files.keys())
    raw_deps: dict[str, set[str]] = {sid: set() for sid in valid_ids}
    required_by: dict[str, set[str]] = {sid: set() for sid in valid_ids}
    declared_required_by: set[str] = set()
    file_owners: dict[str, list[tuple[str, str]]] = {}

    # Pass 2: parse headings, dependency declarations, and normalized file ownership
    for sf in stage_files:
        sid = _extract_stage_id(sf)
        content = sf.read_text(encoding="utf-8")
        lines = content.splitlines()
        lower_headings = [
            line.lstrip("#").strip().lower()
            for line in lines
            if line.startswith("#")
        ]
        for heading in REQUIRED_STAGE_HEADINGS:
            if not any(heading.lower() in h for h in lower_headings):
                errors.append(f"{sf.name}: missing section matching {heading!r}")

        header_lines: list[str] = []
        for line in lines:
            if line.startswith("## "):
                break
            header_lines.append(line)
        header_text = "\n".join(header_lines)

        for req_match in re.finditer(r"(?:^|[;\n])\s*\*?\*?requires:\*?\*?\s*([^\n;]+)", header_text, re.I):
            parsed, err = _parse_dep_clause(req_match.group(1))
            if err:
                errors.append(f"{sf.name}: {err}")
            else:
                raw_deps[sid].update(parsed)

        for rby_match in re.finditer(r"(?:^|[;\n])\s*\*?\*?required by:\*?\*?\s*([^\n;]+)", header_text, re.I):
            declared_required_by.add(sid)
            parsed, err = _parse_dep_clause(rby_match.group(1))
            if err:
                errors.append(f"{sf.name}: {err}")
            else:
                required_by[sid].update(parsed)

        for line in lines:
            m = re.search(r"`([^`]+)`.*\b(exclusive|shared)\b", line, re.I)
            if m:
                norm_path = _normalize_ownership_path(m.group(1))
                file_owners.setdefault(norm_path, []).append((sid, m.group(2).lower()))

        if repo_root is not None:
            errors.extend(_check_stage_citations(sf.name, lines, repo_root))

    # Validate self-dependencies and unknown dependencies BEFORE cycle traversal
    deps_graph: dict[str, set[str]] = {sid: set() for sid in valid_ids}
    for sid in sorted(valid_ids):
        for dep in sorted(raw_deps[sid]):
            if dep == sid:
                errors.append(f"{sid}: self-dependency on {dep}")
            elif dep not in valid_ids:
                errors.append(f"{sid}: unknown dependency {dep} (stage file not found)")
            else:
                deps_graph[sid].add(dep)

        for child in sorted(required_by[sid]):
            if child == sid:
                errors.append(f"{sid}: self-reference in 'required by:' ({child})")
            elif child not in valid_ids:
                errors.append(f"{sid}: unknown stage {child} in 'required by:' (stage file not found)")

    # Validate reciprocal 'required by:' declarations where present
    for sid in sorted(declared_required_by):
        for child in sorted(required_by[sid]):
            if child in valid_ids and child != sid and sid not in deps_graph[child]:
                errors.append(
                    f"Reciprocal dependency mismatch: {sid} declares 'required by: {child}', "
                    f"but {child} does not require {sid}"
                )
        for child in sorted(valid_ids):
            if sid in deps_graph[child] and child not in required_by[sid]:
                errors.append(
                    f"Reciprocal dependency mismatch: {child} requires {sid}, "
                    f"but {sid} 'required by:' omits {child}"
                )

    for cycle in _detect_cycle(deps_graph):
        errors.append(f"Cyclic stage dependency: {cycle}")

    reach = _transitive_reach(deps_graph)

    # Two stages marking the same normalized file path without a transitive dependency path conflict
    for fpath, owners in sorted(file_owners.items()):
        if len(owners) > 1:
            for i in range(len(owners)):
                for j in range(i + 1, len(owners)):
                    (a, mode_a), (b, mode_b) = owners[i], owners[j]
                    if a == b:
                        continue
                    if b not in reach.get(a, set()) and a not in reach.get(b, set()):
                        kind = "exclusive" if ("exclusive" in (mode_a, mode_b)) else "shared"
                        errors.append(
                            f"Unserialized {kind} file ownership conflict on {fpath!r} between {a} and {b}"
                        )
    return errors


def check_skills_dir(skills_dir: pathlib.Path) -> list[str]:
    errors: list[str] = []
    if not skills_dir.is_dir():
        return [f"Skills directory does not exist: {skills_dir}"]
    skill_files = sorted(skills_dir.glob("*/SKILL.md"))
    if not skill_files:
        return [f"No */SKILL.md files found under {skills_dir}"]

    seen_names: set[str] = set()
    for sf in skill_files:
        text = sf.read_text(encoding="utf-8")
        if not text.startswith("---\n"):
            errors.append(f"{sf}: missing YAML frontmatter")
            continue
        parts = text.split("---\n", 2)
        if len(parts) < 3:
            errors.append(f"{sf}: unclosed YAML frontmatter")
            continue
        fm = parts[1]
        m_name = re.search(r"^name:\s*([^\s#]+)", fm, re.M)
        m_desc = re.search(r"^description:\s*(.+)", fm, re.M)
        if not m_name:
            errors.append(f"{sf}: missing frontmatter 'name'")
        else:
            name = m_name.group(1).strip().strip("\"'")
            if name != sf.parent.name:
                errors.append(f"{sf}: frontmatter name {name!r} != directory {sf.parent.name!r}")
            if name in seen_names:
                errors.append(f"{sf}: duplicate skill name {name!r}")
            seen_names.add(name)
        if not m_desc:
            errors.append(f"{sf}: missing frontmatter 'description'")
    return errors


def validate_typed_artifact(kind: str, data: Any) -> list[str]:
    """Explicit typed stdlib structural validators matching schemas/*.schema.json."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["Root JSON value must be an object"]

    if kind == "handoff":
        req = ["repo", "branch", "head_sha", "active_stage", "verification_status", "next_exact_step"]
        for k in req:
            if k not in data or not isinstance(data[k], str) or not data[k].strip():
                errors.append(f"handoff.{k} must be a non-empty string")
        if isinstance(data.get("head_sha"), str) and not re.fullmatch(r"[0-9a-f]{7,40}", data["head_sha"]):
            errors.append("handoff.head_sha must be a 7-40 char lowercase hex SHA")
        if data.get("verification_status") not in {"pass", "fail", "partial", "not_run"}:
            errors.append("handoff.verification_status must be one of pass|fail|partial|not_run")
        for list_key in ("completed_commits", "failed_attempts", "open_blockers"):
            if list_key in data and (
                not isinstance(data[list_key], list)
                or not all(isinstance(x, str) for x in data[list_key])
            ):
                errors.append(f"handoff.{list_key} must be a list of strings")

    elif kind == "decisions":
        decs = data.get("decisions")
        if not isinstance(decs, list):
            return ["decisions.decisions must be a list"]
        for idx, d in enumerate(decs):
            if not isinstance(d, dict):
                errors.append(f"decisions[{idx}] must be an object")
                continue
            for k in ("summary", "choice", "rationale"):
                if not isinstance(d.get(k), str) or not d[k].strip():
                    errors.append(f"decisions[{idx}].{k} must be a non-empty string")
            if not isinstance(d.get("needs_confirmation"), bool):
                errors.append(f"decisions[{idx}].needs_confirmation must be a boolean")

    elif kind == "aporia-proposal":
        if data.get("classification") not in {"project-exception", "aporia-candidate"}:
            errors.append("aporia-proposal.classification must be project-exception|aporia-candidate")
        if data.get("scope_tag") not in {"CORE", "EDIT", "UI", "PLATFORM"}:
            errors.append("aporia-proposal.scope_tag must be CORE|EDIT|UI|PLATFORM")
        for k in ("rule_text", "rationale"):
            if not isinstance(data.get(k), str) or not data[k].strip():
                errors.append(f"aporia-proposal.{k} must be a non-empty string")
        ev = data.get("evidence")
        if not isinstance(ev, list) or not ev or not all(isinstance(x, str) and x.strip() for x in ev):
            errors.append("aporia-proposal.evidence must be a non-empty list of strings")
        if data.get("approved") is not False:
            errors.append("aporia-proposal.approved must be false in staged proposals")

    elif kind == "eval-fixture":
        for k in ("id", "version", "title", "prompt"):
            if not isinstance(data.get(k), str) or not data[k].strip():
                errors.append(f"eval-fixture.{k} must be a non-empty string")
        for k in ("capabilities", "planted_defects", "checks", "milestone_groups"):
            v = data.get(k)
            if not isinstance(v, list) or not v or not all(isinstance(x, str) and x.strip() for x in v):
                errors.append(f"eval-fixture.{k} must be a non-empty list of strings")
        status = data.get("expected_initial_status")
        if status not in {"pass", "fail"}:
            errors.append("eval-fixture.expected_initial_status must be 'pass' or 'fail'")
        elif status == "fail":
            ef = data.get("expected_failures")
            if not isinstance(ef, list) or not ef:
                errors.append("eval-fixture.expected_failures must be a non-empty list when expected_initial_status='fail'")
            else:
                for idx, item in enumerate(ef):
                    if not isinstance(item, dict) or not isinstance(item.get("expected_test_id"), str) or not item["expected_test_id"].strip():
                        errors.append(f"eval-fixture.expected_failures[{idx}].expected_test_id must be a non-empty string")
    else:
        errors.append(f"Unknown artifact kind: {kind}")

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate agent-kit workflow contracts and artifacts.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_lint = sub.add_parser("lint-upstream", help="Check an issue/PR/review body for local-only leaks")
    p_lint.add_argument("file", type=pathlib.Path)

    p_plan = sub.add_parser("check-plan", help="Validate a plan directory")
    p_plan.add_argument("plan_dir", type=pathlib.Path)
    p_plan.add_argument(
        "--repo-root",
        type=pathlib.Path,
        help="Checkout directory used to resolve repository paths cited by stage files",
    )

    p_skills = sub.add_parser("check-skills", help="Validate skill frontmatter under skills/")
    p_skills.add_argument("skills_dir", type=pathlib.Path)

    p_art = sub.add_parser("validate-artifact", help="Run typed stdlib validation on a JSON artifact")
    p_art.add_argument("kind", choices=["handoff", "decisions", "aporia-proposal", "eval-fixture"])
    p_art.add_argument("json_file", type=pathlib.Path)

    p_res = sub.add_parser("resolve-plan", help="Resolve canonical namespaced plan or fast-lane path")
    p_res.add_argument("--remote", help="Git remote URL (e.g. from git remote get-url origin)")
    p_res.add_argument("--issue", help="Forge issue (#123, owner/repo#123, URL) or legacy Linear key (CUR-42)")
    p_res.add_argument("--branch", help="Resolve an existing plan directory by branch name and --remote")
    p_res.add_argument("--lane", choices=["plan", "fastlane", "research"], default="plan")
    p_res.add_argument("--slug", help="Kebab-case slug for free-text fast-lane tasks or research reports")
    p_res.add_argument("--plan-root", type=pathlib.Path, help="Override <plan-root>")
    p_res.add_argument("--repo-root", type=pathlib.Path, default=pathlib.Path.cwd(), help="Checkout directory")
    p_res.add_argument("--new-identity", action="store_true", help="Start a fresh repository namespace")
    p_res.add_argument("--no-legacy", action="store_true", help="Disable read-only legacy flat plan discovery")

    p_migrate = sub.add_parser("migrate-plans", help="Preview or move previous-layout plans")
    p_migrate.add_argument("--repo-root", type=pathlib.Path, default=pathlib.Path.cwd())
    p_migrate.add_argument("--plan-root", type=pathlib.Path)
    p_migrate.add_argument("--remote")
    p_migrate.add_argument("--apply", action="store_true")

    args = parser.parse_args(argv)

    if args.cmd == "migrate-plans":
        try:
            remote = args.remote if args.remote is not None else _detect_origin_remote(args.repo_root)
            items = migrate_plans(args.plan_root or resolve_plan_root(), args.repo_root, remote, args.apply)
            print(json.dumps(items, indent=2))
            return int(args.apply and any(item["action"] != "moved" for item in items))
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

    if args.cmd == "resolve-plan":
        try:
            root = args.plan_root or resolve_plan_root()
            remote = args.remote if args.remote is not None else _detect_origin_remote(args.repo_root)
            if args.lane == "research" and args.branch is not None:
                raise ValueError("--branch is unavailable with --lane research")
            if args.branch and not args.issue and not args.slug:
                ident = git_plan_identity(args.repo_root)
                if remote is not None:
                    ident.update(parse_remote_identity(remote))
                found = discover_plan_by_branch(root, args.branch, remote, args.repo_root, args.new_identity)
                if found is None:
                    raise ValueError(
                        f"No plan directory matches branch {args.branch!r}"
                    )
                repo_root = plan_namespace(root, ident, args.new_identity)
                try:
                    found.resolve().relative_to(repo_root.resolve())
                    source = "canonical"
                except ValueError:
                    source = "legacy"
                    if remote is not None:
                        legacy_root = root.joinpath(ident["host_dir"], *ident["owner_segments"], ident["repo"])
                        if found.parent.resolve() == legacy_root.resolve():
                            source = "legacy-namespaced"
                res = {
                    "kind": "branch",
                    "lane": "plan",
                    "branch": args.branch.strip(),
                    "path": str(found),
                    "source": source,
                    "identity": ident,
                }
                print(json.dumps(res, indent=2))
                return 0
            res = resolve_plan_path(
                root,
                issue_ref=args.issue,
                remote_url=remote,
                lane=args.lane,
                free_text_slug=args.slug,
                discover_legacy=not args.no_legacy,
                repo_root=args.repo_root,
                new_identity=args.new_identity,
            )
            print(json.dumps(res, indent=2))
            return 0
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

    if args.cmd == "lint-upstream":
        errs = lint_upstream_text(args.file.read_text(encoding="utf-8"))
    elif args.cmd == "check-plan":
        errs = check_plan_dir(args.plan_dir, args.repo_root)
    elif args.cmd == "check-skills":
        errs = check_skills_dir(args.skills_dir)
    else:
        data = json.loads(args.json_file.read_text(encoding="utf-8"))
        errs = validate_typed_artifact(args.kind, data)

    if errs:
        for e in errs:
            print(f"ERROR: {e}", file=sys.stderr)
        return 1
    print(f"{args.cmd}: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
