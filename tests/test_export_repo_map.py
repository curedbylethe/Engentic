import importlib.util
import pathlib
import re
import sqlite3
import subprocess
import tempfile
import unittest
from types import SimpleNamespace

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


if __name__ == "__main__":
    unittest.main()
