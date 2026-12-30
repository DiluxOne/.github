"""#1763 C4: a report accepted while its lane's fix is on its way does not
lose its other criteria. The start of the autopilot on the report is
recorded on its board as waiting for the lane's pull request, with the
criteria it will take (those no test at that head covers), and the end of
that pull request, merged or closed, starts it, once, with no label and no
comment by a person.

The commands run with GitHub and the board replaced by a small world."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from repro_world import BODY, HEAD, LANE, PR, REPORT, REPRO_TEST, SPEC, World, ap, pull, receipts  # noqa: E402
from steps import run, step, workflow  # noqa: E402


def test_c4_the_start_is_recorded_as_waiting_with_what_it_will_take(monkeypatch, capsys):
    w = World(monkeypatch, prs=[pull(PR)], body=BODY + SPEC)
    assert ap.main(["taken"]) == 1, "a second branch on the same code would start"
    out = capsys.readouterr().out
    assert w.board.get("repro_waits") == PR, f"the start on the report is not recorded as waiting: {w.board}"
    # C3 is the reproduction test's, which is at the head of the lane's
    # branch; the run on the report takes the rest.
    assert w.board.get("repro_takes") == ["C1", "C2"], w.board
    # The caller reads the answer on stdout: the board's line is not on it.
    assert "the fix is already on its way" in out and "the board, on stdout" not in out, out
    # Said on the report, once.
    assert ap.main(["taken"]) == 1
    assert len(w.comments) == 1, w.comments
    assert "C1, C2" in w.comments[0]["body"] and f"#{PR}" in w.comments[0]["body"], w.comments[0]["body"]


def test_c4_with_no_pull_request_yet_it_waits_for_the_lanes_issue(monkeypatch):
    w = World(monkeypatch)
    assert ap.main(["taken"]) == 1
    # With no Spec, no criterion names a test: the run takes every one.
    assert (w.board.get("repro_waits"), w.board.get("repro_takes")) == (LANE, ["C1", "C2", "C3"]), w.board


def test_c4_the_wait_is_a_line_of_the_reports_board():
    text = receipts.board_text(REPORT, True, None, None, state={"repro_waits": PR, "repro_takes": ["C1", "C2"]})
    assert f"Waits for #{PR}; then takes C1, C2" in text, text
    # A state that is not the bot's own words shows none of them.
    text = receipts.board_text(REPORT, True, None, None, state={"repro_waits": "x | y", "repro_takes": ["C1", "@someone"]})
    assert "Waits for" not in text and "| @someone" not in text


def sweep():
    assert hasattr(ap, "sweep_repro_reports"), "nothing goes on with a report once its lane's fix ends"
    return ap.main(["sweep", "repro-reports"])


def test_c4_while_the_lanes_pull_request_is_open_nothing_starts(monkeypatch):
    w = World(monkeypatch, prs=[pull(PR)], board={"repro_waits": PR, "repro_takes": ["C1", "C2"]})
    assert sweep() == 0
    assert w.starts() == [] and w.board["repro_waits"] == PR


@pytest.mark.parametrize("state,lane_state", [("MERGED", "CLOSED"), ("CLOSED", "OPEN")], ids=["merged", "closed"])
def test_c4_the_end_of_the_lanes_pull_request_starts_it_once(monkeypatch, state, lane_state):
    w = World(monkeypatch, prs=[pull(PR, state)], lane_state=lane_state, body=BODY + SPEC, board={"repro_waits": PR, "repro_takes": ["C1", "C2"]},
              files={HEAD: [REPRO_TEST], "HEAD": [REPRO_TEST]})
    assert ap.main(["taken"]) == 0, "the report's own start still finds the ended fix in its way"
    assert sweep() == 0, w.calls
    assert len(w.starts()) == 1 and w.starts()[0][2] == str(REPORT), w.calls
    assert "repro_waits" not in w.board and "repro_takes" not in w.board, "the record is the one run"
    assert w.board.get("swept_start"), "a start the engine loses is asked again as any missed one"
    # No comment, no label by anyone else, and a second pass starts nothing:
    # neither while its continue is on, nor once the run took it off.
    assert w.comments == []
    assert sweep() == 0
    w.report["labels"]["nodes"] = [{"name": "accepted"}]
    assert sweep() == 0
    assert len(w.starts()) == 1, w.calls


def test_c4_only_an_accepted_report_nobody_holds_is_started(monkeypatch):
    ended = {"prs": [pull(PR, "MERGED")], "lane_state": "CLOSED", "board": {"repro_waits": PR, "repro_takes": ["C1"]}}
    w = World(monkeypatch, **ended)
    assert sweep() == 0 and len(w.starts()) == 1
    # Its `accepted` is someone's who does not decide, or a person holds it,
    # or the autopilot stopped on it, or runs on it: the record stays.
    w = World(monkeypatch, who="someone", **ended)
    assert sweep() == 0 and w.starts() == [] and w.board["repro_waits"] == PR
    w = World(monkeypatch, **ended)
    w.holder = "a person claimed it"
    assert sweep() == 0 and w.starts() == [] and w.board["repro_waits"] == PR
    w = World(monkeypatch, labels=("accepted", "needs-human"), **ended)
    assert sweep() == 0 and w.starts() == []
    w = World(monkeypatch, **ended)
    w.busy = [1]
    assert sweep() == 0 and w.starts() == []


def test_c4_a_start_that_cannot_be_asked_for_keeps_the_record(monkeypatch):
    w = World(monkeypatch, prs=[pull(PR, "MERGED")], lane_state="CLOSED", board={"repro_waits": PR, "repro_takes": ["C1"]})
    real = w.gh

    def refused(*args, input_text=None):
        if args[:2] == ("issue", "edit"):
            raise RuntimeError("HTTP 502")
        return real(*args, input_text=input_text)
    monkeypatch.setattr(ap, "gh", refused)
    assert sweep() == 1, "a failed start is said"
    assert (w.board.get("repro_waits"), w.board.get("repro_takes")) == (PR, ["C1"]), "the next sweep would not ask for it"
    assert not {"repro_started", "swept_start", "swept_tries"} & set(w.board), w.board


FAKE = """import json, os, sys
def sweep_repro_reports(repo):
    with open(os.environ["DX_CALLS"], "a") as f:
        f.write(json.dumps(["autopilot.py", *sys.argv[1:], repo]) + "\\n")
sweep_repro_reports(os.environ["GITHUB_REPOSITORY"])
"""


def test_c4_the_hourly_sweep_runs_it(tmp_path):
    names = [s.get("name") for s in workflow("autopilot-sweep.yml")["jobs"]["sweep"]["steps"]]
    assert "Go on with a reproduced report" in names, names
    # Ahead of the missed starts, which would start it without its record.
    assert names.index("Go on with a reproduced report") < names.index("Start a missed one")
    ran = run(step("autopilot-sweep.yml", "Go on with a reproduced report"), tmp_path, central=False,
              files={".dx-central/scripts/autopilot.py": FAKE},
              env={"GH_TOKEN": "t", "REPO": "o/r"})
    assert ran.code == 0, ran.stderr
    assert ran.of("autopilot.py") == [["sweep", "repro-reports", "o/r"]], ran.calls


def test_c4_the_run_on_the_report_is_told_the_reproduction_test(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    body = tmp_path / "body.md"
    body.write_text(BODY, encoding="utf-8")
    w = World(monkeypatch, prs=[pull(PR, "MERGED")], lane_state="CLOSED")
    monkeypatch.setenv("BODY", str(body))
    monkeypatch.setenv("ISSUE_TYPE", "Bug")
    (tmp_path / REPRO_TEST).parent.mkdir(parents=True)
    (tmp_path / REPRO_TEST).write_text("def test_x(): pass\n", encoding="utf-8")
    assert ap.main(["prompt", "spec"]) == 0
    told = [line for line in capsys.readouterr().out.splitlines() if f"`{REPRO_TEST}`" in line]
    assert len(told) == 1 and '"(existing behaviour)"' in told[0], "the Spec's agent is not told of the reproduction test"
    # A test that is not in the tree (the lane's fix never merged) is not named.
    (tmp_path / REPRO_TEST).unlink()
    assert ap.main(["prompt", "spec"]) == 0
    assert REPRO_TEST not in capsys.readouterr().out, w.calls
