"""Print true only for nonempty changes confined to known prose documents."""

import re
import subprocess
import sys

PROSE = {
    b"docs/ARCHITECTURE.md",
    b"docs/CLI.md",
    b"docs/GETTING-STARTED.md",
    b"docs/SECURITY-MODEL.md",
    b"docs/RELEASE-VERIFICATION.md",
}


def docs_only(base, head, event):
    if event not in {"pull_request", "push"}:
        return False
    if not all(re.fullmatch(r"[0-9a-f]{40}", sha) and sha != "0" * 40 for sha in (base, head)):
        return False
    try:
        if event == "pull_request":
            bases = subprocess.check_output(["git", "merge-base", "--all", base, head]).splitlines()
            if len(bases) != 1:
                return False
            base = bases[0].decode("ascii")
        paths = subprocess.check_output(
            ["git", "diff", "--name-only", "--no-renames", "-z", base, head, "--"]
        )
    except (OSError, subprocess.CalledProcessError):
        return False
    return paths.endswith(b"\0") and set(paths[:-1].split(b"\0")) <= PROSE


if __name__ == "__main__":
    print("true" if len(sys.argv) == 4 and docs_only(*sys.argv[1:]) else "false")
