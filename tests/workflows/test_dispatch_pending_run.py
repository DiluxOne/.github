"""#1533 C4: a dispatch that a pending run already covers is not sent. The
pure scripts/pending-run.py covers(runs, title_part): a run queued,
pending, waiting or requested whose title holds TITLE_PART (as a word), or
the scheduled run that sweeps every repository, covers it; no title part,
any pending run. Its CLI exits 0 when one covers, 1 when none does, 2 when
the runs cannot be read (and then the dispatch goes as before). Callers:
autopilot.py dispatch-sweep (the repository), waiting-update.yml's "Ask for
the view" (no title) and runner-wake.yml's "Start the VM" (`start`)."""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "pending-run.py"
WF = ROOT / ".github" / "workflows"


def load():
    assert SCRIPT.exists(), "scripts/pending-run.py"
    spec = importlib.util.spec_from_file_location("pending_run_1533", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run(status="queued", title="Autopilot in step with main · DiluxOne/site 12", event="workflow_dispatch"):
    return {"status": status, "display_title": title, "event": event}


def test_a_pending_run_for_the_same_repository_covers_it():
    pr = load()
    assert pr.covers([run()], "DiluxOne/site") is True
    for status in ("queued", "pending", "waiting", "requested"):
        assert pr.covers([run(status)], "DiluxOne/site") is True, status
    assert pr.covers([run("in_progress")], "DiluxOne/site") is False, "a run under way read the state before"
    assert pr.covers([run("completed")], "DiluxOne/site") is False
    assert pr.covers([run()], "DiluxOne/other") is False
    assert pr.covers([run(title="Autopilot in step with main · DiluxOne/site-two 3")], "DiluxOne/site") is False, "a word, not a prefix"
    assert pr.covers([run(title="Autopilot in step with main", event="schedule")], "DiluxOne/site") is True, "the hourly sweep of every repository"
    assert pr.covers([run(title="Rewrite the view")], "") is True, "no title part: any pending run"
    assert pr.covers([], "") is False and pr.covers([None, "x"], "") is False
    assert pr.covers([run(title="Organisation VM · start")], "start") is True
    assert pr.covers([run(title="Organisation VM · deallocate")], "start") is False


FAKE = r"""#!/usr/bin/env python3
import json, os, sys
with open(os.environ["DX_CALLS"], "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\n")
if sys.argv[1:3] == ["workflow", "run"]:
    sys.exit(0)
mode = os.environ.get("RUNS", "none")
if mode == "fail":
    print("gh: HTTP 500", file=sys.stderr); sys.exit(1)
runs = [{"status": "queued", "display_title": "Autopilot in step with main · DiluxOne/site 12", "event": "workflow_dispatch"}] if mode == "pending" else []
print(json.dumps({"workflow_runs": runs}))
"""


def fake(tmp_path, runs):
    bin_ = tmp_path / "bin"
    bin_.mkdir(exist_ok=True)
    (bin_ / "gh").write_text(FAKE)
    (bin_ / "gh").chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GITHUB_")}
    env.update({"PATH": f"{bin_}:{os.environ['PATH']}", "DX_CALLS": str(tmp_path / "calls"), "RUNS": runs, "CENTRAL": "DiluxOne/.github"})
    return env


def calls(tmp_path):
    p = tmp_path / "calls"
    return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []


def test_the_cli_says_covered_not_covered_or_unread(tmp_path):
    load()
    for runs, want in (("pending", 0), ("none", 1), ("fail", 2)):
        ran = subprocess.run([sys.executable, str(SCRIPT), "covers", "autopilot-sweep.yml", "DiluxOne/site"],
                             capture_output=True, text=True, env=fake(tmp_path, runs), timeout=30)
        assert ran.returncode == want, (runs, ran.stdout, ran.stderr)
    read = calls(tmp_path)[0]
    assert read[0] == "api" and read[1].startswith("repos/DiluxOne/.github/actions/workflows/autopilot-sweep.yml/runs")
    ran = subprocess.run([sys.executable, str(SCRIPT), "covers", "../x"], capture_output=True, text=True, env=fake(tmp_path, "none"), timeout=30)
    assert ran.returncode == 2, "a workflow that is no file name reads nothing"


def dispatch(tmp_path, runs):
    env = fake(tmp_path, runs)
    env.update({"REPO": "DiluxOne/site", "NUMBER": "12", "WORKFLOW_REF": "DiluxOne/.github/.github/workflows/autopilot-sweep.yml@refs/tags/v7"})
    ran = subprocess.run([sys.executable, str(ROOT / "scripts" / "autopilot.py"), "dispatch-sweep"], capture_output=True, text=True, env=env, timeout=60)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    return [c for c in calls(tmp_path) if c[:2] == ["workflow", "run"]]


def test_a_sweep_already_pending_is_not_asked_again(tmp_path):
    load()
    for d in "abc":
        (tmp_path / d).mkdir()
    assert dispatch(tmp_path / "a", "pending") == []
    assert len(dispatch(tmp_path / "b", "none")) == 1
    assert len(dispatch(tmp_path / "c", "fail")) == 1, "a read that fails dispatches as before"


def steps(name, job):
    return yaml.safe_load((WF / name).read_text())["jobs"][job]["steps"]


def test_the_view_and_the_vm_ask_only_when_no_run_is_pending():
    view = next(s for s in steps("waiting-update.yml", "view") if s.get("name") == "Ask for the view")
    assert "pending-run.py covers waiting-digest.yml" in view["run"]
    assert view["run"].index("pending-run.py covers") < view["run"].index("waiting-digest.yml/dispatches")
    wake = steps("runner-wake.yml", "wake")
    start = next(s for s in wake if s.get("name") == "Start the VM")
    assert "pending-run.py covers runner-vm.yml start" in start["run"]
    assert start["run"].index("pending-run.py covers") < start["run"].index("gh workflow run runner-vm.yml")
    fetch = [s for s in wake if "job.workflow_sha" in str(s.get("env") or "")]
    assert fetch and wake.index(fetch[0]) < wake.index(start), "the scripts, at the engine's own commit"
    vm = yaml.safe_load((WF / "runner-vm.yml").read_text())
    assert "inputs.action" in vm["run-name"]
    assert "pending-run.py --test" in (WF / "pull-request.yml").read_text(), "the scripts job runs its self-test"
