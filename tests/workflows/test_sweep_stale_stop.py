"""#1542: a pull request the rate limit (or GitHub's 5xx) stopped before the
engine knew how to retry it carries `needs-human` and a stop by the bot.
The hourly sweep's `pr-rate-limited` pass reads that last stop: when it
names the rate limit (C1) or an HTTP 5xx (C2) and the head's review or
decision failed, autopilot.py stale_stop_step says `retry`, the board gets
the #1533 keys and `stale_stop_head`, `needs-human` comes off and that one
job runs again, once. Any other stop keeps `needs-human` (C3)."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HEAD = "7c6e4ec7"
NOW = 1_900_000_000
STOP = "<!-- dx-autopilot-stop -->"
BOT = "dilux-bot[bot]"


def load():
    spec = importlib.util.spec_from_file_location("autopilot_1542", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def need(mod, *names):
    missing = [n for n in names if not hasattr(mod, n)]
    assert not missing, f"missing: {', '.join(missing)}"


def stop(reason, log="", login=BOT):
    body = f"{STOP}\n**The autopilot stopped here.** {reason}\n"
    if log:
        body += f"\n> Log: {log}\n"
    return {"user": {"login": login}, "body": body}


RATE = stop("The review could not run.", "gh: API rate limit exceeded for installation ID 123. (HTTP 403)")
FAILED_REVIEW = [{"id": 5, "name": "review / Claude review", "conclusion": "failure"},
                 {"id": 6, "name": "auto-merge / Auto-merge decision", "conclusion": "skipped"}]
FAILED_DECISION = [{"id": 5, "name": "review / Claude review", "conclusion": "success"},
                   {"id": 6, "name": "auto-merge / Auto-merge decision", "conclusion": "failure"}]


def sweep(ap, comments, jobs, st=None, labels=("needs-human",), intact=True):
    """sweep_pr_rate_limited over one open pull request with LABELS, its
    board ST and its COMMENTS, whose head's last run holds JOBS; what it
    posted, wrote on the board and took off."""
    st = {} if st is None else st
    posted, written, removed = [], [], []

    def gh(*args):
        if args[:3] == ("api", "-X", "POST"):
            posted.append(args[3])
            return ""
        if args[:3] == ("api", "-X", "DELETE"):
            removed.append(args[3])
            return ""
        if args[:1] == ("api",) and "/comments" in args[1]:
            return json.dumps([comments])
        if args[:1] == ("api",) and "/jobs" in args[1]:
            return json.dumps({"jobs": jobs})
        raise AssertionError(f"unexpected gh {args}")

    ap.gh = gh
    ap.open_prs = lambda g, repo, *a, fields="": [{"number": 9, "headRefOid": HEAD, "labels": [{"name": n} for n in labels]}]
    ap.board_state = lambda repo, n, item="issue": (st, intact)
    ap.all_pages = lambda g, url, key: [{"id": 77, "status": "completed"}]

    def set_board(repo, n, item="issue", **changes):
        written.append(changes)
        st.update(changes)
    ap.set_board = set_board
    return ap.sweep_pr_rate_limited("o/r", now=NOW), posted, written, removed


def test_c1_the_step_retries_a_rate_limit_stop_once_per_head():
    ap = load()
    need(ap, "stale_stop_step", "stopped_job")
    step = ap.stale_stop_step
    assert step(RATE["body"], {}, HEAD, "review")[0] == "retry"
    assert step(RATE["body"].upper(), {}, HEAD, "decision")[0] == "retry", "any case"
    assert step(RATE["body"], {"stale_stop_head": HEAD}, HEAD, "review")[0] == "", "once per head"
    assert step(RATE["body"], {"stale_stop_head": "older"}, HEAD, "review")[0] == "retry"
    assert step(RATE["body"], {}, HEAD, "")[0] == "", "no failed job of the head"
    assert step("", {}, HEAD, "review")[0] == "", "no stop"


def test_c1_stopped_job_names_the_failed_review_or_decision():
    ap = load()
    need(ap, "stopped_job")
    runs = [{"id": 78, "status": "in_progress"}, {"id": 77, "status": "completed"}, {"id": 76, "status": "completed"}]
    jobs = {78: FAILED_DECISION, 77: FAILED_REVIEW, 76: FAILED_DECISION}
    assert ap.stopped_job(runs, jobs.get) == "review", "the last completed run that holds one"
    assert ap.stopped_job(runs[2:], jobs.get) == "decision"
    green = [{"id": 5, "name": "review / Claude review", "conclusion": "success"}]
    assert ap.stopped_job([{"id": 1, "status": "completed"}], {1: green}.get) == ""
    assert ap.stopped_job([{"id": 1, "status": "completed"}, {"id": 2, "status": "completed"}],
                          {1: [{"id": 9, "name": "lint"}], 2: FAILED_REVIEW}.get) == "review", "a run without either is passed"


def test_c1_the_sweep_takes_needs_human_off_and_reruns_the_review_once():
    ap = load()
    need(ap, "stale_stop_step", "stopped_job")
    st = {}
    failed, posted, written, removed = sweep(ap, [RATE], FAILED_REVIEW, st)
    assert failed == []
    assert removed == ["repos/o/r/issues/9/labels/needs-human"]
    assert posted == ["repos/o/r/actions/jobs/5/rerun"], "the stopped job runs again"
    assert st["stale_stop_head"] == HEAD and st["rate_limited_head"] == HEAD and st["rate_limited_job"] == "review"
    assert st["rate_limited_rerun"] == st["rate_limited"]
    # The label is back (a second stop at the same head): it stays.
    _, posted, written, removed = sweep(ap, [RATE], FAILED_REVIEW, {"stale_stop_head": HEAD})
    assert (posted, written, removed) == ([], [], []), "once per head"


def test_c1_the_sweep_reruns_the_decision():
    ap = load()
    need(ap, "stale_stop_step", "stopped_job")
    failed, posted, _, removed = sweep(ap, [RATE], FAILED_DECISION)
    assert failed == [] and removed and posted == ["repos/o/r/actions/jobs/6/rerun"]


def test_c1_a_person_s_comment_or_an_edited_board_changes_nothing():
    ap = load()
    need(ap, "stale_stop_step", "stopped_job")
    person = stop("The review could not run.", "API rate limit exceeded", login="someone")
    assert sweep(ap, [person], FAILED_REVIEW)[1:] == ([], [], [])
    assert sweep(ap, [RATE], FAILED_REVIEW, intact=False)[1:] == ([], [], [])
    assert sweep(ap, [RATE], FAILED_REVIEW, labels=())[1:] == ([], [], []), "no needs-human"


def test_c1_a_board_write_that_fails_leaves_needs_human_on():
    ap = load()
    need(ap, "stale_stop_step", "stopped_job")
    _, posted, _, removed = sweep(ap, [RATE], FAILED_REVIEW)  # sets up the stand-ins
    posted.clear()
    removed.clear()

    def refuse(*a, **k):
        raise RuntimeError("HTTP 502")
    ap.set_board = refuse
    ap.board_state = lambda repo, n, item="issue": ({}, True)
    assert ap.sweep_pr_rate_limited("o/r", now=NOW) == [9]
    assert removed == [] and posted == [], "the label comes off only once the board says the re-run is owed"


SERVER = [stop("The review could not run.", "gh: HTTP 502: Bad Gateway (https://api.github.com/repos/o/r/pulls/9)"),
          stop("GitHub answered 503 Service Unavailable."),
          stop("The decision failed.", "HTTP/2 500"),
          stop("The decision failed.", "504 Gateway Timeout")]


def test_c2_the_step_retries_a_stop_on_github_s_5xx():
    ap = load()
    need(ap, "stale_stop_step")
    for c in SERVER:
        assert ap.stale_stop_step(c["body"], {}, HEAD, "review")[0] == "retry", c["body"]
        assert ap.stale_stop_step(c["body"], {"stale_stop_head": HEAD}, HEAD, "review")[0] == "", "once per head"


def test_c2_the_sweep_takes_needs_human_off_and_reruns_the_job():
    ap = load()
    need(ap, "stale_stop_step", "stopped_job")
    st = {}
    failed, posted, _, removed = sweep(ap, [SERVER[0]], FAILED_DECISION, st)
    assert failed == [] and removed == ["repos/o/r/issues/9/labels/needs-human"]
    assert posted == ["repos/o/r/actions/jobs/6/rerun"] and st["stale_stop_head"] == HEAD


OTHER = [stop("The checks failed in a way the autopilot could not fix.", "AssertionError: expected 3"),
         stop("The run timed out.", "The job running on runner X has exceeded the maximum execution time"),
         stop("A permission is needed.", "HTTP 403: Resource not accessible by integration"),
         stop("The runner's network failed.", "connection reset by peer"),
         stop("A product choice is needed.")]


def test_c3_the_step_keeps_any_other_stop():
    ap = load()
    need(ap, "stale_stop_step")
    for c in OTHER:
        what, why = ap.stale_stop_step(c["body"], {}, HEAD, "review")
        assert what == "" and "another reason" in why, c["body"]


def test_c3_the_sweep_keeps_needs_human_on_any_other_stop():
    ap = load()
    need(ap, "stale_stop_step", "stopped_job")
    for c in OTHER:
        st = {}
        failed, posted, written, removed = sweep(ap, [c], FAILED_REVIEW, st)
        assert (failed, posted, written, removed) == ([], [], [], []), c["body"]
        assert st == {}


def test_c3_only_the_last_stop_counts():
    ap = load()
    need(ap, "stale_stop_step", "stopped_job")
    assert sweep(ap, [RATE, OTHER[0]], FAILED_REVIEW)[1:] == ([], [], []), "a later stop for another reason"
    assert sweep(ap, [OTHER[0], RATE], FAILED_REVIEW)[3] == ["repos/o/r/issues/9/labels/needs-human"]
