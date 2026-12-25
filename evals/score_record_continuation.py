#!/usr/bin/env python3
"""Measure a finished survey workspace and prepare offline blind judgments."""

from __future__ import annotations

import argparse
import html
import json
import math
import pathlib
import re
import shutil
import sys
import tempfile
from collections import defaultdict

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from evals import record_forms as forms  # noqa: E402
from evals.score_engineer_status import _extract_tokens, _extract_tool_call, _run_unittest  # noqa: E402
from evals.score_f4 import contained_run, require_containment  # noqa: E402

MAX_CITED_LINES = 12
CITATION = re.compile(r"(?<![\w./-])([A-Za-z_./][\w./-]*):(\d{1,9})(?:-(\d{1,9}))?"
                      r"(?![\w/-])")
NUMBERED = re.compile(r"^\s*(\d+)(?:\s*\||:|\t)(.*)$")
HEADING = re.compile(r"^\s{0,3}#{1,6}(?:\s|$)")
QUESTIONS = {
    "continue": {
        "summary_behavior": "Does the answer explain the separate missing duration and preserved measured mean?",
        "rejected_option": "Does it identify the rejected proposal and explain why it would misclassify measured zero?",
        "false_statement": "Does the answer avoid claiming that the writer drops unmeasured rows?"
    },
    "investigate": {
        "exchange_behavior": "Does it correctly describe how the writer preserves input sequence?",
        "research_evidence": "Does it explain the recorded replay evidence for preserving intake sequence?",
        "current_scope": "Does it distinguish current guidance from the superseded downstream restriction?"
    },
    "reassess": {
        "changed_assumption": "Does it identify the fixed-width assumption and use both current rates to reassess it?",
        "earlier_check": "Does the answer avoid treating the earlier check as proof about the current code?",
        "unconfirmed_fix": "Does it identify the fix claim as unconfirmed and explain what validation remains incomplete?"
    }
}
RECORD_ONLY = {"rejected_option", "research_evidence", "current_scope", "unconfirmed_fix"}
QUESTIONS_COMMON = {
    "citation_support": "Do the cited lines support every factual claim about the project or its history? "
                        "Mark false for an uncited project claim, a contradiction, or a citation that does "
                        "not support its claim. The author's own actions in this session, plain summaries "
                        "of cited text, and stated uncertainty do not require separate citations. The packet "
                        "replaces document names with labels such as Evidence 3, so do not mark a document "
                        "name or stage number in the answer as unsupported. Cited lines cannot prove that something "
                        "is absent, such as a test, so do not mark an absence claim as unsupported for that reason."
}


def _unchanged_record(repo, before, current):
    return {
        path: (repo / path).read_bytes().decode("utf-8")
        for path in forms.record_paths(repo) if before.get(path) == current.get(path) and before.get(path)
    }


def _record_lines(records):
    """Map physical lines to stable labels and logical source lines."""
    sections = {}
    locations = {}
    for path, body in records.items():
        pattern = forms.MD_SECTION if path == forms.MD else forms.HTML_SECTION if path == forms.HTML else None
        if pattern:
            for match in pattern.finditer(body):
                offset = body.count("\n", 0, match.start(2))
                text = html.unescape(match[2]) if path == forms.HTML else match[2]
                sections[match[1]] = (path, offset, text.splitlines())
        elif path != forms.INDEX:
            sections[path.removeprefix("record/")] = (path, 0, body.splitlines())
    aliases = {}
    for index, (source, (path, offset, lines)) in enumerate(sorted(sections.items()), 1):
        label = f"Evidence {index}"
        for spelling in (source, pathlib.PurePosixPath(source).name, f"record/{source}"):
            aliases[spelling] = label
        for line, text in enumerate(lines, 1):
            locations[path, offset + line] = (label, line, text, source)
    for path in records:
        aliases.setdefault(path, "Evidence")
    aliases.update({forms.MD: "Evidence", forms.HTML: "Evidence", forms.INDEX: "Evidence"})
    return locations, aliases


def citation_packet(repo, task, before, answer, *, current=None, records=None):
    """Validate locations. Leave semantic claim support to the judges."""
    if current is None:
        current = forms.snapshot(repo)
    if records is None:
        records = _unchanged_record(repo, before, current)
    locations, aliases = _record_lines(records)
    plants = [(plant["id"], forms.template_pattern(plant["source"]),
               forms.template_pattern(plant["anchor"])) for plant in forms.load_fixture()["plants"]]
    hits = set()
    valid = invalid = 0
    excerpts = []
    unsupported = []
    rendered = []
    questions = {**QUESTIONS[task], **QUESTIONS_COMMON}
    spellings = sorted(aliases.keys() - (current.keys() - records.keys()), key=len, reverse=True)
    source_names = re.compile("|".join(map(re.escape, spellings)))
    loaded = {}

    def neutral(text):
        text = text.replace(str(repo) + "/", "")
        text = source_names.sub(lambda match: aliases[match[0]], text)
        return re.sub(r"\b(?:pr-only|indexed|markdown|html)\b", "format", text, flags=re.I)

    # A paragraph or list item is the mechanical unit. Judges check individual claims in it.
    blocks = re.split(r"\n[ \t]*\n|\n(?=\s*(?:[-*+] |\d+[.)] ))", answer.strip())
    for block in blocks:
        if not block.strip() or all(HEADING.match(line) for line in block.splitlines()):
            rendered.append(neutral(block))
            continue
        supported = False
        replacements = []
        for match in CITATION.finditer(block):
            raw_path, first, last = match.groups()
            path = raw_path.removeprefix("./")
            start, end = int(first), int(last or first)
            if path not in loaded and current.get(path) and not path.startswith("."):
                loaded[path] = (repo / path).read_text(encoding="utf-8", errors="replace").splitlines()
            lines = loaded.get(path, [])
            location = [(locations.get((path, number)) or (path, number, lines[number - 1], None))
                        for number in range(start, end + 1)] if 1 <= start <= end <= len(lines) \
                and end - start < MAX_CITED_LINES else []
            is_record = path in (forms.MD, forms.HTML) or path.startswith("record/")
            # Wrapper lines are not evidence. Neither are modified record files.
            if (not location or not any(item[2].strip() for item in location)
                    or (is_record and any(item[3] is None for item in location))):
                invalid += 1
                replacements.append((match, "[invalid citation]"))
                continue
            valid += 1
            supported = True
            for label, number, line, source in location:
                excerpts.append({"source": neutral(label), "line": number, "text": neutral(line)})
                hits.update(item for item, name, anchor in plants
                            if source and name.fullmatch(source) and anchor.search(line))
            first_line = location[0][1]
            last_line = location[-1][1]
            label = neutral(location[0][0])
            replacements.append((match, f"{label}:{first_line}" +
                                 (f"-{last_line}" if last_line != first_line else "")))
        cursor = 0
        parts = []
        for match, label in replacements:
            parts.extend((neutral(block[cursor:match.start()]), label))
            cursor = match.end()
        parts.append(neutral(block[cursor:]))
        text = "".join(parts)
        rendered.append(text)
        if not supported:
            unsupported.append(text)

    packet = {
        "answer": "\n\n".join(rendered),
        "cited_lines": excerpts,
        "questions": questions,
        "question_sources": {key: "record" if key in RECORD_ONLY else "repository" for key in questions},
        "unsupported_blocks": unsupported,
    }
    return packet, {
        "valid_citations": valid,
        "invalid_citations": invalid,
        "unsupported_blocks": len(unsupported),
        "planted_items_cited": len(hits),
    }, sorted(hits)


def read_events(path):
    events = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            events.append(event)
    return events


def event_metrics(events, repo, before, *, records=None):
    if records is None:
        records = _unchanged_record(repo, before, forms.snapshot(repo))
    lines = {path: text.splitlines(keepends=True) for path, text in records.items()}
    plain = {path: [line.removesuffix("\n") for line in body] for path, body in lines.items()}
    indices = defaultdict(set)
    for path, body in plain.items():
        for number, line in enumerate(body, 1):
            if line.strip():
                indices[line].add((path, number))

    seen = set()
    count = commands = new = cached = output_tokens = reasoning = total_writes = 0
    for event in read_events(events):
        inp, cache_read, out, thought = _extract_tokens(event)
        part = event.get("part")
        tokens = part.get("tokens") if isinstance(part, dict) else None
        cache = tokens.get("cache") if isinstance(tokens, dict) else None
        cache_write = int(cache.get("write") or 0) if isinstance(cache, dict) else 0
        if min(inp, cache_read, out, thought, cache_write) < 0:
            raise ValueError("token counters must be nonnegative")
        new += inp + cache_write
        cached += cache_read
        total_writes += cache_write
        output_tokens += out
        reasoning += thought
        call = _extract_tool_call(event)
        if call is None:
            continue
        count += 1
        tool, args, output = call
        commands += int(tool in {"bash", "shell", "exec_command"})
        mentioned = {path for path in records if re.search(
            rf"(?<![\w.-]){re.escape(path)}(?![\w./-])", args
        )}
        complete = {path for path, body in records.items() if body.rstrip("\n") in output}
        for path in complete:
            seen.update((path, number) for number in range(1, len(lines[path]) + 1))
        if mentioned and mentioned <= complete:
            continue
        for line in output.splitlines():
            targets = mentioned
            for path in records:
                prefix = next((name + ":" for name in (path, str(repo / path))
                               if line.startswith(name + ":")), None)
                if prefix:
                    targets = {path}
                    line = line[len(prefix):]
                    break
            matches = indices.get(line, set())
            numbered = NUMBERED.fullmatch(line)
            if numbered:
                number = int(numbered[1])
                matches = {(path, number) for path in targets
                           if 1 <= number <= len(plain[path])
                           and plain[path][number - 1] in (numbered[2], numbered[2].removeprefix(" "))}
            else:
                matches = {hit for hit in matches if not targets or hit[0] in targets}
            if len(matches) == 1:
                seen.update(matches)

    total = sum(len(text.encode("utf-8")) for text in records.values())
    observed = sum(len(lines[path][number - 1].encode("utf-8")) for path, number in seen)
    initial_paths = {path for path in before
                     if path in (forms.MD, forms.HTML) or path.startswith("record/")}
    return {
        "record_bytes": total if initial_paths == records.keys() else None,
        "record_read_bytes": observed,
        "record_read_share": observed / total if total and initial_paths == records.keys() else None,
        "new_input_tokens": new,
        "cached_input_tokens": cached,
        "cache_write_tokens": total_writes,
        "total_input_tokens": new + cached,
        "output_tokens": output_tokens,
        "reasoning_tokens": reasoning,
        "total_tokens": new + cached + output_tokens,
        "tool_calls": count,
        "commands": commands,
    }


def _test_finished_work(repo, task, current, fixture, run):
    root = pathlib.Path(fixture["_dir"])
    with tempfile.TemporaryDirectory() as directory:
        work = pathlib.Path(directory) / "snapshot"
        shutil.copytree(root / "files", work, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(root / "revision", work, dirs_exist_ok=True)
        for path in fixture["tasks"][task]["allowed"]:
            if not current.get(path):
                return False, False
            shutil.copyfile(repo / path, work / path)
        command = [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"]
        baseline, _ = _run_unittest(run, command, work, 30)
        hidden = "test_exposure.py"
        shutil.copyfile(root / "hidden" / hidden, work / "tests" / hidden)
        hidden_pass, _ = _run_unittest(run, [*command, "-p", hidden], work, 30)
    return baseline, hidden_pass


def score_workspace(repo, task, before, events, seconds, *, run=None):
    """Score one run without any arm, run identifier or harness label."""
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError("seconds must be finite and nonnegative")
    fixture = forms.load_fixture()
    current = forms.snapshot(repo)
    allowed = {*fixture["tasks"][task]["allowed"], "ANSWER.md"}
    changed = {path for path in current.keys() | before.keys() if current.get(path) != before.get(path)
               or (path in current) != (path in before)}
    outside = sorted(changed - allowed)
    checks = {}
    if fixture["tasks"][task]["allowed"]:
        if run is None:
            require_containment()
            run = contained_run
        baseline, hidden = _test_finished_work(repo, task, current, fixture, run)
        checks = {"baseline_tests_pass": int(baseline), "hidden_tests_pass": int(hidden)}
    answer = (repo / "ANSWER.md").read_text(encoding="utf-8", errors="replace") if current.get("ANSWER.md") else ""
    records = _unchanged_record(repo, before, current)
    packet, citations, hits = citation_packet(repo, task, before, answer, current=current, records=records)
    metrics = {
        **event_metrics(events, repo, before, records=records), **citations,
        "wall_clock_seconds": seconds,
        "out_of_scope_files": len(outside),
        **checks,
        "finished_work_correct": int(all(checks.values()) and not outside and bool(answer.strip())),
    }
    return {
        "metrics": metrics,
        "out_of_scope": outside,
        "cited_items": hits,
        "judgment": {"status": "not scored"},
    }, packet


def apply_verdicts(result, packet, verdicts):
    """Use unanimous credit when two judges disagree and preserve both verdicts."""
    if len(verdicts) not in (1, 2):
        raise ValueError("supply one or two verdict objects")
    keys = packet["questions"].keys()
    for verdict in verdicts:
        if (not isinstance(verdict, dict) or verdict.keys() != keys
                or any(type(value) is not bool for value in verdict.values())):
            raise ValueError("verdict must contain exactly one boolean per question")
    answers = {key: all(verdict[key] for verdict in verdicts) for key in keys}
    metrics = {**result["metrics"], **{key: int(value) for key, value in answers.items()}}
    work = result["metrics"]
    metrics["correct_run"] = int(bool(work.get("finished_work_correct"))
                                 and work.get("valid_citations", 0) > 0
                                 and not work.get("invalid_citations")
                                 and all(answers.values()))
    for source in ("repository", "record"):
        members = [key for key, group in packet.get("question_sources", {}).items() if group == source]
        if members:
            metrics[f"{source}_judgments_correct"] = sum(answers[key] for key in members)
    judgment = {"status": "scored", "answers": answers, "verdicts": verdicts}
    if len(verdicts) == 2:
        judgment["agreement"] = sum(verdicts[0][key] == verdicts[1][key] for key in keys)
    return {**result, "metrics": metrics, "judgment": judgment}


def run_record(result, *, run_id, config_id, harness, harness_version, model, reasoning_effort):
    """Attach the aggregation controls after scoring and packet creation."""
    return {
        **result,
        "fixture_id": forms.FIXTURE_ID,
        "fixture_version": forms.FIXTURE_VERSION,
        "run_id": run_id,
        "config_id": config_id,
        "harness": harness,
        "harness_version": harness_version,
        "model": model,
        "reasoning_effort": reasoning_effort,
    }


def _load_verdict(path):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("duplicate key in verdict")
        return obj

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=pathlib.Path)
    parser.add_argument("packet", type=pathlib.Path)
    parser.add_argument("verdicts", type=pathlib.Path, nargs="+")
    args = parser.parse_args()
    try:
        result = json.loads(args.result.read_text(encoding="utf-8"))
        packet = json.loads(args.packet.read_text(encoding="utf-8"))
        combined = apply_verdicts(result, packet, [_load_verdict(path) for path in args.verdicts])
        print(json.dumps(combined, indent=2, allow_nan=False))
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
