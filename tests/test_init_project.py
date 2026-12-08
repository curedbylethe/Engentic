import importlib.util
import json
import os
import pathlib
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from cli_test_support import run_cli
from evals import runner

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
    return run_cli(
        "init", "--root", str(root), *extra,
        python_command=(sys.executable, str(SCRIPT_PATH)),
        python_args=("--root", str(root), *extra),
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
            self.assertEqual(
                data["overlay"]["text"],
                "## Tracker\n\n- Forge: GitHub (`acme/web-app`)\n",
            )
            self.assertNotIn("## Verification", data["overlay"]["text"])
            self.assertNotIn("## Conventions", data["overlay"]["text"])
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

    def test_discovery_from_writable_runner_copy_writes_no_pycache(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            runner_scripts = base / "runner" / "scripts"
            runner_scripts.mkdir(parents=True)
            for name in ("init-project.py", "validate-workflow.py"):
                (runner_scripts / name).write_bytes(
                    (REPO_ROOT / "scripts" / name).read_bytes()
                )
            target = base / "target"
            target.mkdir()
            (target / "package.json").write_text('{"name":"ro"}', encoding="utf-8")

            env = {k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"}
            proc = subprocess.run(
                [sys.executable, str(runner_scripts / "init-project.py"), "--root", str(target)],
                capture_output=True,
                text=True,
                check=False,
                env=env,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertFalse((runner_scripts / "__pycache__").exists())
            self.assertEqual(
                sorted(os.listdir(runner_scripts)),
                ["init-project.py", "validate-workflow.py"],
            )

    def test_ci_unrecognized_commands_and_credentials_omitted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _init_git_repo(root, "https://github.com/acme/ci-redact.git")
            wf_dir = root / ".github" / "workflows"
            wf_dir.mkdir(parents=True)
            (wf_dir / "ci.yml").write_text(
                "name: CI\njobs:\n  test:\n    steps:\n"
                "      - run: curl -H 'Authorization: Bearer literal-token-999' https://example.com\n"
                "      - run: API_KEY=secret-abc-123 pytest\n"
                "      - run: cargo bench\n",
                encoding="utf-8",
            )

            proc = _run_cli(root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertNotIn("literal-token-999", proc.stdout)
            self.assertNotIn("secret-abc-123", proc.stdout)
            self.assertNotIn("curl", proc.stdout)
            self.assertNotIn("API_KEY", proc.stdout)

            data = json.loads(proc.stdout)
            self.assertEqual(ip.validate_proposal(data), [])
            ci_cmds = [v["command"] for v in data["candidates"]["verification"]]
            self.assertEqual(ci_cmds, ["cargo bench"])
            unknown_ids = [u["id"] for u in data["unknowns"]]
            self.assertIn("ci-unrecognized-steps", unknown_ids)
            if data["overlay"]:
                self.assertNotIn("literal-token-999", data["overlay"]["text"])
                self.assertNotIn("secret-abc-123", data["overlay"]["text"])

    def test_entry_budget_omits_incomplete_directory_and_refuses_incomplete_apply(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            root = base / "repo"
            root.mkdir()
            _init_git_repo(root, "https://github.com/acme/big-flat.git")
            (root / "package.json").write_text('{"name":"big-flat"}', encoding="utf-8")
            proposal = ip.build_proposal(root)
            proposal_file = base / "proposal.json"
            proposal_file.write_text(json.dumps(proposal, indent=2), encoding="utf-8")

            # Populate a subdirectory with many irrelevant entries plus a manifest.
            junk_dir = root / "junk"
            junk_dir.mkdir()
            for idx in range(25):
                (junk_dir / f"irrelevant-{idx:02d}.txt").write_text("x", encoding="utf-8")
            (junk_dir / "Cargo.toml").write_text('[package]\nname = "late"\n', encoding="utf-8")

            with mock.patch.object(ip, "MAX_SCAN_ENTRIES", 15):
                data = ip.build_proposal(root)
                self.assertEqual(ip.validate_proposal(data), [])
                unknown_ids = [u["id"] for u in data["unknowns"]]
                self.assertIn("scan-cap", unknown_ids)
                ev_paths = [e["path"] for e in data["evidence"]]
                # Incomplete junk directory is omitted deterministically; root package.json stays.
                self.assertIn("package.json", ev_paths)
                self.assertNotIn("junk/Cargo.toml", ev_paths)

                # Incomplete freshness rescan during apply must refuse with evidence-stale.
                res = ip.apply_proposal(proposal_file, root)
                self.assertEqual(res["status"], "refused")
                self.assertEqual(res["reason"], "evidence-stale")
                self.assertFalse((root / ".agents").exists())

    def test_file_growing_past_byte_limit_during_read_is_capped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            target = root / "package.json"
            target.write_text('{"name":"small"}', encoding="utf-8")

            read_sizes: list[int] = []

            class GrowingReader:
                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

                def read(self, n=-1):
                    read_sizes.append(n)
                    return b"a" * (ip.MAX_FILE_BYTES + 1)

            real_fdopen = os.fdopen

            def fake_fdopen(fd, mode="r", *args, **kwargs):
                os.close(fd)
                return GrowingReader()

            with mock.patch.object(os, "fdopen", side_effect=fake_fdopen):
                raw, ev, unknown = ip._read_bounded_file("package.json", target)

            self.assertIsNone(raw)
            self.assertIsNone(ev)
            self.assertIsNotNone(unknown)
            self.assertEqual(unknown["id"], "file-too-large")
            self.assertEqual(read_sizes, [ip.MAX_FILE_BYTES + 1])

    def test_javascript_package_manager_qualification_and_uncertainty(self):
        # Explicit supported packageManager qualifies candidates without uncertainty.
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "package.json").write_text(
                json.dumps({
                    "name": "pnpm-app",
                    "packageManager": "pnpm@9.1.0",
                    "scripts": {"test": "vitest run", "build": "vite build"},
                }),
                encoding="utf-8",
            )
            data = ip.build_proposal(root)
            self.assertEqual(ip.validate_proposal(data), [])
            cmds = [v["command"] for v in data["candidates"]["verification"]]
            self.assertEqual(cmds, ["pnpm test", "pnpm run build"])
            unknown_ids = [u["id"] for u in data["unknowns"]]
            self.assertNotIn("js-package-manager", unknown_ids)

        # Missing packageManager records js-package-manager uncertainty.
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "package.json").write_text(
                json.dumps({"name": "no-pm", "scripts": {"test": "node --test"}}),
                encoding="utf-8",
            )
            data = ip.build_proposal(root)
            self.assertEqual(ip.validate_proposal(data), [])
            unknown_ids = [u["id"] for u in data["unknowns"]]
            self.assertIn("js-package-manager", unknown_ids)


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

    def test_candidate_only_evidence_does_not_promote_verification_or_conventions(self):
        # Root package.json alongside broader CI make check: stays candidate-only, Tracker only in overlay.
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _init_git_repo(root, "https://github.com/acme/js-only.git")
            (root / "package.json").write_text(
                json.dumps({"name": "js-only", "scripts": {"test": "node --test"}}),
                encoding="utf-8",
            )
            wf_dir = root / ".github" / "workflows"
            wf_dir.mkdir(parents=True)
            (wf_dir / "ci.yml").write_text("steps:\n  - run: make check\n", encoding="utf-8")

            data = ip.build_proposal(root)
            self.assertEqual(ip.validate_proposal(data), [])
            self.assertEqual(data["status"], "proposed")
            cmds = [c["command"] for c in data["candidates"]["verification"]]
            self.assertIn("npm test", cmds)
            self.assertIn("make check", cmds)
            text = data["overlay"]["text"]
            self.assertEqual(text, "## Tracker\n\n- Forge: GitHub (`acme/js-only`)\n")
            self.assertFalse(text.startswith("# "))
            self.assertNotIn("\r", text)
            self.assertTrue(text.endswith("\n"))
            self.assertFalse(text.endswith("\n\n"))
            for forbidden in (
                "## Verification",
                "- Gate:",
                "- Fast loop:",
                "- Outside gate:",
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

    def test_negated_convention_prose_does_not_render_conventions_policy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _init_git_repo(root, "https://github.com/acme/negated-rules.git")
            (root / "AGENTS.md").write_text(
                "Never use feat/ or Conventional Commits in this repository.\n",
                encoding="utf-8",
            )

            data = ip.build_proposal(root)
            self.assertEqual(ip.validate_proposal(data), [])
            self.assertEqual(
                [p["prefix"] for p in data["candidates"]["branch_prefixes"]],
                ["feat/"],
            )
            self.assertEqual(
                data["candidates"]["commit_style"]["value"],
                "Conventional Commits",
            )
            text = data["overlay"]["text"]
            self.assertEqual(text, "## Tracker\n\n- Forge: GitHub (`acme/negated-rules`)\n")
            self.assertNotIn("## Conventions", text)
            self.assertNotIn("- Branch prefixes:", text)
            self.assertNotIn("- Commit style:", text)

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

    def test_multiple_verification_candidates_remain_candidates_without_gate(self):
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
            cmds = [c["command"] for c in data["candidates"]["verification"]]
            self.assertEqual(cmds, ["npm test", "npm run lint"])

            text = data["overlay"]["text"]
            self.assertEqual(text, "## Tracker\n\n- Forge: GitHub (`acme/multi-cmd`)\n")
            self.assertNotIn("## Verification", text)

        # Non-git repo with only task-runner targets produces no-overlay-needed.
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "Makefile").write_text("test:\n\t@true\nlint:\n\t@true\n", encoding="utf-8")
            data = ip.build_proposal(root)
            self.assertEqual(ip.validate_proposal(data), [])
            self.assertEqual(data["status"], "no-overlay-needed")
            self.assertIsNone(data["overlay"])

    def test_gitea_tracker_rendering_keeps_benchmarks_as_candidates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _init_git_repo(root, "https://git.internal.example/team/svc.git")
            agents_dir = root / ".agents"
            agents_dir.mkdir()
            (agents_dir / "workflow.md").write_text(
                "## Tracker\n\n- Forge: Gitea (team/svc)\n",
                encoding="utf-8",
            )
            (root / "Cargo.toml").write_text(
                '[package]\nname = "svc"\nversion = "0.1.0"\n\n[[bench]]\nname = "perf"\n',
                encoding="utf-8",
            )
            wf_dir = root / ".gitea" / "workflows"
            wf_dir.mkdir(parents=True)
            (wf_dir / "bench.yml").write_text("steps:\n  - run: cargo bench\n", encoding="utf-8")

            data = ip.build_proposal(root)
            self.assertEqual(ip.validate_proposal(data), [])
            cmds = [c["command"] for c in data["candidates"]["verification"]]
            self.assertIn("cargo test", cmds)
            self.assertIn("cargo bench", cmds)
            self.assertEqual(
                data["overlay"]["text"],
                "## Tracker\n\n- Forge: Gitea (`https://git.internal.example/team/svc`)\n",
            )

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
            mod_overlay["overlay"]["text"] = mod_overlay["overlay"]["text"].replace("GitHub", "GitHuB")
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

    def test_nested_manifest_and_text_only_ci_do_not_become_root_gate(self):
        # Nested manifest only: candidate stays in proposal, no root Gate or Fast loop.
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _init_git_repo(root, "https://github.com/acme/nested-only.git")
            pkg_dir = root / "packages" / "web"
            pkg_dir.mkdir(parents=True)
            (pkg_dir / "package.json").write_text(
                json.dumps({"name": "web", "scripts": {"test": "vitest run"}}),
                encoding="utf-8",
            )

            data = ip.build_proposal(root)
            self.assertEqual(ip.validate_proposal(data), [])
            self.assertEqual(
                [c["source"] for c in data["candidates"]["verification"]],
                ["packages/web/package.json:scripts.test"],
            )
            text = data["overlay"]["text"]
            self.assertEqual(text, "## Tracker\n\n- Forge: GitHub (`acme/nested-only`)\n")
            self.assertNotIn("## Verification", text)
            self.assertNotIn("- Gate:", text)
            self.assertNotIn("- Fast loop:", text)

        # Text-only CI workflow with inline command + multiline step: stays candidate only.
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _init_git_repo(root, "https://github.com/acme/ci-only.git")
            wf_dir = root / ".github" / "workflows"
            wf_dir.mkdir(parents=True)
            (wf_dir / "ci.yml").write_text(
                "name: CI\njobs:\n  test:\n    steps:\n"
                "      - run: make test\n"
                "      - run: |\n"
                "          pytest -q\n",
                encoding="utf-8",
            )

            data = ip.build_proposal(root)
            self.assertEqual(ip.validate_proposal(data), [])
            self.assertEqual(
                [c["command"] for c in data["candidates"]["verification"]],
                ["make test"],
            )
            text = data["overlay"]["text"]
            self.assertEqual(text, "## Tracker\n\n- Forge: GitHub (`acme/ci-only`)\n")
            self.assertNotIn("## Verification", text)
            self.assertNotIn("- Gate:", text)

        # Nested directory with a colon in its name must not fool root-scope detection.
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _init_git_repo(root, "https://github.com/acme/colon-dir.git")
            colon_dir = root / "package:v2"
            colon_dir.mkdir()
            (colon_dir / "package.json").write_text(
                json.dumps({"name": "v2", "scripts": {"test": "vitest run"}}),
                encoding="utf-8",
            )

            data = ip.build_proposal(root)
            self.assertEqual(ip.validate_proposal(data), [])
            self.assertEqual(
                [c["source"] for c in data["candidates"]["verification"]],
                ["package:v2/package.json:scripts.test"],
            )
            text = data["overlay"]["text"]
            self.assertEqual(text, "## Tracker\n\n- Forge: GitHub (`acme/colon-dir`)\n")
            self.assertNotIn("## Verification", text)
            self.assertNotIn("- Gate:", text)

        # CI benchmark with working-directory stays a candidate and is not promoted to Outside gate.
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _init_git_repo(root, "https://github.com/acme/ci-bench.git")
            wf_dir = root / ".github" / "workflows"
            wf_dir.mkdir(parents=True)
            (wf_dir / "bench.yml").write_text(
                "name: Bench\njobs:\n  bench:\n    defaults:\n      run:\n"
                "        working-directory: crates/bench\n"
                "    steps:\n"
                "      - run: cargo bench\n",
                encoding="utf-8",
            )

            data = ip.build_proposal(root)
            self.assertEqual(ip.validate_proposal(data), [])
            self.assertEqual(
                [c["command"] for c in data["candidates"]["verification"]],
                ["cargo bench"],
            )
            text = data["overlay"]["text"]
            self.assertEqual(text, "## Tracker\n\n- Forge: GitHub (`acme/ci-bench`)\n")
            self.assertNotIn("## Verification", text)
            self.assertNotIn("- Outside gate:", text)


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

    def test_prepare_rejects_invalid_flag_combinations(self):
        cases = (
            ("--prepare", "proposal.json"),
            ("--overlay-file", "overlay.md"),
            ("--apply", "proposal.json", "--prepare", "proposal.json", "--overlay-file", "overlay.md"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            for args in cases:
                with self.subTest(args=args):
                    result = _run_cli(pathlib.Path(tmp), *args)
                    self.assertEqual(result.returncode, 2, result.stderr)

    def test_prepare_preserves_evidence_and_applies_exact_reviewed_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            root = base / "repo"
            root.mkdir()
            _init_git_repo(root, "https://github.com/acme/demo.git")
            (root / "package.json").write_text('{"name":"demo"}', encoding="utf-8")
            original = ip.build_proposal(root)
            proposal = base / "original.json"
            proposal.write_text(json.dumps(original), encoding="utf-8")
            overlay = base / "overlay.md"
            overlay.write_text("## Verification\n\n- Gate: make check\n", encoding="utf-8")
            prepared = _run_cli(root, "--prepare", str(proposal), "--overlay-file", str(overlay))
            self.assertEqual(prepared.returncode, 0, prepared.stderr)
            data = json.loads(prepared.stdout)
            self.assertEqual(data["identity"], original["identity"])
            self.assertEqual(data["evidence"], original["evidence"])
            self.assertEqual(data["overlay"]["text"], overlay.read_text())
            self.assertEqual(ip.validate_proposal(data), [])
            self.assertFalse((root / ".agents").exists())
            out = base / "prepared.json"
            out.write_text(prepared.stdout, encoding="utf-8")
            applied = _run_cli(root, "--apply", str(out))
            self.assertEqual(applied.returncode, 0, applied.stdout + applied.stderr)
            self.assertEqual((root / ".agents/workflow.md").read_bytes(), overlay.read_bytes())
            self.assertEqual(json.loads(_run_cli(root, "--apply", str(out)).stdout)["reason"], "overlay-exists")
            self.assertEqual((root / ".agents/workflow.md").read_bytes(), overlay.read_bytes())

    def test_prepare_refuses_tampered_original(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            original = ip.build_proposal(base)
            original["facts"]["has_overlay"] = not original["facts"]["has_overlay"]
            proposal = base / "original.json"
            proposal.write_text(json.dumps(original), encoding="utf-8")
            overlay = base / "overlay.md"
            overlay.write_text("## Verification\n\n- Gate: make check\n", encoding="utf-8")
            prepared = _run_cli(base, "--prepare", str(proposal), "--overlay-file", str(overlay))
            self.assertNotEqual(prepared.returncode, 0)
            self.assertIn("proposal_digest", prepared.stderr)
            self.assertFalse((base / ".agents").exists())

    def test_prepare_rejects_bad_overlay_and_original_overlay_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            _init_git_repo(base, "https://github.com/acme/demo.git")
            original = ip.build_proposal(base)
            proposal = base / "original.json"
            overlay = base / "overlay.md"
            overlay.write_text("## Verification\n", encoding="utf-8")
            original["overlay"]["sha256"] = "0" * 64
            proposal.write_text(json.dumps(original), encoding="utf-8")
            rejected = _run_cli(base, "--prepare", str(proposal), "--overlay-file", str(overlay))
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("overlay.sha256", rejected.stderr)
            original = ip.build_proposal(base)
            proposal.write_text(json.dumps(original), encoding="utf-8")
            for invalid in (b"", b"no newline", b"\xff"):
                overlay.write_bytes(invalid)
                rejected = _run_cli(base, "--prepare", str(proposal), "--overlay-file", str(overlay))
                self.assertNotEqual(rejected.returncode, 0)
                self.assertFalse((base / ".agents").exists())

    def test_prepare_no_overlay_and_stale_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            root = base / "repo"
            root.mkdir()
            _init_git_repo(root)
            manifest = root / "package.json"
            manifest.write_text('{"name":"before"}', encoding="utf-8")
            original = ip.build_proposal(root)
            self.assertEqual(original["status"], "no-overlay-needed")
            proposal = base / "original.json"
            proposal.write_text(json.dumps(original), encoding="utf-8")
            overlay = base / "overlay.md"
            overlay.write_text("## Verification\n\n- Gate: make check\n", encoding="utf-8")
            manifest.write_text('{"name":"after"}', encoding="utf-8")
            prepared = _run_cli(root, "--prepare", str(proposal), "--overlay-file", str(overlay))
            self.assertEqual(prepared.returncode, 0, prepared.stderr)
            data = json.loads(prepared.stdout)
            self.assertEqual(data["status"], "proposed")
            self.assertEqual(data["evidence"], original["evidence"])
            out = base / "prepared.json"
            out.write_text(prepared.stdout, encoding="utf-8")
            refused = _run_cli(root, "--apply", str(out))
            self.assertEqual(json.loads(refused.stdout)["reason"], "evidence-stale")
            self.assertFalse((root / ".agents").exists())


class TestInitProjectApply(unittest.TestCase):
    def _make_proposed_repo(self, base: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path, dict]:
        root = base / "repo"
        root.mkdir()
        _init_git_repo(root, "https://github.com/acme/demo-app.git")
        (root / "package.json").write_text(
            json.dumps({"name": "demo-app", "scripts": {"test": "node --test"}}),
            encoding="utf-8",
        )
        proposal = ip.build_proposal(root)
        self.assertEqual(proposal["status"], "proposed")
        proposal_file = base / "proposal.json"
        proposal_file.write_text(json.dumps(proposal, indent=2), encoding="utf-8")
        return root, proposal_file, proposal

    def test_apply_refuses_undecodable_proposal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, proposal_file, _ = self._make_proposed_repo(pathlib.Path(tmp))
            proposal_file.write_bytes(b"\xff")

            proc = _run_cli(root, "--apply", str(proposal_file))
            self.assertEqual(proc.returncode, 1)
            self.assertEqual(proc.stderr, "")
            self.assertEqual(json.loads(proc.stdout)["reason"], "parse-error")
            self.assertFalse((root / ".agents").exists())

    def test_apply_refuses_evidence_that_now_exceeds_size_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, proposal_file, _ = self._make_proposed_repo(pathlib.Path(tmp))
            with (root / "package.json").open("ab") as evidence:
                evidence.truncate(ip.MAX_FILE_BYTES + 1)

            with mock.patch.object(ip.os, "open", wraps=os.open) as open_file:
                result = ip.apply_proposal(proposal_file, root)
            self.assertEqual(result["status"], "refused")
            self.assertEqual(result["reason"], "evidence-stale")
            open_file.assert_not_called()
            self.assertFalse((root / ".agents").exists())

    def test_apply_refuses_same_evidence_and_remote_in_a_different_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            root, proposal_file, proposal = self._make_proposed_repo(base)
            moved = root.rename(base / "moved")
            moved_proposal = ip.build_proposal(moved)
            self.assertEqual(moved_proposal["evidence"], proposal["evidence"])
            self.assertNotEqual(moved_proposal["identity"]["checkout_id"], proposal["identity"]["checkout_id"])

            proc = _run_cli(moved, "--apply", str(proposal_file))
            self.assertEqual(proc.returncode, 1)
            self.assertEqual(proc.stderr, "")
            self.assertEqual(json.loads(proc.stdout)["reason"], "identity-mismatch")
            self.assertFalse((moved / ".agents").exists())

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

    def test_second_apply_refuses_overlay_exists_and_preserves_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            root, proposal_file, proposal = self._make_proposed_repo(base)

            first = _run_cli(root, "--apply", str(proposal_file))
            self.assertEqual(first.returncode, 0, first.stderr)
            dest = root / ".agents" / "workflow.md"
            original_bytes = dest.read_bytes()

            second = _run_cli(root, "--apply", str(proposal_file))
            self.assertEqual(second.returncode, 1)
            res = json.loads(second.stdout)
            self.assertEqual(res["mode"], "apply")
            self.assertEqual(res["status"], "refused")
            self.assertEqual(res["reason"], "overlay-exists")
            self.assertEqual(res["path"], ".agents/workflow.md")
            self.assertEqual(dest.read_bytes(), original_bytes)
            self.assertEqual(sorted(os.listdir(root / ".agents")), ["workflow.md"])

    def test_refuse_parse_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            root, _, _ = self._make_proposed_repo(base)

            # Missing proposal file.
            proc_missing = _run_cli(root, "--apply", str(base / "nope.json"))
            self.assertEqual(proc_missing.returncode, 1)
            res_missing = json.loads(proc_missing.stdout)
            self.assertEqual(res_missing["status"], "refused")
            self.assertEqual(res_missing["reason"], "parse-error")

            # Invalid JSON.
            bad_json = base / "bad.json"
            bad_json.write_text("{not-json", encoding="utf-8")
            res_bad = ip.apply_proposal(bad_json, root)
            self.assertEqual(res_bad["status"], "refused")
            self.assertEqual(res_bad["reason"], "parse-error")

            # Non-object JSON.
            list_json = base / "list.json"
            list_json.write_text("[1, 2, 3]", encoding="utf-8")
            res_list = ip.apply_proposal(list_json, root)
            self.assertEqual(res_list["status"], "refused")
            self.assertEqual(res_list["reason"], "parse-error")
            self.assertFalse((root / ".agents").exists())

    def test_refuse_schema_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            root, proposal_file, proposal = self._make_proposed_repo(base)

            bad = json.loads(json.dumps(proposal))
            bad["schema_version"] = 2
            proposal_file.write_text(json.dumps(bad), encoding="utf-8")

            proc = _run_cli(root, "--apply", str(proposal_file))
            self.assertEqual(proc.returncode, 1)
            res = json.loads(proc.stdout)
            self.assertEqual(res["status"], "refused")
            self.assertEqual(res["reason"], "schema-mismatch")
            self.assertFalse((root / ".agents").exists())

            # Unhashable enum values (array / object) must refuse as JSON, never raise TypeError.
            unhashable_cases = [
                ("status", []),
                ("status", {"nested": True}),
                (("identity", "forge"), []),
                (("identity", "forge"), {"kind": "github"}),
                (("facts", "ecosystems", 0, "language"), []),
                (("facts", "ecosystems", 0, "language"), {"lang": "javascript"}),
            ]
            for path_spec, bad_val in unhashable_cases:
                mutated = json.loads(json.dumps(proposal))
                if isinstance(path_spec, str):
                    mutated[path_spec] = bad_val
                else:
                    cursor = mutated
                    for key in path_spec[:-1]:
                        cursor = cursor[key]
                    cursor[path_spec[-1]] = bad_val
                proposal_file.write_text(json.dumps(mutated), encoding="utf-8")
                proc_bad = _run_cli(root, "--apply", str(proposal_file))
                self.assertEqual(proc_bad.returncode, 1)
                self.assertEqual(proc_bad.stderr, "")
                res_bad = json.loads(proc_bad.stdout)
                self.assertEqual(res_bad["status"], "refused")
                self.assertEqual(res_bad["reason"], "schema-mismatch")

            # Unpaired Unicode surrogate in overlay.text must refuse schema-mismatch as JSON.
            surrogate_doc = json.loads(json.dumps(proposal))
            surrogate_doc["overlay"]["text"] = "## Tracker\n\n- Forge: \ud800\n"
            proposal_file.write_text(
                json.dumps(surrogate_doc, ensure_ascii=True),
                encoding="utf-8",
            )
            proc_surrogate = _run_cli(root, "--apply", str(proposal_file))
            self.assertEqual(proc_surrogate.returncode, 1)
            self.assertEqual(proc_surrogate.stderr, "")
            res_surrogate = json.loads(proc_surrogate.stdout)
            self.assertEqual(res_surrogate["status"], "refused")
            self.assertEqual(res_surrogate["reason"], "schema-mismatch")
            self.assertFalse((root / ".agents").exists())

    def test_refuse_digest_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            root, proposal_file, proposal = self._make_proposed_repo(base)

            # Mutated overlay.text (overlay.sha256 mismatch).
            mod_text = json.loads(json.dumps(proposal))
            mod_text["overlay"]["text"] = mod_text["overlay"]["text"].replace("GitHub", "GitHuB")
            proposal_file.write_text(json.dumps(mod_text), encoding="utf-8")
            res1 = ip.apply_proposal(proposal_file, root)
            self.assertEqual(res1["status"], "refused")
            self.assertEqual(res1["reason"], "digest-mismatch")

            # Mutated proposal_digest.
            mod_digest = json.loads(json.dumps(proposal))
            old = mod_digest["proposal_digest"]
            mod_digest["proposal_digest"] = ("0" if old[0] != "0" else "1") + old[1:]
            proposal_file.write_text(json.dumps(mod_digest), encoding="utf-8")
            res2 = ip.apply_proposal(proposal_file, root)
            self.assertEqual(res2["status"], "refused")
            self.assertEqual(res2["reason"], "digest-mismatch")
            self.assertFalse((root / ".agents").exists())

    def test_refuse_evidence_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            root, proposal_file, proposal = self._make_proposed_repo(base)

            # Adding a new allowlisted evidence file (e.g. root Makefile) makes the proposal stale.
            (root / "Makefile").write_text("test:\n\t@true\n", encoding="utf-8")
            res_added = ip.apply_proposal(proposal_file, root)
            self.assertEqual(res_added["status"], "refused")
            self.assertEqual(res_added["reason"], "evidence-stale")
            (root / "Makefile").unlink()

            # Modified evidence file.
            (root / "package.json").write_text('{"name": "changed"}', encoding="utf-8")
            res_mod = ip.apply_proposal(proposal_file, root)
            self.assertEqual(res_mod["status"], "refused")
            self.assertEqual(res_mod["reason"], "evidence-stale")

            # Deleted evidence file.
            (root / "package.json").unlink()
            res_del = ip.apply_proposal(proposal_file, root)
            self.assertEqual(res_del["status"], "refused")
            self.assertEqual(res_del["reason"], "evidence-stale")

            # Symlinked evidence file.
            outside = base / "outside.json"
            outside.write_text(
                json.dumps({"name": "demo-app", "scripts": {"test": "node --test"}}),
                encoding="utf-8",
            )
            os.symlink(outside, root / "package.json")
            res_sym = ip.apply_proposal(proposal_file, root)
            self.assertEqual(res_sym["status"], "refused")
            self.assertEqual(res_sym["reason"], "evidence-stale")

            # Traversal path in evidence with recomputed proposal_digest.
            bad_path = json.loads(json.dumps(proposal))
            bad_path["evidence"][0]["path"] = "../outside.json"
            bad_path["proposal_digest"] = ip.compute_digests(bad_path)["proposal_digest"]
            proposal_file.write_text(json.dumps(bad_path), encoding="utf-8")
            res_trav = ip.apply_proposal(proposal_file, root)
            self.assertEqual(res_trav["status"], "refused")
            self.assertEqual(res_trav["reason"], "evidence-stale")

            # Absolute path in evidence with recomputed proposal_digest.
            abs_path = json.loads(json.dumps(proposal))
            abs_path["evidence"][0]["path"] = str(outside)
            abs_path["proposal_digest"] = ip.compute_digests(abs_path)["proposal_digest"]
            proposal_file.write_text(json.dumps(abs_path), encoding="utf-8")
            res_abs = ip.apply_proposal(proposal_file, root)
            self.assertEqual(res_abs["status"], "refused")
            self.assertEqual(res_abs["reason"], "evidence-stale")

            # Embedded NUL in evidence path must refuse evidence-stale as JSON at CLI boundary.
            nul_path = json.loads(json.dumps(proposal))
            nul_path["evidence"][0]["path"] = "package.json\x00"
            nul_path["proposal_digest"] = ip.compute_digests(nul_path)["proposal_digest"]
            proposal_file.write_text(json.dumps(nul_path), encoding="utf-8")
            proc_nul = _run_cli(root, "--apply", str(proposal_file))
            self.assertEqual(proc_nul.returncode, 1)
            self.assertEqual(proc_nul.stderr, "")
            res_nul = json.loads(proc_nul.stdout)
            self.assertEqual(res_nul["status"], "refused")
            self.assertEqual(res_nul["reason"], "evidence-stale")
            self.assertFalse((root / ".agents").exists())

    def test_refuse_identity_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            root, proposal_file, _ = self._make_proposed_repo(base)

            _git(root, "remote", "set-url", "origin", "https://github.com/acme/other-repo.git")
            proc = _run_cli(root, "--apply", str(proposal_file))
            self.assertEqual(proc.returncode, 1)
            res = json.loads(proc.stdout)
            self.assertEqual(res["status"], "refused")
            self.assertEqual(res["reason"], "identity-mismatch")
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
            res_file = ip.apply_proposal(proposal_file, root)
            self.assertEqual(res_file["status"], "refused")
            self.assertEqual(res_file["reason"], "unsafe-path")

    def test_refuse_non_writable_destination_returns_json(self):
        # Mocked PermissionError on temp-file creation works regardless of uid.
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            root, proposal_file, _ = self._make_proposed_repo(base)
            (root / ".agents").mkdir()
            real_open = os.open

            def deny_temp_open(path, flags, *args, **kwargs):
                if isinstance(path, str) and path.startswith(".workflow.md.tmp."):
                    raise PermissionError("read-only .agents")
                return real_open(path, flags, *args, **kwargs)

            with mock.patch.object(os, "open", side_effect=deny_temp_open):
                res = ip.apply_proposal(proposal_file, root)

            self.assertEqual(res["mode"], "apply")
            self.assertEqual(res["status"], "refused")
            self.assertEqual(res["reason"], "unsafe-path")
            self.assertEqual(os.listdir(root / ".agents"), [])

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

    def test_refuse_destination_created_race_and_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            root, proposal_file, _ = self._make_proposed_repo(base)
            dest = root / ".agents" / "workflow.md"
            real_link = os.link

            def racing_link(src, dst, *, src_dir_fd=None, dst_dir_fd=None):
                self.assertIsNotNone(src_dir_fd)
                self.assertEqual(src_dir_fd, dst_dir_fd)
                # Simulate another process creating the destination after the existence check.
                dest.write_text("# Concurrent winner\n", encoding="utf-8")
                return real_link(src, dst, src_dir_fd=src_dir_fd, dst_dir_fd=dst_dir_fd)

            with mock.patch.object(os, "link", side_effect=racing_link):
                res = ip.apply_proposal(proposal_file, root)

            self.assertEqual(res["status"], "refused")
            self.assertEqual(res["reason"], "destination-created")
            self.assertEqual(dest.read_text(encoding="utf-8"), "# Concurrent winner\n")
            # Temp file removed; only the competing destination remains.
            self.assertEqual(sorted(os.listdir(root / ".agents")), ["workflow.md"])

        # Verify failed apply cleans up its temp file via dir_fd and does not rmdir
        # a replacement .agents directory created by another process.
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            root, proposal_file, _ = self._make_proposed_repo(base)
            agents_dir = root / ".agents"
            moved_dir = base / "moved-created-agents"

            def replace_dir_and_fail(src, dst, *, src_dir_fd=None, dst_dir_fd=None):
                os.rename(agents_dir, moved_dir)
                agents_dir.mkdir()
                raise FileExistsError("race")

            with mock.patch.object(os, "link", side_effect=replace_dir_and_fail):
                res = ip.apply_proposal(proposal_file, root)
            self.assertEqual(res["status"], "refused")
            self.assertEqual(res["reason"], "destination-created")
            # Temp file removed from original moved directory; replacement .agents stays intact.
            self.assertEqual(os.listdir(moved_dir), [])
            self.assertTrue(agents_dir.is_dir())
            self.assertEqual(os.listdir(agents_dir), [])

    def test_apply_binds_writes_to_validated_parent_dir_fd_across_rename_swap(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            root, proposal_file, _ = self._make_proposed_repo(base)
            agents_dir = root / ".agents"
            agents_dir.mkdir()
            moved_dir = base / "moved-agents"
            outside_dir = base / "outside-target"
            outside_dir.mkdir()

            real_link = os.link

            def swap_parent_during_link(src, dst, *, src_dir_fd=None, dst_dir_fd=None):
                self.assertIsNotNone(src_dir_fd)
                self.assertEqual(src_dir_fd, dst_dir_fd)
                # Concurrently swap .agents to a symlink pointing outside the repository
                # during publication so the post-link check must detect movement and clean up.
                real_link(src, dst, src_dir_fd=src_dir_fd, dst_dir_fd=dst_dir_fd)
                os.rename(agents_dir, moved_dir)
                os.symlink(outside_dir, agents_dir)

            with mock.patch.object(os, "link", side_effect=swap_parent_during_link):
                res = ip.apply_proposal(proposal_file, root)

            self.assertEqual(res["status"], "refused")
            self.assertEqual(res["reason"], "unsafe-path")
            # Neither the symlink target nor the moved original directory has a stray overlay or temp file.
            self.assertEqual(os.listdir(outside_dir), [])
            self.assertEqual(os.listdir(moved_dir), [])

    def test_refuse_no_overlay(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            root = base / "empty"
            root.mkdir()
            proposal = ip.build_proposal(root)
            self.assertEqual(proposal["status"], "no-overlay-needed")
            proposal_file = base / "no-overlay.json"
            proposal_file.write_text(json.dumps(proposal, indent=2), encoding="utf-8")

            proc = _run_cli(root, "--apply", str(proposal_file))
            self.assertEqual(proc.returncode, 1)
            res = json.loads(proc.stdout)
            self.assertEqual(res["status"], "refused")
            self.assertEqual(res["reason"], "no-overlay")
            self.assertIsNone(res["overlay_sha256"])
            self.assertFalse((root / ".agents").exists())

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

            proposal = ip.build_proposal(wt_dir)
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
            res_other_wt = ip.apply_proposal(proposal_file, wt_dir2)
            self.assertEqual(res_other_wt["status"], "refused")
            self.assertEqual(res_other_wt["reason"], "identity-mismatch")
            self.assertFalse((wt_dir2 / ".agents").exists())

            # Changing the remote on the same worktree also refuses identity-mismatch.
            _git(wt_dir2, "remote", "set-url", "origin", "https://github.com/acme/renamed.git")
            res_mismatch = ip.apply_proposal(proposal_file, wt_dir2)
            self.assertEqual(res_mismatch["status"], "refused")
            self.assertEqual(res_mismatch["reason"], "identity-mismatch")
            self.assertFalse((wt_dir2 / ".agents").exists())


if __name__ == "__main__":
    unittest.main()
