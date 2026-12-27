import json
import os
import pathlib
import re
import shutil
import sqlite3
import stat
import subprocess
import tempfile
import unittest

from cli_test_support import run_cli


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

    def run_export(self, *args):
        return run_cli("repo-map", *args, env=self.env, cwd=self.repo)

    def link_sqlite(self):
        sqlite = shutil.which("sqlite3")
        if not sqlite:
            self.skipTest("sqlite3 CLI unavailable")
        (self.tools / "sqlite3").symlink_to(sqlite)

    def test_html_themes_xss_escaping_and_private_output(self):
        self.link_sqlite()
        _make_fixture_db(self.repo)
        db = self.repo / ".codegraph/codegraph.db"
        with sqlite3.connect(db) as conn:
            conn.executemany("INSERT INTO files VALUES (?, ?, NULL)", [
                ('src/api/<!-- </script><script>alert(1)</script>.py', 'python'),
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
        identity = self.root / "Aporia"
        tokens = identity / "aporia" / "tokens.json"
        tokens.parent.mkdir(parents=True)
        values = {name: {"$value": "#123456"} for name in (
            "bone", "bone-raised", "onyx", "olive-ink", "charcoal-rule", "red",
        )}
        tokens.write_text(json.dumps({"color": {"ref": values}}))
        self.env["APORIA_ROOT"] = str(identity)
        actual = self.root / "nested/map.html"

        old_umask = os.umask(0o000)
        try:
            for theme in ("auto", "neutral", "aporia"):
                res = self.run_export("--theme", theme, "--force", ".", "--output", str(actual))
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(stat.S_IMODE(actual.stat().st_mode), 0o600)
                html = actual.read_text(encoding="utf-8")
                self.assertNotIn("https://", html)
                if theme in ("auto", "aporia"):
                    self.assertIn("--bg:#123456", html)
                else:
                    self.assertNotIn("--bg:#123456", html)
                self.assertIn("function esc(s)", html)
                self.assertNotIn("<script>alert(1)</script>", html)
                self.assertNotIn("<!-- </script>", html)
                m = re.search(r"<script>(.*)</script>", html, re.S)
                self.assertIsNotNone(m)
                js_file = self.root / f"map-{theme}.js"
                js_file.write_text(m.group(1), encoding="utf-8")
                chk = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True)
                self.assertEqual(chk.returncode, 0, chk.stderr)
        finally:
            os.umask(old_umask)

        values["bone"]["$value"] = "#654321"
        tokens.write_text(json.dumps({"color": {"ref": values}}))
        updated = self.run_export("--force", "-o", str(actual), "--theme", "aporia")
        self.assertEqual(updated.returncode, 0, updated.stderr)
        self.assertIn("--bg:#654321", actual.read_text(encoding="utf-8"))

        tokens.unlink()
        fallback = self.run_export("--force", "-o", str(actual), "--theme", "aporia")
        self.assertEqual(fallback.returncode, 0, fallback.stderr)
        html = actual.read_text(encoding="utf-8")
        self.assertIn("theme=neutral", html)
        self.assertNotIn("--bg:#654321", html)

        child = self.repo / "child"
        child.mkdir()
        alias = self.root / "alias"
        alias.symlink_to(child, target_is_directory=True)
        via_alias = self.run_export(f"{alias}/..", "-o", str(actual), "--force", "--theme", "aporia")
        self.assertEqual(via_alias.returncode, 0, via_alias.stderr)

        refused = self.run_export("-o", str(actual))
        self.assertEqual(refused.returncode, 1, refused.stderr)
        self.assertIn("--force", refused.stderr)
        link = self.root / "link.html"
        link.symlink_to(actual)
        refused = self.run_export("-o", str(link), "--force")
        self.assertEqual(refused.returncode, 1, refused.stderr)
        self.assertIn("symlink", refused.stderr)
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

    def test_output_path_resolves_relative_operand(self):
        self.link_sqlite()
        _make_fixture_db(self.repo)
        for force in ((), ("--force",)):
            with self.subTest(force=force):
                output = self.repo / f"map-{bool(force)}.html"
                operand = "./" + output.name + "//./"
                res = self.run_export("-o", operand, *force)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertTrue(output.is_file())
                self.assertIn(output.name, res.stdout)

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
            self.assertEqual(go.returncode, 0, go.stderr)
            self.assertTrue(actual.is_file())


if __name__ == "__main__":
    unittest.main()
