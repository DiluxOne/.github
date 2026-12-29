"""#1177 C5, C9: the core's queue holds a start 90 minutes, never in the
middle of a run, and a decider's `expedite` puts one waiter first.

C5: a `core_started` 91 minutes old whose issue has no autopilot run queued
or in progress is `expired`; with a run in progress, or 89 minutes old, it
holds. C9: of two waiters on a free core the expedited one starts and the
other is `first <n>`; a start already held in that repository still goes
first. scripts/autopilot.py's pure core_next, and autopilot-sweep.yml's
step run with gh stood in and scripts/receipts.py's fixture boards."""
import datetime
import importlib.util
import json
import os
import re
import subprocess
from pathlib import Path

import yaml

from accepted_fx import graphql_case, person_issue, search_arm, seal, write_issues

ROOT = Path(__file__).resolve().parents[2]


def accepted_arms(tmp_path, fx):
    """#1438: #9 and #7, accepted by a person and sealed, are what the
    candidates' search of `accepted` gives (autopilot.py candidates, then
    autopilot.py accepted)."""
    for n in (7, 9):
        seal(fx, n)
    return (graphql_case(write_issues(tmp_path, {7: person_issue(7), 9: person_issue(9)}))
            + search_arm([9, 7], when="'label:\"accepted\"'") + search_arm())
NOW = datetime.datetime(2026, 12, 14, 12, 0, tzinfo=datetime.timezone.utc)


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_core_hold", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def core_next(waiters, started):
    return {(r, n): what for r, n, what in autopilot().core_next(waiters, started, NOW)}


def ago(minutes, now=NOW):
    return (now - datetime.timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_c5_a_start_91_minutes_old_with_no_run_expires():
    got = core_next([{"repo": "o/r", "number": 9}], [{"repo": "o/r", "number": 7, "at": ago(91), "busy": False}])
    assert got == {("o/r", 7): "expired", ("o/r", 9): "start"}


def test_c5_a_start_with_a_run_in_progress_or_89_minutes_old_holds():
    busy = core_next([{"repo": "o/r", "number": 9}], [{"repo": "o/r", "number": 7, "at": ago(91), "busy": True}])
    assert busy == {("o/r", 9): "first 7"}
    young = core_next([{"repo": "o/r", "number": 9}], [{"repo": "o/r", "number": 7, "at": ago(89), "busy": False}])
    assert young == {("o/r", 9): "first 7"}
    # Held for a day by a run that never ends is still held: the run's own
    # time limit ends it, and then the start expires.
    assert core_next([], [{"repo": "o/r", "number": 7, "at": ago(60 * 24), "busy": True}]) == {}


def test_c9_the_expedited_waiter_starts_and_the_other_waits_for_it():
    got = core_next([{"repo": "o/r", "number": 7}, {"repo": "o/r", "number": 9, "expedite": True}], [])
    assert got == {("o/r", 9): "start", ("o/r", 7): "first 9"}


def test_c9_a_start_held_in_that_repository_goes_before_the_expedited_one():
    got = core_next([{"repo": "o/r", "number": 9, "expedite": True}], [{"repo": "o/r", "number": 5, "at": ago(10), "busy": False}])
    assert got == {("o/r", 9): "first 5"}


def board(fx, number):
    path = fx / "comments" / str(number) / "board.md"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    m = re.search(r"<!-- dx-state v1 (.*?) -->", text, re.S)
    data = json.loads(m.group(1)) if m else {}
    data.pop("sha256", None)
    return data


class World:
    """o/r with accepted #7 and #9 and no open autopilot pull request; #9
    carries `expedite` when EXPEDITE is set; #7 has an autopilot run in
    progress when BUSY is set: a gh that logs every call."""

    def __init__(self, tmp_path, expedite=False, busy=False):
        self.tmp = tmp_path
        self.fx = tmp_path / "fx"
        self.fx.mkdir(parents=True)
        (tmp_path / ".dx-central").symlink_to(ROOT)
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        self.log = tmp_path / "calls.log"
        self.log.write_text("")
        (bin_dir / "gh").write_text(
            "#!/bin/bash\n"
            f'echo "gh $*" >> "{self.log}"\n'
            'case "$*" in\n'
            "  'search prs'*) ;;\n"
            f"  'search issues'*'--label expedite '*) {'echo o/r 9' if expedite else ':'} ;;\n"
            + accepted_arms(tmp_path, self.fx) +
            "  *'--json body'*) echo body ;;\n"
            f"  'run list --repo o/r --status in_progress'*) {'echo 4242' if busy else ':'} ;;\n"
            "  *'actions/runs/4242/jobs'*) printf '%s\\n' 'Autopilot (continue) · may it run · #7' 'Autopilot (continue) · the agent' ;;\n"
            "esac\n")
        (bin_dir / "gh").chmod(0o755)
        self.env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", RUNNER_TEMP=str(tmp_path), GITHUB_REPOSITORY="o/r",
                        RECEIPTS_FIXTURE=str(self.fx), OWNER="o", REPO="o/r", DX_BOT_APP="dilux-bot", DX_BOT_LOGIN="dilux-bot[bot]")
        self.env.pop("DX_IO", None)

    def run(self, run, **env):
        done = subprocess.run(["bash", "-c", run], env=dict(self.env, **env), capture_output=True, text=True, timeout=120, cwd=self.tmp)
        assert done.returncode == 0, done.stdout + done.stderr
        return done.stdout

    def started(self):
        return re.findall(r"gh issue edit (\d+) --repo o/r --add-label autopilot:continue", self.log.read_text())


def sweep_run():
    wf = yaml.safe_load((ROOT / ".github/workflows/autopilot-sweep.yml").read_text(encoding="utf-8"))
    return next(s for s in wf["jobs"]["sweep"]["steps"] if s.get("name") == "Bring each one in step")["run"]


def started_ago(w, number, minutes):
    at = ago(minutes, datetime.datetime.now(datetime.timezone.utc))
    w.run(f"python3 .dx-central/scripts/receipts.py state set 'core_started=\"{at}\"'", NUMBER=str(number))


def test_c5_the_sweep_lets_a_start_91_minutes_old_go_when_no_run_is_busy(tmp_path):
    w = World(tmp_path)
    w.run("python3 .dx-central/scripts/receipts.py state set core_wait=5", NUMBER="9")
    started_ago(w, 7, 91)
    out = w.run(sweep_run())
    assert "o/r#7: started on the core 90 minutes ago or more" in out, out
    assert w.started() == ["9"], out
    assert "core_started" not in board(w.fx, 7)


def test_c5_the_sweep_keeps_a_start_whose_run_is_in_progress(tmp_path):
    w = World(tmp_path, busy=True)
    w.run("python3 .dx-central/scripts/receipts.py state set core_wait=5", NUMBER="9")
    started_ago(w, 7, 91)
    out = w.run(sweep_run())
    assert w.started() == [], out
    assert "o/r#9: still waits, #7 goes first" in out
    assert board(w.fx, 7).get("core_started")


def test_c5_the_sweep_keeps_a_start_89_minutes_old(tmp_path):
    w = World(tmp_path)
    w.run("python3 .dx-central/scripts/receipts.py state set core_wait=5", NUMBER="9")
    started_ago(w, 7, 89)
    out = w.run(sweep_run())
    assert w.started() == [], out
    assert board(w.fx, 7).get("core_started")


def test_c9_the_sweep_starts_the_expedited_waiter_first(tmp_path):
    w = World(tmp_path, expedite=True)
    for n in ("7", "9"):
        w.run("python3 .dx-central/scripts/receipts.py state set core_wait=5", NUMBER=n)
    out = w.run(sweep_run())
    assert w.started() == ["9"], out
    assert "o/r#7: still waits, #9 goes first" in out
    assert board(w.fx, 7).get("core_wait") == 5 and board(w.fx, 9).get("core_started")


def test_c9_the_expedited_waiter_waits_behind_a_start_held(tmp_path):
    w = World(tmp_path, expedite=True)
    w.run("python3 .dx-central/scripts/receipts.py state set core_wait=5", NUMBER="9")
    started_ago(w, 7, 10)
    out = w.run(sweep_run())
    assert w.started() == [], out
    assert "o/r#9: still waits, #7 goes first" in out


def test_1819_a_blocked_expedited_waiter_reserves_its_parts_and_starts_nothing():
    mod = autopilot()
    core = lambda repo: ["scripts/autopilot.py"]
    waiters = [{"repo": "o/r", "number": 9, "expedite": True, "blocked": True, "entries": ["scripts/autopilot.py::core_next"]},
               {"repo": "o/r", "number": 7, "entries": ["scripts/autopilot.py::core_next"]},
               {"repo": "o/r", "number": 8, "entries": ["docs/x.md"]}]
    got = {(r, n): what for r, n, what in mod.core_next(waiters, [], NOW, core_of=core, limit=1)}
    # #9 gets no line of its own; #7 shares its part; #8 shares nothing and,
    # the reservation holding no run, is not told `full`.
    assert got == {("o/r", 7): "first 9", ("o/r", 8): "start"}
    # Unblocked, the same #9 starts, and #7 waits for it as before.
    waiters[0]["blocked"] = False
    got = {(r, n): what for r, n, what in mod.core_next(waiters[:2], [], NOW, core_of=core, limit=1)}
    assert got == {("o/r", 9): "start", ("o/r", 7): "first 9"}
