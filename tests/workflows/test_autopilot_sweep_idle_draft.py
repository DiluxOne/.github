"""#1304 C6: the sweep picks up an autopilot draft that has been still for 48
hours.

The sweep skipped every draft ("a draft: its own run merges main first"),
so users-pro#80 stayed still from 14 December on. `sweep_step` now gets
`idle_hours`, from the latest of the head commit's date, the pull request's
board and the issue's board (every autopilot run writes it): a draft idle
for 48 hours or more with no `needs-human` gets `continue`; when next-step
says it waits on a person or on something that is not a round, `note`, and
the sweep writes that reason on the board (`autopilot.py no-round`, which
resets the idle clock). One idle for less keeps the old rule."""
import datetime
import importlib.util
import io
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
BOT = "dilux-bot[bot]"
BODY = "<!-- dx-checklist -->\n- [x] **C1** a\n- [ ] **C2** b\n<!-- /dx-checklist -->\n"


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_idle", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def draft(labels=("autopilot",)):
    return {"number": 80, "isDraft": True, "mergeStateStatus": "CLEAN", "labels": [{"name": n} for n in labels],
            "headRefOid": "h" * 40, "author": {"login": BOT}, "body": BODY}


def test_c6_a_draft_idle_for_48_hours_gets_a_round():
    ap = autopilot()
    what, why = ap.sweep_step(draft(), ["accepted"], idle_hours=48)
    assert what == "continue" and "48" in why


def test_c6_a_draft_idle_for_47_hours_keeps_the_old_rule():
    ap = autopilot()
    assert ap.sweep_step(draft(), ["accepted"], idle_hours=47) == ("", "a draft: its own run merges main first")
    # Unread dates are never idle.
    assert ap.sweep_step(draft(), ["accepted"], idle_hours=None)[0] == ""


def test_c6_a_wait_that_stops_it_is_written_on_the_board_instead():
    ap = autopilot()
    what, why = ap.sweep_step(draft(("autopilot", "needs-human")), ["accepted"], idle_hours=72)
    assert what == "note" and "needs-human" in why
    # A continue already asked for: nothing more.
    assert ap.sweep_step(draft(), ["accepted", "autopilot:continue"], idle_hours=72)[0] == ""
    assert "note" in ap.SWEEP_STEPS and "continue" in ap.SWEEP_STEPS


def test_c6_idle_hours_is_from_the_latest_date():
    ap = autopilot()
    now = datetime.datetime(2026, 12, 17, 12, 0, tzinfo=datetime.timezone.utc)
    dates = ["2026-12-14T10:00:00Z", "2026-12-15T12:00:00Z", None, "not a date"]
    assert ap.idle_hours(dates, now) == 48
    assert ap.idle_hours([None, ""], now) is None


def test_c6_the_sweep_command_reads_the_dates(monkeypatch, capsys):
    ap = autopilot()
    old = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=49)).strftime("%Y-%m-%dT%H:%M:%SZ")
    monkeypatch.setattr(ap, "red_closed_of", lambda *a: False)
    for dates, want in (({"head_at": old, "board_at": old, "issue_board_at": old}, "continue"), ({"head_at": old}, "continue"), ({}, "")):
        got = {"pr": draft(), "issue_labels": ["accepted"], **dates}
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(got)))
        assert ap.main(["sweep"]) == 0
        assert capsys.readouterr().out.startswith(want + "\t"), dates


def test_c6_the_sweep_reads_the_dates_and_writes_the_note():
    jobs = yaml.safe_load((ROOT / ".github/workflows/autopilot-sweep.yml").read_text(encoding="utf-8"))["jobs"]
    run = next(s["run"] for j in jobs.values() for s in j.get("steps") or [] if s.get("name") == "Bring each one in step")
    assert "head_at" in run and "board_at" in run and "issue_board_at" in run
    assert "number,isDraft,mergeStateStatus,labels,headRefOid,baseRefName,author,closingIssuesReferences,body" in run
    # #1426: the merge queue state comes from GraphQL, merged into the JSON.
    assert "autopilot.py in-merge-queue" in run and ".isInMergeQueue = $queued" in run
    assert "note)" in run and "autopilot.py no-round" in run
