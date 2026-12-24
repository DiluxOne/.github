"""#1080: DiluxOne/.github merges through the merge queue, so every check
main's rulesets require reports in the queue's group under the same name.

C1: on `merge_group`, pull-request.yml produces each required context: the
cheap checks run on the group's head, the conventions' own job reports
skipped (a required check counts it as passed), and the checks decided on
each pull request pass from merge-queue.yml, which runs on a group alone.
C2: merge-queue.yml's jobs check nothing out and read no secret, and no job
that runs on a group reads one.

The jobs that run are worked out from each job's `if:` and `needs:` as the
runner decides them (a job whose `if:` has no status function runs only
when every job it needs succeeded), and a called workflow's check is
`<caller job> / <its job's name>`; a skipped caller reports under its own
name alone."""
import re
from pathlib import Path

import yaml

from steps import evaluate

ROOT = Path(__file__).resolve().parents[2]
FLOWS = ROOT / ".github" / "workflows"
# Ruleset "main" (set by hand) and ruleset "own checks" (repos.yml
# `required-checks`, written by `sync-repos.py own-checks`).
MAIN = ["conventions / Conventions (branch, title, commits)", "conventions / Docs (links and names)",
        "actionlint", "review / Claude review"]
PER_PULL_REQUEST = ["review / Claude review", "test-first / Test first", "security-gate / Security gate"]
STATUS = ("always()", "failure()", "cancelled()", "success()")


def workflow(name):
    return yaml.safe_load((FLOWS / name).read_text(encoding="utf-8"))


def triggers(wf):
    return wf.get("on", wf.get(True))


def required():
    conf = yaml.safe_load((ROOT / "repos.yml").read_text(encoding="utf-8"))
    return MAIN + conf["repos"][".github"]["required-checks"]


class Event(dict):
    """An event's context: what a test names, '' for any other path."""

    def __contains__(self, key):
        return True

    def __missing__(self, key):
        return ""


def runs(job, ctx, results):
    cond = str(job.get("if", "")).strip()
    if cond.startswith("${{") and cond.endswith("}}"):
        cond = cond[3:-2]
    needs = job.get("needs", [])
    needs = [needs] if isinstance(needs, str) else needs
    if not any(s in cond for s in STATUS) and any(results[n] != "success" for n in needs):
        return False
    ended = {f"needs.{n}.result": results[n] for n in needs}
    return not cond or bool(evaluate(cond, Event({**ctx, **ended})))


def order(jobs):
    done, out = set(), []
    while len(out) < len(jobs):
        for name, job in jobs.items():
            needs = job.get("needs", [])
            needs = [needs] if isinstance(needs, str) else needs
            if name not in done and all(n in done for n in needs):
                done.add(name)
                out.append(name)
    return out


def checks(wf, ctx):
    """[(check name, conclusion, job)] the workflow reports on CTX's event,
    every job that runs taken as succeeding."""
    jobs, results, out = wf["jobs"], {}, []
    for name in order(jobs):
        job = jobs[name]
        ran = runs(job, ctx, results)
        results[name] = "success" if ran else "skipped"
        label = job.get("name", name)
        if "uses" in job and ran:
            called = workflow(Path(job["uses"]).name)
            for sub, conclusion, cjob in checks(called, ctx):
                out.append((f"{label} / {sub}", conclusion, cjob))
        else:
            out.append((label, results[name], job))
    return out


def merge_group():
    return Event({"github.event_name": "merge_group", "github.repository": "DiluxOne/.github"})


def pull_request(action="synchronize"):
    return Event({"github.event_name": "pull_request", "github.event.action": action,
                  "github.repository": "DiluxOne/.github"})


def on_a_group():
    """[(check, conclusion, job)] of every workflow that runs on a group."""
    out = []
    for path in sorted(FLOWS.glob("*.yml")):
        wf = workflow(path.name)
        if "merge_group" in (triggers(wf) or {}):
            out += checks(wf, merge_group())
    return out


def test_the_pipeline_and_the_queues_workflow_run_on_a_merge_group():
    assert triggers(workflow("pull-request.yml"))["merge_group"] == {"types": ["checks_requested"]}
    # merge-queue.yml runs on a group alone: on a pull request no second
    # check carries the names of its jobs.
    assert triggers(workflow("merge-queue.yml")) == {"merge_group": {"types": ["checks_requested"]}}


def test_c1_every_required_check_reports_on_a_merge_group_under_its_name():
    got = on_a_group()
    for context in required():
        found = [c for c in got if c[0] == context]
        assert len(found) == 1, (context, [c[0] for c in got])
        assert found[0][1] in ("success", "skipped"), found[0]
    names = dict((c[0], c[1]) for c in got)
    # The cheap checks really run on the group's head.
    for context in ("conventions / Docs (links and names)", "actionlint", "Scripts (self-tests)"):
        assert names[context] == "success", context
    # The checks decided per pull request pass from merge-queue.yml.
    queue = workflow("merge-queue.yml")["jobs"]
    assert sorted(j["name"] for j in queue.values()) == sorted(PER_PULL_REQUEST)
    for context in PER_PULL_REQUEST:
        assert names[context] == "success", context


def test_c2_the_per_pull_request_checks_pass_with_no_checkout_and_no_secret():
    wf = workflow("merge-queue.yml")
    assert wf["permissions"] == {}
    for name, job in wf["jobs"].items():
        assert "uses" not in job and "secrets" not in job, name
        assert job["permissions"] == {}, name
        assert all("uses" not in s for s in job["steps"]), name
        assert "secrets." not in yaml.safe_dump(job), name


def names_secret(job):
    """A `secrets.` expression in JOB; scripts/pr-secrets.py is a file's name."""
    return bool(re.search(r"(?<![\w./-])secrets\.", yaml.safe_dump(job)))


def test_c2_nothing_that_runs_on_a_merge_group_reads_a_secret():
    for path in sorted(FLOWS.glob("*.yml")):
        wf = workflow(path.name)
        if "merge_group" not in (triggers(wf) or {}):
            continue
        ctx, results = merge_group(), {}
        for name in order(wf["jobs"]):
            job = wf["jobs"][name]
            ran = runs(job, ctx, results)
            results[name] = "success" if ran else "skipped"
            if not ran:
                continue
            assert "secrets" not in job and not names_secret(job), (path.name, name)
            if "uses" in job:
                for sub, conclusion, cjob in checks(workflow(Path(job["uses"]).name), ctx):
                    if conclusion == "success":
                        assert not names_secret(cjob), (path.name, name, sub)


def test_the_pull_requests_pipeline_is_unchanged():
    """On a pull request each required check is reported once, by the job
    that decides it; the jobs that skip a group still run there."""
    jobs = workflow("pull-request.yml")["jobs"]
    for name in ("scripts-macos",):
        assert runs(jobs[name], pull_request(), {n: "success" for n in jobs}), name
        assert not runs(jobs[name], merge_group(), {n: "success" for n in jobs}), name
    # #1610: the review and the merge decision run in pull-request-engine.yml,
    # on the pull request's runs alone: never on a group's.
    engine = workflow("pull-request-engine.yml")["jobs"]
    assert engine["read"]["if"] == "github.event.workflow_run.event == 'pull_request'"
    names = [c[0] for c in checks(workflow("pull-request.yml"), pull_request())]
    for context in ("conventions / Conventions (branch, title, commits)", "conventions / Docs (links and names)",
                    "actionlint", "Scripts (self-tests)", "test-first / Test first",
                    "security-gate / Security gate"):
        assert names.count(context) == 1, context
