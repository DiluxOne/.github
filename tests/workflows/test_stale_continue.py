"""#1438 C4: an `autopilot:continue` with no autopilot run queued or in
progress for longer than the set time (CONTINUE_STALE_MINUTES, 60) comes
off and the start is asked again: the sweep's "Start a missed one" takes
the label off and adds it again, whose new labeled event starts the run.
`continue_stale(labeled_at, busy, now)` (scripts/autopilot.py) is the pure
judge: `labeled_at` the last LabeledEvent of the label, `busy` runs-busy's
ids (a read that fails counts as busy, so it never doubles a run)."""
import datetime
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

from accepted_fx import graphql_case, person_issue, write_issues
from test_autopilot_sweep_start import continued, sweep

ROOT = Path(__file__).resolve().parents[2]
AUTOPILOT = ROOT / "scripts" / "autopilot.py"
T0 = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=datetime.timezone.utc)
AT = T0.strftime("%Y-%m-%dT%H:%M:%SZ")


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_stale_continue", AUTOPILOT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_c4_a_continue_with_no_run_for_an_hour_is_stale():
    ap = autopilot()
    assert hasattr(ap, "continue_stale") and getattr(ap, "CONTINUE_STALE_MINUTES", None) == 60, "scripts/autopilot.py has no continue_stale"
    later = lambda m: T0 + datetime.timedelta(minutes=m)
    assert ap.continue_stale(AT, "", later(61)) is True
    assert ap.continue_stale(AT, "", later(59)) is False
    # A run queued or in progress, or runs that could not be read: never.
    assert ap.continue_stale(AT, "4242", later(600)) is False
    assert ap.continue_stale(AT, "(unreadable)", later(600)) is False
    # A label whose time cannot be read is not judged stale.
    assert ap.continue_stale(None, "", later(600)) is False
    assert ap.continue_stale("x", "", later(600)) is False


def stale_cli(tmp_path, events, busy="", board="{}"):
    files = write_issues(tmp_path, {9: person_issue(9, labels=("accepted", "autopilot:continue"), events=events)})
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    (bin_dir / "gh").write_text('#!/bin/bash\ncase "$*" in\n' + graphql_case(files) + "  *) exit 1 ;;\nesac\n")
    (bin_dir / "gh").chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "DX_"))}
    env.update(PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}", GITHUB_REPOSITORY="o/r", NUMBER="9", BUSY=busy, BOARD=board)
    return subprocess.run([sys.executable, str(AUTOPILOT), "continue-stale"], env=env, capture_output=True, text=True, timeout=60)


def labeled(at):
    return {"__typename": "LabeledEvent", "createdAt": at, "label": {"name": "autopilot:continue"}, "actor": {"__typename": "Bot", "login": "dilux-bot[bot]"}}


def test_c4_the_command_reads_the_label_s_last_event(tmp_path):
    old = labeled("2026-01-01T00:00:00Z")
    done = stale_cli(tmp_path / "old", [old])
    assert done.returncode == 0, done.stdout + done.stderr
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert stale_cli(tmp_path / "new", [old, labeled(now)]).returncode == 1
    assert stale_cli(tmp_path / "busy", [old], busy="4242").returncode == 1


def test_c4_the_sweep_takes_the_label_off_and_adds_it_again(tmp_path):
    ran, log = sweep(tmp_path, labels=("accepted", "autopilot:continue"), FAKE_STALE="1")
    assert ran.code == 0, ran.stdout + ran.stderr
    edits = [c for c in ran.of("gh") if c[:2] == ["issue", "edit"]]
    assert edits == [["issue", "edit", "9", "--repo", "o/r", "--remove-label", "autopilot:continue"],
                     ["issue", "edit", "9", "--repo", "o/r", "--add-label", "autopilot:continue"]], ran.stdout
    # Its time and count on the board, before the label moves.
    assert any(c.startswith("receipts.py state set continue_reset=") and "continue_resets=1" in c for c in log), log


def test_c4_a_continue_not_stale_is_left(tmp_path):
    ran, log = sweep(tmp_path, labels=("accepted", "autopilot:continue"))
    assert ran.code == 0, ran.stdout + ran.stderr
    assert not [c for c in ran.of("gh") if c[:2] == ["issue", "edit"]], ran.stdout
    assert not continued(ran)


def test_c4_a_held_issue_s_continue_is_left():
    # #1497's review: the holds `sweep start` applies (`needs-human`, a
    # claim, an assignee, a pull request a person closed unmerged) hold a
    # stale continue too; the run would refuse it, so it is not asked again.
    ap = autopilot()
    assert hasattr(ap, "continue_held"), "scripts/autopilot.py has no continue_held"
    assert ap.continue_held(["accepted", "autopilot:continue"], "", False) == ""
    for labels, holder, closed in ((["accepted", "needs-human"], "", False), (["accepted", "claimed"], "", False),
                                   (["accepted"], "it is assigned to @alice", False), (["accepted"], "", True)):
        assert ap.continue_held(labels, holder, closed), (labels, holder, closed)


def test_c4_the_sweep_leaves_a_held_issue_s_stale_continue(tmp_path):
    closed = json.dumps([{"number": 12, "body": "Closes #9", "state": "CLOSED", "mergedAt": None}])
    cases = ({"labels": ("accepted", "autopilot:continue", "needs-human")},
             {"labels": ("accepted", "autopilot:continue", "claimed")},
             {"FAKE_HOLDER": "it is assigned to @alice"},
             {"closed": closed})
    for i, case in enumerate(cases):
        case = dict({"labels": ("accepted", "autopilot:continue")}, **case)
        ran, log = sweep(tmp_path / str(i), FAKE_STALE="1", **case)
        assert ran.code == 0, ran.stdout + ran.stderr
        assert not [c for c in ran.of("gh") if c[:2] == ["issue", "edit"]], (case, ran.stdout)
        assert not any(c.startswith("receipts.py state set continue_reset=") for c in log), (case, log)
