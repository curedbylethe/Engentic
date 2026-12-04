import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT_PATH = REPO_ROOT / "scripts" / "init-project.py"


def _load_init_project():
    spec = importlib.util.spec_from_file_location("init_project", SCRIPT_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ip = _load_init_project()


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
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--root", str(root), *extra],
        capture_output=True,
        text=True,
        check=False,
    )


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
            # Add 25 more run lines to verify the 20-candidate CI cap.
            for idx in range(25):
                ci_lines.append(f"      - run: echo step-{idx}")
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
            self.assertEqual(ip.validate_proposal(data), [])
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
            self.assertIn("## Tracker\n\n- Forge: GitHub (`acme/web-app`)", data["overlay"]["text"])
            self.assertIn("## Verification\n\n- Fast loop: `npm test`", data["overlay"]["text"])
            self.assertIn("## Conventions\n\n- Branch prefixes: `feat/`, `fix/`, `docs/`\n- Commit style: Conventional Commits", data["overlay"]["text"])
            self.assertNotIn("- Gate:", data["overlay"]["text"])
            self.assertIsInstance(data["proposal_digest"], str)
            self.assertEqual(len(data["proposal_digest"]), 64)

    def test_python_pyproject(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "pyproject.toml").write_text(
                '[project]\nname = "demo"\n\n[tool.pytest.ini_options]\naddopts = "-q"\n\n[tool.ruff]\nline-length = 100\n',
                encoding="utf-8",
            )
            data = ip.build_proposal(root)
            self.assertEqual(ip.validate_proposal(data), [])
            self.assertEqual(data["facts"]["ecosystems"][0]["language"], "python")
            cmds = [v["command"] for v in data["candidates"]["verification"]]
            self.assertIn("pytest", cmds)
            self.assertIn("ruff check .", cmds)
            ev_paths = [e["path"] for e in data["evidence"]]
            self.assertEqual(ev_paths, ["pyproject.toml"])

    def test_rust_cargo_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "Cargo.toml").write_text(
                '[workspace]\nmembers = ["crates/core"]\n\n[[bin]]\nname = "cli"\n\n[[bench]]\nname = "perf"\n',
                encoding="utf-8",
            )
            data = ip.build_proposal(root)
            self.assertEqual(ip.validate_proposal(data), [])
            eco = data["facts"]["ecosystems"][0]
            self.assertEqual(eco["language"], "rust")
            self.assertIn("workspace", eco["workspace_markers"])
            self.assertIn("workspace.members", eco["workspace_markers"])
            cmds = [v["command"] for v in data["candidates"]["verification"]]
            self.assertIn("cargo test", cmds)
            unknown_ids = [u["id"] for u in data["unknowns"]]
            self.assertIn("monorepo", unknown_ids)

    def test_go_mod_and_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "go.mod").write_text("module example.com/demo\n\ngo 1.22\n", encoding="utf-8")
            (root / "go.work").write_text("go 1.22\n\nuse (\n\t./svc\n)\n", encoding="utf-8")
            data = ip.build_proposal(root)
            self.assertEqual(ip.validate_proposal(data), [])
            eco = data["facts"]["ecosystems"][0]
            self.assertEqual(eco["language"], "go")
            self.assertEqual(eco["manifests"], ["go.mod", "go.work"])
            self.assertIn("use", eco["workspace_markers"])
            cmds = [v["command"] for v in data["candidates"]["verification"]]
            self.assertIn("go test ./...", cmds)

    def test_malformed_manifests_emit_json_and_unknowns(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "package.json").write_text('{"scripts": {broken', encoding="utf-8")
            (root / "pyproject.toml").write_text("[project\nname = 'unclosed'\n", encoding="utf-8")

            proc = _run_cli(root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stderr, "")
            data = json.loads(proc.stdout)
            self.assertEqual(ip.validate_proposal(data), [])
            malformed = [u for u in data["unknowns"] if u["id"] == "malformed-manifest"]
            self.assertEqual(len(malformed), 2)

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

    def test_secret_files_excluded_from_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "package.json").write_text('{"name": "app"}', encoding="utf-8")
            (root / ".env").write_text("API_KEY=supersecret\n", encoding="utf-8")
            (root / ".env.local").write_text("DB_PASS=secret\n", encoding="utf-8")
            (root / ".npmrc").write_text("//registry.npmjs.org/:_authToken=secret\n", encoding="utf-8")
            (root / ".pypirc").write_text("[pypi]\npassword = secret\n", encoding="utf-8")
            (root / "cert.pem").write_text("PRIVATE KEY\n", encoding="utf-8")
            (root / "server.key").write_text("PRIVATE KEY\n", encoding="utf-8")
            (root / "id_ed25519").write_text("SSH KEY\n", encoding="utf-8")
            (root / "credentials.json").write_text('{"token": "secret"}', encoding="utf-8")
            wf_dir = root / ".github" / "workflows"
            wf_dir.mkdir(parents=True)
            (wf_dir / "secret-deploy.yml").write_text("steps:\n  - run: deploy\n", encoding="utf-8")
            (wf_dir / "ci.yml").write_text("steps:\n  - run: npm test\n", encoding="utf-8")

            proc = _run_cli(root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertNotIn("supersecret", proc.stdout)
            data = json.loads(proc.stdout)
            ev_paths = [e["path"] for e in data["evidence"]]
            self.assertEqual(ev_paths, [".github/workflows/ci.yml", "package.json"])

    def test_monorepo_depth_skip_dirs_and_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "package.json").write_text(
                json.dumps({"name": "root", "workspaces": ["packages/*"]}),
                encoding="utf-8",
            )
            nested = root / "packages" / "web"
            nested.mkdir(parents=True)
            (nested / "package.json").write_text(
                json.dumps({"name": "web", "scripts": {"test": "jest"}}),
                encoding="utf-8",
            )
            # Depth 3 should be skipped.
            too_deep = root / "packages" / "web" / "sub"
            too_deep.mkdir(parents=True)
            (too_deep / "package.json").write_text('{"name": "too-deep"}', encoding="utf-8")
            # node_modules should be skipped.
            nm = root / "node_modules" / "dep"
            nm.mkdir(parents=True)
            (nm / "package.json").write_text('{"name": "dep"}', encoding="utf-8")
            # Symlinked manifest should be skipped.
            os.symlink(nested / "package.json", root / "Cargo.toml")

            data = ip.build_proposal(root)
            self.assertEqual(ip.validate_proposal(data), [])
            eco_roots = [e["root"] for e in data["facts"]["ecosystems"]]
            self.assertEqual(eco_roots, [".", "packages/web"])
            unknown_ids = [u["id"] for u in data["unknowns"]]
            self.assertIn("monorepo", unknown_ids)
            ev_paths = [e["path"] for e in data["evidence"]]
            self.assertEqual(ev_paths, ["package.json", "packages/web/package.json"])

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
            self.assertEqual(ip.validate_proposal(data), [])
            self.assertTrue(data["facts"]["is_git"])
            self.assertEqual(data["identity"]["forge"], "github")
            self.assertEqual(data["identity"]["canonical_id"], "github.com/acme/wt-repo")
            self.assertEqual(data["facts"]["ecosystems"][0]["language"], "go")

    def test_conflicting_evidence_and_forge_classification(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _init_git_repo(root, "https://github.com/acme/polyglot.git")
            (root / "package.json").write_text('{"scripts": {"test": "jest"}}', encoding="utf-8")
            (root / "Cargo.toml").write_text('[package]\nname = "poly"\nversion = "0.1.0"\n', encoding="utf-8")
            agents_dir = root / ".agents"
            agents_dir.mkdir()
            (agents_dir / "workflow.md").write_text(
                "# Overlay\n\n## Tracker\n\n- Forge: Gitea (acme/polyglot)\n",
                encoding="utf-8",
            )

            data = ip.build_proposal(root)
            self.assertEqual(ip.validate_proposal(data), [])
            self.assertTrue(data["facts"]["has_overlay"])
            conflict_ids = [c["id"] for c in data["conflicts"]]
            self.assertIn("multiple-ecosystems", conflict_ids)
            self.assertIn("forge-mismatch", conflict_ids)

        # Custom host with Gitea overlay -> gitea; without overlay -> unknown + unknown-forge.
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _init_git_repo(root, "https://git.internal.example/team/svc.git")
            data_unknown = ip.build_proposal(root)
            self.assertEqual(data_unknown["identity"]["forge"], "unknown")
            u_forge = [u for u in data_unknown["unknowns"] if u["id"] == "unknown-forge"]
            self.assertEqual(len(u_forge), 1)
            self.assertIn("git.internal.example", u_forge[0]["detail"])

            agents_dir = root / ".agents"
            agents_dir.mkdir()
            (agents_dir / "workflow.md").write_text(
                "# Overlay\n\n## Tracker\n\n- Forge: Gitea (team/svc)\n",
                encoding="utf-8",
            )
            data_gitea = ip.build_proposal(root)
            self.assertEqual(data_gitea["identity"]["forge"], "gitea")

    def test_unsupported_project_and_non_git_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "README.md").write_text("# Notes\n", encoding="utf-8")
            proc = _run_cli(root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertNotIn(str(root), proc.stdout)
            data = json.loads(proc.stdout)
            self.assertEqual(ip.validate_proposal(data), [])
            self.assertFalse(data["facts"]["is_git"])
            self.assertEqual(data["facts"]["ecosystems"], [])
            unknown_ids = [u["id"] for u in data["unknowns"]]
            self.assertIn("not-git-repo", unknown_ids)
            self.assertIn("unsupported-project", unknown_ids)
            self.assertIn("labels", unknown_ids)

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
            good = ip.build_proposal(root)
            self.assertEqual(ip.validate_proposal(good), [])

            bad_ev = json.loads(json.dumps(good))
            bad_ev["evidence"][0]["path"] = "/etc/passwd"
            self.assertTrue(ip.validate_proposal(bad_ev))

            bad_secret = json.loads(json.dumps(good))
            bad_secret["evidence"][0]["path"] = ".env"
            self.assertTrue(ip.validate_proposal(bad_secret))

            bad_ver = json.loads(json.dumps(good))
            bad_ver["schema_version"] = 2
            self.assertTrue(ip.validate_proposal(bad_ver))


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

            first = ip.build_proposal(root)
            second = ip.build_proposal(root)
            self.assertEqual(first["overlay"]["text"].encode("utf-8"), second["overlay"]["text"].encode("utf-8"))
            self.assertEqual(first["overlay"]["sha256"], second["overlay"]["sha256"])
            self.assertEqual(first["proposal_digest"], second["proposal_digest"])
            self.assertEqual(ip.render_overlay(first), ip.render_overlay(second))

            proc1 = _run_cli(root)
            proc2 = _run_cli(root)
            self.assertEqual(proc1.returncode, 0, proc1.stderr)
            self.assertEqual(proc2.returncode, 0, proc2.stderr)
            self.assertEqual(proc1.stdout.encode("utf-8"), proc2.stdout.encode("utf-8"))

    def test_js_fixture_renders_tracker_and_verification_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _init_git_repo(root, "https://github.com/acme/js-only.git")
            (root / "package.json").write_text(
                json.dumps({"name": "js-only", "scripts": {"test": "node --test"}}),
                encoding="utf-8",
            )

            data = ip.build_proposal(root)
            self.assertEqual(ip.validate_proposal(data), [])
            self.assertEqual(data["status"], "proposed")
            text = data["overlay"]["text"]
            expected = (
                "## Tracker\n\n"
                "- Forge: GitHub (`acme/js-only`)\n\n"
                "## Verification\n\n"
                "- Gate: `npm test`\n"
            )
            self.assertEqual(text, expected)
            self.assertFalse(text.startswith("# "))
            self.assertNotIn("\r", text)
            self.assertTrue(text.endswith("\n"))
            self.assertFalse(text.endswith("\n\n"))
            for forbidden in (
                "## Escalate",
                "## Review rules",
                "## Docs",
                "## Design",
                "## Conventions",
                "## Outward actions",
                "## Performance",
                "Labels:",
                "Priority mapping:",
            ):
                self.assertNotIn(forbidden, text)
            self.assertFalse((root / ".agents" / "workflow.md").exists())

    def test_python_only_without_test_declaration(self):
        # With GitHub remote: Tracker only.
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _init_git_repo(root, "https://github.com/acme/py-bare.git")
            (root / "pyproject.toml").write_text('[project]\nname = "py-bare"\n', encoding="utf-8")

            data = ip.build_proposal(root)
            self.assertEqual(ip.validate_proposal(data), [])
            self.assertEqual(data["status"], "proposed")
            self.assertEqual(
                data["overlay"]["text"],
                "## Tracker\n\n- Forge: GitHub (`acme/py-bare`)\n",
            )

        # Without git remote: no-overlay-needed.
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "pyproject.toml").write_text('[project]\nname = "py-bare"\n', encoding="utf-8")

            data = ip.build_proposal(root)
            self.assertEqual(ip.validate_proposal(data), [])
            self.assertEqual(data["status"], "no-overlay-needed")
            self.assertIsNone(data["overlay"])
            self.assertIsInstance(data["proposal_digest"], str)
            self.assertEqual(len(data["proposal_digest"]), 64)

    def test_competing_verification_candidates_omit_gate_and_record_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _init_git_repo(root, "https://github.com/acme/multi-cmd.git")
            (root / "package.json").write_text(
                json.dumps({
                    "name": "multi-cmd",
                    "scripts": {"test": "vitest run", "lint": "eslint ."},
                }),
                encoding="utf-8",
            )

            data = ip.build_proposal(root)
            self.assertEqual(ip.validate_proposal(data), [])
            conflict_ids = [c["id"] for c in data["conflicts"]]
            self.assertIn("competing-verification-candidates", conflict_ids)
            conflict = next(c for c in data["conflicts"] if c["id"] == "competing-verification-candidates")
            self.assertEqual(conflict["evidence"], ["package.json"])

            text = data["overlay"]["text"]
            self.assertNotIn("- Gate:", text)
            self.assertIn("## Verification\n\n- Fast loop: `npm test`", text)

        # Two competing task-runner targets with no fast-loop candidate omit Verification completely.
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "Makefile").write_text("test:\n\t@true\nlint:\n\t@true\n", encoding="utf-8")
            data = ip.build_proposal(root)
            self.assertEqual(ip.validate_proposal(data), [])
            conflict_ids = [c["id"] for c in data["conflicts"]]
            self.assertIn("competing-verification-candidates", conflict_ids)
            self.assertEqual(data["status"], "no-overlay-needed")
            self.assertIsNone(data["overlay"])

    def test_gitea_and_outside_gate_benchmark_rendering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _init_git_repo(root, "https://git.internal.example/team/svc.git")
            agents_dir = root / ".agents"
            agents_dir.mkdir()
            (agents_dir / "workflow.md").write_text(
                "## Tracker\n\n- Forge: Gitea (team/svc)\n",
                encoding="utf-8",
            )
            (root / "Cargo.toml").write_text('[package]\nname = "svc"\nversion = "0.1.0"\n', encoding="utf-8")
            wf_dir = root / ".gitea" / "workflows"
            wf_dir.mkdir(parents=True)
            (wf_dir / "bench.yml").write_text("steps:\n  - run: cargo bench\n", encoding="utf-8")

            data = ip.build_proposal(root)
            self.assertEqual(ip.validate_proposal(data), [])
            conflict_ids = [c["id"] for c in data["conflicts"]]
            self.assertNotIn("competing-verification-candidates", conflict_ids)
            expected = (
                "## Tracker\n\n"
                "- Forge: Gitea (`https://git.internal.example/team/svc`)\n\n"
                "## Verification\n\n"
                "- Gate: `cargo test`\n"
                "- Outside gate: `cargo bench`\n"
            )
            self.assertEqual(data["overlay"]["text"], expected)

    def test_digests_change_on_overlay_byte_or_evidence_hash_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _init_git_repo(root, "https://github.com/acme/digests.git")
            (root / "package.json").write_text(
                json.dumps({"name": "digests", "scripts": {"test": "node --test"}}),
                encoding="utf-8",
            )

            base = ip.build_proposal(root)
            self.assertEqual(ip.validate_proposal(base), [])

            # Change one rendered byte in overlay.text.
            mod_overlay = json.loads(json.dumps(base))
            mod_overlay["overlay"]["text"] = mod_overlay["overlay"]["text"].replace("npm test", "npm tesT")
            d_overlay = ip.compute_digests(mod_overlay)
            self.assertNotEqual(d_overlay["overlay_sha256"], base["overlay"]["sha256"])
            self.assertNotEqual(d_overlay["proposal_digest"], base["proposal_digest"])
            # Stale sha256 fails validation.
            self.assertTrue(ip.validate_proposal(mod_overlay))

            # Change one evidence sha256.
            mod_ev = json.loads(json.dumps(base))
            old_sha = mod_ev["evidence"][0]["sha256"]
            flipped = ("0" if old_sha[0] != "0" else "1") + old_sha[1:]
            mod_ev["evidence"][0]["sha256"] = flipped
            d_ev = ip.compute_digests(mod_ev)
            self.assertEqual(d_ev["overlay_sha256"], base["overlay"]["sha256"])
            self.assertNotEqual(d_ev["proposal_digest"], base["proposal_digest"])
            # Stale proposal_digest fails validation.
            self.assertTrue(ip.validate_proposal(mod_ev))

    def test_empty_non_git_directory_no_overlay_needed_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            proc = _run_cli(root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stderr, "")
            data = json.loads(proc.stdout)
            self.assertEqual(ip.validate_proposal(data), [])
            self.assertEqual(data["status"], "no-overlay-needed")
            self.assertIsNone(data["overlay"])
            self.assertIsInstance(data["proposal_digest"], str)
            self.assertEqual(len(data["proposal_digest"]), 64)
            self.assertFalse((root / ".agents").exists())


if __name__ == "__main__":
    unittest.main()
