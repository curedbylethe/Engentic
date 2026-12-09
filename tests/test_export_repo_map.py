import importlib.util
import os
import pathlib
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace

from cli_test_support import run_cli

REPO = pathlib.Path(__file__).resolve().parent.parent


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


erm = _load("export_repo_map", "scripts/export-repo-map.py")


def _make_fixture_db(repo: pathlib.Path) -> None:
    cg = repo / ".codegraph"
    cg.mkdir(parents=True)
    conn = sqlite3.connect(cg / "codegraph.db")
    conn.executescript(
        """
        CREATE TABLE files (path TEXT PRIMARY KEY, language TEXT, node_count INTEGER);
        CREATE TABLE nodes (id TEXT PRIMARY KEY, file_path TEXT);
        CREATE TABLE edges (source TEXT, target TEXT, kind TEXT, line INTEGER);
        INSERT INTO files VALUES ('src/api/routes.py', 'python', 3);
        INSERT INTO files VALUES ('src/db/store.py', 'python', 2);
        INSERT INTO nodes VALUES ('n1', 'src/api/routes.py');
        INSERT INTO nodes VALUES ('n2', 'src/db/store.py');
        INSERT INTO edges VALUES ('n1', 'n2', 'calls', 14);
        """
    )
    conn.commit()
    conn.close()


class TestExportRepoMap(unittest.TestCase):
    def test_missing_index_raises_clean_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(FileNotFoundError):
                erm.load_codegraph_summary(pathlib.Path(td))

    def test_export_builds_offline_html_with_valid_js_and_aporia_theme(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = pathlib.Path(td) / "demo"
            repo.mkdir()
            _make_fixture_db(repo)
            (repo / ".agents").mkdir()
            (repo / ".agents" / "workflow.md").write_text("## Design\n- Design: Aporia\n")

            def fake_run(cmd, **kwargs):
                if cmd[0] == "codegraph":
                    return SimpleNamespace(returncode=1, stdout="src/api -> src/db -> src/api\n", stderr="")
                return SimpleNamespace(returncode=0, stdout="abc1234\n", stderr="")

            summary = erm.load_codegraph_summary(repo, runner=fake_run)
            self.assertEqual(len(summary["nodes"]), 2)
            self.assertEqual(len(summary["edges"]), 1)
            self.assertEqual(summary["cycles"], ["src/api -> src/db -> src/api"])
            self.assertTrue(erm._repo_opts_into_aporia(repo))

            html = erm.render_html(summary, theme="aporia")
            self.assertIn("#EDE4D3", html)
            self.assertNotIn("https://", html)
            m = re.search(r"<script>(.*)</script>", html, re.S)
            self.assertIsNotNone(m)
            js_file = pathlib.Path(td) / "map.js"
            js_file.write_text(m.group(1), encoding="utf-8")
            chk = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, chk.stderr)

    def test_html_escaping_prevents_xss_in_names_and_script_json(self) -> None:
        summary = {
            "repo": 'demo"><script>alert(1)</script>',
            "head_sha": "abc<!--def",
            "generated_at": "2026-01-01T00:00:00Z",
            "node_count": 1,
            "edge_count": 0,
            "nodes": [
                {
                    "id": 'src/<img src=x onerror=alert(1)>',
                    "files": 1,
                    "symbols": 1,
                    "languages": ["python"],
                    "sample_files": ['src/<img src=x onerror=alert(1)>/a"b.py'],
                    "fan_in": 0,
                    "fan_out": 0,
                }
            ],
            "edges": [],
            "cycles": ['<svg onload=alert(1)> --> cycle'],
        }
        html = erm.render_html(summary, theme="neutral")
        self.assertIn("function esc(s)", html)
        self.assertNotIn("<!--def", html)
        self.assertIn("<\\!--def", html)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)

    def test_default_output_is_unique_private_and_never_clobbers(self) -> None:
        old_umask = os.umask(0o000)
        p1 = p2 = None
        try:
            p1 = erm.write_html_output("<html>one</html>", "demo-repo")
            p2 = erm.write_html_output("<html>two</html>", "demo-repo")
            self.assertNotEqual(p1, p2)
            self.assertEqual(stat.S_IMODE(p1.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(p2.stat().st_mode), 0o600)
            self.assertEqual(p1.read_text(encoding="utf-8"), "<html>one</html>")
            self.assertEqual(p2.read_text(encoding="utf-8"), "<html>two</html>")
        finally:
            os.umask(old_umask)
            for p in (p1, p2):
                if p and p.exists():
                    p.unlink()

    def test_explicit_output_refuses_symlinks_and_requires_force_to_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            existing = root / "map.html"
            existing.write_text("original", encoding="utf-8")

            # Refuses overwrite without --force
            with self.assertRaises(FileExistsError):
                erm.write_html_output("updated", "demo", output=existing, force=False)
            self.assertEqual(existing.read_text(encoding="utf-8"), "original")

            # Overwrites with --force and enforces 0600
            old_umask = os.umask(0o000)
            try:
                erm.write_html_output("updated", "demo", output=existing, force=True)
                self.assertEqual(existing.read_text(encoding="utf-8"), "updated")
                self.assertEqual(stat.S_IMODE(existing.stat().st_mode), 0o600)
            finally:
                os.umask(old_umask)

            # Refuses symlink even with --force
            victim = root / "victim.txt"
            victim.write_text("keep-me", encoding="utf-8")
            link = root / "link.html"
            link.symlink_to(victim)
            with self.assertRaises(OSError):
                erm.write_html_output("hijack", "demo", output=link, force=True)
            self.assertEqual(victim.read_text(encoding="utf-8"), "keep-me")


@unittest.skipUnless(os.environ.get("AGENT_KIT_BIN"), "requires the Go candidate")
class TestGoRepoMap(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = pathlib.Path(temp.name).resolve()
        self.repo = self.root / "demo é 😀'&"
        self.repo.mkdir()
        self.tools = self.root / "bin"
        self.tools.mkdir()
        self.env = dict(os.environ, PATH=str(self.tools))
        codegraph = self.tools / "codegraph"
        codegraph.write_text("#!/bin/sh\nprintf 'api -> db -> api\\n'\nexit 1\n")
        codegraph.chmod(0o700)

    def run_export(self, *args, baseline=False):
        return run_cli(
            "repo-map", *args, baseline=baseline, env=self.env, cwd=self.repo,
            python_command=(sys.executable, str(REPO / "scripts/export-repo-map.py")),
            python_args=args,
        )

    def link_sqlite(self):
        sqlite = shutil.which("sqlite3")
        if not sqlite:
            self.skipTest("sqlite3 CLI unavailable")
        (self.tools / "sqlite3").symlink_to(sqlite)

    def test_missing_prerequisites(self):
        missing = self.run_export()
        self.assertEqual(missing.returncode, 1, missing.stderr)
        self.assertIn("codegraph init", missing.stderr)
        _make_fixture_db(self.repo)
        missing = self.run_export()
        self.assertEqual(missing.returncode, 1, missing.stderr)
        self.assertIn("Install sqlite3", missing.stderr)
        self.link_sqlite()
        (self.tools / "codegraph").unlink()
        missing = self.run_export()
        self.assertEqual(missing.returncode, 1, missing.stderr)
        self.assertIn("Install CodeGraph", missing.stderr)

    def test_html_parity_and_private_output(self):
        self.link_sqlite()
        _make_fixture_db(self.repo)
        db = self.repo / ".codegraph/codegraph.db"
        with sqlite3.connect(db) as conn:
            conn.executemany("INSERT INTO files VALUES (?, ?, NULL)", [
                ('src/api/<!-- </script>.py', 'python'),
                ('src/api/unknown', None),
                ('docs/blank', ''),
            ])
            conn.executemany("INSERT INTO edges VALUES (?, ?, ?, ?)", [
                ('n1', 'n2', 'uses', None), ('n1', 'n2', 'calls', 14),
                ('n2', 'n2', 'calls', 20), ('missing', 'n1', 'calls', 6),
            ])
        index_bytes = db.read_bytes()
        overlay = self.repo / ".agents"
        overlay.mkdir()
        (overlay / "workflow.md").write_text("## Design\n- Design: Aporia\n")
        expected = self.root / "python.html"
        actual = self.root / "nested/map.html"
        for theme in ("auto", "neutral", "aporia"):
            options = ("--theme", theme, "--force", ".")
            python = self.run_export("-o", str(expected), *options, baseline=True)
            go = self.run_export(*options, "--output", str(actual))
            self.assertEqual(python.returncode, 0, python.stderr)
            self.assertEqual(go.returncode, 0, go.stderr)
            self.assertEqual(actual.read_bytes(), expected.read_bytes())
            self.assertEqual(stat.S_IMODE(actual.stat().st_mode), 0o600)

        child = self.repo / "child"
        child.mkdir()
        alias = self.root / "alias"
        alias.symlink_to(child, target_is_directory=True)
        via_alias = self.run_export(f"{alias}/..", "-o", str(actual), "--force", "--theme", "aporia")
        self.assertEqual(via_alias.returncode, 0, via_alias.stderr)
        self.assertEqual(actual.read_bytes(), expected.read_bytes())

        refused = self.run_export("-o", str(actual))
        self.assertEqual(refused.returncode, 1, refused.stderr)
        self.assertIn("--force", refused.stderr)
        link = self.root / "link.html"
        link.symlink_to(actual)
        refused = self.run_export("-o", str(link), "--force")
        self.assertEqual(refused.returncode, 1, refused.stderr)
        self.assertIn("symlink", refused.stderr)
        self.assertEqual(actual.read_bytes(), expected.read_bytes())
        self.assertEqual(db.read_bytes(), index_bytes)

        paths = set()
        for _ in range(2):
            result = self.run_export()
            self.assertEqual(result.returncode, 0, result.stderr)
            path = pathlib.Path(result.stdout.split(" -> ", 1)[1].split(" (", 1)[0])
            self.addCleanup(path.unlink, missing_ok=True)
            paths.add(path)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(len(paths), 2)

    def test_output_path_matches_pathlib(self):
        self.link_sqlite()
        _make_fixture_db(self.repo)
        for force in ((), ("--force",)):
            with self.subTest(force=force):
                output = self.root / f"map-{bool(force)}.html"
                operand = "./" + output.name + "//./"
                python = self.run_export("-o", operand, *force, baseline=True)
                expected = self.repo / output.name
                self.assertEqual(python.returncode, 0, python.stderr)
                expected.rename(output)
                go = self.run_export("-o", operand, *force)
                self.assertEqual(go.returncode, 0, go.stderr)
                self.assertEqual(go.stdout, python.stdout)
                self.assertEqual(expected.read_bytes(), output.read_bytes())

    def test_wal_index_or_actionable_sqlite_error(self):
        self.link_sqlite()
        _make_fixture_db(self.repo)
        db = self.repo / ".codegraph/codegraph.db"
        conn = sqlite3.connect(db)
        self.assertEqual(conn.execute("PRAGMA journal_mode=WAL").fetchone(), ("wal",))
        conn.execute("UPDATE files SET node_count = node_count + 1")
        conn.commit()
        conn.close()
        self.assertFalse(db.with_name("codegraph.db-wal").exists())

        actual = self.root / "wal-go.html"
        index_bytes = db.read_bytes()
        probe_db = self.root / "wal-probe.db"
        probe_db.write_bytes(index_bytes)
        probe = subprocess.run(
            [str(self.tools / "sqlite3"), "-batch", "-bail", "-init", os.devnull,
             "-readonly", "-json", str(probe_db), "SELECT path FROM files"],
            capture_output=True, text=True,
        )
        go = self.run_export("-o", str(actual))
        self.assertEqual(db.read_bytes(), index_bytes)
        if probe.returncode:
            self.assertIn("unable to open database file", probe.stderr)
            self.assertEqual(go.returncode, 1, go.stderr)
            self.assertIn("unable to open database file", go.stderr)
            self.assertIn("read-only WAL support on PATH", go.stderr)
            self.assertFalse(actual.exists())
        else:
            expected = self.root / "wal-python.html"
            python = self.run_export("-o", str(expected), baseline=True)
            self.assertEqual(go.returncode, 0, go.stderr)
            self.assertEqual(python.returncode, 0, python.stderr)
            self.assertEqual(actual.read_bytes(), expected.read_bytes())


if __name__ == "__main__":
    unittest.main()
