import hashlib
import json
import os
import pathlib
import stat
import subprocess
import tempfile
import unittest

from cli_test_support import run_cli
from evals import runner

REQUIRED_PROPOSAL_KEYS = {
    "schema_version", "status", "identity", "facts", "candidates",
    "unknowns", "conflicts", "evidence", "overlay", "proposal_digest",
}


def _git(cwd: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )


def _init_git_repo(path: pathlib.Path, remote_url: str | None = None) -> None:
    _git(path, "init", "-q")
    _git(path, "config", "user.email", "test@example.com")
    _git(path, "config", "user.name", "Test User")
    if remote_url:
        _git(path, "remote", "add", "origin", remote_url)


def _run_cli(root: pathlib.Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return run_cli("init", "--root", str(root), *extra)


def _build_proposal(root: pathlib.Path) -> dict:
    proc = _run_cli(root)
    if proc.returncode != 0:
        raise RuntimeError(f"init failed ({proc.returncode}): {proc.stderr}")
    return json.loads(proc.stdout)


def _apply_proposal(proposal_file: pathlib.Path, root: pathlib.Path) -> dict:
    proc = _run_cli(root, "--apply", str(proposal_file))
    return json.loads(proc.stdout)


def _compute_digests(proposal: dict) -> dict[str, str]:
    body = {k: v for k, v in proposal.items() if k != "proposal_digest"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    overlay = proposal.get("overlay")
    overlay_sha = (
        hashlib.sha256(overlay["text"].encode("utf-8")).hexdigest()
        if isinstance(overlay, dict) and isinstance(overlay.get("text"), str)
        else ""
    )
    return {"overlay_sha256": overlay_sha, "proposal_digest": hashlib.sha256(canonical).hexdigest()}


def _validate_proposal(data: dict) -> list[str]:
    errors = []
    if not isinstance(data, dict):
        return ["not a dict"]
    missing = REQUIRED_PROPOSAL_KEYS - set(data.keys())
    if missing:
        errors.append(f"missing keys: {sorted(missing)}")
    if data.get("schema_version") != 1:
        errors.append("bad schema_version")
    digests = _compute_digests(data)
    if data.get("proposal_digest") != digests["proposal_digest"]:
        errors.append("proposal_digest mismatch")
    overlay = data.get("overlay")
    if isinstance(overlay, dict) and overlay.get("sha256") != digests["overlay_sha256"]:
        errors.append("overlay sha256 mismatch")
    return errors


class TestInitProjectDiscovery(unittest.TestCase):
    def test_javascript_ts_ci_and_docs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _init_git_repo(root, "https://github.com/acme/web-app.git")
            (root / "package.json").write_text(
                json.dumps({
                    "name": "web-app",
                    "scripts": {
                        "test": "vitest run",
                        "build": "vite build",
                        "lint": "eslint .",
                    },
                }),
                encoding="utf-8",
            )
            (root / "tsconfig.json").write_text('{"compilerOptions": {"strict": true}}', encoding="utf-8")
            wf_dir = root / ".github" / "workflows"
            wf_dir.mkdir(parents=True)
            ci_lines = [
                "name: CI",
                "jobs:",
                "  test:",
                "    steps:",
                "      - uses: actions/checkout@v4",
                "      - run: npm ci",
                "      - run: echo ${{ secrets.TOKEN }}",
            ]
            # Add 25 more recognized safe run lines to verify the 20-candidate CI cap.
            for _ in range(25):
                ci_lines.append("      - run: npm test")
            (wf_dir / "ci.yml").write_text("\n".join(ci_lines) + "\n", encoding="utf-8")
            (root / "CONTRIBUTING.md").write_text(
                "Use feat/, fix/, and docs/ branches. Follow Conventional Commits.\n",
                encoding="utf-8",
            )

            proc = _run_cli(root, "--verbose")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("diag:", proc.stderr)
            self.assertNotIn(str(root), proc.stdout)

            data = json.loads(proc.stdout)
            self.assertEqual(_validate_proposal(data), [])
            self.assertEqual(data["schema_version"], 1)
            self.assertEqual(data["status"], "proposed")
            self.assertEqual(data["identity"]["forge"], "github")
            self.assertEqual(data["identity"]["canonical_id"], "github.com/acme/web-app")
            self.assertTrue(data["facts"]["is_git"])
            self.assertFalse(data["facts"]["has_overlay"])
            self.assertEqual(len(data["facts"]["ecosystems"]), 1)
            eco = data["facts"]["ecosystems"][0]
            self.assertEqual(eco["language"], "javascript")
            self.assertEqual(eco["manifests"], ["package.json", "tsconfig.json"])
            self.assertEqual(data["facts"]["ci_files"], [".github/workflows/ci.yml"])
            self.assertEqual(data["facts"]["docs"], ["CONTRIBUTING.md"])

            verif = data["candidates"]["verification"]
            pkg_cmds = [v["command"] for v in verif if v["source"].startswith("package.json:")]
            self.assertEqual(pkg_cmds, ["npm test", "npm run build", "npm run lint"])
            ci_cmds = [v["command"] for v in verif if v["source"] == ".github/workflows/ci.yml"]
            self.assertEqual(len(ci_cmds), 20)
            self.assertTrue(all("${{" not in c for c in ci_cmds))
            self.assertTrue(all(v["confidence"] == "candidate" for v in verif))

            prefixes = [p["prefix"] for p in data["candidates"]["branch_prefixes"]]
            self.assertEqual(prefixes, ["feat/", "fix/", "docs/"])
            self.assertEqual(data["candidates"]["commit_style"]["value"], "Conventional Commits")
            self.assertIsInstance(data["overlay"], dict)
            self.assertEqual(
                data["overlay"]["text"],
                "## Tracker\n\n- Forge: GitHub (`acme/web-app`)\n",
            )
            self.assertNotIn("## Verification", data["overlay"]["text"])
            self.assertNotIn("## Conventions", data["overlay"]["text"])
            self.assertIsInstance(data["proposal_digest"], str)
            self.assertEqual(len(data["proposal_digest"]), 64)

    def test_remote_credentials_redacted(self):
        secret_token = "ghp_superSecretTokenValue987654321"
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _init_git_repo(root, f"https://alice:{secret_token}@github.com/org/repo.git")
            (root / "package.json").write_text('{"scripts": {"test": "node --test"}}', encoding="utf-8")

            proc = _run_cli(root, "--verbose")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertNotIn(secret_token, proc.stdout)
            self.assertNotIn(secret_token, proc.stderr)
            self.assertNotIn("alice", proc.stdout)
            data = json.loads(proc.stdout)
            self.assertEqual(data["identity"]["forge"], "github")
            self.assertEqual(data["identity"]["canonical_id"], "github.com/org/repo")

        # Also verify malformed remote with embedded credentials never leaks into stdout or stderr.
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _init_git_repo(root, f"https://alice:{secret_token}@not a valid url")
            proc = _run_cli(root, "--verbose")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertNotIn(secret_token, proc.stdout)
            self.assertNotIn(secret_token, proc.stderr)
            data = json.loads(proc.stdout)
            unknown_ids = [u["id"] for u in data["unknowns"]]
            self.assertIn("unparseable-remote", unknown_ids)

    def test_git_worktree_discovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            main_repo = base / "main"
            main_repo.mkdir()
            _init_git_repo(main_repo, "https://github.com/acme/wt-repo.git")
            (main_repo / "go.mod").write_text("module example.com/wt\n\ngo 1.22\n", encoding="utf-8")
            _git(main_repo, "add", "go.mod")
            _git(main_repo, "commit", "-q", "-m", "init")

            wt_dir = base / "wt-feature"
            _git(main_repo, "worktree", "add", "-q", "-b", "feat/wt", str(wt_dir))
            self.assertTrue((wt_dir / ".git").is_file())

            proc = _run_cli(wt_dir)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertNotIn(str(base), proc.stdout)
            data = json.loads(proc.stdout)
            self.assertEqual(_validate_proposal(data), [])
            self.assertTrue(data["facts"]["is_git"])
            self.assertEqual(data["identity"]["forge"], "github")
            self.assertEqual(data["identity"]["canonical_id"], "github.com/acme/wt-repo")
            self.assertEqual(data["facts"]["ecosystems"][0]["language"], "go")

    def test_missing_root_exits_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = pathlib.Path(tmp) / "does-not-exist"
            proc = _run_cli(missing)
            self.assertEqual(proc.returncode, 1)
            self.assertEqual(proc.stdout, "")
            self.assertIn("ERROR:", proc.stderr)

    def test_validate_proposal_rejects_bad_paths_and_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "package.json").write_text('{"name": "ok"}', encoding="utf-8")
            good = _build_proposal(root)
            self.assertEqual(_validate_proposal(good), [])

            for label, expected_reason, mutate in (
                ("abs", "evidence-stale", lambda d: d["evidence"][0].__setitem__("path", "/etc/passwd")),
                ("secret", "evidence-stale", lambda d: d["evidence"][0].__setitem__("path", ".env")),
                ("version", "schema-mismatch", lambda d: d.__setitem__("schema_version", 2)),
            ):
                bad = json.loads(json.dumps(good))
                mutate(bad)
                bad["proposal_digest"] = _compute_digests(bad)["proposal_digest"]
                pf = root / f"bad-{label}.json"
                pf.write_text(json.dumps(bad), encoding="utf-8")
                res = _apply_proposal(pf, root)
                self.assertEqual(res["status"], "refused", label)
                self.assertEqual(res["reason"], expected_reason, label)


class TestInitProjectOverlayRendering(unittest.TestCase):
    def test_byte_determinism_across_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _init_git_repo(root, "https://github.com/acme/det.git")
            (root / "package.json").write_text(
                json.dumps({"name": "det", "scripts": {"test": "vitest run"}}),
                encoding="utf-8",
            )
            (root / "CONTRIBUTING.md").write_text(
                "Branches: docs/, feat/, fix/. Use Conventional Commits.\n",
                encoding="utf-8",
            )

            proc1 = _run_cli(root)
            proc2 = _run_cli(root)
            first = json.loads(proc1.stdout)
            second = json.loads(proc2.stdout)
            self.assertEqual(first["overlay"]["text"].encode("utf-8"), second["overlay"]["text"].encode("utf-8"))
            self.assertEqual(first["overlay"]["sha256"], second["overlay"]["sha256"])
            self.assertEqual(first["proposal_digest"], second["proposal_digest"])

            self.assertEqual(proc1.returncode, 0, proc1.stderr)
            self.assertEqual(proc2.returncode, 0, proc2.stderr)
            self.assertEqual(proc1.stdout.encode("utf-8"), proc2.stdout.encode("utf-8"))

    def test_digests_change_on_overlay_byte_or_evidence_hash_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _init_git_repo(root, "https://github.com/acme/digests.git")
            (root / "package.json").write_text(
                json.dumps({"name": "digests", "scripts": {"test": "node --test"}}),
                encoding="utf-8",
            )

            base = _build_proposal(root)
            self.assertEqual(_validate_proposal(base), [])

            # Change one rendered byte in overlay.text.
            mod_overlay = json.loads(json.dumps(base))
            mod_overlay["overlay"]["text"] = mod_overlay["overlay"]["text"].replace("GitHub", "GitHuB")
            d_overlay = _compute_digests(mod_overlay)
            self.assertNotEqual(d_overlay["overlay_sha256"], base["overlay"]["sha256"])
            self.assertNotEqual(d_overlay["proposal_digest"], base["proposal_digest"])
            # Stale sha256 fails validation.
            self.assertTrue(_validate_proposal(mod_overlay))

            # Change one evidence sha256.
            mod_ev = json.loads(json.dumps(base))
            old_sha = mod_ev["evidence"][0]["sha256"]
            flipped = ("0" if old_sha[0] != "0" else "1") + old_sha[1:]
            mod_ev["evidence"][0]["sha256"] = flipped
            d_ev = _compute_digests(mod_ev)
            self.assertEqual(d_ev["overlay_sha256"], base["overlay"]["sha256"])
            self.assertNotEqual(d_ev["proposal_digest"], base["proposal_digest"])
            # Stale proposal_digest fails validation.
            self.assertTrue(_validate_proposal(mod_ev))


class TestPrepareProposal(unittest.TestCase):
    def test_onboarding_uses_verification_gate_from_discovered_docs(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            root = runner.materialize_fixture(runner.load_fixtures()[0], base / "repo")
            _git(root, "remote", "add", "origin", "https://github.com/acme/demo.git")
            (root / "pyproject.toml").write_text('[project]\nname = "demo"\n', encoding="utf-8")
            (root / "CONTRIBUTING.md").write_text(
                "## Verification Gate\n\n```sh\npython3 -m unittest discover -s tests -p test_expiry.py\n```\n",
                encoding="utf-8",
            )

            discovered = _run_cli(root)
            self.assertEqual(discovered.returncode, 0, discovered.stderr)
            original = json.loads(discovered.stdout)
            self.assertEqual(original["status"], "proposed")
            self.assertIn("pyproject.toml", original["facts"]["ecosystems"][0]["manifests"])
            self.assertIn("CONTRIBUTING.md", original["facts"]["docs"])
            self.assertIn("CONTRIBUTING.md", [entry["path"] for entry in original["evidence"]])
            self.assertNotIn("## Verification", original["overlay"]["text"])
            guide = root / next(doc for doc in original["facts"]["docs"] if doc == "CONTRIBUTING.md")
            gate = guide.read_text(encoding="utf-8").split("```sh\n", 1)[1].split("```", 1)[0].strip()

            proposal = base / "original.json"
            proposal.write_text(discovered.stdout, encoding="utf-8")
            overlay = base / "overlay.md"
            overlay.write_text(original["overlay"]["text"] + f"\n## Verification\n\n- Gate: {gate}\n", encoding="utf-8")
            prepared = _run_cli(root, "--prepare", str(proposal), "--overlay-file", str(overlay))
            self.assertEqual(prepared.returncode, 0, prepared.stderr)
            self.assertEqual(json.loads(prepared.stdout)["evidence"], original["evidence"])
            self.assertFalse((root / ".agents/workflow.md").exists())
            approved = base / "approved.json"
            approved.write_text(prepared.stdout, encoding="utf-8")
            applied = _run_cli(root, "--apply", str(approved))
            self.assertEqual(applied.returncode, 0, applied.stdout + applied.stderr)
            self.assertEqual((root / ".agents/workflow.md").read_bytes(), overlay.read_bytes())
            self.assertIn("Ran 1 test", subprocess.check_output(gate.split(), cwd=root, stderr=subprocess.STDOUT, text=True))


class TestInitProjectApply(unittest.TestCase):
    def _make_proposed_repo(self, base: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path, dict]:
        root = base / "repo"
        root.mkdir()
        _init_git_repo(root, "https://github.com/acme/demo-app.git")
        (root / "package.json").write_text(
            json.dumps({"name": "demo-app", "scripts": {"test": "node --test"}}),
            encoding="utf-8",
        )
        proposal = _build_proposal(root)
        self.assertEqual(proposal["status"], "proposed")
        proposal_file = base / "proposal.json"
        proposal_file.write_text(json.dumps(proposal, indent=2), encoding="utf-8")
        return root, proposal_file, proposal

    def test_apply_creates_exact_bytes_mode_0644_under_umask_0000_and_cleans_temp(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            root, proposal_file, proposal = self._make_proposed_repo(base)

            old_umask = os.umask(0o000)
            try:
                proc = _run_cli(root, "--apply", str(proposal_file))
            finally:
                os.umask(old_umask)

            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stderr, "")
            result = json.loads(proc.stdout)
            self.assertEqual(
                result,
                {
                    "mode": "apply",
                    "status": "created",
                    "reason": None,
                    "path": ".agents/workflow.md",
                    "overlay_sha256": proposal["overlay"]["sha256"],
                },
            )

            dest = root / ".agents" / "workflow.md"
            self.assertTrue(dest.is_file())
            self.assertEqual(dest.read_bytes(), proposal["overlay"]["text"].encode("utf-8"))
            self.assertEqual(stat.S_IMODE(os.lstat(dest).st_mode), 0o644)
            # Only workflow.md in .agents (no temp files left behind).
            self.assertEqual(sorted(os.listdir(root / ".agents")), ["workflow.md"])

    def test_refuse_rehashed_unsafe_evidence_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            root, proposal_file, proposal = self._make_proposed_repo(base)

            outside = base / "outside.json"
            outside.write_bytes((root / "package.json").read_bytes())
            (root / "package.json").unlink()
            os.symlink(outside, root / "package.json")

            res_sym = _apply_proposal(proposal_file, root)
            self.assertEqual(res_sym["status"], "refused")
            self.assertEqual(res_sym["reason"], "evidence-stale")

            # Traversal path in evidence with recomputed proposal_digest.
            bad_path = json.loads(json.dumps(proposal))
            bad_path["evidence"][0]["path"] = "../outside.json"
            bad_path["proposal_digest"] = _compute_digests(bad_path)["proposal_digest"]
            proposal_file.write_text(json.dumps(bad_path), encoding="utf-8")
            res_trav = _apply_proposal(proposal_file, root)
            self.assertEqual(res_trav["status"], "refused")
            self.assertEqual(res_trav["reason"], "evidence-stale")

            # Absolute path in evidence with recomputed proposal_digest.
            abs_path = json.loads(json.dumps(proposal))
            abs_path["evidence"][0]["path"] = str(outside)
            abs_path["proposal_digest"] = _compute_digests(abs_path)["proposal_digest"]
            proposal_file.write_text(json.dumps(abs_path), encoding="utf-8")
            res_abs = _apply_proposal(proposal_file, root)
            self.assertEqual(res_abs["status"], "refused")
            self.assertEqual(res_abs["reason"], "evidence-stale")

            # Embedded NUL in evidence path must refuse evidence-stale as JSON at CLI boundary.
            nul_path = json.loads(json.dumps(proposal))
            nul_path["evidence"][0]["path"] = "package.json\x00"
            nul_path["proposal_digest"] = _compute_digests(nul_path)["proposal_digest"]
            proposal_file.write_text(json.dumps(nul_path), encoding="utf-8")
            proc_nul = _run_cli(root, "--apply", str(proposal_file))
            self.assertEqual(proc_nul.returncode, 1)
            self.assertEqual(proc_nul.stderr, "")
            res_nul = json.loads(proc_nul.stdout)
            self.assertEqual(res_nul["status"], "refused")
            self.assertEqual(res_nul["reason"], "evidence-stale")
            self.assertFalse((root / ".agents").exists())

    def test_refuse_unsafe_path_symlink_and_non_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            root, proposal_file, _ = self._make_proposed_repo(base)

            outside_dir = base / "outside-agents"
            outside_dir.mkdir()
            os.symlink(outside_dir, root / ".agents")

            proc = _run_cli(root, "--apply", str(proposal_file))
            self.assertEqual(proc.returncode, 1)
            res = json.loads(proc.stdout)
            self.assertEqual(res["status"], "refused")
            self.assertEqual(res["reason"], "unsafe-path")
            self.assertEqual(os.listdir(outside_dir), [])

            # .agents as a regular file also refuses unsafe-path.
            (root / ".agents").unlink()
            (root / ".agents").write_text("not a dir\n", encoding="utf-8")
            res_file = _apply_proposal(proposal_file, root)
            self.assertEqual(res_file["status"], "refused")
            self.assertEqual(res_file["reason"], "unsafe-path")

    def test_refuse_non_writable_destination_returns_json(self):
        # Real 0555 .agents directory via CLI when unprivileged: JSON refusal on stdout, no traceback.
        if hasattr(os, "geteuid") and os.geteuid() != 0:
            with tempfile.TemporaryDirectory() as tmp:
                base = pathlib.Path(tmp)
                root, proposal_file, _ = self._make_proposed_repo(base)
                agents_dir = root / ".agents"
                agents_dir.mkdir()
                os.chmod(agents_dir, 0o555)
                try:
                    proc = _run_cli(root, "--apply", str(proposal_file))
                finally:
                    os.chmod(agents_dir, 0o755)
                self.assertEqual(proc.returncode, 1)
                self.assertEqual(proc.stderr, "")
                res = json.loads(proc.stdout)
                self.assertEqual(res["mode"], "apply")
                self.assertEqual(res["status"], "refused")
                self.assertEqual(res["reason"], "unsafe-path")
                self.assertEqual(os.listdir(agents_dir), [])

    def test_apply_inside_git_worktree_and_remote_change_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            main_repo = base / "main"
            main_repo.mkdir()
            _init_git_repo(main_repo, "https://github.com/acme/wt-apply.git")
            (main_repo / "go.mod").write_text("module example.com/wt\n\ngo 1.22\n", encoding="utf-8")
            _git(main_repo, "add", "go.mod")
            _git(main_repo, "commit", "-q", "-m", "init")

            wt_dir = base / "wt-branch"
            _git(main_repo, "worktree", "add", "-q", "-b", "feat/apply", str(wt_dir))

            proposal = _build_proposal(wt_dir)
            proposal_file = base / "wt-proposal.json"
            proposal_file.write_text(json.dumps(proposal, indent=2), encoding="utf-8")

            proc = _run_cli(wt_dir, "--apply", str(proposal_file))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            res = json.loads(proc.stdout)
            self.assertEqual(res["status"], "created")
            self.assertEqual(
                (wt_dir / ".agents" / "workflow.md").read_bytes(),
                proposal["overlay"]["text"].encode("utf-8"),
            )
            self.assertFalse((main_repo / ".agents").exists())

            # Changing the remote on another clean worktree refuses identity-mismatch.
            wt_dir2 = base / "wt-branch-2"
            _git(main_repo, "worktree", "add", "-q", "-b", "feat/apply-2", str(wt_dir2))
            # Same origin and identical evidence in a distinct checkout must refuse identity-mismatch.
            res_other_wt = _apply_proposal(proposal_file, wt_dir2)
            self.assertEqual(res_other_wt["status"], "refused")
            self.assertEqual(res_other_wt["reason"], "identity-mismatch")
            self.assertFalse((wt_dir2 / ".agents").exists())

            # Changing the remote on the same worktree also refuses identity-mismatch.
            _git(wt_dir2, "remote", "set-url", "origin", "https://github.com/acme/renamed.git")
            res_mismatch = _apply_proposal(proposal_file, wt_dir2)
            self.assertEqual(res_mismatch["status"], "refused")
            self.assertEqual(res_mismatch["reason"], "identity-mismatch")
            self.assertFalse((wt_dir2 / ".agents").exists())


class TestOverlayToolPolicyPreparation(unittest.TestCase):
    def _make_repo_with_tools(self, base: pathlib.Path) -> pathlib.Path:
        root = base / "repo"
        root.mkdir()
        _init_git_repo(root, "https://github.com/acme/policy-app.git")
        (root / "go.mod").write_text("module example.com/policy\n\ngo 1.22\n", encoding="utf-8")
        (root / ".vale.ini").write_text("StylesPath = styles\n[*.md]\nBasedOnStyles = Vale\n", encoding="utf-8")
        pjm_dir = root / ".projectmem"
        pjm_dir.mkdir()
        (pjm_dir / "summary.md").write_text("# Memory\n", encoding="utf-8")
        _git(root, "add", "go.mod")
        _git(root, "commit", "-q", "-m", "init")
        return root

    def test_discovery_schema_unchanged_and_no_auto_tools_or_prose_policy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_repo_with_tools(pathlib.Path(tmp))
            proposal = _build_proposal(root)
            self.assertEqual(proposal["schema_version"], 1)
            self.assertEqual(
                set(proposal["facts"].keys()),
                {"root", "is_git", "has_overlay", "ecosystems", "ci_files", "docs"},
            )
            self.assertEqual(_validate_proposal(proposal), [])
            overlay_text = proposal["overlay"]["text"]
            self.assertIn("## Tracker", overlay_text)
            self.assertNotIn("## Tools", overlay_text)
            self.assertNotIn("ProjectMem", overlay_text)
            self.assertNotIn("Prose feedback", overlay_text)

    def test_prepare_and_apply_vale_and_projectmem_choices(self):
        cases = [
            ("omitted", "## Tracker\n\n- Forge: GitHub (`acme/policy-app`)\n"),
            ("vale-none", "## Tracker\n\n- Forge: GitHub (`acme/policy-app`)\n\n## Docs\n\n- Prose feedback: none\n"),
            (
                "vale-baseline",
                "## Tracker\n\n- Forge: GitHub (`acme/policy-app`)\n\n## Docs\n\n- Prose feedback: Vale, Engentic baseline\n",
            ),
            (
                "vale-custom-and-pm-local",
                "## Tracker\n\n- Forge: GitHub (`acme/policy-app`)\n\n## Docs\n\n- Prose feedback: Vale, .vale.ini\n\n## Tools\n\n- ProjectMem: local\n",
            ),
            (
                "pm-off",
                "## Tracker\n\n- Forge: GitHub (`acme/policy-app`)\n\n## Tools\n\n- ProjectMem: off\n",
            ),
        ]
        for label, overlay_text in cases:
            with self.subTest(case=label), tempfile.TemporaryDirectory() as tmp:
                base = pathlib.Path(tmp)
                root = self._make_repo_with_tools(base)
                original = _build_proposal(root)
                original_file = base / "original.json"
                overlay_file = base / "overlay.md"
                prepared_file = base / "prepared.json"
                original_file.write_text(json.dumps(original, indent=2), encoding="utf-8")
                overlay_file.write_text(overlay_text, encoding="utf-8")

                prep = _run_cli(root, "--prepare", str(original_file), "--overlay-file", str(overlay_file))
                self.assertEqual(prep.returncode, 0, prep.stderr)
                prepared = json.loads(prep.stdout)
                self.assertEqual(_validate_proposal(prepared), [])
                self.assertEqual(prepared["evidence"], original["evidence"])
                self.assertEqual(prepared["identity"], original["identity"])
                self.assertEqual(prepared["overlay"]["text"], overlay_text)
                self.assertEqual(
                    prepared["overlay"]["sha256"],
                    hashlib.sha256(overlay_text.encode("utf-8")).hexdigest(),
                )
                prepared_file.write_text(json.dumps(prepared, indent=2), encoding="utf-8")

                created = _apply_proposal(prepared_file, root)
                self.assertEqual(created["status"], "created")
                self.assertEqual(
                    (root / ".agents" / "workflow.md").read_text(encoding="utf-8"),
                    overlay_text,
                )

                # Re-applying refuses to overwrite an existing overlay.
                refused = _run_cli(root, "--apply", str(prepared_file))
                self.assertEqual(refused.returncode, 1)
                self.assertEqual(json.loads(refused.stdout)["reason"], "overlay-exists")


if __name__ == "__main__":
    unittest.main()
