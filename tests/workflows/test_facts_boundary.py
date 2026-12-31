"""What the engine decides from is read from GitHub in scripts/facts.py
alone, and no new board key remembers that something was already tried
(#1984 C8, #2027): scripts/facts-boundary.py check, run by the scripts job
and `make pre-pr`, fails and names the file and the line.

The command runs on a scratch git repository holding this tree's scripts and
workflows, so it is the real lists that are tried."""
import importlib.util
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/facts-boundary.py"
FACTS = "scripts/facts.py"


def boundary():
    assert SCRIPT.exists(), "scripts/facts-boundary.py is not there: nothing keeps GitHub's reads in one place"
    spec = importlib.util.spec_from_file_location("facts_boundary", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def git(root, *args):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *args],
                   check=True, capture_output=True, text=True)


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    assert SCRIPT.exists(), "scripts/facts-boundary.py is not there"
    root = tmp_path_factory.mktemp("tree")
    for where in ("scripts", "kinds", ".github/workflows", ".github/actions"):
        shutil.copytree(ROOT / where, root / where, ignore=shutil.ignore_patterns("node_modules", "__pycache__"))
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    return root


@pytest.fixture
def tree(base):
    yield base
    git(base, "reset", "-q", "--hard", git_root(base))
    git(base, "clean", "-qfd")


def git_root(root):
    return subprocess.run(["git", "-C", str(root), "rev-list", "--max-parents=0", "HEAD"], check=True, capture_output=True, text=True).stdout.split()[0]


def put(root, path, before, new):
    """NEW put in PATH before the first line that starts with BEFORE; the
    number of its first line."""
    lines = (root / path).read_text(encoding="utf-8").splitlines(keepends=True)
    at = next(i for i, line in enumerate(lines) if line.startswith(before))
    assert at < len(lines) - 20, "the new line is to be in the middle of the file, not at its end"
    lines[at:at] = [new]
    (root / path).write_text("".join(lines), encoding="utf-8")
    return at + 1


def run(root):
    out = subprocess.run([sys.executable, "scripts/facts-boundary.py", "check"], cwd=root, capture_output=True, text=True)
    return out.returncode, [line for line in out.stdout.splitlines() if re.match(r"^[^ :]+:\d+: ", line)], out.stdout + out.stderr


def reads_and_keys(root):
    """A read and a "tried" key in Python, shell and a workflow, each in the
    middle of its file: {file:line: what its reason says}."""
    want = {}
    n = put(root, "scripts/claim.py", "def gh_json(", 'def branches(repo):\n    return gh("api", f"repos/{repo}/branches")\n\n\n')
    want[f"scripts/claim.py:{n + 1}"] = "read of GitHub"
    n = put(root, "scripts/autopilot.py", "def set_board(", "def tried(repo, n, head):\n    set_board(repo, n, 'pr',\n              foo_rerun_head=head)\n\n\n")
    want[f"scripts/autopilot.py:{n + 2}"] = "`foo_rerun_head`"
    shell = '\nbranches() {\n  gh api "repos/$GITHUB_REPOSITORY/branches" --jq ".[].name"\n  python3 "$HERE/receipts.py" state set waits= "bar_retry_ref=$1"\n}\n'
    path = root / "scripts/run-issue.sh"
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    path.write_text("".join(lines[:1]) + shell + "".join(lines[1:]), encoding="utf-8")
    want["scripts/run-issue.sh:4"] = "read of GitHub"
    want["scripts/run-issue.sh:5"] = "`bar_retry_ref`"
    flow = ("  fresh:\n    runs-on: ubuntu-latest\n    steps:\n      - run: |\n          gh pr view 3 --json state\n"
            "          python3 .dx-central/scripts/receipts.py state set 'baz_swept_head=\"x\"'\n")
    path = root / ".github/workflows/issue-claim.yml"
    text = path.read_text(encoding="utf-8")
    assert "\njobs:\n" in text
    head, rest = text.split("\njobs:\n", 1)
    path.write_text(f"{head}\njobs:\n{flow}{rest}", encoding="utf-8")
    n = (head + "\njobs:\n").count("\n")
    want[f".github/workflows/issue-claim.yml:{n + 5}"] = "read of GitHub"
    want[f".github/workflows/issue-claim.yml:{n + 6}"] = "`baz_swept_head`"
    return want


def assert_named(errors, want):
    got = {line.split(": ", 1)[0]: line for line in errors}
    assert len(got) == len(errors) and set(got) == set(want), errors
    for place, said in want.items():
        assert said in got[place], got[place]


def test_c8_a_new_read_or_tried_key_fails_and_is_named(tree):
    want = reads_and_keys(tree)
    # Not committed yet, as in `make pre-pr`, then committed, as in CI.
    rc, errors, said = run(tree)
    assert rc == 1, said
    assert_named(errors, want)
    git(tree, "commit", "-qam", "change")
    rc, errors, said = run(tree)
    assert rc == 1, said
    assert_named(errors, want)


def test_c8_a_new_file_that_reads_fails(tree):
    (tree / "scripts/new-reader.py").write_text('import subprocess\n\n\ndef heads(repo):\n    return subprocess.run(["gh", "api", f"repos/{repo}/branches"])\n',
                                                encoding="utf-8")
    git(tree, "add", "-A")
    git(tree, "commit", "-qm", "change")
    rc, errors, said = run(tree)
    assert rc == 1, said
    assert_named(errors, {"scripts/new-reader.py:5": "read of GitHub"})


def test_c8_with_no_base_it_still_fails_and_says_so(tree, tmp_path):
    put(tree, "scripts/claim.py", "def gh_json(", 'def branches(repo):\n    return gh("api", f"repos/{repo}/branches")\n\n\n')
    alone = tmp_path / "alone"
    shutil.copytree(tree, alone, ignore=shutil.ignore_patterns(".git"))
    git(alone, "init", "-q")
    rc, errors, said = run(alone)
    assert rc == 1, said
    assert len(errors) == 1 and errors[0].startswith("scripts/claim.py:"), errors
    assert "base could not be read" in errors[0]


def test_c8_a_write_a_self_test_and_the_facts_do_not_count(tree):
    put(tree, "scripts/claim.py", "def gh_json(", (
        "def fine(repo, n, now):\n"
        '    gh("api", "-X", "POST", f"repos/{repo}/labels", "-f", "name=x")\n'
        '    gh("issue", "edit", str(n), "--repo", repo, "--add-label", "x")\n'
        "    return facts.read_item(repo, n, gh, now), facts.read_repository(repo, gh, now)\n\n\n"
        'def more_test(check):\n    check("a read of the self-test", gh("api", "repos/x/y"), "")\n\n\n'))
    (tree / FACTS).write_text('def read_item(repo, number, gh, now):\n    return gh("api", "graphql", "-f", "query=query { a }")\n', encoding="utf-8")
    rc, errors, said = run(tree)
    assert (rc, errors) == (0, []), said


def test_c8_this_tree_passes_and_its_lists_only_go_down():
    mod = boundary()
    assert mod.check(str(ROOT)) == []
    reads, keys = mod.tree(str(ROOT))
    assert reads == mod.READS, "READS says another count than the tree's: `python3 scripts/facts-boundary.py list` prints them; a count only goes down"
    assert keys == mod.KEYS, "KEYS names a key the code no longer writes: take it off"
    assert FACTS not in mod.READS


def test_c8_the_scripts_job_and_pre_pr_run_the_check():
    jobs = yaml.safe_load((ROOT / ".github/workflows/pull-request.yml").read_text(encoding="utf-8"))["jobs"]
    ran = {step.get("run"): job for job in jobs.values() for step in job.get("steps") or []}
    assert "python3 scripts/facts-boundary.py --test" in ran
    job = ran.get("python3 scripts/facts-boundary.py check")
    assert job and job["name"].startswith("Scripts (self-tests)"), "the scripts job does not run the check"
    # The base, to name the new read: the merge commit's first parent.
    checkout = next(step for step in job["steps"] if str(step.get("uses", "")).startswith("actions/checkout@"))
    assert checkout["with"]["fetch-depth"] == 2 and checkout["with"]["persist-credentials"] is False
    make = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert re.search(r"^facts-boundary:\n\tpython3 scripts/facts-boundary\.py check$", make, re.M)
    assert re.search(r"^pre-pr: facts-boundary$", make, re.M)
