"""#1462 C2: a commit of a pull request that changes a file outside its
issue's Spec, which another open autopilot pull request of the repository
changes, is a blocking finding of the review that names that pull request.
scripts/scope-overlap.py `findings` (on a real git history), the review's
"Scope overlap" step (run as the runner does, `gh` stubbed), and the
Verdict step adding its findings before the findings decide blocking."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import run, step  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "scope-overlap.py"
ISSUE = "### Problem\n\nThe header.\n\n### Spec: files\n\n- src/header.php\n- tests/test_header.py\n"
OTHERS = [{"number": 190, "author": {"login": "app/dilux-bot"}, "files": [{"path": "scripts/mutate.py"}]},
          {"number": 8, "author": {"login": "app/dilux-bot"}, "files": [{"path": "src/header.php"}, {"path": "scripts/mutate.py"}]},
          {"number": 191, "author": {"login": "someone"}, "files": [{"path": "README.md"}]}]


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def history(tmp_path):
    repo = tmp_path / "work"
    repo.mkdir(parents=True, exist_ok=True)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "t@example.com")
    git(repo, "config", "user.name", "t")
    for f in ("src/header.php", "scripts/mutate.py", "README.md"):
        (repo / f).parent.mkdir(parents=True, exist_ok=True)
        (repo / f).write_text("a\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    base = git(repo, "rev-parse", "HEAD")
    (repo / "src/header.php").write_text("b\n")
    git(repo, "commit", "-qam", "fix(header): the title (C1)")
    (repo / "scripts/mutate.py").write_text("b\n")
    (repo / "README.md").write_text("b\n")
    git(repo, "commit", "-qam", "fix(mutate): price a kill map once")
    return repo, base, git(repo, "rev-parse", "HEAD")


def findings(repo, base, head, issue=ISSUE, others=OTHERS):
    (repo.parent / "issue.md").write_text(issue)
    (repo.parent / "others.json").write_text(json.dumps(others))
    out = subprocess.run([sys.executable, str(SCRIPT), "findings", "--spec", str(repo.parent / "issue.md"), "--base", base, "--head", head,
                          "--others", str(repo.parent / "others.json"), "--pr", "8", "--bot", "dilux-bot[bot]"],
                         cwd=repo, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout or "[]"), out.stderr


def test_c2_a_commit_on_another_pull_requests_file_outside_the_spec_blocks(tmp_path):
    assert SCRIPT.exists(), "the review has no deterministic check of a commit outside the Spec on another pull request's file"
    repo, base, head = history(tmp_path)
    got, _ = findings(repo, base, head)
    assert len(got) == 1
    f = got[0]
    assert f["severity"] == "blocker" and f["file"] == "scripts/mutate.py"
    assert "#190" in f["title"] and head[:7] in f["title"]
    # The review's own count makes it blocking.
    blocking = subprocess.run([sys.executable, str(ROOT / "scripts/review-count.py"), "blocking"], input=json.dumps({"blocking": False, "findings": got}),
                              capture_output=True, text=True).stdout.strip()
    assert blocking == "true"


def test_c2_nothing_to_compare_with_is_no_finding(tmp_path):
    assert SCRIPT.exists()
    repo, base, head = history(tmp_path)
    assert findings(repo, base, head, issue="")[0] == []
    assert findings(repo, base, head, issue="### Problem\n\nNo Spec.\n")[0] == []
    # The file listed in the Spec is the pull request's own to change.
    assert findings(repo, base, head, issue=ISSUE + "- scripts/mutate.py\n")[0] == []
    # A list that cannot be read: a warning, no finding.
    (repo.parent / "issue.md").write_text(ISSUE)
    (repo.parent / "others.json").write_text("not json")
    out = subprocess.run([sys.executable, str(SCRIPT), "findings", "--spec", str(repo.parent / "issue.md"), "--base", base, "--head", head,
                          "--others", str(repo.parent / "others.json"), "--pr", "8"], cwd=repo, capture_output=True, text=True)
    assert out.returncode == 0 and json.loads(out.stdout) == [] and "::warning::" in out.stderr


def test_c2_the_review_step_writes_them_and_the_verdict_counts_them(tmp_path):
    s = step("claude-review.yml", "overlap")
    assert "reuse" in s["if"] and "capped" in s["if"]
    repo, base, head = history(tmp_path)
    (tmp_path / "temp").mkdir(parents=True, exist_ok=True)
    (tmp_path / "temp" / "issue-body.md").write_text(ISSUE)
    ran = run(s, tmp_path, stubs={"gh": f"echo '{json.dumps(OTHERS)}'"},
              env={"PR": "8", "BASE": base, "HEAD": head, "BOT": "dilux-bot[bot]", "GH_TOKEN": "x"})
    assert ran.code == 0, ran.stderr
    got = json.loads((ran.temp / "scope-overlap.json").read_text())
    assert [f["file"] for f in got] == ["scripts/mutate.py"] and "#190" in got[0]["title"]
    assert any(c[:3] == ["pr", "list", "--repo"] and "autopilot" in c for c in ran.of("gh"))
    verdict = step("claude-review.yml", "verdict")["run"]
    model = verdict.index("model_risk=$(jq -r .risk")
    added = verdict.index("scope-overlap.json", model)
    assert added < verdict.index("review-count.py blocking", model)


def test_c2_the_script_carries_its_self_test():
    # Its --test runs here, with tests/, as the Spec lists no change to the
    # scripts job of pull-request.yml.
    out = subprocess.run([sys.executable, str(SCRIPT), "--test"], capture_output=True, text=True)
    assert out.returncode == 0 and "all tests passed" in out.stdout, out.stdout


def posted(review):
    """What the review posts inline (review-verify.py inline), as the
    Verdict's "inline" loop reads it."""
    out = subprocess.run([sys.executable, str(ROOT / "scripts/review-verify.py"), "inline"], input=json.dumps(review),
                         capture_output=True, text=True, check=True).stdout
    return [json.loads(line) for line in out.splitlines() if line.strip()]


def test_c2_an_overlap_is_posted_once_and_its_thread_resolved_when_it_is_gone(tmp_path):
    # Review of #1541: the step's findings come after the model's, so the
    # model never marks them `earlier`; without a stable identity they are
    # posted again on every review and their thread never resolves.
    s = step("claude-review.yml", "overlap")
    repo, base, head = history(tmp_path)
    temp = tmp_path / "temp"
    temp.mkdir(parents=True, exist_ok=True)
    (temp / "issue-body.md").write_text(ISSUE)
    env = {"PR": "8", "BASE": base, "HEAD": head, "BOT": "dilux-bot[bot]", "GH_TOKEN": "x"}
    stubs = {"gh": f"echo '{json.dumps(OTHERS)}'"}

    first = run(s, tmp_path, stubs=stubs, env=env)
    assert first.code == 0, first.stderr
    got = json.loads((temp / "scope-overlap.json").read_text())
    assert len(posted({"findings": got})) == 1
    # The thread the Verdict posted, as the next review reads it back.
    f = got[0]
    thread = {"id": "T1", "path": f["file"], "line": None, "finding": f"**{f['severity']}**: {f['title']}\n\n{f['detail']}", "replies": []}
    model = {"id": "T9", "path": "src/header.php", "line": 3, "finding": "**major**: the model's own finding", "replies": []}
    (temp / "open-threads.json").write_text(json.dumps([thread, model]))

    second = run(s, tmp_path, stubs=stubs, env=env)
    assert second.code == 0, second.stderr
    again = json.loads((temp / "scope-overlap.json").read_text())
    assert [x.get("earlier") for x in again] == [True]
    assert posted({"findings": again}) == []
    # Still open, it still blocks.
    blocking = subprocess.run([sys.executable, str(ROOT / "scripts/review-count.py"), "blocking"], input=json.dumps({"blocking": False, "findings": again}),
                              capture_output=True, text=True).stdout.strip()
    assert blocking == "true"
    assert (temp / "scope-overlap-resolve.txt").read_text() == ""

    # The overlap gone (the Spec lists the file): its thread, and only it, is resolved.
    (temp / "issue-body.md").write_text(ISSUE + "- scripts/mutate.py\n")
    gone = run(s, tmp_path, stubs=stubs, env=env)
    assert gone.code == 0, gone.stderr
    assert json.loads((temp / "scope-overlap.json").read_text()) == []
    assert (temp / "scope-overlap-resolve.txt").read_text().split() == ["T1"]
    # No closing issue at all: nothing raises it either.
    (temp / "issue-body.md").write_text("")
    assert run(s, tmp_path, stubs=stubs, env=env).code == 0
    assert (temp / "scope-overlap-resolve.txt").read_text().split() == ["T1"]

    # A list that cannot be read resolves nothing.
    (temp / "issue-body.md").write_text(ISSUE + "- scripts/mutate.py\n")
    failed = run(s, tmp_path, stubs={"gh": "exit 1"}, env=env)
    assert failed.code == 0 and (temp / "scope-overlap-resolve.txt").read_text() == ""

    # The Verdict adds them to the threads to resolve before it reads them.
    verdict = step("claude-review.yml", "verdict")["run"]
    added = verdict.index("scope-overlap-resolve.txt")
    assert added < verdict.index('> "$RUNNER_TEMP/resolve.txt"')


def test_c2_a_merge_of_the_base_is_not_the_pull_requests_commit(tmp_path):
    # The event's base may be older than main: a commit main brought in by
    # a merge into the branch is not this pull request's.
    repo, base, _ = history(tmp_path)
    git(repo, "checkout", "-q", "-b", "fix/8-header", base)
    (repo / "tests").mkdir(exist_ok=True)
    (repo / "tests/test_header.py").write_text("c\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "test(header): the title (C1)")
    git(repo, "merge", "-q", "--no-ff", "-m", "Merge origin/main", "main")
    got, _ = findings(repo, base, git(repo, "rev-parse", "HEAD"))
    assert got == []
