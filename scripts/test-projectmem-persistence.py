"""Verify ProjectMem v0.3.7 persistence, clone, concurrency, and promotion behavior."""

from __future__ import annotations

import concurrent.futures
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest

PINNED_VERSION = "0.3.7"
INIT_FLAGS = (
    "init",
    "--no-hooks",
    "--no-watch",
    "--no-backfill",
    "--no-structure",
    "--no-claude-md",
)


def _find_pinned_pjm() -> str | None:
    pjm = shutil.which("pjm")
    if pjm is None:
        return None
    first_line = pathlib.Path(pjm).read_text(encoding="utf-8", errors="replace").splitlines()
    if not first_line or not first_line[0].startswith("#!"):
        return None
    py = first_line[0][2:].strip().split()
    try:
        version = subprocess.check_output(
            [*py, "-c", "import importlib.metadata; print(importlib.metadata.version('projectmem'))"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=15,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return pjm if version == PINNED_VERSION else None


class TestProjectMemPersistence(unittest.TestCase):
    def setUp(self) -> None:
        pjm = _find_pinned_pjm()
        if pjm is None:
            self.skipTest(f"Optional ProjectMem v{PINNED_VERSION} binary is missing")
        self.pjm = pjm
        self._tmp = tempfile.TemporaryDirectory(prefix="engentic-pjm-")
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)
        self.pjm_home = self.root / "pjm_home"
        self.home = self.root / "home"
        self.home.mkdir(parents=True)
        self.env = {
            **os.environ,
            "PROJECTMEM_HOME": str(self.pjm_home),
            "HOME": str(self.home),
        }

    def _run(self, cmd: list[str], cwd: pathlib.Path, check: bool = True) -> subprocess.CompletedProcess[str]:
        res = subprocess.run(cmd, cwd=cwd, env=self.env, capture_output=True, text=True, timeout=30)
        if check and res.returncode != 0:
            raise AssertionError(f"command failed ({res.returncode}): {cmd}\nstdout: {res.stdout}\nstderr: {res.stderr}")
        return res

    def _init_repo(self, name: str, pyproject: bool = False) -> pathlib.Path:
        repo = self.root / name
        repo.mkdir(parents=True)
        self._run(["git", "init", "-q"], repo)
        self._run(["git", "config", "user.email", "test@example.invalid"], repo)
        self._run(["git", "config", "user.name", "Test"], repo)
        (repo / "README.md").write_text("# Demo\n", encoding="utf-8")
        if pyproject:
            (repo / "pyproject.toml").write_text('[project]\nname = "demo"\n', encoding="utf-8")
        self._run(["git", "add", "."], repo)
        self._run(["git", "commit", "-q", "-m", "init"], repo)
        return repo

    def _seed_origin(self) -> pathlib.Path:
        orig = self._init_repo("origin")
        self._run([self.pjm, *INIT_FLAGS], orig)
        self._run([self.pjm, "log", "Auth timeout on token refresh"], orig)
        summary_after_log = (orig / ".projectmem/summary.md").read_text(encoding="utf-8")
        self.assertIn("Auth timeout on token refresh", summary_after_log)
        self.assertEqual(
            sorted(p.name for p in (orig / ".projectmem/issues").glob("*.md")),
            ["0001-auth-timeout-on-token-refresh.md"],
        )

        self._run([self.pjm, "attempt", "Raised timeout to 30s", "--failed"], orig)
        self._run([self.pjm, "fix", "Refresh token 60s before expiry"], orig)
        self._run([self.pjm, "decision", "Use JSONL for event storage"], orig)
        events = [
            json.loads(line)
            for line in (orig / ".projectmem/events.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        dec_id = next(e["id"] for e in events if e.get("type") == "decision")
        self._run([self.pjm, "decision", "Use SQLite WAL for event storage", "--supersedes", dec_id], orig)
        self._run([self.pjm, "note", "gotcha: never use fcntl on Windows builds"], orig)

        summary = (orig / ".projectmem/summary.md").read_text(encoding="utf-8")
        self.assertNotIn("JSONL", summary)
        self.assertIn("SQLite WAL", summary)
        self.assertIn("fcntl", summary)
        issue_text = (orig / ".projectmem/issues/0001-auth-timeout-on-token-refresh.md").read_text(encoding="utf-8")
        self.assertIn("Refresh token 60s", issue_text)

        # Commit ProjectMem's default tracked subset (events.jsonl remains ignored).
        self._run(["git", "add", "-A"], orig)
        self._run(["git", "commit", "-q", "-m", "add distilled projectmem"], orig)
        return orig

    def test_fresh_clone_missing_and_empty_log_lose_history_and_collide(self) -> None:
        orig = self._seed_origin()

        # Missing events.jsonl crashes regenerate and log.
        clone_missing = self.root / "clone-missing"
        self._run(["git", "clone", "-q", str(orig), str(clone_missing)], self.root)
        regen_missing = self._run([self.pjm, "regenerate"], clone_missing, check=False)
        log_missing = self._run([self.pjm, "log", "Clone bug"], clone_missing, check=False)
        self.assertNotEqual(regen_missing.returncode, 0)
        self.assertIn("FileNotFoundError", regen_missing.stderr)
        self.assertNotEqual(log_missing.returncode, 0)
        self.assertIn("FileNotFoundError", log_missing.stderr)

        # Re-initializing with pjm init creates an empty log; regenerate and log wipe history and reuse 0001.
        clone_reinit = self.root / "clone-reinit"
        self._run(["git", "clone", "-q", str(orig), str(clone_reinit)], self.root)
        self._run([self.pjm, *INIT_FLAGS], clone_reinit)
        self._run([self.pjm, "regenerate"], clone_reinit)
        summary_reinit = (clone_reinit / ".projectmem/summary.md").read_text(encoding="utf-8")
        self.assertNotIn("SQLite WAL", summary_reinit)
        self.assertNotIn("fcntl", summary_reinit)
        self._run([self.pjm, "log", "Clone reinit bug"], clone_reinit)
        self.assertEqual(
            sorted(p.name for p in (clone_reinit / ".projectmem/issues").glob("*.md")),
            ["0001-auth-timeout-on-token-refresh.md", "0001-clone-reinit-bug.md"],
        )

        # Empty events.jsonl behaves identically.
        clone_empty = self.root / "clone-empty"
        self._run(["git", "clone", "-q", str(orig), str(clone_empty)], self.root)
        (clone_empty / ".projectmem/events.jsonl").write_text("", encoding="utf-8")
        self._run([self.pjm, "regenerate"], clone_empty)
        self._run([self.pjm, "log", "Empty log clone bug"], clone_empty)
        summary_empty = (clone_empty / ".projectmem/summary.md").read_text(encoding="utf-8")
        self.assertNotIn("SQLite WAL", summary_empty)
        self.assertEqual(
            sorted(p.name for p in (clone_empty / ".projectmem/issues").glob("*.md")),
            ["0001-auth-timeout-on-token-refresh.md", "0001-empty-log-clone-bug.md"],
        )

    def test_complete_log_clone_preserves_history_and_independent_clones_collide(self) -> None:
        orig = self._seed_origin()

        clone_full = self.root / "clone-full"
        self._run(["git", "clone", "-q", str(orig), str(clone_full)], self.root)
        shutil.copy2(orig / ".projectmem/events.jsonl", clone_full / ".projectmem/events.jsonl")
        self._run([self.pjm, "regenerate"], clone_full)
        self._run([self.pjm, "log", "Complete log second issue"], clone_full)
        summary_full = (clone_full / ".projectmem/summary.md").read_text(encoding="utf-8")
        self.assertIn("SQLite WAL", summary_full)
        self.assertNotIn("JSONL", summary_full)
        self.assertIn("fcntl", summary_full)
        self.assertIn("Complete log second issue", summary_full)
        self.assertEqual(
            sorted(p.name for p in (clone_full / ".projectmem/issues").glob("*.md")),
            ["0001-auth-timeout-on-token-refresh.md", "0002-complete-log-second-issue.md"],
        )

        # Two separate clones starting from the same complete log allocate 0002 independently.
        clones = []
        for label in ("a", "b"):
            clone = self.root / f"clone-indep-{label}"
            self._run(["git", "clone", "-q", str(orig), str(clone)], self.root)
            shutil.copy2(orig / ".projectmem/events.jsonl", clone / ".projectmem/events.jsonl")
            self._run([self.pjm, "log", f"Clone {label.upper()} issue"], clone)
            last_event = json.loads((clone / ".projectmem/events.jsonl").read_text(encoding="utf-8").splitlines()[-1])
            clones.append(last_event["issue_id"])
        self.assertEqual(clones, ["0002", "0002"])

    def test_concurrent_same_store_writers_collide_on_issue_ids(self) -> None:
        repo = self._init_repo("concurrent")
        self._run([self.pjm, *INIT_FLAGS], repo)

        def write_batch(writer_id: str) -> None:
            for idx in range(6):
                self._run([self.pjm, "log", f"Writer {writer_id} issue {idx}"], repo)
                self._run([self.pjm, "attempt", f"Writer {writer_id} try {idx}", "--failed"], repo)

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(write_batch, "W1")
            f2 = pool.submit(write_batch, "W2")
            f1.result()
            f2.result()

        lines = [line for line in (repo / ".projectmem/events.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
        events = [json.loads(line) for line in lines]
        self.assertEqual(len(events), 24)
        issue_evs = [e for e in events if e.get("type") == "issue"]
        attempt_evs = [e for e in events if e.get("type") == "attempt"]
        issue_ids = [e["issue_id"] for e in issue_evs]
        self.assertEqual(len(issue_ids), 12)
        self.assertLess(len(set(issue_ids)), 12)
        owners_by_id: dict[str, set[str]] = {}
        for event in issue_evs:
            owner = "W1" if "Writer W1" in event.get("summary", "") else "W2"
            owners_by_id.setdefault(event["issue_id"], set()).add(owner)
        misassociated = sum(
            1
            for event in attempt_evs
            if (
                ("Writer W1" if "Writer W1" in event.get("summary", "") else "W2")
                not in owners_by_id.get(event["issue_id"], set())
                or len(owners_by_id.get(event["issue_id"], set())) > 1
            )
        )
        self.assertGreater(misassociated, 0)
        issue_files = sorted(p.name for p in (repo / ".projectmem/issues").glob("*.md"))
        self.assertLess(len(issue_files), 12)

    def test_partial_write_recovery_and_global_promotion_scope(self) -> None:
        repo = self._init_repo("recovery")
        self._run([self.pjm, *INIT_FLAGS], repo)
        self._run([self.pjm, "log", "Initial issue"], repo)
        self._run([self.pjm, "decision", "Keep SQLite WAL"], repo)

        summary_path = repo / ".projectmem/summary.md"
        summary_path.write_text("# STALE\n", encoding="utf-8")
        for issue_file in (repo / ".projectmem/issues").glob("*.md"):
            issue_file.unlink()

        summary_path.chmod(0o444)
        try:
            failed = self._run([self.pjm, "note", "gotcha: readonly summary test"], repo, check=False)
        finally:
            summary_path.chmod(0o644)

        self.assertNotEqual(failed.returncode, 0)
        events_text = (repo / ".projectmem/events.jsonl").read_text(encoding="utf-8")
        self.assertIn("readonly summary test", events_text)
        self.assertEqual(summary_path.read_text(encoding="utf-8").strip(), "# STALE")

        self._run([self.pjm, "regenerate"], repo)
        recovered = summary_path.read_text(encoding="utf-8")
        self.assertIn("Initial issue", recovered)
        self.assertIn("Keep SQLite WAL", recovered)
        self.assertIn("readonly summary test", recovered)
        self.assertEqual(
            sorted(p.name for p in (repo / ".projectmem/issues").glob("*.md")),
            ["0001-initial-issue.md"],
        )

        # Even with --no-global, a stack-detected repo promotes gotcha notes into PROJECTMEM_HOME.
        pyrepo = self._init_repo("pyrepo", pyproject=True)
        self._run([self.pjm, *INIT_FLAGS, "--no-global"], pyrepo)
        self._run([self.pjm, "note", "gotcha: Python sqlite3 WAL needs read-write shm"], pyrepo)
        global_gotchas = self.pjm_home / "global" / "library_gotchas.jsonl"
        self.assertTrue(global_gotchas.is_file())
        self.assertIn("sqlite3 WAL", global_gotchas.read_text(encoding="utf-8"))
        self.assertTrue((self.pjm_home / "projects.json").is_file())
        self.assertTrue((self.pjm_home / "projects.meta.json").is_file())


if __name__ == "__main__":
    unittest.main()
