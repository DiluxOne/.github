"""#1968: the hourly sweep and a merge decision that waited for a required
check with no check run at the head yet. While the check does not exist and
another `pull_request` run of the head may still create it, every check that
does exist can be green: deciding again there spent the one re-decision of
that head (`check_wait_rerun_head`), and nothing decided it afterwards. The
sweep runs here on a real board, with gh stood in."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SHA = "a" * 40
PIPELINE, LINT = "pipeline", "lint"
RUNS = f"repos/o/r/actions/runs?head_sha={SHA}"


def load(name, file):
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def check_run(name, status="COMPLETED", conclusion="SUCCESS"):
    return {"__typename": "CheckRun", "name": name, "status": status, "conclusion": conclusion if status == "COMPLETED" else None}


def a_run(**over):
    """A workflow run of the head that is not the decision's own."""
    return {"id": 66, "status": "in_progress", "event": "pull_request", "head_sha": SHA, **over}


class World:
    """o/r with its open pull request #8, whose decision waited for
    `pipeline` at SHA (what merge-method.py wait writes): CHECKS, the head's
    check runs, and OTHERS, its workflow runs beside the decision's own (55,
    finished), are changed from one sweep to the next."""

    def __init__(self, tmp_path, monkeypatch, board=None):
        fx = tmp_path / "fx"
        fx.mkdir()
        for k, v in (("RECEIPTS_FIXTURE", str(fx)), ("GITHUB_REPOSITORY", "o/r"), ("DX_BOT_APP", "dilux-bot"),
                     ("DX_BOT_LOGIN", "dilux-bot[bot]"), ("LATEST_REF", "")):
            monkeypatch.setenv(k, v)
        for k in ("PR", "NUMBER", "BODY"):
            monkeypatch.delenv(k, raising=False)
        self.ap = load("autopilot_1968_sweep", "autopilot.py")
        self.ap.set_board("o/r", 8, "pr", **(board or {"check_wait": [PIPELINE], "check_wait_head": SHA, "decision": "wait", "decision_head": SHA}))
        self.checks, self.others, self.unread, self.calls = [], [], False, []
        monkeypatch.setattr(self.ap, "gh", self.gh)

    def gh(self, *args, input_text=None):
        a = [str(x) for x in args]
        self.calls.append(a)
        if a[:2] == ["api", "graphql"]:
            return json.dumps({"data": {"repository": {"pullRequests": {"nodes": [{
                "number": 8, "isDraft": False, "headRefOid": SHA, "commits": {"nodes": [{"commit": {"oid": SHA, "statusCheckRollup": {
                    "state": "SUCCESS", "contexts": {"pageInfo": {"hasNextPage": False}, "nodes": self.checks}}}}]}}]}}}})
        if a[:1] == ["api"] and a[1].startswith("repos/o/r/actions/runs?"):
            if self.unread:
                raise RuntimeError("HTTP 502: Bad Gateway")
            return json.dumps({"workflow_runs": [{"id": 55, "status": "completed", "event": "pull_request", "head_sha": SHA}, *self.others]})
        if a[:1] == ["api"] and "/jobs?" in a[1]:
            mine = a[1].startswith("repos/o/r/actions/runs/55/")
            return json.dumps({"jobs": [{"id": 900, "name": "Pipeline / Auto-merge / Auto-merge decision"}] if mine else []})
        return ""

    def sweep(self, checks, others=()):
        """One sweep: (its exit code, whether it ran the decision again)."""
        self.checks, self.others = checks, list(others)
        self.calls.clear()
        code = self.ap.main(["sweep", "decision-rerun"])
        asked = [c[3] for c in self.calls if c[:3] == ["api", "-X", "POST"] and c[3].endswith("/rerun")]
        assert asked in ([], ["repos/o/r/actions/jobs/900/rerun"]), asked
        return code, bool(asked)

    def runs_read(self):
        return len([c for c in self.calls if len(c) > 1 and c[1].startswith(RUNS)])

    def board(self):
        state, intact = self.ap.board_state("o/r", 8, "pr")
        assert intact
        return state


# C2: the check comes, and every check of the head is green.

def test_c2_the_one_new_decision_is_kept_until_the_check_came(tmp_path, monkeypatch, capsys):
    w = World(tmp_path, monkeypatch)
    # The check does not exist yet and another run is going: left alone.
    assert w.sweep([check_run(LINT)], [a_run()]) == (0, False)
    assert "check_wait_rerun_head" not in w.board()
    said = capsys.readouterr().out
    assert f"`{PIPELINE}`" in said and "next sweep" in said, said
    # It was created and is running: nothing, as before.
    assert w.sweep([check_run(LINT), check_run(PIPELINE, "IN_PROGRESS")], [a_run()]) == (0, False)
    # Every check is green: decided again at that head, once, with no release.
    green = [check_run(LINT), check_run(PIPELINE)]
    assert w.sweep(green, [a_run(status="completed")]) == (0, True)
    assert w.board()["check_wait_rerun_head"] == SHA
    assert w.sweep(green, [a_run(status="completed")]) == (0, False)


def test_c2_with_the_check_there_it_is_decided_at_once_with_no_extra_read(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch)
    # Another run of the head still going changes nothing: the check came.
    assert w.sweep([check_run(LINT), check_run(PIPELINE)], [a_run()]) == (0, True)
    assert w.runs_read() == 1, "only decision_redo reads the head's runs"


@pytest.mark.parametrize("status", ["queued", "waiting", "requested", "pending", "in_progress"])
def test_c2_any_run_of_the_head_not_finished_keeps_it(tmp_path, monkeypatch, status):
    w = World(tmp_path, monkeypatch)
    assert w.sweep([check_run(LINT)], [a_run(status=status)]) == (0, False)
    assert "check_wait_rerun_head" not in w.board()
