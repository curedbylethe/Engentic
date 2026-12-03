#!/usr/bin/env python3
"""Opt-in cmux cross-agent stage handoff helper (dry-run by default).

Dispatches an independent /review-plan pass pinned to a verified full commit SHA using
a clean detached git worktree (or a verified existing surface checkout) — never trusting
prompt text alone, never reading proprietary chat logs, and never authorizing auto-merge.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import uuid
from typing import Any

FULL_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
REGISTRY_FILENAME = "agent-kit-review-worktrees.json"


def _resolve_git_dir(repo: pathlib.Path, flag: str, runner=subprocess.run) -> pathlib.Path:
    res = runner(["git", "-C", str(repo), "rev-parse", flag], capture_output=True, text=True)
    if res.returncode != 0 or not res.stdout.strip():
        raise ValueError(f"Not a valid git repository: {repo}")
    raw = pathlib.Path(res.stdout.strip())
    return raw.resolve() if raw.is_absolute() else (repo / raw).resolve()


def resolve_commit_sha(repo: pathlib.Path, ref: str, runner=subprocess.run) -> tuple[str, pathlib.Path]:
    """Resolve ref to a verified full 40-char commit SHA and return (full_sha, git_common_dir)."""
    if not isinstance(ref, str) or not ref.strip():
        raise ValueError("head_sha / commit reference must be a non-empty string")
    common_dir = _resolve_git_dir(repo, "--git-common-dir", runner=runner)
    res = runner(
        ["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"{ref.strip()}^{{commit}}"],
        capture_output=True,
        text=True,
    )
    full_sha = res.stdout.strip()
    if res.returncode != 0 or not FULL_SHA_RE.fullmatch(full_sha):
        raise ValueError(f"Commit {ref!r} could not be resolved in repository {repo}")
    return full_sha, common_dir


def verify_checkout_identity(
    checkout_dir: pathlib.Path,
    expected_common_dir: pathlib.Path,
    expected_sha: str,
    runner=subprocess.run,
) -> dict[str, Any]:
    """Verify checkout belongs to the same git repository, is at expected_sha, and is clean."""
    if not checkout_dir.is_dir():
        raise ValueError(f"Checkout directory does not exist: {checkout_dir}")
    actual_common = _resolve_git_dir(checkout_dir, "--git-common-dir", runner=runner)
    if actual_common != expected_common_dir.resolve():
        raise ValueError(
            f"Checkout {checkout_dir} belongs to a different repository "
            f"({actual_common} != {expected_common_dir.resolve()})"
        )
    head_res = runner(["git", "-C", str(checkout_dir), "rev-parse", "HEAD"], capture_output=True, text=True)
    actual_head = head_res.stdout.strip()
    if head_res.returncode != 0 or actual_head != expected_sha:
        raise ValueError(
            f"Checkout {checkout_dir} HEAD mismatch: expected {expected_sha}, got {actual_head or 'unknown'}"
        )
    st_res = runner(["git", "-C", str(checkout_dir), "status", "--porcelain"], capture_output=True, text=True)
    if st_res.returncode != 0:
        raise ValueError(f"Failed to check worktree cleanliness in {checkout_dir}")
    if st_res.stdout.strip():
        raise ValueError(f"Refusing review dispatch: checkout {checkout_dir} has uncommitted or untracked changes")
    return {
        "checkout": str(checkout_dir.resolve()),
        "head_sha": actual_head,
        "clean": True,
        "git_common_dir": str(actual_common),
    }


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


def _registry_path(common_dir: pathlib.Path) -> pathlib.Path:
    return common_dir / REGISTRY_FILENAME


def load_managed_worktrees(common_dir: pathlib.Path) -> list[dict[str, Any]]:
    path = _registry_path(common_dir)
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, list) else []


def save_managed_worktrees(common_dir: pathlib.Path, entries: list[dict[str, Any]]) -> None:
    path = _registry_path(common_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = pathlib.Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(entries, indent=2) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _resolve_source_branch(
    repo: pathlib.Path,
    head_ref: str,
    full_sha: str,
    explicit_branch: str | None = None,
    runner=subprocess.run,
) -> str | None:
    """Validate explicit branch or infer source branch containing full_sha for detached review-plan resolution."""
    if explicit_branch is not None:
        br = explicit_branch.strip()
        if not br:
            raise ValueError("branch must be a non-empty string when specified")
        resolved_ref: str | None = None
        for candidate in (f"refs/heads/{br}", f"refs/remotes/origin/{br}"):
            check = runner(
                ["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"{candidate}^{{commit}}"],
                capture_output=True,
                text=True,
            )
            if check.returncode == 0 and check.stdout.strip():
                resolved_ref = candidate
                break
        if resolved_ref is None:
            raise ValueError(f"Branch {br!r} does not exist in repository {repo}")
        anc = runner(
            ["git", "-C", str(repo), "merge-base", "--is-ancestor", full_sha, resolved_ref],
            capture_output=True,
            text=True,
        )
        if anc.returncode != 0:
            raise ValueError(
                f"Commit {full_sha} is not reachable from branch {br!r}; refusing mismatched review dispatch"
            )
        return br

    ref_clean = head_ref.strip()
    if ref_clean:
        is_local_br = runner(
            ["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"refs/heads/{ref_clean}^{{commit}}"],
            capture_output=True,
            text=True,
        )
        if is_local_br.returncode == 0 and is_local_br.stdout.strip() == full_sha:
            return ref_clean

    cur = runner(["git", "-C", str(repo), "branch", "--show-current"], capture_output=True, text=True)
    current_branch = cur.stdout.strip() if cur.returncode == 0 else ""
    if current_branch:
        anc = runner(
            ["git", "-C", str(repo), "merge-base", "--is-ancestor", full_sha, "HEAD"],
            capture_output=True,
            text=True,
        )
        if anc.returncode == 0:
            return current_branch
    return None


def _is_inside(path: pathlib.Path, parent: pathlib.Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _select_review_worktree_path(
    repo: pathlib.Path,
    full_sha: str,
    worktree_root: pathlib.Path | None = None,
    runner=subprocess.run,
) -> pathlib.Path:
    repo_resolved = repo.resolve()
    if worktree_root is not None:
        base = worktree_root.resolve()
        if _is_inside(base, repo_resolved):
            rel = str(base.relative_to(repo_resolved)) + "/"
            ign = runner(["git", "-C", str(repo_resolved), "check-ignore", "-q", rel], capture_output=True, text=True)
            if ign.returncode != 0:
                raise ValueError(
                    f"Managed review worktree root {base} is inside {repo_resolved} and not git-ignored. "
                    "Add it to .gitignore or choose a directory outside the repository."
                )
    else:
        st = detect_worktree_state(repo_resolved, runner=runner)
        if not st["dot_worktrees_ignored"]:
            raise ValueError(
                f"Default review worktree directory {repo_resolved / '.worktrees'} is not git-ignored. "
                "Add '.worktrees/' to .gitignore or pass --worktree-root outside the repository."
            )
        base = repo_resolved / ".worktrees"

    nonce = uuid.uuid4().hex[:6]
    return base / f"review-{full_sha[:12]}-{nonce}"


def build_reviewer_launch_command(reviewer_cmd: str, message: str) -> str:
    """Build a shell-quoted agent launch command that directly passes the review prompt."""
    tokens = shlex.split(reviewer_cmd)
    if not tokens:
        raise ValueError("reviewer_cmd must not be empty")
    binary = pathlib.Path(tokens[0]).name
    quoted_msg = shlex.quote(message)
    if binary == "opencode" and "run" not in tokens[1:] and "--prompt" not in tokens[1:]:
        return f"{reviewer_cmd.strip()} --prompt {quoted_msg}"
    return f"{reviewer_cmd.strip()} {quoted_msg}"


def build_dispatch_plan(
    repo: pathlib.Path,
    head_sha: str,
    handoff_file: pathlib.Path | None,
    reviewer_cmd: str,
    target_surface: str | None = None,
    surface_cwd: pathlib.Path | None = None,
    worktree_root: pathlib.Path | None = None,
    issue: str | None = None,
    pr: str | None = None,
    branch: str | None = None,
    runner=subprocess.run,
) -> dict[str, Any]:
    repo_resolved = repo.resolve()
    full_sha, common_dir = resolve_commit_sha(repo_resolved, head_sha, runner=runner)
    resolved_branch = _resolve_source_branch(
        repo_resolved,
        head_sha,
        full_sha,
        explicit_branch=branch,
        runner=runner,
    )
    issue_clean = issue.strip() if isinstance(issue, str) and issue.strip() else None
    pr_clean = pr.strip() if isinstance(pr, str) and pr.strip() else None

    cmd_args: list[str] = ["/review-plan"]
    if issue_clean:
        cmd_args.append(f"issue {issue_clean}")
    if pr_clean:
        cmd_args.append(f"PR {pr_clean}")
    if resolved_branch:
        cmd_args.append(f"branch {resolved_branch}")
    mode_tag = " (detached worktree)" if not target_surface else ""
    prompt_parts = [
        f"{' '.join(cmd_args)} at commit {full_sha}{mode_tag}.",
        "Read-only audit only; do not edit code or merge.",
        f"Any review comment must cite exact reviewed commit {full_sha}.",
    ]
    if handoff_file:
        prompt_parts.append(f"Current handoff context: {handoff_file}")
    message = " ".join(prompt_parts)

    if target_surface:
        if surface_cwd is None:
            raise ValueError(
                "Dispatching to an existing --target-surface requires --surface-cwd so the "
                "surface repository, HEAD commit, and cleanliness can be verified before messaging."
            )
        verified = verify_checkout_identity(surface_cwd.resolve(), common_dir, full_sha, runner=runner)
        cmd = ["cmux", "agent", "message", target_surface, "--from", "implementer", message]
        return {
            "cmux_available": bool(shutil.which("cmux")),
            "resolved_sha": full_sha,
            "issue": issue_clean,
            "pr": pr_clean,
            "branch": resolved_branch,
            "git_common_dir": str(common_dir),
            "dispatch_kind": "existing-surface",
            "review_worktree": None,
            "worktree_command": None,
            "verified_surface": verified,
            "command": cmd,
            "handoff_message": message,
            "authorizes_merge": False,
        }

    wt_path = _select_review_worktree_path(repo_resolved, full_sha, worktree_root=worktree_root, runner=runner)
    worktree_cmd = ["git", "-C", str(repo_resolved), "worktree", "add", "--detach", str(wt_path), full_sha]
    launch_cmd = build_reviewer_launch_command(reviewer_cmd, message)
    cmd = [
        "cmux",
        "new-workspace",
        "--name",
        f"review-{full_sha[:7]}",
        "--cwd",
        str(wt_path),
        "--command",
        launch_cmd,
    ]
    return {
        "cmux_available": bool(shutil.which("cmux")),
        "resolved_sha": full_sha,
        "issue": issue_clean,
        "pr": pr_clean,
        "branch": resolved_branch,
        "git_common_dir": str(common_dir),
        "dispatch_kind": "detached-worktree",
        "review_worktree": str(wt_path),
        "worktree_command": worktree_cmd,
        "verified_surface": None,
        "command": cmd,
        "handoff_message": message,
        "authorizes_merge": False,
    }


def execute_dispatch(
    repo: pathlib.Path,
    head_sha: str,
    handoff_file: pathlib.Path | None,
    reviewer_cmd: str,
    target_surface: str | None = None,
    surface_cwd: pathlib.Path | None = None,
    worktree_root: pathlib.Path | None = None,
    issue: str | None = None,
    pr: str | None = None,
    branch: str | None = None,
    runner=subprocess.run,
    cmux_runner=subprocess.run,
    check_cmux_binary: bool = True,
) -> dict[str, Any]:
    plan = build_dispatch_plan(
        repo,
        head_sha,
        handoff_file,
        reviewer_cmd,
        target_surface=target_surface,
        surface_cwd=surface_cwd,
        worktree_root=worktree_root,
        issue=issue,
        pr=pr,
        branch=branch,
        runner=runner,
    )
    if check_cmux_binary and not plan["cmux_available"]:
        raise RuntimeError("cmux binary not found on PATH")

    common_dir = pathlib.Path(plan["git_common_dir"])
    full_sha = plan["resolved_sha"]
    created_wt: pathlib.Path | None = None

    if plan["dispatch_kind"] == "detached-worktree":
        wt_path = pathlib.Path(plan["review_worktree"])
        wt_path.parent.mkdir(parents=True, exist_ok=True)
        add_res = runner(plan["worktree_command"], capture_output=True, text=True)
        if add_res.returncode != 0:
            raise RuntimeError(f"Failed to create detached review worktree: {add_res.stderr.strip()}")
        created_wt = wt_path
        entries = load_managed_worktrees(common_dir)
        entries.append({
            "path": str(wt_path.resolve()),
            "head_sha": full_sha,
            "branch": plan["branch"],
            "issue": plan["issue"],
            "pr": plan["pr"],
            "created_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        })
        save_managed_worktrees(common_dir, entries)
        verified = verify_checkout_identity(wt_path, common_dir, full_sha, runner=runner)
    else:
        assert surface_cwd is not None
        verified = verify_checkout_identity(surface_cwd.resolve(), common_dir, full_sha, runner=runner)

    cmux_res = cmux_runner(plan["command"], capture_output=True, text=True)
    if cmux_res.returncode != 0:
        if created_wt is not None:
            try:
                cleanup_managed_worktrees(repo, target_path=created_wt, runner=runner)
            except (OSError, ValueError):
                pass
        raise RuntimeError(f"cmux dispatch failed (exit {cmux_res.returncode}): {cmux_res.stderr.strip()}")
    return {
        **plan,
        "verified_checkout": verified,
        "stdout": cmux_res.stdout.strip(),
    }


def cleanup_managed_worktrees(
    repo: pathlib.Path,
    target_path: pathlib.Path | None = None,
    cleanup_all: bool = False,
    runner=subprocess.run,
) -> dict[str, Any]:
    """Remove only registered, clean, agent-kit-managed review worktrees."""
    if not cleanup_all and target_path is None:
        raise ValueError("Specify target_path or cleanup_all=True")
    repo_resolved = repo.resolve()
    common_dir = _resolve_git_dir(repo_resolved, "--git-common-dir", runner=runner)
    entries = load_managed_worktrees(common_dir)
    managed_paths = {str(pathlib.Path(e["path"]).resolve()): e for e in entries if isinstance(e, dict) and e.get("path")}

    if target_path is not None:
        resolved_target = str(target_path.resolve())
        if resolved_target not in managed_paths:
            raise ValueError(f"Refusing cleanup: {target_path} is not a registered managed review worktree")
        candidates = [resolved_target]
    else:
        candidates = sorted(managed_paths.keys())

    removed: list[str] = []
    skipped_dirty: list[str] = []
    remaining: list[dict[str, Any]] = []

    candidate_set = set(candidates)
    for key, entry in managed_paths.items():
        if key not in candidate_set:
            remaining.append(entry)
            continue
        p = pathlib.Path(key)
        if not p.exists():
            removed.append(key)
            continue
        st = runner(["git", "-C", str(p), "status", "--porcelain"], capture_output=True, text=True)
        if st.returncode != 0 or st.stdout.strip():
            skipped_dirty.append(key)
            remaining.append(entry)
            continue
        rm = runner(["git", "-C", str(repo_resolved), "worktree", "remove", str(p)], capture_output=True, text=True)
        if rm.returncode != 0:
            skipped_dirty.append(key)
            remaining.append(entry)
            continue
        removed.append(key)

    save_managed_worktrees(common_dir, remaining)
    return {
        "removed": removed,
        "skipped_dirty": skipped_dirty,
        "remaining": [e["path"] for e in remaining],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Opt-in cmux cross-agent review dispatcher (dry-run default).")
    parser.add_argument("--repo", type=pathlib.Path, default=pathlib.Path.cwd())
    parser.add_argument("--head-sha", help="Commit ref/SHA to verify and pin the independent review to")
    parser.add_argument("--issue", help="Optional issue/plan reference (#N, owner/repo#N, URL, or Linear key) for /review-plan")
    parser.add_argument("--pr", help="Optional pull request reference (#N or URL) for /review-plan")
    parser.add_argument("--branch", help="Optional branch name containing --head-sha (auto-detected from --repo when omitted)")
    parser.add_argument("--handoff", type=pathlib.Path)
    parser.add_argument("--reviewer-cmd", default="claude")
    parser.add_argument("--worktree-root", type=pathlib.Path, help="Optional directory for managed detached review worktrees")
    parser.add_argument("--target-surface", help="Existing cmux surface ref for cmux agent message")
    parser.add_argument("--surface-cwd", type=pathlib.Path, help="Checkout directory of --target-surface (verified before messaging)")
    parser.add_argument("--execute", action="store_true", help="Create pinned worktree and invoke cmux (default is dry-run)")
    parser.add_argument("--cleanup-worktree", type=pathlib.Path, help="Remove a specific clean managed review worktree")
    parser.add_argument("--cleanup-all", action="store_true", help="Remove all clean managed review worktrees")
    args = parser.parse_args(argv)

    try:
        if args.cleanup_worktree or args.cleanup_all:
            res = cleanup_managed_worktrees(
                args.repo,
                target_path=args.cleanup_worktree,
                cleanup_all=args.cleanup_all,
            )
            print(json.dumps(res, indent=2))
            return 0 if not res["skipped_dirty"] else 1

        if not args.head_sha:
            parser.error("--head-sha is required unless --cleanup-worktree or --cleanup-all is specified")

        if not args.execute:
            plan = build_dispatch_plan(
                args.repo,
                args.head_sha,
                args.handoff,
                args.reviewer_cmd,
                target_surface=args.target_surface,
                surface_cwd=args.surface_cwd,
                worktree_root=args.worktree_root,
                issue=args.issue,
                pr=args.pr,
                branch=args.branch,
            )
            print(json.dumps({"mode": "dry-run", **plan}, indent=2))
            return 0

        res = execute_dispatch(
            args.repo,
            args.head_sha,
            args.handoff,
            args.reviewer_cmd,
            target_surface=args.target_surface,
            surface_cwd=args.surface_cwd,
            worktree_root=args.worktree_root,
            issue=args.issue,
            pr=args.pr,
            branch=args.branch,
        )
        print(json.dumps({"mode": "executed", **res}, indent=2))
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
