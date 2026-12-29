"""#1859: an agent's stop on an autopilot pull request whose board holds a
workflow change the engine refused to push (`workflows_refused`) is taken up
again by the hourly sweep once the latest release carries another version of
the rule that refused it, once per digest and head. `sweep engine-stops`
runs here with gh stood in and the boards on disk (RECEIPTS_FIXTURE), as in
#1546's test; the contents API serves the rule's files at each commit: the
files of this checkout at the latest release (B), an older no-widening.py at
the stop's commit (A)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_engine_stops_1546 import BOT, HEAD, A, B, C, World, runs  # noqa: E402,F401

ROOT = Path(__file__).resolve().parents[2]
NO_WIDENING = (ROOT / "scripts/no-widening.py").read_text(encoding="utf-8")
AUTOPILOT = (ROOT / "scripts/autopilot.py").read_text(encoding="utf-8")
OLD_NO_WIDENING = NO_WIDENING + "\n# the rule as it was\n"
REFUSED = {"sha256": "e" * 64, "at": "2026-12-26T10:00:00Z", "exit": 1, "lines": [".github/workflows/x.yml: permissions: contents: write"]}


def api(mod, name):
    """MOD's function NAME, asserted to be there: before #1859 it is not."""
    got = getattr(mod, name, None)
    assert callable(got), f"autopilot.py has no {name} (#1859)"
    return got


def files_at(ref):
    """The rule's files of DiluxOne/.github at REF: B is this checkout, A
    and C an older no-widening.py."""
    return {"scripts/no-widening.py": NO_WIDENING if ref == B else OLD_NO_WIDENING, "scripts/autopilot.py": AUTOPILOT}


class Rule(World):
    """#1546's world, with the raw contents API of DiluxOne/.github."""

    def __init__(self, tmp_path, monkeypatch, board=None, unreadable=(), files=files_at, **kw):
        super().__init__(tmp_path, monkeypatch, board, **kw)
        inner, self.reads = self.ap.gh, []

        def gh(*args, input_text=None):
            a = [str(x) for x in args]
            line = " ".join(a)
            if "/contents/scripts/" in line:
                self.calls.append(a)
                path, _, ref = line.split("/contents/", 1)[1].partition("?ref=")
                self.reads.append((path, ref))
                if ref in unreadable:
                    raise RuntimeError("HTTP 502")
                return files(ref)[path]
            return inner(*args, input_text=input_text)
        monkeypatch.setattr(self.ap, "gh", gh)

    def digest(self, ref):
        got = files_at(ref)
        return api(self.ap, "refusal_rule_digest")(got["scripts/no-widening.py"], got["scripts/autopilot.py"])


def stopped(**more):
    """An agent's stop at commit A with a refused workflow change on its
    board, its rule's digest recorded as the stop records it."""
    board = {"stop_kind": "agent", "stop_ref": A, "stop_head": HEAD, "runs": runs(1), "workflows_refused": REFUSED}
    board.update(more)
    return board


def resumed(w):
    return "needs-human" not in w.labels and "autopilot:continue" in w.issue_labels


# C1 -------------------------------------------------------------------------

def test_c1_another_rule_at_the_latest_release_asks_one_round(tmp_path, monkeypatch):
    w = Rule(tmp_path, monkeypatch, None)
    w.ap.set_board("o/r", 8, "pr", **stopped(stop_rule=w.digest(A)))
    assert w.digest(A) and w.digest(B) and w.digest(A) != w.digest(B)
    assert w.sweep() == 0
    assert resumed(w), (w.labels, w.issue_labels)
    asks = [c for c in w.calls if c[:2] == ["issue", "edit"] and "--add-label" in c]
    assert asks == [["issue", "edit", "7", "--repo", "o/r", "--add-label", "autopilot:continue"]], asks
    st = w.board()
    assert st.get("stop_rule_swept") == f"{w.digest(B)}@{HEAD}", st
    assert not st.get("stop_kind") and not st.get("stop_rule"), st
    assert st.get("workflows_refused") == REFUSED, "the round's agent still reads the refusal"


def test_c1_a_stop_from_before_reads_its_rule_at_its_commit(tmp_path, monkeypatch):
    w = Rule(tmp_path, monkeypatch, stopped())
    assert w.sweep() == 0
    assert ("scripts/no-widening.py", A) in w.reads and ("scripts/no-widening.py", B) in w.reads, w.reads
    assert resumed(w)


def test_c1_a_stop_from_before_with_no_commit_waits_for_a_person(tmp_path, monkeypatch):
    board = stopped()
    del board["stop_ref"]
    w = Rule(tmp_path, monkeypatch, board)
    assert w.sweep() == 0
    assert "needs-human" in w.labels and not w.writes(), w.writes()


@pytest.mark.parametrize("where", [A, B])
def test_c1_a_rule_that_cannot_be_read_counts_as_unchanged(tmp_path, monkeypatch, where):
    w = Rule(tmp_path, monkeypatch, stopped(), unreadable=(where,))
    assert w.sweep() == 0
    assert "needs-human" in w.labels and not w.writes(), w.writes()
    assert not w.board().get("stop_rule_swept")


def test_c1_a_label_a_person_added_stays(tmp_path, monkeypatch):
    w = Rule(tmp_path, monkeypatch, stopped(), by="ana")
    assert w.sweep() == 0
    assert "needs-human" in w.labels and "autopilot:continue" not in w.issue_labels


def test_c1_the_digest_is_the_rule_and_nothing_else():
    w = sys.modules.get("autopilot_1859") or _load()
    d = api(w, "refusal_rule_digest")
    src = "import os\n\n\ndef workflows_a(x):\n    return x\n\n\ndef other():\n    return 1\n"
    base = d("rule", src)
    assert len(base) == 64
    assert d("rule 2", src) != base, "no-widening.py is the rule"
    assert d("rule", src.replace("return x", "return x + 1")) != base, "a workflows_ function is the rule"
    assert d("rule", src.replace("return 1", "return 2")) == base, "another function is not"
    assert d("rule", src.replace("import os", "import sys")) == base, "neither is the module's other code"
    assert d("", src) == d("rule", "") == d("rule", "def (:\n") == ""
    # The functions that measure the rule are not part of it.
    assert not [n for n in ("refusal_rule_digest", "refusal_rule_at", "refusal_stop_step") if n.startswith("workflows_")]


def _load():
    import importlib.util
    spec = importlib.util.spec_from_file_location("autopilot_1859", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    sys.modules["autopilot_1859"] = mod
    return mod


def test_c1_the_stop_records_the_refusal_and_its_rule(tmp_path, monkeypatch):
    w = Rule(tmp_path, monkeypatch, {"runs": runs(1), "workflows_refused": REFUSED})
    w.ap.record_stop("o/r", 8, "agent", HEAD)
    st = w.board()
    assert (st.get("stop_kind"), st.get("stop_refusal"), st.get("stop_ref")) == ("agent", "workflows", w.ap.engine_commit() or None), st
    assert st.get("stop_rule") == w.digest(B), "the engine's own files at the commit it runs"
    # Any other stop writes none, so an old digest never outlives its stop.
    w.ap.record_stop("o/r", 8, "test", HEAD)
    st = w.board()
    assert not st.get("stop_rule") and not st.get("stop_refusal"), st


def test_c1_an_agent_stop_with_no_refusal_records_no_rule(tmp_path, monkeypatch):
    w = Rule(tmp_path, monkeypatch, {"runs": runs(1)})
    w.ap.record_stop("o/r", 8, "agent", HEAD)
    st = w.board()
    assert st.get("stop_kind") == "agent" and not st.get("stop_rule") and not st.get("stop_refusal"), st


# C2 -------------------------------------------------------------------------

def same_rule(ref):
    """A release that changed nothing of the rule: the same files at every
    commit."""
    return {"scripts/no-widening.py": NO_WIDENING, "scripts/autopilot.py": AUTOPILOT}


@pytest.mark.parametrize("recorded", [True, False])
def test_c2_a_release_that_keeps_the_rule_asks_nothing(tmp_path, monkeypatch, recorded):
    w = Rule(tmp_path, monkeypatch, None, files=same_rule)
    digest = api(w.ap, "refusal_rule_digest")(NO_WIDENING, AUTOPILOT)
    w.ap.set_board("o/r", 8, "pr", **stopped(**({"stop_rule": digest} if recorded else {})))
    assert w.sweep() == 0
    assert ("scripts/no-widening.py", B) in w.reads, "the latest release's rule was read"
    assert "needs-human" in w.labels and "autopilot:continue" not in w.issue_labels
    assert not w.writes(), w.writes()
    assert w.board().get("stop_kind") == "agent" and not w.board().get("stop_rule_swept")


def test_c2_another_function_of_the_engine_is_not_the_rule(tmp_path, monkeypatch):
    changed = AUTOPILOT.replace("def asks_accepted(waits):", "def asks_accepted(waits):\n    waits = waits", 1)
    assert changed != AUTOPILOT
    w = Rule(tmp_path, monkeypatch, stopped(),
             files=lambda ref: {"scripts/no-widening.py": NO_WIDENING, "scripts/autopilot.py": AUTOPILOT if ref == B else changed})
    assert w.sweep() == 0
    assert ("scripts/autopilot.py", A) in w.reads and ("scripts/autopilot.py", B) in w.reads, w.reads
    assert "needs-human" in w.labels and not w.writes(), w.writes()


# C3 -------------------------------------------------------------------------

def test_c3_the_round_stopped_again_on_the_same_rule_asks_no_other(tmp_path, monkeypatch):
    w = Rule(tmp_path, monkeypatch, stopped())
    assert w.sweep() == 0 and resumed(w)
    # The round ran under the latest release and stopped again on the same
    # refusal: its stop records the rule of the engine it ran.
    w.issue_labels.remove("autopilot:continue")
    w.labels.append("needs-human")
    w.ap.record_stop("o/r", 8, "agent", HEAD)
    st = w.board()
    assert (st.get("stop_kind"), st.get("stop_rule")) == ("agent", w.digest(B)), st
    assert w.sweep() == 0
    assert "needs-human" in w.labels and "autopilot:continue" not in w.issue_labels
    assert not w.writes(), w.writes()


def test_c3_once_per_digest_and_head(tmp_path, monkeypatch):
    w = Rule(tmp_path, monkeypatch, None)
    w.ap.set_board("o/r", 8, "pr", **stopped(stop_rule=w.digest(A), stop_rule_swept=f"{w.digest(B)}@{HEAD}"))
    assert w.sweep() == 0
    assert "needs-human" in w.labels and not w.writes(), w.writes()
    # Another head is another round.
    w.ap.set_board("o/r", 8, "pr", stop_rule_swept=f"{w.digest(B)}@{C}")
    assert w.sweep() == 0
    assert resumed(w)


# C4 -------------------------------------------------------------------------

def test_c4_an_agent_stop_with_no_refusal_still_waits_for_a_person(tmp_path, monkeypatch, capsys):
    board = stopped()
    del board["workflows_refused"]
    w = Rule(tmp_path, monkeypatch, board)
    assert not api(w.ap, "refusal_stopped")({"labels": w.labels, "head": HEAD}, w.board(), True)
    assert w.sweep() == 0
    assert "needs-human" in w.labels and "autopilot:continue" not in w.issue_labels
    assert not w.writes() and not w.reads, (w.writes(), w.reads)
    assert "its stop (agent) is no rule of the engine's" in capsys.readouterr().out


def test_c4_only_the_agents_own_stop_and_one_with_no_pass_of_its_own(tmp_path, monkeypatch):
    w = Rule(tmp_path, monkeypatch, None)
    pr = {"labels": ["autopilot", "needs-human"], "head": HEAD}
    is_it = api(w.ap, "refusal_stopped")
    assert is_it(pr, stopped(), True)
    assert not is_it(pr, stopped(), False), "a board edited by hand"
    assert not is_it(dict(pr, labels=["autopilot"]), stopped(), True), "not stopped"
    assert not is_it(pr, stopped(stop_kind="test"), True), "the change's own failing check"
    assert not is_it(pr, stopped(rate_limited=True), True), "a pass of its own"


# C5 -------------------------------------------------------------------------

@pytest.mark.parametrize("spent", [{"rounds": 3}, {"runs": runs(5)}])
def test_c5_spent_rounds_ask_no_round_under_another_rule(tmp_path, monkeypatch, spent):
    w = Rule(tmp_path, monkeypatch, stopped(**spent), red=["unit"])
    assert w.sweep() == 0
    assert ("scripts/no-widening.py", B) in w.reads, "the rule is another one"
    assert "needs-human" in w.labels and "autopilot:continue" not in w.issue_labels
    assert not w.writes(), w.writes()
    st = w.board()
    assert st.get("stop_kind") == "agent" and not st.get("stop_rule_swept"), "it still waits for a person"


def test_c5_the_step_says_why_it_waits(tmp_path, monkeypatch):
    w = Rule(tmp_path, monkeypatch, None)
    pr = {"labels": ["autopilot", "needs-human"], "head": HEAD, "body": "<!-- dx-checklist -->\n- [ ] **C1** x\n<!-- /dx-checklist -->\n", "by_bot": True}
    issue = {"accepted": True, "labels": ["accepted"], "busy": False}
    what, why, changes = api(w.ap, "refusal_stop_step")(pr, stopped(rounds=3), issue, "x", "y", 5, 3)
    assert (what, changes) == ("", {}) and "rounds are spent" in why
    what, why, changes = api(w.ap, "refusal_stop_step")(pr, stopped(runs=runs(5)), issue, "x", "y", 5, 3)
    assert (what, changes) == ("", {}) and "the cap is 5" in why
    assert api(w.ap, "refusal_stop_step")(pr, stopped(rounds=2), issue, "x", "y", 5, 3)[0] == "resume"


# C6 -------------------------------------------------------------------------

@pytest.mark.parametrize("why", ["unaccepted", "claimed", "busy"])
def test_c6_an_issue_no_longer_accepted_gets_no_round(tmp_path, monkeypatch, why):
    w = Rule(tmp_path, monkeypatch, stopped(), accepted=why != "unaccepted",
             issue_labels=("accepted", "claimed") if why == "claimed" else ("accepted",), busy=[1] if why == "busy" else ())
    assert w.sweep() == 0
    assert ("scripts/no-widening.py", B) in w.reads, "the rule is another one"
    assert "needs-human" in w.labels and "autopilot:continue" not in w.issue_labels
    assert not w.writes(), w.writes()
    assert not w.board().get("stop_rule_swept"), "left for the next sweep"


def test_c6_the_step_leaves_it_for_the_next_sweep(tmp_path, monkeypatch):
    w = Rule(tmp_path, monkeypatch, None)
    pr = {"labels": ["autopilot", "needs-human"], "head": HEAD, "body": "<!-- dx-checklist -->\n- [ ] **C1** x\n<!-- /dx-checklist -->\n", "by_bot": True}
    for issue in ({"accepted": False}, {"accepted": True, "labels": ["claimed"]}, {"accepted": True, "busy": True}, {}):
        what, why, changes = api(w.ap, "refusal_stop_step")(pr, stopped(), issue, "x", "y", 5, 3)
        assert (what, changes) == ("", {}) and "not accepted" in why, issue
