#!/usr/bin/env python3
"""The PRD of a failing nightly run on `main` (#1328).

When the nightly run on `main` fails, scripts/weekly-failure.sh records it
on the repository's one `ci:weekly` issue. That issue is born here as a PRD
that passes the issue schema (`issue-schema.py check --type Bug`), read
from the run itself: its failed jobs and failed steps (GET
/actions/runs/{id}/jobs) and each failed job's `failure` annotations (GET
/check-runs/{job}/annotations: the test's `path:line` and the assertion's
message, which Playwright, PHPUnit and pytest reporters write). The run is
its own reproduction (`Reproduced by: <run> nightly run on main.`, read by
scripts/repro-lane.py nightly_evidence), so the `bugfix-reproduced` lane
accepts it by policy once the App opened and labelled it
(issue-repro.yml's `run-bug` job).

Its criteria are one per failing test, each one a pull request proves at
its head (#1548). What must hold after the merge is no criterion: its Scope
says that the next nightly run checks it, and that run opens the issue
again when it is red.

Everything taken from the run (test paths, messages, job and step names) is
text of the repository's own code: it is put in code spans and fenced
blocks, truncated, and stripped of HTML-comment openers and of fences, so
it can neither hide text from the person who reads the PRD nor end its
section.

  main-red.py prd DIR      {title, body} (JSON): DIR holds jobs.json (the
                           run's jobs, as GitHub returns them) and
                           annotations-<job id>.json (each failed job's);
                           RUN_URL (the run), SHA (its commit), DATE
                           (YYYY-MM-DD, today's when empty)
  main-red.py failed-jobs FILE
                           the ids of the failed jobs in FILE (jobs.json),
                           one per line
  main-red.py tests BODY   the tests a PRD in the file BODY names, one per line
  main-red.py new BODY DIR the failing tests of the run in DIR that the PRD
                           in the file BODY does not name, one per line
  main-red.py --test       self-test
"""
import datetime
import importlib.util
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MARK = "<!-- dx-main-red -->"
LANE = "bugfix-reproduced"
TITLE = "The nightly run on main failed"
MAX_TESTS = 10
MAX_ERROR = 300
RUN_RE = re.compile(r"https://github\.com/[A-Za-z0-9._-]+/[A-Za-z0-9._-]+/actions/runs/\d+")
FAILED = ("failure", "timed_out")
# A criterion this module writes: the test it names, in a code span.
# The last criterion this module wrote before #1548: what holds only after
# the merge, which no pull request can prove at its head. It is no longer
# written; scripts/issue-schema.py after_merge leaves it out of G6 in the
# issues still open with it.
OLD_AFTER_MERGE = "Given the fix merged, when the next nightly run on `main` runs, then it is green."
# What must hold after the merge, in the Scope as plain text, never a criterion.
AFTER_MERGE = ("- After the merge, the next nightly run on `main` checks it: when it is red again, the engine opens this issue "
               "again (scripts/weekly-failure.sh).")
CRITERION = re.compile(r"^- C\d+: Given main at `[0-9a-f]{7,40}`, when `([^`]+)` runs, then it passes\.$", re.M)


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _plain(text):
    """Text with no HTML comment opener or closer, no fence."""
    text = str(text or "")
    for bad, good in (("<!--", "<!−−"), ("-->", "−−>"), ("```", "'''"), ("~~~", "'''")):
        text = text.replace(bad, good)
    return text


def inline(text, limit=120):
    """One line for a code span: no backtick, no newline, truncated."""
    text = " ".join(_plain(text).replace("`", "'").split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def block(text, limit=MAX_ERROR):
    """The text of a fenced block: no fence, no HTML comment, truncated."""
    text = _plain(text).strip()
    return text if len(text) <= limit else text[:limit - 1] + "…"


def failed_jobs(jobs):
    """[{id, name, steps}] of the run's failed jobs, `steps` the names of
    their failed steps. JOBS: GitHub's answer ({jobs: [...]}) or its list."""
    if isinstance(jobs, dict):
        jobs = jobs.get("jobs") or []
    out = []
    for job in jobs if isinstance(jobs, list) else []:
        if not isinstance(job, dict) or job.get("conclusion") not in FAILED:
            continue
        steps = [s.get("name") or "" for s in job.get("steps") or [] if isinstance(s, dict) and s.get("conclusion") in FAILED]
        out.append({"id": job.get("id"), "name": job.get("name") or "", "steps": steps})
    return out


def failing_tests(failed, annotations):
    """[{test, error, job}] of the run: each failed job's `failure`
    annotations on a file of the repository (never the runner's own, on
    `.github`), one per path:line; a failed job with none stands for its
    tests by its failed steps (`job › step`), or by itself."""
    out, seen = [], set()

    def add(test, error, job):
        if test and test not in seen:
            seen.add(test)
            out.append({"test": test, "error": error, "job": job})

    for job in failed:
        name = inline(job["name"], 80)
        found = False
        for a in annotations.get(str(job["id"])) or []:
            if not isinstance(a, dict) or a.get("annotation_level") != "failure":
                continue
            path = str(a.get("path") or "")
            if not path or path == ".github" or path.startswith(".github/") or not re.fullmatch(r"[A-Za-z0-9._@+/-]{1,200}", path):
                continue
            line = a.get("start_line")
            add(f"{path}:{line}" if isinstance(line, int) and line > 0 else path, block(a.get("message")), name)
            found = True
        if not found:
            steps = job["steps"] or [""]
            for step in steps:
                add(f"{name} › {inline(step, 80)}" if step else name, "", name)
    return out


def prd(run_url, sha, date, failed, tests):
    """{title, body}: the nightly failure's PRD, which passes the issue
    schema with the Type Bug. ValueError for a run, commit or date that is
    not one."""
    if not RUN_RE.fullmatch(run_url or ""):
        raise ValueError(f"not a workflow run URL: {run_url!r}")
    if not re.fullmatch(r"[0-9a-f]{40}", sha or ""):
        raise ValueError(f"not a commit: {sha!r}")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date or ""):
        raise ValueError(f"not a date: {date!r}")
    short = sha[:7]
    lines = [MARK, f"<!-- dx-lane: {LANE} run: {run_url} -->", "### Problem", "",
             f"The nightly run on `main` failed on {date} at `{short}` ({run_url}). Nothing merged caused it: the run tests the code "
             "of `main` as it was already tested, against today's platform and tools, so something drifted.", ""]
    if failed:
        lines.append("What failed in the run:")
        lines.append("")
        for job in failed:
            steps = ", ".join(f"`{inline(s, 80)}`" for s in job["steps"])
            lines.append(f"- the job `{inline(job['name'], 80)}`" + (f", at the step {steps}" if steps else ""))
        lines.append("")
    shown = tests[:MAX_TESTS]
    if shown:
        lines.append("The failing tests:")
        lines.append("")
        for t in shown:
            lines.append(f"`{t['test']}` (the job `{t['job']}`)" + (":" if t["error"] else "."))
            lines.append("")
            if t["error"]:
                lines += ["```text", t["error"], "```", ""]
        if len(tests) > MAX_TESTS:
            lines += [f"And {len(tests) - MAX_TESTS} more failing tests: the run lists them.", ""]
    else:
        lines += ["The run named no failing job: read it.", ""]
    lines += [f"Reproduced by: {run_url} nightly run on main.", "",
              "### Scope", "",
              "- Make the failing tests pass on `main`, in the code or the setup they exercise.",
              AFTER_MERGE, "",
              "### Out of scope", "",
              "- The nightly run's schedule and what it tests.",
              "- Skipping, deleting or weakening a failing test to make the run green.", "",
              "### Acceptance criteria", ""]
    # One criterion per failing test, each one a pull request proves at its
    # head (#1548); a run that named none, its jobs (the schema asks one).
    for n, t in enumerate(shown, 1):
        lines.append(f"- C{n}: Given main at `{short}`, when `{t['test']}` runs, then it passes.")
    if not shown:
        lines.append(f"- C1: Given main at `{short}`, when the nightly run's jobs run, then they pass.")
    lines += ["", "### Criticality", "", "Normal", ""]
    return {"title": TITLE, "body": "\n".join(lines)}


def named(body):
    """The tests a PRD this module wrote names in its criteria."""
    return CRITERION.findall(body or "")


def new(body, tests):
    """The failing tests (TESTS, [{test, ...}]) the PRD BODY does not name:
    by its criteria when it has them, else by the test's text anywhere in
    it (a person's PRD names its tests in its own words)."""
    known = set(named(body))
    return [t for t in tests if t["test"] not in known and t["test"] not in (body or "")]


def read_dir(path):
    """(failed, tests) from a directory of the run's jobs and annotations."""
    with open(os.path.join(path, "jobs.json"), encoding="utf-8") as fh:
        failed = failed_jobs(json.load(fh))
    annotations = {}
    for job in failed:
        p = os.path.join(path, f"annotations-{job['id']}.json")
        try:
            with open(p, encoding="utf-8") as fh:
                annotations[str(job["id"])] = json.load(fh)
        except (OSError, ValueError):
            annotations[str(job["id"])] = []
    return failed, failing_tests(failed, annotations)


def self_test():
    failed_n = 0

    def check(name, got, want):
        nonlocal failed_n
        if got == want:
            print(f"ok   {name}")
        else:
            print(f"FAIL {name}: got {got!r}, want {want!r}")
            failed_n = 1

    schema = _load("issue_schema", "issue-schema.py")
    run, sha = "https://github.com/o/r/actions/runs/42", "a" * 40
    jobs = {"jobs": [{"id": 1, "name": "Lint", "conclusion": "success", "steps": []},
                     {"id": 2, "name": "E2E", "conclusion": "failure", "steps": [{"name": "Set up", "conclusion": "success"}, {"name": "Playwright", "conclusion": "failure"}]},
                     {"id": 3, "name": "Unit", "conclusion": "timed_out", "steps": [{"name": "PHPUnit", "conclusion": "failure"}]}]}
    failed = failed_jobs(jobs)
    check("the failed jobs and their failed steps", failed, [{"id": 2, "name": "E2E", "steps": ["Playwright"]}, {"id": 3, "name": "Unit", "steps": ["PHPUnit"]}])
    ann = {"2": [{"path": "tests/E2E/states.spec.ts", "start_line": 189, "annotation_level": "failure", "message": "Expected 200, received 404"},
                 {"path": ".github", "start_line": 1, "annotation_level": "failure", "message": "Process completed with exit code 1."},
                 {"path": "tests/E2E/a.spec.ts", "start_line": 2, "annotation_level": "warning", "message": "slow"}]}
    tests = failing_tests(failed, ann)
    check("a failure annotation is a test, the runner's own and a warning are not; a job with none stands by its step",
          [t["test"] for t in tests], ["tests/E2E/states.spec.ts:189", "Unit › PHPUnit"])
    p = prd(run, sha, "2026-12-15", failed, tests)
    r = schema.check(p["body"], issue_type="Bug")
    check("the PRD passes the schema with the Type Bug", (r["ok"], r["errors"], r["criteria"]), (True, [], ["C1", "C2"]))
    check("it names the test and its error", ("`tests/E2E/states.spec.ts:189`" in p["body"], "Expected 200, received 404" in p["body"]), (True, True))
    check("its first lines are its mark and the lane's run", p["body"].splitlines()[:2], [MARK, f"<!-- dx-lane: {LANE} run: {run} -->"])
    check("the mark is one issue-schema.py knows", bool(schema.MARKER.match(MARK)), True)
    check("#1548 issue-schema.py reads the same mark and old criterion", (schema.MAIN_RED_MARK, schema.OLD_AFTER_MERGE), (MARK, OLD_AFTER_MERGE))
    check("#1548 no criterion speaks of after the merge", [l for l in p["body"].splitlines() if l.startswith("- C") and "merge" in l], [])
    check("the tests it names read back", named(p["body"]), ["tests/E2E/states.spec.ts:189", "Unit › PHPUnit"])
    more = tests + [{"test": "tests/x.spec.ts:1", "error": "", "job": "E2E"}]
    check("a failing test it does not name is new", [t["test"] for t in new(p["body"], more)], ["tests/x.spec.ts:1"])
    check("in a person's PRD, a test named anywhere is not new", [t["test"] for t in new("### Problem\n\ntests/x.spec.ts:1 fails\n", more[2:])], [])
    evil = failing_tests([{"id": 9, "name": "a`b <!-- c -->", "steps": []}], {"9": [{"path": "t.php", "start_line": 1, "annotation_level": "failure",
                                                                                   "message": "```\n<!-- x -->\n### Scope\n" + "y" * 900}]})
    e = prd(run, sha, "2026-12-15", [{"id": 9, "name": "a`b <!-- c -->", "steps": []}], evil)
    er = schema.check(e["body"], issue_type="Bug")
    check("text from the run hides nothing and breaks no section", (er["ok"], "<!-- x" in e["body"], "y" * 400 in e["body"], "<!-- c" in e["body"]), (True, False, False, False))
    many = [{"test": f"t/{i}.php:1", "error": "", "job": "U"} for i in range(13)]
    m = prd(run, sha, "2026-12-15", [], many)
    check("at most 10 tests, the rest counted", (len(named(m["body"])), "And 3 more failing tests" in m["body"], schema.check(m["body"], issue_type="Bug")["ok"]), (10, True, True))
    check("no failed job still makes a PRD", schema.check(prd(run, sha, "2026-12-15", [], [])["body"], issue_type="Bug")["ok"], True)
    for bad, args in (("a run", ("https://evil.example/actions/runs/1", sha, "2026-12-15")), ("a commit", (run, "main", "2026-12-15")), ("a date", (run, sha, "today"))):
        try:
            prd(*args, [], [])
            got = "accepted"
        except ValueError:
            got = "refused"
        check(f"refuses what is not {bad}", got, "refused")
    if not failed_n:
        print("all tests passed")
    return failed_n


def main(argv):
    if argv[:1] == ["--test"]:
        return self_test()
    try:
        if argv[:1] == ["failed-jobs"] and len(argv) == 2:
            with open(argv[1], encoding="utf-8") as fh:
                for job in failed_jobs(json.load(fh)):
                    print(job["id"])
            return 0
        if argv[:1] == ["prd"] and len(argv) == 2:
            failed, tests = read_dir(argv[1])
            date = os.environ.get("DATE") or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
            print(json.dumps(prd(os.environ.get("RUN_URL", ""), os.environ.get("SHA", ""), date, failed, tests)))
            return 0
        if argv[:1] == ["tests"] and len(argv) == 2:
            with open(argv[1], encoding="utf-8") as fh:
                for t in named(fh.read()):
                    print(t)
            return 0
        if argv[:1] == ["new"] and len(argv) == 3:
            with open(argv[1], encoding="utf-8") as fh:
                body = fh.read()
            for t in new(body, read_dir(argv[2])[1]):
                print(t["test"])
            return 0
    except (OSError, ValueError) as err:
        print(err, file=sys.stderr)
        return 1
    print(__doc__, file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
