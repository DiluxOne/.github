"""#1357 C4: given part B that depends on part A, when A's pull request
merges, B starts with no person's step, and not before; a part that
depends on none starts at once.

scripts/split.py's order with stand-ins for GitHub, next-step on the part
(its "blocked by" the only order read), and the workflows' wiring: the
parts job asks the sweep for the parts that depend on none, the sweep runs
the order of every split parent, and the triage's `unblock` asks for the
sweep when a blocker closes."""
import importlib.util
import json
import subprocess
import sys

import yaml
from steps import ROOT, step

spec = importlib.util.spec_from_file_location("split_c4", ROOT / "scripts" / "split.py")
split = importlib.util.module_from_spec(spec)
spec.loader.exec_module(split)

BODY = split.sample_prd(11)
REC = split.record(split.sample_proposal(11), {"P1": 21, "P2": 22}, "o/r")  # P2 depends on P1
A, B = "o/r#21", "o/r#22"


def io(states, started=None):
    started = started if started is not None else []

    def start(key):
        started.append(key)
        return True
    return {"read": lambda repo, n: states[f"{repo}#{n}"], "busy": lambda repo, n: False, "cost": lambda repo, n: 0,
            "start": start, "validate": lambda row, c: True, "close": lambda: None,
            "create": lambda t, b: 99, "link": lambda n: None}


def test_b_waits_while_a_is_open_and_a_starts_at_once():
    assert REC["parts"][1]["depends_on"] == [A]
    started = []
    rec, waits, _ = split.sweep_pass(REC, BODY, io({A: "open", B: "open"}, started), with_end=False)
    assert started == [A]  # A depends on none: at once; B not before A merges
    assert {r["key"]: r["state"] for r in rec["parts"]} == {A: "started", B: "open"}
    # A started and still open: B still waits.
    started.clear()
    rec, _, _ = split.sweep_pass(rec, BODY, io({A: "open", B: "open"}, started), with_end=False)
    assert started == []


def test_b_starts_once_a_merged_with_no_person():
    started = []
    rec, waits, said = split.sweep_pass(REC, BODY, io({A: "merged", B: "open"}, started), with_end=False)
    assert started == [B] and waits is None
    assert {r["key"]: r["state"] for r in rec["parts"]} == {A: "merged", B: "started"}


def test_a_part_with_a_run_or_a_pull_request_is_not_started_again():
    started = []
    fake = io({A: "open", B: "open"}, started)
    fake["busy"] = lambda repo, n: True
    split.sweep_pass(REC, BODY, fake, with_end=False)
    assert started == []


def next_step(state):
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "autopilot.py"), "next-step"], input=json.dumps(state), capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_the_part_itself_waits_on_its_blocker_and_then_starts():
    """B is accepted by the delegated lane; the "blocked by" GitHub holds is
    what next-step reads: a wait on A while it is open, a start once not."""
    state = {"issue": {"state": "OPEN", "labels": [], "type": "Feature", "blocked_by": [21]}, "repo": "o/r", "lane": "delegated",
             "may_start": [True, "ok"], "seal": "match", "spec": False, "prs": [], "split": None}
    got = next_step(state)
    assert (got["action"], got["for"]) == ("wait", "dependency")
    got = next_step({**state, "issue": {**state["issue"], "blocked_by": []}})
    assert (got["action"], got["as"]) == ("spec", "start")


def test_the_workflows_start_the_parts():
    parts = step("autopilot.yml", "The parts opened, or the issue coded whole", job="parts")["run"]
    assert "select(.depends_on == [])" in parts and "autopilot.py dispatch-sweep" in parts
    sweep = step("autopilot-sweep.yml", "Start a missed one")["run"]
    assert "split.py end" in sweep
    assert sweep.index("split.py end") < sweep.index("autopilot.py next-step")
    # A merge closes the part's issue; the triage's `unblock` asks for the
    # sweep of what it blocked, whose start pass starts it.
    triage = yaml.safe_load((ROOT / ".github/workflows/issue-triage.yml").read_text(encoding="utf-8"))["jobs"]["unblock"]
    assert any(s.get("name") == "Ask for the sweep of what it unblocked" for s in triage["steps"])
