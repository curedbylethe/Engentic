"""Bounded command map for agent-kit. Native help/version; thin subprocess delegation."""

import argparse
import pathlib
import subprocess
import sys

# subcommand -> (script relative to scripts/, argv prefix inserted before forwarded args)
DELEGATES = {
    "install": ("install.py", []),
    "uninstall": ("install.py", ["--uninstall"]),
    "rollback": ("install.py", ["--rollback"]),
    "doctor": ("install.py", ["--doctor"]),
    "audit": ("audit-harness.py", []),
    "validate": ("validate-workflow.py", []),
    "init": ("init-project.py", []),
}


def _read_version(repo_root: pathlib.Path) -> str:
    try:
        return (repo_root / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        raise SystemExit("agent-kit: cannot read VERSION at repo root")


def _build_parser(version: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agent-kit", description="agent-kit command line interface.")
    parser.add_argument("--version", action="version", version=version)
    parser.add_argument("command", choices=DELEGATES, help="Operation to delegate")
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    repo_root = pathlib.Path(__file__).resolve().parent.parent
    if not (repo_root / "scripts" / "install.py").is_file():
        print("agent-kit: cannot locate scripts/install.py at repo root", file=sys.stderr)
        return 1

    # Forward every subcommand verbatim so delegated --help and flags are not
    # reinterpreted by the parent parser.
    if argv and argv[0] in DELEGATES:
        script, prefix = DELEGATES[argv[0]]
        argv_out = [sys.executable, str(repo_root / "scripts" / script), *prefix, *argv[1:]]
        return subprocess.run(argv_out, check=False).returncode

    version = _read_version(repo_root)
    _build_parser(version).parse_args(argv)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
