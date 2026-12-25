#!/usr/bin/env python3
"""Whether a run already pending covers a dispatch (#1533): the engine asks
the central repository's workflows to run (the sweep of a repository, the
"What waits" view, the organisation's VM) on many events at once, and each
dispatch spends the App's shared API budget and queues one more run that
reads the same state. A run that has not started yet reads that state when
it starts, so a second dispatch for the same thing is not sent.

  pending-run.py covers WORKFLOW [TITLE_PART]
      reads WORKFLOW's (a file name, e.g. autopilot-sweep.yml) newest runs
      in the central repository (CENTRAL, else GITHUB_REPOSITORY_OWNER's
      .github, else org.yml's) and exits 0 when one covers the dispatch
      (covers), 1 when none does, 2 when they cannot be read: the caller
      then dispatches as before, since a duplicate costs less than a
      dispatch that is lost.
  pending-run.py --test   its own checks, with no network.

A run covers it when it is queued, pending, waiting or requested (one in
progress read the state already) and its title (`display_title`, data, never
run) holds TITLE_PART as a word, or it is the scheduled run, which covers
every repository and every action; with no TITLE_PART, any such run covers
it. Callers: autopilot.py dispatch-sweep (the repository, which
autopilot-sweep.yml's run-name carries), waiting-update.yml's "Ask for the
view" (no title part: any pending "What waits" covers the next) and
runner-wake.yml's "Start the VM" (`start`, which runner-vm.yml's run-name
carries).

Environment: GH_TOKEN (actions: read on the central repository), CENTRAL.
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PENDING = ("queued", "pending", "waiting", "requested")
WORKFLOW = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\.ya?ml")
# The newest runs read: a pending run is among the newest.
PER_PAGE = 50


def covers(runs, title_part=""):
    """Whether one of RUNS (the API's workflow runs) covers a dispatch for
    TITLE_PART: pending (PENDING) and its `display_title` holds TITLE_PART
    as a word, or a scheduled run; any pending one with no TITLE_PART.
    Pure."""
    part = str(title_part or "").strip()
    for run in runs or []:
        if not isinstance(run, dict) or str(run.get("status") or "") not in PENDING:
            continue
        if not part or run.get("event") == "schedule":
            return True
        if part in str(run.get("display_title") or "").split():
            return True
    return False


def central():
    """The central repository: CENTRAL, else the owner's .github, else
    org.yml's."""
    if os.environ.get("CENTRAL"):
        return os.environ["CENTRAL"]
    if os.environ.get("GITHUB_REPOSITORY_OWNER"):
        return f"{os.environ['GITHUB_REPOSITORY_OWNER']}/.github"
    sys.path.insert(0, HERE)
    import org  # noqa: E402  the organisation's central repository (#568)
    return org.CENTRAL


def gh(*args):
    r = subprocess.run(["gh", *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[:300] or f"gh exit {r.returncode}")
    return r.stdout


def read_runs(repo, workflow, read=None):
    """WORKFLOW's newest runs in REPO, through READ (gh's stdout for its
    arguments); raises ValueError on a workflow that is no file name or an
    answer that is not the API's, RuntimeError on a read that fails."""
    if not WORKFLOW.fullmatch(str(workflow or "")) or not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", str(repo or "")) or ".." in repo:
        raise ValueError(f"no workflow file {workflow!r} of {repo!r}")
    got = json.loads((read or gh)("api", f"repos/{repo}/actions/workflows/{workflow}/runs?per_page={PER_PAGE}") or "{}")
    runs = got.get("workflow_runs") if isinstance(got, dict) else None
    if not isinstance(runs, list):
        raise ValueError("the answer lists no runs")
    return runs


def self_test():
    failed = 0

    def check(name, got, want):
        nonlocal failed
        print(("ok   " if got == want else "FAIL ") + name + ("" if got == want else f": got {got!r}, want {want!r}"))
        failed |= got != want

    q = lambda title, status="queued", event="workflow_dispatch": {"status": status, "display_title": title, "event": event}  # noqa: E731
    check("a queued run for the repository covers it", covers([q("Sweep · o/r 1")], "o/r"), True)
    check("one under way does not", covers([q("Sweep · o/r 1", "in_progress")], "o/r"), False)
    check("another repository's does not, nor a longer name", (covers([q("Sweep · o/rr 1")], "o/r"), covers([q("Sweep · o/r-2")], "o/r")), (False, False))
    check("the scheduled run covers every repository", covers([q("Sweep", event="schedule")], "o/r"), True)
    check("no title part: any pending run", (covers([q("x", "waiting")], ""), covers([], "")), (True, False))
    check("a read: the newest runs of the workflow", read_runs("o/.github", "a.yml", lambda *a: json.dumps({"workflow_runs": [a[1]]})),
          ["repos/o/.github/actions/workflows/a.yml/runs?per_page=50"])
    for bad in ("../a.yml", "a", "a.yml/x"):
        try:
            read_runs("o/.github", bad, lambda *a: "{}")
            check(f"{bad!r}: refused", False, True)
        except ValueError:
            check(f"{bad!r}: refused", True, True)
    return 1 if failed else 0


def main(argv):
    if argv[:1] == ["--test"]:
        return self_test()
    if argv[:1] != ["covers"] or len(argv) not in (2, 3):
        print(__doc__, file=sys.stderr)
        return 64
    workflow, part = argv[1], (argv[2] if len(argv) == 3 else "")
    repo = central()
    try:
        runs = read_runs(repo, workflow)
    except (RuntimeError, ValueError, OSError) as err:
        print(f"The pending runs of {workflow} could not be read ({str(err)[:200]}): it is asked all the same.")
        return 2
    if covers(runs, part):
        print(f"A run of {workflow} is already pending{' for ' + part if part else ''}: none is asked again.")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
