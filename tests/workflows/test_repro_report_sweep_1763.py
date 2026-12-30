"""#1763 C5: when a lane's fix merges and its accepted report has criteria no
test on the default branch covers, the report stays open, its board names
them, and the autopilot goes on with them. C6: once a test covers each and no
fix of it is open, it closes. A report nobody accepted closes with its
lane's fix, as before.

The commands run with GitHub and the board replaced by a small world; the
workflow's step runs as written, with stubs."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from repro_world import BODY, HEAD, LANE, PR, REPORT, REPRO_TEST, SPEC, World, ap, pull, receipts  # noqa: E402
from steps import run, step  # noqa: E402

LEFT = {HEAD: [REPRO_TEST], "HEAD": [REPRO_TEST, "tests/workflows/test_two.py"]}


def sweep(monkeypatch, merged=False):
    """The sweep's pass; MERGED: issue-accepted.yml's, for this report alone,
    when its lane's fix PR merged."""
    for k, v in {"REPORT": str(REPORT), "FIX": str(PR), "LANE_ISSUE": str(LANE)}.items():
        monkeypatch.setenv(k, v) if merged else monkeypatch.delenv(k, raising=False)
    assert hasattr(ap, "sweep_repro_reports"), "nothing goes on with a report once its lane's fix ends"
    return ap.main(["sweep", "repro-reports"])


def closed(w):
    return [c for c in w.calls if c[:2] == ["issue", "close"]]


def ended(monkeypatch, **kw):
    """The world once the lane's fix merged."""
    return World(monkeypatch, **{"prs": [pull(PR, "MERGED")], "lane_state": "CLOSED", "body": BODY + SPEC, "files": LEFT, **kw})


# --- C5 ----------------------------------------------------------------------

def test_c5_the_merge_leaves_the_report_open_names_what_is_left_and_goes_on(monkeypatch):
    w = ended(monkeypatch)
    # With no waiting record: the merge itself starts it on what is left.
    assert sweep(monkeypatch, merged=True) == 0
    assert closed(w) == [], "the report closes with criteria nobody worked on"
    assert w.board.get("repro_unmet") == ["C1"], f"its board does not say what is left: {w.board}"
    assert len(w.starts()) == 1, w.calls
    # The run it started opens the report's own pull request: still open,
    # still named, and nothing is started again.
    w.report["labels"]["nodes"] = [{"name": "accepted"}]
    w.report["closedByPullRequestsReferences"]["nodes"] = [pull(1800)]
    assert sweep(monkeypatch) == 0
    assert (closed(w), len(w.starts()), w.board.get("repro_unmet")) == ([], 1, ["C1"])


def test_c5_what_is_left_is_a_line_of_the_reports_board():
    text = receipts.board_text(REPORT, True, None, None, state={"repro_unmet": ["C1", "C4"]})
    assert "Not met yet: C1, C4" in text, text


def test_c5_what_is_left_is_named_though_the_start_must_wait(monkeypatch):
    w = ended(monkeypatch)
    w.holder = "a person claimed it"
    assert sweep(monkeypatch, merged=True) == 0
    assert (closed(w), w.starts(), w.board.get("repro_unmet")) == ([], [], ["C1"])
    # The runs in progress could not be read there (the job's token may not):
    # nothing starts twice, and the next sweep starts it.
    w = ended(monkeypatch)

    def unread(*a, **k):
        raise RuntimeError("HTTP 403")
    monkeypatch.setattr(ap, "runs_busy", unread)
    assert sweep(monkeypatch, merged=True) == 0
    assert (closed(w), w.starts(), w.board.get("repro_unmet")) == ([], [], ["C1"])
    monkeypatch.setattr(ap, "runs_busy", lambda *a, **k: [])
    assert sweep(monkeypatch) == 0
    assert len(w.starts()) == 1


def test_c5_a_report_nobody_accepted_closes_with_its_fix_as_before(monkeypatch):
    for kw in ({"labels": ()}, {"who": "someone"}):
        w = ended(monkeypatch, **kw)
        assert sweep(monkeypatch, merged=True) == 0
        assert len(closed(w)) == 1 and w.starts() == [], w.calls
        call = closed(w)[0]
        said = call[call.index("--comment") + 1]
        assert call[2] == str(REPORT) and "completed" in call and f"#{PR}" in said and f"#{LANE}" in said, call
        # The hourly pass closes no report on its own word.
        w = ended(monkeypatch, **kw)
        assert sweep(monkeypatch) == 0 and closed(w) == []


def test_c5_what_cannot_be_read_closes_nothing(monkeypatch):
    w = ended(monkeypatch)

    def unread(repo, login, n=""):
        return None
    monkeypatch.setattr(ap.autonomy, "may_accept_live", unread)
    assert sweep(monkeypatch, merged=True) == 1
    assert closed(w) == [] and w.starts() == []
    w = ended(monkeypatch)
    w.lane["title"] = "another"
    assert sweep(monkeypatch, merged=True) == 1
    assert closed(w) == []


def test_c5_the_merges_job_asks_the_sweep_and_closes_nothing_itself(tmp_path):
    fake = """import json, os, sys
with open(os.environ["DX_CALLS"], "a") as f:
    f.write(json.dumps([os.path.basename(__file__), *sys.argv[1:]] + [f"{k}={os.environ.get(k)}" for k in ("REPORT", "FIX", "LANE_ISSUE")]) + "\\n")
if sys.argv[1:] == ["evidence"]:
    print(json.dumps({"report": 1759}))
"""
    ran = run(step("issue-accepted.yml", "Close the report it came from"), tmp_path, central=False, stubs={"gh": "echo OPEN"},
              files={f".dx-central/scripts/{n}": fake for n in ("autopilot.py", "repro-lane.py")},
              env={"GH_TOKEN": "t", "BODY_TEXT": "x", "NUMBER": str(LANE), "PR": str(PR)})
    assert ran.code == 0, ran.stderr
    assert [c for c in ran.of("gh") if c[:2] == ["issue", "close"]] == [], "the report is closed outright"
    assert ran.of("autopilot.py") == [["sweep", "repro-reports", f"REPORT={REPORT}", f"FIX={PR}", f"LANE_ISSUE={LANE}"]], ran.calls


def test_c5_the_fixs_pull_request_refers_to_the_report_and_never_closes_it(monkeypatch):
    w = World(monkeypatch)
    lane = w.lane["body"] + f"\n### Spec: approach\n\nx\n\n### Spec: files\n\nscripts/x.py\n\n### Spec: tests\n\n- C1 → {REPRO_TEST}\n"
    text = ap.draft(str(LANE), "Bug", w.lane["title"], lane)["body"]
    assert f"Closes #{LANE}." in text and f"Refs #{REPORT}" in text, text
    assert f"Closes #{REPORT}" not in text
    assert "Refs #" not in ap.draft("7", "Bug", "It breaks", BODY)["body"], "another issue's refers to none"


# --- C6 ----------------------------------------------------------------------

ALL = {HEAD: [REPRO_TEST], "HEAD": [REPRO_TEST, "tests/workflows/test_two.py", "tests/workflows/test_whole.py"]}


def test_c6_the_report_closes_when_the_last_fix_merges(monkeypatch):
    # The lane's fix is the last: at its merge.
    w = ended(monkeypatch, files=ALL, board={"repro_unmet": ["C1"], "repro_waits": PR, "repro_takes": ["C1"]})
    assert sweep(monkeypatch, merged=True) == 0
    assert len(closed(w)) == 1, f"every criterion is met and the report stays open: {w.calls}"
    call = closed(w)[0]
    assert call[2] == str(REPORT) and call[call.index("--reason") + 1] == "completed" and f"#{PR}" in call[call.index("--comment") + 1], call
    assert w.starts() == [] and not {"repro_unmet", "repro_waits", "repro_takes"} & set(w.board), w.board
    # The run on the report is the last, and GitHub did not close it: the sweep.
    w = ended(monkeypatch, files=ALL, own=[pull(1800, "MERGED"), pull(1799, "CLOSED")], board={"repro_unmet": ["C1"], "repro_started": "2026-12-27T00:00:00Z"})
    assert sweep(monkeypatch) == 0
    said = closed(w)[0][closed(w)[0].index("--comment") + 1]
    assert f"#{PR}" in said and "#1800" in said and "#1799" not in said, said


def test_c6_it_stays_open_while_a_fix_of_it_is_open(monkeypatch):
    w = ended(monkeypatch, files=ALL, own=[pull(1800)])
    assert sweep(monkeypatch) == 0 and closed(w) == []
    w = World(monkeypatch, prs=[pull(PR)], body=BODY + SPEC, files=ALL)
    assert sweep(monkeypatch) == 0 and closed(w) == []


def test_c6_a_report_no_fix_of_which_merged_is_not_closed(monkeypatch):
    # Its lane's fix was closed unmerged: the bug is still there, whatever
    # the tests named. What waited for that fix starts.
    w = ended(monkeypatch, files=ALL, prs=[pull(PR, "CLOSED")], lane_state="OPEN", board={"repro_waits": PR, "repro_takes": []})
    assert sweep(monkeypatch) == 0
    assert closed(w) == [] and len(w.starts()) == 1, w.calls


def test_c6_an_acceptance_that_does_not_count_closes_nothing_in_the_sweep(monkeypatch):
    w = ended(monkeypatch, files=ALL, who="someone")
    assert sweep(monkeypatch) == 0 and closed(w) == []


def test_c6_it_stays_open_while_a_run_of_it_is_on_its_way(monkeypatch):
    # Between its Spec and its draft, the run on the report has no pull
    # request yet, and the Spec may name a test file that already exists.
    w = ended(monkeypatch, files=ALL)
    w.busy = [7]
    assert sweep(monkeypatch) == 0 and closed(w) == [], "closed under the run that works on it"
    w.busy = []
    assert sweep(monkeypatch) == 0 and len(closed(w)) == 1


def test_c5_its_own_pull_request_a_person_closed_is_not_started_over(monkeypatch):
    # The missed starts' pass knows that hold and what lifts it (#1538).
    w = ended(monkeypatch, own=[pull(1800, "CLOSED")])
    assert sweep(monkeypatch) == 0
    assert w.starts() == [] and w.board.get("repro_unmet") == ["C1"], w.calls
