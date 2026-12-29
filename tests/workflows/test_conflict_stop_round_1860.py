"""#1860: an autopilot pull request that stopped (`needs-human`, the bot's)
and then fell in conflict with main gets one round from the hourly sweep
(`sweep engine-stops`), when its last stop is a run that ended without a
result (`silent`) or the agent's own (`agent`), once per release and at most
twice over its life, while runs are left, its issue is accepted and no
accepted issue of the repository waits for a place to start; the oldest
first, one per repository and sweep. The deciders are pure
(conflict_stop_left, conflict_stop_pick); the sweep runs with gh stood in
and the boards on disk (RECEIPTS_FIXTURE). The numbers are invented."""
import importlib.util
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_autopilot_silent_retry import End  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
HEAD = "a" * 40
OLD, LATEST = "b" * 40, "c" * 40
BOT = "dilux-bot[bot]"
BODY = "Closes #{issue}\n\n<!-- dx-checklist -->\n- [x] **C1** one\n- [ ] **C2** two\n<!-- /dx-checklist -->\n"


def load():
    spec = importlib.util.spec_from_file_location("autopilot_1860", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert callable(getattr(mod, "conflict_stop_left", None)), "autopilot.py gives a stop in conflict with main no round"
    assert callable(getattr(mod, "conflict_stop_pick", None)), "autopilot.py picks no stop in conflict with main"
    return mod


def runs(n):
    return [{"n": i, "free": False} for i in range(1, n + 1)]


def stopped(kind="silent", **more):
    return dict({"stop_kind": kind, "stop_ref": OLD, "stop_head": HEAD, "runs": runs(2)}, **more)


class World:
    """o/r with open autopilot pull requests in conflict with main, each
    stopped by the bot: PRS maps each number to (its board, its issue)."""

    def __init__(self, tmp_path, monkeypatch, prs, merge="DIRTY", by=BOT, accepted=True, issue_labels=("accepted",), cap=5,
                 waiting=(), busy=(), comments=(), refuse=""):
        fx = tmp_path / "fx"
        fx.mkdir()
        for k, v in (("RECEIPTS_FIXTURE", str(fx)), ("GITHUB_REPOSITORY", "o/r"), ("DX_BOT_APP", "dilux-bot"),
                     ("DX_BOT_LOGIN", BOT), ("LATEST_REF", LATEST)):
            monkeypatch.setenv(k, v)
        for k in ("PR", "NUMBER", "BODY", "REPO_AUTONOMY"):
            monkeypatch.delenv(k, raising=False)
        self.ap = ap = load()
        assert callable(getattr(ap, "conflict_stop_left", None)), "autopilot.py gives a stop in conflict with main no round"
        assert callable(getattr(ap, "conflict_stop_pick", None)), "autopilot.py picks no stop in conflict with main"
        self.prs = dict(prs)
        self.labels = {n: ["autopilot", "needs-human"] for n in self.prs}
        self.issue_labels = {issue: list(issue_labels) for _, issue in self.prs.values()}
        for n, (board, issue) in self.prs.items():
            if board:
                ap.set_board("o/r", n, "pr", **board)
        for w in waiting:
            ap.set_board("o/r", w, capacity_wait="Waits for capacity: the repository runs 2 of 2")
        self.waiting, self.calls, self.refuse, self.merge = list(waiting), [], refuse, merge
        monkeypatch.setattr(ap.autonomy, "policy_in_force", lambda *a, **k: {"autopilot-runs": cap})

        def read_accepted(repo, number, pol, var):
            return accepted, "said so", {"number": number, "labels": {"nodes": [{"name": x} for x in self.issue_labels.get(number, [])]}}
        monkeypatch.setattr(ap, "accepted_now", read_accepted)
        monkeypatch.setattr(ap, "runs_busy", lambda repo, number, run=None, cache="": [1] if number in busy else [])
        monkeypatch.setattr(ap, "refresh_board", lambda repo, number: None)
        monkeypatch.setattr(ap, "ask_waits", lambda repo, numbers: None)

        def gh(*args, input_text=None):
            a = [str(x) for x in args]
            self.calls.append(a)
            line = " ".join(a)
            if self.refuse and self.refuse in line:
                raise RuntimeError("HTTP 502")
            if a[:2] == ["api", "graphql"]:
                return json.dumps([{"data": {"repository": {"pullRequests": {"nodes": [self.node(n) for n in self.prs]}}}}])
            if a[:2] == ["pr", "view"]:
                n = int(a[2])
                return json.dumps({"number": n, "body": BODY.format(issue=self.prs[n][1]), "headRefOid": HEAD, "mergeStateStatus": merge,
                                   "comments": list(comments), "closingIssuesReferences": [{"number": self.prs[n][1]}]})
            if a[:1] == ["api"] and a[1].startswith("repos/o/r/issues/") and a[1].endswith("/events"):
                return json.dumps([[{"event": "labeled", "label": {"name": "needs-human"}, "actor": {"login": by}}]])
            dropped = re.fullmatch(r"repos/o/r/issues/(\d+)/labels/needs-human", a[3]) if a[:3] == ["api", "-X", "DELETE"] else None
            if dropped:
                n = int(dropped.group(1))
                self.labels[n] = [x for x in self.labels[n] if x != "needs-human"]
                return ""
            if a[:2] == ["pr", "edit"] and "--add-label" in a:
                self.labels[int(a[2])].append(a[-1])
                return ""
            if a[:2] == ["issue", "list"]:
                return json.dumps([{"number": w} for w in self.waiting] + [{"number": 900}])
            if a[:2] == ["issue", "edit"]:
                n, name = int(a[2]), a[-1]
                self.issue_labels[n] = [x for x in self.issue_labels.get(n, []) if x != name] + ([name] if "--add-label" in a else [])
                return ""
            if a[:2] == ["label", "create"]:
                return ""
            raise AssertionError(f"unexpected gh call: {a}")
        monkeypatch.setattr(ap, "gh", gh)

    def node(self, n):
        return {"number": n, "isDraft": True, "headRefOid": HEAD, "mergeStateStatus": self.merge, "headRefName": f"fix/{self.prs[n][1]}-x", "baseRefName": "main",
                "isCrossRepository": False, "author": {"login": "dilux-bot"}, "labels": {"nodes": [{"name": x} for x in self.labels[n]]},
                "commits": {"nodes": []}}

    def sweep(self):
        self.calls.clear()
        return self.ap.main(["sweep", "engine-stops"])

    def board(self, n):
        st, intact = self.ap.board_state("o/r", n, "pr")
        assert intact
        return st

    def continued(self):
        """The issues the sweep asked a continue on."""
        return sorted(i for i, names in self.issue_labels.items() if "autopilot:continue" in names)


# C1 -------------------------------------------------------------------------

def test_c1_a_silent_stop_in_conflict_gets_one_round(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {8: (stopped("silent"), 7)})
    assert w.sweep() == 0
    assert "needs-human" not in w.labels[8]
    assert w.continued() == [7]
    st = w.board(8)
    assert (st.get("conflict_rounds"), st.get("conflict_round_ref")) == (1, LATEST), st
    assert not st.get("stop_kind") and not st.get("stop_ref"), "the stop is over while the round runs"


def test_c1_an_older_board_that_says_other_is_read_from_its_silent_comment(tmp_path, monkeypatch):
    ap = load()
    silent = {"body": ap.SILENT + "\nThe run ended without a result.", "createdAt": "2026-12-01T10:00:00Z", "author": {"login": "app/dilux-bot"}}
    w = World(tmp_path, monkeypatch, {8: (stopped("other"), 7)}, comments=[silent])
    assert w.sweep() == 0
    assert "needs-human" not in w.labels[8] and w.continued() == [7]


def test_c1_the_silent_end_records_its_own_kind(tmp_path, monkeypatch):
    ap = load()
    assert "silent" in ap.STOP_KINDS
    silent = {"body": ap.SILENT + "\nThe run ended without a result.", "createdAt": "2026-12-01T10:00:00Z", "author": {"login": "app/dilux-bot"}}
    assert ap.stop_kind_of([silent], {}, HEAD) == "silent"
    # The end itself, run to a silent end (its retries spent, #1345): the
    # board names the stop's kind and head.
    e = End(tmp_path, monkeypatch, runs=3, board={"silent_streak": 2, "silent_retry": HEAD})
    assert e.verdict == "silent" and e.labelled("needs-human")
    assert (e.board.get("stop_kind"), e.board.get("stop_head")) == ("silent", HEAD), e.board


def test_c1_pure_a_silent_stop_of_an_older_release_is_left_nothing():
    ap = load()
    pr = {"labels": ["autopilot", "needs-human"], "own": True, "merge": "DIRTY", "by_bot": True, "body": BODY.format(issue=7)}
    issue = {"accepted": True, "labels": ["accepted"], "busy": False}
    assert ap.conflict_stop_left(pr, stopped("silent"), True, LATEST, issue, 5) == ""
    assert ap.conflict_stop_left(dict(pr, merge="CLEAN"), stopped("silent"), True, LATEST, issue, 5)
    assert ap.conflict_stop_left(pr, stopped("silent", stop_ref=LATEST), True, LATEST, issue, 5), "stopped under the latest release"
    assert ap.conflict_stop_left(pr, stopped("silent"), False, LATEST, issue, 5), "a board edited by hand"
    assert ap.conflict_stop_left(pr, stopped("silent", rate_limited=True), True, LATEST, issue, 5), "a pass of its own"
    assert ap.conflict_stop_left(pr, stopped("cap"), True, LATEST, issue, 5), "the runs cap is out of scope"


def test_c1_a_clean_pull_request_gets_no_round(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {8: (stopped("silent"), 7)}, merge="CLEAN")
    assert w.sweep() == 0
    assert "needs-human" in w.labels[8] and w.continued() == []


def test_c1_a_round_that_cannot_be_asked_is_put_back(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {8: (stopped("silent"), 7)}, refuse="--add-label autopilot:continue")
    assert w.sweep() == 1
    assert "needs-human" in w.labels[8] and w.continued() == []
    st = w.board(8)
    assert st.get("stop_kind") == "silent" and not st.get("conflict_rounds"), st


# C2 -------------------------------------------------------------------------

def test_c2_the_agent_s_stop_in_conflict_gets_one_round(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {8: (stopped("agent"), 7)})
    assert w.sweep() == 0
    assert "needs-human" not in w.labels[8] and w.continued() == [7]
    assert w.board(8).get("conflict_rounds") == 1


def test_c2_an_older_board_with_no_kind_is_read_from_the_agent_s_stop_comment(tmp_path, monkeypatch):
    ap = load()
    stop = {"body": ap.STOP + "\n**The autopilot stopped here.** It needs a decision.", "createdAt": "2026-12-01T10:00:00Z",
            "author": {"login": "app/dilux-bot"}}
    w = World(tmp_path, monkeypatch, {8: (stopped("other"), 7)}, comments=[stop])
    assert w.sweep() == 0
    assert "needs-human" not in w.labels[8] and w.continued() == [7]


def test_c2_a_stop_of_another_kind_gets_none(tmp_path, monkeypatch):
    for kind in ("test", "rounds", "other"):
        (tmp_path / kind).mkdir()
        w = World(tmp_path / kind, monkeypatch, {8: (stopped(kind), 7)})
        assert w.sweep() == 0
        assert "needs-human" in w.labels[8] and w.continued() == [], kind
    # The engine's own (#1546) have their pass, not this one.
    ap = load()
    pr = {"labels": ["autopilot", "needs-human"], "own": True, "merge": "DIRTY", "by_bot": True, "body": BODY.format(issue=7)}
    issue = {"accepted": True, "labels": ["accepted"], "busy": False}
    for kind in ap.ENGINE_STOPS:
        assert ap.conflict_stop_left(pr, stopped(kind), True, LATEST, issue, 5), kind


# C3 -------------------------------------------------------------------------

def test_c3_a_round_under_the_latest_release_is_not_given_again(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {8: (stopped("silent", conflict_rounds=1, conflict_round_ref=LATEST), 7)})
    assert w.sweep() == 0
    assert "needs-human" in w.labels[8] and w.continued() == []


def test_c3_two_rounds_in_all_are_the_most(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {8: (stopped("agent", conflict_rounds=2, conflict_round_ref=OLD), 7)})
    assert w.sweep() == 0
    assert "needs-human" in w.labels[8] and w.continued() == []


def test_c3_a_board_whose_count_is_no_number_gets_none():
    ap = load()
    pr = {"labels": ["autopilot", "needs-human"], "own": True, "merge": "DIRTY", "by_bot": True, "body": BODY.format(issue=7)}
    issue = {"accepted": True, "labels": ["accepted"], "busy": False}
    assert ap.conflict_stop_left(pr, stopped("silent", conflict_rounds="0"), True, LATEST, issue, 5)
    assert ap.conflict_stop_left(pr, stopped("silent", conflict_rounds=True), True, LATEST, issue, 5)


def test_c3_the_count_outlives_the_stop_and_its_rounds(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {8: (stopped("silent"), 7)})
    assert w.sweep() == 0 and w.continued() == [7]
    # The round ends in the same stop, under the release it ran on.
    w.issue_labels[7] = ["accepted"]
    w.labels[8].append("needs-human")
    w.ap.set_board("o/r", 8, "pr", **w.ap.stop_pairs("silent", LATEST, HEAD))
    assert w.sweep() == 0 and w.continued() == [], "once per release"
    # A newer release: its second round, and then no third.
    newer, newest = "e" * 40, "f" * 40
    for latest, want in ((newer, [7]), (newest, [])):
        monkeypatch.setenv("LATEST_REF", latest)
        assert w.sweep() == 0 and w.continued() == want, latest
        st = w.board(8)
        w.issue_labels[7] = ["accepted"]
        if "needs-human" not in w.labels[8]:
            w.labels[8].append("needs-human")
            w.ap.set_board("o/r", 8, "pr", **w.ap.stop_pairs("silent", latest, HEAD))
    assert st.get("conflict_rounds") == 2, st


# C4 -------------------------------------------------------------------------

def test_c4_spent_runs_get_no_round(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {8: (stopped("silent", runs=runs(5)), 7)}, cap=5)
    assert w.sweep() == 0
    assert "needs-human" in w.labels[8] and w.continued() == []


def test_c4_a_claimed_issue_gets_no_round(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {8: (stopped("silent"), 7)}, issue_labels=("accepted", "claimed"))
    assert w.sweep() == 0
    assert "needs-human" in w.labels[8] and w.continued() == []


def test_c4_an_issue_no_longer_accepted_gets_no_round(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {8: (stopped("agent"), 7)}, accepted=False)
    assert w.sweep() == 0
    assert "needs-human" in w.labels[8] and w.continued() == []


def test_c4_an_issue_under_a_run_gets_no_round(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {8: (stopped("agent"), 7)}, busy=(7,))
    assert w.sweep() == 0
    assert "needs-human" in w.labels[8] and w.continued() == []


def test_c4_a_claimed_pull_request_gets_no_round():
    ap = load()
    pr = {"labels": ["autopilot", "needs-human", "claimed"], "own": True, "merge": "DIRTY", "by_bot": True, "body": BODY.format(issue=7)}
    issue = {"accepted": True, "labels": ["accepted"], "busy": False}
    assert ap.conflict_stop_left(pr, stopped("silent"), True, LATEST, issue, 5)
    assert ap.conflict_stop_left(dict(pr, labels=["autopilot", "needs-human"], own=False), stopped("silent"), True, LATEST, issue, 5)


# C5 -------------------------------------------------------------------------

def test_c5_a_person_s_needs_human_stays(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {8: (stopped("agent"), 7)}, by="ana")
    assert w.sweep() == 0
    assert "needs-human" in w.labels[8] and w.continued() == []
    assert not [c for c in w.calls if c[:3] == ["api", "-X", "DELETE"]]
    assert not w.board(8).get("conflict_rounds")


# C6 -------------------------------------------------------------------------

def test_c6_only_the_oldest_of_three_gets_its_round(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {30: (stopped("silent"), 29), 12: (stopped("agent"), 11), 21: (stopped("silent"), 20)})
    assert w.sweep() == 0
    assert w.continued() == [11]
    assert "needs-human" not in w.labels[12]
    assert "needs-human" in w.labels[21] and "needs-human" in w.labels[30]
    assert not w.board(21).get("conflict_rounds") and not w.board(30).get("conflict_rounds")


def test_c6_pick_is_the_lowest_number():
    ap = load()
    assert ap.conflict_stop_pick([30, 12, 21], []) == 12
    assert ap.conflict_stop_pick([], []) is None


# C7 -------------------------------------------------------------------------

def test_c7_an_accepted_issue_waiting_for_a_place_holds_every_round(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {12: (stopped("silent"), 11), 21: (stopped("agent"), 20)}, waiting=(40,))
    assert w.sweep() == 0
    assert w.continued() == []
    assert "needs-human" in w.labels[12] and "needs-human" in w.labels[21]
    assert ["issue", "list"] == next(c for c in w.calls if c[:2] == ["issue", "list"])[:2]


def test_c7_waiting_issues_that_cannot_be_read_hold_the_round(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {12: (stopped("silent"), 11)}, refuse="issue list")
    assert w.sweep() == 1
    assert w.continued() == [] and "needs-human" in w.labels[12]


def test_c7_an_accepted_issue_with_no_wait_holds_nothing(tmp_path, monkeypatch):
    # #900 is accepted and open, its board with no `capacity_wait`.
    w = World(tmp_path, monkeypatch, {12: (stopped("silent"), 11)})
    assert w.sweep() == 0 and w.continued() == [11]


def test_c7_pick_is_none_while_one_waits():
    ap = load()
    assert ap.conflict_stop_pick([30, 12], [40]) is None


def test_c1_a_merge_state_github_has_not_worked_out_is_left_unread(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, {8: (stopped("silent"), 7)}, merge="UNKNOWN")
    assert w.sweep() == 0
    assert w.continued() == [] and "needs-human" in w.labels[8]
    assert not [c for c in w.calls if c[:2] == ["pr", "view"]]
    assert "mergeStateStatus" in w.ap.OPEN_PRS
