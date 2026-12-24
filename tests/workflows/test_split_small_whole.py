"""#1357 C2: an accepted Feature with 5 criteria in one module is coded
whole, as today: the draft job's step decides it with scripts/split.py,
writes `whole` on its board and opens the draft; next-step answers the
draft; the sweep's start of it is unchanged.

The draft job's step runs as the runner does (split_fx), the real
split.py, its other helpers and `gh` stood in."""
import importlib.util
import json
import subprocess
import sys

from split_fx import draft_step
from steps import ROOT

SCRIPTS = ROOT / "scripts"
spec = importlib.util.spec_from_file_location("split_c2", SCRIPTS / "split.py")
split = importlib.util.module_from_spec(spec)
spec.loader.exec_module(split)


def one_module(n):
    return ("\n### Spec: approach\n\nExport.\n\n### Spec: files\n\n- `scripts/export.py`\n- scripts/export_csv.py::write\n\n"
            "### Spec: tests\n\n" + "".join(f"- C{i} → scripts/export.py --test\n" for i in range(1, n + 1)) +
            "\n### Spec: impact\n\nThe export alone.\n\n### Spec: threats\n\n- None: it reads no input.\n\n"
            "### Spec: architecture\n\nOne script.\n")


BODY = split.sample_prd(5) + one_module(5)


def next_step(state):
    out = subprocess.run([sys.executable, str(SCRIPTS / "autopilot.py"), "next-step"], input=json.dumps(state), capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_five_criteria_in_one_module_are_whole():
    assert split.modules(split.spec_files(BODY)) == ["scripts"]
    decide, why = split.needs(BODY, "Feature")
    assert decide == "whole", why


def test_the_draft_job_writes_whole_and_opens_the_draft(tmp_path):
    ran, calls = draft_step(tmp_path, BODY)
    assert ran.code == 0, ran.stdout + ran.stderr
    assert "split" not in ran.output
    sets = [c for c in calls if c[:3] == ["receipts.py", "state", "set"]]
    assert len(sets) == 1 and sets[0][3].startswith("split=")
    assert json.loads(sets[0][3].removeprefix("split="))["decided"] == "whole"
    # And on to the draft, as today.
    assert ["autopilot.py", "draft"] in calls
    assert calls.index(sets[0]) < calls.index(["autopilot.py", "draft"])


def test_next_step_answers_the_draft_once_whole_is_decided():
    state = {"issue": {"state": "OPEN", "labels": ["accepted"], "type": "Feature"}, "repo": "o/r", "lane": "human-issue",
             "may_start": [True, "ok"], "seal": "match", "spec": True, "prs": [], "split": {"decided": "whole", "why": "5 criteria"}}
    assert next_step(state)["action"] == "draft"
    # A caller that does not read the board's split goes on as today.
    del state["split"]
    assert next_step(state)["action"] == "draft"
    # Neither a Bug nor a decision's sub-issue is ever asked to split.
    for issue, lane in (({"type": "Bug"}, "human-issue"), ({"type": "Feature"}, "delegated"), ({"type": "Feature", "repositories": True}, "human-issue")):
        st = {**state, "split": None, "lane": lane, "issue": {**state["issue"], **issue}}
        assert next_step(st)["action"] == "draft", issue


def test_a_task_is_never_split_by_the_draft_job(tmp_path):
    ran, calls = draft_step(tmp_path, split.sample_prd(11) + one_module(11), type_="Task")
    assert ran.code == 0, ran.stdout + ran.stderr
    assert not [c for c in calls if c[:3] == ["receipts.py", "state", "set"]]
    assert ["autopilot.py", "draft"] in calls


def test_the_sweep_starts_a_split_decision_as_a_start():
    spec_ = importlib.util.spec_from_file_location("autopilot_c2", SCRIPTS / "autopilot.py")
    ap = importlib.util.module_from_spec(spec_)
    spec_.loader.exec_module(ap)
    what, _ = ap.sweep_start({"action": "split", "as": "start", "why": "x"}, {})
    assert what == "start"
