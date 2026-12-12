"""Run unittest discovery with one shared CLI binary."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import io
import os
from pathlib import Path
import sys
import unittest

TESTS = Path(__file__).resolve().parents[1] / "tests"
sys.path[:0] = [str(TESTS), str(TESTS.parent)]
from cli_test_support import resolve_binary


def discover(worker, workers):
    # Discovery groups tests by module. Keep module and class fixtures together.
    modules = list(unittest.TestLoader().discover(str(TESTS)))
    return unittest.TestSuite(modules[worker::workers])


def run_worker(worker):
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(discover(worker, 2))
    return result.wasSuccessful(), output.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    os.environ["ENGENTIC_BIN"] = resolve_binary()
    if args.workers == 1:
        return unittest.TextTestRunner(verbosity=2).run(discover(0, 1)).wasSuccessful()

    success = True
    with ProcessPoolExecutor(max_workers=2) as pool:
        for passed, output in pool.map(run_worker, range(2)):
            sys.stderr.write(output)
            success &= passed
    return success


if __name__ == "__main__":
    sys.exit(not main())
