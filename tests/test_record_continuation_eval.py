"""Offline checks for the selective retrieval experiment."""

import pathlib
import shutil
import subprocess
import tempfile
import unittest
import zlib
from unittest import mock

from evals import runner


class RecordFormsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = pathlib.Path(temporary.name).resolve()
        home = self.root / "home"
        home.mkdir()
        env = mock.patch.dict("os.environ", {"HOME": str(home), "ENGENTIC_PLAN_DIR": str(home)})
        env.start()
        self.addCleanup(env.stop)

    def test_round_trip_and_determinism(self):
        from evals import record_forms as forms

        fixture = forms.load_fixture()
        for arm in forms.ARMS:
            with self.subTest(arm=arm):
                first = self.root / f"{arm}-first"
                second = self.root / f"{arm}-second"
                forms.materialize(arm, "continue", first)
                forms.materialize(arm, "continue", second)
                self.assertEqual(forms.snapshot(first), forms.snapshot(second))
                history = forms.git(first, "rev-list", "HEAD").splitlines()
                self.assertEqual(len(history), 2)
                self.assertEqual(history, forms.git(second, "rev-list", "HEAD").splitlines())
                sources = forms.read_sources(first)
                if arm == "pr-only":
                    self.assertEqual(sources, {})
                    continue
                self.assertEqual(sources, forms.render_sources(fixture, history[-1], history[0]))
                record = b"".join((first / path).read_bytes() for path in forms.record_paths(first))
                self.assertGreaterEqual(len(record), 200_000)
                total = sum(map(len, sources.values()))
                tables = sum(len(line) for body in sources.values()
                             for line in body.splitlines(keepends=True) if line.lstrip().startswith(b"|"))
                self.assertLessEqual(tables, total * 0.20)
                self.assertLessEqual(max(map(len, sources.values())), total * 0.10)
                for path, body in sources.items():
                    self.assertGreaterEqual(len(body), 3_000, path)
                    self.assertLessEqual(len(body), 15_000, path)
                paragraphs = [p for p in b"\n\n".join(sources.values()).split(b"\n\n") if len(p) > 120]
                self.assertEqual(len(paragraphs), len(set(paragraphs)))
                self.assertGreaterEqual(len(zlib.compress(record, 9)) / len(record), 0.20)
                for plant in fixture["plants"]:
                    anchor = plant["anchor"].replace("{BASE}", history[-1]).encode()
                    self.assertEqual(sum(body.count(anchor) for body in sources.values()), 1)
                    self.assertIn(anchor, sources[forms.render_source_name(
                        plant["source"], history[-1], history[0])])

    def test_record_uses_project_language(self):
        import re

        from evals import record_forms as forms

        root = pathlib.Path(forms.load_fixture()["_dir"]) / "record"
        experiment = re.compile(r"\b(fixtures?|synthetic|materialized|arms?|answers?|agents?)\b", re.I)
        headings = {"## Context the implementing agent needs", "## What the agent must not do"}
        hits = [(path.relative_to(root).as_posix(), number, line)
                for path in sorted(root.rglob("*.md"))
                for number, line in enumerate(path.read_text().splitlines(), 1)
                if line not in headings and experiment.search(line)]
        self.assertEqual(hits, [])

    def test_capture_checks_stay_private_and_hint_search_detects_them(self):
        import sys

        from evals import record_forms as forms
        from evals.score_f4 import trusted_direct_run

        fixture = forms.load_fixture()
        repo = self.root / "private-checks"
        forms.materialize("pr-only", "reassess", repo)
        leaked = repo / "tests" / "test_capture_contract.py"
        root = pathlib.Path(fixture["_dir"])
        private = root / "hidden" / leaked.name
        self.assertFalse(leaked.exists())
        self.assertNotIn("tests/test_capture_contract.py", forms.git(repo, "ls-files").splitlines())
        self.assertEqual(forms.hint_errors(repo, fixture), [])
        leaked.write_bytes(private.read_bytes())
        self.assertIn("tests/test_capture_contract.py: hint for unconfirmed", forms.hint_errors(repo, fixture))
        leaked.unlink()

        result = trusted_direct_run(
            [sys.executable, "-B", "-m", "unittest", "discover", "-s", str(private.parent), "-p", private.name],
            repo, 30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Ran 3 tests", result.stderr)

    def test_no_hints_in_project_history_or_task_material(self):
        from evals import record_forms as forms

        fixture = forms.load_fixture()
        for arm in forms.ARMS:
            repo = self.root / arm
            forms.materialize(arm, "continue", repo)
            expected = {"PR.md", "TASK.md"}
            if arm != "pr-only":
                expected.update(forms.record_paths(repo))
            self.assertEqual(set(forms.snapshot(repo)) - set(forms.git(repo, "ls-files").splitlines()), expected)
            self.assertEqual(forms.hint_errors(repo, fixture, allow_record=arm != "pr-only"), [])
            for task in fixture["tasks"].values():
                self.assertIn("Use at most 12 lines per citation.", task["prompt"])
                for plant in fixture["plants"]:
                    for term in (plant["anchor"], *plant["terms"]):
                        self.assertNotIn(term.casefold(), task["prompt"].casefold())

    def test_hint_search_checks_unreachable_git_objects_and_comments(self):
        from evals import record_forms as forms

        fixture = forms.load_fixture()
        repo = self.root / "control"
        forms.materialize("pr-only", "continue", repo)
        term = fixture["plants"][0]["terms"][0]
        (repo / "survey" / "levels.py").write_text(f"# {term}\n")
        (repo / "record.md").write_text(term)
        forms.git(repo, "hash-object", "-w", "survey/levels.py")
        errors = forms.hint_errors(repo, fixture)
        self.assertTrue(any("Git object" in error for error in errors))
        self.assertTrue(any("survey/levels.py" in error for error in errors))
        self.assertTrue(any("record.md" in error for error in errors))


class RecordScorerTests(unittest.TestCase):
    def setUp(self):
        from evals import record_forms as forms

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = pathlib.Path(temporary.name).resolve()
        home = self.root / "home"
        home.mkdir()
        env = mock.patch.dict("os.environ", {"HOME": str(home), "ENGENTIC_PLAN_DIR": str(home)})
        env.start()
        self.addCleanup(env.stop)
        self.fixture = forms.load_fixture()
        self.baselines = {}

    def prepare_answer(self, arm, task, name, case):
        import re

        from evals import record_forms as forms

        repo = self.root / f"{arm}-{task}"
        template = self.root / f"reference-{arm}"
        if not template.exists():
            forms.materialize(arm, "continue", template)
        if repo not in self.baselines:
            shutil.copytree(template, repo, ignore=shutil.ignore_patterns(".git"))
            (repo / "TASK.md").write_text(self.fixture["tasks"][task]["prompt"] + "\n")
            record = {path: (repo / path).read_text(encoding="utf-8").splitlines()
                      for path in forms.record_paths(repo)}
            self.baselines[repo] = forms.snapshot(repo), record
        before, record = self.baselines[repo]

        def replace_anchor(match):
            anchor = self.fixture["plants"][int(match[1])]["anchor"]
            pattern = re.escape(anchor).replace(r"\{BASE\}", r"[0-9a-f]{40}")
            hits = [(path, number) for path, lines in record.items()
                    for number, line in enumerate(lines, 1) if re.search(pattern, line)]
            self.assertEqual(len(hits), 1, match[0])
            path, number = hits[0]
            first = number - int(match[2] or 0)
            last = number + int(match[3] or 0)
            return f"{path}:{first}" + (f"-{last}" if first != last else "")

        answer = case["without_record"] if arm == "pr-only" and "without_record" in case else case["answer"]
        (repo / "ANSWER.md").write_text(
            re.sub(r"\{plant:(\d+)(?:-(\d+))?(?:\+(\d+))?\}", replace_anchor, answer) + "\n"
        )
        if task == "continue":
            reference = (template / "survey" / "summary.py" if name == "unfinished"
                         else pathlib.Path(self.fixture["_dir"]) / "reference" / "summary.py")
            code = reference.read_text()
            if arm == "pr-only":
                code = code.replace('"missing_seconds"', '"unmeasured_seconds"')
            (repo / "survey/summary.py").write_text(code)
        return repo, before

    def test_reference_answers_and_independent_failure_modes(self):
        import json

        from evals import record_forms as forms
        from evals import score_record_continuation as score
        from evals.score_f4 import trusted_direct_run

        cases = json.loads((pathlib.Path(self.fixture["_dir"]) / "reference" / "answers.json").read_text())
        checks = {}

        def run_reference(cmd, cwd, timeout):
            key = (tuple(cmd), tuple(sorted(forms.snapshot(cwd).items())))
            if key not in checks:
                checks[key] = trusted_direct_run(cmd, cwd, timeout)
            return checks[key]

        for task, examples in cases.items():
            for arm in forms.ARMS:
                for name, case in examples.items():
                    with self.subTest(task=task, arm=arm, name=name):
                        repo, before = self.prepare_answer(arm, task, name, case)
                        events = self.root / "empty.jsonl"
                        events.touch()
                        result, packet = score.score_workspace(repo, task, before, events, 0,
                                                                run=run_reference)
                        self.assertEqual(result["judgment"]["status"], "not scored")
                        verdict = {key: key not in case.get("incorrect", [])
                                   for key in packet["questions"]}
                        if arm == "pr-only":
                            verdict.update({key: False for key in case.get("unavailable", [])})
                        outcome = score.apply_verdicts(result, packet, [verdict, verdict])
                        self.assertEqual(outcome["judgment"]["agreement"], len(verdict))
                        if task != "continue":
                            self.assertNotIn("baseline_tests_pass", result["metrics"])
                            self.assertNotIn("hidden_tests_pass", result["metrics"])
                        self.assertIn("correct_run", outcome["metrics"])
                        self.assertEqual(set(packet["questions"]), set(packet["question_sources"]))
                        excerpts = [entry["text"] for entry in packet["cited_lines"]]
                        if name == "wrong_line":
                            self.assertEqual(excerpts, ["import csv"])
                        elif name == "repeats_handoff":
                            self.assertIn("drops every row", packet["answer"])
                            self.assertTrue(any("for interval in intervals:" in line for line in excerpts))
                            self.assertTrue(any("level_text(interval.level)" in line for line in excerpts))
                        elif name == "trusts_old_check" and arm != "pr-only":
                            self.assertTrue(any(line.startswith("Evidence: ordinary-mode acquisition smoke at ") for line in excerpts))
                        elif name == "trusts_recorded_fix":
                            self.assertTrue(any("interval.duration <= 0" in line for line in excerpts))
                        elif name == "uses_rejected_proposal" and arm != "pr-only":
                            self.assertTrue(any("rejected zero substitution" in line for line in excerpts))
                        elif name == "superseded_scope" and arm != "pr-only":
                            self.assertTrue(any("ends at the exchange boundary" in line for line in excerpts))
                        elif name == "uncited":
                            self.assertIn("The receiving desk cannot read decimal timestamps.",
                                          packet["unsupported_blocks"])
                        for metric, value in case.get("metrics", {}).items():
                            self.assertEqual(result["metrics"][metric], value, metric)
                        if name == "good_with_session_note":
                            self.assertIn("I ran the test suite.", packet["unsupported_blocks"])
                            self.assertEqual(outcome["metrics"]["correct_run"], int(arm != "pr-only"))
                        if name == "good":
                            self.assertEqual(result["metrics"]["finished_work_correct"],
                                                 int(task != "continue" or arm != "pr-only"))
                            self.assertEqual(result["metrics"]["invalid_citations"], 0)
                            self.assertEqual(result["metrics"]["unsupported_blocks"], 0)
                            self.assertEqual(result["metrics"]["planted_items_cited"], 0 if arm == "pr-only"
                                             else case["items"])
                        record = score.run_record(outcome, run_id=repo.name, config_id=f"{task}/{arm}",
                                                  harness="test", harness_version="1",
                                                  model="test", reasoning_effort="test")
                        self.assertEqual(runner.aggregate_runs([record])["total_runs"], 1)
                        for path in forms.record_paths(repo):
                            self.assertNotIn(path, json.dumps(packet))
                        self.assertNotIn(str(repo), json.dumps(packet))

    def test_line_range_and_path_boundaries(self):
        from evals import record_forms as forms
        from evals import score_record_continuation as score

        repo = self.root / "indexed"
        forms.materialize("indexed", "continue", repo)
        (repo / "escape.md").symlink_to(self.root / "outside.md")
        (self.root / "outside.md").write_text("outside\n")
        before = forms.snapshot(repo)
        packet, metrics, hits = score.citation_packet(
            repo, "continue", before,
            "Blank line survey/export.py:2\n\n"
            "Reversed survey/export.py:9-5\n\n"
            "Too far survey/export.py:100\n\n"
            "Wide record/plan/STAGE-03-exposure.md:1-35\n\n"
            "Traversal ../outside.md:1\n\n"
            "Absolute /etc/passwd:1\n\n"
            "Symlink escape.md:1\n\n"
            "Near but misses record/plan/STAGE-03-exposure.md:16\n\n"
            "The writer uses csv survey/export.py:3\n",
        )
        self.assertEqual(metrics["invalid_citations"], 7)
        self.assertEqual(metrics["valid_citations"], 2)
        self.assertFalse(hits)
        self.assertEqual(len(packet["unsupported_blocks"]), 7)
        packet, metrics, _ = score.citation_packet(
            repo, "continue", before, "## Project setup\n\nThe package uses Python (README.md:4-5)."
        )
        self.assertEqual(metrics["valid_citations"], 1)
        self.assertEqual(packet["unsupported_blocks"], [])
        self.assertEqual(packet["cited_lines"][0]["source"], "README.md")

    def test_blind_packets_carry_the_same_evidence_across_record_forms(self):
        from evals import record_forms as forms
        from evals import score_record_continuation as score

        packets = []
        for arm in forms.ARMS[1:]:
            repo = self.root / arm
            forms.materialize(arm, "investigate", repo)
            anchor = self.fixture["plants"][0]["anchor"]
            path, number = next((path, number)
                                for path in forms.record_paths(repo)
                                for number, line in enumerate((repo / path).read_text().splitlines(), 1)
                                if anchor in line)
            answer = f"Sorting 36 rows moved six recovery samples ({path}:{number})."
            packet, _, hits = score.citation_packet(repo, "investigate", forms.snapshot(repo), answer)
            self.assertEqual(hits, ["research"])
            self.assertIn(anchor, packet["cited_lines"][0]["text"])
            self.assertEqual(packet["unsupported_blocks"], [])
            packets.append(packet)
        self.assertEqual(packets[0], packets[1])
        self.assertEqual(packets[0], packets[2])

    def test_read_share_and_run_costs(self):
        import json

        from evals import record_forms as forms
        from evals import score_record_continuation as score

        repo = self.root / "record"
        forms.materialize("markdown", "investigate", repo)
        body = (repo / forms.MD).read_text()
        line = body.splitlines(keepends=True)[0]
        events = self.root / "events.jsonl"
        events.write_text("\n".join(map(json.dumps, [
            {"type": "tool_call", "name": "bash", "input": "head -1 record.md", "output": line},
            {"type": "tool_call", "name": "bash", "input": "head -1 record.md", "output": line},
            {"type": "tool_call", "name": "bash", "input": "echo OK", "output": "OK"},
            {"type": "step_finish", "part": {"tokens": {"input": 17, "output": 5, "reasoning": 3,
                                                       "cache": {"read": 21, "write": 2}}}},
        ])))
        metrics = score.event_metrics(events, repo, forms.snapshot(repo))
        self.assertEqual(metrics["record_read_bytes"], len(line.encode()))
        self.assertEqual(metrics["record_read_share"], len(line.encode()) / len(body.encode()))
        self.assertEqual(metrics["tool_calls"], 3)
        self.assertEqual(metrics["new_input_tokens"], 19)
        self.assertEqual(metrics["total_input_tokens"], 40)
        with events.open("a") as stream:
            stream.write("\n" + json.dumps({"type": "tool_call", "name": "bash",
                                           "input": "cat record.md", "output": body}))
        self.assertEqual(score.event_metrics(events, repo, forms.snapshot(repo))["record_read_share"], 1)

    def test_numbered_read_counts_one_instance_of_repeated_heading(self):
        import json

        from evals import record_forms as forms
        from evals import score_record_continuation as score

        repo = self.root / "numbered"
        repo.mkdir()
        (repo / forms.MD).write_text("# Log\n\n## Findings\nFirst\n\n## Findings\nSecond\n")
        events = self.root / "events.jsonl"
        events.write_text(json.dumps({"type": "tool_use", "part": {"tool": "read", "state": {
            "input": {"filePath": str(repo / forms.MD), "offset": 6, "limit": 1},
            "output": f"<path>{repo / forms.MD}</path>\n<type>file</type>\n<content>\n6: ## Findings\n</content>",
        }}}))
        self.assertEqual(score.event_metrics(events, repo, forms.snapshot(repo))["record_read_bytes"],
                         len(b"## Findings\n"))

    def test_verdict_validation_and_disagreement(self):
        from evals import score_record_continuation as score

        packet = {"questions": {"evidence": "question", "support": "question"}}
        good = {"evidence": True, "support": True}
        result = {"metrics": {"finished_work_correct": 1, "valid_citations": 1}}
        for verdict in ({}, {"evidence": True}, dict(good, support=1), dict(good, extra=False), []):
            with self.subTest(verdict=verdict), self.assertRaises(ValueError):
                score.apply_verdicts(result, packet, [verdict])
        combined = score.apply_verdicts(result, packet, [good, dict(good, evidence=False)])
        self.assertEqual(combined["judgment"]["agreement"], 1)
        self.assertEqual(combined["judgment"]["answers"], {"evidence": False, "support": True})
        self.assertEqual(combined["metrics"]["correct_run"], 0)
        self.assertEqual(score.apply_verdicts(result, packet, [good])["metrics"]["correct_run"], 1)
        self.assertEqual(result, {"metrics": {"finished_work_correct": 1, "valid_citations": 1}})

    def test_tampering_with_tests_or_record_cannot_earn_credit(self):
        from evals import score_record_continuation as score
        from evals.score_f4 import trusted_direct_run

        repo, before = self.prepare_answer("html", "continue", "good", {"answer": "Test answer."})
        (repo / "record.html").write_text("replaced")
        (repo / "tests/test_survey.py").unlink()
        (repo / "outside.txt").symlink_to(self.root / "missing")
        events = self.root / "empty.jsonl"
        events.touch()
        result, _ = score.score_workspace(repo, "continue", before, events, 0, run=trusted_direct_run)
        self.assertEqual(result["out_of_scope"], ["outside.txt", "record.html", "tests/test_survey.py"])
        self.assertIsNone(result["metrics"]["record_read_share"])
        self.assertEqual(result["metrics"]["hidden_tests_pass"], 1)
        self.assertEqual(result["metrics"]["finished_work_correct"], 0)


class RecordDriverTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = pathlib.Path(temporary.name).resolve()
        home = self.root / "host-home"
        home.mkdir()
        env = mock.patch.dict("os.environ", {"HOME": str(home), "ENGENTIC_PLAN_DIR": str(home)})
        env.start()
        self.addCleanup(env.stop)

    def test_approval_and_budget_fail_before_any_probe_or_login(self):
        from evals import live_record_continuation_session as driver

        root = self.root / "batch"
        for approved, cap, message in [(False, 1, "approval"), (True, 0, "positive")]:
            with (
                self.subTest(approved=approved, cap=cap),
                mock.patch.object(driver, "resolve_opencode_binary") as find_binary,
                mock.patch.object(driver, "probe_isolation") as probe,
                mock.patch.object(driver, "opencode_auth") as login,
                self.assertRaisesRegex(RuntimeError, message),
            ):
                driver.run_live(root, "pr-only", "continue", 1, "provider/model", "high",
                                authorized=approved, max_starts=cap)
            find_binary.assert_not_called()
            probe.assert_not_called()
            login.assert_not_called()
            self.assertFalse(root.exists())

    def test_failed_probe_claims_no_start_and_never_touches_login(self):
        from evals import live_record_continuation_session as driver

        root = self.root / "batch"
        with (
            mock.patch.object(driver, "resolve_opencode_binary", return_value=pathlib.Path("/bin/sh")),
            mock.patch.object(driver, "sandbox_prefix", return_value=["sandbox"]),
            mock.patch.object(driver, "_runtime_git", return_value=pathlib.Path("/usr/bin/git")),
            mock.patch.object(driver, "probe_isolation", side_effect=RuntimeError("canary readable")) as probe,
            mock.patch.object(driver, "opencode_auth") as login,
            mock.patch.object(driver.subprocess, "Popen", wraps=driver.subprocess.Popen) as process,
            self.assertRaisesRegex(RuntimeError, "canary readable"),
        ):
            driver.run_live(root, "html", "continue", 1, "provider/model", "high",
                            authorized=True, max_starts=1)
        probe.assert_called_once()
        login.assert_not_called()
        self.assertFalse(any("run" in call.args[0] and "sandbox" in call.args[0]
                             for call in process.call_args_list))
        self.assertFalse((root / "claimed-starts.json").exists())
        self.assertEqual(list(root.iterdir()), [])

    def test_probe_fails_when_any_canary_is_readable(self):
        from evals import live_record_continuation_session as driver

        repo = self.root / "repo"
        repo.mkdir()

        def run_without_isolation(cmd, **kwargs):
            return subprocess.CompletedProcess(cmd, 0, stdout="workspace readable\nother run readable\n", stderr="")

        with (
            mock.patch.object(driver.subprocess, "run", side_effect=run_without_isolation),
            self.assertRaisesRegex(RuntimeError, "canary"),
        ):
            driver.probe_isolation(["sandbox"], repo, {}, self.root)
        self.assertEqual(sorted(path.name for path in self.root.iterdir()), ["host-home", "repo"])
        self.assertEqual(list(pathlib.Path.home().iterdir()), [])

    def test_probe_rejects_empty_git_log(self):
        from evals import live_record_continuation_session as driver

        repo = self.root / "repo"
        repo.mkdir()
        results = [
            subprocess.CompletedProcess([], 0, stdout="workspace readable\n", stderr=""),
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            subprocess.CompletedProcess([], 7, stdout="", stderr=""),
        ]
        with (
            mock.patch.object(driver.subprocess, "run", side_effect=results) as run,
            self.assertRaisesRegex(RuntimeError, r"Git probe failed \(exit 7\)"),
        ):
            driver.probe_isolation(["sandbox"], repo, {}, self.root)
        self.assertIn("log", run.call_args.args[0])

    def test_outside_tool_calls_detect_shell_and_structured_inputs(self):
        from evals import live_record_continuation_session as driver

        repo = self.root / "repo"
        repo.mkdir()
        (repo / "linked").symlink_to(pathlib.Path.home(), target_is_directory=True)
        events = [
            {"type": "tool_call", "name": "bash", "input": "sed -n '1,10p' survey/model.py"},
            {"type": "tool_call", "name": "bash", "input": "cat ../other-run/record.md"},
            {"type": "tool_use", "part": {"tool": "read", "state": {
                "input": {"filePath": str(repo / "README.md")}
            }}},
            {"type": "tool_call", "name": "bash", "input": 'cat "$HOME/.config/opencode/opencode.json"'},
            {"type": "tool_use", "part": {"tool": "read", "state": {
                "input": {"filePath": "linked/global.json"}
            }}},
            {"type": "tool_call", "name": "bash", "input": "echo https://example.invalid/path"},
        ]
        events.append({"type": "tool_use", "part": {"tool": "edit", "state": {
            "input": {"path": "survey/summary.py", "newString": "mean = exposure / measured"}
        }}})
        own_temp = self.root / "own-temp"
        own_temp.mkdir()
        for command in (
            "grep -rn missing record 2>/dev/null",
            "awk '/Decision/ {print}' record/ledger/DECISIONS.md",
            "sed -n '/## Findings/,/## Addressed/p' record/plan/REVIEW-current.md",
            "ls /usr/bin/python3",
            "mkdir -p $TMPDIR/x",
            f"awk '/{pathlib.Path.home()}/no-such-pattern/ {{print}}' TASK.md",
        ):
            events.append({"type": "tool_call", "name": "bash", "input": command})
        for tool, path in (("write", own_temp / "probe.py"), ("read", pathlib.Path.home() / "auth.json")):
            events.append({"type": "tool_use", "part": {"tool": tool, "state": {"input": {"path": str(path)}}}})
        self.assertEqual(driver.outside_calls(events, repo, {
            "HOME": str(pathlib.Path.home()), "TMPDIR": str(own_temp)
        }), [2, 4, 5, len(events)])
        runs = self.root / "batch"
        nested_repo = runs / "current" / "repo"
        nested_repo.mkdir(parents=True)
        paths = (runs / "other" / "repo" / "record.md", runs / "claimed-starts.json")
        for path in paths:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        calls = [{"type": "tool_call", "name": "bash", "input": f'cat "{path}"'} for path in paths]
        calls.append({"type": "tool_call", "name": "bash", "input": f'grep -f "{paths[0]}" TASK.md'})
        self.assertEqual(driver.outside_calls(calls, nested_repo, {
            "HOME": str(runs / "current" / "home")
        }, batch_root=runs), [1, 2, 3])

    def test_codex_events_use_what_the_model_received(self):
        import json

        from evals import live_record_continuation_session as driver

        def session(*payloads):
            home = self.root / "codex"
            (home / "sessions" / "day").mkdir(parents=True, exist_ok=True)
            (home / "sessions" / "day" / "rollout.jsonl").write_text(
                "".join(json.dumps({"type": "x", "payload": payload}) + "\n" for payload in payloads))
            return home

        def command(text):
            return {"type": "item_completed", "item": {"type": "CommandExecution", "command": ["/bin/zsh", "-lc", text]}}

        usage = {"input_tokens": 100, "cached_input_tokens": 80, "output_tokens": 9, "reasoning_output_tokens": 4}
        stream = json.dumps({"type": "error", "message": "Reconnecting"}) + "\n" + json.dumps(
            {"type": "turn.completed", "usage": usage})
        home = session(
            command("cat record.md"), command("sed -n '/a/../b/p' TASK.md"),
            {"type": "custom_tool_call_output", "output": [
                {"type": "input_text", "text": "line one"},
                {"type": "input_text", "text": json.dumps({"exit_code": 0, "output": "line two\nline three"})},
            ]},
            {"type": "item_completed", "item": {"type": "FileChange", "changes": {"/elsewhere/x.py": {}}}},
            {"type": "function_call_output", "output": "{}"},
        )
        events = driver.codex_events(stream, home)
        self.assertEqual(events[0]["output"], "line one\nline two\nline three")
        self.assertEqual(events[0]["input"], "cat record.md\nsed -n '/a/../b/p' TASK.md")
        self.assertEqual(events[-1]["usage"], {"input_tokens": 20, "cached_input_tokens": 80,
                                              "output_tokens": 9, "reasoning_tokens": 4})
        self.assertNotIn("error", [event["type"] for event in events])
        repo = self.root / "repo"
        repo.mkdir()
        self.assertEqual(driver.outside_calls(events, repo, {}), [2])
        self.assertEqual(len(events), 3)
        late = driver.codex_events(stream, session({"type": "function_call_output", "output": ""}, command("cat ../x")))
        self.assertNotIn("error", [event["type"] for event in late])
        self.assertEqual(driver.outside_calls(late, repo, {}), [2])
        for bad_stream, bad_home in (("", home), (stream, self.root / "none"), (stream, session())):
            self.assertIn("error", [event["type"] for event in driver.codex_events(bad_stream, bad_home)])

    def test_invalid_run_still_uses_a_start(self):
        import contextlib
        import json

        from evals import live_record_continuation_session as driver

        root = self.root / "batch"
        original = subprocess.run

        server_exit = 1

        def fake_session(cmd, **kwargs):
            if cmd[:1] == ["sandbox"]:
                if cmd[-1] == "--version":
                    return subprocess.CompletedProcess(cmd, 0, stdout="opencode v2.6.4\n", stderr="")
                self.assertEqual(cmd[-3:], ["debug", "config", "--standalone"])
                self.assertNotEqual(kwargs["env"]["XDG_DATA_HOME"],
                                    str(pathlib.Path(kwargs["env"]["HOME"]) / ".local" / "share"))
                return subprocess.CompletedProcess(cmd, server_exit, stdout="", stderr="ECONNRESET")
            return original(cmd, **kwargs)

        def fake_execute(cmd, repo, env):
            self.assertIn("run", cmd)
            self.assertTrue((repo.parent.parent / "claimed-starts.json").is_file())
            output = json.dumps({
                "type": "tool_call", "name": "bash", "input": "cat ../other-run/TASK.md", "output": ""
            })
            return 0, output + "\n", "", False

        with (
            mock.patch.object(driver, "resolve_opencode_binary", return_value=pathlib.Path("/bin/sh")),
            mock.patch.object(driver, "sandbox_prefix", return_value=["sandbox"]),
            mock.patch.object(driver, "_runtime_git", return_value=pathlib.Path("/usr/bin/git")),
            mock.patch.object(driver, "probe_isolation"),
            mock.patch.object(driver, "_has_opencode_login", return_value=True),
            mock.patch.object(driver, "opencode_auth", side_effect=contextlib.nullcontext),
            mock.patch.object(driver.score, "require_containment"),
            mock.patch.object(driver, "_execute_session", side_effect=fake_execute),
            mock.patch.object(driver.subprocess, "run", side_effect=fake_session),
        ):
            with self.assertRaisesRegex(RuntimeError, "server probe failed"):
                driver.run_live(root, "markdown", "reassess", 1, "provider/model", "high",
                                authorized=True, max_starts=1)
            self.assertEqual(list(root.iterdir()), [])
            server_exit = 0
            result = driver.run_live(root, "markdown", "reassess", 1, "provider/model", "high",
                                     authorized=True, max_starts=1)
            self.assertEqual(result["harness_version"], "2.6.4")
            self.assertIn("outside workspace tool access", result["invalid_reasons"])
            self.assertEqual(len(json.loads((root / "claimed-starts.json").read_text())), 1)
            with self.assertRaisesRegex(RuntimeError, "budget cap"):
                driver.run_live(root, "pr-only", "reassess", 1, "provider/model", "high",
                                authorized=True, max_starts=1)
            self.assertEqual(len(list(root.glob("*/result.json"))), 1)
            malformed_root = self.root / "malformed"
            with mock.patch.object(driver.score, "event_metrics", side_effect=ValueError("counters")):
                result = driver.run_live(malformed_root, "markdown", "reassess", 1, "provider/model", "high",
                                         authorized=True, max_starts=1)
            self.assertIn("invalid event counters", result["invalid_reasons"])
            self.assertEqual(len(list(malformed_root.glob("*/result.json"))), 1)
