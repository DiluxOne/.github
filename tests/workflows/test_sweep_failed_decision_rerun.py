"""#1282 C1, C3: the hourly sweep runs the merge decision again on an open
pull request whose last decision failed (its own check run concluded
FAILURE, every other check green) even when its board holds no
`merge_failed`, as DiluxOne/dilux-agentic-workflow#125's did after the bug
#1268 fixed. Such a failure names no engine, so it counts as older than the
latest release, and is re-run once per head and release. The sweep also
prints one line for every open, non-draft pull request it leaves, naming
the checks that are not green, so none is passed over in silence. Pure
`decision_rerun`; `sweep decision-rerun` runs here with gh stood in."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HEAD = "a" * 40
LATEST = "c" * 40

FAILED_DECISION = [{"__typename": "CheckRun", "name": "Review", "status": "COMPLETED", "conclusion": "SUCCESS"},
                   {"__typename": "StatusContext", "context": "ci/x", "state": "SUCCESS"},
                   {"__typename": "CheckRun", "name": "Pipeline / Auto-merge / Auto-merge decision",
                    "status": "COMPLETED", "conclusion": "FAILURE"}]


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_failed_decision_rerun", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def pr(nodes=None, state="FAILURE", head=HEAD, number=125, draft=False):
    nodes = FAILED_DECISION if nodes is None else nodes
    return {"number": number, "isDraft": draft, "headRefOid": head,
            "commits": {"nodes": [{"commit": {"oid": head, "statusCheckRollup": {
                "state": state, "contexts": {"pageInfo": {"hasNextPage": False}, "nodes": nodes}}}}]}}


def test_a_red_decision_with_no_failure_on_the_board_runs_again():
    ap = autopilot()
    assert ap.decision_rerun(pr(), {}, LATEST)[0] == "rerun"


def test_once_per_head_and_release():
    ap = autopilot()
    done = {"decision_rerun_head": HEAD, "decision_rerun_ref": LATEST}
    assert ap.decision_rerun(pr(), done, LATEST)[0] == ""
    # The next release: once more.
    assert ap.decision_rerun(pr(), done, "e" * 40)[0] == "rerun"
    # A new head: its own pipeline decides, and it is re-run once too.
    assert ap.decision_rerun(pr(head="d" * 40), done, LATEST)[0] == "rerun"


def test_not_when_another_check_is_red_or_runs_or_the_release_is_unknown():
    ap = autopilot()
    red = FAILED_DECISION + [{"__typename": "CheckRun", "name": "Tests", "status": "COMPLETED", "conclusion": "FAILURE"}]
    running = FAILED_DECISION + [{"__typename": "CheckRun", "name": "Tests", "status": "IN_PROGRESS", "conclusion": None}]
    assert ap.decision_rerun(pr(red), {}, LATEST)[0] == ""
    assert ap.decision_rerun(pr(running), {}, LATEST)[0] == ""
    assert ap.decision_rerun(pr(), {}, "")[0] == ""
    assert ap.decision_rerun(pr(draft=True), {}, LATEST)[0] == ""
    # A decision that did not fail (green, nothing expected) and recorded how it ended at this head (#1855): nothing.
    green = [dict(c, conclusion="SUCCESS") if c.get("__typename") == "CheckRun" else c for c in FAILED_DECISION]
    merged = {"decision": "merge", "decision_ref": LATEST, "decision_head": HEAD}
    assert ap.decision_rerun(pr(green, state="SUCCESS"), merged, LATEST)[0] == ""


class World:
    def __init__(self, tmp_path, monkeypatch, nodes):
        fx = tmp_path / "fx"
        fx.mkdir()
        for k, v in (("RECEIPTS_FIXTURE", str(fx)), ("GITHUB_REPOSITORY", "o/r"), ("DX_BOT_APP", "dilux-bot"),
                     ("DX_BOT_LOGIN", "dilux-bot[bot]"), ("LATEST_REF", LATEST)):
            monkeypatch.setenv(k, v)
        for k in ("PR", "NUMBER", "BODY"):
            monkeypatch.delenv(k, raising=False)
        self.ap = ap = autopilot()
        self.calls = []

        def fake_gh(*args, input_text=None):
            a = [str(x) for x in args]
            self.calls.append(a)
            if a[:2] == ["api", "graphql"]:
                return json.dumps({"data": {"repository": {"pullRequests": {"nodes": nodes}}}})
            if a[:1] == ["api"] and a[1].startswith("repos/o/r/actions/runs?"):
                return json.dumps({"workflow_runs": [{"id": 55, "status": "completed", "head_sha": HEAD}]})
            if a[:1] == ["api"] and a[1].startswith("repos/o/r/actions/runs/55/jobs"):
                return json.dumps({"jobs": [{"id": 900, "name": "Pipeline / Auto-merge / Auto-merge decision"}]})
            return ""

        monkeypatch.setattr(ap, "gh", fake_gh)

    def reran(self):
        # #1663: under a newer release the whole run, so its workflow decides.
        return ["api", "-X", "POST", "repos/o/r/actions/runs/55/rerun"] in self.calls


def test_the_sweep_reruns_it_and_records_head_and_release(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, [pr()])
    assert w.ap.main(["sweep", "decision-rerun"]) == 0
    assert w.reran(), w.calls
    st, intact = w.ap.board_state("o/r", 125, "pr")
    assert intact and st.get("decision_rerun_head") == HEAD and st.get("decision_rerun_ref") == LATEST
    w.calls.clear()
    assert w.ap.main(["sweep", "decision-rerun"]) == 0
    assert not w.reran(), "within one release, once"


def test_the_sweep_names_every_pull_request_it_leaves(tmp_path, monkeypatch, capsys):
    red = FAILED_DECISION + [{"__typename": "CheckRun", "name": "Tests", "status": "COMPLETED", "conclusion": "FAILURE"}]
    w = World(tmp_path, monkeypatch, [pr(red, number=7)])
    assert w.ap.main(["sweep", "decision-rerun"]) == 0
    assert not w.reran()
    out = capsys.readouterr().out
    line = next((l for l in out.splitlines() if l.startswith("#7:")), "")
    assert line and "Tests" in line, out


# C3 -------------------------------------------------------------------------

def test_each_criterion_has_its_test():
    # C1 here, C2 in its own file: each fails at the base (no red decision
    # re-run, no person_merges on the board) and passes with the fix.
    path = ROOT / "tests/workflows/test_board_person_merges.py"
    assert path.is_file(), "C2 has no test"
    c2 = path.read_text(encoding="utf-8")
    assert "person_merges" in c2 and "def test_" in c2
    here = Path(__file__).read_text(encoding="utf-8")
    assert "def test_a_red_decision_with_no_failure_on_the_board_runs_again" in here
