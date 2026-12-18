"""A failed check of the repository's own that the change caused gets a fix
round (#1318): at the head of an autopilot pull request, a check no gate
covers (not in FIX_CHECKS) that passes at the head of the default branch,
whose log shows no transient error and no missing tool, starts a counted
fix round from its failed steps' log, like a gate's, instead of waiting on
the maintainer. The decision is autopilot.py's own_fixable (the `own-fix`
command); waiting.py's board reads what it wrote at the head."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REPO = "o/r"
BOT = "dilux-bot[bot]"
HEAD, NEWER, MAIN = "h" * 40, "n" * 40, "m" * 40


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def ap(monkeypatch):
    monkeypatch.setenv("DX_BOT_LOGIN", BOT)
    monkeypatch.setenv("DX_BOT_APP", "dilux-bot")
    return load("autopilot_1318", "autopilot.py")


@pytest.fixture()
def wt(monkeypatch):
    monkeypatch.setenv("DX_BOT_LOGIN", BOT)
    monkeypatch.setenv("DX_BOT_APP", "dilux-bot")
    return load("waiting_1318", "waiting.py")


def need(mod, *names):
    """The change's names are there: at the base, an assertion that says
    which is missing, never an AttributeError."""
    missing = [n for n in names if not hasattr(mod, n)]
    assert not missing, f"missing: {', '.join(missing)}"


def job(name, conclusion="failure", id_=101, workflow="E2E"):
    return {"id": id_, "workflow_name": workflow, "name": name, "status": "completed", "conclusion": conclusion,
            "html_url": f"https://github.com/{REPO}/actions/runs/5/job/{id_}"}


OWN = job("e2e / Playwright")
GATE = job("conventions / Conventions", id_=102, workflow="Pull request")
# A job's log as the API gives it: the step's script echoed in a group, then
# its output, then the error (failed_steps keeps the output and the error).
RAW = ("2026-12-18T10:00:00.0000000Z ##[group]Run npx playwright test\n"
       "2026-12-18T10:00:00.0000000Z npx playwright test --secret-flag\n"
       "2026-12-18T10:00:00.0000000Z ##[endgroup]\n"
       "2026-12-18T10:00:01.0000000Z   1) checkout.spec.ts:12 the total includes the tax\n"
       "2026-12-18T10:00:01.0000000Z      Expected: 121, Received: 100\n"
       "2026-12-18T10:00:02.0000000Z ##[error]Process completed with exit code 1.\n")


def pr_item(wt, board=None, failed=("e2e / Playwright",), draft=False, head=HEAD):
    """A pull request as waiting.py reads it: the autopilot's, its checks
    at `head`, its board the bot's own comment."""
    rc = wt._receipts()
    comments = [{"author": {"login": BOT}, "body": f"{rc.BOARD}\nrows\n" + rc.state_block(board)}] if board else []
    nodes = [{"__typename": "CheckRun", "name": n, "conclusion": "FAILURE", "status": "COMPLETED"} for n in failed]
    nodes.append({"__typename": "CheckRun", "name": "review / Claude review", "conclusion": "SUCCESS", "status": "COMPLETED"})
    return {"__typename": "PullRequest", "number": 9, "title": "t", "url": f"https://github.com/{REPO}/pull/9", "isDraft": draft, "state": "OPEN",
            "author": {"login": BOT}, "labels": {"nodes": [{"name": "autopilot"}]}, "repository": {"nameWithOwner": REPO, "name": "r", "isPrivate": False},
            "reviewThreads": {"nodes": []}, "comments": {"nodes": comments},
            "commits": {"nodes": [{"commit": {"oid": head, "statusCheckRollup": {"state": "FAILURE", "contexts": {"nodes": nodes}}}}]},
            "closingIssuesReferences": {"nodes": [{"number": 7, "repository": {"nameWithOwner": REPO}, "labels": {"nodes": [{"name": "accepted"}]}}]}}


# C1: the board waits on the fix round, and the round reads the check.

def test_an_own_check_that_passes_on_main_is_fixable(ap):
    need(ap, "own_fixable")
    log = ap.failed_steps(RAW)
    got = ap.own_fixable([OWN], [job("e2e / Playwright", "success", id_=7)], {OWN["id"]: log}, {}, head=HEAD)
    assert got["fix"] is True, got
    assert [j["name"] for j in got["jobs"]] == ["e2e / Playwright"]
    assert len(got["sig"]) == 16 and got["why"]


def test_only_when_every_own_check_is_fixable(ap):
    need(ap, "own_fixable")
    other = job("lint / Lint", id_=103, workflow="Lint")
    got = ap.own_fixable([OWN, other], [job("e2e / Playwright", "success", id_=7), job("lint / Lint", "failure", id_=8, workflow="Lint")],
                         {OWN["id"]: "Expected: 121", other["id"]: "lint error"}, {}, head=HEAD)
    assert got["fix"] is False, got


def test_the_board_waits_on_the_fix_round_not_the_maintainer(wt):
    need(wt, "OWN_SAME")
    today = pr_item(wt)
    assert wt.blocker(today, rounds=3) == (wt.NOT_RERUN, wt.MAINTAINER)
    item = pr_item(wt, {"own_fix_head": HEAD, "own_fix_sig": "a" * 16, "own_fix_sig_head": HEAD})
    assert wt.blocker(item, rounds=3) == (wt.FIX_ROUND, wt.AUTOPILOT)
    waits = wt.waits_of(item, ["boss"])
    assert waits["role"] == wt.AUTOPILOT and "who" not in waits
    # At a newer head, what was decided at the old one no longer holds.
    assert wt.blocker(pr_item(wt, {"own_fix_head": HEAD}, head=NEWER), rounds=3) == (wt.NOT_RERUN, wt.MAINTAINER)
    # Past the rounds, the maintainer, as with a gate.
    rounds = {"own_fix_head": HEAD, "rounds": 3}
    assert wt.blocker(pr_item(wt, rounds), rounds=3) == (wt.ROUNDS_SPENT, wt.MAINTAINER)


def test_update_asks_own_fix_after_main_red_and_reads_the_board_again(wt):
    need(wt, "own_fix_own")
    before, after = pr_item(wt), pr_item(wt, {"own_fix_head": HEAD, "own_fix_sig": "a" * 16, "own_fix_sig_head": HEAD})
    reads, asked, puts = [], [], []

    def read():
        reads.append(1)
        return before if len(reads) == 1 else after
    got = wt.update(REPO, 9, ["boss"], read=read, put=lambda *a: puts.append(a),
                    red=lambda r, n: asked.append("main-red") or False, own=lambda r, n: asked.append("own-fix") or True)
    assert asked == ["main-red", "own-fix"]
    assert got["role"] == wt.AUTOPILOT and "who" not in got
    # Red on main comes first: own-fix is not asked.
    asked.clear()
    reads.clear()
    wt.update(REPO, 9, ["boss"], read=read, put=lambda *a: None, red=lambda r, n: asked.append("main-red") or True,
              own=lambda r, n: asked.append("own-fix") or True)
    assert asked == ["main-red"]


def test_own_fix_writes_the_board_once_per_head_and_asks_for_a_continue(ap, monkeypatch):
    need(ap, "own_fix_apply")
    calls, boards = [], []
    monkeypatch.setattr(ap, "gh", lambda *a, **k: calls.append(a) or "")
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", body=None, **k: boards.append((n, item, k)))
    got = {"fix": True, "same": False, "jobs": [OWN], "sig": "a" * 16, "why": "fixable"}
    ap.own_fix_apply(REPO, 9, HEAD, got, {}, 7, [])
    assert boards == [(9, "pr", {"own_fix_head": HEAD, "own_fix_sig": "a" * 16, "own_fix_sig_head": HEAD})]
    assert [c for c in calls if c[:2] == ("issue", "edit")] == [("issue", "edit", "7", "--repo", REPO, "--add-label", "autopilot:continue")]
    calls.clear()
    boards.clear()
    # Already decided at this head, or a continue already asked for: nothing.
    ap.own_fix_apply(REPO, 9, HEAD, got, {"own_fix_head": HEAD}, 7, [])
    ap.own_fix_apply(REPO, 9, NEWER, got, {}, 7, ["autopilot:continue"])
    assert [c for c in calls if c[:2] == ("issue", "edit")] == []


def test_the_rounds_prompt_carries_the_checks_name_and_its_failing_part(ap, monkeypatch):
    need(ap, "own_fix_of")
    monkeypatch.setenv("GITHUB_RUN_ID", "77")
    monkeypatch.setenv("CHECKS_AT_HEAD", "true")
    monkeypatch.setattr(ap, "pr_json", lambda repo, pr, fields: {"headRefOid": HEAD})
    monkeypatch.setattr(ap, "head_failed_jobs", lambda repo, head, run=None: [OWN])
    monkeypatch.setattr(ap, "issue_comments", lambda repo, pr: [])
    monkeypatch.setattr(ap, "own_fix_of", lambda repo, pr, head, jobs=None: {"fix": True, "same": False, "jobs": [OWN], "sig": "a" * 16, "why": "x"})
    failed = ap.failed_checks_of(REPO, 9)
    assert [j["name"] for j in failed] == ["e2e / Playwright"]
    text = ap.checks_log_text(9, [(failed[0], ap.failed_steps(RAW), "")])
    assert "## e2e / Playwright (" in text
    assert "Expected: 121, Received: 100" in text and "##[error]Process completed" in text
    assert "--secret-flag" not in text  # the echoed script is not the failure
    assert "the repository's own" in text


def test_the_sweep_continues_a_ready_one_whose_own_check_is_fixable(ap):
    import inspect
    assert "own_failed" in inspect.signature(ap.sweep_step).parameters, "sweep_step takes no own_failed"
    pr = {"number": 9, "isDraft": False, "mergeStateStatus": "CLEAN", "labels": [{"name": "autopilot"}], "author": {"login": BOT}, "headRefOid": HEAD}
    assert ap.sweep_step(pr, own_failed=True)[0] == "continue"
    assert ap.sweep_step(pr, ["autopilot:continue"], own_failed=True)[0] == ""
    assert ap.sweep_step(pr)[0] == ""


# C2: the same failure after the round stops, and the board asks the maintainer.

def test_the_same_failure_after_the_round_stops_and_asks_the_maintainer(ap, wt, monkeypatch, capsys):
    need(ap, "own_fixable", "own_fix_apply")
    need(wt, "OWN_SAME")
    board, calls = {}, []
    monkeypatch.setattr(ap, "gh", lambda *a, **k: calls.append(a) or "")
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", body=None, **k: board.update(k))
    main = [job("e2e / Playwright", "success", id_=7)]
    log = ap.failed_steps(RAW)
    first = ap.own_fixable([OWN], main, {OWN["id"]: log}, board, head=HEAD)
    ap.own_fix_apply(REPO, 9, HEAD, first, dict(board), 7, [])
    assert first["fix"] and board["own_fix_sig_head"] == HEAD
    # The round pushed NEWER; the check fails there the same way (other
    # timestamps, another job id).
    again = dict(OWN, id=202)
    later = ap.own_fixable([again], main, {202: log.replace("10:00", "11:30")}, dict(board), head=NEWER)
    assert later["fix"] is False and later["same"] is True, later
    labels_before = [c for c in calls if c[:2] == ("issue", "edit")]
    ap.own_fix_apply(REPO, 9, NEWER, later, dict(board), 7, [])
    assert board["own_fix_same"] == NEWER
    assert [c for c in calls if c[:2] == ("issue", "edit")] == labels_before  # no new continue
    item = pr_item(wt, board, head=NEWER)
    assert wt.blocker(item, rounds=3) == (wt.OWN_SAME, wt.MAINTAINER)
    waits = wt.waits_of(item, ["boss"])
    assert waits["who"] == ["boss"] and "take it over" in waits["what"]
    # A different failure at the newer head is a new round.
    other = ap.own_fixable([again], main, {202: "  2) cart.spec.ts:40 the cart empties\n##[error]Process completed with exit code 1."}, dict(board), head=NEWER)
    assert other["fix"] is True


def test_the_continue_starts_no_round_on_the_same_failure(ap, monkeypatch, capsys):
    need(ap, "own_fix_of")
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("PR", "9")
    monkeypatch.setattr(ap, "head_failed_jobs", lambda repo, head, run=None: [OWN])
    monkeypatch.setattr(ap, "own_fix_of", lambda repo, pr, head, jobs=None: {"fix": False, "same": True, "jobs": [OWN], "sig": "a" * 16, "why": "same"})
    assert ap.main(["head-gates-failed", NEWER]) == 0
    assert capsys.readouterr().out.strip() == "false"
    monkeypatch.setattr(ap, "own_fix_of", lambda repo, pr, head, jobs=None: {"fix": True, "same": False, "jobs": [OWN], "sig": "a" * 16, "why": "x"})
    ap.main(["head-gates-failed", NEWER])
    assert capsys.readouterr().out.strip() == "true"


# C3: a failure main has too, a transient error and a missing tool behave as today.

@pytest.mark.parametrize("main_conclusion,log,why", [
    ("failure", "Expected: 121, Received: 100", "fails at the head of the default branch too"),
    ("success", "gh: HTTP 502: Bad Gateway (https://api.github.com/repos/o/r)", "transient"),
    ("success", "##[error]The operation was canceled: connection reset by peer", "transient"),
    ("success", "/home/runner/work/_temp/x.sh: line 3: wp: command not found", "missing tool"),
    ("success", "sh: 1: composer: not found", "missing tool"),
])
def test_todays_paths_start_no_round(ap, main_conclusion, log, why):
    need(ap, "own_fixable")
    got = ap.own_fixable([OWN], [job("e2e / Playwright", main_conclusion, id_=7)], {OWN["id"]: log}, {}, head=HEAD)
    assert got["fix"] is False and got["same"] is False and why in got["why"], got


def test_a_check_main_has_not_run_or_an_unread_log_starts_no_round(ap):
    need(ap, "own_fixable")
    assert ap.own_fixable([OWN], [], {OWN["id"]: "x"}, {}, head=HEAD)["fix"] is False
    assert ap.own_fixable([OWN], [job("e2e / Playwright", "success", id_=7)], {OWN["id"]: None}, {}, head=HEAD)["fix"] is False


def test_the_transient_regex_is_one_definition(ap, wt):
    need(ap, "TRANSIENT", "transient")
    assert not hasattr(wt, "TRANSIENT")
    assert wt.transient("HTTP 504 Gateway Timeout") is True and wt.transient("Expected: 121") is False


def test_update_keeps_the_order_transient_then_main_red_then_own_fix(wt, monkeypatch):
    need(wt, "own_fix_own")
    item = pr_item(wt)
    asked = []
    # A transient error: run again once, and neither main-red nor own-fix is asked.
    monkeypatch.setattr(wt, "rerun_transient", lambda repo, it: it.update(rerun=[1]))
    got = wt.update(REPO, 9, ["boss"], read=lambda: item, put=lambda *a: None,
                    red=lambda r, n: asked.append("main-red"), own=lambda r, n: asked.append("own-fix"))
    assert asked == [] and got["role"] == wt.CHECKS
    # A failure own-fix does not take (main has not run it, a missing tool): the maintainer, as today.
    monkeypatch.setattr(wt, "rerun_transient", lambda repo, it: None)
    got = wt.update(REPO, 9, ["boss"], read=lambda: pr_item(wt), put=lambda *a: None,
                    red=lambda r, n: asked.append("main-red") or False, own=lambda r, n: asked.append("own-fix") or False)
    assert asked == ["main-red", "own-fix"]
    assert got["who"] == ["boss"] and got["what"] == wt.action(wt.NOT_RERUN)


class Done:
    def __init__(self, rc, out):
        self.returncode, self.stdout, self.stderr = rc, out, ""


def test_own_fix_own_reads_the_commands_answer(wt):
    need(wt, "own_fix_own")
    yes = json.dumps({"fix": True, "same": False, "jobs": ["e2e / Playwright"], "sig": "a" * 16, "why": "x"})
    same = json.dumps({"fix": False, "same": True, "jobs": [], "sig": "a" * 16, "why": "same"})
    no = json.dumps({"fix": False, "same": False, "jobs": [], "sig": "", "why": "main fails it too"})
    seen = []
    run = lambda out, rc: (lambda argv, **kw: seen.append((argv[-1], kw["env"]["OWN_FIX_APPLY"], kw["env"]["PR"])) or Done(rc, out))  # noqa: E731
    assert [wt.own_fix_own(REPO, 9, run=run(yes, 0)), wt.own_fix_own(REPO, 9, run=run(same, 1)), wt.own_fix_own(REPO, 9, run=run(no, 1)),
            wt.own_fix_own(REPO, 9, run=run("could not be read", 2))] == [True, True, False, False]
    assert seen[0] == ("own-fix", "true", "9")


# C4: DiluxOne/dilux-agentic-workflow#126 and #128, a mutation that survives
# the change (`can the suite fail? (shard N)` prints `← SURVIVED`).

FIXTURES = ROOT / "tests" / "workflows" / "fixtures" / "own-check-survived"


@pytest.mark.parametrize("name", ["pr-126.json", "pr-128.json"])
def test_a_surviving_mutation_waits_on_the_fix_round(ap, wt, monkeypatch, name):
    need(ap, "own_fix_of", "own_fix_apply")
    fx = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    head, raw = fx["head"], {int(k): v for k, v in fx["logs"].items()}
    board = {}
    monkeypatch.setattr(ap, "head_failed_jobs", lambda repo, h, run=None: fx["head_jobs"] if h == head else [])
    monkeypatch.setattr(ap, "default_head_jobs", lambda repo: ("main", MAIN, fx["main_jobs"]))
    monkeypatch.setattr(ap, "job_log", lambda repo, j: (ap.failed_steps(raw[j]), ""))
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item="issue": (dict(board), True))
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", body=None, **k: board.update(k))
    monkeypatch.setattr(ap, "gh", lambda *a, **k: "")
    got = ap.own_fix_of(REPO, 9, head)
    assert got["fix"] is True, got
    assert sorted(j["name"] for j in got["jobs"]) == sorted(j["name"] for j in fx["head_jobs"])
    ap.own_fix_apply(REPO, 9, head, got, dict(board), 7, [])
    item = pr_item(wt, board, failed=[j["name"] for j in fx["head_jobs"]], head=head)
    assert wt.blocker(item, rounds=3) == (wt.FIX_ROUND, wt.AUTOPILOT)
    # The round reads each shard's survivors, not the step's script.
    text = ap.checks_log_text(9, [(j, *ap.job_log(REPO, j["id"])) for j in got["jobs"]])
    for j in fx["head_jobs"]:
        assert f"## {j['name']} (" in text
    assert text.count("← SURVIVED") == sum(v.count("← SURVIVED") for v in raw.values())
    assert "Cleaning up orphan processes" not in text


def test_no_continue_once_the_rounds_are_spent(ap, monkeypatch):
    need(ap, "own_fix_apply", "board_rounds_cap")
    calls, boards = [], []
    monkeypatch.setattr(ap, "gh", lambda *a, **k: calls.append(a) or "")
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", body=None, **k: boards.append(k))
    got = {"fix": True, "same": False, "jobs": [OWN], "sig": "a" * 16, "why": "x"}
    ap.own_fix_apply(REPO, 9, HEAD, got, {"rounds": 3}, 7, [], cap=3)
    assert boards and not [c for c in calls if c[:2] == ("issue", "edit")]
    assert ap.board_rounds_cap() >= 1


def test_a_failed_label_leaves_the_board_unwritten_and_the_next_call_retries(ap, monkeypatch):
    # The label first, the board second: a label that cannot be added
    # leaves no `own_fix_head`, so the next event asks again.
    need(ap, "own_fix_apply")
    board, edits = {}, []

    def gh(*a, **k):
        if a[:2] == ("issue", "edit"):
            edits.append(a)
            if len(edits) == 1:
                raise RuntimeError("HTTP 502")
        return ""

    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", body=None, **k: board.update(k))
    got = {"fix": True, "same": False, "jobs": [OWN], "sig": "a" * 16, "why": "fixable"}
    with pytest.raises(RuntimeError):
        ap.own_fix_apply(REPO, 9, HEAD, got, dict(board), 7, [])
    assert "own_fix_head" not in board
    ap.own_fix_apply(REPO, 9, HEAD, got, dict(board), 7, [])
    assert len(edits) == 2 and board.get("own_fix_head") == HEAD
