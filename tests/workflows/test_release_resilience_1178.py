"""#1178: the release lane retries flaky scenarios three times, sets a
scenario aside while its flakiness is fixed (never a gate), plans from the
merge queue's run, reads `previous` from the tags, moves `vN` with a lease,
and watches a release in a workflow of its own. Both scripts are loaded with
importlib and driven with a fake `run`, as their `--test` does."""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


scen = load("release_scenarios_1178", "scripts/release-scenarios.py")
lane = load("release_lane_1178", "scripts/release-lane.py")


def attempts(outcomes):
    """A stand-in for one attempt of a scenario: each call's row, in order
    ((ok, class) each), and the minutes each call had."""
    calls = []

    def attempt(minutes):
        calls.append(minutes)
        ok, cls = outcomes[len(calls) - 1]
        row = {"id": "k", "ok": ok, "why": [] if ok else [f"{cls} failed {len(calls)}"], "run": ""}
        if cls:
            row["class"] = cls
        return row
    return attempt, calls


# C1

def test_c1_a_scenario_that_fails_twice_and_passes_on_its_third_attempt_is_ok_and_flaky():
    attempt, calls = attempts([(False, "engine"), (False, "infrastructure"), (True, None)])
    row = scen.retried({"id": "k"}, attempt, 20)
    assert len(calls) == 3
    assert (row["ok"], row.get("flaky"), row.get("attempts")) == (True, True, 3)
    assert "class" not in row
    assert row["first_why"] == ["engine failed 1"]
    # The lane goes on: decide releases over it.
    nxt = {"last": "7.10.0", "next": "7.10.1", "bump": "patch", "pending": True}
    p = dict(lane.plan(nxt, ["fix(autopilot): a stuck draft goes on (#600)"]), sha="p1")
    assert lane.decide(p, [row])["do"] == "release"


def test_c1_a_scenario_that_fails_three_times_keeps_its_first_failures_class():
    attempt, calls = attempts([(False, "infrastructure"), (False, "engine"), (False, "harness")])
    row = scen.retried({"id": "k"}, attempt, 20)
    assert len(calls) == 3
    assert (row["ok"], row.get("attempts"), row.get("class")) == (False, 3, "infrastructure")
    assert not row.get("flaky")


def test_c1_three_attempts():
    assert scen.ATTEMPTS == 3


# C2, C3: the gates and the quarantine, in `coverage`.

def real_conf():
    return scen.load_yaml(ROOT / "tests/release/scenarios.yml")


def gated(ids=None):
    """Scenarios of the ids (GATES by default), each with `gate: true`."""
    return [{"id": sid, "gate": True, "opens": {"issue": {}}, "expect": {"labels": ["x"]}} for sid in (ids or scen.GATES)]


def quarantined_problems(scenarios, quarantine):
    return [p for p in scen.coverage(scenarios, set(), quarantine=quarantine) if "quarantine" in p]


PLAIN = {"id": "plain", "opens": {"issue": {}}, "expect": {"labels": ["x"]}}


def test_c2_a_quarantine_of_a_gate_fails_naming_it():
    got = quarantined_problems(gated() + [PLAIN], [{"id": "release-issue", "issue": 7, "since": "2026-12-01", "until": "2026-12-05"}])
    assert len(got) == 1 and "release-issue" in got[0] and "gate" in got[0]


def test_c2_a_quarantine_with_no_issue_or_past_seven_days_fails():
    ok = {"id": "plain", "issue": 7, "since": "2026-12-01", "until": "2026-12-08"}
    assert quarantined_problems(gated() + [PLAIN], [ok]) == []
    no_issue = {k: v for k, v in ok.items() if k != "issue"}
    got = quarantined_problems(gated() + [PLAIN], [no_issue])
    assert len(got) == 1 and "plain" in got[0] and "issue" in got[0]
    got = quarantined_problems(gated() + [PLAIN], [dict(ok, until="2026-12-09")])
    assert len(got) == 1 and "plain" in got[0] and "7 days" in got[0]
    # A date YAML reads as a date, as the real file gives it.
    import datetime
    assert quarantined_problems(gated() + [PLAIN], [dict(ok, since=datetime.date(2026, 12, 1), until=datetime.date(2026, 12, 3))]) == []
    for wrong in (dict(ok, until="2026-11-30"), dict(ok, since="soon"), dict(ok, id="gone"), dict(ok, issue="seven")):
        assert len(quarantined_problems(gated() + [PLAIN], [wrong])) == 1, wrong


def test_c2_the_real_file_has_an_empty_quarantine():
    conf = real_conf()
    assert "quarantine" in conf and conf["quarantine"] == []


# C3

def test_c3_the_eight_gates_carry_gate_true_in_the_real_file():
    assert set(scen.GATES) == {"fork-without-secrets", "prd-edited-after-acceptance", "claim-and-release", "bug-by-person-merges",
                               "high-risk-waits", "review-changes-asked", "caller-permission-585", "release-issue"}
    by_id = {s["id"]: s for s in real_conf()["scenarios"]}
    assert all(by_id[sid].get("gate") is True for sid in scen.GATES)
    assert [p for p in scen.coverage(real_conf()["scenarios"], set(), quarantine=[]) if p.startswith("gate ")] == []


def test_c3_a_gate_without_gate_true_or_missing_fails_naming_it():
    scenarios = gated()
    scenarios[0] = {k: v for k, v in scenarios[0].items() if k != "gate"}
    got = [p for p in scen.coverage(scenarios, set()) if p.startswith("gate ")]
    assert len(got) == 1 and scen.GATES[0] in got[0]
    got = [p for p in scen.coverage(gated()[1:], set()) if p.startswith("gate ")]
    assert len(got) == 1 and scen.GATES[0] in got[0]


# C4

QGROUPS = [{"id": "flaky-one", "scenarios": ["flaky-one"]}, {"id": "steady", "scenarios": ["steady"]}]
QFILES = {"move": [], "back": [], "steady": [{"id": "steady", "ok": True, "why": [], "run": "r1"}],
          "flaky-one": [{"id": "flaky-one", "ok": False, "why": ["no label accepted"], "run": "r2", "class": "engine", "attempts": 3}]}
QJOBS = {"move": "success", "play": "failure", "back": "success"}
QUARANTINE = [{"id": "flaky-one", "issue": 1190, "since": "2026-12-10", "until": "2026-12-16"}]
QPLAN = dict(lane.plan({"last": "7.10.0", "next": "7.10.1", "bump": "patch", "pending": True}, ["fix(autopilot): a stuck draft goes on (#600)"]), sha="p1")


def test_c4_a_quarantined_failure_releases_and_the_summary_names_it(tmp_path, monkeypatch, capsys):
    import datetime
    rows = scen.merge(QGROUPS, QFILES, QJOBS, quarantine=QUARANTINE, today=datetime.date(2026, 12, 14))
    row = next(r for r in rows if r["id"] == "flaky-one")
    assert (row["ok"], row.get("quarantined"), row.get("until"), row.get("issue")) == (False, True, "2026-12-16", 1190)
    assert lane.decide(QPLAN, rows)["do"] == "release"
    line = lane.quarantined_line(rows)
    assert line == "Quarantined: `flaky-one` (until 2026-12-16, #1190): no label accepted"
    # act writes it to the lane's summary and as a warning (a plan with
    # nothing to release, so no gh nor git runs).
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"release": False, "why": "nothing releasable"}))
    results = tmp_path / "results.md"
    results.write_text(f"<!-- dx-scenarios {json.dumps(rows)} -->\n")
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    assert lane.main(["act", "--plan", str(plan), "--results", str(results), "--repo", "O/.github"]) == 0
    out = capsys.readouterr()
    assert json.loads(out.out)["quarantined"] == line
    assert line in summary.read_text() and f"::warning::{line}" in out.err


def test_c4_past_its_until_the_failure_is_filed():
    import datetime
    rows = scen.merge(QGROUPS, QFILES, QJOBS, quarantine=QUARANTINE, today=datetime.date(2026, 12, 17))
    row = next(r for r in rows if r["id"] == "flaky-one")
    assert row["ok"] is False and "quarantined" not in row
    d = lane.decide(QPLAN, rows)
    assert d["do"] == "bug" and [f["scenario"] for f in d["filings"]] == ["flaky-one"]
    assert lane.quarantined_line(rows) == ""
    # Before its since, too.
    rows = scen.merge(QGROUPS, QFILES, QJOBS, quarantine=QUARANTINE, today=datetime.date(2026, 12, 9))
    assert lane.decide(QPLAN, rows)["do"] == "bug"


def test_c4_merge_dir_and_the_cli_read_the_quarantine(tmp_path):
    import datetime
    for name, got in QFILES.items():
        d = tmp_path / f"scenarios-{name}"
        d.mkdir()
        scen.write_results(got, str(d / "results.md"), echo=False)
    rows = scen.merge_dir(str(tmp_path), QGROUPS, QJOBS, quarantine=QUARANTINE, today=datetime.date(2026, 12, 14))
    assert next(r for r in rows if r["id"] == "flaky-one").get("quarantined") is True
