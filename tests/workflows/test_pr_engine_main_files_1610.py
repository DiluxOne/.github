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


# C8: a description edited, or `review:full` added (read live when the
# review is due: on the next push, or on the edit auto-merge's rereview
# writes after adding it), is reviewed by main's files, once. The edit's
# `pull_request` run only records it; the engine's run of "Pull request
# edited" reviews it; nothing else does.
import importlib.util

PR_RUN = ROOT / "scripts/pr-run.py"
REVIEW = "./.github/workflows/claude-review.yml"


def pr_run():
    spec = importlib.util.spec_from_file_location("pr_run", PR_RUN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def calls_review(doc):
    return sorted(n for n, j in (doc.get("jobs") or {}).items() if str(j.get("uses") or "").endswith("/claude-review.yml"))


def test_c8_the_edit_s_run_only_records_it():
    doc = load(WF / "pull-request-edited.yml")
    assert on_of(doc) == {"pull_request": {"types": ["edited"]}}
    assert calls_review(doc) == []
    record = doc["jobs"]["record"]
    # Every edit is recorded (the title's or the description's), as every
    # edit started the review before.
    assert record.get("if", "github.event_name == 'pull_request'") == "github.event_name == 'pull_request'"
    assert "needs" not in record


def test_c8_no_pull_request_workflow_of_this_repository_reviews():
    for path in sorted(WF.glob("*.yml")):
        doc = load(path)
        if "pull_request" not in on_of(doc):
            continue
        for name in calls_review(doc):
            # The products' pipeline: never in DiluxOne/.github.
            assert path.name == "org-pull-request.yml", (path.name, name)
            assert "github.repository != 'DiluxOne/.github'" in doc["jobs"][name]["if"], name
    # An edit or a label never starts the push's pipeline: the edit has its
    # own, and `review:full` is read when the review is due.
    types = on_of(load(WF / "pull-request.yml"))["pull_request"]["types"]
    assert "edited" not in types and "labeled" not in types


def test_c8_the_engine_reviews_an_edit_from_main_once_per_head():
    doc = load(ENGINE)
    assert "Pull request edited" in on_of(doc)["workflow_run"]["workflows"]
    review = doc["jobs"]["review"]
    assert review["uses"] == REVIEW and review["with"]["central-ref"] == "main"
    assert review["with"]["action"] == "${{ needs.read.outputs.action }}"
    assert review["with"]["pr"] == "${{ needs.read.outputs.number }}"
    assert "needs.read.outputs.review == 'true'" in review["if"]
    # One run per head and pipeline, an edit's apart from a push's, never
    # cancelled: a later edit waits, it does not cut the review short.
    conc = doc["concurrency"]
    assert "github.event.workflow_run.head_sha" in conc["group"] and "github.event.workflow_run.name" in conc["group"]
    assert conc["cancel-in-progress"] is False


def _accept(jobs, action="edited", workflow="Pull request edited"):
    mod = pr_run()
    sha = "a" * 40
    pr = {"number": 7, "state": "open", "draft": False, "title": "feat: x", "author_association": "MEMBER",
          "head": {"sha": sha, "ref": "feat/7-x", "repo": {"full_name": "o/r"}},
          "base": {"sha": "b" * 40, "ref": "main"}, "user": {"login": "someone", "type": "User"},
          "labels": [{"name": "review:full"}]}
    run = {"event": "pull_request", "head_sha": sha, "head_repository": {"full_name": "o/r"}}
    return mod.accept("7", action, pr, run, workflow, "o/r", jobs, "bot[bot]")


def test_c8_an_edit_whose_conventions_pass_is_reviewed():
    got = _accept([{"name": "conventions / Conventions (branch, title, commits)", "conclusion": "success"},
                   {"name": "record", "conclusion": "success"}])
    assert (got["go"], got["kind"], got["review"], got["action"]) == ("true", "edited", "true", "edited")
    assert "review:full" in got["labels"].split(",")
    # The title unchanged, "Test first" skipped: the edit is still reviewed.
    got = _accept([{"name": "conventions / Conventions (branch, title, commits)", "conclusion": "success"},
                   {"name": "test-first / Test first", "conclusion": "skipped"}])
    assert got["review"] == "true"


def test_c8_an_edit_whose_conventions_fail_is_not_reviewed():
    got = _accept([{"name": "conventions / Conventions (branch, title, commits)", "conclusion": "failure"}])
    assert got["review"] == "false"


def test_c8_an_old_yaml_s_edit_that_reviewed_itself_is_not_reviewed_twice():
    got = _accept([{"name": "conventions / Conventions (branch, title, commits)", "conclusion": "success"},
                   {"name": "review / Claude review", "conclusion": "success"}])
    assert got["go"] == "false" and got.get("review") != "true"


def test_c8_review_full_is_read_live_for_the_engine_s_pull_request():
    text = (WF / "claude-review.yml").read_text(encoding="utf-8")
    assert re.search(r'FULL_LABEL=\$\(gh pr view "\$PR" --repo "\$GITHUB_REPOSITORY" --json labels', text)
    scope = next(s for j in load(WF / "claude-review.yml")["jobs"].values() for s in j.get("steps") or []
                 if s.get("id") == "scope")
    assert scope["env"]["PR"] == "${{ (inputs.pr || github.event.pull_request.number) }}"
    assert scope["env"]["ACTION"] == "${{ (inputs.action || github.event.action) }}"
