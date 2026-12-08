"""Capture Python CLI reference results from synthetic fixtures as JSON."""

import base64
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

from cli_test_support import PYTHON_HOOK, REPO, run_cli

RESOLVE_CASES = {
    "resolve-https": ("https://github.com/acme/demo.git", "#7"),
    "resolve-ssh": ("git@github.com:acme/demo.git", "acme/demo#7"),
    "resolve-url": ("ssh://git@github.com/acme/demo.git", "https://github.com/acme/demo/issues/7"),
    "resolve-foreign": ("git@github.com:acme/demo.git", "another/demo#7"),
}
CASES = (
    "version", "plan", "skills", *RESOLVE_CASES, "init-proposal", "init-apply",
    "session-refusal", "hook", "harness-audit", "session-extract",
)


def write(root, relative, content):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def snapshot(root):
    files = {}
    for path in root.rglob("*"):
        relative = path.relative_to(root)
        if ".git" in relative.parts:
            continue
        if path.is_symlink():
            files[relative.as_posix()] = {"link": os.readlink(path)}
        elif path.is_file():
            files[relative.as_posix()] = {"base64": base64.b64encode(path.read_bytes()).decode("ascii")}
    return files


def capture_case(name, root, *, baseline=True):
    root.mkdir()
    home = root / "home"
    home.mkdir()
    env = {
        **os.environ,
        "HOME": str(home),
        "CODEX_HOME": str(home / ".codex"),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_DATA_HOME": str(home / ".local/share"),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "XDG_STATE_HOME": str(home / ".local/state"),
    }

    def git(*args):
        commit_date = "2020-01-01T00:00:00Z"
        git_env = {**env, "GIT_AUTHOR_DATE": commit_date, "GIT_COMMITTER_DATE": commit_date}
        subprocess.run(("git", *args), cwd=root, env=git_env, check=True, capture_output=True)

    def inputs():
        if name == "version":
            return ("--version",), {}
        if name == "plan":
            write(root, "plan/README.md",
                  "Repo: git@github.com:acme/demo.git\nIssue: #7\nGaps: none\nOpen questions: none\n")
            headings = (
                "Scope", "Acceptance criteria covered", "Dependencies", "Gaps resolved here",
                "Context", "Verification", "What the agent must not do", "Definition of done",
                "Open questions carried",
            )
            write(root, "plan/STAGE-01-demo.md", "# Stage 01\nrequires: none\n" +
                  "".join(f"\n## {heading}\nNone.\n" for heading in headings))
            return ("validate", "check-plan", "plan"), {}
        if name == "skills":
            write(root, "skills/demo/SKILL.md",
                  "---\nname: demo\ndescription: Check a synthetic skill.\n---\n\n# Demo\n")
            return ("validate", "check-skills", "skills"), {}
        if name in RESOLVE_CASES:
            remote, issue = RESOLVE_CASES[name]
            git("init", "-q")
            git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                "commit", "--allow-empty", "-qm", "Fixture")
            return ("validate", "resolve-plan", "--remote", remote, "--issue", issue,
                    "--repo-root", ".", "--plan-root", "plans"), {}
        if name.startswith("init-"):
            git("init", "-q")
            git("remote", "add", "origin", "https://github.com/acme/demo.git")
            write(root, "README.md", "# Demo\n")
            write(root, "package.json", '{"name":"demo","scripts":{"test":"node --test"}}\n')
            if name == "init-proposal":
                return ("init", "--root", "."), {}
            proposed = run_cli("init", "--root", ".", baseline=baseline, cwd=root, env=env, check=True)
            write(root, "proposal.json", proposed.stdout)
            return ("init", "--root", ".", "--apply", "proposal.json"), {}
        if name.startswith("session-"):
            write(root, "session.jsonl", '{"type":"user","text":"Run /plan-from-issue"}\n')
            args = ("extract", "session.jsonl", "--output", "digest.json")
            if name == "session-extract":
                args += ("--allow-outside-staging",)
            return ("session", *args), {
                "python_command": (sys.executable, str(REPO / "scripts/extract-session-signals.py")),
                "python_args": args,
            }
        if name == "hook":
            payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": "git push --force"}})
            return ("hook", "one-way-door", "--decision", "deny"), {
                "python_command": PYTHON_HOOK,
                "python_args": ("--decision", "deny"),
                "input": payload,
            }
        if name == "harness-audit":
            write(home, ".claude/settings.json", '{"permissions":{"deny":["Bash(git push --force:*)"]}}\n')
            write(home, ".codex/config.toml", 'approval_policy = "on-request"\n')
            write(home, ".config/opencode/opencode.jsonc", '{ // fixture\n "permission": {"bash": "ask"}\n}\n')
            return ("audit", "--home", str(home), "--json"), {}
        raise ValueError(f"Unknown fixture: {name}")

    args, kwargs = inputs()
    before = snapshot(root)
    result = run_cli(*args, baseline=baseline, cwd=root, env=env, **kwargs)
    after = snapshot(root)
    return {
        "fixture_root": str(root),
        "checkout": str(REPO),
        "exit_code": result.returncode,
        "stdout": result.stdout,
        "stderr": result.stderr,
        "files": {
            path: after.get(path)
            for path in sorted(before.keys() | after.keys())
            if before.get(path) != after.get(path)
        },
    }


def main():
    with tempfile.TemporaryDirectory(prefix="agent-kit-goldens-") as temp:
        root = pathlib.Path(temp).resolve() / "fixture"
        results = {}
        for name in CASES:
            results[name] = capture_case(name, root)
            shutil.rmtree(root)
        print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
