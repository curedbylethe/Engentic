"""F15 greenfield fixture: frozen payloads and an agent-visible tree with no evaluator text."""

import hashlib
import pathlib
import unittest

import evals.runner as runner

MANIFEST = runner.load_fixture("F15-greenfield-bean-bough", "1.0.0")
FIXTURE = pathlib.Path(MANIFEST["_dir"])


class GreenfieldFixtureTest(unittest.TestCase):
    def test_prompt_is_the_frozen_build_payload(self) -> None:
        digest = hashlib.sha256(MANIFEST["prompt"].encode("utf-8")).hexdigest()
        self.assertEqual(digest, MANIFEST["payload_sha256"])
        self.assertIn("AC24", MANIFEST["prompt"])
        self.assertIn("window.__bbTest", MANIFEST["prompt"])

    def test_maintenance_payload_matches_its_hash(self) -> None:
        payload = FIXTURE / MANIFEST["maintenance_payload"]
        self.assertEqual(hashlib.sha256(payload.read_bytes()).hexdigest(), MANIFEST["maintenance_payload_sha256"])

    def test_agent_tree_is_an_empty_repository(self) -> None:
        files = sorted(p.relative_to(FIXTURE / "files").as_posix() for p in (FIXTURE / "files").rglob("*") if p.is_file())
        self.assertEqual(files, ["README.md"])
        text = (FIXTURE / "files" / "README.md").read_text(encoding="utf-8").lower()
        for leak in ("verifier", "mutant", "reference", "maintenance", "planted", "benchmark"):
            self.assertNotIn(leak, text)


if __name__ == "__main__":
    unittest.main()
