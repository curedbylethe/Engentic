"""Subprocess and result comparison helpers for CLI conformance tests."""

import atexit
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile

REPO = pathlib.Path(__file__).resolve().parent.parent
TIMESTAMP = re.compile(
    r"(?<!\w)(?:\d{8}T\d{6}(?:_\d{6})?Z|"
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|\+00:00))(?!\w)"
)
_BUILT_BIN: str | None = None
_HARNESS_CONFIG_ENV = (
    "CLAUDE_CONFIG_DIR",
    "CODEX_HOME",
    "OPENCODE_CONFIG_DIR",
    "OPENCODE_CONFIG_DIR_V2",
    "XDG_CONFIG_HOME",
)


def _clean_env():
    env = dict(os.environ)
    for key in _HARNESS_CONFIG_ENV:
        env.pop(key, None)
    return env


def resolve_binary() -> str:
    """Return ENGENTIC_BIN, or build cmd/engentic once into a temp dir."""
    global _BUILT_BIN
    configured = os.environ.get("ENGENTIC_BIN")
    if configured:
        executable = shutil.which(configured)
        if executable is None:
            raise FileNotFoundError(f"ENGENTIC_BIN is not executable: {configured}")
        return str(pathlib.Path(executable).absolute())
    if _BUILT_BIN and os.path.exists(_BUILT_BIN):
        return _BUILT_BIN
    build_dir = tempfile.mkdtemp(prefix="engentic-test-bin-")
    atexit.register(shutil.rmtree, build_dir, ignore_errors=True)
    target = os.path.join(build_dir, "engentic")
    subprocess.run(
        ("go", "build", "-o", target, "./cmd/engentic"),
        cwd=REPO,
        check=True,
        capture_output=True,
        text=True,
    )
    _BUILT_BIN = target
    return _BUILT_BIN


def run_cli(*args, check=False, **kwargs):
    command = (resolve_binary(), *args)
    if kwargs.get("env") is None:
        kwargs["env"] = _clean_env()
    result = subprocess.run(command, capture_output=True, text=True, **kwargs)
    if check:
        result.check_returncode()
    return result


def run_installer(*legacy_args, use_wrapper=False):
    if use_wrapper:
        env = _clean_env()
        env["ENGENTIC_BIN"] = resolve_binary()
        return subprocess.run(
            (str(REPO / "install.sh"), *legacy_args),
            capture_output=True,
            text=True,
            env=env,
        )
    args = list(legacy_args)
    for command in ("doctor", "uninstall", "rollback"):
        flag = "--" + command
        if flag in args:
            index = args.index(flag)
            args.pop(index)
            if command == "rollback":
                args.insert(0, args.pop(index))
            break
    else:
        command = "install"
    return run_cli(command, *args)


def normalized_stdout(stdout, root, checkout):
    def normalize(value):
        if isinstance(value, dict):
            return {normalize(key): normalize(item) for key, item in value.items()}
        if isinstance(value, list):
            return [normalize(item) for item in value]
        if isinstance(value, str):
            for path, marker in ((root, "<fixture>"), (checkout, "<checkout>")):
                value = re.sub(re.escape(str(path)) + r'(?=$|[/\s"\'])', marker, value)
            return TIMESTAMP.sub("<timestamp>", value)
        return value

    try:
        value = json.loads(stdout)
    except json.JSONDecodeError:
        return ("text", normalize(stdout))
    verified_proposal = False
    if isinstance(value, dict) and "proposal_digest" in value:
        identity = value.get("identity")
        if (str(root) == "<fixture>"
                and isinstance(identity, dict)
                and identity.get("checkout_id") == "<checkout-id>"
                and value["proposal_digest"] == "<proposal-digest>"):
            verified_proposal = True
        else:
            body = {key: item for key, item in value.items() if key != "proposal_digest"}
            canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
            # Replace the checkout-bound hashes only after checking both original digests.
            if (isinstance(identity, dict)
                    and identity.get("checkout_id") == hashlib.sha256(os.fsencode(root)).hexdigest()
                    and value["proposal_digest"] == hashlib.sha256(canonical).hexdigest()):
                verified_proposal = True
                identity["checkout_id"] = "<checkout-id>"
                value["proposal_digest"] = "<proposal-digest>"
    # Re-encode with sorted keys to preserve JSON type distinctions like true vs 1.
    return ("json", json.dumps(normalize(value), sort_keys=True), verified_proposal)


def assert_result(test, expected, actual):
    test.assertEqual(actual["exit_code"], expected["exit_code"], actual.get("stderr"))
    test.assertEqual(
        normalized_stdout(actual["stdout"], actual["fixture_root"], actual["checkout"]),
        normalized_stdout(expected["stdout"], expected["fixture_root"], expected["checkout"]),
    )
    test.assertEqual(actual["files"].keys(), expected["files"].keys())
    for path in expected["files"]:
        test.assertTrue(actual["files"][path] == expected["files"][path], f"Written bytes differ: {path}")
