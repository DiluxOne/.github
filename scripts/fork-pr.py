#!/usr/bin/env python3
"""A fork's pull request, through GitHub's two-step pattern (#1043).

The engine never runs on `pull_request_target` (GitHub blocks it in public
repositories unless a policy allows it). A fork's `pull_request` run has no
secrets: its one job, `fork-record` (fork-pull-request.yml, mode
`pull_request`), writes the pull request's number and the event's action to
the artifact `fork-pull-request`, and nothing else. issues-fork.yml, on
`workflow_run` of that run, from the default branch and with the secrets,
reads the artifact here and does the work from the pull request's metadata,
never its code.

  fork-pr.py read FILE       the artifact, checked: the number as digits
                             (^[1-9][0-9]{0,8}$), the action one of
                             opened, reopened, synchronize, closed; then the
                             pull request through the API, accepted only
                             when its head SHA and head repository are the
                             ones GitHub recorded on the workflow_run
                             (GITHUB_EVENT_PATH) and that repository is not
                             this one (GITHUB_REPOSITORY), and a `closed`
                             only when the API says it is. Writes number,
                             action and sweep (merged into the default
                             branch) to GITHUB_OUTPUT. Anything else fails
                             and writes nothing.
  fork-pr.py event N ACTION  the event claim.py reads, {action,
                             pull_request, repository}, rebuilt from the API,
                             on stdout: claim.py event takes it through
                             DX_EVENT_PATH and DX_EVENT_NAME=pull_request.
  fork-pr.py --test

The pull request's branch name, title and body never reach a shell: they
stay inside the JSON the API returns, which only Python reads.
"""
import json
import os
import re
import subprocess
import sys

NUMBER = re.compile(r"^[1-9][0-9]{0,8}$")
ACTIONS = ("opened", "reopened", "synchronize", "closed")
# The artifact is two short lines: more is not ours.
MAX_BYTES = 64


class Refused(Exception):
    pass


def gh_json(*args):
    out = subprocess.run(["gh", *args], capture_output=True, text=True)
    if out.returncode != 0:
        raise Refused(f"gh {' '.join(args[:2])} failed: {out.stderr.strip()[:200]}")
    try:
        return json.loads(out.stdout)
    except ValueError:
        raise Refused("GitHub's answer is not JSON")


def checked(number, action):
    """(number, action) when both are what a pull request's event can be;
    Refused otherwise. Pure."""
    if not isinstance(number, str) or not NUMBER.match(number):
        raise Refused(f"the number {number!r:.40} is not a pull request's")
    if action not in ACTIONS:
        raise Refused(f"the action {action!r:.40} is not one of {', '.join(ACTIONS)}")
    return number, action


def parse(raw):
    """(number, action) from the artifact's bytes; Refused when it is not
    two lines of them. Pure."""
    if len(raw) > MAX_BYTES:
        raise Refused(f"the artifact is {len(raw)} bytes, more than {MAX_BYTES}")
    try:
        lines = raw.decode("ascii").splitlines()
    except UnicodeDecodeError:
        raise Refused("the artifact is not ASCII")
    if len(lines) != 2:
        raise Refused(f"the artifact has {len(lines)} lines, not 2")
    return checked(lines[0], lines[1])


def accept(number, action, pr, run, repo, default_branch):
    """{number, action, sweep} for a pull request the API returned (PR) that
    the workflow_run (RUN) speaks for; Refused otherwise. Pure."""
    if not isinstance(pr, dict) or str(pr.get("number")) != number:
        raise Refused(f"the API returned no pull request #{number}")
    head = pr.get("head") or {}
    head_repo = (head.get("repo") or {}).get("full_name")
    run_repo = (run.get("head_repository") or {}).get("full_name")
    if not run.get("head_sha") or head.get("sha") != run.get("head_sha"):
        raise Refused(f"#{number}'s head is not the run's ({str(run.get('head_sha'))[:12]})")
    if not run_repo or head_repo != run_repo:
        raise Refused(f"#{number}'s head repository is not the run's")
    if head_repo == repo:
        raise Refused(f"#{number} is from a branch of {repo}: issues.yml has it on pull_request")
    if action == "closed" and pr.get("state") != "closed":
        raise Refused(f"#{number} is not closed")
    sweep = action == "closed" and pr.get("merged") is True and (pr.get("base") or {}).get("ref") == default_branch
    return {"number": number, "action": action, "sweep": "true" if sweep else "false"}


def event_file():
    path = os.environ.get("GITHUB_EVENT_PATH", "")
    if not path or not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh) or {}


def read(path, repo):
    with open(path, "rb") as fh:
        raw = fh.read(MAX_BYTES + 1)
    number, action = parse(raw)
    event = event_file()
    run = event.get("workflow_run") or {}
    pr = gh_json("api", f"repos/{repo}/pulls/{number}")
    out = accept(number, action, pr, run, repo, (event.get("repository") or {}).get("default_branch") or "")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            fh.write("".join(f"{k}={v}\n" for k, v in out.items()))
    run_url = run.get("html_url") or f"run {run.get('id', '?')}"
    print(f"#{number} ({action}) from {(run.get('head_repository') or {}).get('full_name')}, for the Issues run {run_url}: sweep={out['sweep']}")
    return out


def event(number, action, repo):
    number, action = checked(number, action)
    pr = gh_json("api", f"repos/{repo}/pulls/{number}")
    if not isinstance(pr, dict) or str(pr.get("number")) != number:
        raise Refused(f"the API returned no pull request #{number}")
    repository = event_file().get("repository") or {"full_name": repo}
    return {"action": action, "pull_request": pr, "repository": repository}


def self_test():
    failed = 0

    def ok(name, got, want):
        nonlocal failed
        print(("ok   " if got == want else "FAIL ") + name + ("" if got == want else f": got {got!r}, want {want!r}"))
        failed |= got != want

    def refused(fn, *args):
        try:
            fn(*args)
        except Refused:
            return True
        return False

    ok("parse: two lines", parse(b"12\nopened\n"), ("12", "opened"))
    for raw in (b"012\nopened\n", b"12x\nopened\n", b"$(id)\nopened\n", b"12\nlabeled\n", b"12\n", b"12\nopened\nmore\n",
                b"1234567890\nopened\n", b"12\nopened\n" + b" " * 100, b"\xff\nopened\n"):
        ok(f"parse refuses {raw[:20]!r}", refused(parse, raw), True)
    run = {"head_sha": "a" * 40, "head_repository": {"full_name": "f/r"}}
    pr = {"number": 12, "state": "open", "merged": False, "head": {"sha": "a" * 40, "repo": {"full_name": "f/r"}}, "base": {"ref": "main"}}
    ok("accept: the run's pull request", accept("12", "opened", pr, run, "o/r", "main"), {"number": "12", "action": "opened", "sweep": "false"})
    merged = dict(pr, state="closed", merged=True)
    ok("accept: merged into the default branch sweeps", accept("12", "closed", merged, run, "o/r", "main")["sweep"], "true")
    ok("accept: merged elsewhere does not", accept("12", "closed", dict(merged, base={"ref": "dev"}), run, "o/r", "main")["sweep"], "false")
    ok("accept: closed and not merged does not", accept("12", "closed", dict(pr, state="closed"), run, "o/r", "main")["sweep"], "false")
    for name, args in (("another head", (dict(pr, head={"sha": "b" * 40, "repo": {"full_name": "f/r"}}), run, "o/r")),
                       ("another head repository", (dict(pr, head={"sha": "a" * 40, "repo": {"full_name": "g/r"}}), run, "o/r")),
                       ("a same-repository head", (dict(pr, head={"sha": "a" * 40, "repo": {"full_name": "o/r"}}),
                                                   dict(run, head_repository={"full_name": "o/r"}), "o/r")),
                       ("a run with no head", (pr, {}, "o/r")),
                       ("another number", (dict(pr, number=13), run, "o/r"))):
        ok(f"accept refuses {name}", refused(accept, "12", "opened", *args, "main"), True)
    ok("accept refuses a closed the API does not confirm", refused(accept, "12", "closed", pr, run, "o/r", "main"), True)
    print("all tests passed" if not failed else "some tests failed")
    return 1 if failed else 0


def main(argv):
    if argv == ["--test"]:
        return self_test()
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    try:
        if len(argv) == 2 and argv[0] == "read":
            read(argv[1], repo)
            return 0
        if len(argv) == 3 and argv[0] == "event":
            print(json.dumps(event(argv[1], argv[2], repo)))
            return 0
    except (Refused, OSError) as err:
        print(f"::error::A fork's pull request, refused: {err}. Nothing was done.")
        return 1
    print(__doc__, file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
