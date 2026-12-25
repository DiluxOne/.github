"""#1377: a round whose commits `applied` refuses because they do not build on
the branch as GitHub has it (`refused=diverged`) is a lost round. Its commits
are kept as a patch (the run's artifact `dx-lost-<run id>`), `lost_round` goes
on the pull request's board, and the next round starts on its own from the
branch as it is, with that patch and what was asked of the lost one (C1). Two
in a row, a person is told, with the link to the work (C3). The lost round
does not count (C6)."""
import importlib.util
import inspect
import json
from pathlib import Path

import yaml

import steps
from test_autopilot_moved_branch import BRANCH, round_on_moved_branch

ROOT = Path(__file__).resolve().parents[2]
URL = "https://github.com/o/r/actions/runs/{}"


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_lost_round", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    need(mod, "lost_round_entry", "lost_board", "lost_count", "with_lost", "lost_note", "write_lost_note", "lost_comment", "lost_end_actions", "end_clears", "round_running_entry", "LOST_MARK", params=[("end_verdict", "lost_round")])
    return mod


def need(mod, *names, params=()):
    """The change's functions are there: at the base, an assertion that
    says which is missing, never an AttributeError or a TypeError."""
    missing = [n for n in names if not hasattr(mod, n)]
    assert not missing, f"missing: {', '.join(missing)}"
    for fn, p in params:
        assert p in inspect.signature(getattr(mod, fn)).parameters, f"{fn} has no {p}"


def apply_steps():
    jobs = yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8"))["jobs"]
    return jobs["apply"]["steps"]


# --- C1 ---------------------------------------------------------------------

def test_c1_the_refused_commits_are_kept_as_a_patch(tmp_path):
    ran, work, moved, agent_head, pushed = round_on_moved_branch(tmp_path, conflict=True)
    assert ran.code == 1 and ran.output.get("refused") == "diverged"
    patch = work / ".dx-out" / "lost.patch"
    assert patch.exists(), ran.stdout + ran.stderr
    text = patch.read_text()
    # The agent's own commit, as `git am` reads it; nothing of main's.
    assert "Subject: [PATCH] fix: the agent's line (C1)" in text
    assert "+agent" in text and "feat: main's line" not in text


def test_c1_the_patch_is_uploaded_as_the_runs_artifact():
    up = [s for s in apply_steps() if "upload-artifact" in str(s.get("uses", "")) and "lost" in str((s.get("with") or {}).get("name", ""))]
    assert len(up) == 1, "no upload of the lost round's patch"
    s = up[0]
    assert s["with"]["name"] == "dx-lost-${{ github.run_id }}"
    assert s["with"]["path"] == ".dx-out/lost.patch"
    assert "steps.applied.outputs.refused" in s["if"] and s["if"].startswith("always()")
    # The end rule comes after it and reads the run's id for the board.
    names = [x.get("id") for x in apply_steps()]
    assert apply_steps().index(s) < names.index("end")


def test_c1_the_board_keeps_the_lost_round():
    ap = autopilot()
    e = ap.lost_round_entry(None, "41", URL.format(41), "fix", "2026-12-19T07:01:56Z")
    assert e == {"run": "41", "url": URL.format(41), "artifact": "dx-lost-41", "mode": "fix", "since": "2026-12-19T07:01:56Z", "count": 1}
    ch = ap.lost_board({"rounds": 2}, "fix", 0, 2, e)
    assert ch["lost_round"] == e


def test_c1_another_round_starts_on_its_own():
    ap = autopilot()
    # A fix round, refused, nothing pushed: continue (not silent).
    assert ap.end_verdict("fix", "8", False, False, 0, 0, False, 1, 5, lost_round=1) == "continue"
    # A work round on a draft with criteria left: continue too.
    assert ap.end_verdict("continue", "8", True, False, 1, 3, False, 2, 5, lost_round=1) == "continue"
    # The agent's own question or stop still stands.
    assert ap.end_verdict("fix", "8", False, True, 0, 0, False, 1, 5, lost_round=1) == "stopped"
    assert ap.end_verdict("fix", "8", False, False, 0, 0, False, 1, 5, asked=True, lost_round=1) == "asked"


def test_c1_next_step_runs_the_make_up_round_with_what_was_asked():
    ap = autopilot()
    pr = {"author_is_bot": True, "draft": False, "head": "h", "merge": "behind", "lost_round": 1, "lost_since": "2026-12-19T07:01:56Z"}
    step = ap.next_step({"issue": {}, "lane": "x", "round": 3, "rounds": 3, "pr": pr})
    assert step["action"] == "fix" and step["as"] == "fix" and step["lost"] is True
    # What was asked of the lost round: the deciders' comments since its anchor.
    assert step["answered"] is True and step["since"] == "2026-12-19T07:01:56Z"
    # Not counted: even with the rounds spent, the lost round is made up.
    assert ap.next_step({"issue": {}, "lane": "x", "round": 4, "rounds": 3, "pr": pr})["action"] == "fix"
    # A draft: its work continues as before.
    body = "<!-- dx-checklist -->\n- [ ] **C1** x  \n  Test: t\n<!-- /dx-checklist -->"
    draft = dict(pr, draft=True, merge="clean", body=body, labels=["autopilot"])
    assert ap.next_step({"issue": {}, "lane": "x", "runs": 1, "cap": 5, "pr": draft})["as"] == "continue"


def test_c1_the_prep_reads_the_board_and_hands_the_patch_on():
    jobs = yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8"))["jobs"]
    prep = {s.get("id"): s for s in jobs["prep"]["steps"] if s.get("id")}
    what = prep["what"]["run"]
    assert ".lost_round.count" in what and "lost_round: $lost_round" in what
    task = prep["task"]["run"]
    assert "autopilot.py lost-note" in task


def test_c1_the_prompt_asks_to_apply_it_again():
    ap = autopilot()
    lead = "Follow the repository's AGENTS.md. "
    text = ap.with_lost(lead + "Fix the review.", True)
    assert "lost.patch" in text and "git am -3" in text and text.index("lost.patch") < text.index("Fix the review.")
    assert ap.with_lost(lead + "Fix the review.", False) == lead + "Fix the review."
    note = ap.lost_note(ap.lost_round_entry(None, "41", URL.format(41), "fix", ""))
    assert URL.format(41) in note and "dx-lost-41" in note


def test_c1_lost_note_writes_the_patch_from_the_artifact(tmp_path, monkeypatch):
    ap = autopilot()
    io = tmp_path / "io"
    io.mkdir()
    entry = ap.lost_round_entry(None, "41", URL.format(41), "fix", "")
    calls = []

    def fetch(repo, run, name, dest):
        calls.append((repo, run, name))
        Path(dest).write_text("From abc\nSubject: [PATCH] fix: x\n")
        return True
    assert ap.write_lost_note(str(io), "o/r", {"lost_round": entry}, True, fetch) is True
    assert calls == [("o/r", "41", "dx-lost-41")]
    assert (io / "lost.patch").read_text().startswith("From abc") and "dx-lost-41" in (io / "lost.md").read_text()
    # No lost round, or a board edited by hand: no note, and an old one goes.
    assert ap.write_lost_note(str(io), "o/r", {}, True, fetch) is False
    assert not (io / "lost.md").exists() and not (io / "lost.patch").exists()
    assert ap.write_lost_note(str(io), "o/r", {"lost_round": entry}, False, fetch) is False
    # Two in a row: a person has it, no make-up round reads it.
    assert ap.write_lost_note(str(io), "o/r", {"lost_round": dict(entry, count=2)}, True, fetch) is False


def test_c1_the_end_writes_it():
    src = (ROOT / "scripts/autopilot.py").read_text(encoding="utf-8")
    assert "lost_board(st, mode" in src
    end = next(s for s in apply_steps() if s.get("id") == "end")
    assert end["env"].get("LOST_RUN") == "${{ github.run_id }}"


# --- C3 ---------------------------------------------------------------------

def test_c3_two_in_a_row_go_to_a_person_with_the_link():
    ap = autopilot()
    first = ap.lost_round_entry(None, "41", URL.format(41), "fix", "2026-12-19T07:01:56Z")
    second = ap.lost_round_entry(first, "42", URL.format(42), "fix", "")
    assert second["count"] == 2 and second["first"] == URL.format(41)
    # What was asked stays the first round's.
    assert second["since"] == "2026-12-19T07:01:56Z"
    # No round starts: the end stops.
    assert ap.end_verdict("fix", "8", False, False, 0, 0, False, 1, 5, lost_round=2) == "stopped"
    # The comment names both runs, and the full URL of the work not pushed.
    said = ap.lost_comment(second)
    assert said.startswith(ap.LOST_MARK)
    assert URL.format(42) in said and URL.format(41) in said and "dx-lost-42" in said
    assert "a person" in said
    # The make-up round is not started again from it.
    pr = {"author_is_bot": True, "draft": False, "head": "h", "lost_round": 2, "labels": ["needs-human"]}
    assert ap.next_step({"issue": {}, "lane": "x", "round": 1, "pr": pr})["action"] == "wait"


def test_c3_the_end_adds_needs_human_on_the_second():
    ap = autopilot()
    first = ap.lost_round_entry(None, "41", URL.format(41), "fix", "")
    second = ap.lost_round_entry(first, "42", URL.format(42), "fix", "")
    # The first loss: said on the pull request, and the round continues.
    assert ap.lost_end_actions(first, 8, 7, "continue", False) == [("pr", "8", "comment", ap.lost_comment(first))]
    # The second: said on the pull request, and a person has it.
    assert ap.lost_end_actions(second, 8, 7, "stopped", False) == [("pr", "8", "comment", ap.lost_comment(second)),
                                                                   ("pr", "8", "label", "needs-human")]
    # Merged meanwhile: said on the issue, what was left out.
    assert ap.lost_end_actions(first, 8, 7, "stopped", True) == [("issue", "7", "comment", ap.lost_comment(first, merged_pr=8))]
    assert "lost_end_actions(lost_entry, pr, number, v, merged_lost)" in (ROOT / "scripts/autopilot.py").read_text(encoding="utf-8")


# --- C6 ---------------------------------------------------------------------

def test_c6_a_lost_fix_round_is_not_counted():
    ap = autopilot()
    entry = ap.lost_round_entry(None, "41", URL.format(41), "fix", "")
    # The count step wrote round 3; the loss puts it back to 2.
    ch = ap.lost_board({"rounds": 3, "runs": [{"n": 1, "free": False}]}, "fix", 1, 3, entry)
    assert ch["rounds"] == 2 and "runs" not in ch
    # A board another writer already moved on is not lowered.
    assert "rounds" not in ap.lost_board({"rounds": 4}, "fix", 1, 3, entry)


def test_c6_a_lost_work_run_is_not_counted():
    ap = autopilot()
    entry = ap.lost_round_entry(None, "41", URL.format(41), "continue", "")
    st = {"runs": [{"n": 1, "free": False}, {"n": 2, "free": False}]}
    ch = ap.lost_board(st, "continue", 2, 0, entry)
    assert ch["runs"] == [{"n": 1, "free": False}, {"n": 2, "free": True}]
    assert ap.run_numbers(dict(st, runs=ch["runs"]))[1] == 1
    assert "rounds" not in ch


def test_c6_the_make_up_round_is_not_held_back_by_the_cap():
    ap = autopilot()
    # The rounds spent: the make-up of a lost round still runs (it replaces
    # the one that did not count).
    pr = {"author_is_bot": True, "draft": False, "head": "h", "lost_round": 1, "checks_failed": True}
    assert ap.next_step({"issue": {}, "lane": "x", "round": 4, "rounds": 3, "pr": pr})["action"] == "fix"


def test_c6_the_end_frees_it_on_the_board():
    src = (ROOT / "scripts/autopilot.py").read_text(encoding="utf-8")
    assert "changes = lost_board(st, mode, runs, round_n, entry)" in src
