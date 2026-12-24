"""No secret in a workflow whose YAML is the pull request's own (#1610).

C1: the `pull_request` workflows of DiluxOne/.github (pull-request.yml and
pull-request-edited.yml) hand none of the engine's keys or a Claude token
to any job: no `secrets: inherit`, no `secrets:` map, no `secrets.` in any
expression of a job (a reusable they call reads only what they pass).
Every job that needs one runs in pull-request-engine.yml, on workflow_run.
"""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / ".github/workflows"
KEYS = ("DILUX_BOT_PRIVATE_KEY", "DX_GATE_PRIVATE_KEY", "DILUX_RELEASE_PRIVATE_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY")


def load(path):
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def on_of(doc):
    on = doc.get(True, doc.get("on"))
    if isinstance(on, str):
        return {on: None}
    if isinstance(on, list):
        return {e: None for e in on}
    return on or {}


def pull_request_workflows():
    return sorted(p for p in WF.glob("*.yml") if "pull_request" in on_of(load(p)))


def secrets_of(job):
    """Every secret a job receives: its `secrets:` (a reusable reads only
    what its caller passes) and the `secrets.` of its expressions."""
    found = set()
    sec = job.get("secrets")
    if sec == "inherit":
        found.add("inherit")
    elif isinstance(sec, dict):
        found |= set(sec)
    text = yaml.safe_dump({k: v for k, v in job.items() if k != "secrets"})
    return found | set(re.findall(r"secrets\.([A-Za-z0-9_]+)", text))


def test_c1_the_pull_request_pipeline_holds_no_secret():
    names = [p.name for p in pull_request_workflows()]
    assert "pull-request.yml" in names and "pull-request-edited.yml" in names
    for path in (WF / "pull-request.yml", WF / "pull-request-edited.yml"):
        for name, job in (load(path).get("jobs") or {}).items():
            got = secrets_of(job)
            assert not got, f"{path.name} job `{name}` receives {sorted(got)}"


def test_c1_no_key_or_claude_token_is_named_in_their_text():
    for path in (WF / "pull-request.yml", WF / "pull-request-edited.yml"):
        text = "\n".join(line for line in path.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#"))
        for key in KEYS:
            assert key not in text, f"{path.name} names {key}"
        assert "secrets: inherit" not in text, path.name


def test_c1_the_jobs_that_held_them_left_and_a_record_stays():
    for path, gone in ((WF / "pull-request.yml", ("assignee", "review", "auto-merge", "autopilot-fix", "waiting", "screenshots")),
                       (WF / "pull-request-edited.yml", ("assignee", "review", "auto-merge", "autopilot-fix"))):
        jobs = load(path)["jobs"]
        assert not set(gone) & set(jobs), (path.name, sorted(set(gone) & set(jobs)))
        record = jobs["record"]
        assert record["permissions"] == {} and "secrets" not in record
        assert not any("checkout" in str(s.get("uses", "")) for s in record["steps"])
        write = next(s for s in record["steps"] if "run" in s)
        assert "${{" not in write["run"]
        assert write["env"] == {"NUMBER": "${{ github.event.pull_request.number }}", "ACTION": "${{ github.event.action }}"}
        upload = [s for s in record["steps"] if str(s.get("uses", "")).startswith("actions/upload-artifact@")]
        assert len(upload) == 1 and upload[0]["with"]["name"] == "pull-request-event"


def test_c1_the_engine_holds_them_and_runs_on_workflow_run():
    doc = load(WF / "pull-request-engine.yml")
    assert on_of(doc) == {"workflow_run": {"workflows": ["Pull request", "Pull request edited"], "types": ["completed"]}}
    jobs = doc["jobs"]
    for name in ("assignee", "review", "auto-merge", "autopilot-fix", "waiting", "screenshots"):
        assert name in jobs, name
    for name in ("read", "checks", "mirror"):
        assert "secrets" not in jobs[name] and "secrets." not in yaml.safe_dump(jobs[name]), name
