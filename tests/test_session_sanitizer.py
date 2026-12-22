import json
import os
import pathlib
import stat
import subprocess
import tempfile
import unittest

from cli_test_support import run_cli


def _init_staging_repo(root: pathlib.Path) -> pathlib.Path:
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    (root / ".gitignore").write_text("/evals/staging/\n", encoding="utf-8")
    staging = root / "evals" / "staging"
    return staging


def _extract(
    inputs: list[pathlib.Path],
    output: pathlib.Path,
    *,
    cwd: pathlib.Path,
    include_excerpts: bool = False,
    allow_outside_staging: bool = False,
) -> dict:
    args = ["session", "extract", *(str(p) for p in inputs), "-o", str(output)]
    if include_excerpts:
        args.append("--include-excerpts")
    if allow_outside_staging:
        args.append("--allow-outside-staging")
    res = run_cli(*args, cwd=cwd)
    assert res.returncode == 0, res.stderr
    return json.loads(output.read_text(encoding="utf-8"))


class TestSessionSanitizer(unittest.TestCase):
    def test_separate_approval_manifest_sha256_gate_and_no_content_leak(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td).resolve()
            staging = _init_staging_repo(root)
            log = root / "synth.jsonl"
            secret_marker = "SYNTHETIC_UNIQUE_MARKER_9911"
            log.write_text(
                json.dumps({"role": "user", "text": f"{secret_marker} /engentic-review"}) + "\n",
                encoding="utf-8",
            )

            # Writing outside staging fails without explicit acknowledgement
            outside = root / "outside.json"
            refused = run_cli("session", "extract", str(log), "-o", str(outside), "--include-excerpts", cwd=root)
            self.assertEqual(refused.returncode, 1)
            self.assertFalse(outside.exists())

            # Writing inside staging succeeds with 0600 permissions and unapproved sidecar manifest
            out_path = staging / "digest.json"
            man_path = staging / "digest.json.approval.json"
            digest = _extract([log], out_path, cwd=root, include_excerpts=True)
            self.assertTrue(digest["include_excerpts"])
            self.assertIn(secret_marker, digest["redacted_user_excerpts"][0]["excerpt"])
            man = json.loads(man_path.read_text(encoding="utf-8"))
            self.assertFalse(man["approved"])
            self.assertEqual(stat.S_IMODE(out_path.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(man_path.stat().st_mode), 0o600)
            self.assertNotIn(secret_marker, man_path.read_text(encoding="utf-8"))

            # check-approval rejects unapproved digest without printing its contents
            unapp = run_cli("session", "check-approval", str(out_path), cwd=root)
            self.assertEqual(unapp.returncode, 1)
            self.assertEqual(json.loads(unapp.stdout)["status"], "unapproved")
            self.assertNotIn(secret_marker, unapp.stdout)

            # approve binds exact SHA-256 without printing digest contents
            app = run_cli("session", "approve", str(out_path), cwd=root)
            self.assertEqual(app.returncode, 0, app.stderr)
            self.assertNotIn(secret_marker, app.stdout)

            # check-approval now passes (exit 0) for exact approved bytes
            ok = run_cli("session", "check-approval", str(out_path), cwd=root)
            self.assertEqual(ok.returncode, 0, ok.stderr)
            self.assertEqual(json.loads(ok.stdout)["status"], "approved")
            self.assertNotIn(secret_marker, ok.stdout)

            # Altering even 1 byte invalidates approval (stale)
            out_path.write_bytes(out_path.read_bytes() + b" ")
            stale = run_cli("session", "check-approval", str(out_path), cwd=root)
            self.assertEqual(stale.returncode, 1)
            self.assertEqual(json.loads(stale.stdout)["status"], "stale")
            self.assertNotIn(secret_marker, stale.stdout)

            # Re-approve then revoke -> rejected again
            self.assertEqual(run_cli("session", "approve", str(out_path), cwd=root).returncode, 0)
            self.assertEqual(run_cli("session", "revoke", str(out_path), cwd=root).returncode, 0)
            revoked = run_cli("session", "check-approval", str(out_path), cwd=root)
            self.assertEqual(revoked.returncode, 1)
            res = json.loads(revoked.stdout)
            self.assertFalse(res["approved"])
            self.assertEqual(res["status"], "unapproved")

            # Missing manifest -> rejected
            man_path.unlink()
            missing = run_cli("session", "check-approval", str(out_path), cwd=root)
            self.assertEqual(missing.returncode, 1)
            res_missing = json.loads(missing.stdout)
            self.assertFalse(res_missing["approved"])
            self.assertEqual(res_missing["status"], "missing_manifest")

    def test_duplicate_input_paths_and_symlinks_count_as_one_session(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            log = root / "session-dup.jsonl"
            log.write_text(json.dumps({"role": "user", "text": "Run /engentic-review"}) + "\n", encoding="utf-8")
            alias = root / "alias.jsonl"
            alias.symlink_to(log)

            digest = _extract([log, log, alias], root / "digest.json", cwd=root, allow_outside_staging=True)
            self.assertFalse(digest["include_excerpts"])
            self.assertNotIn("redacted_user_excerpts", digest)
            self.assertEqual(digest["sessions_scanned"], 1)
            self.assertEqual(digest["skill_invocations"]["engentic-review"]["mentions"], 1)
            self.assertEqual(digest["skill_invocations"]["engentic-review"]["sessions"], 1)
            self.assertEqual(digest["recurring_skills"], [])

    def test_private_staging_permissions_and_symlink_refusal(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td).resolve()
            staging_root = _init_staging_repo(root)
            log = root / "event.jsonl"
            log.write_text(json.dumps({"role": "user", "text": "Run /engentic-review"}) + "\n", encoding="utf-8")
            nested_out = staging_root / "sub" / "digest.json"
            outside_dir = root / "user-owned-dir"
            outside_dir.mkdir()
            os.chmod(outside_dir, 0o755)

            old_umask = os.umask(0o000)
            try:
                _extract([log], nested_out, cwd=root)
                man_p = staging_root / "sub" / "digest.json.approval.json"
                self.assertEqual(stat.S_IMODE(staging_root.stat().st_mode), 0o700)
                self.assertEqual(stat.S_IMODE((staging_root / "sub").stat().st_mode), 0o700)
                self.assertEqual(stat.S_IMODE(nested_out.stat().st_mode), 0o600)
                self.assertEqual(stat.S_IMODE(man_p.stat().st_mode), 0o600)

                # Outside staging must NOT silently chmod unrelated user-owned directory
                outside_file = outside_dir / "out.json"
                _extract([log], outside_file, cwd=root, allow_outside_staging=True)
                self.assertEqual(stat.S_IMODE(outside_dir.stat().st_mode), 0o755)
                self.assertEqual(stat.S_IMODE(outside_file.stat().st_mode), 0o600)

                # Direct symlink target is refused
                victim = root / "victim.txt"
                victim.write_text("untouched", encoding="utf-8")
                sym_target = staging_root / "sym.json"
                sym_target.symlink_to(victim)
                refused = run_cli("session", "extract", str(log), "-o", str(sym_target), cwd=root)
                self.assertEqual(refused.returncode, 1)
                self.assertEqual(victim.read_text(encoding="utf-8"), "untouched")
            finally:
                os.umask(old_umask)


if __name__ == "__main__":
    unittest.main()
