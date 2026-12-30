"""A reproduction's test meets its repository's own check before it is sealed
(#1974): a way's `lint`.

Each case is a whole attempt, as issue-repro.yml makes it: the way is
resolved from a repository's policy (scripts/repro-ways.py), the `run` job's
steps run in order, each under its own `if:`, with the real scripts, and the
`report` job's step runs with stand-ins for `gh` and the scripts that write
to GitHub. Nothing is asserted on the workflow's text."""
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import yaml

from steps import evaluate, expand, outputs, run, step, workflow

ROOT = Path(__file__).resolve().parents[2]
WAYS = ROOT / "scripts" / "repro-ways.py"
TEST = "tests/repro/test_issue_7.py"
BOT = "dilux-bot[bot]"
RETRY = {"github.event.label.name": "repro:retry", "github.event.sender.login": BOT}
LINT = "bash tools/lint.sh {test}"

# The way's test runner: a test that says FAILS fails an assertion. It leaves
# build/ran, so a case can tell that the test was run.
RUNNER = '''import sys
text = open(sys.argv[1]).read()
open("build/ran", "w").write("yes")
case = '<failure message="AssertionError: the bug is there"/>' if "FAILS" in text else ""
open("build/junit.xml", "w").write(
    f'<testsuites><testsuite><testcase classname="t" name="t" file="{sys.argv[1]}">{case}</testcase></testsuite></testsuites>')
'''
# The repository's own rule: no test cuts text.
RULE = '''if grep -n CUTS "$1"; then echo "this repository's tests never cut text (@someone)" >&2; exit 1; fi
'''
FAILING = "# FAILS\n"
REFUSED = "# FAILS\n# CUTS\n"


def git(work, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=work, check=True, capture_output=True)


def central(work, fakes=None):
    """`.dx-central` in WORK: this repository's scripts, or the stand-ins FAKES."""
    base = work / ".dx-central"
    base.mkdir(parents=True)
    for name in ("kinds", "policy", "repos.yml"):
        (base / name).symlink_to(ROOT / name)
    if fakes is None:
        (base / "scripts").symlink_to(ROOT / "scripts")
        return
    (base / "scripts").mkdir()
    for name, text in fakes.items():
        (base / "scripts" / name).write_text(text, encoding="utf-8")


def repository(work, lint, files=None):
    """A checkout at WORK whose one way declares LINT (none when None)."""
    way = {"layer": "logic", "noun": "small test", "test": "tests/repro/test_issue_{n}.py",
           # The setup runs before the test is in the tree, lint or no lint.
           "setup": [f"test ! -e {TEST}"], "run": "python3 tools/run.py {test}", "junit": "build/junit.xml"}
    if lint is not None:
        way["lint"] = lint
    files = {"tools/run.py": RUNNER, "tools/lint.sh": RULE, "src/app.py": "x = 1\n",
             ".github/review-policy.yml": yaml.safe_dump({"repro": {"ways": {"check": way}}}), **(files or {})}
    for rel, text in files.items():
        (work / rel).parent.mkdir(parents=True, exist_ok=True)
        (work / rel).write_text(text, encoding="utf-8")
    central(work)
    git(work, "init", "-q")
    git(work, "add", "src", "tools", ".github")
    git(work, "commit", "-q", "-m", "init")


def resolve(work):
    """What the `write` job's step "The way to reproduce" gives the others."""
    env = {**os.environ, "DIR": str(work), "CENTRAL": str(ROOT), "LAYER": "logic", "NUMBER": "7", "REPO": "o/none-such"}
    env.pop("GITHUB_OUTPUT", None)
    done = subprocess.run([sys.executable, str(WAYS), "resolve"], env=env, capture_output=True, text=True)
    return outputs(done.stdout)


class Attempt:
    """One attempt at issue 7 with the test TEXT: `log`, what the run job's
    steps printed; `ran`, whether the test was run; `outcome`, the job's;
    `calls`, what the report did; `comment`, what it said on the issue."""

    def __init__(self, tmp_path, text, lint=LINT, event=None, files=None):
        self.work = tmp_path / "run" / "work"
        repository(self.work, lint, files)
        self.way = resolve(self.work)
        assert self.way["way"] == "check", self.way.get("why")
        self.values = {**{f"needs.write.outputs.{k}": v for k, v in self.way.items()}, "needs.write.outputs.theme": "",
                       "github.event.issue.number": "7", "github.event.label.name": "", "github.event.sender.login": "",
                       **(event or {})}
        self.run_job(tmp_path / "run", text)
        self.report_job(tmp_path / "report", text)

    def run_job(self, tmp_path, text):
        job = workflow("issue-repro.yml")["jobs"]["run"]
        (tmp_path / "temp" / "handover").mkdir(parents=True)
        (tmp_path / "temp" / "handover" / "test").write_text(text, encoding="utf-8")
        for s in job["steps"]:
            if s.get("id"):
                self.values[f"steps.{s['id']}.outputs.outcome"] = ""
        self.log, begun = "", False
        for s in job["steps"]:
            # What installs the tools and fetches the scripts is in place.
            begun = begun or s.get("name") == "The organisation's configuration (#197)"
            if not begun or "run" not in s or s["name"] == "The organisation's configuration (#197)":
                continue
            if "if" in s and not evaluate(s["if"], self.values):
                continue
            # As this user: the confined one takes sudo and the machine's network.
            ran = run(s, tmp_path, exprs=self.values, central=False, env={"DX_REPRO_UNCONFINED": "1"})
            assert ran.code == 0, ran.stdout + ran.stderr
            self.log += ran.stdout
            if s.get("id"):
                self.values[f"steps.{s['id']}.outputs.outcome"] = ran.output.get("outcome", "")
        self.ran = (self.work / "build" / "ran").exists()
        self.outcome = expand(job["outputs"]["outcome"], self.values)
        tail = tmp_path / "temp" / "handover" / "output-tail.txt"
        self.output = tail.read_text(encoding="utf-8") if tail.exists() else ""

    def report_job(self, tmp_path, text):
        work, temp = tmp_path / "work", tmp_path / "temp"
        fake = 'import json, os, sys\nopen(os.environ["DX_CALLS"], "a").write(json.dumps(["{0}", *sys.argv[1:]]) + "\\n")\n'
        central(work, {"receipts.py": fake.format("receipts"), "api-commit.py": fake.format("api-commit")})
        for rel, body in {"written/test": text, "output/output-tail.txt": self.output}.items():
            (temp / rel).parent.mkdir(parents=True)
            (temp / rel).write_text(body, encoding="utf-8")
        git(work, "init", "-q")
        git(work, "commit", "-q", "--allow-empty", "-m", "init")
        env = {"WROTE": "true", "AGENT": "success", "RUN_RESULT": "success", "OUTCOME": self.outcome, "MODEL": "m", "BOT": BOT,
               "SUMMARY": "the save button fails", "SHA256": hashlib.sha256(text.encode()).hexdigest(), "LANE_OPEN": "yes",
               "DX_BOT_APP": "dilux-bot", "GITHUB_SERVER_URL": "https://github.com"}
        gh = 'case "$*" in "issue view "*claimed*) echo false ;; esac'
        done = run(step("issue-repro.yml", "report", "report"), tmp_path, env=env, stubs={"gh": gh}, exprs=self.values, central=False)
        assert done.code == 0, done.stdout + done.stderr
        self.calls, self.handoff = done.calls, done.output.get("handoff")
        self.comment = "\n".join(c[c.index("--body") + 1] for c in done.of("gh") if c[:2] == ["issue", "comment"])
        self.states = [json.loads(c[3].removeprefix("repro=")) for c in done.calls if c[:3] == ["receipts", "state", "set"]]

    @property
    def pushed(self):
        return [c for c in self.calls if c[0] == "api-commit"]

    @property
    def opened(self):
        return [c for c in self.calls if c[:3] in (["gh", "issue", "create"], ["gh", "pr", "create"])]

    def labelled(self, name):
        return any(c[:3] == ["gh", "issue", "edit"] and c[-2:] == ["--add-label", name] for c in self.calls)


def brief(tmp_path, attempt):
    """The brief the writer reads for the retry ATTEMPT asked for."""
    work = tmp_path / "write" / "work"
    repository(work, LINT)
    comment = tmp_path / "comment"
    comment.write_text(attempt.comment, encoding="utf-8")
    exprs = {**{f"steps.way.outputs.{k}": v for k, v in resolve(work).items()}, **RETRY, "github.event.issue.number": "7"}
    gh = f'case "$*" in *dx-repro-retry*) cat {comment} ;; esac'
    done = run(step("issue-repro.yml", "Brief"), tmp_path / "write", stubs={"gh": gh}, exprs=exprs, central=False,
               env={"DX_BOT_LOGIN": BOT, "DX_BOT_APP": "dilux-bot"})
    assert done.code == 0, done.stdout + done.stderr
    return (work / ".dx-central" / "brief.md").read_text(encoding="utf-8")


def test_c1_a_refused_test_is_neither_run_nor_sealed_and_the_writer_gets_the_output(tmp_path):
    got = Attempt(tmp_path, REFUSED)
    assert got.outcome == "refused" and not got.ran, got.log
    assert not got.pushed and not got.opened and not got.handoff, got.calls
    assert not got.labelled("bug:confirmed") and got.labelled("repro:retry"), got.calls
    assert got.comment.startswith("<!-- dx-repro-retry -->")
    # The retry's brief names the command and carries what it said.
    told = brief(tmp_path, got)
    assert f"bash tools/lint.sh {TEST}" in told and "2:# CUTS" in told and "never cut text" in told
    # The test's text reaches GitHub and the log as text alone.
    assert "@someone" not in got.comment
    stop, _, body = got.log.partition("\n")
    assert stop.startswith("::stop-commands::") and "2:# CUTS" in body and f"\n::{stop.removeprefix('::stop-commands::')}::\n" in body


def test_c1_the_tree_is_left_as_it_was_for_the_ways_setup(tmp_path):
    env = {**os.environ, "LINT": f"bash -c 'cat {TEST} && exit 1'", "TEST": TEST, "DIR": str(tmp_path)}
    env.pop("GITHUB_OUTPUT", None)
    (tmp_path / "src").write_text("the test")

    def said():
        done = subprocess.run([sys.executable, str(WAYS), "way-lint", str(tmp_path / "src"), str(tmp_path / "out")], env=env, capture_output=True, text=True)
        assert "outcome=refused" in done.stdout, done.stdout + done.stderr
        return (tmp_path / "out" / "output-tail.txt").read_text()
    assert said() == "the test" and not (tmp_path / "tests").exists()
    (tmp_path / TEST).parent.mkdir(parents=True)
    (tmp_path / TEST).write_text("the repository's own")
    assert said() == "the test" and (tmp_path / TEST).read_text() == "the repository's own"


def test_c1_the_command_sees_no_environment_and_a_lint_with_no_test_is_not_valid(tmp_path):
    env = {**os.environ, "LINT": f"python3 -c 'import os; print(*(k + chr(61) for k in os.environ), sep=chr(10)); exit(1)' {TEST}", "TEST": TEST, "DIR": str(tmp_path), "A_TOKEN": "secret"}
    env.pop("GITHUB_OUTPUT", None)
    (tmp_path / "src").write_text("")
    subprocess.run([sys.executable, str(WAYS), "way-lint", str(tmp_path / "src"), str(tmp_path / "out")], env=env, check=False, capture_output=True)
    kept = tmp_path / "out" / "output-tail.txt"
    assert kept.exists(), "the lint said nothing"
    names = set(outputs(kept.read_text()))
    # LC_CTYPE is Python's own, set when it starts with no locale.
    assert names - {"LC_CTYPE"} == {"PATH", "CI", "HOME"}
    for i, wrong in enumerate(("bash tools/lint.sh", ["x {test}"], "")):
        work = tmp_path / str(i)
        repository(work, wrong)
        got = resolve(work)
        assert got["ready"] == "no" and "repro.ways.check.lint: a command with {test}" in got["why"], (wrong, got)


def test_c1_no_shell_reads_the_command(tmp_path):
    ways = repro_ways()
    (tmp_path / "src").write_text("the test")
    # A shell would make the file and refuse the test; these are plain words.
    result = ways.way_lint(f"echo {TEST}; touch made; exit 1 $HOME", TEST, str(tmp_path / "src"), str(tmp_path))
    assert result == ("accepted", "", f"{TEST}; touch made; exit 1 $HOME\n")
    assert not (tmp_path / "made").exists()


def test_c2_a_second_test_the_lint_accepts_is_run_and_sealed_as_ever(tmp_path):
    first = Attempt(tmp_path / "first", REFUSED)
    assert first.outcome == "refused" and not first.pushed and first.labelled("repro:retry"), first.log
    got = Attempt(tmp_path / "second", FAILING, event=RETRY)
    assert got.ran and got.outcome == "reproduced", got.log
    # The very test, on its branch, and handed to the lane that seals it.
    assert [c[1:3] for c in got.pushed] == [["push", "test/repro-issue-7"]]
    assert (tmp_path / "second" / "report" / "work" / TEST).read_text() == FAILING
    assert got.handoff == "true" and got.labelled("bug:confirmed"), got.calls
    assert got.states[-1]["step"] == "confirmed" and "stop-commands" not in got.log
    # What the lane seals says nothing of the lint: a sealed test never meets it.
    assert "lint" not in json.loads(got.way["spec"])


def test_c3_a_second_refusal_ends_it_naming_the_command_and_its_output(tmp_path):
    got = Attempt(tmp_path, REFUSED, event=RETRY)
    assert got.outcome == "refused" and not got.ran, got.log
    assert not got.pushed and not got.opened and not got.handoff, got.calls
    assert not got.labelled("repro:retry") and not got.labelled("bug:confirmed"), got.calls
    # It stops as a second broken test does: its label, and the board's step.
    assert f"bash tools/lint.sh {TEST}" in got.comment and "2:# CUTS" in got.comment and "never cut text" in got.comment
    assert "@someone" not in got.comment and "dx-repro-retry" not in got.comment
    assert got.labelled("repro:broken"), got.calls
    assert got.states[-1]["step"] == "broken" and "tools/lint.sh" in got.states[-1]["reason"], got.states


def test_c3_a_label_someone_else_added_is_no_second_try(tmp_path):
    got = Attempt(tmp_path, REFUSED, event={**RETRY, "github.event.sender.login": "a-person"})
    assert got.labelled("repro:retry") and not got.labelled("repro:broken"), got.calls


def test_c4_a_way_with_no_lint_runs_every_test_as_ever(tmp_path):
    # Even one the repository's rule would refuse: nothing asks it.
    got = Attempt(tmp_path / "fails", REFUSED, lint=None)
    assert got.way.get("lint") == "" and got.ran and got.outcome == "reproduced", got.log
    assert got.pushed and got.handoff == "true" and got.labelled("bug:confirmed"), got.calls
    assert "lint" not in got.log and "stop-commands" not in got.log
    # A test that passes is still reported as such.
    passes = Attempt(tmp_path / "passes", "# CUTS\n", lint=None)
    assert passes.outcome == "passed" and passes.labelled("needs-info") and passes.pushed, passes.calls
    # And one that does not run still gets its retry with its own error.
    broken = Attempt(tmp_path / "broken", FAILING, lint=None, files={"tools/run.py": "raise SystemExit('no such module')\n"})
    assert broken.outcome == "broken" and broken.labelled("repro:retry") and not broken.pushed, broken.calls
    assert "did not run" in broken.comment and "no such module" in broken.comment


def test_c4_each_kind_of_way_runs_its_own_steps_unless_its_lint_refused():
    steps = [s for s in workflow("issue-repro.yml")["jobs"]["run"]["steps"] if "sandbox" in s.get("if", "")]

    def runs(sandbox, outcome):
        values = {"needs.write.outputs.sandbox": sandbox, "steps.waylint.outputs.outcome": outcome}
        return [s["name"] for s in steps if evaluate(s["if"], values)]
    assert runs("", "") == ["Run (the repository's way)"]
    assert runs("php-unit", "") == ["The unit suite's tools", "Run"]
    assert runs("", "refused") == runs("php-unit", "refused") == []


CUTTING = '''def test_the_path_is_asked():
    path = "/repos/o/r?per_page=1"
    assert path.split("?")[0] == "/repos/o/q"
'''


def test_c5_this_repositorys_ways_refuse_a_test_that_cuts_text(tmp_path):
    policy = yaml.safe_load((ROOT / ".github/review-policy.yml").read_text(encoding="utf-8"))
    ways = {name: way for name, way in policy["repro"]["ways"].items() if way["test"].endswith(".py")}
    assert ways, "no way here writes a Python test"
    for name, way in ways.items():
        # A checkout of this repository, whose tree the case may write.
        work = tmp_path / name
        (work / "scripts").mkdir(parents=True)
        for script in ("literal-slices.py", "repro-ways.py"):
            (work / "scripts" / script).write_bytes((ROOT / "scripts" / script).read_bytes())
        layer = way["layer"] if isinstance(way["layer"], str) else way["layer"][0]
        env = {**os.environ, "DIR": str(ROOT), "CENTRAL": str(ROOT), "LAYER": layer, "NUMBER": "7", "REPO": "DiluxOne/.github"}
        env.pop("GITHUB_OUTPUT", None)
        got = outputs(subprocess.run([sys.executable, str(WAYS), "resolve"], env=env, capture_output=True, text=True).stdout)
        assert got["way"] == name and got.get("lint"), f"the `{name}` way declares no lint"
        for text, outcome in ((CUTTING, "refused"), ("def test_x():\n    assert 1 == 2\n", None)):
            exprs = {"needs.write.outputs.lint": got["lint"], "needs.write.outputs.test": got["test"]}
            case = tmp_path / f"{name}-{outcome}"
            (case / "temp" / "handover").mkdir(parents=True)
            (case / "temp" / "handover" / "test").write_text(text, encoding="utf-8")
            (case / "work").symlink_to(work)
            ran = run(step("issue-repro.yml", "waylint", "run"), case, exprs=exprs)
            assert ran.code == 0 and ran.output.get("outcome") == outcome, ran.stdout + ran.stderr
            tail = case / "temp" / "handover" / "output-tail.txt"
            assert tail.exists() is (outcome == "refused")
            assert outcome is None or f"{got['test']}:3 (test_the_path_is_asked) cuts text between literals" in tail.read_text(), tail.read_text()
        assert not (work / "tests").exists()


def test_c6_a_lint_that_cannot_run_is_said_and_the_test_is_judged_as_ever(tmp_path):
    # No such command, one that breaks (exit 2), one a signal
    # ends, one whose quote is left open.
    for i, (lint, why) in enumerate((("no-such-linter {test}", "exit 127"), ("bash -c 'echo a crash; exit 2' {test}", "exit 2: a crash"),
                                     ("bash -c 'kill -9 $$' {test}", "signal 9"), ("bash 'tools/lint.sh {test}", "No closing quotation"))):
        got = Attempt(tmp_path / str(i), REFUSED, lint=lint)
        said = [line for line in got.log.splitlines() if line.startswith("::warning::")]
        assert len(said) == 1 and said[0].startswith("::warning::lint command could not run: ") and why in said[0], got.log
        assert got.ran and got.outcome == "reproduced" and got.pushed and got.handoff == "true", got.calls
        assert not got.labelled("repro:retry")


def repro_ways():
    spec = importlib.util.spec_from_file_location("repro_ways", WAYS)
    ways = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ways)
    assert hasattr(ways, "way_lint"), "nothing checks a written test before it runs"
    return ways


def test_c6_a_lint_that_cannot_start_leaves_the_repositorys_own_file(tmp_path, monkeypatch):
    ways = repro_ways()
    (tmp_path / "src").write_text("the test")
    (tmp_path / TEST).parent.mkdir(parents=True)
    (tmp_path / TEST).write_text("the repository's own")

    def refuse(*_):
        raise PermissionError("not permitted")
    monkeypatch.setattr(ways.shutil, "move", refuse)
    assert ways.way_lint(f"true {TEST}", TEST, str(tmp_path / "src"), str(tmp_path)) == ("unknown", "not permitted", "")
    assert (tmp_path / TEST).read_text() == "the repository's own"


def test_c6_a_lint_past_its_time_ends_with_all_it_started(tmp_path):
    ways = repro_ways()
    (tmp_path / "src").write_text("")
    late = tmp_path / "late"
    result = ways.way_lint(f"bash -c '(sleep 3; touch {late}) & sleep 30' {TEST}", TEST, str(tmp_path / "src"), str(tmp_path), seconds=1)
    assert result == ("unknown", "it took longer than 1 seconds", "")
    time.sleep(3)
    assert not late.exists() and not (tmp_path / "tests").exists()
