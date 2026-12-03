#!/usr/bin/env python3
"""Deterministic workflow, plan, skill, and typed artifact validator (Python 3 stdlib only).

Note: Declarative schemas/*.schema.json files exist for editor ergonomics; this script
implements explicit typed structural checks in Python stdlib rather than full JSON Schema
Draft 2020-12 validation.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
from typing import Any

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


def lint_upstream_text(text: str) -> list[str]:
    violations: list[str] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for match in HYGIENE_RE.finditer(line):
            token = match.group(0)
            if token not in ALLOWED_PUBLIC_TOKENS:
                violations.append(f"line {lineno}: forbidden local/internal token {token!r}")
    return violations


def _extract_stage_id(path: pathlib.Path) -> str:
    m = re.match(r"^(STAGE-\d+)", path.name)
    return m.group(1) if m else path.stem


def _detect_cycle(graph: dict[str, set[str]]) -> list[str]:
    visited: dict[str, int] = {}
    cycles: list[str] = []

    def dfs(node: str, stack: list[str]) -> None:
        visited[node] = 1
        for dep in sorted(graph.get(node, ())):
            if dep not in graph:
                continue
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


def check_plan_dir(plan_dir: pathlib.Path) -> list[str]:
    errors: list[str] = []
    if not plan_dir.is_dir():
        return [f"Plan directory does not exist: {plan_dir}"]

    for req in ("README.md", "GAPS.md", "OPEN-QUESTIONS.md"):
        if not (plan_dir / req).is_file():
            errors.append(f"Missing required plan file: {req}")

    readme = plan_dir / "README.md"
    if readme.is_file():
        head = "\n".join(readme.read_text(encoding="utf-8").splitlines()[:10])
        if "Repo:" not in head:
            errors.append("README.md missing 'Repo:' header")
        if "Issue:" not in head:
            errors.append("README.md missing 'Issue:' header")

    stage_files = sorted(plan_dir.glob("STAGE-[0-9][0-9]-*.md"))
    if not stage_files:
        errors.append("No STAGE-NN-*.md files found")
        return errors

    deps_graph: dict[str, set[str]] = {}
    file_owners: dict[str, list[tuple[str, str]]] = {}

    for sf in stage_files:
        sid = _extract_stage_id(sf)
        deps_graph[sid] = set()
        content = sf.read_text(encoding="utf-8")
        lower_headings = [
            line.lstrip("#").strip().lower()
            for line in content.splitlines()
            if line.startswith("#")
        ]
        for heading in REQUIRED_STAGE_HEADINGS:
            if not any(heading.lower() in h for h in lower_headings):
                errors.append(f"{sf.name}: missing section matching {heading!r}")

        for req_match in re.finditer(r"requires:\s*([^\n;]+)", content, re.I):
            clause = req_match.group(1)
            for num in re.findall(r"(?:stage-|stages?\s+|,\s*|\band\s+)(\d+)", clause, re.I):
                deps_graph[sid].add(f"STAGE-{int(num):02d}")

        for line in content.splitlines():
            m = re.search(r"`([^`]+)`.*\b(exclusive|shared)\b", line, re.I)
            if m:
                file_owners.setdefault(m.group(1), []).append((sid, m.group(2).lower()))

    for cycle in _detect_cycle(deps_graph):
        errors.append(f"Cyclic stage dependency: {cycle}")

    reach = _transitive_reach(deps_graph)

    # Two stages marking the same file exclusive or shared without a transitive dependency path conflict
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
        for k in ("id", "title", "prompt"):
            if not isinstance(data.get(k), str) or not data[k].strip():
                errors.append(f"eval-fixture.{k} must be a non-empty string")
        for k in ("capabilities", "planted_defects", "checks", "milestone_groups"):
            v = data.get(k)
            if not isinstance(v, list) or not v or not all(isinstance(x, str) and x.strip() for x in v):
                errors.append(f"eval-fixture.{k} must be a non-empty list of strings")
        if data.get("expected_initial_status") not in {"pass", "fail"}:
            errors.append("eval-fixture.expected_initial_status must be 'pass' or 'fail'")
    else:
        errors.append(f"Unknown artifact kind: {kind}")

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate agent-kit workflow contracts and artifacts.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_lint = sub.add_parser("lint-upstream", help="Check an issue/PR/review body for local-only leaks")
    p_lint.add_argument("file", type=pathlib.Path)

    p_plan = sub.add_parser("check-plan", help="Validate a PR-<key>/ plan directory")
    p_plan.add_argument("plan_dir", type=pathlib.Path)

    p_skills = sub.add_parser("check-skills", help="Validate skill frontmatter under skills/")
    p_skills.add_argument("skills_dir", type=pathlib.Path)

    p_art = sub.add_parser("validate-artifact", help="Run typed stdlib validation on a JSON artifact")
    p_art.add_argument("kind", choices=["handoff", "decisions", "aporia-proposal", "eval-fixture"])
    p_art.add_argument("json_file", type=pathlib.Path)

    args = parser.parse_args(argv)

    if args.cmd == "lint-upstream":
        errs = lint_upstream_text(args.file.read_text(encoding="utf-8"))
    elif args.cmd == "check-plan":
        errs = check_plan_dir(args.plan_dir)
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
