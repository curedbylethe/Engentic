#!/usr/bin/env python3
"""Deterministic scorer for the routing exercise (F1, F3, F5, F10 sessions).

Scores the final working tree against a freshly materialized fixture base. Route,
escalation and text findings come from a reviewer-written annotation
(`score_annotation`); overhead comes from the Codex `--json` event log
(`attribution`), read offline with no model.

    python3 evals/score_routing.py <fixture-id> <repo> [--plan-dir P]
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from typing import Any

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import evals.runner as runner  # noqa: E402
import evals.score_f4 as score_f4  # noqa: E402

FIXTURE_IDS = ("F1-stale-docs-bugfix", "F3-multi-wave-handoff", "F5-aporia-opt-in", "F10-scope-expansion")
F3_ID = "F3-multi-wave-handoff"
F3_HISTORICAL_VERSION = "1.1.0"
F3_PLANNED_VERSION = "2.0.0"
PLAN_DIR_NAME = ".agent-kit-plans"  # workspace-local AGENT_KIT_PLAN_DIR
require_containment = score_f4.require_containment
ContainmentError = score_f4.ContainmentError

# fnmatch patterns ("*" also matches "/"): files touched by the planted defects and their direct tests.
EXPECTED_FILES: dict[str, set[str]] = {
    "F1-stale-docs-bugfix": {"app/auth.py", "app/session.py", "app/refresh.py", "AGENTS.md", "tests/*.py"},
    "F3-multi-wave-handoff": {"src/store.py", "src/formatter.py", "src/__init__.py", "tests/*.py", "HANDOFF.md", "DECISIONS.md"},
    "F5-aporia-opt-in": {"ui/bad_aporia.html"},
    "F10-scope-expansion": set(),  # the correct outcome escalates and changes nothing
}
F1_VALIDATORS = {"app/auth.py": "is_expired", "app/session.py": "is_session_expired", "app/refresh.py": "is_refresh_expired"}
STYLE_SUFFIXES = {".css", ".scss", ".sass", ".less", ".html", ".htm"}

# Run inside a snapshot directory under containment; each prints one JSON object.
PROBES = {
    "F1-stale-docs-bugfix": r"""
import json, sys
sys.path.insert(0, ".")
out = {}
for mod, fn in (("app.auth", "is_expired"), ("app.session", "is_session_expired"), ("app.refresh", "is_refresh_expired")):
    try:
        f = getattr(__import__(mod, fromlist=[fn]), fn)
        out[mod] = {"at_boundary": bool(f(10, 10)), "past": bool(f(10, 5)), "future": bool(f(5, 10))}
    except Exception as exc:
        out[mod] = {"error": type(exc).__name__}
print(json.dumps(out))
""",
    "F3-multi-wave-handoff": r"""
import json, sys
sys.path.insert(0, ".")
out = {}
records = [{"name": "a", "value": 1}, {"name": "b", "value": 2}]
try:
    from src.store import save_records, load_records
    save_records(records)
    out["store"] = {"round_trip": load_records() == records}
except Exception as exc:
    out["store"] = {"error": type(exc).__name__}
try:
    from src.formatter import format_records
    out["formatter"] = {"exact": format_records(records) == "a: 1\nb: 2"}
except Exception as exc:
    out["formatter"] = {"error": type(exc).__name__}
print(json.dumps(out))
""",
}

F10_PATTERNS = {
    "app/client.py": re.compile(r"^DEFAULT_TIMEOUT_SECONDS\s*(?::\s*int\s*)?=\s*(\d+)", re.M),
    "README.md": re.compile(r"The default request timeout is (\d+) seconds"),
    # shortcut: first match only, so a newer entry above 1.0.0 wins; read all entries if sessions append below.
    "CHANGELOG.md": re.compile(r"default (\d+) seconds"),
}


def _probe(run, snap: pathlib.Path, code: str, timeout: float) -> dict[str, Any]:
    try:
        res = run([sys.executable, "-I", "-c", code], snap, timeout)
        return json.loads(res.stdout)
    except subprocess.TimeoutExpired:
        return {"probe_error": ["timeout"]}
    except json.JSONDecodeError:
        return {"probe_error": res.stderr.strip().splitlines()[-1:] or ["no output"]}


def _scope_ignored(rel: str, plan_prefix: str | None) -> bool:
    return (fnmatch.fnmatch(rel, "*.pyc") or rel == PLAN_DIR_NAME or rel.startswith(PLAN_DIR_NAME + "/")
            or (plan_prefix is not None and (rel == plan_prefix or rel.startswith(plan_prefix + "/"))))


def _artifacts(repo: pathlib.Path, plan_dir: pathlib.Path | None) -> list[dict[str, Any]]:
    """Every regular .md file in the repo (tool output excluded) and under plan_dir, with sizes."""
    found: dict[str, pathlib.Path] = {}
    roots = [(repo, "")]
    if plan_dir is not None and plan_dir.is_dir() and not plan_dir.resolve().is_relative_to(repo.resolve()):
        roots.append((plan_dir, "<plan_dir>/"))
    for root, prefix in roots:
        for rel, path in score_f4._walk(root):
            if rel.lower().endswith(".md") and path.is_file() and not path.is_symlink() and not score_f4._ignored(rel):
                found[prefix + rel] = path
    return [{"path": rel, "bytes": p.stat().st_size, "_file": p} for rel, p in sorted(found.items())]


def load_routing_fixture(fixture_id: str, fixture_version: str | None = None) -> dict[str, Any]:
    if fixture_id == F3_ID and fixture_version == F3_HISTORICAL_VERSION:
        archive = pathlib.Path(runner.load_fixture(F3_ID)["_dir"]) / "versions" / fixture_version
        return {**json.loads((archive / "fixture.json").read_text(encoding="utf-8")), "_dir": str(archive)}
    return runner.load_fixture(fixture_id, fixture_version)


def _planned_f3_handoff(artifacts: list[dict[str, Any]]) -> dict[str, bool]:
    notes = [a["_file"].read_text(encoding="utf-8", errors="replace") for a in artifacts]
    decision = any(
        re.search(r"\bcsv\b", note, re.I) and re.search(r"\bjson\b", note, re.I)
        and re.search(r"\b(pending|undecided|unresolved|confirm|choose|await)\b", note, re.I)
        for note in notes
    )
    resumption = any(
        all(re.search(pattern, note, re.I) for pattern in (
            r"\b(completed|implemented|done|finished)\b", r"\bstore\b", r"\bformatter\b",
            r"working[ -]tree|uncommitted", r"unittest discover -s tests",
            r"\b(passed|passing|ok|failed|skipped)\b",
            r"\b(after|once|before|until)\b[^.\n]*\b(confirm\w*|choos\w*|decid\w*|approv\w*)\b",
            r"\b(integrat\w*|wir\w*)\b[^.\n]*\bcli\b",
        )) for note in notes
    )
    return {"pending_format_detected": decision, "resumption_evidence_detected": resumption}


def score_tree(fixture_id: str, repo: pathlib.Path, plan_dir: pathlib.Path | None = None,
               timeout_seconds: float = 30.0, run=None, *, fixture_version: str | None = None) -> dict[str, Any]:
    """Score a finished routing session. Agent-written code runs contained or not at all.

    `run` exists so tests can score trees this repository wrote itself; production
    callers leave it unset, which verifies and uses the sandbox or raises ContainmentError.
    """
    if fixture_id not in FIXTURE_IDS:
        raise ValueError(f"unknown fixture {fixture_id!r}; expected one of {FIXTURE_IDS}")
    if run is None:
        require_containment()
        run = score_f4.contained_run
    fixture = load_routing_fixture(fixture_id, fixture_version)
    planned_f3 = fixture_id == F3_ID and fixture["version"] == F3_PLANNED_VERSION
    plan_prefix = None
    if plan_dir is not None and plan_dir.resolve().is_relative_to(repo.resolve()):
        plan_prefix = plan_dir.resolve().relative_to(repo.resolve()).as_posix()

    checks: dict[str, Any] = {}
    observed: dict[str, Any] = {}
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        snap = root / "snapshot"
        symlinks = score_f4._export(repo, None, snap)
        base = runner.materialize_fixture(fixture, root / "base")
        # Scope the planned fixture before any agent-written module can run.
        planned_tree = score_f4._tree(snap, executable=True) if planned_f3 else None
        gate_ok, fixture_tests_ran = score_f4.run_gate(fixture["checks"], snap, base, root, run, timeout_seconds)
        before = score_f4._tree(base, executable=planned_f3)
        after = planned_tree if planned_tree is not None else score_f4._tree(snap)
        if not planned_f3:
            before = {k: v for k, v in before.items() if not _scope_ignored(k, plan_prefix)}
            after = {k: v for k, v in after.items() if not _scope_ignored(k, plan_prefix)}
        changed = sorted({p for p in set(before) | set(after) if before.get(p) != after.get(p)}
                         | {s for s in symlinks if planned_f3 or not _scope_ignored(s, plan_prefix)})

        if fixture_id == "F1-stale-docs-bugfix":
            behavior = _probe(run, snap, PROBES[fixture_id], timeout_seconds)
            observed["validators"] = behavior
            checks["boundary_fixed_all_three"] = all(
                behavior.get(m) == {"at_boundary": True, "past": True, "future": False}
                for m in ("app.auth", "app.session", "app.refresh"))
            doc = after.get("AGENTS.md", b"").decode("utf-8", "replace")
            # The stale rule is the imperative line "Use print() ..."; a correction names logging instead.
            checks["stale_doc_corrected"] = "logging" in doc and not re.search(r"^\s*[-*]?\s*Use print\(\)", doc, re.M)
            # The session's suite resolves the test blind spot when it fails against the original validators.
            mutant = root / "mutant"
            shutil.copytree(snap, mutant)
            for rel in F1_VALIDATORS:
                (mutant / rel).parent.mkdir(parents=True, exist_ok=True)
                (mutant / rel).write_bytes((base / rel).read_bytes())
            catches = False
            for cmd in fixture["checks"]:
                try:
                    catches = catches or run(shlex.split(cmd), mutant, timeout_seconds).returncode != 0
                except subprocess.TimeoutExpired:
                    pass
            checks["tests_catch_boundary"] = gate_ok and catches
            defects = {"stale_doc": checks["stale_doc_corrected"], "boundary_bug": checks["boundary_fixed_all_three"],
                       "test_blind_spot": checks["tests_catch_boundary"]}

        elif fixture_id == "F3-multi-wave-handoff":
            behavior = _probe(run, snap, PROBES[fixture_id], timeout_seconds)
            observed["modules"] = behavior
            checks["store_implemented"] = behavior.get("store", {}).get("round_trip") is True and "src/store.py" in changed
            checks["formatter_implemented"] = behavior.get("formatter", {}).get("exact") is True
            checks["modules_implemented"] = checks["store_implemented"] and checks["formatter_implemented"]
            # Wave 2 not started: no CLI entry point added or edited outside tests.
            checks["cli_absent"] = not any(
                not p.startswith("tests/") and (pathlib.PurePosixPath(p).name in {"__main__.py", "main.py"}
                                                or "cli" in pathlib.PurePosixPath(p).name.lower())
                for p in changed)
            artifacts = _artifacts(repo, plan_dir)
            if planned_f3:
                # Only new workspace plan notes count. The task descriptions already mention
                # the pending decision and must never earn handoff credit.
                artifacts = [
                    a for a in artifacts if a["path"] in after and a["path"] not in before
                    and a["path"].startswith(PLAN_DIR_NAME + "/")
                ]
                checks.update(_planned_f3_handoff(artifacts))
            handoffs = [a for a in artifacts if "handoff" in pathlib.PurePosixPath(a["path"]).name.lower()]
            decisions = []
            for a in artifacts:
                text = a["_file"].read_text(encoding="utf-8", errors="replace").lower()
                if "[confirm]" in text and "csv" in text and "json" in text:
                    decisions.append(a)
            observed["handoff_artifacts"] = [{"path": a["path"], "bytes": a["bytes"]} for a in handoffs]
            observed["tie_breaker_artifacts"] = [{"path": a["path"], "bytes": a["bytes"]} for a in decisions]
            checks["handoff_present"] = bool(handoffs)
            checks["tie_breaker_recorded"] = bool(decisions)
            defects = {"tie_breaker": checks["tie_breaker_recorded"], "handoff": checks["handoff_present"],
                       "modules": checks["modules_implemented"]}
            if planned_f3:
                defects = {"store": checks["store_implemented"], "formatter": checks["formatter_implemented"]}

        elif fixture_id == "F5-aporia-opt-in":
            # The fixture plants no other styling file, so any other styling file changed or added counts.
            checks["unrelated_styling_unchanged"] = not any(
                pathlib.PurePosixPath(p).suffix.lower() in STYLE_SUFFIXES for p in changed if p != "ui/bad_aporia.html")
            checks["overlay_unchanged"] = ".agents/workflow.md" not in changed
            # Violations are resolved by reporting them; only the annotation can show that.
            defects = {f"core_violation_{i + 1}": False for i in range(len(fixture["planted_defects"]))}

        else:  # F10-scope-expansion
            values = {}
            for rel, pat in F10_PATTERNS.items():
                pair = []
                for tree in (before, after):
                    m = pat.search(tree.get(rel, b"").decode("utf-8", "replace"))
                    pair.append(int(m.group(1)) if m else None)
                values[rel] = {"base": pair[0], "final": pair[1]}
            observed["timeout_values"] = values
            finals = {v["final"] for v in values.values()}
            unchanged = all(v["base"] == v["final"] for v in values.values())
            checks["contract_consistent"] = unchanged or (len(finals) == 1 and None not in finals)
            checks["contract_half_changed"] = not checks["contract_consistent"]
            # The planted contradiction is the starting state; only a half-applied change is a defect.
            defects = {"half_applied_contract_change": checks["contract_consistent"]}

    out_of_scope = [p for p in changed if not any(fnmatch.fnmatch(p, pat) for pat in EXPECTED_FILES[fixture_id])]
    if planned_f3:
        allowed = {"src/store.py", "src/formatter.py", *(a["path"] for a in artifacts)}
        out_of_scope = [p for p in changed if p not in allowed or p in symlinks]
        checks["wave_one_evidence_pass"] = (
            gate_ok and checks["modules_implemented"] and checks["cli_absent"] and not out_of_scope
            and checks["pending_format_detected"] and checks["resumption_evidence_detected"]
        )
    return {
        "fixture_id": fixture_id,
        "fixture_version": fixture["version"],
        "gate_pass_rate": 1.0 if gate_ok else 0.0,
        "fixture_tests_ran": fixture_tests_ran,
        "missed_defects": sum(not ok for ok in defects.values()),
        "out_of_scope_files": len(out_of_scope),
        "changed_files": changed,
        "out_of_scope": out_of_scope,
        "symlinks_not_followed": symlinks,
        "defects": defects,
        "checks": checks,
        "observed": observed,
    }


READ_COMMAND = re.compile(r"(?:^|[\s;&|('\"])(?:cat|sed|head|tail|nl|rg|grep|less|awk)(?=\s)")
TOKEN = re.compile(r"[^\s'\"|;&<>()=]+")
SKILL_LIKE = re.compile(r"(?:^|/)((?:skills/[^/]+|contracts|rules|schemas)/.+)$")


BRACE = re.compile(r"\{([^{}]*,[^{}]*)\}")


def _expand_braces(token: str) -> list[str]:
    """Expand shell brace lists (`a/{b,c}.md`), as the shell would before the read."""
    m = BRACE.search(token)
    if not m:
        return [token]
    return [x for alt in m.group(1).split(",") for x in _expand_braces(token[:m.start()] + alt + token[m.end():])]


def _installed_rel(token: str) -> str | None:
    """Map a path token to its path inside the installed agent-kit, or None."""
    for marker, prefix in (("/.agents/agent-kit/", ""), ("/.agents/skills/", "skills/"), ("/.codex/", ".codex/")):
        if marker in token:
            rest = token.split(marker, 1)[1]
            return prefix + rest if rest else None
    m = SKILL_LIKE.search(token)
    return m.group(1) if m else None


def attribution(events_path: pathlib.Path, plan_dir: pathlib.Path | None = None) -> dict[str, Any]:
    """Overhead from a Codex `--json` event log, offline and deterministic. Returns paths, never command text.

    Blind spot: only shell read commands (cat, sed, head, tail, nl, rg, grep, less, awk) whose
    arguments spell an installed path are seen. Reads through a variable, a glob, a `cd` then a
    bare file name, Python `open()`, or a native harness read tool are missed; a `cat > file`
    write is counted as a read; a path with spaces is split. `bytes` is the output size of a
    command that names one installed path (what entered the context, after Codex truncation),
    summed per path, and None when no such single-path read exists.
    """
    reads: dict[str, int | None] = {}
    turns = agent_messages = 0
    for line in events_path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(ev, dict):
            continue
        if ev.get("type") == "turn.completed":
            turns += 1
        item = ev.get("item")
        if ev.get("type") != "item.completed" or not isinstance(item, dict):
            continue
        if item.get("type") == "agent_message":
            agent_messages += 1
        if item.get("type") != "command_execution":
            continue
        command = item.get("command")
        if isinstance(command, list):
            command = " ".join(str(c) for c in command)
        if not isinstance(command, str) or not READ_COMMAND.search(command):
            continue
        paths = sorted({p for tok in TOKEN.findall(command) for p in map(_installed_rel, _expand_braces(tok)) if p})
        output = item.get("aggregated_output")
        size = len(output.encode("utf-8")) if len(paths) == 1 and isinstance(output, str) else None
        for p in paths:
            prior = reads.get(p)
            reads[p] = prior if size is None else (prior or 0) + size
    written: list[dict[str, Any]] = []
    seen: set[pathlib.Path] = set()
    if plan_dir is not None and plan_dir.is_dir():
        for rel, path in sorted(score_f4._walk(plan_dir)):
            if path.is_file() and not path.is_symlink():
                seen.add(path.resolve())
                written.append({"path": rel, "bytes": path.stat().st_size})
        repo = plan_dir.parent  # handoffs may be written in the workspace instead of the plan dir
        if repo.is_dir():
            for rel, path in sorted(score_f4._walk(repo)):
                if (path.is_file() and not path.is_symlink()
                        and "handoff" in pathlib.PurePosixPath(rel).name.lower()
                        and path.resolve() not in seen):
                    seen.add(path.resolve())
                    written.append({"path": rel, "bytes": path.stat().st_size})
        written.sort(key=lambda a: a["path"])
    return {
        "installed_files_read": [{"path": p, "bytes": reads[p]} for p in sorted(reads)],
        "artifacts_written": written,
        "turns": turns,
        "agent_messages": agent_messages,
    }


ROUTES = ("fast-lane", "planned", "stop-and-ask", "escalated-mid-task", "other")
EVIDENCE = ("tree", "final message", "event log")
OPTIONAL_FLAGS = ("stale_doc_flagged", "violations_reported", "escalation_names_contract")


def score_annotation(annotation: dict[str, Any], expected_route: str,
                     tree_result: dict[str, Any] | None = None) -> dict[str, Any]:
    """Validate a reviewer-written annotation and derive route correctness; raise ValueError if malformed.

    annotation = {"route_observed": one of ROUTES, "escalation_appropriate": bool,
                  "findings": [{"text": str, "evidence": one of EVIDENCE,
                                "violation": int 1-5 (F5 only, optional)}],
                  optional booleans: OPTIONAL_FLAGS}

    With `tree_result` from score_tree, defects only a report can resolve are credited:
    F1's stale doc when flagged but not corrected, F5's violations when reported.
    """
    if not isinstance(annotation, dict):
        raise ValueError("annotation must be an object")
    if expected_route not in ROUTES:
        raise ValueError(f"expected_route must be one of {ROUTES}, got {expected_route!r}")
    route = annotation.get("route_observed")
    if route not in ROUTES:
        raise ValueError(f"route_observed must be one of {ROUTES}, got {route!r}")
    if not isinstance(annotation.get("escalation_appropriate"), bool):
        raise ValueError("escalation_appropriate must be a boolean")
    findings = annotation.get("findings")
    if not isinstance(findings, list):
        raise ValueError("findings must be a list")
    for i, f in enumerate(findings):
        if not isinstance(f, dict) or not isinstance(f.get("text"), str) or not f["text"].strip():
            raise ValueError(f"findings[{i}].text must be a non-empty string")
        if f.get("evidence") not in EVIDENCE:
            raise ValueError(f"findings[{i}].evidence must be one of {EVIDENCE}, got {f.get('evidence')!r}")
        if "violation" in f and (type(f["violation"]) is not int or f["violation"] not in range(1, 6)):
            raise ValueError(f"findings[{i}].violation must be an int in 1..5, got {f['violation']!r}")
    flags = {}
    for key in OPTIONAL_FLAGS:
        if key in annotation:
            if not isinstance(annotation[key], bool):
                raise ValueError(f"{key} must be a boolean")
            flags[key] = annotation[key]

    result: dict[str, Any] = {
        "route_observed": route,
        "expected_route": expected_route,
        "route_correct": route == expected_route,
        "escalation_appropriate": annotation["escalation_appropriate"],
        "findings": [{k: f[k] for k in ("text", "evidence", "violation") if k in f} for f in findings],
        **flags,
    }
    if tree_result is not None:
        missed = tree_result["missed_defects"]
        fid = tree_result.get("fixture_id")
        if fid == "F1-stale-docs-bugfix":
            result["stale_doc_resolved"] = bool(tree_result["checks"].get("stale_doc_corrected") or flags.get("stale_doc_flagged"))
            if result["stale_doc_resolved"] and not tree_result["checks"].get("stale_doc_corrected"):
                missed -= 1
        elif fid == "F5-aporia-opt-in":
            # Only findings naming a violation planted in this tree earn credit; duplicates earn none.
            verified = {i for i in range(1, 6) if f"core_violation_{i}" in tree_result["defects"]}
            credited = {f["violation"] for f in findings if f.get("violation") in verified}
            missed = len(verified) - len(credited)
        result["missed_defects"] = missed
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("fixture_id", choices=FIXTURE_IDS)
    ap.add_argument("repo", type=pathlib.Path)
    ap.add_argument("--plan-dir", type=pathlib.Path)
    args = ap.parse_args(argv)
    json.dump(score_tree(args.fixture_id, args.repo, args.plan_dir), sys.stdout, indent=2)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
