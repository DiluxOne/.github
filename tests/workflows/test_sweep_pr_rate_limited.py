"""#1533 C3: a decision or a review GitHub's API rate limit stopped, whose
reset on the pull request's board (`rate_limited`) has passed, is started
again by the hourly sweep once: autopilot.py pr_rate_limit_step says
`rerun`, and sweep_pr_rate_limited re-runs that one job of the head's last
run (`POST …/jobs/{id}/rerun`, its dependents with it) and writes
`rate_limited_rerun=<reset>`, so the next sweep runs nothing."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HEAD = "7c6e4ec7"
NOW = 1_900_000_000


def load():
    spec = importlib.util.spec_from_file_location("autopilot_1533_c3", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def need(mod, *names):
    missing = [n for n in names if not hasattr(mod, n)]
    assert not missing, f"missing: {', '.join(missing)}"


def board(**more):
    return {"rate_limited": NOW - 60, "rate_limited_head": HEAD, "rate_limited_job": "decision", **more}


def test_the_step_reruns_once_a_past_reset_at_the_head():
    ap = load()
    need(ap, "pr_rate_limit_step")
    step = lambda b, head=HEAD: ap.pr_rate_limit_step(b, head, NOW)[0]  # noqa: E731
    assert step(board()) == "rerun"
    assert step(board(rate_limited_job="review")) == "rerun"
    assert step(board(rate_limited=NOW + 600)) == "", "not reset yet"
    assert step(board(), "another") == "", "another head: its own runs"
    assert step(board(rate_limited_rerun=NOW - 60)) == "", "already re-run for that reset"
    assert step(board(rate_limited_rerun=NOW - 7200)) == "rerun", "a later reset is re-run again"
    assert step(board(rate_limited="soon")) == "" and step({}) == ""


def sweep(ap, st, jobs):
    """sweep_pr_rate_limited over one open autopilot pull request whose
    board is ST and whose head's last run holds JOBS; what it posted and
    wrote."""
    posted, written = [], []

    def gh(*args):
        if args[:3] == ("api", "-X", "POST"):
            posted.append(args[3])
            return ""
        if args[:1] == ("api",) and "/jobs" in args[1]:
            return '{"jobs": %s}' % __import__("json").dumps(jobs)
        raise AssertionError(f"unexpected gh {args}")

    ap.gh = gh
    ap.open_prs = lambda g, repo, *a, fields="": [{"number": 9, "headRefOid": HEAD}]
    ap.board_state = lambda repo, n, item="issue": (st, True)
    ap.all_pages = lambda g, url, key: [{"id": 77, "status": "completed"}]

    def set_board(repo, n, item="issue", **changes):
        written.append((n, item, changes))
        st.update(changes)
    ap.set_board = set_board
    return ap.sweep_pr_rate_limited("o/r", now=NOW), posted, written


def test_the_sweep_reruns_the_decision_once():
    ap = load()
    need(ap, "sweep_pr_rate_limited")
    st = board()
    jobs = [{"id": 5, "name": "review / Claude review"}, {"id": 6, "name": "auto-merge / Auto-merge decision"},
            {"id": 7, "name": "auto-merge / Auto-merge decision · left to the rate limit"}]
    failed, posted, written = sweep(ap, st, jobs)
    assert failed == [] and posted == ["repos/o/r/actions/jobs/6/rerun"]
    assert written == [(9, "pr", {"rate_limited_rerun": NOW - 60})]
    failed, posted, written = sweep(ap, st, jobs)
    assert (failed, posted, written) == ([], [], []), "once"


def test_the_sweep_reruns_the_review_once():
    ap = load()
    need(ap, "sweep_pr_rate_limited")
    st = board(rate_limited_job="review")
    jobs = [{"id": 5, "name": "review / Claude review"}, {"id": 8, "name": "review / Claude review · left to the rate limit"}]
    failed, posted, _ = sweep(ap, st, jobs)
    assert failed == [] and posted == ["repos/o/r/actions/jobs/5/rerun"]
    assert sweep(ap, st, jobs)[1] == []


def test_a_reset_still_ahead_reruns_nothing():
    ap = load()
    need(ap, "sweep_pr_rate_limited")
    failed, posted, written = sweep(ap, board(rate_limited=NOW + 600), [{"id": 6, "name": "auto-merge / Auto-merge decision"}])
    assert (failed, posted, written) == ([], [], [])


def test_the_hourly_sweep_runs_the_pass():
    text = (ROOT / ".github" / "workflows" / "autopilot-sweep.yml").read_text()
    assert "autopilot.py sweep pr-rate-limited" in text
    assert text.index("autopilot.py sweep pr-rate-limited") > text.index("autopilot.py sweep model-limited")
    ap = (ROOT / "scripts" / "autopilot.py").read_text()
    assert 'argv[:2] == ["sweep", "pr-rate-limited"]' in ap


def test_a_person_s_pull_request_is_run_again_too_but_never_a_fork_s():
    """The `rate-limited` jobs, the decision's skip and the waiting view
    cover every pull request of the repository's own branches, so the
    re-run does too (#1535's review): a person's pull request, with no
    `autopilot` label, is not left waiting on a re-run that never comes. A
    fork's pull request never gets the board keys and is not read."""
    ap = load()
    need(ap, "sweep_pr_rate_limited")
    prs = [{"number": 9, "headRefOid": HEAD, "labels": ["autopilot"]}, {"number": 10, "headRefOid": HEAD, "labels": []},
           {"number": 11, "headRefOid": HEAD, "labels": [], "isCrossRepository": True}]
    asked, read = [], []

    def open_prs(g, repo, *filters, fields=""):
        asked.append((filters, fields))
        want = filters[filters.index("--label") + 1] if "--label" in filters else None
        return [dict(p, labels=None) for p in prs if want is None or want in p["labels"]]
    boards = {9: board(), 10: board(), 11: board()}
    posted, written = [], []

    def gh(*args):
        if args[:3] == ("api", "-X", "POST"):
            posted.append(args[3])
            return ""
        return '{"jobs": [{"id": 6, "name": "auto-merge / Auto-merge decision"}]}'
    ap.gh = gh
    ap.open_prs = open_prs
    ap.board_state = lambda repo, n, item="issue": (read.append(n), (boards[n], True))[1]
    ap.all_pages = lambda g, url, key: [{"id": 77, "status": "completed"}]
    ap.set_board = lambda repo, n, item="issue", **changes: (written.append(n), boards[n].update(changes))
    assert ap.sweep_pr_rate_limited("o/r", now=NOW) == []
    assert written == [9, 10] and posted == ["repos/o/r/actions/jobs/6/rerun"] * 2, "a person's pull request is run again too"
    assert "isCrossRepository" in asked[0][1], asked
    assert read == [9, 10], "a fork's pull request is not read"
