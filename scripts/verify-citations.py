#!/usr/bin/env python3
"""Verify pinned source citations in a Markdown research report.

Parses `owner/repo@<sha>:<path>#L<a>[-L<b>]` citations and checks each against a
local checkout passed as `--checkout owner/repo=PATH`. A cited file is read with
`git show <sha>:<path>`, so the checkout's working tree state does not matter and
nothing is fetched, built, or executed. A citation whose repository has no supplied
checkout is reported as unchecked and does not fail the run.

Concept inspired by RinDig/icm-architect `scripts/quotes.py` (MIT); the
implementation is original. Python 3.11+ standard library only.
"""

from __future__ import annotations

import argparse
import pathlib
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass

CITATION_RE = re.compile(
    r"(?P<repo>[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+)"
    r"@(?P<sha>[0-9a-fA-F]{7,40})"
    r":(?P<path>[^\s`#<>()\[\]]+)"
    r"(?:#L(?P<start>[0-9]+)(?:-L(?P<end>[0-9]+))?)?"
)


@dataclass(frozen=True)
class Citation:
    repo: str
    sha: str
    path: str
    start: int | None = None
    end: int | None = None

    def label(self) -> str:
        lines = ""
        if self.start is not None:
            lines = f"#L{self.start}" + (f"-L{self.end}" if self.end is not None else "")
        return f"{self.repo}@{self.sha}:{self.path}{lines}"


def find_citations(text: str) -> list[Citation]:
    """Return unique citations in first-appearance order. Bare `owner/repo@<sha>` is not one."""
    found: dict[tuple, Citation] = {}
    for match in CITATION_RE.finditer(text):
        start = match["start"]
        citation = Citation(
            repo=match["repo"],
            sha=match["sha"].lower(),
            # Trailing sentence punctuation is not part of a path.
            path=match["path"].rstrip(".,;:-"),
            start=int(start) if start is not None else None,
            end=int(match["end"]) if match["end"] is not None else None,
        )
        found.setdefault((citation.repo, citation.sha, citation.path, citation.start, citation.end), citation)
    return list(found.values())


def _blob_line_count(checkout: pathlib.Path, sha: str, path: str) -> tuple[int | None, str | None]:
    proc = subprocess.run(
        ["git", "-C", str(checkout), "show", f"{sha}:{path}"],
        capture_output=True,
    )
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip().splitlines()
        return None, detail[0] if detail else f"git exited {proc.returncode}"
    return len(proc.stdout.decode("utf-8", "replace").splitlines()), None


def check_citation(citation: Citation, checkouts: dict[str, pathlib.Path]) -> tuple[str, str]:
    """Return (state, message) with state in ok, fail, unchecked."""
    checkout = checkouts.get(citation.repo)
    if checkout is None:
        return "unchecked", f"no --checkout given for {citation.repo}"
    revision = subprocess.run(
        ["git", "-C", str(checkout), "cat-file", "-e", f"{citation.sha}^{{commit}}"],
        capture_output=True,
    )
    if revision.returncode != 0:
        return "unchecked", f"revision {citation.sha} is unavailable in {citation.repo}"
    count, problem = _blob_line_count(checkout, citation.sha, citation.path)
    if count is None:
        return "fail", f"cannot read {citation.path} at {citation.sha}: {problem}"
    if citation.start is None:
        return "ok", f"file exists ({count} lines)"
    if citation.start < 1:
        return "fail", "line numbers start at 1"
    limit = citation.end if citation.end is not None else citation.start
    if citation.end is not None and citation.end < citation.start:
        return "fail", f"range L{citation.start}-L{citation.end} ends before it starts"
    if limit > count:
        return "fail", f"line {limit} is past the end of the file ({count} lines)"
    return "ok", f"line {limit} of {count}"


def _parse_checkouts(specs: list[str]) -> dict[str, pathlib.Path]:
    checkouts: dict[str, pathlib.Path] = {}
    for spec in specs:
        repo, sep, raw_path = spec.partition("=")
        if not sep or not repo or not raw_path:
            raise ValueError(f"--checkout expects OWNER/REPO=PATH, got {spec!r}")
        checkouts[repo] = pathlib.Path(raw_path)
    return checkouts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify pinned source citations in a Markdown report.")
    parser.add_argument("report", type=pathlib.Path, help="Markdown report to check")
    parser.add_argument(
        "--checkout",
        action="append",
        default=[],
        metavar="OWNER/REPO=PATH",
        help="local checkout of a cited repository; repeat for each repository",
    )
    args = parser.parse_args(argv)

    try:
        checkouts = _parse_checkouts(args.checkout)
    except ValueError as exc:
        parser.error(str(exc))
    if not args.report.is_file():
        print(f"not a file: {args.report}", file=sys.stderr)
        return 2

    citations = find_citations(args.report.read_text(encoding="utf-8"))
    if not citations:
        print(f"no pinned citations found in {args.report}")
        return 0

    states = Counter()
    for citation in citations:
        state, message = check_citation(citation, checkouts)
        states[state] += 1
        if state != "ok":
            print(f"{state}: {citation.label()}: {message}")

    checked = states["ok"] + states["fail"]
    print(f"{checked} checked ({states['fail']} failed), {states['unchecked']} unchecked, {len(citations)} total")
    return 1 if states["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())
