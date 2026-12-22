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
