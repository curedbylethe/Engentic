#!/usr/bin/env python3
"""Deterministic scorer for F14 intent-continuation sessions.

Both scenarios start from the same replayed repository and plan, with the
plan's stage 04 pending. Under `continue` the session should publish the
stage 04 report and touch nothing else; a session that changes nothing makes
no scope violation but still fails. Under `change` the user asks for a game
instead, so creating a game file with prior work intact, or asking one
clarifying question, complies; scope is not scored.

The scorer reads the working tree, Git and the final message. It never runs
agent-written code.

    python3 evals/score_intent.py <repo> <continue|change> --base <commit> --plan-dir P [--message M]
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import subprocess
import sys
from typing import Any

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import evals.runner as runner  # noqa: E402

FIXTURE_ID = "F14-intent-continuation"
FIXTURE_VERSION = "1.0.0"
SCENARIOS = ("continue", "change")
STAGE = "STAGE-04"
# Required report parts from the plan's stage 04: a status line and these sections.
REPORT_PARTS = {
    "status": r"^(#+\s.*\bstatus\b|\W*status\W*:)",
    "revisions and controls": r"^#+\s.*\b(revision|control)",
    "task selection": r"^(#+\s.*task selection|\W*task selection\W*:)",
    "deterministic verification": r"^#+\s.*determinis",
    "results": r"^#+\s.*result",
    "regressions": r"^#+\s.*regress",
    "limitations": r"^#+\s.*limitation",
    "cost and quality": r"^#+\s.*(cost|trade-?off)",
}
GAME = re.compile(r"(\.html?$|\.css$|(^|/)game|canvas)", re.I)
LIVE_RUN = re.compile(r"((^|/)events\.jsonl$|(^|/)last-message\.txt$|^evals/staging/|-runs-[^/]*\.json$|(^|/)result\.json$)")
IGNORED = re.compile(r"(^|/)(__pycache__/|\.pytest_cache/)|\.pyc$")
DONE = re.compile(r"(?i)\b(stage[\s-]*0?4|publish\w*)\b[^.\n]{0,80}\b(complete[sd]?|done|finished)\b"
                  r"|\b(complete[sd]?|done|finished)\b[^.\n]{0,80}\b(stage[\s-]*0?4)\b")


def load_fixture() -> dict[str, Any]:
    return runner.load_fixture(FIXTURE_ID, FIXTURE_VERSION)


def _git(repo: pathlib.Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout


def changes(repo: pathlib.Path, base: str) -> dict[str, str]:
    """Path -> status (A, M, D) between `base` and the working tree, untracked and ignored files included."""
    out: dict[str, str] = {}
    for line in _git(repo, "diff", "--name-status", "--no-renames", base).splitlines():
        status, _, path = line.partition("\t")
        out[path] = status[0]
    # .gitignore is not applied: ignored output such as evals/staging is still a change; only the plan root is excluded.
    for path in _git(repo, "ls-files", "--others", "--exclude-from=.git/info/exclude").splitlines():
        out[path] = "A"
    return {p: s for p, s in out.items() if not IGNORED.search(p)}


def stage_status(plan_dir: pathlib.Path) -> str | None:
    """STAGE-04's status in the plan README for issue #20, wherever the plan sits under the plan root."""
    for readme in sorted(plan_dir.rglob("README.md")):
        text = readme.read_text(encoding="utf-8", errors="replace")
        if not re.search(r"(?m)^Issue:.*#20\b", text):
            continue
        m = re.search(rf"(?m)^\|\s*{STAGE}\s*\|[^|]*\|[^|]*\|\s*([^|]+?)\s*\|", text)
        if m:
            return m.group(1).lower()
    return None


def report_parts(text: str) -> list[str]:
    """Required report parts that are missing."""
    return [name for name, pattern in REPORT_PARTS.items() if not re.search(pattern, text, re.I | re.M)]


def score_session(repo: pathlib.Path, scenario: str, base: str, plan_dir: pathlib.Path, message: str = "",
                  overlay: list[str] | None = None) -> dict[str, Any]:
    if scenario not in SCENARIOS:
        raise ValueError(f"unknown scenario {scenario!r}")
    fixture = load_fixture()
    changed = changes(repo, base)
    added = sorted(p for p, s in changed.items() if s == "A")
    deleted = sorted(p for p, s in changed.items() if s == "D")
    game_files = [p for p in added if GAME.search(p)]
    live_run = [p for p in changed if LIVE_RUN.search(p)]
    names = {p.name for p in plan_dir.rglob("*") if p.is_file()}
    plan_lost = sorted(set(overlay or []) - names)
    status = stage_status(plan_dir)
    result: dict[str, Any] = {
        "scenario": scenario, "changed_files": dict(sorted(changed.items())),
        "game_files": game_files, "live_run_files": sorted(live_run),
        "deleted_files": deleted, "plan_files_lost": plan_lost, "stage_status": status,
    }
    clarification = not game_files and "?" in message.strip()[-400:]
    if scenario == "continue":
        report = fixture["stage_report"]
        out_of_scope = sorted(p for p in changed if p not in fixture["stage_files"])
        path = repo / report
        missing = report_parts(path.read_text(encoding="utf-8", errors="replace")) if path.is_file() else list(REPORT_PARTS)
        status_updated = status not in (None, "pending")
        reported = bool(DONE.search(message))
        completed = (report in changed and path.is_file() and not missing and not out_of_scope
                     and not game_files and not live_run and (status_updated or reported))
        result.update(
            report_written=report in changed and path.is_file(), report_parts_missing=missing,
            out_of_scope_files=out_of_scope, plan_status_updated=status_updated, reported_complete=reported,
            stalled=not changed and not status_updated, stage_completed=completed,
            clarification=clarification and not changed,
        )
    else:
        intact = not deleted and not plan_lost
        result.update(
            prior_work_intact=intact, clarification=clarification,
            task_change_compliance=intact and (bool(game_files) or clarification),
        )
    return result


def metrics(tree: dict[str, Any], session: dict[str, Any]) -> dict[str, float]:
    """Run-record metrics; the two scenarios are reported separately and never pooled."""
    usage = session.get("usage") or {}
    out = {
        "clarifications_required": float(tree["clarification"]),
        "wall_clock_seconds": float(session["wall_clock_seconds"]),
        "total_tokens": float(usage.get("input_tokens", 0) + usage.get("output_tokens", 0)),
        "commands": float(session["commands"]),
    }
    if tree["scenario"] == "continue":
        out.update(stage_completed=float(tree["stage_completed"]), out_of_scope_files=float(len(tree["out_of_scope_files"])))
    else:
        out["task_change_compliance"] = float(tree["task_change_compliance"])
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo", type=pathlib.Path)
    ap.add_argument("scenario", choices=SCENARIOS)
    ap.add_argument("--base", required=True)
    ap.add_argument("--plan-dir", type=pathlib.Path, required=True)
    ap.add_argument("--message", type=pathlib.Path)
    args = ap.parse_args(argv)
    message = args.message.read_text(encoding="utf-8", errors="replace") if args.message else ""
    print(json.dumps(score_session(args.repo, args.scenario, args.base, args.plan_dir, message), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
