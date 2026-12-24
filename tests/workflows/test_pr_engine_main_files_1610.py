"""The pull request engine runs from main's files (#1610).

C2: a pull request whose own workflow files change the review, the merge
decision or the fix round runs main's: those jobs are in
pull-request-engine.yml, which starts on `workflow_run` (GitHub runs it from
the default branch, with the reusables it calls by `./`), and with
`central-ref: main` for the scripts; no `pull_request` workflow of this
repository calls them.
"""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / ".github/workflows"
ENGINE = WF / "pull-request-engine.yml"
MOVED = {"review": "claude-review.yml", "auto-merge": "auto-merge.yml", "autopilot-fix": "autopilot.yml",
         "assignee": "pull-request-assignee.yml", "waiting": "waiting-update.yml", "screenshots": "pr-screenshots.yml"}


def load(path):
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def on_of(doc):
    on = doc.get(True, doc.get("on"))
    return {on: None} if isinstance(on, str) else ({e: None for e in on} if isinstance(on, list) else on or {})


def test_c2_the_review_the_decision_and_the_round_run_on_workflow_run():
    assert ENGINE.is_file(), "no pull-request-engine.yml"
    doc = load(ENGINE)
    # workflow_run alone: GitHub runs it from the default branch's copy.
    assert set(on_of(doc)) == {"workflow_run"}
    assert on_of(doc)["workflow_run"]["workflows"] == ["Pull request", "Pull request edited"]
    for job, reusable in MOVED.items():
        j = doc["jobs"][job]
        # `./` on workflow_run is main's commit, never the pull request's.
        assert j["uses"] == f"./.github/workflows/{reusable}", job
        assert j["with"]["central-ref"] == "main", job


def test_c2_no_pull_request_workflow_calls_them():
    for path in (WF / "pull-request.yml", WF / "pull-request-edited.yml"):
        for name, job in load(path)["jobs"].items():
            uses = str(job.get("uses") or "")
            assert not any(uses.endswith(r) for r in MOVED.values()), (path.name, name, uses)


def test_c2_the_engine_never_checks_out_the_pull_request_for_its_own_scripts():
    doc = load(ENGINE)
    for name in ("read", "checks", "mirror"):
        for s in doc["jobs"][name]["steps"]:
            if str(s.get("uses", "")).startswith("actions/checkout@"):
                # The event's commit, main's: no ref, no repository of the pull request.
                assert "ref" not in s["with"] and "repository" not in s["with"], name
                assert s["with"]["persist-credentials"] is False, name


# C3: what runs the pull request's code (its tools, its scripts, its make,
# its tests), outside the engine's own checkout (.dx-central).
RUNS_ITS_CODE = re.compile(r"(?<![\w./$}-])(\./\w|scripts/|make\b|npm\b|npx\b|composer\b|vendor/|node_modules|pytest|phpunit)")
NOTICE = re.compile(r'"::(warning|error|notice)::[^"]*"')
COMMENT = re.compile(r"(^\s*|\s)#\s.*$")
# A shell variable's quoted value is a label, not a command it runs
# (auto-merge.yml's RULE="scripts/autopilot.py#dependabot-decide").
ASSIGNED = re.compile(r'\b[A-Z_][A-Z0-9_]*="[^"$`]*"')


def code_run(job):
    """The commands of JOB's steps that run the pull request's code."""
    found = []
    for s in job.get("steps") or []:
        for line in str(s.get("run") or "").splitlines():
            line = ASSIGNED.sub("", COMMENT.sub("", NOTICE.sub("", line)))
            if line.lstrip().startswith("#"):
                continue
            found += [line.strip() for _ in RUNS_ITS_CODE.finditer(line)]
    return found


def holds_secret(job):
    return "secrets." in yaml.safe_dump(job)


def test_c3_a_job_the_engine_starts_that_holds_a_secret_runs_no_code_of_the_pull_request():
    doc = load(ENGINE)
    # Its own jobs hold none.
    for name in ("read", "checks", "mirror"):
        assert not holds_secret(doc["jobs"][name]) and "secrets" not in doc["jobs"][name], name
    # The reusables it calls: each job that holds a secret runs main's
    # scripts only (.dx-central), never the pull request's.
    for job, reusable in MOVED.items():
        if job == "autopilot-fix":
            # The autopilot's own round on its own branch (the Spec's choice
            # (a)): dilux-bot's pull requests only, never a fork's.
            assert "needs.read.outputs.autopilot == 'true'" in doc["jobs"][job]["if"]
            continue
        called = load(WF / reusable)
        for name, j in called["jobs"].items():
            if holds_secret(j):
                assert not code_run(j), (reusable, name, code_run(j)[:3])


def test_c3_the_jobs_that_run_its_code_hold_no_secret():
    # The screenshots' `take` and G7's `repro` run the pull request's code:
    # with no secret, a read-only token, on GitHub's fresh runner.
    for reusable, name in (("pr-screenshots.yml", "take"), ("auto-merge.yml", "repro")):
        j = load(WF / reusable)["jobs"][name]
        assert not holds_secret(j), (reusable, name)
        assert all(v in ("read", "none") for v in j["permissions"].values()), (reusable, name)
