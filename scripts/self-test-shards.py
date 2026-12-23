#!/usr/bin/env python3
"""The shards of this repository's own tests (#1509): pull-request.yml runs
the scripts' `--test` steps in one job and the pytest files under tests/ in
several more, at once, and "Scripts (self-tests)", the required check,
gathers them.

  self-test-shards.py files --shard K --of N
                          the test files of shard K (1 to N), one per line:
                          every tests/**/test_*.py, sorted, dealt in turn, so
                          each is in exactly one shard and a new file lands
                          in one with no edit of the workflow
  self-test-shards.py gather
                          the shards' results (NEEDS, the job's
                          `toJSON(needs)`): exit 1, naming each shard, when
                          one did not succeed or fewer than SHARDS are there
  self-test-shards.py --test
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# The fewest shards the gathering check takes for the whole suite.
SHARDS = 5


def files(root, shard, of):
    """The test files of SHARD among OF, relative to ROOT."""
    every = sorted(p.relative_to(root).as_posix() for p in (root / "tests").rglob("test_*.py"))
    return every[shard - 1::of]


def gather(needs):
    """What stops the check, one line each; none when every shard passed. Pure."""
    if not isinstance(needs, dict) or len(needs) < SHARDS:
        got = len(needs) if isinstance(needs, dict) else 0
        return [f"{got} shards reported, {SHARDS} expected: part of the tests did not run"]
    said = {name: (job.get("result") if isinstance(job, dict) else None) or "no result" for name, job in needs.items()}
    return [f"{name}: {result}" for name, result in sorted(said.items()) if result != "success"]


def self_test():
    failed = []

    def check(name, got, want):
        ok = got == want
        print(f"{'ok  ' if ok else 'FAIL'} {name}" + ("" if ok else f": got {got!r}, want {want!r}"))
        if not ok:
            failed.append(name)

    every = files(ROOT, 1, 1)
    parts = [files(ROOT, k, 4) for k in range(1, 5)]
    check("every test file is in exactly one shard", sorted(f for p in parts for f in p), every)
    check("no shard is empty", all(parts), True)
    green = {f"scripts-{i}": {"result": "success"} for i in range(1, SHARDS + 1)}
    check("every shard passed", gather(green), [])
    for result in ("failure", "cancelled", "skipped", None):
        check(f"a shard that ended {result} is named", gather({**green, "scripts-2": {"result": result}}), [f"scripts-2: {result or 'no result'}"])
    check("a shard missing", len(gather({k: v for k, v in green.items() if k != "scripts-3"})), 1)
    check("nothing to read", (len(gather({})), len(gather(None))), (1, 1))
    print("all tests passed" if not failed else "some tests failed")
    return 1 if failed else 0


def main(argv):
    if argv == ["--test"]:
        return self_test()
    if argv == ["gather"]:
        try:
            needs = json.loads(os.environ.get("NEEDS") or "null")
        except ValueError:
            needs = None
        problems = gather(needs)
        for line in problems:
            print(f"::error::{line}")
        if not problems:
            print(f"{len(needs)} shards passed.")
        return 1 if problems else 0
    if len(argv) == 5 and argv[0] == "files" and argv[1] == "--shard" and argv[3] == "--of":
        shard, of = (int(n) if n.isdecimal() else 0 for n in (argv[2], argv[4]))
        listed = files(ROOT, shard, of) if 1 <= shard <= of else []
        # None: pytest with no file would collect the whole repository.
        if listed:
            print("\n".join(listed))
            return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
