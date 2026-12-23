"""#1529: the merge verdict is dilux-gate's, never the pull request's.

The check `Merge verdict` is published by merge-verdict.yml, which runs on
`workflow_run` (so from main's own copy, whatever a pull request's YAML
says) in the environment `engine-merge`, the only place dilux-gate's key
lives, on GitHub's fresh runners. It reads the gates' results of the head
(main's required checks on that commit) and never checks out the pull
request's code. A check run a pull request's own job creates under the same
name comes from GitHub Actions' App, not dilux-gate's, so main's ruleset,
which requires the verdict by dilux-gate's `integration_id`, does not count
it (C1); merge-verdict.py likewise never reads a `Merge verdict` as a gate,
and counts a required check only from the App the ruleset names.

The workflow is read with yaml.safe_load; the script's decision is run on
fixtures, never against GitHub."""
import json
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/merge-verdict.yml"
SCRIPT = ROOT / "scripts/merge-verdict.py"
VERDICT = "Merge verdict"
GATE_APP = 6345823
ACTIONS_APP = 15368


def workflow():
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def triggers(data):
    return data.get(True) or data.get("on") or {}


def jobs():
    return workflow().get("jobs") or {}


def publish_job():
    found = [(k, j) for k, j in jobs().items() if "DX_GATE_PRIVATE_KEY" in yaml.safe_dump(j)]
    assert len(found) == 1, f"one job holds dilux-gate's key, found {[k for k, _ in found]}"
    return found[0][1]


def env_name(job):
    env = job.get("environment")
    return env.get("name") if isinstance(env, dict) else env


def test_runs_on_workflow_run_of_the_pull_request_never_on_pull_request():
    on = triggers(workflow())
    assert set(on) == {"workflow_run"}, f"merge-verdict.yml runs on {sorted(on)}"
    assert "Pull request" in on["workflow_run"]["workflows"]
    assert on["workflow_run"]["types"] == ["completed"]


def test_the_key_job_uses_engine_merge_on_a_fresh_runner():
    job = publish_job()
    assert env_name(job) == "engine-merge"
    assert job.get("runs-on") == "ubuntu-latest"
    assert set((job.get("permissions") or {}).values()) <= {"read"}, "GITHUB_TOKEN reads only; dilux-gate's token writes the check"


def test_it_never_checks_out_the_pull_requests_code():
    for key, job in jobs().items():
        for step in job.get("steps") or []:
            if str(step.get("uses", "")).startswith("actions/checkout"):
                given = yaml.safe_dump(step.get("with") or {})
                assert "workflow_run" not in given and "head" not in given, f"{key} checks out {given}"


def test_it_publishes_the_verdict_with_dilux_gates_token():
    text = yaml.safe_dump(publish_job())
    assert "actions/create-github-app-token" in text
    assert "secrets.DX_GATE_PRIVATE_KEY" in text
    assert f'"{VERDICT}"' in WORKFLOW.read_text(encoding="utf-8") or f"'{VERDICT}'" in WORKFLOW.read_text(encoding="utf-8")


def decide(rules, checks, tmp_path):
    (tmp_path / "rules.json").write_text(json.dumps(rules))
    (tmp_path / "checks.json").write_text(json.dumps(checks))
    out = subprocess.run([sys.executable, str(SCRIPT), "decide", str(tmp_path / "rules.json"), str(tmp_path / "checks.json")],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def rule(*contexts):
    return [{"type": "required_status_checks", "parameters": {"required_status_checks": list(contexts)}}]


def run(name, conclusion="success", app=ACTIONS_APP, rid=1):
    return {"id": rid, "name": name, "status": "completed", "conclusion": conclusion, "app": {"id": app}}


def test_a_forged_verdict_is_never_a_gate(tmp_path):
    rules = rule({"context": VERDICT, "integration_id": GATE_APP}, {"context": "Scripts (self-tests)"})
    got = decide(rules, [run(VERDICT), run("Scripts (self-tests)", "failure")], tmp_path)
    assert got["conclusion"] == "failure", got


def test_a_required_check_counts_only_from_the_app_the_ruleset_names(tmp_path):
    rules = rule({"context": "Scripts (self-tests)", "integration_id": ACTIONS_APP})
    got = decide(rules, [run("Scripts (self-tests)", app=999)], tmp_path)
    assert got["status"] == "in_progress", got
    got = decide(rules, [run("Scripts (self-tests)")], tmp_path)
    assert got == {**got, "status": "completed", "conclusion": "success"}, got
