"""No secret in a workflow whose YAML is the pull request's own (#1610).

C1: the `pull_request` workflows of DiluxOne/.github (pull-request.yml and
pull-request-edited.yml) hand none of the engine's keys or a Claude token
to any job: no `secrets: inherit`, no `secrets:` map, no `secrets.` in any
expression of a job (a reusable they call reads only what they pass).
Every job that needs one runs in pull-request-engine.yml, on workflow_run.
"""
import re
from pathlib import Path

import pytest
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
    return found | set(re.findall(r"(?<![\w./-])secrets\.([A-Za-z0-9_]+)", text))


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


# C7: scripts/pr-secrets.py, run by the actionlint job of pull-request.yml,
# fails a workflow of this repository that starts on `pull_request` and
# hands a job a secret, naming the file and the job. The jobs it does not
# hold yet are a list in the script, each with its reason, that only
# shrinks (the maintainer's answer on #1625, 2026-12-24).
import importlib.util
import subprocess
import sys

SCRIPT = ROOT / "scripts/pr-secrets.py"

# The list as it is today. It may lose entries, never gain one.
NOT_YET = {
    ("issues.yml", "triage"), ("issues.yml", "repro"), ("issues.yml", "repro-triaged"),
    ("issues.yml", "accepted"), ("issues.yml", "claim"), ("issues.yml", "waiting"),
    ("issues.yml", "autopilot-sweep"),
    ("org-pull-request.yml", "assignee"), ("org-pull-request.yml", "wake-vm"),
    ("org-pull-request.yml", "review"), ("org-pull-request.yml", "auto-merge"),
    ("org-pull-request.yml", "waiting"), ("org-pull-request.yml", "screenshots"),
    ("org-pull-request.yml", "autopilot-fix"), ("org-pull-request.yml", "autopilot-queue"),
    ("runner-image.yml", "build"),
}


def script():
    spec = importlib.util.spec_from_file_location("pr_secrets", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, cwd=ROOT)


def write(tmp_path, name, text):
    d = tmp_path / ".github/workflows"
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(text, encoding="utf-8")
    return d


def test_c7_this_repository_passes():
    r = run("check")
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize("job", [
    "    secrets: inherit\n    uses: ./.github/workflows/x.yml\n",
    "    secrets:\n      key: ${{ secrets.DILUX_BOT_PRIVATE_KEY }}\n    uses: ./.github/workflows/x.yml\n",
    "    runs-on: ubuntu-latest\n    steps:\n      - run: echo hi\n        env:\n          T: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}\n",
    "    runs-on: ubuntu-latest\n    if: secrets.X != ''\n    steps:\n      - run: echo hi\n",
    "    uses: ./.github/workflows/x.yml\n    with:\n      k: ${{ secrets['DX_GATE_PRIVATE_KEY'] }}\n",
])
def test_c7_a_pull_request_workflow_that_names_a_secret_fails_naming_file_and_job(tmp_path, job):
    d = write(tmp_path, "new-pr.yml", "on:\n  pull_request:\njobs:\n  ok:\n    runs-on: ubuntu-latest\n    steps:\n      - run: true\n  leaky:\n" + job)
    r = run("check", "--dir", str(d))
    assert r.returncode == 1, r.stdout + r.stderr
    out = r.stdout + r.stderr
    assert "new-pr.yml" in out and "`leaky`" in out and "`ok`" not in out, out


@pytest.mark.parametrize("on", ["on: pull_request\n", "on: [push, pull_request]\n", "on:\n  pull_request:\n    types: [opened]\n"])
def test_c7_every_form_of_on_is_read(tmp_path, on):
    d = write(tmp_path, "a.yml", on + "jobs:\n  j:\n    secrets: inherit\n    uses: ./x.yml\n")
    r = run("check", "--dir", str(d))
    assert r.returncode == 1 and "a.yml" in r.stdout + r.stderr and "`j`" in r.stdout + r.stderr


def test_c7_a_workflow_that_does_not_start_on_pull_request_is_not_its_concern(tmp_path):
    d = write(tmp_path, "b.yml", "on:\n  workflow_call:\n  push:\njobs:\n  j:\n    secrets: inherit\n    uses: ./x.yml\n")
    assert run("check", "--dir", str(d)).returncode == 0


def test_c7_a_job_of_the_list_in_another_file_is_not_exempt(tmp_path):
    # The list names a file and a job: a `claim` job of a new workflow fails.
    d = write(tmp_path, "c.yml", "on: pull_request\njobs:\n  claim:\n    secrets: inherit\n    uses: ./x.yml\n")
    r = run("check", "--dir", str(d))
    assert r.returncode == 1 and "c.yml" in r.stdout + r.stderr and "`claim`" in r.stdout + r.stderr


def test_c7_a_listed_job_that_holds_no_secret_any_more_must_leave_the_list(tmp_path):
    d = write(tmp_path, "issues.yml", "on: pull_request\njobs:\n  claim:\n    runs-on: ubuntu-latest\n    steps:\n      - run: true\n")
    r = run("check", "--dir", str(d))
    assert r.returncode == 1 and "issues.yml" in r.stdout + r.stderr and "`claim`" in r.stdout + r.stderr


def test_c7_the_list_only_shrinks_and_says_why():
    listed = script().NOT_YET
    assert set(listed) <= NOT_YET, sorted(set(listed) - NOT_YET)
    for key, why in listed.items():
        assert isinstance(why, str) and len(why) > 20, key
    for job in ("claim", "waiting", "autopilot-sweep"):
        if ("issues.yml", job) in listed:
            # Not a safe job: it does receive one today (rule 8's finding).
            assert "does receive a secret on a same-repository pull request" in listed[("issues.yml", job)], job


def test_c7_ci_runs_it_and_its_self_test():
    jobs = load(WF / "pull-request.yml")["jobs"]
    lint = "\n".join(str(s.get("run") or "") for s in jobs["actionlint"]["steps"])
    assert "python3 scripts/pr-secrets.py check" in lint
    scripts = "\n".join(str(s.get("run") or "") for j in jobs.values() for s in j.get("steps") or [])
    assert "python3 scripts/pr-secrets.py --test" in scripts


def test_c7_its_self_test_passes():
    r = run("--test")
    assert r.returncode == 0, r.stdout + r.stderr


def test_a_workflow_with_a_key_twice_fails_naming_file_and_key(tmp_path):
    """A merge that repeats a workflow's text (efbf5d6, the engine) leaves
    each top-level key twice: GitHub rejects the file, while yaml.safe_load
    keeps the last copy in silence, so the check refuses it whatever its `on`."""
    once = (WF / "pull-request-engine.yml").read_text(encoding="utf-8")
    d = write(tmp_path, "pull-request-engine.yml", once + once)
    r = run("check", "--dir", str(d))
    assert r.returncode == 1 and "pull-request-engine.yml" in r.stdout and "`name` is duplicated" in r.stdout


def test_every_workflow_has_each_key_once():
    r = run("check")
    assert "duplicated" not in r.stdout, r.stdout
