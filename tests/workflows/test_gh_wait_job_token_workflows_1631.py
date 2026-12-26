"""#1631 C5: the job's own token reaches gh-wait.sh through the `--install`
step of the jobs that read their own repository, from `github.token`, and
no permission is wider: every `permissions:` of the six workflows, of the
workflow templates and of the callers equals today's (a snapshot, by
digest; a person who widens one on purpose updates it here, in a pull
request a person merges)."""
import hashlib
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
FLOWS = ROOT / ".github" / "workflows"
SIX = ("claude-review.yml", "review-reply.yml", "issue-triage.yml", "issue-repro.yml",
       "auto-merge.yml", "issue-accepted.yml")
TOKEN = "${{ github.token }}"

# The jobs whose reads of their own repository use the job's token.
WITH_TOKEN = {
    "claude-review.yml": ("head", "review", "second-review"),
    "review-reply.yml": ("answer", "others", "credits", "reply"),
    "issue-triage.yml": ("triage",),
    "issue-repro.yml": ("write", "report"),
    "auto-merge.yml": ("decide",),
    "issue-accepted.yml": ("rerun",),
}
# Left on dilux-bot's token: their job grants none of these reads
# (`permissions: {}`), listed in the pull request.
WITHOUT = {
    "claude-review.yml": ("rate-limited",),
    "auto-merge.yml": ("rate-limited",),
    "issue-accepted.yml": ("ready", "unseal", "answer", "receipt", "release", "decision"),
}

# Today's permissions (#1631's base), a digest of each file's workflow and
# job `permissions:` blocks. #1610 moved the jobs with a secret out of
# pull-request.yml and pull-request-edited.yml into pull-request-engine.yml
# (workflow_run, main's files); its `checks` and `mirror` jobs add
# `checks: write` on GITHUB_TOKEN, named in the pull request.
SNAPSHOT = {
    ".github/workflows/auto-merge.yml": "1a5a5c042f82a20f",
    ".github/workflows/claude-review.yml": "6fa828859060b743",
    ".github/workflows/issue-accepted.yml": "44ec45bc7e36d8e5",
    ".github/workflows/issue-repro.yml": "d14ed440b94fe449",
    # #1508: the `own` job (no `permissions:` of its own, dilux-bot's token
    # with contents: write for the seal) is gone; nothing else changed.
    ".github/workflows/issue-triage.yml": "2310628168120f25",
    ".github/workflows/issues.yml": "d51e625bd5bfe68c",  # #1749: verdict-again, actions: write
    ".github/workflows/org-pull-request.yml": "f36d8f72aab0583e",
    ".github/workflows/pull-request-comments.yml": "dabaa08febbfc7ff",
    ".github/workflows/pull-request-edited.yml": "1fcaae0f3ba6e1f4",
    ".github/workflows/pull-request-engine.yml": "d01a875834ae4d78",
    ".github/workflows/pull-request.yml": "6f939d1ff9a36d48",
    ".github/workflows/review-reply.yml": "ab1783920202459f",
    "workflow-templates/issues-fork.yml": "48cbcbd76f79ea38",
    "workflow-templates/issues.yml": "9acac011943d7932",
    "workflow-templates/nightly-review.yml": "c786b8f5b21b67b5",
    "workflow-templates/plugin-checks-ai.yml": "9c76deb2736802a5",
    "workflow-templates/plugin-checks-wp.yml": "192b81ff9837c20a",
    "workflow-templates/pull-request-comments.yml": "dabaa08febbfc7ff",
    "workflow-templates/release-ai.yml": "e5bab1f85ec8abde",
    "workflow-templates/release-wp.yml": "1546210def812291",
    "workflow-templates/security-fix.yml": "4ab71bceab0b75b4",
    "workflow-templates/security-patch.yml": "6c1f86895a9f4b40",
    "workflow-templates/svn-auth-check-wp.yml": "5baa6cd9187eac29",
    "workflow-templates/test-pull-request.yml": "727ec10f20d0d487",
    # #1662: on workflow_run, main's files; `checks: write` on GITHUB_TOKEN puts its jobs' checks on the head.
    # #1421 C8: its `merged-note` job reads contents alone (dilux-bot's token writes the note).
    ".github/workflows/pull-request-engine.yml": "d01a875834ae4d78",
}
CALLS = re.compile(r"uses: .*\b(%s)\b" % "|".join(re.escape(s) for s in SIX))


def jobs(name):
    return yaml.safe_load((FLOWS / name).read_text())["jobs"]


def installs(job):
    return [s for s in job.get("steps") or [] if "gh-wait.sh" in s.get("run", "") and "--install" in s.get("run", "")]


def test_c5_each_install_step_passes_the_jobs_token():
    for name, names in WITH_TOKEN.items():
        flow = jobs(name)
        for job in names:
            steps = installs(flow[job])
            assert len(steps) == 1, (name, job)
            assert (steps[0].get("env") or {}).get("DX_JOB_TOKEN") == TOKEN, (name, job)
    for name, names in WITHOUT.items():
        flow = jobs(name)
        for job in names:
            assert flow[job].get("permissions") == {} or "permissions" not in flow[job], (name, job)
            assert "DX_JOB_TOKEN" not in json.dumps(flow[job]), (name, job)


def test_c5_the_token_is_given_to_the_install_step_alone():
    for name in SIX:
        for job_name, job in jobs(name).items():
            for step in job.get("steps") or []:
                if "DX_JOB_TOKEN" in json.dumps(step):
                    assert step in installs(job), (name, job_name, step.get("name"))
                    assert job_name in WITH_TOKEN.get(name, ()), (name, job_name)


def permissions(rel):
    doc = yaml.safe_load((ROOT / rel).read_text()) or {}
    out = {"<workflow>": doc.get("permissions", "<none>")}
    for name, job in (doc.get("jobs") or {}).items():
        out[name] = job.get("permissions", "<none>")
    return out


def test_c5_no_permission_is_wider_than_today():
    files = {f"workflow-templates/{p.name}" for p in (ROOT / "workflow-templates").glob("*.yml")}
    files |= {f".github/workflows/{s}" for s in SIX}
    files |= {f".github/workflows/{p.name}" for p in FLOWS.glob("*.yml") if CALLS.search(p.read_text())}
    assert files <= set(SNAPSHOT), sorted(files - set(SNAPSHOT))
    for rel in sorted(SNAPSHOT):
        got = permissions(rel)
        digest = hashlib.sha256(json.dumps(got, sort_keys=True).encode()).hexdigest()[:16]
        assert digest == SNAPSHOT[rel], f"{rel}: its permissions changed: {json.dumps(got, sort_keys=True)}"
