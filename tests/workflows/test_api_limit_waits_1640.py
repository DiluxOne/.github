"""#1640: an engine job cut by GitHub's API rate limit waits for the reset.

A failed check at an autopilot pull request's head whose log shows GitHub's
API limit (API_LIMIT, #1615) and no failed test is the limit's, not the
change's: no fix round starts, it runs again once the limit reset (C1), a
stop made only for such checks comes off once they succeeded (C2), never a
stop with a product's failure or a person's label (C3), and with its tries
spent the board says it waits on the limit and names the job (C4)."""
import datetime
import importlib.util
import inspect
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HEAD = "a" * 40
JOB = "waiting / What waits on whom"
LIMITED = "gh: API rate limit exceeded for installation ID 1. (HTTP 403)"
WAITED = ("##[error]GitHub's API rate limit for the App resets at 2026-12-23T23:26:13Z, after this job's time: "
          "left for the next run")
ENDED = "2026-12-23T23:00:00Z"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def ap():
    sys.path.insert(0, str(ROOT / "scripts"))
    return _load("autopilot_1640", ROOT / "scripts" / "autopilot.py")


def epoch(iso):
    return datetime.datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()


def run(i, conclusion="failure", log=LIMITED, name=JOB, ended=ENDED):
    return {"id": i, "name": name, "status": "completed", "conclusion": conclusion, "app": "github-actions", "run_id": 100 + i,
            "url": f"https://github.com/o/r/actions/runs/{100 + i}/job/{i}", "started_at": ended, "completed_at": ended,
            "log": log if conclusion != "success" else None, "needs": []}


def steps_at(ap, required, runs, now):
    assert "now" in inspect.signature(ap.head_check_steps).parameters, "head_check_steps reads no time: it cannot wait for a reset"
    return ap.head_check_steps(required, runs, [], now=now)


# C1 -------------------------------------------------------------------------

def test_c1_the_reset_is_read_from_the_log_or_an_hour_after_the_attempt(ap):
    assert hasattr(ap, "api_limit_reset"), "no reset is read from a limited job's log"
    assert ap.api_limit_reset(WAITED, ENDED) == epoch("2026-12-23T23:26:13Z")
    assert ap.api_limit_reset("gh: GitHub's API rate limit resets at 1766532373", ENDED) == 1766532373
    # No time in the log: the primary limit's window after the attempt's end.
    assert ap.api_limit_reset(LIMITED, ENDED) == epoch(ENDED) + 3600
    # A forged far-future reset is capped at an hour after the attempt.
    assert ap.api_limit_reset("GitHub's API rate limit for the App resets at 2099-01-01T00:00:00Z", ENDED) == epoch(ENDED) + 3600


def test_c1_before_the_reset_nothing_runs_and_no_round_starts(ap):
    steps = steps_at(ap, [JOB], [run(1)], epoch(ENDED) + 60)
    assert [s["step"] for s in steps] == ["limit-wait"], steps
    assert steps[0]["check"] == JOB and steps[0]["reset"] == epoch(ENDED) + 3600
    assert ap.red_checks_of(steps) == []
    pr = {"headRefOid": HEAD, "isDraft": False, "labels": [{"name": "autopilot"}], "author": {"login": "dilux-bot[bot]"}}
    what, why = ap.head_steps_step(steps, pr)
    assert what == "" and JOB in why, (what, why)


def test_c1_once_the_reset_passed_it_runs_again(ap):
    steps = steps_at(ap, [JOB], [run(1)], epoch(ENDED) + 3601)
    assert [s["step"] for s in steps] == ["rerun"], steps
    assert ap.red_checks_of(steps) == []


def test_c1_a_limit_with_a_failed_test_is_the_change_s_as_today(ap):
    log = LIMITED + "\nFAILED tests/test_a.py::test_b - AssertionError\n1 failed"
    steps = steps_at(ap, [JOB], [run(1, log=log), run(2, log=log)], epoch(ENDED) + 60)
    assert [s["step"] for s in steps] == ["fix"]


def test_c1_dependabot_s_pass_opens_no_issue_while_it_waits(ap):
    steps = steps_at(ap, [JOB], [run(1)], epoch(ENDED) + 60)
    pr = {"number": 3, "state": "OPEN", "author": {"login": "app/dependabot"}, "headRefName": "dependabot/npm/x-1"}
    what, why = ap.dependabot_red_step("o/r", pr, steps, None)
    assert what == "" and "limit" in why, (what, why)


def test_c1_the_board_names_it_and_clears_it(ap):
    steps = steps_at(ap, [JOB], [run(1)], epoch(ENDED) + 60)
    wrote = []
    ap.head_checks_apply("o/r", 5, 7, HEAD, steps, call=lambda *a: "", board=lambda *a, **k: wrote.append((a, k)), state={})
    keys = [k for a, k in wrote if a[1] == 5]
    assert keys and keys[-1]["api_limit_checks"] == [JOB] and keys[-1]["api_limit_head"] == HEAD
    assert keys[-1]["api_limit_spent"] is False and keys[-1]["api_limit_reset"] == int(epoch(ENDED) + 3600)
    wrote.clear()
    state = {"api_limit_head": HEAD, "api_limit_checks": [JOB]}
    ap.head_checks_apply("o/r", 5, 7, HEAD, [], call=lambda *a: "", board=lambda *a, **k: wrote.append((a, k)), state=state,
                         limit_board=True)
    assert [k for a, k in wrote if a[1] == 5] == [{"api_limit_checks": None, "api_limit_head": None, "api_limit_reset": None,
                                                    "api_limit_spent": None}]


# C2, C3 ---------------------------------------------------------------------

PRODUCT = "test / unit"
BODY = "<!-- dx-checklist -->\n- [x] **C1** -\n<!-- /dx-checklist -->\n"


def stopped(**pr):
    return dict({"labels": ["autopilot", "needs-human"], "head": HEAD, "by_bot": True, "kind": "agent", "body": BODY}, **pr)


def issue_of(names=(JOB,), **more):
    board = {"red_checks": [{"check": c} for c in names], "red_checks_head": HEAD}
    return dict({"accepted": True, "labels": ["accepted"], "busy": False, "board": board}, **more)


def green_again(name=JOB):
    return [run(1, name=name), run(2, name=name), run(3, name=name), run(4, "success", name=name)]


def decide(ap, pr=None, board=None, issue=None, runs=None, required=(JOB,), intact=True):
    assert hasattr(ap, "limit_stop_step"), "no pass reads a stop made for the API limit"
    return ap.limit_stop_step(pr or stopped(), {} if board is None else board, intact, issue or issue_of(),
                              green_again() if runs is None else runs, list(required))


def test_c2_a_stop_only_for_limited_checks_that_passed_is_lifted(ap):
    what, why = decide(ap)
    assert what == "lift", why


def test_c2_not_while_the_check_is_still_red(ap):
    what, _ = decide(ap, runs=[run(1), run(2), run(3)])
    assert what != "lift"


def test_c2_the_sweep_takes_the_label_off_and_the_pull_request_goes_on(ap, monkeypatch):
    assert hasattr(ap, "sweep_limit_stops"), "the sweep has no pass for a stop made for the API limit"
    node = {"number": 5, "headRefOid": HEAD, "baseRefName": "main", "isCrossRepository": False, "author": {"login": "dilux-bot"},
            "labels": {"nodes": [{"name": "autopilot"}, {"name": "needs-human"}]}}
    boards = {(5, "pr"): ({"stop_kind": "agent", "stop_head": HEAD}, True), (7, "issue"): (issue_of()["board"], True)}
    resumed = []
    monkeypatch.setattr(ap, "open_pr_nodes", lambda o, n: [node])
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item="issue": boards[(n, item)])
    monkeypatch.setattr(ap, "pr_json", lambda repo, n, fields: {"body": BODY, "comments": [], "closingIssuesReferences": [{"number": 7}]})
    monkeypatch.setattr(ap, "read_head_checks", lambda repo, sha, base, read=None, notes=None: ([JOB], green_again(), []))
    monkeypatch.setattr(ap, "stopped_by_bot", lambda repo, n: True)
    monkeypatch.setattr(ap, "accepted_now", lambda repo, n, pol, var: (True, "", {"labels": [{"name": "accepted"}]}))
    monkeypatch.setattr(ap, "runs_busy", lambda repo, n, *a, **k: "")
    monkeypatch.setattr(ap, "stop_resume", lambda repo, pr, issue, board, changes: resumed.append((pr, issue, changes)))
    assert ap.sweep_limit_stops("o/r", {}, "") == []
    assert resumed and resumed[0][:2] == (5, 7)
    assert "stop_kind" in resumed[0][2] and resumed[0][2]["stop_kind"] is None
    assert resumed[0][2]["limit_lift_head"] == HEAD, "lifted once per head"


def test_c2_the_hourly_sweep_runs_the_pass(ap, tmp_path):
    sys.path.insert(0, str(ROOT / "tests" / "workflows"))
    from steps import run as run_step, steps_of
    names = [(job, s.get("name")) for job, s in steps_of("autopilot-sweep.yml")]
    rerun = next((i for i, (_, n) in enumerate(names) if n == "Run again a job the rate limit stopped"), None)
    lift = next((i for i, (_, n) in enumerate(names) if n == "Lift a stop made only for the API rate limit"), None)
    assert rerun is not None, "the sweep has no step that runs again a job the rate limit stopped"
    assert lift is not None, "the sweep has no step that lifts a stop made only for the API rate limit"
    assert names[lift][0] == names[rerun][0] and lift > rerun, "the pass runs after the rate limit's re-runs"
    s = steps_of("autopilot-sweep.yml")[lift][1]
    ran = run_step(s, tmp_path, stubs={"gh": "echo '{}'", "python3": "exit 0"}, env={"REPO": "o/r"})
    assert ran.code == 0, ran.stdout + ran.stderr
    assert [".dx-central/scripts/autopilot.py", "sweep", "limit-stops"] in ran.of("python3")



def test_c3_a_product_check_s_failure_keeps_the_label(ap):
    runs = green_again() + [run(10, name=PRODUCT, log="FAILED tests/test_a.py::test_b\n1 failed")]
    what, why = decide(ap, runs=runs, required=(JOB, PRODUCT))
    assert what == "keep", why
    # Even once the product's check passed: it failed without the limit.
    runs = green_again() + [run(10, name=PRODUCT, log="Expected 1, got 2"), run(11, "success", name=PRODUCT)]
    assert decide(ap, runs=runs, required=(JOB, PRODUCT))[0] == "keep"
    # And a stop whose red checks name a product's check.
    assert decide(ap, issue=issue_of((JOB, PRODUCT)))[0] == "keep"


def test_c3_a_person_s_needs_human_stays(ap):
    what, why = decide(ap, pr=stopped(by_bot=False))
    assert what == "keep" and "person" in why, why


def test_c3_the_engine_s_own_stops_and_an_edited_board_stay(ap):
    for kind in ("g6", "g7", "cap"):
        assert decide(ap, pr=stopped(kind=kind))[0] == "keep"
    assert decide(ap, intact=False)[0] == "keep"
    # A stop again after the lift at this head, or an issue's board edited by hand.
    assert decide(ap, board={"limit_lift_head": HEAD})[0] == "keep"
    assert decide(ap, issue=issue_of(intact=False))[0] == "keep"
    # A log that could not be read cannot tell: kept.
    runs = [dict(run(1), log=None), run(4, "success")]
    assert decide(ap, runs=runs)[0] == "keep"


@pytest.mark.parametrize("by_bot, runs", [
    (False, green_again()),
    (True, green_again() + [run(10, name=PRODUCT, log="Expected 1, got 2"), run(11, "success", name=PRODUCT)]),
])
def test_c3_the_sweep_leaves_the_label_on(ap, monkeypatch, by_bot, runs):
    assert hasattr(ap, "sweep_limit_stops"), "the sweep has no pass for a stop made for the API limit"
    node = {"number": 5, "headRefOid": HEAD, "baseRefName": "main", "isCrossRepository": False, "author": {"login": "dilux-bot"},
            "labels": {"nodes": [{"name": "autopilot"}, {"name": "needs-human"}]}}
    boards = {(5, "pr"): ({"stop_kind": "agent", "stop_head": HEAD}, True), (7, "issue"): (issue_of()["board"], True)}
    resumed = []
    monkeypatch.setattr(ap, "open_pr_nodes", lambda o, n: [node])
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item="issue": boards[(n, item)])
    monkeypatch.setattr(ap, "pr_json", lambda repo, n, fields: {"body": BODY, "comments": [], "closingIssuesReferences": [{"number": 7}]})
    monkeypatch.setattr(ap, "read_head_checks", lambda repo, sha, base, read=None, notes=None: ([JOB], runs, []))
    monkeypatch.setattr(ap, "stopped_by_bot", lambda repo, n: by_bot)
    monkeypatch.setattr(ap, "accepted_now", lambda repo, n, pol, var: (True, "", {"labels": [{"name": "accepted"}]}))
    monkeypatch.setattr(ap, "runs_busy", lambda repo, n, *a, **k: "")
    monkeypatch.setattr(ap, "stop_resume", lambda *a: resumed.append(a))
    assert ap.sweep_limit_stops("o/r", {}, "") == []
    assert resumed == []


# C4 -------------------------------------------------------------------------

def blocker(board, state="FAILURE"):
    w = _load("waiting_1640", ROOT / "scripts" / "waiting.py")
    w.board_of = lambda item, read_all=None: (board, True)
    pr = {"number": 9, "isDraft": False, "author": {"login": "dilux-bot"}, "labels": {"nodes": [{"name": "autopilot"}]},
          "closingIssuesReferences": {"nodes": []},
          "commits": {"nodes": [{"commit": {"oid": HEAD, "statusCheckRollup": {"state": state}}}]}}
    return w, w.blocker_of(pr, rounds=3, deciders=[])


def test_c4_with_its_tries_spent_it_waits_on_the_limit_never_a_round(ap):
    assert hasattr(ap, "API_LIMIT_SPENT_WAIT"), "a limit with its tries spent has no wait of its own"
    runs = [run(1), run(2), run(3)]
    # Past the reset, within one more window of the limit: still the limit's.
    steps = steps_at(ap, [JOB], runs, epoch(ENDED) + 3600 + ap.API_LIMIT_SPENT_WAIT - 60)
    assert [s["step"] for s in steps] == ["limit"], steps
    # Spent before the reset too: it says so at once, never "runs again then".
    assert [s["step"] for s in steps_at(ap, [JOB], runs, epoch(ENDED) + 60)] == ["limit"]
    assert steps[0]["check"] == JOB and ap.red_checks_of(steps) == []
    wrote = []
    ap.head_checks_apply("o/r", 5, 7, HEAD, steps, call=lambda *a: "", board=lambda *a, **k: wrote.append((a, k)), state={})
    keys = [k for a, k in wrote if a[1] == 5][-1]
    assert keys["api_limit_spent"] is True and keys["api_limit_checks"] == [JOB]


def test_c4_the_board_says_it_waits_on_the_limit_and_names_the_job():
    spent = {"api_limit_checks": [JOB], "api_limit_head": HEAD, "api_limit_reset": int(epoch(ENDED) + 3600), "api_limit_spent": True}
    w, (what, who) = blocker(spent)
    assert hasattr(w, "api_limit_wait"), "waiting.py reads no check the API limit cut"
    assert JOB in what and "rate limit" in what and "every try" in what, what
    assert who == w.RATE_LIMIT_WHO and w.people({"author": {"login": "x"}}, who, ["maintainer"]) == []
    # While it waits for the reset: when it runs again.
    _, (what, who) = blocker(dict(spent, api_limit_spent=False))
    assert JOB in what and "2026-12-24 00:00 UTC" in what and who == w.RATE_LIMIT_WHO, what
    # Another head's, or a head whose checks are green again: not this wait.
    assert JOB not in blocker(dict(spent, api_limit_head="b" * 40))[1][0]
    assert JOB not in blocker(spent, state="SUCCESS")[1][0]


# The review of #1869 -----------------------------------------------------------

def test_a_spent_limit_ends_in_the_counted_fix_after_one_more_window(ap):
    """A spent `limit` is no wait with no end: one more window past its
    reset, it is the counted fix it was before #1640, whose usual stop names
    a person, and the sweep's board-only call takes its keys off."""
    assert hasattr(ap, "API_LIMIT_SPENT_WAIT"), "a limit with its tries spent has no wait of its own"
    runs = [run(1), run(2), run(3)]
    steps = steps_at(ap, [JOB], runs, epoch(ENDED) + 3600 + ap.API_LIMIT_SPENT_WAIT)
    assert [s["step"] for s in steps] == ["fix"], steps
    assert [s["check"] for s in ap.red_checks_of(steps)] == [JOB]
    wrote = []
    state = {"api_limit_head": HEAD, "api_limit_checks": [JOB], "api_limit_spent": True}
    ap.head_checks_apply("o/r", 5, 7, HEAD, [s for s in steps if s["step"] != "fix"], call=lambda *a: "",
                         board=lambda *a, **k: wrote.append((a, k)), state=state, limit_board=True)
    assert {"api_limit_checks": None, "api_limit_head": None, "api_limit_reset": None, "api_limit_spent": None} in \
        [k for a, k in wrote if a[1] == 5]


def test_a_limited_job_beside_a_red_product_check_keeps_the_product_s_round(ap):
    runs = [run(1), run(10, name=PRODUCT, log="FAILED tests/test_a.py::test_b - AssertionError\n1 failed"),
            run(11, name=PRODUCT, log="FAILED tests/test_a.py::test_b - AssertionError\n1 failed")]
    steps = steps_at(ap, [JOB, PRODUCT], runs, epoch(ENDED) + 60)
    assert sorted(s["step"] for s in steps) == ["fix", "limit-wait"], steps
    assert [s["check"] for s in ap.red_checks_of(steps)] == [PRODUCT]


def _rollup(*names):
    return {"state": "FAILURE", "contexts": {"nodes": [{"__typename": "CheckRun", "name": n, "conclusion": "FAILURE"} for n in names]}}


def test_the_limit_line_never_hides_another_red_check():
    w = _load("waiting_1869", ROOT / "scripts" / "waiting.py")
    # The product's own round ran at this head (`own_fix_head`, #1318), and the rounds are spent.
    spent = {"api_limit_checks": [JOB], "api_limit_head": HEAD, "api_limit_reset": int(epoch(ENDED) + 3600), "api_limit_spent": True,
             "own_fix_head": HEAD}
    w.board_of = lambda item, read_all=None: (spent, True)

    def of(*names):
        pr = {"number": 9, "isDraft": False, "author": {"login": "dilux-bot"}, "labels": {"nodes": [{"name": "autopilot"}]},
              "closingIssuesReferences": {"nodes": []}, "commits": {"nodes": [{"commit": {"oid": HEAD, "statusCheckRollup": _rollup(*names)}}]}}
        return w.blocker_of(pr, rounds=0, deciders=[])
    # Alone (the engine's verdict red with it counts for nothing): the limit's.
    verdict = w._verdict_check()[0]
    what, who = of(JOB, *([verdict] if verdict else []))
    assert JOB in what and who == w.RATE_LIMIT_WHO, what
    # A product's check red beside it, the rounds spent: the red-check rule, a person.
    what, who = of(JOB, PRODUCT)
    assert what == w.ROUNDS_SPENT and who == w.MAINTAINER, (what, who)
    assert w.people({"author": {"login": "x"}}, who, ["maintainer"]) == ["maintainer"]


def test_the_sweep_s_cheap_read_is_named_not_matched_by_its_wording(ap):
    """_limit_stop reads the rest only when the lean read ends at
    LIMIT_NONE_FAILED, a constant, never a prefix of its wording."""
    assert hasattr(ap, "limit_stop_step") and hasattr(ap, "LIMIT_NONE_FAILED"), "no pass reads a stop made for the API limit"
    lean = {"accepted": True, "labels": [], "busy": False, "board": {"red_checks": [{"check": "?"}], "red_checks_head": HEAD}}
    assert ap.limit_stop_step(stopped(), {}, True, lean, [], []) == ("keep", ap.LIMIT_NONE_FAILED)
    assert 'startswith("no check failed")' not in inspect.getsource(ap._limit_stop)
