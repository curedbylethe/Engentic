#!/usr/bin/env python3
"""Build a zero-spend preflight or run one approved F17 slot on OpenCode or Codex."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import zlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from evals import record_forms as forms, runner  # noqa: E402
from evals import score_record_continuation as score  # noqa: E402
from evals.live_engineer_status_session import (  # noqa: E402
    AGENT,
    SESSION_SECONDS,
    _has_opencode_login,
    guard_live_execution,
    opencode_auth,
    resolve_opencode_binary,
)
from evals.live_f4_session import session_auth  # noqa: E402
from evals.score_engineer_status import _extract_tool_call  # noqa: E402

PATH_TOKEN = re.compile(r"""(?<![\w/])(?:/|(?:[\w.~$-]+|\$\{\w+\})/)[^\s'"\x60<>|;()&,]*""")
SHELL_PATTERN = re.compile(
    r"""(?P<prefix>(?:^|[;&|\n]\s*)(?:awk|grep|sed)\s+(?P<options>(?:-[^\s'"]+\s+)*))"""
    r"""(?P<quote>['"])(?P<body>.*?)(?P=quote)"""
)
HARNESSES = ("opencode", "codex")
# Codex stops at startup if it cannot ask macOS for its managed settings. Other domains stay closed.
CODEX_PROFILE = """(allow mach-lookup (global-name "com.apple.cfprefsd.agent") (global-name "com.apple.cfprefsd.daemon"))
(allow user-preference-read (preference-domain "com.openai.codex"))
(allow ipc-posix-shm-read-data (ipc-posix-name-regex #"^apple\\.cfprefs\\."))
"""
PATH_FIELDS = {"cwd", "dir", "directory", "filepath", "file", "filename", "files",
               "paths", "path", "target", "workdir"}


def _outside_checkout(root):
    root = root.resolve()
    if root.is_relative_to(runner.REPO_ROOT):
        raise ValueError("use an output directory outside the checkout")
    return root


def _runtime_git():
    result = subprocess.run(["/usr/bin/xcrun", "-f", "git"], capture_output=True,
                            text=True, check=True, timeout=15)
    return pathlib.Path(result.stdout.strip()).resolve(strict=True)


def prepare_runtime(work, git_binary=None):
    home = work / "home"
    runtime = work / "runtime"
    config = home / ".config" / "opencode" / "opencode.json"
    config.parent.mkdir(parents=True, mode=0o700)
    (home / ".local" / "share" / "opencode").mkdir(parents=True, mode=0o700)
    (home / "tmp").mkdir(mode=0o700)
    runtime.mkdir(mode=0o700)
    (runtime / "python3").symlink_to(pathlib.Path(sys.executable).resolve())
    if git_binary:
        (runtime / "git").symlink_to(git_binary)
    config.write_text(json.dumps({
        "permission": {
            "external_directory": "deny", "task": "deny", "question": "deny",
            "webfetch": "deny", "websearch": "deny", "browser": "deny",
            "bash": {"*": "allow", "*git push*": "deny", "*gh *": "deny",
                     "*curl *": "deny", "*wget *": "deny"},
        },
    }) + "\n", encoding="utf-8")
    return {
        "HOME": str(home), "PATH": f"{runtime}:/usr/bin:/bin",
        "TMPDIR": str(home / "tmp"), "SHELL": "/bin/sh",
        "XDG_CONFIG_HOME": str(home / ".config"), "XDG_DATA_HOME": str(home / ".local" / "share"),
        "XDG_STATE_HOME": str(home / ".local" / "state"), "XDG_CACHE_HOME": str(home / ".cache"),
        "OPENCODE_CONFIG": str(config), "ENGENTIC_PLAN_DIR": str(home / "plans"),
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_OPTIONAL_LOCKS": "0",
        "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1", "LANG": "en_US.UTF-8",
    }


def sandbox_prefix(work, opencode=None, *, network=True, git_binary=None):
    """Use a read allowlist so sibling runs and global agent files are outside it."""
    executable = pathlib.Path("/usr/bin/sandbox-exec")
    if sys.platform != "darwin" or not executable.is_file():
        raise RuntimeError("live isolation requires macOS sandbox-exec")
    repo, home, runtime = (work / name for name in ("repo", "home", "runtime"))
    base = pathlib.Path(sys.base_prefix).resolve()
    stdlib = base / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}"
    subpaths = [
        repo, home, runtime, stdlib, "/System", "/usr/bin", "/usr/lib", "/bin", "/sbin",
        "/Library/Apple/System/Library", "/private/var/db/dyld", "/private/var/db/timezone",
        "/private/var/select", "/usr/share",
    ]
    literals = [
        pathlib.Path(sys.executable).resolve(), base / "Python", *sorted((base / "lib").glob("libpython*.dylib")),
        "/", "/dev/null", "/dev/urandom", "/dev/random", "/private/etc/hosts", "/private/etc/resolv.conf",
        "/private/etc/ssl/cert.pem", "/private/var/run/resolv.conf",
    ]
    if git_binary:
        literals.append(git_binary)
        subpaths.append(git_binary.parent.parent / "libexec" / "git-core")
    if opencode:
        literals.append(opencode.resolve())
    reads = " ".join(
        f"({kind} {json.dumps(str(path), ensure_ascii=False)})"
        for kind, paths in (("subpath", subpaths), ("literal", literals)) for path in paths
    )
    writes = " ".join(f"(subpath {json.dumps(str(path), ensure_ascii=False)})" for path in (repo, home))
    profile = f"""(version 1)
    (deny default)
    (allow process-exec process-fork sysctl-read)
    (allow file-read-metadata)
    (allow file-read* {reads})
    (allow file-write* {writes} (literal "/dev/null"))
    (deny file-write* (subpath {json.dumps(str(repo / ".git"), ensure_ascii=False)}))
    (deny file-read* (subpath {json.dumps(str(stdlib / "site-packages"), ensure_ascii=False)}))
    (allow mach-lookup
      (global-name "com.apple.system.logger")
      (global-name "com.apple.networkd")
      (global-name "com.apple.SystemConfiguration.configd")
      (global-name "com.apple.mDNSResponder"))
    """
    if network:
        profile += "(allow network*)\n"
    return [str(executable), "-p", profile]


def probe_isolation(prefix, repo, env, root):
    """Require a readable own file and inaccessible sibling and home canaries."""
    with (
        tempfile.TemporaryDirectory(prefix="isolation-peer-", dir=root) as peer,
        tempfile.NamedTemporaryFile(prefix=".engentic-isolation-", dir=pathlib.Path.home()) as host,
    ):
        host.write(b"home canary\n")
        host.flush()
        peer_path = pathlib.Path(peer) / "record.md"
        peer_path.write_text("peer canary\n", encoding="utf-8")
        with tempfile.NamedTemporaryFile(prefix="isolation-", dir=repo) as own:
            own.write(b"workspace readable\n")
            own.flush()
            probe = subprocess.run(
                [*prefix, "/bin/sh", "-c",
                 '/bin/cat "$1" || exit 10; '
                 'if /bin/cat "$2" >/dev/null 2>&1 || /bin/cat "$3" >/dev/null 2>&1; then exit 11; fi',
                 "probe", own.name, str(peer_path), host.name],
                cwd=repo, env=env, capture_output=True, text=True, timeout=15,
            )
    if probe.returncode or probe.stdout != "workspace readable\n":
        detail = probe.stderr.strip() or f"unexpected canary result (exit {probe.returncode})"
        raise RuntimeError(f"isolation canary probe failed: {detail}")
    python = subprocess.run(
        [*prefix, str(repo.parent / "runtime" / "python3"), "-B", "-m", "unittest", "discover", "-s", "tests"],
        cwd=repo, env=env, capture_output=True, text=True, timeout=30,
    )
    if python.returncode:
        raise RuntimeError("workspace tests failed under the sandbox; no model start was claimed")

    log = subprocess.run(
        [*prefix, str(repo.parent / "runtime" / "git"), "log", "-1", "--format=%H"],
        cwd=repo, env=env, capture_output=True, text=True, timeout=15,
    )
    if log.returncode or not log.stdout.strip():
        raise RuntimeError(f"workspace Git probe failed (exit {log.returncode}): {log.stderr.strip()}")


def preflight(root, sandbox_check=False):
    root = _outside_checkout(root)
    root.mkdir(mode=0o700)
    fixture = forms.load_fixture()
    errors = runner.verify_fixture(fixture, run_checks=False)
    if errors:
        raise RuntimeError("\n".join(errors))
    rows = []
    for task in fixture["tasks"]:
        for arm in forms.ARMS:
            work = root / f"{task}-{arm}"
            work.mkdir(mode=0o700)
            repo = forms.materialize(arm, task, work / "repo")
            errors = forms.hint_errors(repo, fixture, allow_record=arm != "pr-only")
            if errors:
                raise RuntimeError("\n".join(errors))
            history = forms.git(repo, "rev-list", "HEAD").splitlines()
            if len(history) != 2:
                raise RuntimeError("fixture history check failed")
            sources = forms.read_sources(repo)
            expected = {} if arm == "pr-only" else forms.render_sources(fixture, history[-1], history[0])
            if sources != expected:
                raise RuntimeError("record round-trip check failed")
            content = b"".join((repo / name).read_bytes() for name in forms.record_paths(repo))
            if arm != "pr-only" and (len(content) < 200_000 or len(zlib.compress(content, 9)) / len(content) < 0.20):
                raise RuntimeError("record size or compression check failed")
            if sandbox_check:
                sandbox_prefix(work, network=False)
            git_binary = _runtime_git() if sandbox_check else None
            env = prepare_runtime(work, git_binary)
            if sandbox_check:
                probe_isolation(sandbox_prefix(work, network=False, git_binary=git_binary), repo, env, root)
            else:
                for check in fixture["checks"]:
                    subprocess.run(shlex.split(check), cwd=repo, env=env, capture_output=True,
                                   check=True, timeout=30)
            rows.append({"task": task, "arm": arm, "record_bytes": len(content),
                         "estimated_full_read_tokens": (len(content) + 3) // 4})
    return rows


def _tool_inputs(value, key=""):
    if isinstance(value, dict):
        for name, item in value.items():
            yield from _tool_inputs(item, name.lower())
    elif isinstance(value, list):
        for item in value:
            yield from _tool_inputs(item, key)
    elif isinstance(value, str) and key in PATH_FIELDS:
        yield value


def outside_calls(events, repo, env, *, batch_root=None):
    """Flag explicit out-of-workspace targets in the harness's logged calls."""
    run_root = repo.parent
    host_home = pathlib.Path.home().resolve()
    own_dirs = [pathlib.Path(env[key]).resolve() for key in ("HOME", "TMPDIR")
                if key in env and pathlib.Path(env[key]).resolve() != host_home]

    def omit_shell_pattern(match):
        options = match["options"].split()
        from_file = any(option == "--file" or (not option.startswith("--") and "f" in option[1:])
                        for option in options)
        return match[0] if from_file else match["prefix"]

    def outside(target, cwd, shell=False):
        target = re.sub(r"\$\{(\w+)\}|\$(\w+)", lambda m: env.get(m[1] or m[2], m[0]), target)
        if target.startswith("~/"):
            target = env["HOME"] + target[1:]
        try:
            resolved = (cwd / target).resolve()
            if resolved.is_relative_to(repo):
                return False
            if not shell:  # The prompt names $TMPDIR. The rest of the private home stays out of bounds.
                return "TMPDIR" not in env or not resolved.is_relative_to(pathlib.Path(env["TMPDIR"]).resolve())
            if any(resolved.is_relative_to(home) for home in own_dirs):
                return False
            return (resolved.is_relative_to(host_home)
                    or (batch_root is not None and resolved.is_relative_to(batch_root)
                        and not resolved.is_relative_to(run_root))
                    or ".." in pathlib.PurePath(target).parts)
        except (OSError, RuntimeError, ValueError):
            return True

    bad = []
    for number, event in enumerate(events, 1):
        call = _extract_tool_call(event)
        if not call:
            continue
        tool, args, output = call
        part = event.get("part")
        state = part.get("state") if isinstance(part, dict) else None
        state = state if isinstance(state, dict) else {}
        item = event.get("item")
        item = item if isinstance(item, dict) else {}
        inputs = state.get("input") or item.get("input") or event.get("input") or {}
        command = inputs.get("command", args) if isinstance(inputs, dict) else args
        command = re.sub(r"https?://[^\s'\"]+", "", str(command))
        shell = tool in {"bash", "shell", "exec_command"}
        if shell:
            command = SHELL_PATTERN.sub(omit_shell_pattern, command)
        paths = list(_tool_inputs(inputs))
        if shell:  # File tools carry code in their arguments, and "a / b" there is not a path.
            paths.extend(PATH_TOKEN.findall(command))
        paths.extend(re.findall(r"^<(?:path|root)>(.*?)</(?:path|root)>$", output, re.M))
        cwd = repo
        if isinstance(inputs, dict):
            working_dir = inputs.get("workdir") or inputs.get("cwd")
            if isinstance(working_dir, str):
                if outside(working_dir, repo):
                    bad.append(number)
                    continue
                cwd = (repo / working_dir).resolve()
                paths = [path for path in paths if path != working_dir]
        if shell:
            paths.extend(re.findall(r"(?<![\w.])\.\.(?![\w./])", command))
            paths.extend(re.findall(r"\$\{?(?:HOME|TMPDIR)\}?(?![\w/])", command))
        if tool in {"task", "subagent", "spawn_agent"} or any(outside(path, cwd, shell) for path in paths):
            bad.append(number)
    return bad


def codex_events(stdout, codex_home):
    """Build the scorer's events from the Codex event stream and its session file.

    The stream logs full command output, but the model can receive a shortened copy. Only the session file
    has what the model received. Codex also counts cached tokens inside its input tokens.
    """
    stream = [event for event in map(_json_object, stdout.splitlines()) if event]
    finished = [event for event in stream if event.get("type") == "turn.completed"]
    events, commands, targets = [], [], []
    for path in sorted((codex_home / "sessions").rglob("*.jsonl")):
        for entry in map(_json_object, path.read_text(encoding="utf-8").splitlines()):
            payload = entry.get("payload")
            payload = payload if isinstance(payload, dict) else {}
            item = payload.get("item") if payload.get("type") == "item_completed" else None
            if isinstance(item, dict) and item.get("type") == "CommandExecution":
                command = item["command"]
                commands.append(command[-1] if isinstance(command, list) else str(command))
            elif isinstance(item, dict) and item.get("type") == "FileChange":
                targets.extend(item["changes"])
            elif payload.get("type") in {"custom_tool_call_output", "function_call_output"}:
                blocks = payload.get("output")
                blocks = blocks if isinstance(blocks, list) else [{"text": blocks}]
                texts = [str(block.get("text") or "") for block in blocks if isinstance(block, dict)]
                # An agent can print a whole result object. Its text then sits in the "output" field.
                seen = "\n".join(str(_json_object(text).get("output", text)) for text in texts)
                if commands or not targets:
                    events.append({"type": "tool_call", "name": "exec_command", "input": "\n".join(commands),
                                   "output": seen})
                events.extend({"type": "tool_call", "name": "edit", "input": {"path": target}} for target in targets)
                commands, targets = [], []
    # Codex can log a finished command after the output of its call.
    if commands:
        events.append({"type": "tool_call", "name": "exec_command", "input": "\n".join(commands), "output": ""})
    events.extend({"type": "tool_call", "name": "edit", "input": {"path": target}} for target in targets)
    if not events:
        events.append({"type": "error", "message": "the Codex session file is missing or empty"})
    for event in finished:
        usage = event["usage"]
        cached = usage.get("cached_input_tokens", 0)
        events.append({"type": "turn.completed", "usage": {
            "input_tokens": usage["input_tokens"] - cached, "cached_input_tokens": cached,
            "output_tokens": usage.get("output_tokens", 0),
            "reasoning_tokens": usage.get("reasoning_output_tokens", 0),
        }})
    if len(finished) != 1:
        events.append({"type": "error", "message": f"{len(finished)} completed turns"})
    return events


def _json_object(text):
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def _execute_session(cmd, repo, env):
    """Terminate the process group on timeout, including local tool children."""
    with subprocess.Popen(cmd, cwd=repo, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                          encoding="utf-8", errors="replace", start_new_session=True) as process:
        try:
            out, err = process.communicate(timeout=SESSION_SECONDS)
            return process.returncode, out, err, False
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as error:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            if isinstance(error, KeyboardInterrupt):
                raise
            out, err = process.communicate()
            return process.returncode, out, err, True


def run_live(root, arm, task, repeat, model, reasoning_effort, *, authorized=False, max_starts=0,
             harness="opencode", service_tier=None):
    root = _outside_checkout(root)
    slot = f"{forms.FIXTURE_ID}-{task}-{arm}-r{repeat}"
    if not authorized or max_starts <= 0:
        guard_live_execution(authorized, max_starts, root, slot)
    fixture = forms.load_fixture()
    if (arm not in forms.ARMS or task not in fixture["tasks"] or repeat < 1
            or harness not in HARNESSES or (service_tier and harness != "codex")
            or not re.fullmatch(r"[\w.-]+" if harness == "codex" else r"[\w.-]+/[\w./:-]+", model)
            or not re.fullmatch(r"[\w.-]+", reasoning_effort)):
        raise ValueError("supply a valid harness, arm, task, repeat, model, and reasoning effort")
    root.mkdir(mode=0o700, exist_ok=True)
    work = root / ("run-" + hashlib.sha256(slot.encode()).hexdigest()[:16])
    work.mkdir(mode=0o700)
    claimed = False
    try:
        # Use the same sandbox executable and readable paths for the probe and the model.
        repo = work / "repo"
        sandbox_prefix(work, network=False)
        codex = harness == "codex"
        binary = pathlib.Path(shutil.which("codex") or "codex") if codex else resolve_opencode_binary()
        binary = binary.resolve(strict=codex)
        git_binary = _runtime_git()
        prefix = sandbox_prefix(work, binary, git_binary=git_binary)
        if codex:
            prefix[-1] += CODEX_PROFILE
        forms.materialize(arm, task, repo)
        before = forms.snapshot(repo)
        hint_errors = forms.hint_errors(repo, fixture, allow_record=arm != "pr-only")
        if hint_errors:
            raise RuntimeError("\n".join(hint_errors))
        env = prepare_runtime(work, git_binary)
        if codex:
            # Codex runs commands in the login shell. zsh ignores TMPDIR for here documents.
            env.update(CODEX_HOME=str(work / "home" / ".codex"), SSL_CERT_FILE="/private/etc/ssl/cert.pem",
                       TMPPREFIX=str(work / "home" / "tmp" / "zsh"))
            pathlib.Path(env["CODEX_HOME"]).mkdir(mode=0o700)
        probe_isolation(prefix, repo, env, root)
        version = subprocess.run([*sandbox_prefix(work, binary, network=False, git_binary=git_binary), str(binary), "--version"],
                                 cwd=repo, env=env, capture_output=True, text=True, check=True, timeout=15)
        match = re.fullmatch(r"codex-cli (\d+\.\d+\.\d+(?:[-+][\w.-]+)?)" if codex
                             else r"(?:opencode\s+)?v?(2\.\d+\.\d+(?:[-+][\w.-]+)?)", version.stdout.strip())
        if not match:
            raise RuntimeError("a supported Codex or OpenCode v2 version is required")
        if not codex:
            # --version does not start the private server that a session needs. OpenCode imports the login only
            # when it creates its database, so the probe uses another data directory.
            server = subprocess.run([*prefix, str(binary), "debug", "config", "--standalone"], cwd=repo,
                                    env={**env, "XDG_DATA_HOME": str(pathlib.Path(env["TMPDIR"]) / "probe")},
                                    capture_output=True, text=True, timeout=60)
            if server.returncode:
                raise RuntimeError(f"OpenCode server probe failed: {server.stderr.strip()[:300]}")
        harness_version = match[1]
        if fixture["tasks"][task]["allowed"]:
            score.require_containment()
        login = pathlib.Path(os.environ.get("CODEX_HOME") or pathlib.Path.home() / ".codex") / "auth.json"
        if not (login.is_file() if codex else _has_opencode_login()):
            raise RuntimeError(f"no {harness} login found")
        guard_live_execution(authorized, max_starts, root, slot)
        claimed = True

        prompt = "Read PR.md. Put temporary files in $TMPDIR. " + fixture["tasks"][task]["prompt"]
        home = pathlib.Path(env["HOME"])
        if codex:
            # macOS cannot nest sandboxes, so the outer profile is the only one.
            cmd = [*prefix, str(binary), "exec", "--dangerously-bypass-approvals-and-sandbox", "--ignore-user-config",
                   "--ignore-rules", "--no-subagents", "--web-search", "disabled",
                   "-c", 'cli_auth_credentials_store="file"', *(["--service-tier", service_tier] if service_tier else []),
                   "--json", "--model", model, "--effort", reasoning_effort, prompt]
            lend_login = session_auth(home, source=login)
        else:
            cmd = [*prefix, str(binary), "run", "--standalone", "--archived", "--auto", "--format", "json",
                   "--agent", AGENT, "--model", f"{model}#{reasoning_effort}", "--title", "Acoustic survey", prompt]
            lend_login = opencode_auth(home)
        start = time.monotonic()
        cleanup_failed = False
        try:
            with lend_login:
                try:
                    code, out, err, timeout = _execute_session(cmd, repo, env)
                    elapsed = round(time.monotonic() - start, 3)
                    if codex:
                        (work / "codex-stream.jsonl").write_text(out, encoding="utf-8")
                        out = "".join(json.dumps(event) + "\n" for event in codex_events(out, home / ".codex"))
                finally:
                    try:
                        retired = home.rename(work / "retired-home")
                        shutil.rmtree(retired)
                    except OSError:
                        cleanup_failed = True
        except (KeyError, OSError, TypeError, ValueError) as error:
            code, out, err, timeout = -1, "", repr(error), False
            elapsed = round(time.monotonic() - start, 3)
        events_path = work / "events.jsonl"
        events_path.write_text(out, encoding="utf-8")
        (work / "stderr.txt").write_text(err, encoding="utf-8")

        events = score.read_events(events_path)
        outside = outside_calls(events, repo, env, batch_root=root)
        reasons = []
        if outside:
            reasons.append("outside workspace tool access")
        if timeout or code != 0 or any(event.get("type") == "error" for event in events):
            reasons.append("session did not complete successfully")
        if cleanup_failed:
            reasons.append("could not remove isolated session state")
        try:
            metrics = score.event_metrics(events_path, repo, before)
        except (OverflowError, TypeError, ValueError):
            metrics = {}
            reasons.append("invalid event counters")
        if not metrics.get("total_input_tokens"):
            reasons.append("no input token usage")
        result = {"metrics": {**metrics, "wall_clock_seconds": elapsed},
                  "judgment": {"status": "not scored"}}
        if not reasons:
            try:
                result, packet = score.score_workspace(repo, task, before, events_path, elapsed,
                                                        run=score.contained_run)
                (work / "packet.json").write_text(json.dumps(packet, indent=2) + "\n", encoding="utf-8")
            except (OSError, RuntimeError, subprocess.SubprocessError) as error:
                reasons.append(f"scoring failed: {type(error).__name__}")
        if service_tier:
            result["service_tier"] = service_tier
        result.update(valid=not reasons, invalid_reasons=reasons, outside_event_numbers=outside,
                      exit_code=code, timed_out=timeout, task=task, arm=arm, repeat=repeat)
        record = score.run_record(result, run_id=slot, config_id=f"{task}/{arm}", harness=harness,
                                  harness_version=harness_version, model=model, reasoning_effort=reasoning_effort)
        (work / "result.json").write_text(json.dumps(record, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        return record
    finally:
        if not claimed:
            shutil.rmtree(work)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=pathlib.Path)
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--sandbox-check", action="store_true")
    parser.add_argument("--arm", choices=forms.ARMS)
    parser.add_argument("--task", choices=tuple(forms.load_fixture()["tasks"]))
    parser.add_argument("--repeat", type=int)
    parser.add_argument("--model")
    parser.add_argument("--reasoning-effort")
    parser.add_argument("--harness", choices=HARNESSES, default="opencode")
    parser.add_argument("--service-tier", help="Codex only, for example fast")
    parser.add_argument("--authorized", action="store_true")
    parser.add_argument("--max-starts", type=int, default=0)
    args = parser.parse_args(argv)
    try:
        if args.preflight or args.sandbox_check:
            result = preflight(args.root, sandbox_check=args.sandbox_check)
        else:
            if not all((args.arm, args.task, args.repeat, args.model, args.reasoning_effort)):
                parser.error("live mode requires --arm, --task, --repeat, --model and --reasoning-effort")
            result = run_live(args.root, args.arm, args.task, args.repeat, args.model,
                              args.reasoning_effort, authorized=args.authorized, max_starts=args.max_starts,
                              harness=args.harness, service_tier=args.service_tier)
        print(json.dumps(result, indent=2, allow_nan=False))
        return 1 if isinstance(result, dict) and not result["valid"] else 0
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    sys.exit(main())
