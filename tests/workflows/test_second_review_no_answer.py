"""#1624: a second review with no answer is no review. The job records
nothing for it and does not end green (C1); an old record with no answer
counts as missing when the job runs again (C2) and in the merge decision
(C3); a second review that answered and blocks still blocks (C4)."""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
SCRIPT = ROOT / "scripts" / "autopilot.py"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load("autopilot_1624", "autopilot.py")
HEAD = "3" * 40


def cli(*argv, **env):
    return subprocess.run([sys.executable, str(SCRIPT), *argv], capture_output=True, text=True,
                          env={**os.environ, "HEAD": HEAD, **env}, cwd=str(ROOT))


def test_c1_no_answer_leaves_no_record_and_fails(tmp_path):
    assert ap.second_record(None, HEAD) is None
    assert ap.second_record({"summary": "x"}, HEAD) is None
    assert ap.second_record({"blocking": "yes"}, HEAD) is None
    for text in ("null", ""):
        answer = tmp_path / "answer.json"
        answer.write_text(text, encoding="utf-8")
        run = cli("second-comment", ANSWER=str(answer))
        assert run.returncode != 0, run.stdout
        assert ap.SECOND_MARK not in run.stdout and "dx-second-review-record" not in run.stdout, run.stdout
        assert "no answer" in run.stderr, run.stderr


def test_c1_the_workflow_fails_the_record_step_on_no_answer():
    wf = (ROOT / ".github/workflows/claude-review.yml").read_text(encoding="utf-8")
    step = wf.split("- name: Its record", 1)[1].split("- name:", 1)[0]
    assert "::error::" in step and "exit 1" in step, step
