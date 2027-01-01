"""#2089: a second review that finished and answered is recorded, whatever
the number of turns it took.

claude-code-action v1.0.298 (base-action/src/run-claude-sdk.ts, 290-299)
throws on a `success` result whose `num_turns` is over the `--max-turns` of
its `claude_args`, before it sets `structured_output`. The action itself
cannot run here (no network), so `action_outputs` stands for that one rule,
as the report gives it, applied to the `claude_args` the workflow really
passes; the step that reads the answer, "Its record", is then run as it is,
with a `gh` stub, on what the second review's step would have output.
"""
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "claude-review.yml"

ANSWER = (
    '{"blocking":false,"proves":{"access":true,"no-way-back":true},'
    '"tests":{"access":["tests/a.py::t"],"no-way-back":["tests/b.py::t"]},'
    '"widens":[],"asked":[],"summary":"Reviewed 107 files; nothing blocks."}'
)


def step(step_id):
    wf = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    steps = [s for job in wf["jobs"].values() for s in job.get("steps", [])]
    return next(s for s in steps if s.get("id") == step_id or s.get("name") == step_id)


def action_outputs(model_step, num_turns, answer):
    """What claude-code-action v1.0.298 outputs for a run that ended with a
    `success` result and a structured answer after NUM_TURNS turns."""
    args = model_step["with"]["claude_args"]
    limit = re.search(r"--max-turns\s+(\d+)", args)
    if limit and num_turns > int(limit.group(1)):
        return {}  # it throws before it sets structured_output
    return {"structured_output": answer}


@pytest.mark.parametrize("model_id", ["second-model", "second-model-next"])
def test_a_finished_second_review_is_recorded_whatever_its_turns(tmp_path, model_id):
    outputs = action_outputs(step(model_id), num_turns=57, answer=ANSWER)

    stubs = tmp_path / "bin"
    stubs.mkdir()
    gh = stubs / "gh"
    gh.write_text(f'#!/bin/sh\necho "$@" >> "{tmp_path}/gh.log"\n', encoding="utf-8")
    gh.chmod(0o755)
    (tmp_path / ".dx-central").symlink_to(ROOT)  # the workflow's checkout of this repository
    (tmp_path / "gh.log").write_text("", encoding="utf-8")

    env = {
        "PATH": f"{stubs}:{Path(sys.executable).parent}:/usr/bin:/bin",
        "RUNNER_TEMP": str(tmp_path),
        "GITHUB_SERVER_URL": "https://github.com",
        "GITHUB_REPOSITORY": "DiluxOne/dilux-agentic-workflow",
        "GITHUB_RUN_ID": "53148463302",
        "GH_TOKEN": "none",
        "PR": "274",
        "HEAD": "fefce74" + "0" * 33,
        "OUT": outputs.get("structured_output", ""),
    }
    done = subprocess.run(["bash", "-c", step("Its record")["run"]], env=env, cwd=tmp_path,
                          capture_output=True, text=True)

    log = (tmp_path / "gh.log").read_text(encoding="utf-8")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "pr comment 274" in log
    assert "dx-second-review-record" in log
