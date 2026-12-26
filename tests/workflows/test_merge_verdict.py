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


# C5 (#1529): the merge queue waits for the verdict on its group's commit.
# Both workflows that run on a merge group (the pipeline, and the queue's
# own, which passes the checks decided on each pull request) start it, and
# its job decides on a group as on a pull request, on the run's head: the
# group's commit.
def queue_workflows():
    names = []
    for path in (ROOT / ".github/workflows").glob("*.yml"):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        # org-pull-request.yml is the other repositories' pipeline: every
        # job of it skips in this one.
        if "merge_group" in triggers(data) and path.name not in (WORKFLOW.name, "org-pull-request.yml"):
            names.append(data.get("name"))
    return sorted(names)


def test_every_workflow_of_the_merge_group_starts_the_verdict():
    started = triggers(workflow())["workflow_run"]["workflows"]
    assert queue_workflows() and set(queue_workflows()) <= set(started), (queue_workflows(), started)
    assert "branches" not in triggers(workflow())["workflow_run"], "a filter would drop the group's gh-readonly-queue/ branch"


def test_it_decides_on_a_merge_group_as_on_a_pull_request():
    cond = " ".join(str(publish_job().get("if", "")).split())
    for event in ("pull_request", "merge_group"):
        assert f"github.event.workflow_run.event == '{event}'" in cond, cond
    assert "push" not in cond.replace("pull_request", ""), cond


def test_the_verdict_goes_on_the_runs_head_the_groups_commit():
    text = WORKFLOW.read_text(encoding="utf-8")
    # #1610: the head comes from one step, `pr-run.py head`: the run's
    # head_sha, or the engine's run's title, the pull request's head.
    assert text.count("SHA: ${{ steps.head.outputs.sha }}") == 2, "it reads and publishes on the run's head"
    assert "RUN_HEAD: ${{ github.event.workflow_run.head_sha }}" in text
    group = "|| github.event.workflow_run.head_sha }}"
    assert workflow()["concurrency"]["group"].endswith(group)


# #1626: "Pull request edited" publishes the same required checks (same job
# ids) on the same head when a title or description changes. When its run
# turns a failed check green, the verdict must be decided again, or the pull
# request waits for a push or a manual re-run.
def edited_workflows():
    names = []
    for path in (ROOT / ".github/workflows").glob("*.yml"):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        on = triggers(data)
        pr = on.get("pull_request") if isinstance(on, dict) else None
        types = (pr.get("types") or []) if isinstance(pr, dict) else []
        # org-pull-request.yml is the other repositories' pipeline: every
        # job of it skips in this one. engine-api.yml (#1732) publishes no
        # required check, so the verdict, which reads only those, has nothing
        # to decide again after it.
        if "edited" in types and path.name not in (WORKFLOW.name, "org-pull-request.yml", "engine-api.yml"):
            names.append(data.get("name"))
    return sorted(names)


def test_every_workflow_on_pull_request_edited_starts_the_verdict():
    started = triggers(workflow())["workflow_run"]["workflows"]
    assert "Pull request edited" in started, started
    assert edited_workflows() and set(edited_workflows()) <= set(started), (edited_workflows(), started)


CONVENTIONS = "Conventions / Conventional Commits"


def test_a_conventions_check_that_failed_then_passed_on_the_same_head_passes(tmp_path):
    rules = rule({"context": CONVENTIONS}, {"context": "Scripts (self-tests)"})
    checks = [run(CONVENTIONS, "failure", rid=1), run("Scripts (self-tests)", rid=2), run(CONVENTIONS, "success", rid=3)]
    got = decide(rules, checks, tmp_path)
    assert got == {**got, "status": "completed", "conclusion": "success"}, got


def test_a_conventions_check_still_failed_after_the_edited_run_names_it(tmp_path):
    assert "Pull request edited" in triggers(workflow())["workflow_run"]["workflows"]
    rules = rule({"context": CONVENTIONS}, {"context": "Scripts (self-tests)"})
    checks = [run(CONVENTIONS, "success", rid=1), run("Scripts (self-tests)", rid=2), run(CONVENTIONS, "failure", rid=3)]
    got = decide(rules, checks, tmp_path)
    assert got == {**got, "status": "completed", "conclusion": "failure"}, got
    assert f"- failed: {CONVENTIONS}" in got["summary"], got["summary"]
    assert "- failed: Scripts (self-tests)" not in got["summary"], got["summary"]


def test_the_edited_trigger_widens_no_permission_environment_or_runner():
    data = workflow()
    assert "Pull request edited" in triggers(data)["workflow_run"]["workflows"]
    assert data.get("permissions") == {}, data.get("permissions")
    job = publish_job()
    # #1421 C6: the engine's rule reads the pull request and its issue, read only.
    assert job.get("permissions") == {"contents": "read", "checks": "read", "pull-requests": "read", "issues": "read"}, job.get("permissions")
    assert env_name(job) == "engine-merge"
    assert job.get("runs-on") == "ubuntu-latest"
    cond = " ".join(str(job.get("if", "")).split())
    # #1610: plus the engine's own runs, a workflow_run of "Pull request
    # engine" alone, whose head is its title.
    assert cond == ("github.event.workflow_run.event == 'pull_request' || "
                    "github.event.workflow_run.event == 'merge_group' || "
                    "(github.event.workflow_run.event == 'workflow_run' && "
                    "github.event.workflow.name == 'Pull request engine')"), cond
