#!/usr/bin/env python3
"""The pull request engine's reads and checks (#1610).

pull-request-engine.yml runs on `workflow_run` of "Pull request" and "Pull
request edited", so always from main's YAML, and reads the pull request as
data. The `pull_request` run holds no secret; its `record` job leaves two
lines in the artifact `pull-request-event`: the pull request's number and
the event's action.

  pr-run.py read FILE    FILE is the artifact (missing: no record). The
                         number (digits only) and the action (a fixed list)
                         are all it trusts of it: the pull request comes
                         from the API, and is accepted only when its head
                         is the run's head (`workflow_run.head_sha`), its
                         head repository is this one (never a fork's), it
                         is open, and the run's event was `pull_request`.
                         A run that has a `review` job of its own (a pull
                         request still on the old YAML) is left to it.
                         Writes the outputs to GITHUB_OUTPUT: go, why, fork,
                         current, kind (push or edited), the pull request's
                         fields, each gate's result from the run's jobs,
                         and what the engine runs (review, autopilot,
                         gate-failed, round-of).
  pr-run.py start        posts `review / Claude review` in_progress on the
                         head (HEAD_SHA), its details the engine's run, so
                         what looks for the review's run by name finds it
                         while it runs; its id goes to GITHUB_OUTPUT as
                         `ids` (name -> id, JSON)
  pr-run.py mirror       one check run on the head for each job of the
                         engine's run (RUN_ID, its latest attempt) but its
                         own (`engine · …`), under the job's name, with its
                         conclusion and its details (the job's page in the
                         engine's run); the one `start` posted (IDS) is
                         completed in place. On a fork's head (FORK=true),
                         the one check its review leaves today, skipped.
  pr-run.py head         the head merge-verdict.yml decides on, from the
                         completed run it runs on (WORKFLOW, TITLE, RUN_HEAD):
                         the engine's run is titled by the pull request's
                         head (its own head_sha is main's); any other run's
                         head is its own. Writes `sha` to GITHUB_OUTPUT,
                         empty when the engine's run was not a pull
                         request's.
  pr-run.py --test

A job of a `workflow_run` run reports on main's commit, never on the pull
request's head: this is how the review's and the merge decision's checks
stay on the head, under the names they have today, from GitHub Actions'
App with the run's own GITHUB_TOKEN (`checks: write`, no secret).
"""
import json
import os
import re
import secrets
import subprocess
import sys

ACTIONS = ("opened", "synchronize", "reopened", "ready_for_review", "edited")
KINDS = {"Pull request": "push", "Pull request edited": "edited"}
MAX_BYTES = 64
# The gates the review waits on, by job name in the run: the reusable's
# caller job id, its jobs named `<id> / <name>`, or the job's own name.
GATES = {
    "conventions": ("conventions / ",),
    "actionlint": ("=actionlint",),
    "scripts": ("=Scripts (self-tests)",),
    "security-gate": ("security-gate / ", "=security-gate"),
    "test-first": ("test-first / ", "=test-first"),
}
PUSH_GATES = ("conventions", "actionlint", "scripts", "security-gate")
EDITED_GATES = ("conventions",)
REVIEW_CHECK = "review / Claude review"
OWN = "engine · "
BRANCH_RULE = re.compile(r"^[a-z]+!?/([0-9]+)-")


class Refused(Exception):
    pass


def parse(raw):
    """(number, action) of the artifact's bytes; Refused unless two lines,
    the number digits only and the action one of ACTIONS. Pure."""
    if raw is None:
        raise Refused("no record of the pull request's run")
    if len(raw) > MAX_BYTES:
        raise Refused("the record is too long")
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        raise Refused("the record is not ASCII")
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines = lines[:-1]
    if len(lines) != 2:
        raise Refused(f"the record has {len(lines)} lines, not 2")
    number, action = lines
    if not re.fullmatch(r"[1-9][0-9]{0,8}", number):
        raise Refused("the record's number is not a pull request's")
    if action not in ACTIONS:
        raise Refused("the record's action is not one the engine runs on")
    return number, action


def result(jobs, patterns):
    """A caller job's result as `needs.<id>.result` gives it, from the jobs
    of the run whose name matches: failure, cancelled, success, or skipped
    (none ran, or none is there). Pure."""
    seen = []
    for j in jobs or []:
        name = str(j.get("name") or "")
        if any(name == p[1:] if p.startswith("=") else name.startswith(p) for p in patterns):
            c = j.get("conclusion") or ("cancelled" if j.get("status") == "completed" else "")
            seen.append({"timed_out": "cancelled", "neutral": "success", "action_required": "failure",
                         "startup_failure": "failure", "stale": "cancelled"}.get(c, c))
    for want in ("failure", "cancelled", "success"):
        if want in seen:
            return want
    return "skipped"


def own_jobs(jobs):
    """JOBS without the copies `mirror` left on the head: GitHub lists a
    check run posted there as a job of the pull request's run, but its page
    is the check's, not one of an Actions run. Pure."""
    return [j for j in jobs or [] if not j.get("html_url") or "/actions/runs/" in j["html_url"]]


def legacy(jobs):
    """The run has a review of its own: a pull request whose YAML is still
    the one before #1610. Pure."""
    return any(str(j.get("name") or "") == "review" or str(j.get("name") or "").startswith("review / ") for j in jobs or [])


def accept(number, action, pr, run, workflow, repo, jobs, bot):
    """The engine's outputs for the run RUN of WORKFLOW and the pull request
    PR the API returned; `go` is true only when the engine acts. Pure."""
    head_repo = ((pr or {}).get("head") or {}).get("repo") or {}
    run_repo = (run.get("head_repository") or {}).get("full_name")
    kind = KINDS.get(workflow, "")
    out = {"go": "false", "why": "", "fork": "false", "current": "", "kind": kind, "number": number or "",
           "action": action or "", "head-sha": str(run.get("head_sha") or "")}
    gates = PUSH_GATES if kind == "push" else EDITED_GATES
    for g, patterns in GATES.items():
        out[g] = result(jobs, patterns)
    gates_ok = all(out[g] == "success" for g in gates)
    out["gates-ok"] = "true" if gates_ok else "false"
    if run.get("event") != "pull_request":
        out["why"] = "the run is not a pull request's"
        return out
    if not kind:
        out["why"] = f"the run is of {workflow!r}, not of the pull request's workflows"
        return out
    if run_repo != repo or (head_repo.get("full_name") not in (None, repo)):
        # #1610 C6: a fork's code never meets a secret; its review is
        # skipped, as it is today, and its check says so.
        out.update(fork="true", why="a fork's pull request: the engine runs nothing for it")
        return out
    if legacy(jobs):
        out["why"] = f"the run has its own review (its YAML is older than #1610): the engine leaves it to it"
        return out
    if not isinstance(pr, dict) or str(pr.get("number")) != number:
        out["why"] = f"the API returned no pull request #{number}"
        return out
    if head_repo.get("full_name") != repo:
        out["why"] = f"#{number}'s head repository is not {repo}"
        return out
    if pr.get("state") != "open":
        out["why"] = f"#{number} is not open"
        return out
    head = (pr.get("head") or {}).get("sha")
    if not run.get("head_sha") or head != run.get("head_sha"):
        out.update(current="false", why=f"{str(run.get('head_sha'))[:12]} is no longer the head of #{number}: the head's run acts")
        return out
    labels = [str(lb.get("name") or "") for lb in pr.get("labels") or [] if isinstance(lb, dict)]
    user = pr.get("user") or {}
    autopilot = "autopilot" in labels and bool(bot) and user.get("login") == bot
    draft = bool(pr.get("draft"))
    m = BRANCH_RULE.match(str((pr.get("head") or {}).get("ref") or ""))
    # #820: an autopilot pull request marked ready: the push that follows,
    # with the ready commit, starts the one review.
    review = gates_ok and not (kind == "push" and action == "ready_for_review" and autopilot)
    failed = kind == "push" and any(out[g] in ("failure", "cancelled") for g in PUSH_GATES + ("test-first",))
    out.update({
        "go": "true", "why": f"#{number} at {head[:12]} ({action})", "current": "true",
        "head-ref": str((pr.get("head") or {}).get("ref") or ""),
        "base-sha": str((pr.get("base") or {}).get("sha") or ""),
        "base-ref": str((pr.get("base") or {}).get("ref") or ""),
        "draft": "true" if draft else "false",
        "labels": ",".join(labels),
        "author": str(user.get("login") or ""),
        "author-type": str(user.get("type") or ""),
        "author-association": str(pr.get("author_association") or ""),
        "title": str(pr.get("title") or ""),
        "autopilot": "true" if autopilot else "false",
        "review": "true" if review else "false",
        "gate-failed": "true" if failed else "false",
        "round-of": m.group(1) if m else "",
    })
    return out


ENGINE = "Pull request engine"


def head_of(workflow, title, run_head):
    """The head merge-verdict.yml decides on: the engine's run's title (a
    commit's SHA, else nothing), any other run's head_sha. Pure."""
    if workflow == ENGINE:
        return title if re.fullmatch(r"[0-9a-f]{40}", str(title or "")) else ""
    return str(run_head or "")


def start_payload(head, run_url):
    """The review's in_progress check on the head. Pure."""
    return {"name": REVIEW_CHECK, "head_sha": head, "status": "in_progress", "details_url": run_url,
            "output": {"title": "Running", "summary": f"The review runs in the pull request engine: {run_url} (#1610)."}}


def mirror_payloads(jobs, head, run_url, run_id, ids):
    """[(method, path suffix, body)]: one check for each job of the engine's
    run but its own; one `start` posted (IDS, name -> id) is patched. Pure."""
    out = []
    for j in jobs or []:
        name = str(j.get("name") or "")
        if not name or name.startswith(OWN):
            continue
        conclusion = j.get("conclusion") or "cancelled"
        body = {"name": name, "status": "completed", "conclusion": conclusion,
                "details_url": j.get("html_url") or run_url, "external_id": str(run_id),
                "output": {"title": conclusion, "summary": f"Mirrored from the pull request engine's run {run_url} (#1610)."}}
        if name in (ids or {}):
            out.append(("PATCH", f"check-runs/{ids[name]}", body))
        else:
            out.append(("POST", "check-runs", dict(body, head_sha=head)))
    return out


def fork_payloads(head, gates_ok, run_url, run_id):
    """A fork's head: the check its review leaves today, skipped (#1610 C6):
    the reusable's when its gates passed, else the caller's. Pure."""
    name = REVIEW_CHECK if gates_ok else "review"
    return [("POST", "check-runs", {"name": name, "head_sha": head, "status": "completed", "conclusion": "skipped",
                                    "details_url": run_url, "external_id": str(run_id),
                                    "output": {"title": "skipped", "summary": "A fork's pull request: no review runs with the engine's keys (#1610)."}})]


def gh(*args, data=None):
    got = subprocess.run(["gh", *args], input=data, capture_output=True, text=True)
    if got.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args[:2])}: {got.stderr.strip()[:300]}")
    return got.stdout


def jobs_of(repo, run, latest=True):
    flt = "&filter=latest" if latest else ""
    pages = json.loads(gh("api", f"repos/{repo}/actions/runs/{run}/jobs?per_page=100{flt}", "--paginate", "--slurp") or "[]")
    return own_jobs([j for page in pages for j in page.get("jobs") or []])


def event_file():
    path = os.environ.get("GITHUB_EVENT_PATH", "")
    if not path or not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh) or {}


def write_outputs(out):
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as fh:
        for k, v in out.items():
            v = str(v)
            if "\n" in v or "\r" in v:
                v = " ".join(v.split())
            end = "dx-" + secrets.token_hex(16)
            fh.write(f"{k}<<{end}\n{v}\n{end}\n")


def read(path, repo):
    raw = None
    if path and os.path.isfile(path):
        with open(path, "rb") as fh:
            raw = fh.read(MAX_BYTES + 1)
    event = event_file()
    run = event.get("workflow_run") or {}
    workflow = run.get("name") or ""
    jobs = jobs_of(repo, run["id"]) if run.get("id") else []
    number = action = ""
    pr = None
    run_repo = (run.get("head_repository") or {}).get("full_name")
    try:
        number, action = parse(raw)
    except Refused as err:
        # A run with no record is a fork's, or one whose YAML is older than
        # #1610 and has its own review; any other is refused aloud.
        if run_repo == repo and not legacy(jobs):
            raise
        print(f"::notice::{err}")
    if number and run_repo == repo:
        pr = json.loads(gh("api", f"repos/{repo}/pulls/{number}"))
    out = accept(number, action, pr, run, workflow, repo, jobs, os.environ.get("DX_BOT_LOGIN", ""))
    write_outputs(out)
    print(f"{workflow} run {run.get('html_url') or run.get('id')}: go={out['go']}: {out['why']}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(f"Pull request engine (#1610): {workflow} run {run.get('html_url') or run.get('id')}, "
                     f"head {out['head-sha'][:12]}: {'acts' if out['go'] == 'true' else 'nothing to do'}, {out['why']}\n")
    return out


def post(repo, method, path, body):
    return json.loads(gh("api", "-X", method, f"repos/{repo}/{path}", "--input", "-", data=json.dumps(body)))


def run_url_of(repo):
    return f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{repo}/actions/runs/{os.environ.get('GITHUB_RUN_ID', '')}"


def start(repo):
    got = post(repo, "POST", "check-runs", start_payload(os.environ["HEAD_SHA"], run_url_of(repo)))
    write_outputs({"ids": json.dumps({REVIEW_CHECK: got.get("id")})})
    print(f"{got.get('name')}: {got.get('status')}")


def mirror(repo):
    head, run_id = os.environ["HEAD_SHA"], os.environ.get("GITHUB_RUN_ID", "")
    if not re.fullmatch(r"[0-9a-f]{40}", head):
        raise Refused("the head is not a commit's SHA")
    url = run_url_of(repo)
    if os.environ.get("FORK") == "true":
        calls = fork_payloads(head, os.environ.get("GATES_OK") == "true", url, run_id)
    else:
        try:
            ids = json.loads(os.environ.get("IDS") or "{}")
        except ValueError:
            ids = {}
        calls = mirror_payloads(jobs_of(repo, run_id), head, url, run_id, ids if isinstance(ids, dict) else {})
    failed = 0
    for method, path, body in calls:
        try:
            got = post(repo, method, path, body)
            print(f"{got.get('name')}: {got.get('status')} {got.get('conclusion') or ''}")
        except RuntimeError as err:
            failed = 1
            print(f"::warning::{body['name']} could not be mirrored on {head[:12]}: {err}")
    return failed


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

    ok("parse: two lines", parse(b"12\nsynchronize\n"), ("12", "synchronize"))
    for raw in (None, b"012\nopened\n", b"12x\nopened\n", b"$(id)\nopened\n", b"12\nlabeled\n", b"12\n",
                b"12\nopened\nmore\n", b"1234567890\nopened\n", b"12\nopened\n" + b" " * 100, b"\xff\nopened\n"):
        ok(f"parse refuses {raw if raw is None else raw[:20]!r}", refused(parse, raw), True)
    jobs = [{"name": "conventions / Conventions (branch, title, commits)", "conclusion": "success"},
            {"name": "conventions / Docs (links and names)", "conclusion": "skipped"},
            {"name": "actionlint", "conclusion": "success"}, {"name": "Scripts (self-tests)", "conclusion": "success"},
            {"name": "security-gate / Security gate", "conclusion": "success"}, {"name": "test-first / Test first", "conclusion": "failure"}]
    ok("result: success among skipped", result(jobs, GATES["conventions"]), "success")
    ok("result: a failure", result(jobs, GATES["test-first"]), "failure")
    ok("result: a timeout is cancelled", result([{"name": "actionlint", "conclusion": "timed_out"}], GATES["actionlint"]), "cancelled")
    ok("result: none is skipped", result([], GATES["scripts"]), "skipped")
    ok("result: a shard is not the gate", result([{"name": "Scripts (self-tests) / shard 1 of 5", "conclusion": "failure"}], GATES["scripts"]), "skipped")
    sha = "a" * 40
    run = {"event": "pull_request", "head_sha": sha, "head_repository": {"full_name": "o/r"}}
    pr = {"number": 12, "state": "open", "draft": False, "title": "feat: x", "author_association": "MEMBER",
          "user": {"login": "bot[bot]", "type": "Bot"}, "labels": [{"name": "autopilot"}],
          "head": {"sha": sha, "ref": "feat/1610-x", "repo": {"full_name": "o/r"}}, "base": {"sha": "b" * 40, "ref": "main"}}
    out = accept("12", "synchronize", pr, run, "Pull request", "o/r", jobs, "bot[bot]")
    ok("accept: the run's own pull request", (out["go"], out["current"], out["kind"], out["autopilot"], out["round-of"]), ("true", "true", "push", "true", "1610"))
    ok("accept: its gates", (out["review"], out["gate-failed"], out["test-first"]), ("true", "true", "failure"))
    ok("accept: its fields", (out["base-sha"], out["labels"], out["author"], out["draft"]), ("b" * 40, "autopilot", "bot[bot]", "false"))
    ok("accept: ready on the autopilot's waits for the push", accept("12", "ready_for_review", pr, run, "Pull request", "o/r", jobs, "bot[bot]")["review"], "false")
    ok("accept: an edit reads conventions only", accept("12", "edited", pr, run, "Pull request edited", "o/r", jobs[:2], "bot[bot]")
       ["review"], "true")
    ok("accept: an edit fails no gate", accept("12", "edited", pr, run, "Pull request edited", "o/r", jobs, "bot[bot]")["gate-failed"], "false")
    stale = accept("12", "synchronize", dict(pr, head=dict(pr["head"], sha="c" * 40)), run, "Pull request", "o/r", jobs, "bot[bot]")
    ok("accept: a stale head stops", (stale["go"], stale["current"]), ("false", "false"))
    fork = accept("", "", None, dict(run, head_repository={"full_name": "f/r"}), "Pull request", "o/r", jobs, "bot[bot]")
    ok("accept: a fork's run does nothing", (fork["go"], fork["fork"]), ("false", "true"))
    forkpr = accept("12", "opened", dict(pr, head=dict(pr["head"], repo={"full_name": "f/r"})), run, "Pull request", "o/r", jobs, "bot[bot]")
    ok("accept: a fork's head repository does nothing", (forkpr["go"], forkpr["fork"]), ("false", "true"))
    for name, args in (("a closed one", ("12", "opened", dict(pr, state="closed"), run, "Pull request")),
                       ("another number", ("13", "opened", pr, run, "Pull request")),
                       ("a push run", ("12", "opened", pr, dict(run, event="push"), "Pull request")),
                       ("another workflow", ("12", "opened", pr, run, "Issues"))):
        ok(f"accept refuses {name}", accept(*args, "o/r", jobs, "bot[bot]")["go"], "false")
    ok("accept: an old YAML's run keeps its review", accept("12", "opened", pr, run, "Pull request", "o/r",
                                                            jobs + [{"name": "review / Claude review", "conclusion": "success"}], "bot[bot]")["go"], "false")
    ok("accept: someone else's is no autopilot", accept("12", "opened", dict(pr, user={"login": "x"}), run, "Pull request", "o/r", jobs, "bot[bot]")["autopilot"], "false")
    eng = [{"name": "engine · read", "conclusion": "success"}, {"name": "review / Claude review", "conclusion": "failure", "html_url": "https://x/actions/runs/9/job/1"},
           {"name": "auto-merge / Decide", "conclusion": "success", "html_url": "u"}, {"name": "screenshots", "conclusion": "skipped", "html_url": "v"}]
    calls = mirror_payloads(eng, sha, "https://x/actions/runs/9", 9, {REVIEW_CHECK: 5})
    ok("mirror: each job but its own", [(m, p, b["name"], b["conclusion"]) for m, p, b in calls],
       [("PATCH", "check-runs/5", REVIEW_CHECK, "failure"), ("POST", "check-runs", "auto-merge / Decide", "success"), ("POST", "check-runs", "screenshots", "skipped")])
    ok("mirror: on the head, the job's page", (calls[1][2]["head_sha"], calls[0][2]["details_url"]), (sha, "https://x/actions/runs/9/job/1"))
    ok("start: in progress on the head", (start_payload(sha, "u")["status"], start_payload(sha, "u")["name"]), ("in_progress", REVIEW_CHECK))
    ok("fork: the review skipped", [b["name"] for _, _, b in fork_payloads(sha, True, "u", 9)], [REVIEW_CHECK])
    ok("fork: the caller skipped when a gate failed", [b["conclusion"] for _, _, b in fork_payloads(sha, False, "u", 9)], ["skipped"])
    ok("head: the engine's title", head_of(ENGINE, sha, "b" * 40), sha)
    ok("head: not a pull request's", head_of(ENGINE, "not a pull request", "b" * 40), "")
    ok("head: the pipeline's own", head_of("Pull request", "x", sha), sha)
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
        if argv == ["start"]:
            start(repo)
            return 0
        if argv == ["mirror"]:
            return mirror(repo)
        if argv == ["head"]:
            sha = head_of(os.environ.get("WORKFLOW", ""), os.environ.get("TITLE", ""), os.environ.get("RUN_HEAD", ""))
            write_outputs({"sha": sha})
            print(f"the head: {sha or 'none (not a pull request)'}")
            return 0
    except (Refused, OSError, RuntimeError, ValueError, KeyError) as err:
        print(f"::error::The pull request engine, refused: {err}. Nothing was done.")
        return 1
    print(__doc__, file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
