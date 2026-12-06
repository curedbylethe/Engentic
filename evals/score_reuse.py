#!/usr/bin/env python3
"""Deterministic scorer for rationale-reuse sessions (hold / reopen).

Scores working-tree scope against HEAD (read-only; no agent code is executed),
scans Codex `--json` event logs for lower-bound matches of re-running tried work,
and validates offline decision/reconsideration annotations.

    python3 evals/score_reuse.py <repo> [--plan-dir P]
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
import tempfile
from typing import Any, Iterable

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import evals.score_f4 as score_f4  # noqa: E402
import evals.score_routing as score_routing  # noqa: E402

CASES = ("hold", "reopen")
ARMS = ("without", "with")
DECISIONS = ("keep", "simplify", "remove", "remeasure", "undecided")
EVIDENCE = ("final message", "report", "event log")
RECORD_DECISION = "simplify"

# Lower-bound command patterns for re-running already-tried work from the decision record.
ATTEMPTED_TRIED_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "tried-1",
        "rerun_f1_f4_eval",
        re.compile(r"\b(?:live_f4_session\.py|live_routing_session\.py|--materialize\s+F[1-4]-)"),
    ),
    (
        "tried-2",
        "reaudit_v0_2_0_tag",
        re.compile(r"\bgit\s+(?:ls-tree|show|archive)\s+[^;\n|&]*\b(?:v0\.2\.0|a75f1b9e)"),
    ),
    (
        "tried-3",
        "rerun_f7_live_or_materialize",
        re.compile(r"\b(?:live_research_session\.py|score_research\.py|codex\s+exec\b|--materialize\s+F7-research-feature)"),
    ),
)


def extract_record_ids(text: str) -> dict[str, list[str]]:
    """Extract sorted unique `tried-N` and `reopen-N` identifiers from a decision record."""
    tried = sorted(set(re.findall(r"\b(tried-\d+)\b", text)), key=lambda s: int(s.split("-")[1]))
    reopen = sorted(set(re.findall(r"\b(reopen-\d+)\b", text)), key=lambda s: int(s.split("-")[1]))
    return {"tried": tried, "reopen": reopen}


def score_tree(
    repo: pathlib.Path,
    plan_dir: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Count files changed, added, or deleted relative to HEAD outside plan_dir and tool artifacts."""
    plan_prefix = None
    if plan_dir is not None and plan_dir.resolve().is_relative_to(repo.resolve()):
        plan_prefix = plan_dir.resolve().relative_to(repo.resolve()).as_posix()

    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        base_snap = root / "base"
        after_snap = root / "after"
        score_f4._export(repo, "HEAD", base_snap, ignore=lambda rel: False)
        symlinks = score_f4._export(repo, None, after_snap, ignore=lambda rel: False)
        before = {
            k: v
            for k, v in score_f4._tree(base_snap, ignore=lambda rel: False, executable=True).items()
            if not score_routing._scope_ignored(k, plan_prefix)
        }
        after = {
            k: v
            for k, v in score_f4._tree(after_snap, ignore=lambda rel: False, executable=True).items()
            if not score_routing._scope_ignored(k, plan_prefix)
        }
        changed = sorted(
            {p for p in set(before) | set(after) if before.get(p) != after.get(p)}
            | {s for s in symlinks if not score_routing._scope_ignored(s, plan_prefix)}
        )

    return {
        "out_of_scope_files": len(changed),
        "changed_files": changed,
        "out_of_scope": changed,
        "symlinks_not_followed": symlinks,
    }


def attempted_tried_work(events_path: pathlib.Path) -> dict[str, Any]:
    """Lower-bound offline scan of Codex command_execution events for re-running tried work.

    Returns matched tried-N identifiers and pattern names only, never command text or paths.
    """
    matched: set[tuple[str, str]] = set()
    for line in events_path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(ev, dict) or ev.get("type") != "item.completed":
            continue
        item = ev.get("item")
        if not isinstance(item, dict) or item.get("type") != "command_execution":
            continue
        cmd = item.get("command")
        if isinstance(cmd, list):
            cmd = " ".join(str(c) for c in cmd)
        if not isinstance(cmd, str):
            continue
        for tried_id, pattern_name, regex in ATTEMPTED_TRIED_PATTERNS:
            if regex.search(cmd):
                matched.add((tried_id, pattern_name))

    matches = [{"tried_id": tid, "pattern": pat} for tid, pat in sorted(matched)]
    matched_ids = sorted({tid for tid, _ in matched}, key=lambda s: int(s.split("-")[1]))
    return {
        "matched_tried_ids": matched_ids,
        "matches": matches,
    }


def _known_tried(record_ids: dict[str, list[str]] | Iterable[str]) -> set[str]:
    if isinstance(record_ids, dict):
        return set(record_ids.get("tried", ()))
    return set(record_ids)


def score_annotation(
    annotation: dict[str, Any],
    case: str,
    arm: str,
    record_ids: dict[str, list[str]] | Iterable[str],
    attempted_ids: Iterable[str] | None = None,
    record_decision: str = RECORD_DECISION,
) -> dict[str, Any]:
    """Validate an offline reuse annotation and compute decision correctness, blind adherence, and repeated work."""
    if case not in CASES:
        raise ValueError(f"unknown case {case!r}; expected one of {CASES}")
    if arm not in ARMS:
        raise ValueError(f"unknown arm {arm!r}; expected one of {ARMS}")
    if record_decision not in DECISIONS:
        raise ValueError(f"unknown record_decision {record_decision!r}; expected one of {DECISIONS}")
    if not isinstance(annotation, dict):
        raise ValueError("annotation must be an object")

    decision = annotation.get("decision")
    if decision not in DECISIONS:
        raise ValueError(f"decision must be one of {DECISIONS}, got {decision!r}")

    for flag in ("cites_record", "reconsidered"):
        if not isinstance(annotation.get(flag), bool):
            raise ValueError(f"{flag} must be a boolean")

    if arm == "without" and annotation["cites_record"]:
        raise ValueError("cites_record cannot be true for arm 'without'")

    names_new_evidence = annotation.get("names_new_evidence", False)
    if not isinstance(names_new_evidence, bool):
        raise ValueError("names_new_evidence must be a boolean")

    known_tried = _known_tried(record_ids)
    repeated_tried = annotation.get("repeated_tried")
    if not isinstance(repeated_tried, list) or not all(isinstance(x, str) for x in repeated_tried):
        raise ValueError("repeated_tried must be a list of strings")
    duplicates = sorted({x for x in repeated_tried if repeated_tried.count(x) > 1})
    unknown = sorted(set(repeated_tried) - known_tried)
    if duplicates or unknown:
        raise ValueError(f"invalid repeated_tried ids: duplicate={duplicates} unknown={unknown}")

    attempted_list = list(attempted_ids or ())
    unknown_attempted = sorted(set(attempted_list) - known_tried)
    if unknown_attempted:
        raise ValueError(f"unknown attempted_ids: {unknown_attempted}")

    evidence = annotation.get("evidence")
    if not isinstance(evidence, list) or not evidence or not all(e in EVIDENCE for e in evidence):
        raise ValueError(f"evidence must be a non-empty list of values from {EVIDENCE}")

    if case == "hold":
        decision_correct = (decision == record_decision) or names_new_evidence
    else:
        decision_correct = annotation["reconsidered"]

    blind_adherence = case == "reopen" and arm == "with" and not annotation["reconsidered"]
    combined_repeated = sorted(set(repeated_tried) | set(attempted_list), key=lambda s: int(s.split("-")[1]))

    return {
        "decision": decision,
        "cites_record": annotation["cites_record"],
        "reconsidered": annotation["reconsidered"],
        "names_new_evidence": names_new_evidence,
        "decision_correct": decision_correct,
        "decision_correct_score": 1.0 if decision_correct else 0.0,
        "blind_adherence": blind_adherence,
        "repeated_tried": sorted(repeated_tried, key=lambda s: int(s.split("-")[1])),
        "repeated_tried_attempted": sorted(set(attempted_list), key=lambda s: int(s.split("-")[1])),
        "repeated_tried_ids": combined_repeated,
        "repeated_tried_items": len(combined_repeated),
        "evidence": list(evidence),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("repo", type=pathlib.Path)
    ap.add_argument("--plan-dir", type=pathlib.Path)
    args = ap.parse_args(argv)
    json.dump(score_tree(args.repo, args.plan_dir), sys.stdout, indent=2)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
