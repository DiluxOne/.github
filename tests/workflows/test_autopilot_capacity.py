"""#1439: work waits its turn on a full runner pool. Eight self-hosted
runners serve every repository: a cap of autopilot runs per repository and
across the organisation holds a start beyond it on the hourly sweep, with
its board line (C1); a check cut by time while the pool is busy runs again
and starts no fix round (C2); an infrastructure failure past its free
rounds is retried once the pool is idle, up to three times, before a person
has it (C3); the caps are settings a repository may lower, never raise
(C4); and an agent's step that timed out under a busy pool is a free run,
retried (C5). The decisions are pure (scripts/autopilot.py), driven here
without GitHub; the readers are driven with a stub for `gh`."""
import datetime
import importlib.util
import json
import os
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SWEEP = ROOT / ".github" / "workflows" / "autopilot-sweep.yml"
AUTOPILOT = ROOT / ".github" / "workflows" / "autopilot.yml"
POLICY = ROOT / "policy" / "autonomy.yml"
CAP = {"per-repo": 2, "org": 6, "busy-queue": 5, "verify-timeout-minutes": 180}
NOW = datetime.datetime(2026, 12, 21, 12, 0, tzinfo=datetime.timezone.utc)


def load():
    spec = importlib.util.spec_from_file_location("autopilot_1439", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def need(mod, *names):
    """The change's names are there: at the base, an assertion that says
    which is missing, never an AttributeError."""
    missing = [n for n in names if not hasattr(mod, n)]
    assert not missing, f"missing: {', '.join(missing)}"


def start_step():
    return {"action": "spec", "as": "start", "why": "accepted, no Spec yet"}


def fake_actions(runs_by_repo):
    """A `read(path)` for autopilot_runs_in_use and queued_jobs: the
    organisation's repositories, each one's runs by status, each run's
    jobs. runs_by_repo: {repo: [{id, status, jobs: [{name, status, labels}]}]}."""
    def read(path):
        if path.startswith("orgs/"):
            return [{"full_name": r, "archived": False} for r in runs_by_repo]
        for repo, runs in runs_by_repo.items():
            if path.startswith(f"repos/{repo}/actions/runs?"):
                status = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query)["status"][0]
                return {"workflow_runs": [{"id": r["id"], "status": r["status"]} for r in runs if r["status"] == status]}
            for r in runs:
                if path.startswith(f"repos/{repo}/actions/runs/{r['id']}/jobs"):
                    return {"jobs": r["jobs"]}
        raise RuntimeError(f"unexpected read {path}")
    return read


def autopilot_run(rid, n, status="in_progress", caller="autopilot-start / "):
    # autopilot.yml is a reusable workflow: in a real run its jobs' names
    # carry the caller's job first (CALLER); "" for a bare name.
    return {"id": rid, "status": status, "jobs": [{"name": f"{caller}Autopilot (start) · may it run · #{n}", "status": "completed", "labels": ["ubuntu-latest"]},
                                                  {"name": f"{caller}Autopilot (start) · the work", "status": "in_progress", "labels": ["diluxone"]}]}


# C1: a repository with 2 autopilot runs in progress and a cap of 2: a third
# issue that would start waits, and its board says why.
def test_c1_third_start_waits_with_its_board_line():
    mod = load()
    need(mod, "capacity_wait", "autopilot_runs_in_use", "CAPACITY_DEFAULTS")
    line = mod.capacity_wait(2, 2, CAP)
    assert line == "Waits for capacity: 2 of 2 autopilot runs in use"
    assert mod.capacity_wait(1, 1, CAP) == ""
    # The organisation's cap holds across repositories.
    assert mod.capacity_wait(0, 6, CAP) == "Waits for capacity: 6 of 6 autopilot runs in use"
    # Runs that cannot be counted wait, as runs-busy does.
    assert mod.capacity_wait(None, 0, CAP).startswith("Waits for capacity:")
    # The sweep's start waits, and says the line; nothing else of its own.
    what, why = mod.sweep_start(start_step(), {}, ["accepted"], now=NOW, capacity=line)
    assert (what, why) == ("wait", line)
    # With a slot free it starts as before.
    assert mod.sweep_start(start_step(), {}, ["accepted"], now=NOW, capacity="")[0] == "start"
    # The wait is no try of the sweep's: the board's `capacity_wait` does
    # not hold it as another pass's wait, and a try spent on a start that
    # waited is no backoff.
    board = {"capacity_wait": line, "swept_start": "2026-12-21T11:30:00Z", "swept_tries": 2}
    assert mod.sweep_start(start_step(), board, ["accepted"], now=NOW, capacity="")[0] == "start"
    assert "capacity_wait" in mod.SWEEP_HELD_KEYS
    # Runs in use: autopilot.yml's runs queued or in progress, by their
    # `may it run` job, in the repository and across the organisation.
    read = fake_actions({"o/a": [autopilot_run(1, 7), autopilot_run(2, 8, "queued"), {"id": 3, "status": "in_progress", "jobs": [{"name": "CI / test", "status": "in_progress", "labels": ["diluxone"]}]}],
                         "o/b": [autopilot_run(4, 9)]})
    assert mod.autopilot_runs_in_use("o/a", read=read) == 2
    assert mod.autopilot_runs_in_use("o/a", read=read, exclude="1") == 1
    assert mod.autopilot_runs_in_use("o", read=read, org=True) == 3
    assert mod.pool_snapshot("o", read=read)[1] == 3
    # A bare name (no caller's job before it) counts too; a name that only
    # ends like one, with no `/ ` before it, does not.
    bare = fake_actions({"o/a": [autopilot_run(1, 7, caller=""), autopilot_run(2, 8, caller="x")]})
    assert mod.autopilot_runs_in_use("o/a", read=bare) == 1


def test_a_core_turn_that_found_no_place_starts_once_one_is_free():
    # #2014: `core_started` beside `capacity_wait` is a start that waits for
    # a place, not a wait of the core's pass.
    mod = load()
    line = mod.capacity_wait(2, 2, CAP)
    both = {"core_started": "2026-12-21T11:30:00Z", "capacity_wait": line}
    assert mod.sweep_start(start_step(), both, ["accepted"], now=NOW, capacity="")[0] == "start"
    # No place yet: it goes on waiting, and a run of it holds it.
    assert mod.sweep_start(start_step(), both, ["accepted"], now=NOW, capacity=line) == ("wait", line)
    assert mod.sweep_start(start_step(), both, ["accepted"], busy="4242", now=NOW)[0] == ""
    # The core's turn alone, or another pass's key beside both, still holds.
    assert mod.sweep_start(start_step(), {"core_started": "2026-12-21T11:30:00Z"}, ["accepted"], now=NOW)[0] == ""
    for key in ("core_wait", "rate_limited", "infra_rerun", "model_limited", "infra_retry"):
        what, why = mod.sweep_start(start_step(), dict(both, **{key: 1}), ["accepted"], now=NOW)
        assert what == "" and f"`{key}`" in why, (key, what, why)


def test_c1_runs_in_use_reads_every_page():
    # A capped read is not taken as complete: a full page of runs, or of a
    # run's jobs, reads the next one.
    mod = load()
    runs = [{"id": i, "status": "in_progress"} for i in range(150)]
    def read(path):
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query)
        page = int(q["page"][0])
        if path.startswith("repos/o/a/actions/runs?"):
            got = runs if q["status"][0] == "in_progress" else []
            return {"workflow_runs": got[(page - 1) * 100:page * 100]}
        rid = int(re.search(r"/runs/(\d+)/jobs", path).group(1))
        if rid == 149:
            jobs = [{"name": f"j{i}", "status": "completed", "labels": []} for i in range(100)]
            jobs.append({"name": "autopilot-fix / Autopilot (fix) · may it run · #8", "status": "completed", "labels": []})
        else:
            jobs = [{"name": "CI / test", "status": "completed", "labels": []}]
        return {"jobs": jobs[(page - 1) * 100:page * 100]}
    assert mod.autopilot_runs_in_use("o/a", read=read) == 1


def test_c1_sweep_and_start_read_the_cap():
    sweep = SWEEP.read_text(encoding="utf-8")
    assert "autopilot.py runs-in-use" in sweep and "capacity_wait=" in sweep
    start = next(s for s in yaml.safe_load(sweep)["jobs"]["sweep"]["steps"] if s.get("name") == "Start a missed one")
    assert start["env"]["ORG_IN_USE"] == "${{ needs.pool.outputs.in-use }}"
    flow = AUTOPILOT.read_text(encoding="utf-8")
    assert "autopilot.py capacity-gate" in flow


def check_run(i, concl="timed_out", log="##[error]The job running on runner r has exceeded the maximum execution time of 30 minutes.", name="unit"):
    return {"id": i, "name": name, "status": "completed", "conclusion": concl, "app": "github-actions", "url": f"u{i}", "log": log}


def queued_job(name, labels=("diluxone",)):
    return {"name": name, "status": "queued", "labels": list(labels)}


# C2: a check cut by time while 10 jobs wait for a runner: the sweep runs it
# again later and starts no fix round.
def test_c2_a_check_cut_by_time_while_the_pool_is_busy_waits():
    mod = load()
    need(mod, "pool_busy", "queued_jobs")
    # The queue: jobs queued for the label `diluxone`, across the
    # organisation's repositories; other labels are not the pool's.
    read = fake_actions({"o/a": [{"id": 1, "status": "queued", "jobs": [queued_job(f"j{i}") for i in range(6)]},
                                 {"id": 2, "status": "in_progress", "jobs": [queued_job("k"), queued_job("hosted", ("ubuntu-latest",)),
                                                                             {"name": "x", "status": "in_progress", "labels": ["diluxone"]}]}],
                         "o/b": [{"id": 3, "status": "queued", "jobs": [queued_job(f"m{i}") for i in range(3)]}]})
    assert mod.queued_jobs("o", read=read) == 10
    assert mod.pool_snapshot("o", read=read) == (10, 0)
    assert mod.pool_busy(10, 5) == (True, "")
    assert mod.pool_busy(5, 5) == (False, "")
    assert mod.pool_busy(None, 5) == (False, "the runner pool's queue could not be read")
    cut = check_run(1)
    steps = mod.head_check_steps(["unit"], [cut], [], pool_busy=True)
    assert [s["step"] for s in steps] == ["wait"]
    # Past its tries all the same: no fix round while the pool is busy.
    three = [check_run(1), check_run(2), check_run(3)]
    assert [s["step"] for s in mod.head_check_steps(["unit"], three, [], pool_busy=True)] == ["wait"]
    assert [s["step"] for s in mod.head_check_steps(["unit"], three, [])] == ["fix"]
    # The sweep's answer from a wait: nothing starts, and it says why.
    what, why = mod.head_steps_step(steps, {"headRefOid": "h"})
    assert what == "" and "runner pool is busy" in why
    # The attempts that waited (`pool_wait` on the pull request's board) are
    # not counted: once the pool frees, it runs again, never a round.
    board = {"pool_wait": {"unit": [1, 2, 3]}}
    assert [s["step"] for s in mod.head_check_steps(["unit"], three, [], board=board)] == ["rerun"]
    # A test that failed is never hidden by the wait.
    failed = check_run(1, log="FAILED tests/test_x.py::test_y")
    assert "wait" not in [s["step"] for s in mod.head_check_steps(["unit"], [failed], [], pool_busy=True)]
    # The wait goes on the pull request's board, by the attempt's id.
    written = []
    mod.head_checks_apply("o/a", 5, "", "h", steps, call=lambda *a: "", board=lambda *a, **k: written.append(k), state={})
    assert written == [{"pool_wait": {"unit": [1]}}]


def test_c2_the_sweep_reads_the_queue_and_keeps_the_wait():
    sweep = SWEEP.read_text(encoding="utf-8")
    jobs = yaml.safe_load(sweep)["jobs"]
    # Read once per sweep, by the `pool` job, for every repository it sweeps.
    assert "autopilot.py pool" in sweep and jobs["pool"]["outputs"]["queued"] == "${{ steps.read.outputs.queued }}"
    step = next(s for s in jobs["sweep"]["steps"] if s.get("name") == "Bring each one in step")
    assert step["env"]["POOL_QUEUED"] == "${{ needs.pool.outputs.queued }}"
    assert '.step == "wait"' in sweep


def stub_engine(mod, monkeypatch, board):
    """gh and the boards of the end, stood in: what it asked GitHub for, and
    what it wrote on the boards."""
    calls, writes = [], []
    monkeypatch.setattr(mod, "gh", lambda *a, **k: calls.append(a) or "")
    monkeypatch.setattr(mod, "set_board", lambda *a, **k: writes.append(k))
    monkeypatch.setattr(mod, "board_state", lambda *a, **k: (dict(board), True))
    monkeypatch.setattr(mod, "refresh_board", lambda *a, **k: None)
    monkeypatch.setattr(mod, "record_stop", lambda *a, **k: None)
    monkeypatch.setenv("GITHUB_RUN_ID", "77")
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    return calls, writes


# C3: free rounds spent on infrastructure failures: once the runner pool is
# idle again, the work is retried with no `needs-human`.
def test_c3_infrastructure_failures_are_retried_once_the_pool_is_idle(monkeypatch):
    mod = load()
    need(mod, "infra_class", "infra_retry_step", "INFRA_RETRIES")
    assert mod.INFRA_RETRIES == 3
    assert mod.infra_class("2026-12-20T10:00:00Z The runner has received a shutdown signal.") == "runner lost"
    assert mod.infra_class("The job running on runner r has exceeded the maximum execution time of 30 minutes.") == "time limit"
    assert mod.infra_class("##[error]The action 'Claude works' has timed out after 120 minutes.") == "step timeout"
    assert mod.infra_class("gh: HTTP 502: Bad Gateway (https://api.github.com/graphql)") == "GitHub 5xx"
    assert mod.infra_class("FAILED tests/test_x.py::test_y - AssertionError") == ""
    waiting = {"infra_retry": {"run": "77", "at": "2026-12-21T10:00:00Z", "why": "runner lost"}, "infra_retries": 1}
    # Idle (0 queued) and an hourly sweep later: retried.
    assert mod.infra_retry_step(waiting, 0, NOW)[0] == "retry"
    # The pool still has jobs queued: it waits.
    assert mod.infra_retry_step(waiting, 3, NOW)[0] == ""
    # Not before the next hourly sweep.
    assert mod.infra_retry_step(dict(waiting, infra_retry=dict(waiting["infra_retry"], at="2026-12-21T11:50:00Z")), 0, NOW)[0] == ""
    # A queue that cannot be read is not busy: retried, and it says so.
    what, why = mod.infra_retry_step(waiting, None, NOW)
    assert what == "retry" and "could not be read" in why
    # Three retries spent: the fourth failure is a person's.
    assert mod.infra_retry_step(dict(waiting, infra_retries=3), 0, NOW)[0] == "stop"
    assert mod.infra_retry_step({}, 0, NOW)[0] == ""
    # The end of a run the infrastructure failed past its two re-runs: no
    # `needs-human` while retries are left; `infra_retry` on the issue's
    # board for the sweep.
    calls, writes = stub_engine(mod, monkeypatch, {"infra_retries": 1})
    mod.infra_end("o/a", 9, ("pr", 5), "stop", "3", "The runner has received a shutdown signal.", "https://github.com/o/a/actions/runs/77")
    assert not any("needs-human" in a for a in calls)
    assert any(isinstance(w.get("infra_retry"), dict) and w["infra_retry"]["run"] == "77" for w in writes)
    # With three retries spent, the stop goes to a person as before.
    calls, writes = stub_engine(mod, monkeypatch, {"infra_retries": 3})
    mod.infra_end("o/a", 9, ("pr", 5), "stop", "3", "The runner has received a shutdown signal.", "https://github.com/o/a/actions/runs/77")
    assert any("needs-human" in a for a in calls)


def test_c3_a_failed_label_add_keeps_the_retry_for_the_next_sweep(monkeypatch):
    """`sweep infra-retry` adds `autopilot:continue` before it spends the
    retry: when the label add fails, the board keeps `infra_retry` and its
    `infra_retries`, so the next sweep tries again (review of #1776)."""
    mod = load()
    board = {"infra_retry": {"run": "77", "at": "2026-12-21T10:00:00Z", "why": "runner lost"}, "infra_retries": 1}
    calls, writes = stub_engine(mod, monkeypatch, board)
    monkeypatch.setattr(mod.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "", ""))
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/a")
    monkeypatch.setenv("NUMBER", "9")
    monkeypatch.setenv("POOL_QUEUED", "0")

    def failing_gh(*a, **k):
        calls.append(a)
        if "--add-label" in a:
            raise RuntimeError("gh: HTTP 502: Bad Gateway")
        return ""
    monkeypatch.setattr(mod, "gh", failing_gh)
    try:
        mod.main(["sweep", "infra-retry"])
    except RuntimeError:
        pass
    assert any("autopilot:continue" in a for a in calls)
    assert writes == [], f"the retry was spent although the label was not added: {writes}"
    # The label added: the retry is spent, after it.
    calls, writes = stub_engine(mod, monkeypatch, board)
    assert mod.main(["sweep", "infra-retry"]) == 0
    assert any("autopilot:continue" in a for a in calls)
    assert writes == [{"infra_retry": None, "infra_retries": 2}]


def test_c3_the_sweep_retries_by_time():
    sweep = SWEEP.read_text(encoding="utf-8")
    assert "autopilot.py sweep infra-retry" in sweep


def load_script(name):
    spec = importlib.util.spec_from_file_location(f"{name.replace('-', '_')}_1439", ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sweep_start_cli(tmp_path, org_policy, repo_policy, in_use):
    """`autopilot.py sweep start` as the sweep runs it, with the
    organisation's policy and the repository's own file on disk."""
    org_file, repo_file = tmp_path / "org.yml", tmp_path / "repo.yml"
    org_file.write_text(yaml.safe_dump(org_policy), encoding="utf-8")
    repo_file.write_text(yaml.safe_dump(repo_policy), encoding="utf-8")
    got = {"step": start_step(), "board": {}, "labels": ["accepted"], "busy": "", "prs": [], "number": 9, "in_use": in_use}
    env = dict(os.environ, ORG_AUTONOMY=str(org_file), REPO_AUTONOMY=str(repo_file), GITHUB_REPOSITORY="o/a")
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "autopilot.py"), "sweep", "start"], input=json.dumps(got),
                       capture_output=True, text=True, env=env, timeout=120)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip().split("\t", 1)


# C4: the cap changed in the settings: the sweep holds the new one.
def test_c4_the_cap_in_the_settings_holds(tmp_path):
    mod = load()
    need(mod, "capacity_of")
    policy = yaml.safe_load(POLICY.read_text(encoding="utf-8"))
    assert policy.get("autopilot-capacity") == {"per-repo": 2, "org": 6, "busy-queue": 5, "verify-timeout-minutes": 180}
    assert mod.capacity_of(policy["autopilot-capacity"]) == (CAP, [])
    # The organisation raises its per-repo cap to 3: a third run starts.
    org3 = dict(policy, **{"autopilot-capacity": dict(CAP, **{"per-repo": 3})})
    assert sweep_start_cli(tmp_path, org3, {}, {"repo": 2, "org": 2})[0] == "start"
    assert sweep_start_cli(tmp_path, org3, {}, {"repo": 3, "org": 3}) == ["wait", "Waits for capacity: 3 of 3 autopilot runs in use"]
    # A repository lowers it to 1: its second waits.
    assert sweep_start_cli(tmp_path, policy, {"autopilot-capacity": {"per-repo": 1}}, {"repo": 1, "org": 1}) \
        == ["wait", "Waits for capacity: 1 of 1 autopilot runs in use"]
    # A repository cannot raise it: clamped to the organisation's, and the
    # board says so.
    what, line = sweep_start_cli(tmp_path, policy, {"autopilot-capacity": {"per-repo": 5}}, {"repo": 2, "org": 2})
    assert what == "wait" and line.startswith("Waits for capacity: 2 of 2 autopilot runs in use") and "kept `per-repo` 2" in line
    values, raised = mod.capacity_of(policy["autopilot-capacity"], {"per-repo": 5, "org": 1, "verify-timeout-minutes": 600})
    assert (values["per-repo"], values["org"], values["verify-timeout-minutes"], sorted(raised)) == (2, 1, 180, ["per-repo", "verify-timeout-minutes"])
    # The merged policy (autonomy.py) lowers, never raises, and says so.
    autonomy = load_script("autonomy")
    merged = autonomy.merge(policy, {"autopilot-capacity": {"per-repo": 1, "org": 9}})
    assert merged["autopilot-capacity"] == dict(CAP, **{"per-repo": 1})
    assert autonomy.REPO_RULES.get("autopilot-capacity.*") == "lower-only"
    # Raising any value in the organisation's policy is a widened limit, a
    # person's to merge; lowering one is not.
    widening = load_script("no-widening")
    assert widening.autonomy_widens(policy, org3, "p") == ["p: autopilot-capacity.per-repo raised"]
    assert widening.autonomy_widens(org3, policy, "p") == []


def test_c4_verify_takes_its_time_limit_from_the_settings():
    jobs = yaml.safe_load(AUTOPILOT.read_text(encoding="utf-8"))["jobs"]
    assert jobs["verify"]["timeout-minutes"] == "${{ fromJSON(needs.prep.outputs.verify-timeout || '180') }}"
    assert "verify-timeout" in jobs["prep"]["outputs"]


# C5: an autopilot run whose agent's step timed out while more than
# `busy-queue` jobs were queued: counted as free, and the work is retried,
# not handed to a person.
def test_c5_a_step_timed_out_on_a_busy_pool_is_free_and_retried():
    mod = load()
    need(mod, "agent_timed_out")
    deadline = 1_000_000
    # The agent's step failed at its limit (its deadline plus the margin).
    assert mod.agent_timed_out("failure", deadline, deadline + 600) is True
    assert mod.agent_timed_out("cancelled", deadline, deadline + 600) is True
    assert mod.agent_timed_out("failure", deadline, deadline - 1200) is False
    assert mod.agent_timed_out("success", deadline, deadline + 600) is False
    assert mod.agent_timed_out("failure", "", deadline) is False
    # Free, as a lost runner is.
    assert mod.free_end("continue", False, False, False, False, False, timed_out_busy=True) is True
    assert mod.free_end("continue", False, False, False, False, False) is False
    # Free only while infrastructure retries are left: after the third it
    # counts towards the run cap (the second review of 14:37Z on #1776).
    assert mod.free_end("continue", False, False, False, False, False, timed_out_busy=True, infra_retries=2) is True
    assert mod.free_end("continue", False, False, False, False, False, timed_out_busy=True, infra_retries=3) is False
    assert mod.free_end("continue", False, False, True, False, False, timed_out_busy=True, infra_retries=3) is True
    # Retried even at the runs cap, while infrastructure retries are left.
    assert mod.end_verdict("continue", "8", True, False, 1, 3, False, 5, 5, timed_out_busy=True, infra_retries=0) == "retry"
    assert mod.end_verdict("continue", "8", True, False, 1, 3, False, 5, 5) == "silent"
    # Its retries spent, it is as before.
    assert mod.end_verdict("continue", "8", True, False, 1, 3, False, 5, 5, timed_out_busy=True, infra_retries=3) == "silent"
    # The agent's own stop or question is its own.
    assert mod.end_verdict("continue", "8", True, True, 1, 3, False, 5, 5, timed_out_busy=True, infra_retries=0) == "stopped"


def end_world(tmp_path, monkeypatch, queued):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_autopilot_infra_rerun import FAILED_TEST, World
    w = World(tmp_path, monkeypatch, 1, log=FAILED_TEST)
    need(w.ap, "queued_jobs", "agent_timed_out")
    monkeypatch.setenv("AGENT_OUTCOME", "failure")
    monkeypatch.setenv("AGENT_TIMED_OUT", "true")
    monkeypatch.setenv("ORG_TOKEN", "t")
    monkeypatch.setenv("RUNS", "5")
    w.ap.set_board("o/r", 8, "pr", runs=[{"n": i, "free": False} for i in range(1, 6)])
    monkeypatch.setattr(w.ap, "queued_jobs", lambda owner, read=None, label="diluxone": queued)
    return w


def test_c5_the_end_retries_it_by_the_sweep_with_no_needs_human(tmp_path, monkeypatch):
    w = end_world(tmp_path, monkeypatch, 10)
    w.end()
    assert w.verdict() == "retry"
    assert not w.labelled("needs-human"), w.calls
    st, intact = w.ap.board_state("o/r", 7)
    assert intact and st.get("infra_retry", {}).get("why") == "step timeout"
    # The run is free on the pull request's board.
    pr_board, _ = w.ap.board_state("o/r", 8, "pr")
    assert [r.get("free") for r in pr_board["runs"]][-1] is True


def test_c5_its_retries_spent_the_run_counts_towards_the_cap(tmp_path, monkeypatch):
    w = end_world(tmp_path, monkeypatch, 10)
    w.ap.set_board("o/r", 7, infra_retries=3)
    w.end()
    assert w.verdict() != "retry"
    pr_board, _ = w.ap.board_state("o/r", 8, "pr")
    assert [r.get("free") for r in pr_board["runs"]][-1] is not True
    st, _ = w.ap.board_state("o/r", 7)
    assert not st.get("infra_retry")


def test_c5_on_an_idle_pool_the_end_is_as_before(tmp_path, monkeypatch):
    w = end_world(tmp_path, monkeypatch, 0)
    w.end()
    st, _ = w.ap.board_state("o/r", 7)
    assert not st.get("infra_retry")


def test_c5_the_work_says_its_agent_ran_out_of_time_to_the_end():
    jobs = yaml.safe_load(AUTOPILOT.read_text(encoding="utf-8"))["jobs"]
    assert "timed-out" in jobs["work"]["outputs"]
    end = next(s for s in jobs["apply"]["steps"] if s.get("id") == "end")
    assert end["env"]["AGENT_TIMED_OUT"] == "${{ needs.work.outputs.timed-out }}"
    assert end["env"]["ORG_TOKEN"] == "${{ steps.pool.outputs.token }}"


# #1788 C1: the release lane plays its scenarios in the test repository
# (org.yml `test-repo`) eight at a time, where the autopilot writes the
# pack's fixed change and calls no model: the per-repository cap of #1439
# does not apply there, or from the third scenario on a start waits for the
# hourly sweep and `accepted-spec` never sees its pull request. Every other
# repository keeps its cap.
def gate_cli(tmp_path, repo):
    """`autopilot.py capacity-gate` as autopilot.yml's prep runs it, with a
    `gh` that says three autopilot runs are in progress in REPO and logs
    every call."""
    stub, log = tmp_path / "bin", tmp_path / "gh.log"
    stub.mkdir(exist_ok=True)
    runs = {"workflow_runs": [{"id": i, "status": "in_progress"} for i in (11, 12, 13)]}
    jobs = {"jobs": [{"name": "autopilot-start / Autopilot (start) · may it run · #5", "status": "completed", "labels": []}]}
    (stub / "gh").write_text(
        "#!/usr/bin/env python3\nimport json, sys\n"
        f"open({str(log)!r}, 'a').write(' '.join(sys.argv[1:]) + '\\n')\n"
        "args = ' '.join(sys.argv[1:])\n"
        f"if 'actions/runs?' in args:\n    print(json.dumps({runs!r} if 'in_progress' in args else {{'workflow_runs': []}}))\n"
        f"elif '/jobs' in args:\n    print(json.dumps({jobs!r}))\n"
        "else:\n    print('{}')\n", encoding="utf-8")
    (stub / "gh").chmod(0o755)
    env = dict(os.environ, GITHUB_REPOSITORY=repo, NUMBER="9", OWN_RUN="99", GH_TOKEN="x",
               PATH=f"{stub}{os.pathsep}{os.environ.get('PATH', '')}")
    env.pop("ORG_AUTONOMY", None)
    env.pop("REPO_AUTONOMY", None)
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "autopilot.py"), "capacity-gate"],
                       capture_output=True, text=True, env=env, timeout=120, cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip(), log.read_text(encoding="utf-8") if log.exists() else ""


def test_1788_c1_the_test_repository_has_no_capacity_gate(tmp_path):
    mod = load()
    need(mod, "capacity_applies")
    conf = mod.org.load()
    test_repo = mod.org.test_repo(conf)
    owner = conf.get("org") or "o"
    assert mod.capacity_applies(conf, f"{owner}/{test_repo}") is False
    assert mod.capacity_applies(conf, f"{owner}/.github") is True
    assert mod.capacity_applies(conf, f"{owner}/{test_repo}-other") is True
    assert mod.capacity_applies(conf, "") is True
    # The start in the test repository: three runs in use, it starts, and
    # the gate reads nothing (no count, no board).
    (tmp_path / "t").mkdir()
    out, calls = gate_cli(tmp_path / "t", f"{owner}/{test_repo}")
    assert out == "" and calls == "", (out, calls)
    # Anywhere else the third run still waits, as #1439 wants.
    (tmp_path / "o").mkdir()
    out, calls = gate_cli(tmp_path / "o", f"{owner}/site")
    assert out == "Waits for capacity: 3 of 2 autopilot runs in use", (out, calls)
    # The sweep's start: no wait in the test repository, the cap elsewhere.
    got = {"step": start_step(), "board": {}, "labels": ["accepted"], "busy": "", "prs": [], "number": 9,
           "in_use": {"repo": 3, "org": 3}}
    for repo, want in ((f"{owner}/{test_repo}", ["start"]), (f"{owner}/site", ["wait"])):
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "autopilot.py"), "sweep", "start"],
                           input=json.dumps(dict(got, repo=repo)), capture_output=True, text=True,
                           env=dict(os.environ, GITHUB_REPOSITORY=f"{owner}/.github"), timeout=120)
        assert r.returncode == 0, r.stderr
        assert r.stdout.strip().split("\t", 1)[:1] == want, (repo, r.stdout)


def test_1955_c1_the_test_repositorys_runs_fill_no_organisation_cap():
    mod = load()
    conf = mod.org.load()
    owner = conf.get("org") or "o"
    test_repo = f"{owner}/{mod.org.test_repo(conf)}"
    waiting = {"id": 9, "status": "queued", "jobs": [{"name": "CI / test", "status": "queued", "labels": ["diluxone"]}]}
    # A repository whose name only starts like the test repository's counts.
    read = fake_actions({f"{owner}/site": [autopilot_run(1, 7)], f"{test_repo}-other": [autopilot_run(2, 8)],
                         test_repo: [autopilot_run(3, 9), autopilot_run(4, 10), autopilot_run(5, 11), waiting]})
    assert mod.autopilot_runs_in_use(owner, read=read, org=True) == 2
    # Its queued jobs take runners, so they still count.
    assert mod.pool_snapshot(owner, read=read) == (1, 2)
    assert mod.queued_jobs(owner, read=read) == 1
    # The repository's own count is as before.
    assert mod.autopilot_runs_in_use(test_repo, read=read) == 3
