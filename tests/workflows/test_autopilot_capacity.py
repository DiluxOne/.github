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
import sys
import urllib.parse
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SWEEP = ROOT / ".github" / "workflows" / "autopilot-sweep.yml"
AUTOPILOT = ROOT / ".github" / "workflows" / "autopilot.yml"
POLICY = ROOT / "policy" / "autonomy.yml"
CAP = {"per-repo": 2, "org": 6, "busy-queue": 5, "verify-timeout-minutes": 90}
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


def autopilot_run(rid, n, status="in_progress"):
    return {"id": rid, "status": status, "jobs": [{"name": f"Autopilot (start) · may it run · #{n}", "status": "completed", "labels": ["ubuntu-latest"]},
                                                  {"name": "Autopilot (start) · the work", "status": "in_progress", "labels": ["diluxone"]}]}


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


def test_c1_sweep_and_start_read_the_cap():
    sweep = SWEEP.read_text(encoding="utf-8")
    assert "autopilot.py runs-in-use" in sweep and "capacity_wait=" in sweep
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
    assert "autopilot.py queued-jobs" in sweep and "POOL_QUEUED" in sweep
    assert '.step == "wait"' in sweep
