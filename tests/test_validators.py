import importlib.util
import pathlib
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


vw = _load("validate_workflow", "scripts/validate-workflow.py")


class TestValidateWorkflow(unittest.TestCase):
    def test_lint_upstream_flags_local_paths_and_allows_public_tokens(self) -> None:
        clean = "Verified SHA-256 and UTF-8 handling in PR #12.\n"
        self.assertEqual(vw.lint_upstream_text(clean), [])
        dirty = "See ~/local and /Users/alice/foo plus REVIEW-abc123.md and CUR-42.\n"
        errs = vw.lint_upstream_text(dirty)
        self.assertGreaterEqual(len(errs), 4)

    def test_check_skills_passes_repo_skills(self) -> None:
        self.assertEqual(vw.check_skills_dir(REPO / "skills"), [])

    def test_check_plan_detects_cycles_and_exclusive_conflicts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td)
            (p / "README.md").write_text("Repo: git@github.com:o/r.git\nIssue: #1\n")
            (p / "GAPS.md").write_text("# Gaps\n")
            (p / "OPEN-QUESTIONS.md").write_text("# Open Questions\n")
            body_tpl = (
                "# Stage {n}\nrequires: stage {dep}\n"
                "## Scope\n`shared.py` exclusive\n"
                "## Acceptance criteria covered\n- a\n"
                "## Dependencies\n- d\n"
                "## Gaps resolved here\n- g\n"
                "## Context\n- c\n"
                "## Verification\n- v\n"
                "## What the agent must not do\n- x\n"
                "## Definition of done\n- d\n"
                "## Open questions carried\n- o\n"
            )
            (p / "STAGE-01-a.md").write_text(body_tpl.format(n="01", dep="02"))
            (p / "STAGE-02-b.md").write_text(body_tpl.format(n="02", dep="01"))
            errs = vw.check_plan_dir(p)
            self.assertTrue(any("Cyclic stage dependency" in e for e in errs))

            # Remove cycle -> now exclusive conflict on shared.py should surface
            (p / "STAGE-01-a.md").write_text(body_tpl.format(n="01", dep="none"))
            (p / "STAGE-02-b.md").write_text(body_tpl.format(n="02", dep="none"))
            errs2 = vw.check_plan_dir(p)
            self.assertTrue(any("exclusive file ownership conflict" in e for e in errs2))

    def test_check_plan_handles_plural_deps_transitive_order_and_shared_conflicts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td)
            (p / "README.md").write_text("Repo: git@github.com:o/r.git\nIssue: #1\n")
            (p / "GAPS.md").write_text("# Gaps\n")
            (p / "OPEN-QUESTIONS.md").write_text("# Open Questions\n")
            tpl = (
                "# Stage {n}\nrequires: {dep}\n"
                "## Scope\n`{fname}` {mode}\n"
                "## Acceptance criteria covered\n- a\n"
                "## Dependencies\n- d\n"
                "## Gaps resolved here\n- g\n"
                "## Context\n- c\n"
                "## Verification\n- v\n"
                "## What the agent must not do\n- x\n"
                "## Definition of done\n- d\n"
                "## Open questions carried\n- o\n"
            )
            # Transitive chain STAGE-01 <- STAGE-02 <- STAGE-03 (plural/hyphenated refs): NO conflict
            (p / "STAGE-01-a.md").write_text(tpl.format(n="01", dep="none", fname="core.py", mode="exclusive"))
            (p / "STAGE-02-b.md").write_text(tpl.format(n="02", dep="STAGE-01", fname="mid.py", mode="shared"))
            (p / "STAGE-03-c.md").write_text(tpl.format(n="03", dep="stages 1, 2", fname="core.py", mode="exclusive"))
            self.assertEqual(vw.check_plan_dir(p), [])

            # Parallel shared file edit without dependency MUST conflict
            (p / "STAGE-04-d.md").write_text(tpl.format(n="04", dep="none", fname="mid.py", mode="shared"))
            errs = vw.check_plan_dir(p)
            self.assertTrue(any("shared file ownership conflict" in e and "mid.py" in e for e in errs))

    def test_typed_artifact_validators(self) -> None:
        self.assertEqual(
            vw.validate_typed_artifact(
                "handoff",
                {
                    "repo": "o/r",
                    "branch": "feat/x",
                    "head_sha": "abcdef1",
                    "active_stage": "STAGE-01",
                    "verification_status": "pass",
                    "next_exact_step": "run review",
                },
            ),
            [],
        )
        self.assertTrue(vw.validate_typed_artifact("handoff", {"head_sha": "NOT_HEX"}))
        self.assertEqual(
            vw.validate_typed_artifact(
                "aporia-proposal",
                {
                    "classification": "aporia-candidate",
                    "scope_tag": "UI",
                    "rule_text": "Keep focus ring 2px",
                    "rationale": "Accessibility",
                    "evidence": ["session-1"],
                    "approved": False,
                },
            ),
            [],
        )
        self.assertTrue(
            vw.validate_typed_artifact(
                "aporia-proposal",
                {
                    "classification": "aporia-candidate",
                    "scope_tag": "UI",
                    "rule_text": "x",
                    "rationale": "y",
                    "evidence": ["e"],
                    "approved": True,
                },
            )
        )


if __name__ == "__main__":
    unittest.main()
