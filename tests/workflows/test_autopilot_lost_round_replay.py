"""#1377 C2: the round that makes up a lost one starts from the branch as
GitHub has it, applies the lost round's commits again from the patch the
refusal kept (`git am -3 .dx-io/lost.patch`, as its prompt says), and when it
ends well the branch has both what moved it and the lost round's work. Its
push clears `lost_round` from the board.

Real git, as test_autopilot_moved_branch.py: a bare origin, the lost round's
commits refused by `applied` on a branch that moved, then the make-up round's
commits pushed by the same step."""
import importlib.util
import inspect
import json
import subprocess
from pathlib import Path

import steps
from test_autopilot_moved_branch import BRANCH, FAKE, git, round_on_moved_branch

ROOT = Path(__file__).resolve().parents[2]


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_lost_replay", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    need(mod, "lost_round_entry", "round_running_entry", "end_clears")
    return mod


def need(mod, *names, params=()):
    """The change's functions are there: at the base, an assertion that
    says which is missing, never an AttributeError or a TypeError."""
    missing = [n for n in names if not hasattr(mod, n)]
    assert not missing, f"missing: {', '.join(missing)}"
    for fn, p in params:
        assert p in inspect.signature(getattr(mod, fn)).parameters, f"{fn} has no {p}"


def make_up_round(tmp_path, patch):
    """The make-up round: the agent clones the branch as it is, applies the
    lost patch again with `git am -3`, resolving the conflict by keeping
    both lines, and its commits go through `applied` as any round's."""
    origin = tmp_path / "origin.git"
    second = tmp_path / "second"
    agent, work = tmp_path / "agent2", second / "work"
    git(tmp_path, "clone", "-q", "-b", BRANCH, str(origin), str(agent))
    start = git(agent, "rev-parse", "HEAD")
    am = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "am", "-q", "-3", str(patch)], cwd=agent, capture_output=True, text=True)
    if am.returncode != 0:
        # The conflict the agent resolves: both what moved the branch and
        # the lost round's line.
        (agent / "a.txt").write_text("main\nagent\n")
        git(agent, "add", "a.txt")
        cont = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.editor=true", "am", "--continue"],
                              cwd=agent, capture_output=True, text=True)
        assert cont.returncode == 0, cont.stdout + cont.stderr
    (work / ".dx-out").mkdir(parents=True)
    git(agent, "bundle", "create", "-q", str(work / ".dx-out" / "work.bundle"), "HEAD")
    git(tmp_path, "clone", "-q", str(origin), str(work / "repo"))
    for p in (work / "repo").iterdir():
        p.rename(work / p.name)
    (work / "repo").rmdir()
    (work / ".dx-out" / "outbox.jsonl").write_text(json.dumps({"kind": "tick", "id": "C1"}) + "\n")
    pushed = tmp_path / "pushed2"
    gh = 'case "$*" in\n  *"/commits"*) cat "$DX_PUSHED" 2>/dev/null; echo ;;\nesac\n'
    ran = steps.run(steps.step("autopilot.yml", "applied", job="apply"), second, central=False, stubs={"gh": gh, "sleep": ""},
                    files={".dx-central/scripts/autopilot.py": FAKE, ".dx-central/scripts/api-commit.py": FAKE},
                    env={"BRANCH": BRANCH, "DEFAULT": "main", "ENGINE": "false", "NUMBER": "7", "PR": "8",
                         "REWORD_OK": "false", "PREPR": "", "GH_TOKEN": "x", "DX_BOT_LOGIN": "dilux-bot[bot]",
                         "DX_BOT_ID": "1", "DX_PUSHED": str(pushed), "START": start, "GIT_CONFIG_GLOBAL": "/dev/null"})
    return ran, work, start, pushed


def test_c2_the_make_up_round_keeps_both(tmp_path):
    lost, work, moved, agent_head, _ = round_on_moved_branch(tmp_path, conflict=True)
    assert lost.output.get("refused") == "diverged"
    patch = work / ".dx-out" / "lost.patch"
    assert patch.exists()
    ran, work2, start, pushed = make_up_round(tmp_path, patch)
    assert ran.code == 0, ran.stdout + ran.stderr
    assert "refused" not in ran.output
    assert ["autopilot.py", "push"] in ran.calls
    head = pushed.read_text().strip()
    # On top of the branch that moved, the lost round's commit with its own
    # message, and both what moved the branch and the lost work.
    assert git(work2, "merge-base", "--is-ancestor", moved, head) == ""
    assert git(work2, "log", "-1", "--format=%s", head) == "fix: the agent's line (C1)"
    text = git(work2, "show", f"{head}:a.txt")
    assert "main" in text.splitlines() and "agent" in text.splitlines()


def test_c2_its_push_clears_the_lost_round():
    ap = autopilot()
    entry = ap.lost_round_entry(None, "41", "https://github.com/o/r/actions/runs/41", "fix", "")
    run = ap.round_running_entry("42", "https://github.com/o/r/actions/runs/42", "2026-12-19T08:00:00Z")
    board = {"lost_round": entry, "round_running": run}
    # The head moved: the make-up round pushed; both go.
    assert ap.end_clears(board, "new", "old", None) == {"lost_round": None, "round_running": None}
    # Nothing pushed: the round is over, the lost one still waits.
    assert ap.end_clears(board, "old", "old", None) == {"round_running": None}
    # This end wrote a lost round itself: it stays.
    assert ap.end_clears(board, "new", "old", entry) == {}
    assert ap.end_clears({}, "new", "old", None) == {}
