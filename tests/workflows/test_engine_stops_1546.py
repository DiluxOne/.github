"""#1546: after a release, the hourly sweep decides again, once per release
and head, each open autopilot pull request that is stopped (`needs-human`)
for a reason of the engine, and corrects a board that asks for `accepted`
on an issue already accepted. `sweep engine-stops` runs here with gh stood
in and the boards on disk (RECEIPTS_FIXTURE); the numbers and names of the
stop comments are invented, their shape the engine's own."""
import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github/workflows"
HEAD = "a" * 40
A, B, C = "b" * 40, "c" * 40, "d" * 40
BOT = "dilux-bot[bot]"
BODY = "Closes #7\n\n<!-- dx-checklist -->\n- [x] **C1** one\n- [x] **C2** two\n<!-- /dx-checklist -->\n"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def runs(n):
    return [{"n": i, "free": False} for i in range(1, n + 1)]


class World:
    """o/r with the autopilot's open pull request #8, which closes #7."""

    def __init__(self, tmp_path, monkeypatch, board=None, labels=("autopilot", "needs-human"), comments=(), merge="CLEAN", red=(), left=(),
                 cap=5, accepted=True, by=BOT, latest=B, busy=(), issue_board=None, issue_labels=("accepted",), refuse="", body=BODY):
        fx = tmp_path / "fx"
        fx.mkdir()
        for k, v in (("RECEIPTS_FIXTURE", str(fx)), ("GITHUB_REPOSITORY", "o/r"), ("DX_BOT_APP", "dilux-bot"),
                     ("DX_BOT_LOGIN", BOT), ("LATEST_REF", latest)):
            monkeypatch.setenv(k, v)
        for k in ("PR", "NUMBER", "BODY", "REPO_AUTONOMY"):
            monkeypatch.delenv(k, raising=False)
        self.monkeypatch, self.ap = monkeypatch, load("autopilot_1546", "autopilot.py")
        ap = self.ap
        assert callable(getattr(ap, "sweep_engine_stops", None)), "autopilot.py decides no old stop again"
        if board:
            ap.set_board("o/r", 8, "pr", **board)
        if issue_board:
            ap.set_board("o/r", 7, **issue_board)
        self.labels, self.issue_labels, self.calls, self.refuse = list(labels), list(issue_labels), [], refuse
        self.cross, self.author = False, "dilux-bot"
        self.red, self.merge = red, merge
        monkeypatch.setattr(ap.autonomy, "policy_in_force", lambda *a, **k: {"autopilot-runs": cap})
        self.accepted = accepted

        def read_accepted(repo, number, pol, var):
            self.calls.append(["accepted", str(number)])
            return self.accepted, "said so", {"number": number, "labels": {"nodes": [{"name": n} for n in self.issue_labels]}}
        monkeypatch.setattr(ap, "accepted_now", read_accepted, raising=False)
        monkeypatch.setattr(ap, "runs_busy", lambda repo, number, run=None: list(busy))
        monkeypatch.setattr(ap, "refresh_board", lambda repo, number: None)
        self.asked = []
        monkeypatch.setattr(ap, "ask_waits", lambda repo, numbers: self.asked.extend(numbers))

        def gh(*args, input_text=None):
            a = [str(x) for x in args]
            self.calls.append(a)
            line = " ".join(a)
            if self.refuse and self.refuse in line:
                raise RuntimeError("HTTP 502")
            if a[:2] == ["api", "graphql"]:
                return json.dumps({"data": {"repository": {"pullRequests": {"nodes": [self.node()]}}}})
            if a[:2] == ["pr", "view"]:
                return json.dumps({"number": 8, "body": body, "isDraft": False, "headRefOid": HEAD, "mergeStateStatus": self.merge,
                                   "labels": [{"name": n} for n in self.labels], "author": {"login": "app/dilux-bot"},
                                   "headRefName": "fix/7-x", "isCrossRepository": False, "comments": list(comments),
                                   "closingIssuesReferences": [{"number": 7}]})
            if "/check-runs?" in line:
                return json.dumps([{"check_runs": [{"name": n, "conclusion": "failure"} for n in self.red]}] if "--slurp" in a
                                  else {"check_runs": [{"name": n, "conclusion": "failure"} for n in self.red]})
            if a[:2] == ["api", "repos/o/r/issues/8/events"]:
                return json.dumps([[{"event": "labeled", "label": {"name": "needs-human"}, "actor": {"login": by}}]])
            if a[:3] == ["api", "-X", "DELETE"] and a[3].endswith("/issues/8/labels/needs-human"):
                self.labels = [n for n in self.labels if n != "needs-human"]
                return ""
            if a[:2] == ["pr", "edit"] and "--add-label" in a:
                self.labels.append(a[-1])
                return ""
            if a[:2] == ["issue", "edit"]:
                name = a[-1]
                self.issue_labels = [n for n in self.issue_labels if n != name] + ([name] if "--add-label" in a else [])
                return ""
            if a[:2] == ["api", "repos/o/r/actions/runs?head_sha=" + HEAD + "&per_page=100"] or "/actions/runs?" in line:
                got = {"workflow_runs": [{"id": 55, "status": "completed", "head_sha": HEAD}]}
                return json.dumps([got] if "--slurp" in a else got)
            if "/actions/runs/55/jobs" in line:
                return json.dumps({"jobs": [{"id": 900, "name": "auto-merge / Auto-merge decision"}]})
            if a[:2] == ["api", "repos/o/r/issues/8/comments?per_page=100"]:
                return "[]"
            if a[:2] == ["label", "create"] or "rerun" in line:
                return ""
            raise AssertionError(f"unexpected gh call: {a}")
        monkeypatch.setattr(ap, "gh", gh)

    def node(self):
        checks = [{"__typename": "CheckRun", "name": "t", "status": "COMPLETED", "conclusion": "FAILURE" if self.red else "SUCCESS"}]
        return {"number": 8, "isDraft": False, "headRefOid": HEAD, "headRefName": "fix/7-x", "baseRefName": "main", "isCrossRepository": self.cross,
                "author": {"login": self.author}, "labels": {"nodes": [{"name": n} for n in self.labels]},
                "commits": {"nodes": [{"commit": {"oid": HEAD, "statusCheckRollup": {
                    "state": "SUCCESS", "contexts": {"pageInfo": {"hasNextPage": False}, "nodes": checks}}}}]}}

    def sweep(self, what="engine-stops"):
        self.calls.clear()
        return self.ap.main(["sweep", what])

    def board(self, n=8):
        st, intact = self.ap.board_state("o/r", n, "pr" if n == 8 else "issue")
        assert intact
        return st

    def text(self):
        return (Path(self.ap.os.environ["RECEIPTS_FIXTURE"]) / "comments/8/board.md").read_text(encoding="utf-8")

    def writes(self):
        """The calls that change GitHub, or that a decision paid."""
        return [c for c in self.calls if {"edit", "POST", "DELETE", "PATCH", "PUT", "comment"} & set(c)]


def said(body, at="2026-12-01T10:00:00Z", login="app/dilux-bot"):
    return {"body": body, "createdAt": at, "author": {"login": login}}


def g7_board(**more):
    return dict({"stop_kind": "g7", "stop_ref": A, "stop_head": HEAD}, **more)


def merged(w):
    """merge-method.py's merge, on the same boards and the same gh, once
    the decision turned auto-merge on."""
    mm = load("merge_method_1546", "merge-method.py")
    mp = w.monkeypatch
    mp.setattr(mm, "method", lambda repo, base: ("squash", "ok"))
    mp.setattr(mm, "gh", lambda *a: (0, "", ""))
    assert callable(getattr(mm, "stop_clear", None)), "the merge takes no stop off"
    mp.setattr(mm, "stop_clear", lambda repo, pr: w.ap.stop_clear(repo, pr, "g7"))
    for k, v in (("PR", "8"), ("HEAD", HEAD), ("BODY", "b"), ("BASE_REF", "main")):
        mp.setenv(k, v)
    return mm.merge()


# C1 -------------------------------------------------------------------------

def test_c1_a_g7_stop_is_decided_again_and_the_merge_takes_the_label_off(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, g7_board())
    assert w.sweep() == 0
    st = w.board()
    assert (st.get("stop_redecide_ref"), st.get("stop_swept_ref"), st.get("stop_swept_head")) == (B, B, HEAD), st
    assert "needs-human" in w.labels, "the label stays until the gate has answered"
    assert w.sweep("decision-rerun") == 0
    assert ["api", "-X", "POST", "repos/o/r/actions/runs/55/rerun"] in w.calls, w.calls
    assert merged(w) == 0
    assert "needs-human" not in w.labels
    st = w.board()
    assert not [k for k in st if k in ("stop_kind", "stop_ref", "stop_redecide_ref")], st
    # Once per head and release.
    assert w.sweep("decision-rerun") == 0
    assert not w.writes(), w.writes()


def test_c1_the_merge_leaves_a_label_the_sweep_did_not_ask_about(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {"stop_kind": "agent", "stop_ref": A})
    assert w.ap.stop_clear("o/r", 8, "g7") is False
    assert "needs-human" in w.labels
    w.ap.set_board("o/r", 8, "pr", stop_kind="g7")
    assert w.ap.stop_clear("o/r", 8, "g7") is False, "no stop_redecide_ref: the sweep asked nothing"
    assert "needs-human" in w.labels


def test_c1_a_label_a_person_added_stays(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, g7_board(), by="ana")
    assert w.sweep() == 0
    assert not w.board().get("stop_redecide_ref") and "needs-human" in w.labels
    w.ap.set_board("o/r", 8, "pr", stop_kind="g7", stop_redecide_ref=B)
    assert w.ap.stop_clear("o/r", 8, "g7") is False
    assert "needs-human" in w.labels


def test_c1_the_review_gate_is_asked_again_and_clears_its_own_stop(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {"stop_kind": "g6", "stop_ref": A})
    asked = []
    monkeypatch.setattr(w.ap, "rereview_apply", lambda repo, pr, head, body, board, force=False: asked.append((pr, head, force)) or True)
    ran = []
    monkeypatch.setattr(w.ap, "rereview_run", lambda repo, node, board, latest: ran.append(node["number"]))
    assert w.sweep() == 0
    assert asked == [(8, HEAD, True)] and w.board().get("stop_redecide_ref") == B
    # In a product no run follows the ask: the next pass runs it, red review
    # and all, and asks for nothing more.
    assert w.sweep() == 0
    assert len(asked) == 1 and ran == [8]
    assert w.ap.stop_clear("o/r", 8, "g6") is True and "needs-human" not in w.labels
    review = (WORKFLOWS / "claude-review.yml").read_text(encoding="utf-8")
    assert re.search(r'\[ "\$blocking" != true \]; then\n(?:\s*#.*\n)*\s*PR="\$PR" python3 \.dx-central/scripts/autopilot\.py stop-clear g6', review)


def test_c1_an_ask_that_fails_is_tried_again_by_the_next_sweep(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {"stop_kind": "g6", "stop_ref": A})

    def broken(*a, **k):
        raise RuntimeError("HTTP 502")
    monkeypatch.setattr(w.ap, "rereview_apply", broken)
    assert w.sweep() == 1
    assert not w.board().get("stop_swept_ref")


def test_c1_the_sweep_runs_it_before_the_decision_with_the_same_token():
    sweep = (WORKFLOWS / "autopilot-sweep.yml").read_text(encoding="utf-8")
    at = sweep.find("autopilot.py sweep engine-stops")
    assert 0 < at < sweep.find("- name: Run the merge decision again"), "the pass is not wired before the decision's re-run"


# C2 -------------------------------------------------------------------------

def test_c2_a_stop_that_still_holds_is_decided_once_and_its_board_names_the_release(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {"stop_kind": "cap", "stop_ref": A, "runs": runs(5)}, red=["unit"])
    assert w.sweep() == 0
    assert "needs-human" in w.labels and "autopilot:continue" not in w.issue_labels
    assert w.board().get("stop_ref") == B
    assert f"confirmed under release `{B[:7]}`" in w.text(), w.text()
    before = w.text()
    assert w.sweep() == 0
    assert [c for c in w.calls if c[:2] != ["api", "graphql"]] == [], "the second sweep reads the board alone"
    assert w.text() == before
    monkeypatch.setenv("LATEST_REF", C)
    assert w.sweep() == 0
    assert f"`{C[:7]}`" in w.text(), "the next release decides it again"


def test_c2_the_board_of_a_decision_asked_again_names_the_release(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, g7_board())
    assert w.sweep() == 0
    assert f"decided again under release `{B[:7]}`" in w.text()
    # Its decision still refuses, whatever it writes: the label stays, once.
    assert w.sweep("decision-rerun") == 0
    assert w.sweep() == 0 and not w.writes()
    assert "needs-human" in w.labels and f"`{B[:7]}`" in w.text()


def test_c2_a_person_s_merge_asked_again_names_the_release():
    r = load("receipts_1546", "receipts.py")
    held = {"decision": "person", "decision_ref": B, "decision_rerun_ref": B}
    assert f"confirmed under release `{B[:7]}`" in r.pr_board_text(held)
    assert "release" not in r.pr_board_text({"decision": "person", "decision_ref": B})
    assert "release" not in r.pr_board_text(dict(held, decision="merge"))


def test_c2_the_row_goes_once_a_round_starts(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {"stop_kind": "cap", "stop_ref": B, "stop_confirmed_ref": B, "stop_swept_ref": B, "stop_swept_head": HEAD})
    for mode in ("fix", "continue"):
        w.ap.set_board("o/r", 8, "pr", stop_kind="cap", stop_confirmed_ref=B)
        for k, v in (("PR", "8"), ("NUMBER", "7"), ("MODE", mode), ("ROUND", "1"), ("RUNS", "1")):
            monkeypatch.setenv(k, v)
        assert w.ap.main(["count"]) == 0
        st = w.board()
        assert not st.get("stop_kind") and "confirmed under" not in w.text(), mode
        assert st.get("stop_swept_ref") == B, "the once-per-release guard stays"


# C3 -------------------------------------------------------------------------

ASKS = {"role": "the maintainer", "who": ["boss"], "step": f"an acceptance@{HEAD}", "what": "accept it (the `accepted` label) or say why not",
        "url": "https://github.com/o/r/pull/8"}


def test_c3_a_board_that_asks_for_an_acceptance_given_by_policy_is_corrected(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {"waits": ASKS}, labels=("autopilot",), issue_labels=("lane:x",),
              issue_board={"waits": dict(ASKS, step="an acceptance@2026-12-01T00:00:00Z")})
    assert "`accepted`" in w.text()
    assert w.sweep() == 0
    assert not w.board().get("waits") and "`accepted`" not in w.text()
    assert not w.board(7).get("waits")
    assert w.asked == [8, 7], "whom it waits on now is worked out again"
    assert "autopilot:continue" not in w.issue_labels


@pytest.mark.parametrize("step", ["no-round@1234", f"an acceptance@{HEAD}"])
def test_c3_an_issue_nobody_accepted_keeps_the_ask(tmp_path, monkeypatch, step):
    waits = dict(ASKS, step=step)
    w = World(tmp_path, monkeypatch, {"waits": waits}, labels=("autopilot",), accepted=False)
    assert w.sweep() == 0
    assert w.board().get("waits") == waits and not w.asked


def test_c3_a_continue_refused_for_the_acceptance_is_asked_again(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {"waits": ASKS}, labels=("autopilot",), issue_board={"held": "2026-12-01T00:00:00Z"})
    assert w.sweep() == 0
    assert "autopilot:continue" in w.issue_labels and not w.board(7).get("held")


def test_c3_whom_it_waits_on_reads_the_run_that_opened_a_lane_s_issue(monkeypatch):
    """Else the next event of the pull request asks for `accepted` again,
    and each sweep corrects it again (bugfix-reproduced needs its run)."""
    w = load("waiting_1546", "waiting.py")
    import autonomy
    run = {"id": 5, "path": "x"}
    monkeypatch.setattr(autonomy, "read_issue", lambda repo, n: {"number": n})
    monkeypatch.setattr(autonomy, "policy_in_force", lambda: {})
    monkeypatch.setattr(autonomy, "read_run", lambda issue, repo: run)
    monkeypatch.setattr(autonomy, "lane_accepts", lambda pol, issue, got, repo, var, *a: (got is run, "its run"))
    item = {"__typename": "Issue", "number": 7, "repository": {"nameWithOwner": "o/r"}, "labels": {"nodes": [{"name": "lane:x"}]}}
    assert w.lane_accepted(item)["laneAccepted"] is True


# C4 -------------------------------------------------------------------------

def test_c4_below_the_new_cap_it_goes_on(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {"stop_kind": "cap", "stop_ref": A, "runs": runs(5)}, cap=8, red=["unit"],
              issue_labels=("accepted", "autopilot:continue"))
    assert w.sweep() == 0
    assert "needs-human" not in w.labels and "autopilot:continue" in w.issue_labels
    flat = [" ".join(c) for c in w.calls]
    off, gone, on = (next(i for i, c in enumerate(flat) if x in c) for x in
                     ("labels/needs-human", "--remove-label autopilot:continue", "--add-label autopilot:continue"))
    assert off < gone < on, "the label off first, and a fresh `labeled` event (#1530)"
    assert w.board(7).get("swept") is True, "the engine's own run (#1519)"
    assert w.board().get("stop_swept_ref") == B and not w.board().get("stop_kind")


@pytest.mark.parametrize("n,cap,red,goes", [(5, 5, ["unit"], False), (6, 5, ["unit"], False), (4, 5, ["unit"], True), (5, 5, [], True)])
def test_c4_the_count_is_the_one_the_run_itself_makes(tmp_path, monkeypatch, n, cap, red, goes):
    # The last: every criterion met and no check red, the cap does not stop it (#1519).
    w = World(tmp_path, monkeypatch, {"stop_kind": "cap", "stop_ref": A, "runs": runs(n)}, cap=cap, red=red)
    assert w.sweep() == 0
    assert ("needs-human" not in w.labels, "autopilot:continue" in w.issue_labels) == (goes, goes)


def test_c4_a_free_run_and_an_extension_count_as_the_cap_reads_them(tmp_path, monkeypatch):
    free = runs(4) + [{"n": 5, "free": True}]
    w = World(tmp_path, monkeypatch, {"stop_kind": "cap", "stop_ref": A, "runs": free}, red=["unit"])
    assert w.sweep() == 0 and "needs-human" not in w.labels


@pytest.mark.parametrize("why", ["unaccepted", "busy", "claimed"])
def test_c4_it_never_goes_on_unaccepted_claimed_or_under_a_run(tmp_path, monkeypatch, why):
    w = World(tmp_path, monkeypatch, {"stop_kind": "cap", "stop_ref": A, "runs": runs(5)}, cap=8, accepted=why != "unaccepted",
              busy=["1"] if why == "busy" else (), issue_labels=("accepted", "claimed") if why == "claimed" else ("accepted",))
    assert w.sweep() == 0
    assert not w.writes() and not w.board().get("stop_swept_ref"), "left as it is for the next sweep"


@pytest.mark.parametrize("refuse", ["--add-label autopilot:continue", "labels/needs-human"])
def test_c4_a_continue_that_cannot_be_asked_leaves_the_stop_as_it_was(tmp_path, monkeypatch, refuse):
    board = {"stop_kind": "cap", "stop_ref": A, "runs": runs(5)}
    w = World(tmp_path, monkeypatch, board, cap=8, refuse=refuse)
    assert w.sweep() == 1
    assert "needs-human" in w.labels
    assert w.board() == board, "the next sweep tries again"
    assert not w.board(7).get("swept")


def test_c4_one_in_conflict_reaches_the_round_that_merges_main(tmp_path, monkeypatch):
    # No decision can run on it, so its stop on G7 goes to the round too, within the cap.
    w = World(tmp_path, monkeypatch, g7_board(runs=runs(2)), merge="DIRTY")
    assert w.sweep() == 0
    assert "needs-human" not in w.labels and "autopilot:continue" in w.issue_labels
    pr = {"number": 8, "author_is_bot": True, "draft": False, "labels": w.labels, "merge": "dirty", "head": HEAD, "body": BODY}
    step = w.ap.next_step({"issue": {"state": "OPEN", "labels": ["accepted"]}, "lane": "x", "runs": 0, "pr": pr})
    assert (step["action"], step["as"]) == ("merge-main", "fix")


def test_c4_a_merge_state_not_known_yet_waits_for_the_next_sweep(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, g7_board(), merge="UNKNOWN")
    assert w.sweep() == 0
    assert not w.board().get("stop_swept_ref")


# C5 -------------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["test", "agent", "rounds", "other"])
def test_c5_a_stop_that_is_not_the_engine_s_runs_nothing(tmp_path, monkeypatch, kind):
    w = World(tmp_path, monkeypatch, {"stop_kind": kind, "stop_ref": A, "runs": runs(1)})
    before = w.text()
    assert w.sweep() == 0
    # #1860: an `agent` or `other` stop is read for a round of its own in
    # conflict with main; this one is not in conflict, so nothing more.
    assert [c for c in w.calls if c[:2] not in (["api", "graphql"], ["pr", "view"])] == []
    assert w.text() == before
    assert w.sweep("decision-rerun") == 0 and not w.writes()


@pytest.mark.parametrize("key,value", [("rate_limited", 1), ("model_limited", {"reset": 1}), ("required_unstarted_head", HEAD),
                                       ("main_red_stop", True), ("merge_held_head", HEAD)])
def test_c5_the_causes_with_their_own_pass_keep_it(tmp_path, monkeypatch, key, value):
    w = World(tmp_path, monkeypatch, g7_board(**{key: value}))
    assert w.sweep() == 0 and not w.board().get("stop_swept_ref")


def test_c5_the_agent_s_failed_check_is_recorded_as_its_test(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {"refusal_fix_head": HEAD, "refusal_fix_kind": "untested"})
    # The commit is read with git, and "Test first" runs this in a copy with none.
    mm = w.ap._merge_method()
    monkeypatch.setattr(mm, "engine_ref", lambda: A)
    monkeypatch.setattr(w.ap, "_merge_method", lambda: mm)
    w.ap.record_stop("o/r", 8, "test")
    assert w.board().get("stop_kind") == "test"
    # A stop in the round G7's refusal asked for is G7's (diluxone-users-wordpress#328).
    w.ap.record_stop("o/r", 8, "agent")
    assert w.board().get("stop_kind") == "g7"
    w.ap.set_board("o/r", 8, "pr", refusal_fix_head="e" * 40)
    w.ap.record_stop("o/r", 8, "agent")
    st = w.board()
    assert (st.get("stop_kind"), st.get("stop_head")) == ("agent", HEAD)
    assert st.get("stop_ref") == A, "the engine's commit"


def test_c5_a_fork_a_person_s_or_an_edited_board_decides_nothing(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, g7_board())
    w.cross = True
    assert w.sweep() == 0 and not w.board().get("stop_swept_ref")
    w.cross, w.author = False, "ana"
    assert w.sweep() == 0 and not w.board().get("stop_swept_ref")
    w.author = "dilux-bot"
    path = Path(w.ap.os.environ["RECEIPTS_FIXTURE"]) / "comments/8/board.md"
    path.write_text(path.read_text(encoding="utf-8").replace('"g7"', '"g6"'), encoding="utf-8")
    assert w.sweep() == 0 and not w.writes()


def test_c5_no_release_read_decides_nothing(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, g7_board(), latest="")
    assert w.sweep() == 0 and not w.calls


# C6 -------------------------------------------------------------------------

def test_c6_a_legacy_cap_stop_is_decided_once_and_its_release_recorded(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {"runs": runs(5)}, red=["unit"])
    cap = said(w.ap.cap_comment("the autopilot already ran 5 times on it (the cap is 5)"))
    w = World(tmp_path / "2" if (tmp_path / "2").mkdir() is None else None, monkeypatch, {"runs": runs(5)}, red=["unit"], comments=[cap])
    assert w.sweep() == 0
    st = w.board()
    assert (st.get("stop_kind"), st.get("stop_ref")) == ("cap", B)
    assert w.sweep() == 0 and not w.writes()


def test_c6_a_legacy_stop_of_another_kind_is_recorded_and_runs_nothing(tmp_path, monkeypatch):
    ap = load("autopilot_text_1546", "autopilot.py")
    w = World(tmp_path, monkeypatch, None, comments=[said(ap.stop_comment("The base's own test fails without this change too."))])
    assert w.sweep() == 0
    st = w.board()
    assert (st.get("stop_kind"), st.get("stop_ref")) == ("agent", B) and not w.writes()
    monkeypatch.setenv("LATEST_REF", C)
    assert w.sweep() == 0 and w.board().get("stop_ref") == B, "never again, on any release"


def test_c6_the_kind_of_a_legacy_stop_from_the_bot_s_last_end():
    ap = load("autopilot_kinds_1546", "autopilot.py")
    kind = getattr(ap, "stop_kind_of", None)
    assert callable(kind), "autopilot.py names no kind of a legacy stop"
    agent = said(ap.stop_comment("G7 cannot be met from this branch: no entry carries `check:`."))
    cap = said(ap.cap_comment("the autopilot already ran 9 times on it (the cap is 9)"), "2026-12-02T10:00:00Z")
    refused = {"refusal_fix_head": HEAD, "refusal_fix_kind": "untested"}
    assert kind([agent], {}, HEAD) == "agent"
    assert kind([agent], refused, HEAD) == "g7"
    assert kind([agent], refused, "e" * 40) == "agent", "refused at an older head"
    assert kind([agent], dict(refused, refusal_fix_kind="criteria"), HEAD) == "agent"
    assert kind([agent, cap], refused, HEAD) == "cap"
    assert kind([cap, said("the cap is mine", "2026-12-03T10:00:00Z", "mallory")], {}, HEAD) == "cap"
    assert kind([agent, said(cap["body"], "2026-12-03T10:00:00Z", "mallory")], {}, HEAD) == "agent", "only the bot's comments are read"
    for spent in (ap.rounds_spent(3), ap.rounds_spent(3, True)):
        assert kind([said(spent)], {}, HEAD) == "rounds", "the rounds cap is not the runs cap"
    circles = ap.stop_body("The review and the fix are going round in circles: review 6 found again what review 5 found.", "", "x")
    assert kind([said(circles)], {}, HEAD) == "g6"
    assert kind([], refused, HEAD) == "g7", "its questions went to the issue (evidence-stop)"
    assert kind([], {}, HEAD) == "other"


# Every stop records its kind --------------------------------------------------

def test_every_stop_of_a_pull_request_records_its_kind():
    """Where the engine adds `needs-human` to a pull request, its kind is
    recorded right before: an older one never stands for a new stop, and a
    sweep between the two never takes it for one nobody recorded."""
    code = (ROOT / "scripts/autopilot.py").read_text(encoding="utf-8").split("\n")
    sites = [i for i, l in enumerate(code) if re.search(r'^\s*gh\(.*"--add-label", "needs-human"\)', l)]
    assert len(sites) >= 10, sites
    for i in sites:
        near = "\n".join(code[i - 4:i + 1])
        assert "record_stop(" in near or 'gh("issue"' in code[i] or "its label put back" in near, f"line {i + 1}: {code[i].strip()}"
    for name, kinds in (("autopilot.yml", ["cap", "rounds", "other"]), ("claude-review.yml", ["other", "g6"])):
        text = (WORKFLOWS / name).read_text(encoding="utf-8")
        assert re.findall(r"autopilot\.py stop-record (\w+)", text) == kinds, name
        label = r'gh pr edit "\$PR".*--add-label needs-human'
        assert len(re.findall(label, text)) == len(kinds), name
        assert len(re.findall(r"stop-record \w+ \|\| true\n.*" + label, text)) == len(kinds), f"{name}: recorded before the label"


def test_stop_record_writes_the_board_and_never_fails(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {"stop_redecide_ref": A, "stop_confirmed_ref": A})
    monkeypatch.setenv("PR", "8")
    assert w.ap.main(["stop-record", "cap"]) == 0
    st = w.board()
    assert st.get("stop_kind") == "cap" and not st.get("stop_redecide_ref") and not st.get("stop_confirmed_ref")
    assert w.ap.main(["stop-record", "nonsense"]) == 64
    w.refuse = "pr view"
    assert w.ap.main(["stop-record", "rounds"]) == 0, "the stop stands"
