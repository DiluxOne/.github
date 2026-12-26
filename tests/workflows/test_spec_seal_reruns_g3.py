"""#1391 C8: a Spec that no longer matches its seal does not ask a person
for a merge: auto-merge.yml calls `autopilot.py respec`, which writes
`respec_head` on the pull request's board and adds `autopilot:continue`;
the run's next-step answers `spec` (as `respec`), and the engine checks the
Spec against G3 again, with the PRD as sealed, and seals it again. The
board waits on the autopilot, never on a person's merge."""
import importlib.util
import json
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load("autopilot_1391_c8", "autopilot.py")
H = "a" * 40
SPEC = """### Problem

The player skips.

### Scope

- The player.

### Out of scope

- Nothing.

### Acceptance criteria

- C1: Given a track, when it ends, then the next one plays.

### Criticality

Normal

### Spec: approach

A queue.

### Spec: files

- src/player.php

### Spec: tests

- C1 → tests/unit/PlayerTest.php
"""


def state(**pr):
    return {"issue": {"state": "OPEN", "labels": []}, "lane": "human-issue", "round": 1, "rounds": 3,
            "pr": {"author_is_bot": True, "draft": False, "head": H, "merge": "clean", "labels": ["autopilot"], **pr}}


def test_c8_next_step_runs_g3_again():
    step = ap.next_step(state(respec_head=H))
    assert step["action"] == "spec" and step["as"] == "respec", step
    assert "merge" not in step["why"].lower() and "person" not in step["why"].lower(), step


def test_c8_only_at_its_head():
    assert ap.next_step(state(respec_head="b" * 40))["action"] != "spec"


def test_c8_respec_writes_the_board_and_the_continue_once(monkeypatch):
    calls, boards = [], []
    monkeypatch.setattr(ap, "gh", lambda *a, **k: calls.append(a) or "")
    monkeypatch.setattr(ap, "set_board", lambda repo, n, kind, **kw: boards.append(kw))
    engine(monkeypatch, "e1")
    assert ap.respec_apply("o/r", 7, H, {}, 3, []) is True
    assert any("autopilot:continue" in c for c in calls) and boards == [{"respec_head": H, "respec_ref": "e1"}]
    assert ap.respec_apply("o/r", 7, H, boards[0], 3, []) is False


def engine(monkeypatch, ref):
    """These scripts at the engine's commit REF."""
    monkeypatch.setattr(ap, "_merge_method", lambda: types.SimpleNamespace(engine_ref=lambda: ref))


def test_1670_c1_a_spec_a_person_corrected_is_sealed_again_with_needs_human():
    # The edit is the answer the pull request waited for: G3 needs no person.
    step = ap.next_step(state(respec_head=H, labels=["autopilot", "needs-human"]))
    assert (step["action"], step.get("as")) == ("spec", "respec"), step


@pytest.mark.parametrize("pr", [{}, {"respec_head": "b" * 40}, {"respec_head": H, "draft": True}], ids=["no ask", "an older head's", "a draft"])
def test_1670_c2_needs_human_waits_for_a_person_with_no_ask_at_its_head(pr):
    step = ap.next_step(state(**{"labels": ["autopilot", "needs-human"], "record": {"sha": H, "blocking": True}, "checks_failed": True, **pr}))
    assert (step["action"], step.get("for")) == ("wait", "answer"), step


def test_1670_c3_a_newer_engine_asks_again_once(monkeypatch):
    calls, boards = [], []
    monkeypatch.setattr(ap, "gh", lambda *a, **k: calls.append(a) or "")
    monkeypatch.setattr(ap, "set_board", lambda repo, n, kind, **kw: boards.append(kw))
    engine(monkeypatch, "e2")
    # Written before #1670, with no engine named, and under an older one.
    for old in ({"respec_head": H}, {"respec_head": H, "respec_ref": "e1"}):
        assert ap.respec_apply("o/r", 7, H, old, 3, []) is True, old
        assert boards[-1] == {"respec_head": H, "respec_ref": "e2"}
    assert ap.respec_apply("o/r", 7, H, boards[-1], 3, []) is False
    # The engine's commit unread: once per head, as before.
    engine(monkeypatch, "")
    assert ap.respec_apply("o/r", 7, H, {"respec_head": H}, 3, []) is False


def test_c8_g3_again_with_the_sealed_prd():
    assert ap.respec_problems(SPEC, "Bug") == []
    broken = SPEC.replace("- C1 → tests/unit/PlayerTest.php\n", "").replace("### Spec: tests\n", "")
    assert ap.respec_problems(broken, "Bug"), "a Spec with no tests passes G3"


def test_c8_auto_merge_asks_g3_again_instead_of_a_merge():
    import yaml
    am = yaml.safe_load((ROOT / ".github/workflows/auto-merge.yml").read_text(encoding="utf-8"))
    run = next(s for s in am["jobs"]["decide"]["steps"] if s.get("id") == "autopilot")["run"]
    respec = run.index('autopilot.py" respec')
    assert run.index("verify-spec") < respec < run.index('person "the Spec is not the one sealed at G3'), "respec is not asked before a person"


def test_c8_the_run_reseals_it():
    wf = (ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8")
    assert "respec_head" in wf and "respec-run" in wf


T0, T1, T2 = "2026-12-20T10:00:00Z", "2026-12-20T11:00:00Z", "2026-12-20T12:00:00Z"


def edit(at, who):
    return {"editedAt": at, "editor": {"login": who} if who else None, "diff": "x"}


def test_c8_only_the_edits_since_the_bots_write_count():
    edits = [edit(T2, "owner"), edit(T0, "author"), edit(T1, ap.BOT)]
    assert ap.respec_editors(edits, ap.BOT_LOGINS) == ["owner"]
    assert ap.respec_editors([edit(T0, "author"), edit(T1, "owner")], ap.BOT_LOGINS) == ["author", "owner"]
    assert ap.respec_editors([edit(T0, "author"), edit(T1, ap.BOT)], ap.BOT_LOGINS) == []
    assert ap.respec_editors([edit(T2, None), edit(T1, ap.BOT)], ap.BOT_LOGINS) == [""]


def test_c8_only_someone_who_decides_is_sealed_again():
    assert ap.respec_refusal(["owner"], {"owner"}) == ""
    assert "@author" in ap.respec_refusal(["owner", "author"], {"owner"})
    assert "deleted account" in ap.respec_refusal([""], {"owner"})
    assert ap.respec_refusal([], {"owner"})


def respec_run(monkeypatch, tmp_path, edits, deciders, calls=None, refuses=()):
    """`autopilot.py respec-run` with the issue's edit history EDITS and
    DECIDERS the logins who decide: its exit, and the board's writes, the
    bodies and the seals it made."""
    spec = tmp_path / "spec.md"
    spec.write_text(SPEC, encoding="utf-8")
    boards, bodies, runs = [], [], []
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("PR", "7")
    monkeypatch.setenv("NUMBER", "3")
    monkeypatch.setenv("BODY", str(spec))
    monkeypatch.setenv("ISSUE_TYPE", "Bug")
    monkeypatch.setattr(ap, "pr_json", lambda *a, **k: {"headRefOid": H, "isDraft": False, "author": {"login": ap.BOT},
                                                       "labels": [{"name": "autopilot"}], "body": "the description"})
    monkeypatch.setattr(ap, "board_state", lambda *a, **k: ({"respec_head": H}, True))
    monkeypatch.setattr(ap, "set_board", lambda repo, n, kind, **kw: boards.append(kw))
    monkeypatch.setattr(ap, "set_body", lambda repo, n, text: bodies.append(text))

    def gh(*a, **k):
        if calls is not None:
            calls.append(a)
        if a[:2] in refuses:
            raise RuntimeError("HTTP 502")
        return json.dumps({"data": {"repository": {"issue": {"userContentEdits": {"nodes": edits}}}}})
    monkeypatch.setattr(ap, "gh", gh)

    class Done:
        returncode, stderr = 0, ""

        def __init__(self, out=""):
            self.stdout = out

    def run(cmd, *a, **k):
        if any(str(c).endswith("receipts.py") for c in cmd):
            runs.append(cmd)
            return Done()
        if any(str(c).endswith("deciders.py") for c in cmd):
            asked = {l for l in (k.get("input") or "").splitlines() if l}
            return Done("\n".join(sorted(asked & set(deciders))) + "\n")
        return real(cmd, *a, **k)
    real = ap.subprocess.run
    monkeypatch.setattr(ap.subprocess, "run", run)
    return ap.main(["respec-run"]), boards, bodies, runs


def test_c8_respec_run_reads_the_issue_spec_from_body(monkeypatch, tmp_path):
    code, boards, bodies, runs = respec_run(monkeypatch, tmp_path, [edit(T1, ap.BOT), edit(T2, "owner")], {"owner"})
    assert code == 0
    assert boards[-1] == {"respec_head": None, "respec_ref": None} and bodies and runs


def test_1660_c1_a_spec_sealed_again_leaves_the_ask_the_sweep_runs(monkeypatch, tmp_path):
    """#1660 C1: in a product no run follows the edit of a description, so
    the ask is on the board, and the sweep runs the head's pipeline for it,
    once (`rereview_run`)."""
    calls = []
    code, boards, bodies, _ = respec_run(monkeypatch, tmp_path, [edit(T1, ap.BOT), edit(T2, "owner")], {"owner"}, calls)
    assert ("pr", "edit", "7", "--repo", "o/r", "--add-label", "review:full") in calls and bodies == [ap.rereview_body("the description")]
    board = {k: v for keys in boards for k, v in keys.items()}
    assert code == 0 and str(board.get("rereview")).startswith(f"{H}:")
    posted = []
    pipeline = {"id": 8, "path": ap.PIPELINE_PATH, "status": "completed", "created_at": T2}
    monkeypatch.setattr(ap, "gh", lambda *a, **k: posted.append(a[-1]) or "" if "POST" in a else ap.LIVE_DESCRIPTION)
    monkeypatch.setattr(ap, "all_pages", lambda *a, **k: [pipeline])
    monkeypatch.setattr(ap, "set_board", lambda repo, n, kind, **kw: board.update(kw))
    node = {"number": 7, "headRefOid": H, "labels": {"nodes": [{"name": "review:full"}]}}
    assert ap.rereview_run("o/r", node, board, "f" * 40) is True
    assert ap.rereview_run("o/r", node, board, "f" * 40) is False
    assert posted == ["repos/o/r/actions/runs/8/rerun"]


def test_1660_an_ask_that_fails_does_not_say_the_decision_runs_again(monkeypatch, tmp_path):
    code, boards, _, runs = respec_run(monkeypatch, tmp_path, [edit(T1, ap.BOT), edit(T2, "owner")], {"owner"}, refuses=[("pr", "edit")])
    assert code == 1 and runs and {"respec_head": None, "respec_ref": None} not in boards


def test_c8_an_edit_by_someone_who_does_not_decide_is_not_sealed(monkeypatch, tmp_path):
    for edits in ([edit(T1, ap.BOT), edit(T2, "author")], [edit(T1, ap.BOT), edit(T2, "owner"), edit("2026-12-20T13:00:00Z", "author")],
                  [edit(T1, ap.BOT), edit(T2, None)], []):
        code, boards, bodies, runs = respec_run(monkeypatch, tmp_path, edits, {"owner"})
        assert code == 1 and boards == [] and bodies == [] and runs == [], edits
