"""All tests, one process per module. python3 tests/run.py [how many at once]"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Iterator

HERE = os.path.dirname(os.path.abspath(__file__))
LIMIT = 900  # seconds for one module, a test that loops would take forever otherwise


def cases(suite: unittest.TestSuite) -> Iterator[unittest.TestCase]:
    """Every single test in a suite, however deep."""
    for test in suite:
        yield from cases(test) if isinstance(test, unittest.TestSuite) else [test]


def run(name: str) -> subprocess.CompletedProcess[str]:
    """Run one module in its own process. name is the module's."""
    command = [sys.executable, "-B", "-m", "unittest", name]
    try:
        return subprocess.run(command, cwd=HERE, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              errors="replace", timeout=LIMIT)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(command, 1, "", f"FAIL: {name} was still going after {LIMIT} seconds\n")


def main() -> bool:
    """Run everything and print what failed. Returns whether anything did, for the exit code."""
    sys.dont_write_bytecode = True
    if subprocess.call([sys.executable, "-B", os.path.join(os.path.dirname(HERE), "build.py")]):
        return True
    size = int(sys.argv[1]) if sys.argv[1:] else max(2, (os.cpu_count() or 1) // 2)
    if sys.platform == "darwin" and not sys.argv[1:]:
        size = min(size, 4)  # these tests launch thousands of processes, and macOS has frozen under that
    loader = unittest.TestLoader()
    # biggest first, or one of them is still going when the rest is done
    modules = Counter(t.id().partition(".")[0] for t in cases(loader.discover(HERE)))
    if loader.errors:
        sys.exit("\n".join(loader.errors))
    ran, failed = 0, []
    with ThreadPoolExecutor(size) as pool:
        jobs = {pool.submit(run, name): name for name, _ in modules.most_common()}
        for job in as_completed(jobs):
            out = job.result()
            ran += int((re.search(r"^Ran (\d+) test", out.stderr, re.M) or [0, 0])[1])
            if out.returncode:
                failed.append(jobs[job])
                print(out.stderr, flush=True)
    print(f"ran {ran} of {sum(modules.values())}, " + (f"failed in {', '.join(sorted(failed))}" if failed else "all good"))
    # a crash can lose tests without a failure to show for it
    return bool(failed) or ran != sum(modules.values())


if __name__ == "__main__":
    sys.exit(main())
