"""#1438 C3: a missed start is retried with a backoff, a set number of
times, before the sweep says so on the issue; it never hands a start the
engine lost to a person. `sweep_start` (scripts/autopilot.py) reads the
tries on the issue's board (`swept_tries`, a legacy `swept_start` with no
count counting as one) and the time of the last (`swept_start`): it starts
again once SWEEP_START_BACKOFF_MINUTES * 2**(tries-1) have passed (60, then
120), up to SWEEP_START_TRIES starts, and then answers `say`, once
(`swept_said`). The sweep's "Start a missed one" says it in a comment with
its mark, and adds no `needs-human` and assigns nobody."""
import datetime
import importlib.util
import json
from pathlib import Path

from test_autopilot_sweep_start import continued, sweep

ROOT = Path(__file__).resolve().parents[2]
T0 = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=datetime.timezone.utc)
AT = T0.strftime("%Y-%m-%dT%H:%M:%SZ")


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_missed_start_backoff", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def start_step(ap):
    state = {"issue": {"state": "OPEN", "labels": ["accepted"]}, "lane": "human-issue", "may_start": [True, "ready"], "seal": "match", "spec": True}
    return ap.next_step(state)


def what(ap, board, minutes):
    return ap.sweep_start(start_step(ap), board, ["accepted"], "", now=T0 + datetime.timedelta(minutes=minutes))[0]


def test_c3_a_start_lost_twice_starts_again_after_the_backoff():
    ap = autopilot()
    assert getattr(ap, "SWEEP_START_TRIES", None) == 3 and getattr(ap, "SWEEP_START_BACKOFF_MINUTES", None) == 60
    twice = {"swept_start": AT, "swept_tries": 2}
    assert what(ap, twice, 119) == ""
    assert what(ap, twice, 121) == "start"
    # Once: 60 minutes; a legacy key with no count is one try.
    assert what(ap, {"swept_start": AT, "swept_tries": 1}, 59) == ""
    assert what(ap, {"swept_start": AT, "swept_tries": 1}, 61) == "start"
    assert what(ap, {"swept_start": AT}, 61) == "start"
    # Never tried: it starts now.
    assert what(ap, {}, 0) == "start"


def test_c3_after_the_last_try_it_says_so_once_and_never_needs_a_person():
    ap = autopilot()
    assert hasattr(ap, "SWEPT_MARK") and hasattr(ap, "swept_comment"), "scripts/autopilot.py says no lost start"
    thrice = {"swept_start": AT, "swept_tries": 3}
    assert what(ap, thrice, 10 * 60) == "say"
    assert what(ap, dict(thrice, swept_said=AT), 10 * 60) == ""
    # What it says: the engine lost it, with its mark; no person's step.
    text = ap.swept_comment(3, AT)
    assert ap.SWEPT_MARK in text and "needs-human" not in text and "@" not in text.replace("<!--", "")


def test_c3_the_sweep_starts_it_again_with_its_count(tmp_path):
    ran, log = sweep(tmp_path, FAKE_BOARD=json.dumps({"swept_start": "2026-01-01T00:00:00Z", "swept_tries": 2}))
    assert ran.code == 0, ran.stdout + ran.stderr
    assert len(continued(ran)) == 1, ran.stdout
    sets = [c for c in log if c.startswith("receipts.py state set swept_start=")]
    assert sets and "swept_tries=3" in sets[0], log


def test_c3_the_sweep_says_it_once_and_adds_no_needs_human(tmp_path):
    ran, log = sweep(tmp_path, FAKE_BOARD=json.dumps({"swept_start": "2026-01-01T00:00:00Z", "swept_tries": 3}))
    assert ran.code == 0, ran.stdout + ran.stderr
    assert not continued(ran), ran.stdout
    said = [c for c in ran.of("gh") if c[:2] == ["issue", "comment"]]
    assert len(said) == 1, ran.stdout
    assert any(c.startswith("receipts.py state set swept_said=") for c in log), log
    for c in ran.of("gh"):
        assert "needs-human" not in c and "--add-assignee" not in c, c
    # Said once: the next sweep says nothing.
    ran, log = sweep(tmp_path / "again", FAKE_BOARD=json.dumps({"swept_start": "2026-01-01T00:00:00Z", "swept_tries": 3,
                                                                  "swept_said": "2026-01-01T05:00:00Z"}))
    assert ran.code == 0 and not [c for c in ran.of("gh") if c[:2] == ["issue", "comment"]], ran.stdout
