"""#1630: the engine spends less of its API budget on calls that change
nothing. Each criterion keeps what is written, who is mentioned and which
token is used as today; only calls whose answer is already known are left
out."""
import importlib.util
import inspect
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REPO = "o/r"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def workflow(name):
    return (ROOT / ".github/workflows" / name).read_text(encoding="utf-8")


# --- C1: the runs of a pass ------------------------------------------------

RUNS = {"in_progress": ["11", "12"], "queued": ["13"]}
JOBS = {"11": ["Autopilot (continue) · may it run · #7", "Autopilot (continue) · the agent"],
        "12": ["Autopilot (start) · may it run · #8"],
        "13": ["review / Claude review"]}
OLD = "2026-01-01T00:00:00Z"  # a run created long ago: its list of jobs is whole


def now_iso():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class GitHub:
    """gh stood in: the runs queued or in progress and each run's jobs, with
    every call kept."""

    def __init__(self, runs=None, jobs=None, created=None):
        self.runs, self.jobs, self.calls = dict(runs or RUNS), dict(jobs or JOBS), []
        self.created = dict(created or {})

    def __call__(self, *args, input_text=None):
        self.calls.append(args)
        if args[:2] == ("run", "list"):
            status = args[args.index("--status") + 1]
            assert "databaseId,createdAt" in args, args
            return "".join(f"{r} {self.created.get(r, OLD)}\n" for r in self.runs.get(status, []))
        m = re.match(rf"repos/{REPO}/actions/runs/(\d+)/jobs", args[1])
        assert m, args
        return "".join(f"{n}\n" for n in self.jobs.get(m.group(1), []))

    def lists(self):
        return [c for c in self.calls if c[:2] == ("run", "list")]

    def jobs_of(self, rid):
        return [c for c in self.calls if c[0] == "api" and f"/runs/{rid}/jobs" in c[1]]


def busy(gh, number, monkeypatch, cache, fresh=False):
    monkeypatch.setenv("DX_RUNS_CACHE", str(cache))
    if fresh:
        monkeypatch.setenv("DX_RUNS_FRESH", "1")
    else:
        monkeypatch.delenv("DX_RUNS_FRESH", raising=False)
    ap = load("autopilot_1630", "scripts/autopilot.py")
    assert "cache" in inspect.signature(ap.runs_busy).parameters, "runs_busy takes the pass's cache"
    return ap.runs_busy(REPO, number, gh, cache=str(cache))


def test_c1_each_runs_jobs_are_read_once_in_a_pass(tmp_path, monkeypatch):
    gh, cache = GitHub(), tmp_path / "runs.json"
    assert busy(gh, 7, monkeypatch, cache) == ["11"]
    assert busy(gh, 8, monkeypatch, cache) == ["12"]
    assert busy(gh, 9, monkeypatch, cache) == []
    for rid in ("11", "12", "13"):
        assert len(gh.jobs_of(rid)) == 1, (rid, gh.calls)
    # The state too, within the pass, when nothing starts.
    assert len(gh.lists()) == 2, gh.calls


def test_c1_the_state_is_read_again_just_before_a_start(tmp_path, monkeypatch):
    gh, cache = GitHub(), tmp_path / "runs.json"
    assert busy(gh, 8, monkeypatch, cache) == ["12"]
    # A run of #9 started since: the cached state does not have it, the
    # fresh read just before a start does, and only its jobs are read.
    gh.runs["queued"] = ["13", "14"]
    gh.jobs["14"] = ["Autopilot (fix) · may it run · #9"]
    assert busy(gh, 9, monkeypatch, cache, fresh=True) == ["14"]
    assert len(gh.lists()) == 4, gh.calls
    # 11 and 12 have their prep job, 13 (a review, not the autopilot's) was
    # read when it was old: all are kept, each run's jobs read once.
    assert [len(gh.jobs_of(r)) for r in ("11", "12", "13", "14")] == [1, 1, 1, 1]


def test_c1_a_run_not_the_autopilots_is_read_once_even_with_fresh_reads(tmp_path, monkeypatch):
    # The review of #1811: a run that can never have a prep job (CI, a
    # review) is not read again by every fresh read of the pass.
    gh, cache = GitHub(), tmp_path / "runs.json"
    assert busy(gh, 9, monkeypatch, cache) == []
    for _ in range(3):
        assert busy(gh, 9, monkeypatch, cache, fresh=True) == []
    assert len(gh.jobs_of("13")) == 1, gh.calls


def test_c1_a_young_run_read_again_settles_once_old(tmp_path, monkeypatch):
    # A young run without a prep job is read again before a start; once it
    # is read old, its list is whole and kept.
    gh = GitHub(runs={"in_progress": ["31"]}, jobs={"31": ["ci / unit"]}, created={"31": now_iso()})
    cache = tmp_path / "runs.json"
    assert busy(gh, 9, monkeypatch, cache, fresh=True) == []
    assert busy(gh, 9, monkeypatch, cache, fresh=True) == []
    assert len(gh.jobs_of("31")) == 2, gh.calls
    gh.created["31"] = OLD
    assert busy(gh, 9, monkeypatch, cache, fresh=True) == []
    assert busy(gh, 9, monkeypatch, cache, fresh=True) == []
    assert len(gh.jobs_of("31")) == 3, gh.calls


def test_c1_prep_job_is_autopilots_own():
    # The review of #1811: claim.py's PREP_JOB and autopilot.py's
    # AUTOPILOT_PREP must name the same jobs.
    claim = load("claim_1630", "scripts/claim.py")
    ap = load("autopilot_1630_prep", "scripts/autopilot.py")
    assert claim.PREP_JOB.pattern == ap.AUTOPILOT_PREP.pattern


def test_c1_a_run_listed_before_its_prep_job_is_read_again_before_a_start(tmp_path, monkeypatch):
    # autopilot.yml is a reusable workflow: GitHub may list the caller's
    # job before the called prep job. The partial list is kept for the
    # pass, but the fresh read just before a start reads it again.
    gh = GitHub(runs={"in_progress": ["21"]}, jobs={"21": ["autopilot-start"]}, created={"21": now_iso()})
    cache = tmp_path / "runs.json"
    assert busy(gh, 9, monkeypatch, cache) == []
    gh.jobs["21"] = ["autopilot-start", "autopilot-start / Autopilot (start) · may it run · #9"]
    assert busy(gh, 9, monkeypatch, cache) == []  # within the pass: kept
    assert busy(gh, 9, monkeypatch, cache, fresh=True) == ["21"]
    assert len(gh.jobs_of("21")) == 2, gh.calls
    # Now it has its prep job: a later fresh read keeps it.
    assert busy(gh, 9, monkeypatch, cache, fresh=True) == ["21"]
    assert len(gh.jobs_of("21")) == 2, gh.calls


def test_c1_a_run_whose_jobs_are_not_listed_yet_is_read_again(tmp_path, monkeypatch):
    gh, cache = GitHub(jobs={"11": [], "12": [], "13": []}), tmp_path / "runs.json"
    assert busy(gh, 7, monkeypatch, cache) == []
    gh.jobs["11"] = ["Autopilot (continue) · may it run · #7"]
    assert busy(gh, 7, monkeypatch, cache) == ["11"]
    assert len(gh.jobs_of("11")) == 2


def test_c1_a_read_that_fails_still_raises(tmp_path, monkeypatch):
    def refused(*args, input_text=None):
        raise RuntimeError("HTTP 502")
    with pytest.raises(RuntimeError):
        busy(refused, 7, monkeypatch, tmp_path / "runs.json")


def test_c1_the_cache_is_one_repositorys(tmp_path, monkeypatch):
    gh, cache = GitHub(), tmp_path / "runs.json"
    assert busy(gh, 7, monkeypatch, cache) == ["11"]
    ap = load("autopilot_1630_other", "scripts/autopilot.py")
    assert "cache" in inspect.signature(ap.runs_busy).parameters
    other = []

    def elsewhere(*args, input_text=None):
        other.append(args)
        return "" if args[:2] == ("run", "list") else ""
    monkeypatch.setenv("DX_RUNS_CACHE", str(cache))
    assert ap.runs_busy("o/other", 7, elsewhere, cache=str(cache)) == []
    assert len([c for c in other if c[:2] == ("run", "list")]) == 2


def test_c1_without_a_cache_every_call_reads(monkeypatch, tmp_path):
    # Only the verb reads DX_RUNS_CACHE: another caller of runs_busy (a
    # split's end, the waiting view) reads GitHub every time.
    monkeypatch.setenv("DX_RUNS_CACHE", str(tmp_path / "runs.json"))
    gh = GitHub()
    ap = load("autopilot_1630_nocache", "scripts/autopilot.py")
    ap.runs_busy(REPO, 7, gh)
    ap.runs_busy(REPO, 7, gh)
    assert len(gh.jobs_of("11")) == 2


def test_c1_the_sweep_keeps_one_cache_per_pass_and_reads_fresh_before_a_start():
    import steps
    wf = workflow("autopilot-sweep.yml")
    for name in ("Bring each one in step", "Start a missed one"):
        body = steps.step("autopilot-sweep.yml", name)["run"]
        assert re.search(r'DX_RUNS_CACHE="\$\(mktemp -d "\$RUNNER_TEMP/[^"]*"\)/runs\.json"; export DX_RUNS_CACHE', body), name
    calls = re.findall(r"^.*\$\(.*autopilot\.py runs-busy\).*$", wf, re.M)
    fresh = [c for c in calls if "DX_RUNS_FRESH=1" in c]
    # main-red-retry, main-red-green, rerun, update, dropped, continue; the
    # continue asked again, and the start.
    assert len(fresh) == 8, calls
    assert len(calls) - len(fresh) == 1, "only the core's queue reads the pass's state"


# --- C2: a board whose text did not change ---------------------------------

def test_c2_an_unchanged_board_is_not_written(tmp_path):
    receipts = load("receipts_1630", "scripts/receipts.py")
    render = lambda st: "<!-- dx-board -->\n" + "".join(f"{k}={st[k]}\n" for k in sorted(st))
    reads, patches = [], []
    state = {"phase": "draft", "rounds": 2}
    body = render(state)

    def read(check):
        reads.append(check)
        return 5, body, "t1"

    def patch(cid, text):
        patches.append((cid, text))

    # The board as GitHub has it: its body is the rendered state.
    receipts.parse_state = lambda b: (dict(state), True)
    got = receipts.write_board(read, patch, render, {"rounds": 2}, nap=lambda s: None)
    assert patches == [], "the same text is never written again"
    assert reads == [False], "and it is not read again, before or after"
    assert got == {"phase": "draft", "rounds": 2}, "the state it returns is the one today's write returns"


def test_c2_a_changed_board_is_written_and_read_back(tmp_path):
    receipts = load("receipts_1630_changed", "scripts/receipts.py")
    render = lambda st: "<!-- dx-board -->\n" + "".join(f"{k}={st[k]}\n" for k in sorted(st))
    board = {"state": {"phase": "draft", "rounds": 1}}
    reads, patches = [], []

    def read(check):
        reads.append(check)
        return 5, render(board["state"]), "t1"

    def patch(cid, text):
        patches.append((cid, text))
        board["state"] = {"phase": "draft", "rounds": 2}

    receipts.parse_state = lambda b: ({"phase": "draft", "rounds": int(b.split("rounds=")[1].split()[0])}, True)
    got = receipts.write_board(read, patch, render, {"rounds": 2}, nap=lambda s: None)
    assert len(patches) == 1 and reads == [False, True, True]
    assert got == {"phase": "draft", "rounds": 2}


def refresh(monkeypatch, tmp_path, on_github):
    """autopilot.py's _refresh_board with gh stood in: the board on GitHub
    is ON_GITHUB; what it renders is `BOARD`."""
    import subprocess
    ap = load("autopilot_1630_refresh", "scripts/autopilot.py")
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        out = "the body" if cmd[0] == "gh" else "BOARD\n"
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")

    def gh(*args, **kw):
        calls.append(args)
        if args[0] == "api" and args[1].startswith(f"repos/{REPO}/issues/7/comments"):
            return "".join(json.dumps({"id": i, "body": b}) + "\n" for i, b in on_github)
        return ""

    monkeypatch.setattr(ap.subprocess, "run", run)
    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    ap._refresh_board(REPO, 7)
    return [c for c in calls if "PATCH" in c or c[:2] == ("issue", "comment")]


def test_c2_refresh_board_skips_the_same_text(monkeypatch, tmp_path):
    assert refresh(monkeypatch, tmp_path, [(3, "old"), (4, "BOARD")]) == []


def test_c2_refresh_board_writes_a_new_text(monkeypatch, tmp_path):
    assert refresh(monkeypatch, tmp_path, [(4, "BOARD before")]) == [("api", "-X", "PATCH", f"repos/{REPO}/issues/comments/4", "-f", "body=BOARD")]
    assert refresh(monkeypatch, tmp_path, [])[0][:2] == ("issue", "comment")


# --- C3: comments 100 at a time ----------------------------------------------

def test_c3_bot_comments_asks_for_100_at_a_time(monkeypatch):
    import subprocess
    receipts = load("receipts_1630_c3", "scripts/receipts.py")
    asked = []

    def run(cmd, **kw):
        asked.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
    monkeypatch.delenv("RECEIPTS_FIXTURE", raising=False)
    monkeypatch.setattr(receipts.subprocess, "run", run)
    receipts.bot_comments(REPO, 7)
    assert [a for c in asked for a in c if "/comments" in a] == [f"repos/{REPO}/issues/7/comments?per_page=100"]


def test_c3_refresh_board_asks_for_100_at_a_time(monkeypatch, tmp_path):
    import subprocess
    ap = load("autopilot_1630_c3", "scripts/autopilot.py")
    asked = []
    monkeypatch.setattr(ap.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout="B", stderr=""))
    monkeypatch.setattr(ap, "gh", lambda *a, **k: asked.append(a) or "")
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    ap._refresh_board(REPO, 7)
    assert [c[1] for c in asked if c[0] == "api" and "/comments" in c[1]] == [f"repos/{REPO}/issues/7/comments?per_page=100"]


@pytest.mark.parametrize("name", ["autopilot-sweep.yml", "issue-accepted.yml"])
def test_c3_the_workflows_board_reads_ask_for_100_at_a_time(name):
    reads = [l for l in workflow(name).splitlines() if "/comments" in l and "dx-board" in l and "gh api" in l]
    assert reads, name
    for line in reads:
        assert re.search(r'/comments\?per_page=100"', line), line


# --- C4: "What waits" unchanged ----------------------------------------------

def publish(monkeypatch, tmp_path, published, text):
    """waiting.py publish with gh stood in: PUBLISHED is the open view's
    body (None: no open view)."""
    waiting = load("waiting_1630", "scripts/waiting.py")
    calls = []

    def gh(*args, **kw):
        calls.append(args)
        if args[:2] == ("issue", "list"):
            return "" if published is None else json.dumps({"number": 12, "body": published})
        if args[:2] == ("issue", "create"):
            return "https://github.com/o/v/issues/13\n"
        return ""
    monkeypatch.setattr(waiting, "gh", gh)
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    waiting.publish(text, "o/v")
    writes = [c for c in calls if c[:2] in (("label", "create"), ("issue", "edit"), ("issue", "create"), ("issue", "pin"))]
    return writes, summary.read_text(encoding="utf-8")


def test_c4_the_same_view_writes_neither_the_issue_nor_its_label(monkeypatch, tmp_path, capsys):
    writes, summary = publish(monkeypatch, tmp_path, "# What waits\r\n\r\n| a | b |\r\n\r\n", "# What waits\n\n| a | b |\n")
    assert writes == []
    assert "What waits: https://github.com/o/v/issues/12" in capsys.readouterr().out
    assert summary == "# What waits\n\n| a | b |\n", "the step summary is written as today"


def test_c4_a_changed_view_is_written_as_today(monkeypatch, tmp_path):
    writes, _ = publish(monkeypatch, tmp_path, "# What waits\n\n| a |\n", "# What waits\n\n| a | b |\n")
    assert [c[:2] for c in writes] == [("label", "create"), ("issue", "edit")]
    assert writes[1][2] == "12"


def test_c4_no_view_yet_is_created_and_pinned(monkeypatch, tmp_path):
    writes, _ = publish(monkeypatch, tmp_path, None, "# What waits\n")
    assert [c[:2] for c in writes] == [("label", "create"), ("issue", "create"), ("issue", "pin")]


# --- C5: the #802 migration --------------------------------------------------

def label(name, issues=0, prs=0):
    return {"name": name, "issues": {"totalCount": issues}, "pullRequests": {"totalCount": prs}}


def test_c5_migration_pending_only_for_an_old_label_with_an_open_item():
    receipts = load("receipts_1630_c5", "scripts/receipts.py")
    assert hasattr(receipts, "migration_pending"), "receipts.py says whether the migration is pending"
    pending = receipts.migration_pending
    assert pending([]) is False
    assert pending([label("autopilot:continue", 3, 2), label("autopilot:waiting"), label("autopilot:run-2")]) is False
    assert pending([label("autopilot:waiting", issues=1)]) is True
    assert pending([label("autopilot:round-3", prs=1)]) is True
    assert pending([label("autopilot:core-wait", issues=None)]) is True, "a count it cannot read is pending"


def graphql_answer(repos, next_page=False, labels_next=False):
    return {"data": {"repositoryOwner": {"repositories": {
        "pageInfo": {"hasNextPage": next_page, "endCursor": "c1" if next_page else None},
        "nodes": [{"nameWithOwner": r, "labels": {"pageInfo": {"hasNextPage": labels_next}, "nodes": ls}} for r, ls in repos.items()]}}}}


def pending_verb(monkeypatch, answers, *args):
    receipts = load("receipts_1630_c5v", "scripts/receipts.py")
    asked = []

    def gh(*a, data=None):
        asked.append(a)
        got = answers[min(len(asked), len(answers)) - 1]
        if isinstance(got, Exception):
            raise got
        return got
    monkeypatch.setattr(receipts, "gh", gh)
    return receipts.main(["migrate-pending", *args]), asked


def test_c5_nothing_left_across_the_owner_says_so(monkeypatch):
    clean = graphql_answer({"o/a": [label("autopilot:continue", 1)], "o/b": []})
    rc, asked = pending_verb(monkeypatch, [clean], "--owner", "o")
    assert rc == 1 and len(asked) == 1 and asked[0][0] == "graphql"


def test_c5_one_old_label_with_an_open_item_on_a_later_page_searches(monkeypatch):
    first = graphql_answer({"o/a": []}, next_page=True)
    second = graphql_answer({"o/b": [label("autopilot:catchup", issues=1)]})
    rc, asked = pending_verb(monkeypatch, [first, second], "--owner", "o")
    assert rc == 0 and len(asked) == 2
    assert any(a == "after=c1" for a in asked[1])


def test_c5_what_is_uncertain_searches(monkeypatch):
    assert pending_verb(monkeypatch, [RuntimeError("HTTP 502")], "--owner", "o")[0] == 0
    assert pending_verb(monkeypatch, [{"errors": [{"message": "x"}]}], "--owner", "o")[0] == 0
    assert pending_verb(monkeypatch, [graphql_answer({"o/a": []}, labels_next=True)], "--owner", "o")[0] == 0
    many = graphql_answer({"o/a": []}, next_page=True)
    rc, asked = pending_verb(monkeypatch, [many], "--owner", "o")
    assert rc == 0, "a list that reaches its page cap is pending"
    assert pending_verb(monkeypatch, [{}], "--bad")[0] == 0
    # gh missing or not runnable: exit 1 is "nothing left", never a crash.
    assert pending_verb(monkeypatch, [FileNotFoundError("gh")], "--owner", "o")[0] == 0
    assert pending_verb(monkeypatch, [PermissionError("gh")], "--repo", "o/r")[0] == 0


def test_c5_one_repository(monkeypatch):
    answer = {"data": {"repository": {"labels": {"pageInfo": {"hasNextPage": False}, "nodes": [label("autopilot:waiting")]}}}}
    rc, asked = pending_verb(monkeypatch, [answer], "--repo", "o/r")
    assert rc == 1 and any(a == "owner=o" for a in asked[0]) and any(a == "name=r" for a in asked[0])


def migration_step(tmp_path, graphql):
    import steps
    gh = ('case "$*" in\n'
          f"  \"api graphql\"*) printf '%s' '{json.dumps(graphql)}' ;;\n"
          '  "search"*) ;;\n'
          "esac\n")
    s = steps.step("autopilot-sweep.yml", "The flow's old labels onto the boards", job="sweep")
    ran = steps.run(s, tmp_path, stubs={"gh": gh}, env={"REPO": "", "OWNER": "o"})
    assert ran.code == 0, ran.stdout + ran.stderr
    return ran


def test_c5_the_sweep_makes_no_search_when_nothing_is_left(tmp_path):
    ran = migration_step(tmp_path, graphql_answer({"o/a": [label("autopilot:continue", 2)]}))
    assert not [c for c in ran.of("gh") if c[:1] == ["search"]], ran.stdout


def test_c5_the_sweep_searches_when_an_item_is_left(tmp_path):
    ran = migration_step(tmp_path, graphql_answer({"o/a": [label("autopilot:waiting", issues=1)]}))
    assert [c for c in ran.of("gh") if c[:1] == ["search"]], ran.stdout


# --- C6: a refused call in the log -------------------------------------------

TOKEN = "ghs_s3cretT0kenValue"
# The fake gh: with GH_DEBUG=api it writes gh's debug blocks (the request,
# its token, the answer's headers and body) around its own stderr, as gh
# does; the first $FAILS calls GitHub refuses for its rate limit.
DEBUG_GH = r"""#!/usr/bin/env python3
import os, sys
args = sys.argv[1:]
if args[:2] == ["api", "rate_limit"]:
    print('{"resources": {"core": {"limit": 15000, "remaining": 8644, "reset": 1}}}')
    sys.exit(0)
n_file = os.environ["T"] + "/n"
n = int(open(n_file).read()) if os.path.exists(n_file) else 0
open(n_file, "w").write(str(n + 1))
refused = n < int(os.environ.get("FAILS", "1"))
debug = os.environ.get("GH_DEBUG") == "api"
err = sys.stderr
if debug:
    err.write("[git remote -v]\n")
    err.write("* Request at 2026-12-25 02:54:00 +0000 UTC\n* Request to https://api.github.com/repos/o/r/contents/x\n")
    err.write("> GET /repos/o/r/contents/x HTTP/1.1\n> Authorization: token " + os.environ["TOKEN"] + "\n\n")
    if refused:
        err.write("< HTTP/2.0 403 Forbidden\n< X-Ratelimit-Limit: 15000\n< X-Ratelimit-Remaining: 0\n")
        err.write("< X-Ratelimit-Reset: 1798772400\n< X-Ratelimit-Resource: core\n< X-Ratelimit-Used: 15000\n\n")
        err.write('{"message": "API rate limit exceeded ' + os.environ["TOKEN"] + '"}\n\n')
    else:
        err.write("< HTTP/2.0 200 OK\n< X-Ratelimit-Limit: 15000\n< X-Ratelimit-Remaining: 8000\n\n{}\n\n")
    err.write("* Request took 120ms\n")
if refused:
    err.write("gh: API rate limit exceeded for installation ID 1. (HTTP 403)\n")
    sys.exit(1)
err.write(os.environ.get("OWN", ""))
print("ok")
sys.exit(int(os.environ.get("RC", "0")))
"""


def wrapped(tmp_path, *args, **env):
    import os
    import subprocess
    import sys as _sys
    fake = tmp_path / "fake"
    fake.mkdir(parents=True, exist_ok=True)
    (fake / "gh").write_text(DEBUG_GH)
    (fake / "gh").chmod(0o755)
    full = {k: v for k, v in os.environ.items() if not k.startswith(("DX_", "GITHUB_", "GH_"))}
    full.update({"PATH": f"{fake}:{os.environ['PATH']}", "T": str(tmp_path), "TOKEN": TOKEN, "GH_TOKEN": TOKEN,
                 "DX_RATE_SLACK": "0", "DX_RATE_BACKOFF": "0"})
    full.update({k: str(v) for k, v in env.items()})
    return subprocess.run(["bash", str(ROOT / "scripts/gh-wait.sh"), *args], env=full, capture_output=True, text=True, timeout=60)


def test_c6_a_refused_call_logs_its_rate_limit_and_no_token(tmp_path):
    ran = wrapped(tmp_path, "api", "repos/o/r/contents/x")
    assert ran.returncode == 0 and ran.stdout == "ok\n", ran.stderr
    assert "gh: refused by GitHub's rate limit: resource=core, limit=15000, remaining=0, reset=1798772400 (2027-01-01T03:00:00Z)" in ran.stderr
    assert TOKEN not in ran.stderr + ran.stdout
    for debug in ("* Request", "> ", "< ", "Authorization", "[git remote -v]", '"message"'):
        assert debug not in ran.stderr, debug
    # Read as a refusal from gh's own line, and waited for, as before.
    assert "gh: GitHub's API rate limit (primary) is spent" in ran.stderr


def test_c6_gh_s_own_stderr_is_forwarded_byte_for_byte(tmp_path):
    own = "warning: one\n\nlast line, no newline"
    ran = wrapped(tmp_path, "api", "repos/o/r/x", FAILS=0, OWN=own, RC=3)
    assert ran.returncode == 3 and ran.stderr == own and ran.stdout == "ok\n"
    ran = wrapped(tmp_path / "nl", "api", "repos/o/r/x", FAILS=0, OWN="gh: Not Found (HTTP 404)\n", RC=1)
    assert ran.stderr == "gh: Not Found (HTTP 404)\n"
    ran = wrapped(tmp_path / "none", "api", "repos/o/r/x", FAILS=0)
    assert ran.stderr == ""


def test_c6_a_value_that_is_not_a_word_is_logged_as_unknown(tmp_path):
    awk = (ROOT / "scripts/gh-wait.sh").read_text(encoding="utf-8")
    assert "^[A-Za-z0-9_]+$" in awk
    (tmp_path / "n").write_text("0")
    gh = DEBUG_GH.replace("X-Ratelimit-Resource: core", "X-Ratelimit-Resource: co re;" + TOKEN[:4] + "$(x)")
    fake = tmp_path / "fake"
    fake.mkdir()
    (fake / "gh").write_text(gh)
    (fake / "gh").chmod(0o755)
    import os
    import subprocess
    full = {k: v for k, v in os.environ.items() if not k.startswith(("DX_", "GITHUB_", "GH_"))}
    full.update({"PATH": f"{fake}:{os.environ['PATH']}", "T": str(tmp_path), "TOKEN": TOKEN, "DX_RATE_SLACK": "0", "DX_RATE_BACKOFF": "0"})
    ran = subprocess.run(["bash", str(ROOT / "scripts/gh-wait.sh"), "api", "x"], env=full, capture_output=True, text=True, timeout=60)
    assert "resource=?, limit=15000" in ran.stderr, ran.stderr


def test_c6_a_caller_s_own_gh_debug_is_left_alone(tmp_path):
    ran = wrapped(tmp_path, "api", "repos/o/r/contents/x", GH_DEBUG="1")
    assert ran.returncode == 0
    assert "refused by GitHub's rate limit" not in ran.stderr
    assert "gh: GitHub's API rate limit (primary) is spent" in ran.stderr


def test_c1_the_verb_reads_the_pass_s_cache(tmp_path, monkeypatch, capsys):
    ap = load("autopilot_1630_verb", "scripts/autopilot.py")
    gh = GitHub()
    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("DX_RUNS_CACHE", str(tmp_path / "runs.json"))
    monkeypatch.delenv("DX_RUNS_FRESH", raising=False)
    for n in ("7", "8"):
        monkeypatch.setenv("NUMBER", n)
        assert ap.main(["runs-busy"]) == 0
    assert capsys.readouterr().out == "11\n12\n"
    assert len(gh.jobs_of("11")) == 1 and len(gh.lists()) == 2
