"""#2049: a secret an accepted issue names, passed to a called workflow, is
refused. `no-widening.py` writes it as `job tests reads or passes (passes
DEPLOY_KEY), DEPLOY_KEY`; `autopilot.py`'s `workflows_named` must read
`(passes DEPLOY_KEY)` as the name DEPLOY_KEY, so the PRD that names it asks for
the line, and `workflows_runs_named` can then ask the second review."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


widening = load("no_widening_2049", "no-widening.py")
ap = load("autopilot_2049", "autopilot.py")

FILE = ".github/workflows/nightly.yml"
PRD = """### Problem

The `tests` job of `nightly.yml` cannot deploy.

### Scope

- The `tests` job of `.github/workflows/nightly.yml` is given the secret `DEPLOY_KEY`.

### Out of scope

- Nothing else.

### Acceptance criteria

- C1: Given the nightly run, when `tests` runs, then it has `DEPLOY_KEY`.

### Criticality

Normal
"""


def job(value, uses="./.github/workflows/tests.yml"):
    return {"uses": uses, "secrets": {"DEPLOY_KEY": value}} if value else {"uses": uses}


def lines_of(base_job, head_job):
    base = {"on": "push", "jobs": {"tests": base_job}}
    head = {"on": "push", "jobs": {"tests": head_job}}
    return widening.workflow_widens(base, head, FILE)


def test_a_secret_the_prd_names_is_named_when_passed_to_a_called_workflow():
    lines = lines_of(job(None), job("${{ secrets.DEPLOY_KEY }}"))
    assert lines and "DEPLOY_KEY" in lines[0], lines
    assert ap.workflows_named(lines, PRD) == lines


def test_a_secret_the_prd_does_not_name_is_still_refused_when_passed_to_a_called_workflow():
    lines = lines_of(job(None), job("${{ secrets.OTHER_KEY }}"))
    assert lines and "OTHER_KEY" in lines[0], lines
    assert ap.workflows_named(lines, PRD) == []


def test_the_second_review_is_asked_when_a_named_secret_is_passed_and_the_job_changes_what_it_runs():
    lines = lines_of(job(None), job("${{ secrets.DEPLOY_KEY }}"))
    lines.append(f"{FILE}: job tests changes what it runs, and holds a secret or a write permission")
    assert ap.workflows_runs_named(lines, PRD) == [FILE]
