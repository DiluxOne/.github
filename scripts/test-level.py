#!/usr/bin/env python3
"""How much of a repository's regression a run holds (#1146).

While a change is being made, a pull request runs what it can break, and the
whole regression runs once: on the pull request that releases (the one
whose diff changes the kind's release marker, `settings.release-marker`,
`{file, line}`: for a WordPress plugin the `Stable tag:` line of readme.txt,
which no other pull request touches, scripts/release-markers.sh), and on the
nightly run of the default branch, whose failure opens one issue
(weekly-failure.yml) and blocks nothing. The checks that guard security
(the review, CodeQL, the security gate, Plugin Check, Test first) never read
this: they run whole on every pull request.

  e2e   whole   every suite whole
        queue   the specs the change maps to (scripts/repro-ways.py
                affected), its reproduction tests and the smoke set, when
                every path it touches is mapped; every suite otherwise
        pr      the mapped specs, its reproduction tests and the smoke set,
                nothing when there are none (a pull request whose merge
                queue runs `queue`, #479)
  php   whole   every PHP from the minimum to the newest (php-versions.py)
        ends    the minimum and the newest, the releases between reporting
                green with nothing run

  event                                  e2e                     php
  push, schedule, workflow_dispatch      whole                   whole
  a release (pull request, queue group)  whole (with a queue:    whole
                                         the group's alone)
  merge_group                            queue                   ends
  pull_request                           pr (queue) / queue      ends

  test-level.py         EVENT, QUEUE (on|off), SETTINGS (the kind's settings,
                        JSON), BASE and HEAD (default HEAD^1 and HEAD):
                        key=value lines, also to $GITHUB_OUTPUT
  test-level.py --test  self-test
"""
import json
import os
import re
import subprocess
import sys
import tempfile

WHOLE_EVENTS = {"push", "schedule", "workflow_dispatch"}


def marker_of(settings):
    m = (settings or {}).get("release-marker") if isinstance(settings, dict) else None
    if not isinstance(m, dict) or not isinstance(m.get("file"), str) or not isinstance(m.get("line"), str):
        return None
    if not m["file"] or m["file"].startswith(("/", "-")) or ".." in m["file"].split("/"):
        return None
    try:
        return m["file"], re.compile(m["line"])
    except re.error:
        return None


def is_release(marker, base, head, cwd="."):
    """Whether the diff from base to head changes a line of the marker's file
    that its pattern matches. No marker, or a base that cannot be read, is
    no release."""
    if not marker:
        return False
    path, rx = marker
    done = subprocess.run(["git", "diff", "--no-ext-diff", "-U0", base, head, "--", path],
                          cwd=cwd, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        return False
    for line in done.stdout.splitlines():
        if line[:1] in "+-" and not line.startswith(("+++", "---")) and rx.search(line[1:]):
            return True
    return False


def level(event, queue, release):
    if event in WHOLE_EVENTS:
        return {"e2e": "whole", "php": "whole"}
    if event not in ("pull_request", "merge_group"):
        return {"e2e": "whole", "php": "whole"}
    if release:
        return {"e2e": "pr" if event == "pull_request" and queue else "whole", "php": "whole"}
    if event == "merge_group":
        return {"e2e": "queue", "php": "ends"}
    return {"e2e": "pr" if queue else "queue", "php": "ends"}


def emit(pairs):
    text = "\n".join(f"{k}={v}" for k, v in pairs.items())
    print(text)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            fh.write(text + "\n")


def main():
    try:
        settings = json.loads(os.environ.get("SETTINGS") or "{}")
    except json.JSONDecodeError:
        settings = {}
    event = os.environ.get("EVENT", "")
    queue = os.environ.get("QUEUE", "") == "on"
    release = event in ("pull_request", "merge_group") and is_release(
        marker_of(settings), os.environ.get("BASE") or "HEAD^1", os.environ.get("HEAD") or "HEAD")
    emit({"release": str(release).lower(), **level(event, queue, release)})
    return 0


def self_test():
    fails = []

    def check(name, got, want):
        print(("ok   " if got == want else "FAIL ") + name)
        if got != want:
            print(f"     got {got!r}, want {want!r}")
            fails.append(name)

    wp = {"release-marker": {"file": "readme.txt", "line": "^Stable tag:"}}
    check("C4 a push, the nightly and a run by hand are whole",
          [level(e, True, False) for e in ("push", "schedule", "workflow_dispatch")], [{"e2e": "whole", "php": "whole"}] * 3)
    check("C1 a pull request with a queue runs its own level, on two PHPs", level("pull_request", True, False), {"e2e": "pr", "php": "ends"})
    check("C3 the queue's group runs what the change maps to, not every suite", level("merge_group", True, False), {"e2e": "queue", "php": "ends"})
    check("C1 without a queue the pull request is the merge's gate", level("pull_request", False, False), {"e2e": "queue", "php": "ends"})
    check("C4 a release's group runs everything", level("merge_group", True, True), {"e2e": "whole", "php": "whole"})
    check("C4 a release's pull request, with a queue, leaves the suites to its group", level("pull_request", True, True), {"e2e": "pr", "php": "whole"})
    check("C4 without a queue, a release's pull request runs everything", level("pull_request", False, True), {"e2e": "whole", "php": "whole"})
    check("an event nothing names is whole", level("issue_comment", True, False), {"e2e": "whole", "php": "whole"})
    check("no marker, or one that cannot be read, is none",
          [marker_of(s) for s in ({}, {"release-marker": "x"}, {"release-marker": {"file": "../x", "line": "a"}}, {"release-marker": {"file": "a", "line": "("}})],
          [None] * 4)
    with tempfile.TemporaryDirectory() as d:
        # A throwaway repository: none of the user's own git configuration.
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

        def git(*args):
            subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                           cwd=d, check=True, capture_output=True, env=env)
        git("init", "-q")
        open(os.path.join(d, "readme.txt"), "w").write("=== P ===\nStable tag: 1.0.0\n\n== Changelog ==\n")
        git("add", "-A"); git("commit", "-qm", "a")
        open(os.path.join(d, "readme.txt"), "a").write("* a line\n")
        git("commit", "-qam", "b")
        check("C1 a change that leaves the marker is no release", is_release(marker_of(wp), "HEAD^1", "HEAD", d), False)
        open(os.path.join(d, "readme.txt"), "w").write("=== P ===\nStable tag: 1.1.0\n\n== Changelog ==\n* a line\n")
        git("commit", "-qam", "c")
        check("C4 the pull request that moves Stable tag is the release", is_release(marker_of(wp), "HEAD^1", "HEAD", d), True)
        check("a base that cannot be read is no release", is_release(marker_of(wp), "nonesuch", "HEAD", d), False)
        check("a kind with no marker has no release", is_release(marker_of({}), "HEAD^1", "HEAD", d), False)
    if fails:
        print(f"{len(fails)} failed")
        return 1
    print("all tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(self_test() if sys.argv[1:] == ["--test"] else main())
