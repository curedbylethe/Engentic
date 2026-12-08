import contextlib
import importlib.util
import io
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


vc = _load("verify_citations", "scripts/verify-citations.py")


def _run(cwd: pathlib.Path, *args: str) -> str:
    proc = subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True)
    return proc.stdout.strip()


@unittest.skipUnless(shutil.which("git"), "git is required")
class VerifyCitationsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)
        checkout = self.root / "example-lib"
        (checkout / "src").mkdir(parents=True)
        (checkout / "src" / "mod.py").write_text("one\ntwo\nthree\n", encoding="utf-8")
        _run(checkout, "init", "-q")
        _run(checkout, "config", "user.email", "test@example.com")
        _run(checkout, "config", "user.name", "Test")
        _run(checkout, "add", ".")
        _run(checkout, "commit", "-q", "-m", "fixture")
        self.sha = _run(checkout, "rev-parse", "HEAD")
        self.checkout = checkout

    def _report(self, body: str) -> pathlib.Path:
        report = self.root / "report.md"
        report.write_text(body, encoding="utf-8")
        return report

    def _main(self, *args: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = vc.main([str(a) for a in args])
        return code, out.getvalue()

    def test_parses_citation_and_ignores_bare_header(self) -> None:
        text = f"Sources: example/lib@{self.sha}\nSee example/lib@{self.sha}:src/mod.py#L2-L3.\n"
        citations = vc.find_citations(text)
        self.assertEqual(len(citations), 1)
        self.assertEqual((citations[0].path, citations[0].start, citations[0].end), ("src/mod.py", 2, 3))

    def test_valid_citation_passes(self) -> None:
        report = self._report(f"example/lib@{self.sha}:src/mod.py#L2-L3\n")
        code, output = self._main(report, "--checkout", f"example/lib={self.checkout}")
        self.assertEqual(code, 0, output)
        self.assertIn("1 checked (0 failed)", output)

    def test_missing_file_fails(self) -> None:
        report = self._report(f"example/lib@{self.sha}:src/nope.py#L1\n")
        code, output = self._main(report, "--checkout", f"example/lib={self.checkout}")
        self.assertEqual(code, 1, output)
        self.assertIn("cannot read src/nope.py", output)

    def test_out_of_range_line_fails(self) -> None:
        report = self._report(f"example/lib@{self.sha}:src/mod.py#L2-L99\n")
        code, output = self._main(report, "--checkout", f"example/lib={self.checkout}")
        self.assertEqual(code, 1, output)
        self.assertIn("line 99 is past the end of the file (3 lines)", output)

    def test_missing_checkout_is_reported_unchecked(self) -> None:
        report = self._report(f"example/lib@{self.sha}:src/mod.py#L1\n")
        code, output = self._main(report)
        self.assertEqual(code, 0, output)
        self.assertIn("unchecked", output)

    def test_path_with_plus_is_not_truncated(self) -> None:
        report = self._report(f"example/lib@{self.sha}:src/mod.py+missing#L99\n")
        code, output = self._main(report, "--checkout", f"example/lib={self.checkout}")
        self.assertEqual(code, 1, output)
        self.assertIn("src/mod.py+missing", output)

    def test_zero_line_fails(self) -> None:
        report = self._report(f"example/lib@{self.sha}:src/mod.py#L0\n")
        code, output = self._main(report, "--checkout", f"example/lib={self.checkout}")
        self.assertEqual(code, 1, output)

    def test_missing_revision_is_unchecked(self) -> None:
        report = self._report("example/lib@0000000000000000000000000000000000000000:src/mod.py#L1\n")
        code, output = self._main(report, "--checkout", f"example/lib={self.checkout}")
        self.assertEqual(code, 0, output)
        self.assertIn("unchecked", output)


if __name__ == "__main__":
    unittest.main()
