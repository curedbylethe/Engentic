"""Schedule unittest modules across processes sharing one CLI binary."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import io
import os
from pathlib import Path
import sys
import unittest

TESTS = Path(__file__).resolve().parents[1] / "tests"
sys.path[:0] = [str(TESTS), str(TESTS.parent)]
from cli_test_support import resolve_binary

# Start expensive modules early. Each worker takes the next module when free.
SLOW = ("test_score_routing", "test_evals", "test_score_research", "test_score_f4",
        "test_live_reuse_session", "test_score_verification")
# Only these modules have inputs limited to the files hashed below.
CACHEABLE = {"test_research_baselines", "test_reuse_baselines", "test_routing_baselines",
             "test_verification_baselines", "test_measure_harness_runtime", "test_release_workflow"}


def cache_key(root):
    digest = hashlib.sha256(repr((sys.version, sys.platform, sys.flags)).encode())
    paths = [root / "scripts/run-tests.py", root / "scripts/measure-harness-runtime.py",
             root / ".github/workflows/release.yml"]
    paths.extend(root / f"tests/{name}.py" for name in sorted(CACHEABLE))
    paths.extend(sorted((root / "evals").glob("*.py")))
    paths.extend(sorted((root / "evals/baselines").glob("*")))
    for path in paths:
        if path.is_file():
            digest.update(os.fsencode(path.relative_to(root)) + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def modules():
    for suite in unittest.TestLoader().discover(str(TESTS)):
        if suite.countTestCases():
            first = suite
            while isinstance(first, unittest.TestSuite):
                first = next(iter(first))
            yield first.__class__.__module__, suite


def run_module(item):
    name, suite = item
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
    return name, result.wasSuccessful(), result.testsRun, len(result.skipped), output.getvalue()


def run(workers, cache=None):
    jobs = list(modules())
    eligible = {name for name, _ in jobs} & CACHEABLE
    key = cache_key(TESTS.parent) if cache else None
    if cache and cache.is_file() and cache.read_bytes() == key.encode():
        jobs = [(name, suite) for name, suite in jobs if name not in eligible]
        print("Cached modules:", ", ".join(sorted(eligible)), file=sys.stderr)
    jobs.sort(key=lambda job: SLOW.index(job[0]) if job[0] in SLOW else len(SLOW))
    if workers == 1:
        results = map(run_module, jobs)
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(run_module, jobs))
    success = True
    total = skipped = 0
    passed = set()
    for name, ok, count, skips, output in results:
        sys.stderr.write(output)
        success &= ok
        total += count
        skipped += skips
        if ok and count and not skips:
            passed.add(name)
    print(f"Executed {total} tests ({skipped} skipped)", file=sys.stderr)
    if cache and success and CACHEABLE <= passed and key == cache_key(TESTS.parent):
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(key.encode())
    return success and total > 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    parser.add_argument("--cache", action="store_true", help="reuse deterministic module results locally")
    args = parser.parse_args()
    os.environ["ENGENTIC_BIN"] = resolve_binary()
    cache = TESTS / "__pycache__/engentic-results" if args.cache else None
    sys.exit(not run(args.workers, cache))
