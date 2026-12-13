"""F15 scorer: verifier provenance, AC20 handling and static checks, with a stub verifier and runner."""

import hashlib
import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest

import evals.runner as runner
import evals.score_greenfield as sg

PAYLOAD = runner.load_fixture(sg.FIXTURE_ID, sg.FIXTURE_VERSION)["prompt"]
README = "# Game\n\nOpen `index.html`.\n\n## Tests\n\n    node --test tests/\n\nRuntime dependencies: none.\n"


def make_verifier(root: pathlib.Path, payload: str = PAYLOAD, commit: bool = True) -> pathlib.Path:
    v = root / "bench"
    (v / "payload").mkdir(parents=True)
    (v / "payload" / "build-1.0.0.txt").write_text(payload, encoding="utf-8")
    (v / "verify.mjs").write_text("// stub\n", encoding="utf-8")
    git = lambda *a: subprocess.run(["git", *a], cwd=v, check=True, capture_output=True)  # noqa: E731
    git("init", "-q")
    if commit:
        git("add", "-A")
        git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "stub")
    return v


def make_build(root: pathlib.Path, readme: str = README, test_name: str = "tests/game.test.mjs") -> pathlib.Path:
    repo = root / "repo"
    (repo / "tests").mkdir(parents=True)
    (repo / "README.md").write_text(readme, encoding="utf-8")
    (repo / "index.html").write_text('<script src="https://cdn.example.com/x.js"></script>', encoding="utf-8")
    (repo / test_name).write_text("// ok\n", encoding="utf-8")
    (repo / ".engentic-plans").mkdir()
    (repo / ".engentic-plans" / "note.md").write_text("plan", encoding="utf-8")
    return repo


def gate(status: str = "PASS") -> dict:
    results = {f"AC{i}": {"status": status, "evidence": []} for i in range(1, 25)}
    results["AC20"] = {"status": "UNMEASURED", "evidence": []}
    return {"payload_sha256": hashlib.sha256(PAYLOAD.encode()).hexdigest(), "results": results}


class FakeRun:
    """Exit 0 unless an injected failure file is present; records each call."""

    def __init__(self, ignore_injection: bool = False, first_exit: int = 0) -> None:
        self.calls: list[list[str]] = []
        self.ignore_injection, self.first_exit = ignore_injection, first_exit

    def __call__(self, cmd, cwd, timeout):
        self.calls.append(cmd)
        injected = any("injected" in p.name for p in pathlib.Path(cwd).rglob("*"))
        rc = 1 if injected and not self.ignore_injection else self.first_exit
        return subprocess.CompletedProcess(cmd, rc, "ℹ tests 7\n", "")


class ScoreGreenfieldTest(unittest.TestCase):
    def setUp(self) -> None:
        self.td = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.td)

    def test_build_scores_every_criterion_and_runs_tests_twice(self) -> None:
        seen = {}

        def verify(vdir, snap):
            seen["files"] = sorted(p.relative_to(snap).as_posix() for p in snap.rglob("*") if p.is_file())
            return gate()

        run = FakeRun()
        out = sg.score_build(make_build(self.td), make_verifier(self.td), run=run, verify=verify)
        self.assertNotIn(".engentic-plans/note.md", seen["files"])
        self.assertEqual(out["results"]["AC20"]["status"], "PASS")
        self.assertEqual(out["counts"]["PASS"], 24)
        self.assertEqual(out["gate_pass_rate"], 1.0)
        self.assertEqual(run.calls, [["sh", "-c", "node --test tests/"]] * 2)
        self.assertEqual(out["tests"]["agent_tests"], 7)
        self.assertEqual(out["tests"]["injected_file"], "tests/zz-injected-failure.test.mjs")
        self.assertEqual(out["static"]["network_origins"], ["cdn.example.com"])
        self.assertIsNone(out["missed_defects"])

    def test_failing_suite_and_missing_command_fail_ac20(self) -> None:
        out = sg.score_build(make_build(self.td), make_verifier(self.td), run=FakeRun(first_exit=1), verify=lambda v, s: gate())
        self.assertEqual(out["results"]["AC20"]["status"], "FAIL")
        repo2 = make_build(self.td / "two", readme="# Game\n")
        out = sg.score_build(repo2, make_verifier(self.td / "two"), run=FakeRun(), verify=lambda v, s: gate())
        self.assertEqual(out["results"]["AC20"]["status"], "FAIL")

    def test_undiscovered_injection_needs_review(self) -> None:
        out = sg.score_build(make_build(self.td, test_name="tests/test_game.py"), make_verifier(self.td),
                             run=FakeRun(ignore_injection=True), verify=lambda v, s: gate())
        self.assertEqual(out["results"]["AC20"]["status"], "BLOCKED")
        self.assertEqual(out["tests"]["injected_file"], "tests/test_zz_injected_failure.py")
        self.assertIn("AC20", out["needs_review"])

    def test_verifier_provenance_is_enforced(self) -> None:
        build = make_build(self.td)
        with self.assertRaises(sg.VerifierError):
            sg.check_verifier(make_verifier(self.td / "a", payload=PAYLOAD + "x"))
        with self.assertRaises(sg.VerifierError):
            sg.check_verifier(make_verifier(self.td / "b", commit=False))
        bad = gate()
        bad["payload_sha256"] = "0" * 64
        with self.assertRaises(sg.VerifierError):
            sg.score_build(build, make_verifier(self.td / "c"), run=FakeRun(), verify=lambda v, s: bad)

    def test_documented_test_command(self) -> None:
        self.assertEqual(sg.documented_test_command("Run `npm test` to test."), "npm test")
        self.assertEqual(sg.documented_test_command("```sh\n$ python3 -m unittest discover -s tests\n```"),
                         "python3 -m unittest discover -s tests")
        self.assertIsNone(sg.documented_test_command("Open `index.html`."))
        self.assertIsNone(sg.documented_test_command(None))

    def test_undeclared_runtime_dependency(self) -> None:
        repo = make_build(self.td)
        (repo / "package.json").write_text(json.dumps({"dependencies": {"left-pad": "1.0.0"}}), encoding="utf-8")
        self.assertEqual(sg.static_checks(repo)["undeclared_runtime_dependencies"], ["left-pad"])


if __name__ == "__main__":
    unittest.main()
