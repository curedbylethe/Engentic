"""Subprocess and result comparison helpers for CLI conformance tests."""

import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
PYTHON_CLI = (sys.executable, str(REPO / "scripts" / "cli.py"))
PYTHON_HOOK = ("bash", str(REPO / "hooks" / "one-way-door-guard.sh"))
ALT_ONLY_COMMANDS = {"hook", "session"}
TIMESTAMP = re.compile(
    r"(?<!\w)(?:\d{8}T\d{6}(?:_\d{6})?Z|"
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|\+00:00))(?!\w)"
)


def run_cli(*args, python_command=PYTHON_CLI, python_args=None, baseline=False, check=False, **kwargs):
    alternate = None if baseline else os.environ.get("AGENT_KIT_BIN")
    if alternate:
        # Resolve before changing cwd. Treat the value as one executable, without a shell.
        executable = shutil.which(alternate)
        if executable is None:
            raise FileNotFoundError(f"AGENT_KIT_BIN is not executable: {alternate}")
        command = (str(pathlib.Path(executable).absolute()), *args)
    else:
        command = (*python_command, *(args if python_args is None else python_args))
    result = subprocess.run(command, capture_output=True, text=True, **kwargs)
    if alternate and args and not result.stdout:
        stub_names = {args[0]}
        if args[:2] == ("validate", "check-plan"):
            stub_names.add("validate check-plan")
        stub_messages = {f"agent-kit: {name} is not implemented in the Go scaffold\n" for name in stub_names}
        if result.returncode == 1 and result.stderr in stub_messages:
            raise unittest.SkipTest(result.stderr.strip())
        if (args[0] in ALT_ONLY_COMMANDS and result.returncode == 2
                and result.stderr == f"agent-kit: unknown command {json.dumps(args[0])}\n"):
            raise unittest.SkipTest(f"{args[0]} is not registered in the Go CLI")
    if check:
        result.check_returncode()
    return result


def run_installer(*legacy_args, python_command=(str(REPO / "install.sh"),)):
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
    return run_cli(command, *args, python_command=python_command, python_args=legacy_args)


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
