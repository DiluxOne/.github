"""#1323 C1: the sweep starts a round on a pull request whose board still
holds a `workflows` entry from before #1305.

#1305 removed `/autopilot workflows`: the engine checks a workflow patch and
pushes it or refuses it itself. A board written before it holds the entry
`workflows-patch` wrote then (the marked comment's `id`, its `sha256`, never
`patch_b64`), and no round ran on it since (diluxone-fm#508): it waited for
the 48-hour idle rule at best. `sweep_step` now reads the pull request's
board (`pr_board`) and answers `continue` for such an entry, once per entry
(`workflows_swept`): the sweep writes that key before it adds
`autopilot:continue`, and the round's `workflows-patch` says `pending`, so
its `workflows` job reads the patch from dilux-bot's marked comment, checks
it and pushes it or writes the widening lines on the board."""
import importlib.util
import inspect
import io
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
BOT = "dilux-bot[bot]"
BODY = "<!-- dx-checklist -->\n- [x] **C1** a\n- [ ] **C2** b\n<!-- /dx-checklist -->\n"
LEGACY = {"sha256": "a" * 64, "comment": "https://github.com/o/r/pull/8#issuecomment-1", "id": 1, "head": "h" * 40}


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_legacy_wf", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    # At the base neither exists: the test fails on this, not on a call.
    assert hasattr(mod, "workflows_legacy"), "no workflows_legacy"
    assert "pr_board" in inspect.signature(mod.sweep_step).parameters, "sweep_step reads no pr_board"
    return mod


def pr(draft=True, labels=("autopilot",)):
    return {"number": 8, "isDraft": draft, "mergeStateStatus": "CLEAN", "labels": [{"name": n} for n in labels],
            "headRefOid": "h" * 40, "author": {"login": BOT}, "body": BODY}


def test_c1_a_legacy_entry_is_one_with_an_id_and_no_patch():
    ap = autopilot()
    assert ap.workflows_legacy(LEGACY)
    assert not ap.workflows_legacy(dict(LEGACY, patch_b64="eA=="))
    assert not ap.workflows_legacy({"sha256": "a" * 64, "head": "h"})
    assert not ap.workflows_legacy(None) and not ap.workflows_legacy({})


def test_c1_a_draft_with_a_legacy_entry_gets_a_round():
    ap = autopilot()
    what, why = ap.sweep_step(pr(True), ["accepted"], idle_hours=1, pr_board={"workflows": LEGACY})
    assert what == "continue", why
    assert why == ap.WF_LEGACY_WHY


def test_c1_a_ready_one_gets_no_continue_from_this_rule():
    """The run refuses a continue on a ready pull request unless next-step
    answers `fix` (may-continue: "is not an open draft"): a continue from
    this rule would mark the entry and start no round. A ready one's patch
    is checked by its next fix round, whose apply runs workflows-patch."""
    ap = autopilot()
    for own in (False, True):
        what, why = ap.sweep_step(pr(False), ["accepted"], own_failed=own, pr_board={"workflows": LEGACY})
        assert why != ap.WF_LEGACY_WHY, (own, what, why)
    # A green ready one: nothing at all.
    assert ap.sweep_step(pr(False), ["accepted"], pr_board={"workflows": LEGACY})[0] == ""


def test_c1_the_rule_continues_only_where_may_continue_runs_the_round(monkeypatch, capsys):
    ap = autopilot()
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("PR", "8")
    monkeypatch.delenv("AS", raising=False)
    monkeypatch.setattr(ap, "board_state", lambda *a: ({}, True))
    for draft in (True, False):
        monkeypatch.setattr(ap, "pr_json", lambda *a, d=draft: {"state": "OPEN", "isDraft": d, "labels": [{"name": "autopilot"}], "body": BODY})
        rc = ap.main(["may-continue"])
        capsys.readouterr()
        legacy = ap.sweep_step(pr(draft), ["accepted"], idle_hours=1, pr_board={"workflows": LEGACY})[1] == ap.WF_LEGACY_WHY
        # The sweep's continue (mode `continue`, no AS=fix) runs a round.
        assert not legacy or rc == 0, (draft, rc)


def test_c1_no_continue_from_this_rule_otherwise():
    ap = autopilot()
    for draft in (True,):
        swept = {"workflows": LEGACY, "workflows_swept": LEGACY["sha256"]}
        assert ap.sweep_step(pr(draft), ["accepted"], idle_hours=1, pr_board=swept)[0] == ""
        new = {"workflows": dict(LEGACY, patch_b64="eA==")}
        assert ap.sweep_step(pr(draft), ["accepted"], idle_hours=1, pr_board=new)[0] == ""
        held = ap.sweep_step(pr(draft, ("autopilot", "needs-human")), ["accepted"], idle_hours=1, pr_board={"workflows": LEGACY})
        assert held[0] != "continue", held
        asked = ap.sweep_step(pr(draft), ["accepted", "autopilot:continue"], idle_hours=1, pr_board={"workflows": LEGACY})
        assert asked[0] != "continue", asked
    # The old call, with no board, is unchanged.
    assert ap.sweep_step(pr(), ["accepted"], idle_hours=1) == ("", "a draft: its own run merges main first")


def test_c1_the_sweep_command_reads_the_pr_board(monkeypatch, capsys):
    ap = autopilot()
    monkeypatch.setattr(ap, "red_closed_of", lambda *a: False)
    for board, want in (({"workflows": LEGACY}, "continue"), ({}, "")):
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"pr": pr(), "issue_labels": ["accepted"], "pr_board": board})))
        assert ap.main(["sweep"]) == 0
        assert capsys.readouterr().out.startswith(want + "\t"), board


def board(fx, number):
    path = fx / "comments" / str(number) / "board.md"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    m = re.search(r"<!-- dx-state v1 (.*?) -->", text, re.S)
    data = json.loads(m.group(1)) if m else {}
    data.pop("sha256", None)
    return data


def fixture(tmp_path, monkeypatch):
    fx = tmp_path / "fx"
    fx.mkdir()
    monkeypatch.setenv("RECEIPTS_FIXTURE", str(fx))
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("DX_BOT_APP", "dilux-bot")
    monkeypatch.setenv("DX_BOT_LOGIN", BOT)
    monkeypatch.setenv("PR", "8")
    monkeypatch.setenv("NUMBER", "7")
    for k in ("DX_IO", "GITHUB_OUTPUT", "PATCH"):
        monkeypatch.delenv(k, raising=False)
    ap = autopilot()
    monkeypatch.setattr(ap, "gh", lambda *a, **k: "")
    monkeypatch.setattr(ap, "refresh_board", lambda repo, number: None)
    ap.set_board("o/r", 8, "pr", workflows=LEGACY)
    return fx, ap


def test_c1_the_sweep_marks_the_entry_swept(tmp_path, monkeypatch, capsys):
    fx, ap = fixture(tmp_path, monkeypatch)
    assert ap.main(["workflows-swept"]) == 0
    assert board(fx, 8)["workflows_swept"] == LEGACY["sha256"]
    # Marked once: the next sweep gives no continue from this rule.
    assert ap.sweep_step(pr(), ["accepted"], idle_hours=1, pr_board=board(fx, 8))[0] == ""


def test_c1_the_round_finds_the_patch_pending(tmp_path, monkeypatch, capsys):
    fx, ap = fixture(tmp_path, monkeypatch)
    capsys.readouterr()
    assert ap.main(["workflows-patch"]) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == "pending"
    assert board(fx, 8)["workflows"] == LEGACY


def test_c1_the_sweep_step_reads_the_board_and_marks_it_before_the_continue():
    jobs = yaml.safe_load((ROOT / ".github/workflows/autopilot-sweep.yml").read_text(encoding="utf-8"))["jobs"]
    run = next(s["run"] for j in jobs.values() for s in j.get("steps") or [] if s.get("name") == "Bring each one in step")
    assert "pr_board" in run and "receipts.py state get" in run
    assert "autopilot.py workflows-swept" in run
    assert run.index("autopilot.py workflows-swept") < run.index('--add-label "autopilot:continue"')
    # The continue not asked for, the mark comes off again.
    assert run.index('state set workflows_swept=') > run.index('--add-label "autopilot:continue"')
    # A counted round, never a free catch-up.
    assert '"a workflow patch from before #1305"*) free=false' in run
