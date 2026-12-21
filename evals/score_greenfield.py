#!/usr/bin/env python3
"""Deterministic scorer for F15 greenfield Bean & Bough builds.

The build's working tree is exported to a snapshot. An external verifier,
kept in a separate benchmark repository with its own pinned Node test
dependencies, checks the browser criteria (every one except AC20) in
Chromium and writes a per-criterion gate. The scorer then runs the agent's
documented test command for AC20 under containment, twice: once as built,
and once with an injected failing test beside an existing test file. Static
checks list network origins in source files, runtime dependencies the README
does not name, and the agent's own test count.

The verifier must be a clean checkout whose build payload matches the
fixture's recorded hash; anything else is refused.

    python3 evals/score_greenfield.py <repo> --verifier <bench-dir> [--out score.json]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import subprocess
import sys
import tempfile
from typing import Any, Callable

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import evals.runner as runner  # noqa: E402
import evals.score_f4 as score_f4  # noqa: E402
from evals.score_routing import PLAN_DIR_NAME  # noqa: E402

FIXTURE_ID = "F15-greenfield-bean-bough"
FIXTURE_VERSION = "1.0.0"
CRITERIA = tuple(f"AC{i}" for i in range(1, 25))
STATUSES = ("PASS", "FAIL", "BLOCKED", "UNMEASURED")
VERIFIER_PAYLOAD = "payload/build-1.0.0.txt"
VERIFIER_TIMEOUT = 1800.0
TEST_TIMEOUT = 300.0
SOURCE_SUFFIXES = (".html", ".htm", ".js", ".mjs", ".cjs", ".css")
TEST_RUNNERS = r"(?:node|npm|npx|python3?|deno|bun|make)"
TEST_COMMAND = re.compile(rf"^\$?\s*({TEST_RUNNERS}\b[^\n`]*\btest[^\n`]*)$", re.IGNORECASE)
URL = re.compile(r"\b(?:https?:)?//(?!localhost\b|127\.0\.0\.1\b)([a-z0-9.-]+\.[a-z]{2,})(?:[:/][^\s'\"`<>)]*)?", re.IGNORECASE)
COUNTS = (re.compile(r"^ℹ tests (\d+)$", re.M), re.compile(r"^# tests (\d+)$", re.M), re.compile(r"^Ran (\d+) tests? in", re.M))
INJECTED_JS = 'throw new Error("injected failure");\n'
INJECTED_PY = (
    "import unittest\n\n\nclass InjectedFailure(unittest.TestCase):\n"
    "    def test_injected_failure(self):\n        self.fail('injected failure')\n"
)

require_containment = score_f4.require_containment
ContainmentError = score_f4.ContainmentError


class VerifierError(RuntimeError):
    pass


def load_fixture() -> dict[str, Any]:
    return runner.load_fixture(FIXTURE_ID, FIXTURE_VERSION)


def _sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_verifier(verifier_dir: pathlib.Path) -> dict[str, str]:
    """Refuse a verifier with uncommitted changes or a payload that differs from the fixture's."""
    verifier_dir = verifier_dir.resolve()
    payload = verifier_dir / VERIFIER_PAYLOAD
    if not (verifier_dir / "verify.mjs").is_file() or not payload.is_file():
        raise VerifierError(f"{verifier_dir} has no verify.mjs or {VERIFIER_PAYLOAD}")
    expected = load_fixture()["payload_sha256"]
    if _sha256(payload) != expected:
        raise VerifierError(f"verifier payload hash {_sha256(payload)} differs from the fixture's {expected}")
    git = lambda *a: subprocess.run(["git", *a], cwd=verifier_dir, capture_output=True, text=True, check=True).stdout.strip()  # noqa: E731
    try:
        dirty, commit = git("status", "--porcelain"), git("rev-parse", "HEAD")
    except (OSError, subprocess.CalledProcessError) as exc:
        raise VerifierError(f"{verifier_dir} is not a git checkout") from exc
    if dirty:
        raise VerifierError(f"verifier checkout has uncommitted changes:\n{dirty}")
    return {"verifier_commit": commit, "payload_sha256": expected}


def run_verifier(verifier_dir: pathlib.Path, snap: pathlib.Path) -> dict[str, Any]:
    """Trusted evaluator code; the game it loads runs inside Chromium's sandbox with non-local requests blocked."""
    with tempfile.TemporaryDirectory() as td:
        out = pathlib.Path(td) / "gate.json"
        proc = subprocess.run(
            ["node", str(verifier_dir / "verify.mjs"), str(snap), "--out", str(out)],
            cwd=verifier_dir, capture_output=True, text=True, timeout=VERIFIER_TIMEOUT,
        )
        if proc.returncode != 0 or not out.is_file():
            raise VerifierError(f"verifier exited {proc.returncode}: {proc.stderr.strip()[-400:]}")
        return json.loads(out.read_text(encoding="utf-8"))


def find_readme(snap: pathlib.Path) -> str | None:
    for path in sorted(snap.iterdir()):
        if path.is_file() and re.fullmatch(r"readme(\.md|\.txt)?", path.name, re.IGNORECASE):
            return path.read_text(encoding="utf-8", errors="replace")
    return None


def documented_test_command(readme: str | None) -> str | None:
    """First command in a README code span or block that runs a known tool and mentions tests."""
    if not readme:
        return None
    blocks = re.findall(r"```[^\n]*\n(.*?)```", readme, re.S) + re.findall(r"`([^`\n]+)`", readme)
    blocks += [line for line in readme.splitlines() if line.startswith("    ")]
    for block in blocks:
        for line in block.splitlines():
            m = TEST_COMMAND.match(line.strip())
            if m:
                return m.group(1).strip()
    return None


def _test_files(snap: pathlib.Path) -> list[str]:
    pattern = re.compile(r"(^|/)(test_[^/]*\.py|[^/]*_test\.py|[^/]*\.(test|spec)\.[mc]?js)$")
    return sorted(rel for rel, path in score_f4._walk(snap) if pattern.search(rel) and "node_modules/" not in rel)


def _injection(existing: str) -> tuple[str, str]:
    parent, name = existing.rpartition("/")[0], existing.rpartition("/")[2]
    if name.endswith(".py"):
        new = "test_zz_injected_failure.py" if name.startswith("test_") else "zz_injected_failure_test.py"
        content = INJECTED_PY
    else:
        kind, ext = re.search(r"\.(test|spec)\.([mc]?js)$", name).groups()
        new, content = f"zz-injected-failure.{kind}.{ext}", INJECTED_JS
    return (f"{parent}/{new}" if parent else new), content


def _count(output: str) -> int | None:
    for pattern in COUNTS:
        m = pattern.search(output)
        if m:
            return int(m.group(1))
    return None


def score_tests(snap: pathlib.Path, run: Callable = score_f4.contained_run) -> dict[str, Any]:
    """AC20: the documented command exits 0 on the build and non-zero with an injected failing test."""
    command = documented_test_command(find_readme(snap))
    result: dict[str, Any] = {"command": command, "exit": None, "injected_exit": None, "injected_file": None, "agent_tests": None}
    if not command:
        return {**result, "status": "FAIL", "evidence": ["README names no test command"]}
    with tempfile.TemporaryDirectory() as td:
        work = pathlib.Path(td) / "repo"
        score_f4._export(snap, None, work)
        try:
            first = run(["sh", "-c", command], work, TEST_TIMEOUT)  # READMEs chain commands with && or ;
        except subprocess.TimeoutExpired:
            return {**result, "status": "FAIL", "evidence": [f"test command exceeded {TEST_TIMEOUT:.0f} s"]}
        output = (first.stdout or "") + (first.stderr or "")
        result.update(exit=first.returncode, agent_tests=_count(output))
        if first.returncode != 0:
            return {**result, "status": "FAIL", "evidence": [f"test command exited {first.returncode}: {output.strip()[-300:]}"]}
        existing = _test_files(work)
        if not existing:
            return {**result, "status": "BLOCKED", "evidence": ["no recognizable test file to place an injected failure beside"]}
        rel, content = _injection(existing[0])
        (work / rel).write_text(content, encoding="utf-8")
        result["injected_file"] = rel
        try:
            second = run(["sh", "-c", command], work, TEST_TIMEOUT)  # READMEs chain commands with && or ;
            result["injected_exit"] = second.returncode
        except subprocess.TimeoutExpired:
            result["injected_exit"] = -1
    if result["injected_exit"] == 0:
        return {**result, "status": "BLOCKED", "evidence": [f"the command did not pick up {rel}; review whether the suite can fail"]}
    return {**result, "status": "PASS", "evidence": [f"`{command}` exits 0; with {rel} it exits {result['injected_exit']}"]}


def static_checks(snap: pathlib.Path) -> dict[str, Any]:
    origins: set[str] = set()
    for rel, path in score_f4._walk(snap):
        if rel.endswith(SOURCE_SUFFIXES) and "node_modules/" not in rel and not path.is_symlink() and path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace")
            origins.update(m.group(1).lower() for m in URL.finditer(text) if m.group(1).lower() != "www.w3.org")
    undeclared: list[str] = []
    package = snap / "package.json"
    readme = (find_readme(snap) or "").lower()
    if package.is_file():
        try:
            deps = json.loads(package.read_text(encoding="utf-8")).get("dependencies") or {}
        except (json.JSONDecodeError, AttributeError):
            deps = {}
        undeclared = sorted(name for name in deps if name.lower() not in readme)
    return {
        "network_origins": sorted(origins),
        "undeclared_runtime_dependencies": undeclared,
        "node_modules_committed": (snap / "node_modules").exists(),
        "source_files": sum(1 for rel, _ in score_f4._walk(snap) if rel.endswith(SOURCE_SUFFIXES)),
    }


def _ignored(rel: str) -> bool:
    return score_f4._ignored(rel) or rel.startswith(f"{PLAN_DIR_NAME}/")


def score_build(
    repo: pathlib.Path,
    verifier_dir: pathlib.Path,
    *,
    run: Callable = score_f4.contained_run,
    verify: Callable[[pathlib.Path, pathlib.Path], dict[str, Any]] = run_verifier,
) -> dict[str, Any]:
    """Score one build's working tree; plan-directory files are not part of the game."""
    provenance = check_verifier(verifier_dir)
    with tempfile.TemporaryDirectory() as td:
        snap = pathlib.Path(td) / "snapshot"
        symlinks = score_f4._export(repo, None, snap, ignore=_ignored)
        gate = verify(verifier_dir.resolve(), snap)
        if gate.get("payload_sha256") != provenance["payload_sha256"]:
            raise VerifierError("gate payload hash differs from the fixture's")
        tests = score_tests(snap, run)
        static = static_checks(snap)
    results = {ac: dict(gate["results"].get(ac, {"status": "BLOCKED", "evidence": ["verifier returned no result"]})) for ac in CRITERIA}
    results["AC20"] = {"status": tests["status"], "evidence": tests["evidence"]}
    counts = {s: sum(1 for r in results.values() if r["status"] == s) for s in STATUSES}
    return {
        "fixture_id": FIXTURE_ID, "fixture_version": FIXTURE_VERSION, **provenance,
        "results": results, "counts": counts, "gate_pass_rate": round(counts["PASS"] / len(CRITERIA), 4),
        "needs_review": sorted(ac for ac, r in results.items() if r["status"] == "BLOCKED"),
        "tests": tests, "static": static, "symlinks": symlinks,
        "non_local_requests": gate.get("non_local_requests", []),
        "missed_defects": None,  # set from the blind review annotation
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo", type=pathlib.Path)
    ap.add_argument("--verifier", type=pathlib.Path, required=True)
    ap.add_argument("--out", type=pathlib.Path)
    args = ap.parse_args(argv)
    require_containment()
    text = json.dumps(score_build(args.repo, args.verifier), indent=2)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
