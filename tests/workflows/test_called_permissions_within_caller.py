"""A called workflow asks for no more than its callers give (#1357).

GitHub refuses to start a run (`startup_failure`) whose called workflow has a
job asking for a permission the calling job does not give: the `split` job
of autopilot.yml once asked for `issues: read` while four callers gave
`contents: read` alone, and no check of the pull request started. This test
reads every workflow and workflow template, finds each job that calls one of
this repository's workflows (`./.github/workflows/X.yml` or
`DiluxOne/.github/.github/workflows/X.yml@ref`), and checks every job of X
against the calling job's permissions."""
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
LEVEL = {"none": 0, "read": 1, "write": 2}
SCOPES = ("actions", "attestations", "checks", "contents", "deployments", "discussions", "id-token",
          "issues", "models", "packages", "pages", "pull-requests", "repository-projects",
          "security-events", "statuses")


def grants(perms):
    """{scope: level} of a `permissions:` value, or None when it is absent
    (the job inherits, so it asks for nothing of its own)."""
    if perms is None:
        return None
    if perms == "read-all":
        return {s: 1 for s in SCOPES}
    if perms == "write-all":
        return {s: 2 for s in SCOPES}
    out = {s: 0 for s in SCOPES}
    for scope, level in (perms or {}).items():
        out[scope] = LEVEL[level]
    return out


def job_perms(wf, job):
    return grants(job["permissions"] if "permissions" in job else wf.get("permissions"))


def load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def called(uses):
    """The path of this repository's workflow USES calls, or None."""
    for prefix in ("./.github/workflows/", "DiluxOne/.github/.github/workflows/"):
        if uses.startswith(prefix):
            return WORKFLOWS / uses[len(prefix):].split("@")[0]
    return None


def wider(asked, given):
    """The scopes ASKED holds above GIVEN, as `scope: asked > given`."""
    inv = {v: k for k, v in LEVEL.items()}
    return [f"{s}: {inv[a]} > {inv[given.get(s, 0)]}" for s, a in asked.items() if a > given.get(s, 0)]


def problems(callers):
    """Every (caller, job of the called workflow, wider scopes) of CALLERS,
    paths of workflows, whose calling job gives less than a called job asks."""
    out = []
    for path in callers:
        wf = load(path)
        for name, job in (wf.get("jobs") or {}).items():
            target = called(job.get("uses") or "")
            if target is None:
                continue
            given = job_perms(wf, job)
            if given is None:
                continue  # the caller's own default, which this test cannot see
            cwf = load(target)
            for cname, cjob in (cwf.get("jobs") or {}).items():
                asked = job_perms(cwf, cjob)
                if asked and (w := wider(asked, given)):
                    out.append((f"{path.relative_to(ROOT)}:{name}", f"{target.name}:{cname}", w))
    return out


def all_callers():
    return sorted(WORKFLOWS.glob("*.yml")) + sorted((ROOT / "workflow-templates").glob("*.yml"))


def test_every_called_job_within_its_callers():
    assert problems(all_callers()) == []


def test_a_wider_called_job_is_found(tmp_path, monkeypatch):
    wfs = tmp_path / ".github" / "workflows"
    wfs.mkdir(parents=True)
    (wfs / "called.yml").write_text(
        "on: workflow_call\njobs:\n  split:\n    runs-on: x\n    permissions:\n      contents: read\n"
        "      issues: read\n    steps: [{run: 'true'}]\n  quiet:\n    runs-on: x\n    permissions: {}\n"
        "    steps: [{run: 'true'}]\n", encoding="utf-8")
    (wfs / "caller.yml").write_text(
        "on: push\njobs:\n  fix:\n    permissions:\n      contents: read\n"
        "    uses: ./.github/workflows/called.yml\n", encoding="utf-8")
    monkeypatch.setattr(__import__(__name__), "ROOT", tmp_path)
    monkeypatch.setattr(__import__(__name__), "WORKFLOWS", wfs)
    assert problems([wfs / "caller.yml"]) == [
        (".github/workflows/caller.yml:fix", "called.yml:split", ["issues: read > none"])]


@pytest.mark.parametrize("perms,expected", [("read-all", 1), ("write-all", 2), ({}, 0)])
def test_grants_shorthands(perms, expected):
    assert grants(perms)["issues"] == expected
