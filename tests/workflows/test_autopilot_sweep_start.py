"""The hourly sweep starts an accepted issue whose start was missed (#1002
C3, C4). An accepted issue the autopilot holds (nobody claimed it), with no
run queued or in progress, no open pull request and no stop waiting on a
person, gets dilux-bot's `autopilot:continue` (a continue with no pull
request is a start, and opens the draft when the Spec is there):
`swept_start` and `swept_tries` go on its board first, and it is asked
again after a backoff, three times at most (#1438 C3,
test_missed_start_backoff.py). One
whose autopilot pull request a person closed unmerged is left (the
maintainer's answer on #1003: the sweep recovers a missed start, never
undoes a decision). next-step (scripts/autopilot.py) is the one judge of
the issue's next phase; `sweep start` adds what only the sweep knows."""
import json
from pathlib import Path
from unittest import mock

try:
    import steps  # tests/workflows/steps.py: it runs a workflow's step with stubs
except ModuleNotFoundError:  # pragma: no cover
    steps = mock.Mock(**{f"{n}.side_effect": AssertionError("tests/workflows/steps.py is missing") for n in ("run", "step")})

import importlib.util

ROOT = Path(__file__).resolve().parents[2]
REAL = str(ROOT / "scripts" / "autopilot.py")


def load():
    spec = importlib.util.spec_from_file_location("autopilot_1002_sweep", REAL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


autopilot = load()

# The central scripts stood in, but for next-step and `sweep start`, which
# are the real ones: each call is logged; the board, the hold, the seal, the
# runs come from the environment the test sets.
CENTRAL = """import json, os, runpy, sys
cmd = sys.argv[1:]
open(os.path.join(os.environ["RUNNER_TEMP"], "central.log"), "a").write(os.path.basename(sys.argv[0]) + " " + " ".join(cmd) + "\\n")
open(os.environ["DX_CALLS"], "a").write(json.dumps([os.path.basename(sys.argv[0])] + cmd) + "\\n")
board = json.loads(os.environ.get("FAKE_BOARD") or "{}")
if cmd[:1] in (["next-step"], ["swept-comment"], ["continue-held"]) or cmd[:2] == ["sweep", "start"]:
    sys.argv = [REAL] + cmd
    runpy.run_path(REAL, run_name="__main__")
elif cmd[:1] == ["candidates"]:
    # #1438: the candidates of acceptance; FAKE_SHORT, a search gave less.
    print("o/r 9")
    sys.exit(3 if os.environ.get("FAKE_SHORT") else 0)
elif cmd[:1] == ["continue-stale"]:
    # #1438 C4: FAKE_STALE, its continue waited an hour with no run.
    if os.environ.get("FAKE_STALE"):
        print("its continue waited 61 minutes with no run"); sys.exit(0)
    print("its continue is 5 minutes old"); sys.exit(1)
elif cmd[:1] == ["accepted"]:
    # #1438: the one predicate; FAKE_UNACCEPTED, nothing accepts it.
    if os.environ.get("FAKE_UNACCEPTED"):
        print("#9: not accepted: no person accepted it"); sys.exit(1)
    print("#9: accepted under the lane human-issue")
elif cmd[:2] == ["state", "get"]:
    if os.environ.get("FAKE_BOARD_FAILS"):
        sys.exit(1)
    print(json.dumps(board if len(cmd) == 2 else board.get(cmd[2])))
elif cmd[:2] == ["state", "set"]:
    pass
elif cmd[:1] == ["lane"]:
    print("human-issue")
elif cmd[:1] == ["holder"]:
    held = os.environ.get("FAKE_HOLDER", "")
    print(held or "nobody holds it")
    sys.exit(1 if held else 0)
elif cmd[:1] == ["verify-prd"]:
    print("match")
elif cmd[:1] == ["may-start"]:
    # The real start's inputs (#1003, round 3): the kill switch, the
    # repository's autonomy.yml and, for a Bug, its review policy.
    seen = {k: os.environ.get(k) for k in ("DX_AUTOPILOT", "REPO_AUTONOMY", "ISSUE_TYPE", "REPO_POLICY")}
    for k in ("REPO_AUTONOMY", "REPO_POLICY"):
        seen[k + "_TEXT"] = open(seen[k]).read() if seen[k] and os.path.exists(seen[k]) else None
    open(os.path.join(os.environ["RUNNER_TEMP"], "may-start.json"), "a").write(json.dumps(seen) + "\\n")
    if seen["DX_AUTOPILOT"] == "off":
        print("the organisation's DX_AUTOPILOT is off"); sys.exit(1)
    if "autopilot: off" in (seen["REPO_AUTONOMY_TEXT"] or ""):
        print("the repository turned the autopilot off"); sys.exit(1)
    if seen["ISSUE_TYPE"] == "Bug" and "reproduce:" not in (seen["REPO_POLICY_TEXT"] or ""):
        print("a bug needs a way to reproduce it"); sys.exit(2)
    print("ready")
elif cmd[:1] == ["blockers"]:
    # #1347: nothing it depends on is open.
    print(os.environ.get("FAKE_BLOCKERS", "[]"))
elif cmd[:1] == ["migrate"]:
    # #1363 C9: GitHub refuses the link the mark asks for.
    sys.exit(2 if os.environ.get("FAKE_MIGRATE_FAILS") else 0)
elif cmd[:1] == ["guard"]:
    pass
elif cmd[:1] == ["taken"]:
    sys.exit(0)
elif cmd[:1] == ["runs-busy"]:
    if os.environ.get("FAKE_RUNS_FAIL"):
        sys.exit(1)
    print(os.environ.get("FAKE_RUNS", ""), end="")
"""

PRD = "### Problem\n\nx\n\n### Scope\n\n- y\n\n### Spec: approach\n\nz\n"


def sweep(tmp_path, labels=("accepted",), closed="[]", **env):
    """The sweep's missed-start step on o/r#9, an accepted issue with its
    Spec; CLOSED is `gh pr list --state all --label autopilot`'s JSON for o/r."""
    files = {".dx-central/scripts/autopilot.py": f"REAL = {REAL!r}\n" + CENTRAL,
             ".dx-central/scripts/receipts.py": f"REAL = {REAL!r}\n" + CENTRAL}
    tmp_path.mkdir(parents=True, exist_ok=True)
    if "G1" in env:
        # Its G1 comment (#1347's marks in it), read by depends.py migrate.
        files[".dx-central/scripts/depends.py"] = f"REAL = {REAL!r}\n" + CENTRAL
        (tmp_path / "g1.json").write_text(json.dumps({"id": 99, "body": env.pop("G1")}))
    issue = {"body": PRD, "labels": [{"name": l} for l in labels]}
    (tmp_path / "issue.json").write_text(json.dumps(issue))
    (tmp_path / "closed.json").write_text(closed)
    (tmp_path / "autonomy.yml").write_text(env.pop("AUTONOMY", "lanes: {}\n"))
    (tmp_path / "policy.yml").write_text(env.pop("POLICY", "risk: {}\n"))
    gh = ('case "$*" in\n'
          '  "search issues"*"--label accepted "*) echo "o/r 9" ;;\n'
          '  "search issues"*) ;;\n'
          f'  "issue view 9"*) cat {tmp_path / "issue.json"} ;;\n'
          f'  "pr list"*) cat {tmp_path / "closed.json"} ;;\n'
          f'  "api repos/o/r/issues/9 "*) echo {env.pop("ISSUE_TYPE", "Feature")} ;;\n'
          f'  "api repos/o/r/contents/.github/autonomy.yml"*) {env.pop("AUTONOMY_READ", "cat " + str(tmp_path / "autonomy.yml"))} ;;\n'
          f'  "api repos/o/r/contents/.github/review-policy.yml"*) {env.pop("POLICY_READ", "cat " + str(tmp_path / "policy.yml"))} ;;\n'
          f'  "api -X GET search/issues"*"label:\\"accepted\\""*) echo {env.pop("TOTAL", "1")} ;;\n'
          '  "api -X GET search/issues"*) echo 0 ;;\n'
          f'  "api repos/o/r/issues/9/comments"*) cat {tmp_path / "g1.json"} ;;\n'
          "esac\n")
    s = steps.step("autopilot-sweep.yml", "Start a missed one", job="sweep")
    ran = steps.run(s, tmp_path, central=False, files=files, stubs={"gh": gh, "sleep": ""},
                    env=dict({"REPO": "o/r", "OWNER": "o", "GH_TOKEN": "t"}, **env))
    log = (ran.temp / "central.log").read_text().splitlines() if (ran.temp / "central.log").exists() else []
    return ran, log


def continued(ran):
    """The continues the sweep asked: the adds of the label (#1530: each one
    follows its remove, checked by test_sweep_continue_fires.py)."""
    return [c for c in ran.of("gh") if c[:2] == ["issue", "edit"] and "--add-label" in c and "autopilot:continue" in c]


def marked(log):
    return [c for c in log if c.startswith("receipts.py state set swept_start=") and c != "receipts.py state set swept_start="]


def test_a_missed_start_is_started_once(tmp_path):
    ran, log = sweep(tmp_path)
    assert ran.code == 0, ran.stdout + ran.stderr
    assert continued(ran) == [["issue", "edit", "9", "--repo", "o/r", "--add-label", "autopilot:continue"]], ran.stdout
    assert len(marked(log)) == 1
    # The key goes on before the label, which comes off first and goes on
    # again so GitHub sends its event (#1530).
    order = [c[0] for c in ran.calls if c[:3] == ["receipts.py", "state", "set"] or (c[:3] == ["gh", "issue", "edit"])]
    assert order == ["receipts.py", "gh", "gh"], ran.calls
    edits = [c for c in ran.calls if c[:3] == ["gh", "issue", "edit"]]
    assert "--remove-label" in edits[0] and "--add-label" in edits[1], edits
    assert "o/r#9: a missed start: it starts" in ran.stdout


def test_the_key_on_the_board_starts_it_again_only_after_the_backoff(tmp_path):
    # #1438 C3: one try an hour ago or more starts it again; a recent one
    # waits for the backoff.
    ran, log = sweep(tmp_path, FAKE_BOARD='{"swept_start": "2026-11-26T10:07:00Z"}')
    assert ran.code == 0, ran.stdout + ran.stderr
    assert len(continued(ran)) == 1 and len(marked(log)) == 1, ran.stdout
    import datetime
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    ran, log = sweep(tmp_path / "recent", FAKE_BOARD=json.dumps({"swept_start": now}))
    assert ran.code == 0, ran.stdout + ran.stderr
    assert not continued(ran) and not marked(log), ran.stdout


def test_an_issue_the_predicate_does_not_accept_is_not_started(tmp_path):
    # #1438: a candidate is not an acceptance.
    ran, log = sweep(tmp_path, FAKE_UNACCEPTED="1")
    assert ran.code == 0, ran.stdout + ran.stderr
    assert not continued(ran) and not marked(log), ran.stdout
    assert "o/r#9: not started: #9: not accepted" in ran.stdout


def test_a_run_queued_or_in_progress_or_unreadable_starts_nothing(tmp_path):
    for i, env in enumerate(({"FAKE_RUNS": "4242\n"}, {"FAKE_RUNS_FAIL": "1"})):
        ran, log = sweep(tmp_path / str(i), **env)
        assert ran.code == 0, ran.stdout + ran.stderr
        assert not continued(ran) and not marked(log), (env, ran.stdout)


def test_a_wait_on_the_core_or_the_rate_limit_is_the_sweeps_other_pass(tmp_path):
    for i, board in enumerate(({"core_wait": ["scripts/x.py"]}, {"core_started": "t"}, {"rate_limited": 1})):
        ran, log = sweep(tmp_path / str(i), FAKE_BOARD=json.dumps(board))
        assert not continued(ran) and not marked(log), (board, ran.stdout)


def test_a_core_turn_refused_for_capacity_is_started_once(tmp_path):
    # #2014: its turn on the core came (`core_started`) and its run found no
    # place (`capacity_wait`): the wait is the start's own, so this pass
    # starts it, and the turn stays on the board until its draft opens.
    both = {"core_started": "2026-12-31T05:54:06Z", "capacity_wait": "Waits for capacity: 2 of 2 autopilot runs in use"}
    ran, log = sweep(tmp_path, FAKE_BOARD=json.dumps(both))
    assert ran.code == 0, ran.stdout + ran.stderr
    assert continued(ran) == [["issue", "edit", "9", "--repo", "o/r", "--add-label", "autopilot:continue"]], ran.stdout
    assert len(marked(log)) == 1 and marked(log)[0].endswith(" capacity_wait="), log
    assert not [c for c in log if "core_started" in c], log


def test_a_core_turn_refused_for_capacity_keeps_the_other_holds(tmp_path):
    # #2014: any other pass's key, a lost start already said and a run in
    # progress hold it as before.
    both = {"core_started": "2026-12-31T05:54:06Z", "capacity_wait": "Waits for capacity: 2 of 2 autopilot runs in use"}
    cases = ({"FAKE_BOARD": json.dumps(dict(both, core_wait=5))}, {"FAKE_BOARD": json.dumps(dict(both, rate_limited=1))},
             {"FAKE_BOARD": json.dumps(dict(both, swept_said="2026-12-31T05:54:06Z"))},
             {"FAKE_BOARD": json.dumps(dict(both, capacity_wait=""))}, {"FAKE_BOARD": json.dumps(both), "FAKE_RUNS": "4242\n"})
    for i, case in enumerate(cases):
        ran, log = sweep(tmp_path / str(i), **case)
        assert ran.code == 0, (case, ran.stdout + ran.stderr)
        assert not continued(ran) and not marked(log), (case, ran.stdout)


def test_a_draft_a_person_closed_is_left(tmp_path):
    # The maintainer's answer: a closed autopilot pull request that closes
    # it, unmerged, is a person's decision, not a missed start.
    closed = json.dumps([{"number": 12, "body": "Closes #9.", "state": "CLOSED", "mergedAt": None}])
    ran, log = sweep(tmp_path, closed=closed)
    assert ran.code == 0, ran.stdout + ran.stderr
    assert not continued(ran) and not marked(log), ran.stdout
    # Another issue's, or a merged one's, does not hold it.
    other = json.dumps([{"number": 12, "body": "Closes #90.", "state": "CLOSED", "mergedAt": None},
                        {"number": 13, "body": "Closes #9.", "state": "MERGED", "mergedAt": "2026-11-01T00:00:00Z"}])
    ran, log = sweep(tmp_path / "other", closed=other)
    assert len(continued(ran)) == 1, ran.stdout


def test_an_open_autopilot_draft_is_its_own_flow_s(tmp_path):
    # `taken` leaves the autopilot's own draft out (#696): the sweep reads it.
    ran, log = sweep(tmp_path, closed=json.dumps([{"number": 12, "body": "Closes #9", "state": "OPEN", "mergedAt": None}]))
    assert ran.code == 0, ran.stdout + ran.stderr
    assert not continued(ran) and not marked(log), ran.stdout
    assert "its autopilot pull request is open" in ran.stdout


def test_unreadable_pull_requests_start_nothing(tmp_path):
    ran, log = sweep(tmp_path, closed="boom")
    assert ran.code == 0, ran.stdout + ran.stderr
    assert not continued(ran) and not marked(log), ran.stdout


def test_a_full_list_of_pull_requests_starts_nothing(tmp_path):
    # The list is capped at 2000: a full one may have left out the pull
    # request a person closed, so it fails closed, as an unreadable one.
    full = json.dumps([{"number": 5000 - i, "body": f"Closes #{5000 - i}", "state": "MERGED", "mergedAt": "t"} for i in range(2000)])
    ran, log = sweep(tmp_path, closed=full)
    assert ran.code == 0, ran.stdout + ran.stderr
    assert not continued(ran) and not marked(log), ran.stdout
    assert "could not be read in full" in ran.stdout
    assert ["--limit", "2000"] == next(c for c in ran.of("gh") if c[:2] == ["pr", "list"])[8:10]
    # One short of the cap is the whole list.
    ran, log = sweep(tmp_path / "under", closed=json.dumps(json.loads(full)[:1999]))
    assert len(continued(ran)) == 1, ran.stdout


def test_a_short_issue_search_still_sweeps_and_then_fails(tmp_path):
    ran, log = sweep(tmp_path, FAKE_SHORT="1")
    assert len(continued(ran)) == 1, ran.stdout
    assert ran.code != 0
    assert "could not give every candidate of acceptance" in ran.stdout + ran.stderr


def test_the_closed_pull_requests_are_read_once_per_repository(tmp_path):
    ran, _ = sweep(tmp_path)
    assert len([c for c in ran.of("gh") if c[:2] == ["pr", "list"]]) == 1


def test_a_continue_that_cannot_be_asked_for_takes_the_key_off(tmp_path):
    files = {".dx-central/scripts/autopilot.py": f"REAL = {REAL!r}\n" + CENTRAL,
             ".dx-central/scripts/receipts.py": f"REAL = {REAL!r}\n" + CENTRAL}
    (tmp_path / "issue.json").parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "issue.json").write_text(json.dumps({"body": PRD, "labels": [{"name": "accepted"}]}))
    gh = ('case "$*" in\n'
          '  "search issues"*"--label accepted "*) echo "o/r 9" ;;\n'
          '  "search issues"*) ;;\n'
          f'  "issue view 9"*) cat {tmp_path / "issue.json"} ;;\n'
          '  "pr list"*) echo "[]" ;;\n'
          '  "issue edit"*) exit 1 ;;\n'
          "esac\n")
    s = steps.step("autopilot-sweep.yml", "Start a missed one", job="sweep")
    ran = steps.run(s, tmp_path, central=False, files=files, stubs={"gh": gh}, env={"REPO": "o/r", "OWNER": "o", "GH_TOKEN": "t"})
    log = (ran.temp / "central.log").read_text().splitlines()
    assert ran.code == 1, ran.stdout
    # #1438 C3: the try is taken back, as the board was before it.
    assert "receipts.py state set swept_start=null swept_tries=null" in log, log


def test_sweep_start_is_next_steps_start_and_nothing_else():
    assert hasattr(autopilot, "sweep_start") and hasattr(autopilot, "closed_by_person"), "no sweep_start in scripts/autopilot.py"
    state = {"issue": {"state": "OPEN", "labels": ["accepted"]}, "lane": "human-issue", "may_start": [True, "ready"], "seal": "match", "spec": True}
    step = autopilot.next_step(state)
    assert autopilot.sweep_start(step, {}, ["accepted"], "")[0] == "start"
    assert autopilot.sweep_start(autopilot.next_step(dict(state, spec=False)), {}, ["accepted"], "")[0] == "start"
    # #1438 C3: a try within its backoff waits; three tries are said, once.
    import datetime
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert autopilot.sweep_start(step, {"swept_start": now}, ["accepted"], "")[0] == ""
    assert autopilot.sweep_start(step, {"swept_start": now, "swept_tries": 3}, ["accepted"], "")[0] == "say"
    assert autopilot.sweep_start(step, {}, ["accepted", "autopilot:continue"], "")[0] == ""
    assert autopilot.sweep_start(step, {}, ["accepted"], "4242")[0] == ""
    assert autopilot.sweep_start(step, {}, ["accepted"], "", closed=True)[0] == ""
    pr = [{"number": 3, "state": "OPEN", "author_type": "Bot", "labels": ["autopilot"]}]
    assert autopilot.sweep_start(autopilot.next_step(dict(state, prs=pr)), {}, ["accepted"], "")[0] == ""
    assert autopilot.closed_by_person([{"number": 1, "body": "Fixes #9", "mergedAt": None}], 9) is True
    assert autopilot.closed_by_person([{"number": 1, "body": "Fixes #9", "mergedAt": "2026-11-01T00:00:00Z"}], 9) is False
    assert autopilot.closed_by_person([{"number": 1, "body": "Closes #90", "mergedAt": None}], 9) is False


# #1002 C4: a stop waiting on a person, or a person's hold, is never started.
def test_needs_human_a_claim_or_an_assignee_start_nothing(tmp_path):
    cases = ({"labels": ("accepted", "needs-human")}, {"labels": ("accepted", "claimed")},
             {"FAKE_HOLDER": "a person claimed it (`claimed`)"}, {"FAKE_HOLDER": "it is assigned to @alice"},
             {"labels": ("accepted", "autopilot:waiting")}, {"FAKE_BOARD": '{"asked": "2026-11-26T10:00:00Z"}'})
    for i, case in enumerate(cases):
        ran, log = sweep(tmp_path / str(i), **case)
        assert ran.code == 0, ran.stdout + ran.stderr
        assert not continued(ran) and not marked(log), (case, ran.stdout)
        assert "o/r#9: not started" in ran.stdout, (case, ran.stdout)


def test_sweep_start_says_no_to_a_person_s_stop_or_hold():
    state = {"issue": {"state": "OPEN", "labels": ["accepted"]}, "lane": "human-issue", "may_start": [True, "ready"], "seal": "match", "spec": True}
    for labels in (["accepted", "needs-human"], ["accepted", "claimed"]):
        step = autopilot.next_step(dict(state, issue={"state": "OPEN", "labels": labels}))
        assert autopilot.sweep_start(step, {}, labels, "")[0] == "", labels
    step = autopilot.next_step(dict(state, issue={"state": "OPEN", "labels": ["accepted"], "assignees": ["alice"]}))
    assert autopilot.sweep_start(step, {}, ["accepted"], "")[0] == ""


def test_the_missed_start_step_passes_shellcheck():
    # `a && b || c` is shellcheck's SC2015, which fails actionlint (#1003,
    # round 1): the read of the pull requests is an if, not a chain.
    import shutil, subprocess
    import pytest
    if not shutil.which("shellcheck"):
        pytest.skip("no shellcheck")
    script = steps.expand(steps.step("autopilot-sweep.yml", "Start a missed one", job="sweep")["run"], {})
    # The ones actionlint leaves out of its shellcheck run.
    checked = subprocess.run(["shellcheck", "-s", "bash", "-e", "SC1091,SC2194,SC2050,SC2154,SC2157", "-"],
                             input=script, capture_output=True, text=True)
    assert checked.returncode == 0, checked.stdout


# #1003, round 3: the sweep's may-start sees what the real start's sees
# (autopilot.yml "May it start"), so an issue the real start refuses gets
# no `swept_start` and no label, and is started once the refusal lifts.
def test_may_start_gets_the_real_start_s_inputs(tmp_path):
    ran, log = sweep(tmp_path, AUTONOMY="lanes: {x: 1}\n", POLICY="ways: y\n", DX_AUTOPILOT="on")
    assert len(continued(ran)) == 1, ran.stdout + ran.stderr
    seen = json.loads((ran.temp / "may-start.json").read_text().splitlines()[0])
    assert seen["DX_AUTOPILOT"] == "on"
    assert seen["REPO_AUTONOMY_TEXT"] == "lanes: {x: 1}\n"
    assert seen["REPO_POLICY_TEXT"] == "ways: y\n"
    assert seen["ISSUE_TYPE"] == "Feature"


def test_what_the_real_start_refuses_is_not_swept(tmp_path):
    cases = ({"DX_AUTOPILOT": "off"}, {"AUTONOMY": "autopilot: off\n"}, {"ISSUE_TYPE": "Bug"})
    for i, case in enumerate(cases):
        ran, log = sweep(tmp_path / str(i), **case)
        assert ran.code == 0, (case, ran.stdout + ran.stderr)
        assert not continued(ran) and not marked(log), (case, ran.stdout)
    # A Bug in a repository that declares a way starts.
    ran, log = sweep(tmp_path / "way", ISSUE_TYPE="Bug", POLICY="reproduce: wp\n")
    assert len(continued(ran)) == 1, ran.stdout


def test_a_repository_s_policy_that_cannot_be_read_starts_nothing(tmp_path):
    # None is none (404); any other failure fails closed.
    for i, read in enumerate(("AUTONOMY_READ", "POLICY_READ")):
        ran, log = sweep(tmp_path / str(i), **{read: "echo 'HTTP 500' >&2; exit 1"})
        assert ran.code == 0, ran.stdout + ran.stderr
        assert not continued(ran) and not marked(log), (read, ran.stdout)
        assert "could not be read" in ran.stdout
    ran, log = sweep(tmp_path / "none", AUTONOMY_READ="echo 'HTTP 404' >&2; exit 1", POLICY_READ="echo 'HTTP 404' >&2; exit 1")
    assert len(continued(ran)) == 1, ran.stdout
    # An issue whose type cannot be read is not started either.
    ran, log = sweep(tmp_path / "type", ISSUE_TYPE="x; exit 1")
    assert not continued(ran) and not marked(log), ran.stdout


def test_the_step_reads_the_organisation_s_kill_switch():
    env = steps.step("autopilot-sweep.yml", "Start a missed one", job="sweep").get("env") or {}
    assert env.get("DX_AUTOPILOT") == "${{ vars.DX_AUTOPILOT }}", env


def test_a_stale_dependency_wait_comes_off_once_nothing_blocks_it(tmp_path):
    """#1347: a `dependency` key left on the board (its link removed, its
    blocker closed as not planned, `unblock` failed) is cleared by the sweep
    once no blocker is open, and the issue starts; an open one keeps it."""
    ran, log = sweep(tmp_path / "none", FAKE_BOARD='{"dependency": "#7"}')
    assert ran.code == 0, ran.stdout + ran.stderr
    assert "receipts.py state set dependency=" in log, log
    assert continued(ran), ran.stdout
    ran, log = sweep(tmp_path / "open", FAKE_BOARD='{"dependency": "#7"}', FAKE_BLOCKERS="[7]")
    assert ran.code == 0, ran.stdout + ran.stderr
    assert "receipts.py state set dependency=" not in log and not continued(ran), log
    ran, log = sweep(tmp_path / "unset")
    assert "receipts.py state set dependency=" not in log, log


def test_a_mark_that_cannot_become_the_relation_starts_nothing(tmp_path):
    """The review of #1394 (#1363 C9): nothing reads #1347's marks but the
    migration. When it fails (GitHub refuses the link), the issue is not
    started; the next sweep tries again. When it works, the start goes on."""
    g1 = "<!-- dx-g1 -->\n<!-- dx-depends: #7 -->\n**Issue complete (G1):** it depends on #7.\n"
    ran, log = sweep(tmp_path / "refused", G1=g1, FAKE_MIGRATE_FAILS="1")
    assert ran.code == 0, ran.stdout + ran.stderr
    assert "depends.py migrate" in log
    assert continued(ran) == [] and not marked(log), ran.stdout
    assert "its #1347 marks could not be written as its relation; it is not started" in ran.stdout
    ran, log = sweep(tmp_path / "linked", G1=g1)
    assert ran.code == 0, ran.stdout + ran.stderr
    assert "depends.py migrate" in log and len(continued(ran)) == 1
