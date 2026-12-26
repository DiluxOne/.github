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


def test_c2_the_real_files_quarantine_is_empty_or_well_formed():
    conf = real_conf()
    assert isinstance(conf.get("quarantine"), list)
    assert quarantined_problems(conf["scenarios"], conf["quarantine"]) == []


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


# C5, C6: planning from the merge queue's run.

HEAD = "a" * 40
OLD = "b" * 40


def git_main(shas):
    """A fake `run` whose main is each of `shas` in turn (the last one
    after), with the lane's runs `runs`; the calls it saw."""
    calls, at = [], [0]

    def run(*argv, input=None):
        calls.append(argv)
        if argv[:1] == ("git",) and "rev-parse" in argv:
            sha = shas[min(at[0], len(shas) - 1)]
            at[0] += 1
            return sha + "\n"
        if argv[:3] == ("gh", "run", "list"):
            return json.dumps(run.runs)
        return ""
    run.runs = []
    return run, calls


def test_c5_a_merge_group_run_of_mains_commit_plans_it_without_waiting_for_the_push_run():
    assert lane.planned("merge_group", HEAD, HEAD, [])["mode"] == "plan"
    assert lane.planned("merge_group", HEAD, OLD, [])["mode"] == "wait"
    run, calls = git_main([OLD, HEAD])
    slept = []
    d = lane.plan_target("merge_group", HEAD, "O/.github", run=run, sleep=slept.append)
    assert (d["mode"], d["sha"]) == ("plan", HEAD)
    assert slept == [30]
    # It never reads the lane's runs: no push run is waited for.
    assert not [c for c in calls if c[:3] == ("gh", "run", "list")]


def test_c5_a_merge_group_run_of_another_commit_plans_nothing_after_five_minutes():
    run, _ = git_main([OLD])
    slept = []
    d = lane.plan_target("merge_group", HEAD, "O/.github", run=run, sleep=slept.append)
    assert d["mode"] == "none" and "5 minutes" in d["why"]
    assert sum(slept) == 5 * 60 and set(slept) == {30}


def sibling(status, conclusion, sha=HEAD, event="merge_group", rid=7):
    return {"displayTitle": f"Release lane: {event} {sha}", "status": status, "conclusion": conclusion, "databaseId": rid,
            "url": f"https://github.com/O/.github/actions/runs/{rid}"}


def test_c6_a_push_run_plans_nothing_while_its_merge_group_lane_runs_or_succeeded():
    for s in (sibling("in_progress", ""), sibling("queued", ""), sibling("completed", "success")):
        d = lane.planned("push", HEAD, HEAD, [s])
        assert d["mode"] == "none" and "actions/runs/7" in d["why"], s
    run, _ = git_main([HEAD])
    run.runs = [sibling("in_progress", ""), sibling("in_progress", "", event="push", rid=8)]
    assert lane.plan_target("push", HEAD, "O/.github", run=run, sleep=lambda s: None, run_id="8")["mode"] == "none"


def test_c6_a_push_run_plans_when_its_merge_group_lane_failed_or_there_is_none():
    for s in ([sibling("completed", "failure")], [sibling("completed", "cancelled")], [], [sibling("in_progress", "", sha=OLD)]):
        assert lane.planned("push", HEAD, HEAD, s)["mode"] == "plan", s
    run, _ = git_main([HEAD])
    run.runs = [sibling("completed", "failure")]
    d = lane.plan_target("push", HEAD, "O/.github", run=run, sleep=lambda s: None, run_id="8")
    assert (d["mode"], d["sha"]) == ("plan", HEAD)
    # Main past the push run's commit: its own run plans it, as before.
    assert lane.planned("push", HEAD, OLD, [])["mode"] == "none"
    # A dispatch plans main, as before.
    assert lane.planned("", "", HEAD, [])["mode"] == "plan"


def test_c5_c6_the_lane_runs_on_the_merge_queues_run_and_names_its_sibling():
    import yaml
    wf = yaml.safe_load((ROOT / ".github/workflows/release-lane.yml").read_text(encoding="utf-8"))
    on = wf.get("on") or wf.get(True)
    assert set(on["workflow_run"]["branches"]) == {"main", "gh-readonly-queue/main/**"}
    assert "workflow_run.event || 'dispatch'" in wf["run-name"] and "workflow_run.head_sha || github.sha" in wf["run-name"]
    plan = wf["jobs"]["plan"]
    assert "merge_group" in plan["if"] and plan["permissions"].get("actions") == "read"
    step = next(s for s in plan["steps"] if s.get("id") == "plan")
    assert "--event" in step["run"] and "--head-sha" in step["run"]


# C7, C8, C9: `previous` from the tags, the lease, the watch's check.

PLAN74 = dict(lane.plan({"last": "7.4.0", "next": "7.5.0", "bump": "minor", "pending": True}, ["feat: a greeting (#601)"]), sha="p1")


def release_run(v7="c73", points=("v7.3.0", "v7.2.9", "v7-next"), watches=(), lease_refused=False):
    """A fake run for release(): main at the planned commit p1, a release
    pull request that merges as abc123 onto p1, `v7` at `v7`'s commit with
    the tags `points` there, release-watch.yml's runs `watches`, and a push
    of `v7` that a lease refuses when `lease_refused`."""
    fake = lane.Fake()

    def view(argv):
        if fake.has("gh", "pr", "merge"):
            return json.dumps({"mergedAt": "2026-12-14T10:00:00Z", "mergeCommit": {"oid": "abc123"}, "state": "MERGED", "headRefOid": "h1"})
        return json.dumps({"mergedAt": None, "state": "OPEN", "headRefOid": "h1", "mergeStateStatus": "CLEAN",
                           "statusCheckRollup": [{"name": "ci", "status": "COMPLETED"}]})

    def release_view(argv):
        raise RuntimeError("release not found")

    def push(argv):
        if lease_refused and any(str(a).startswith("--force-with-lease") for a in argv):
            raise RuntimeError("! [rejected] v7 (stale info)")
        return ""
    fake.answers = {"rev-parse origin/main": "p1\n", "rev-parse abc123^": "p1\n",
                    "rev-parse --verify -q refs/tags/v7^{commit}": f"{v7}\n",
                    "tag --points-at": "\n".join(points) + "\n",
                    "gh run list": json.dumps(list(watches)),
                    "gh pr list": "[]",
                    "gh pr create": "https://github.com/O/.github/pull/700\n",
                    "gh pr view": view, "gh pr checks": json.dumps([{"name": "ci", "bucket": "pass"}]),
                    "diff --name-only": "CHANGELOG.md\n", "push": push,
                    "changelog.py build": "# Changelog\n", "changelog.py notes": "notes\n", "gh release view": release_view}
    return fake


def test_c7_previous_is_the_version_tag_at_v7_not_the_last_tag(tmp_path):
    fake = release_run()
    out = lane.release(PLAN74, "O/.github", run=fake, sleep=lambda s: None, minutes=1, root=str(tmp_path))
    assert PLAN74["previous"] == "v7.4.0"
    assert (out["version"], out["previous"]) == ("v7.5.0", "v7.3.0")
    # With no v7 (or no version tag at it), the plan's.
    fake = release_run(points=())
    assert lane.release(PLAN74, "O/.github", run=fake, sleep=lambda s: None, minutes=1, root=str(tmp_path))["previous"] == "v7.4.0"


def watch_run(v7="c75", points=("v7.5.0",), refused=True):
    """A fake run for the watch's rollback of v7.4.0 (at c74): `v7` at
    `v7`'s commit with the tags `points` there, and a push of `v7` that its
    lease refuses when `refused`."""
    def push(argv):
        if refused and any(str(a).startswith("--force-with-lease") for a in argv):
            raise RuntimeError("! [rejected] v7 -> v7 (stale info)")
        return ""
    return lane.Fake({"rev-parse --verify -q refs/tags/v7.4.0^{commit}": "c74\n", "rev-parse --verify -q refs/tags/v7^{commit}": f"{v7}\n",
                      "tag --points-at": "\n".join(points) + "\n", "push": push, "gh release view": json.dumps({"body": "notes"})})


def test_c8_a_rollback_after_a_later_release_moved_v7_leaves_it_and_says_why(tmp_path):
    p = {"version": "v7.4.0", "previous": "v7.3.0", "major": "v7"}
    link = "https://github.com/O/a/actions/runs/2"
    fake = watch_run()
    assert lane.rollback(p, {"html_url": link}, "O/.github", run=fake, root=str(tmp_path)) is False
    pushes = [c for c in fake.calls if "push" in c]
    assert pushes and all("--force-with-lease=refs/tags/v7:c74" in c for c in pushes)
    why = f"`v7` stays at v7.5.0: a later release moved it before this failure was found ({link})"
    edit = [c for c in fake.calls if c[:3] == ("gh", "release", "edit")]
    assert edit and why in " ".join(edit[0]) and "moved back" not in " ".join(edit[0])
    bug = [c for c in fake.calls if c[:3] == ("gh", "api", "repos/O/.github/issues")]
    assert bug and why in " ".join(bug[0])


def test_c8_a_rollback_while_v7_is_still_the_watched_release_moves_it_back(tmp_path):
    p = {"version": "v7.4.0", "previous": "v7.3.0", "major": "v7"}
    fake = watch_run(v7="c74", points=("v7.4.0",), refused=False)
    assert lane.rollback(p, {"html_url": "https://github.com/O/a/actions/runs/2"}, "O/.github", run=fake, root=str(tmp_path)) is True
    assert fake.has("git", "-C", str(tmp_path), "tag", "-f", "v7", "v7.3.0^{commit}")
    assert fake.has("git", "-C", str(tmp_path), "push", "--force-with-lease=refs/tags/v7:c74", "origin", "refs/tags/v7")
    edit = [c for c in fake.calls if c[:3] == ("gh", "release", "edit")]
    assert edit and "moved back to v7.3.0" in " ".join(edit[0])


def test_c8_a_release_whose_lease_is_refused_says_v7_did_not_move(tmp_path):
    fake = release_run(lease_refused=True)
    out = lane.release(PLAN74, "O/.github", run=fake, sleep=lambda s: None, minutes=1, root=str(tmp_path))
    assert "did not move" in out.get("error", "") and not out.get("moved_at")
    assert fake.has("git", "-C", str(tmp_path), "push", "--force-with-lease=refs/tags/v7:c73", "origin", "refs/tags/v7")


def test_c9_a_running_watch_holds_the_move_and_says_why(tmp_path):
    for status in ("in_progress", "queued", "waiting"):
        fake = release_run(watches=[{"status": status, "conclusion": "", "databaseId": 9, "url": "https://github.com/O/.github/actions/runs/9"}])
        out = lane.release(PLAN74, "O/.github", run=fake, sleep=lambda s: None, minutes=1, root=str(tmp_path))
        assert out["do"] == "none" and "a watch of the last release is running (https://github.com/O/.github/actions/runs/9)" in out["why"]
        assert "v7 moves after it" in out["why"] and "the next lane releases this commit" in out["why"]
        listed = [c for c in fake.calls if c[:3] == ("gh", "run", "list")]
        assert listed and "release-watch.yml" in listed[0]
        assert not [c for c in fake.calls if "push" in c or c[:3] in (("gh", "pr", "create"), ("gh", "pr", "merge"))]
        assert not [c for c in fake.calls if c[1:2] and str(c[1]).endswith("api-commit.py")]
    # A finished watch holds nothing.
    fake = release_run(watches=[{"status": "completed", "conclusion": "success", "databaseId": 9, "url": "u"}])
    assert lane.release(PLAN74, "O/.github", run=fake, sleep=lambda s: None, minutes=1, root=str(tmp_path)).get("moved_at")


# C10: the watch in a workflow of its own.

def test_c10_check_workflow_holds_the_lane_and_the_watch():
    seen = []
    lane.check_workflow(lambda name, got, want=True: seen.append((name, got == want)))
    failed = [name for name, ok in seen if not ok]
    assert seen and failed == []
    names = " ".join(name for name, _ in seen)
    for part in ("no `watch` job", "release-lane-move", "lane-release", "workflow_dispatch"):
        assert part in names, part


def test_c10_the_real_files_have_no_watch_in_the_lane_and_share_the_group():
    import yaml
    lane_wf = yaml.safe_load((ROOT / ".github/workflows/release-lane.yml").read_text(encoding="utf-8"))
    watch_wf = yaml.safe_load((ROOT / ".github/workflows/release-watch.yml").read_text(encoding="utf-8"))
    assert "watch" not in lane_wf["jobs"]
    group = {"group": "release-lane-move", "cancel-in-progress": False}
    assert lane_wf["jobs"]["act"]["concurrency"] == group
    assert watch_wf["jobs"]["watch"]["concurrency"] == group
    on = watch_wf.get("on") or watch_wf.get(True)
    assert "workflow_dispatch" not in on and on["workflow_run"]["workflows"] == ["Release lane"]
    text = (ROOT / ".github/workflows/release-watch.yml").read_text(encoding="utf-8")
    assert "--previous" not in text and "inputs." not in text
    steps = watch_wf["jobs"]["watch"]["steps"]
    dl = [s for s in steps if "download-artifact" in str(s.get("uses"))]
    assert dl and dl[0]["with"]["name"] == "lane-release" and "workflow_run.id" in str(dl[0]["with"]["run-id"])
    assert any("--release" in str(s.get("run")) for s in steps)


def test_c10_check_workflow_fails_a_lane_with_a_watch_job_or_a_watch_with_previous(tmp_path):
    import yaml
    lane_wf = yaml.safe_load((ROOT / ".github/workflows/release-lane.yml").read_text(encoding="utf-8"))
    watch_text = (ROOT / ".github/workflows/release-watch.yml").read_text(encoding="utf-8")
    bad_lane = tmp_path / "lane.yml"
    lane_wf["jobs"]["watch"] = {"runs-on": "ubuntu-latest", "steps": []}
    bad_lane.write_text(yaml.safe_dump(lane_wf))
    bad_watch = tmp_path / "watch.yml"
    bad_watch.write_text(watch_text.replace("--release ", "--previous \"$P\" --release ").replace("on:\n", "on:\n  workflow_dispatch:\n", 1))
    seen = []
    lane.check_workflow(lambda name, got, want=True: seen.append((name, got == want)), str(bad_lane), str(bad_watch))
    failed = " ".join(name for name, ok in seen if not ok)
    assert "no `watch` job" in failed and "--previous" in failed and "workflow_dispatch" in failed


def test_c10_the_watch_reads_its_release_from_the_artifact(tmp_path):
    good = {"version": "v7.4.0", "previous": "v7.3.0", "major": "v7", "moved_at": "2026-12-14T10:00:00Z"}
    assert lane.watched_release(good) == good
    for wrong in (dict(good, version="7.4.0"), dict(good, previous="v6.9.0"), dict(good, previous="latest"), dict(good, major="v8"), dict(good, moved_at="")):
        try:
            lane.watched_release(wrong)
            raised = False
        except ValueError:
            raised = True
        assert raised, wrong


def test_c10_the_watch_takes_a_lane_the_merge_queue_started():
    # A workflow_run run carries the head branch of the run that started it:
    # the lane planned from the merge queue is on gh-readonly-queue/main/...
    run = {"event": "workflow_run", "head_branch": "gh-readonly-queue/main/pr-9-abc", "head_repository": {"full_name": "O/.github"}}
    assert lane.lane_run_watched(run, "O/.github")
    assert lane.lane_run_watched(dict(run, head_branch="main"), "O/.github")
    assert not lane.lane_run_watched(dict(run, event="workflow_dispatch"), "O/.github")
    assert not lane.lane_run_watched(dict(run, head_branch="feat/1-x"), "O/.github")
    assert not lane.lane_run_watched(dict(run, head_repository={"full_name": "f/.github"}), "O/.github")
    assert scen.main_run(run, "O/.github")
    assert not scen.main_run(dict(run, event="workflow_dispatch"), "O/.github")


def test_c10_check_workflow_fails_a_watch_gated_on_main_alone(tmp_path):
    import yaml
    watch_wf = yaml.safe_load((ROOT / ".github/workflows/release-watch.yml").read_text(encoding="utf-8"))
    watch_wf["jobs"]["watch"]["if"] = ("github.event.workflow_run.head_repository.full_name == github.repository && "
                                       "github.event.workflow_run.head_branch == 'main'")
    bad_watch = tmp_path / "watch.yml"
    bad_watch.write_text(yaml.safe_dump(watch_wf))
    seen = []
    lane.check_workflow(lambda name, got, want=True: seen.append((name, got == want)), watch_path=str(bad_watch))
    assert [name for name, ok in seen if not ok] == [n for n, _ in seen if "merge queue alone (WATCH_IF)" in n]


# #1181: only a lane run that moved v7 joins release-lane-move.

def _watch_failures(tmp_path, change):
    import yaml
    watch_wf = yaml.safe_load((ROOT / ".github/workflows/release-watch.yml").read_text(encoding="utf-8"))
    change(watch_wf["jobs"])
    bad_watch = tmp_path / "watch.yml"
    bad_watch.write_text(yaml.safe_dump(watch_wf))
    seen = []
    lane.check_workflow(lambda name, got, want=True: seen.append((name, got == want)), watch_path=str(bad_watch))
    return [name for name, ok in seen if not ok]


def test_1181_the_real_watch_gates_the_group_on_its_check():
    import yaml
    jobs = yaml.safe_load((ROOT / ".github/workflows/release-watch.yml").read_text(encoding="utf-8"))["jobs"]
    assert "concurrency" not in jobs["check"] and jobs["watch"]["needs"] == "check"
    assert " ".join(jobs["watch"]["if"].split()).startswith("needs.check.outputs.watch == 'true' && (")
    assert " ".join(jobs["check"]["if"].split()) == lane.WATCH_IF


def test_1181_check_workflow_fails_a_check_in_the_group_or_a_watch_without_it(tmp_path):
    group = {"group": "release-lane-move", "cancel-in-progress": False}
    for change in (lambda j: j["check"].update({"concurrency": group}),
                   lambda j: j["watch"].pop("needs"),
                   lambda j: j["check"].pop("outputs")):
        failed = _watch_failures(tmp_path, change)
        assert failed and all("joins release-lane-move" in n for n in failed), failed


def test_1181_check_workflow_fails_an_unreadable_artifact_list_taken_for_nothing(tmp_path):
    def soft_download(j):
        next(s for s in j["watch"]["steps"] if "download-artifact" in str(s.get("uses")))["continue-on-error"] = True

    def soft_list(j):
        j["check"]["steps"][0]["run"] = j["check"]["steps"][0]["run"].replace("set -euo pipefail", "")

    def gated_download(j):
        next(s for s in j["watch"]["steps"] if "download-artifact" in str(s.get("uses")))["if"] = "always()"
    for change in (soft_download, soft_list, gated_download):
        failed = _watch_failures(tmp_path, change)
        assert failed and all("cannot read fails it" in n for n in failed), failed
