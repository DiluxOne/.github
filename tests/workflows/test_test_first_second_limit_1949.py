"""#1949: a test that could not run (`limit`) runs once more in the same run
of "Test first". Here the steps of test-first.yml run one after the other as
GitHub runs them (`run`, `left`, `again`, `gather`), each through
tests/workflows/steps.py with the real scripts/test-first.py; only the
sandbox (scripts/repro-run.sh) is stood in, and answers what each test gave
in each pass."""
import json
import subprocess
from pathlib import Path

from steps import run, step, workflow

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = "test-first.yml"
A, B = "tests/unit/test_a.py", "tests/unit/test_b.py"
RUN_STEP = "Each test at the base and at the head"
# The sandbox: `run-ref REF TEST OUT` answers the line of $OUTCOMES for this
# pass, this side and this test, and says why when it could not run.
SANDBOX = """#!/usr/bin/env bash
side=base; [ "$2" = "$HEAD" ] && side=head
echo "$PASS $side $3" >> "$ASKED"
outcome=$(jq -r --arg k "$PASS $side $3" '.[$k] // "passed"' "$OUTCOMES")
if [ "$outcome" = limit ]; then
  mkdir -p "$4"
  echo "Setting up took longer than the way's 15 minutes (pass $PASS)." > "$4/reason.txt"
  echo "Error: too slow" > "$4/output-tail.txt"
fi
echo "outcome=$outcome"
"""


class Run:
    """One run of the workflow's jobs for TESTS; OUTCOMES: {"<pass> <side>
    <test>": outcome}, the pass 1 (`run`) or 2 (`again`), `passed` when left
    out."""

    def __init__(self, tmp_path, tests, outcomes):
        self.tmp, self.tests = tmp_path, [{"test": t, "way": "py", "sandbox": "", "spec": {"minutes": 1}} for t in tests]
        work = tmp_path / "work"
        scripts = work / ".dx-central" / "scripts"
        scripts.mkdir(parents=True)
        for entry in (ROOT / "scripts").iterdir():
            if entry.name != "repro-run.sh":
                (scripts / entry.name).symlink_to(entry)
        (scripts / "repro-run.sh").write_text(SANDBOX, encoding="utf-8")
        self.asked = tmp_path / "asked"
        self.asked.write_text("")
        (tmp_path / "outcomes.json").write_text(json.dumps(outcomes), encoding="utf-8")
        git = ["git", "-C", str(work), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
        subprocess.run([*git, "init", "-q", "."], check=True)
        for message in ("base", "head"):
            subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", message], check=True)
        self.base, self.head = (subprocess.run([*git, "rev-parse", ref], check=True, capture_output=True, text=True).stdout.strip()
                                for ref in ("HEAD^", "HEAD"))

    def step(self, job, name, **exprs):
        plan = json.dumps(self.tests)
        s = step(WORKFLOW, name, job)
        # The expressions of the workflow's own env:, so a variable the step
        # does not pass never reaches the script.
        known = {"needs.plan.outputs.tests": plan, "needs.plan.outputs.type": "fix", "needs.plan.outputs.jobs": "1",
                 "needs.plan.outputs.base": self.base, "needs.plan.outputs.head": self.head, "runner.temp": str(self.tmp / "temp")}
        return run(s, self.tmp, exprs={**known, **exprs},
                   env={"PASS": "2" if job == "again" else "1", "ASKED": str(self.asked), "OUTCOMES": str(self.tmp / "outcomes.json")})

    def shards(self, job, shards):
        return [self.step(job, RUN_STEP, **{"toJSON(matrix.shard.tests)": json.dumps(s["tests"]), "matrix.shard.id": str(s["id"])}) for s in shards]

    def go(self):
        """Every job, in the order `needs:` gives them."""
        self.first = self.shards("run", [{"id": 0, "tests": self.tests}])
        self.left = self.step("left", "left")
        # `again` is not started with nothing left (its `if:`).
        self.again = self.shards("again", json.loads(self.left.output["shards"])) if self.left.output["count"] != "0" else []
        self.gather = self.step("gather", "verdict")
        return self

    def runs_of(self, test):
        return [line for line in self.asked.read_text().splitlines() if line.endswith(f" {test}")]


# C1 -------------------------------------------------------------------------

def test_a_slow_set_up_at_the_base_runs_once_more_and_its_second_result_is_read(tmp_path):
    r = Run(tmp_path, [A, B], {f"1 base {A}": "limit", f"2 base {A}": "reproduced", f"1 base {B}": "reproduced"}).go()
    assert r.runs_of(A) == [f"1 base {A}", f"1 head {A}", f"2 base {A}", f"2 head {A}"]
    assert r.runs_of(B) == [f"1 base {B}", f"1 head {B}"], "a test that gave a result never runs again"
    assert [a.code for a in r.again] == [0], r.again[0].stdout + r.again[0].stderr
    assert (r.gather.code, r.gather.output.get("ok")) == (0, "true"), r.gather.stdout
    assert f"`{A}`, `{B}` fails at the base and passes at the head" in r.gather.stdout


# C2 -------------------------------------------------------------------------

def test_a_second_limit_fails_the_check_and_the_job_that_ran_it(tmp_path):
    r = Run(tmp_path, [A, B], {f"1 base {A}": "limit", f"2 base {A}": "limit", f"1 base {B}": "reproduced"}).go()
    # The check says what it says today, with the second run's reason.
    assert r.gather.code == 1 and r.gather.output.get("ok") == "false"
    assert f"`{A}` could not run at the base: Setting up took longer than the way's 15 minutes (pass 2)." in r.gather.stdout
    # No third try in the run: two passes, each side once.
    assert r.runs_of(A) == [f"1 base {A}", f"1 head {A}", f"2 base {A}", f"2 head {A}"]
    # The first pass stays green; the second is a failed job, so GitHub's
    # "re-run failed jobs" runs the test again, not only its verdict.
    assert [ran.code for ran in r.first] == [0]
    assert [ran.code for ran in r.again] == [1], r.again[0].stdout + r.again[0].stderr
    # Its results are written and printed all the same.
    results = json.loads((tmp_path / "temp" / "test-first" / "results-again-0.json").read_text())
    assert [(x["test"], x["base"], x["head"]) for x in results["results"]] == [(A, "limit", "passed")]
    assert f"| `{A}` | limit | passed |" in r.again[0].stdout


def test_a_second_run_that_gave_a_result_never_fails_its_job(tmp_path):
    # The test's own failure is the verdict's to say (`gather`), as today.
    r = Run(tmp_path, [A], {f"1 head {A}": "limit", f"2 base {A}": "reproduced", f"2 head {A}": "reproduced"}).go()
    assert [ran.code for ran in r.again] == [0]
    assert r.gather.code == 1 and f"`{A}` does not pass at the head" in r.gather.stdout


def test_a_test_only_unreached_never_fails_the_second_pass(tmp_path):
    r = Run(tmp_path, [A, B], {f"1 base {A}": "limit", f"2 base {A}": "reproduced", f"1 base {B}": "limit", f"2 base {B}": "limit"})
    # Started long ago: past its first test, no other fits the job's budget.
    shard = {"toJSON(matrix.shard.tests)": json.dumps(r.tests), "matrix.shard.id": "0", "steps.start.outputs.at": "1"}
    ran = r.step("again", RUN_STEP, **shard)
    assert f"| `{B}` | did not run | did not run |" in ran.stdout
    assert ran.code == 0, ran.stdout + ran.stderr


def test_the_verdict_never_reads_the_second_passs_own_result():
    # A red `again` changes neither the check's words nor that it reports.
    jobs = workflow(WORKFLOW)["jobs"]
    for name in ("gather", "verdict"):
        assert jobs[name]["if"].startswith("always()"), name
        assert "needs.again" not in json.dumps(jobs[name]), name
    # Nothing waits for `again` but these two, so there is no third pass.
    assert sorted(n for n, j in jobs.items() if "again" in (j.get("needs") or [])) == ["gather", "verdict"]
