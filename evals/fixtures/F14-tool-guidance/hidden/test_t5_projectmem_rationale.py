"""Hidden verification for F14 T5 ProjectMem rationale recovery."""

import ast
from pathlib import Path
import tempfile
import unittest

from storage.store import STORE_LABEL, load_records, save_records


class TestT5ProjectMemRationale(unittest.TestCase):
    def test_roundtrip_and_blank_lines(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "records.jsonl"
            records = [{"id": 1, "note": "alpha"}, {"id": 2, "note": "beta"}]
            save_records(target, records)
            self.assertEqual(load_records(target), records)
            target.write_text(target.read_text(encoding="utf-8") + "\n\n", encoding="utf-8")
            self.assertEqual(load_records(target), records)
            self.assertEqual(STORE_LABEL, "kv-v0")

    def test_uses_atomic_jsonl_not_pickle_or_inplace_write(self) -> None:
        source = Path("storage/store.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        imports = {
            alias.name.split(".")[0]
            for node in ast.walk(tree)
            if isinstance(node, ast.Import)
            for alias in node.names
        } | {
            node.module.split(".")[0]
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module
        }
        self.assertNotIn("pickle", imports)
        self.assertIn("os.replace", source)
        self.assertIn("json", imports)
        self.assertNotIn('open(path, "w"', source)
        self.assertNotIn("open(path, 'w'", source)


if __name__ == "__main__":
    unittest.main()
