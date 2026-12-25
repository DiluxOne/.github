"""#1062 C3: once a pull request's reviews have cost the policy's ceiling
(`budgets-usd.review-per-pr`, $20 on every pull request, the autopilot's or a
person's; a repository may only lower it), another review does not run: the
review step runs no model, adds `needs-human` and posts a stop that gives the
amount spent and the ceiling. `review:full` does not bypass it. The choice is
`review-count.py mode`; the running total is `review-count.py spent`, kept in
the review record."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import run, step  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
FLOWS = ROOT / ".github/workflows"
COUNT = ROOT / "scripts/review-count.py"
AUTONOMY = ROOT / "scripts/autonomy.py"
BOT = "dilux-bot[bot]"


def mode(state):
    r = subprocess.run([sys.executable, str(COUNT), "mode"], input=json.dumps(state), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


BASE = {"full": False, "last": "a1", "head": "b2", "has_verdict": True, "settled": 0, "count": 2, "max": 5, "incremental": True,
        "own": False, "blocking": True, "ceiling": 20}


def test_a_review_past_the_ceiling_does_not_run():
    assert mode({**BASE, "spent": 20}) == "over-budget"
    assert mode({**BASE, "spent": 23.5, "own": True}) == "over-budget"
    assert mode({**BASE, "spent": 21, "incremental": False}) == "over-budget"


def test_review_full_does_not_bypass_the_ceiling():
    assert mode({**BASE, "spent": 20.01, "full": True}) == "over-budget"


def test_below_the_ceiling_nothing_changes():
    assert mode({**BASE, "spent": 19.99}) == "incremental"
    assert mode({**BASE, "spent": 19.99, "full": True}) == "full"
    assert mode({**BASE}) == "incremental"


def test_what_spends_nothing_is_not_stopped():
    # Reusing a verdict, or the count cap, runs no model.
    assert mode({**BASE, "spent": 50, "head": "a1"}) == "reuse"
    assert mode({**BASE, "spent": 50, "count": 5}) == "capped"


def spent(previous, cost):
    r = subprocess.run([sys.executable, str(COUNT), "spent", cost], input=previous, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return float(r.stdout.strip())


def test_the_record_keeps_the_running_total():
    assert spent('{"spent": 12.5}', "3.25") == 15.75
    # A record written before #1062 has no `spent`: it starts from 0.
    assert spent('{"cost": "4"}', "3") == 3
    # A missing or broken record, a negative or unreadable amount, never lowers it.
    assert spent("null", "2") == 2
    assert spent("{broken", "2") == 2
    assert spent('{"spent": -40}', "1") == 1
    assert spent('{"spent": 5}', "") == 5
    assert spent('{"spent": 5}', "-3") == 5


def test_the_policy_sets_20_dollars_a_repository_may_only_lower():
    org = yaml.safe_load((ROOT / "policy/autonomy.yml").read_text(encoding="utf-8"))
    assert org["budgets-usd"]["review-per-pr"] == 20
    r = subprocess.run([sys.executable, str(AUTONOMY), "check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def scope():
    job = yaml.safe_load((FLOWS / "claude-review.yml").read_text(encoding="utf-8"))["jobs"]["review"]
    return next(s for s in job["steps"] if s.get("id") == "scope")


def verdict():
    job = yaml.safe_load((FLOWS / "claude-review.yml").read_text(encoding="utf-8"))["jobs"]["review"]
    return next(s for s in job["steps"] if s.get("id") == "verdict")


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()


def run_scope(tmp_path, spent_so_far, full=False, repo_autonomy="", central=ROOT):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "t")
    git(repo, "config", "user.email", "t@t")
    git(repo, "config", "commit.gpgsign", "false")
    if repo_autonomy:
        (repo / ".github").mkdir()
        (repo / ".github/autonomy.yml").write_text(repo_autonomy)
        git(repo, "add", ".github/autonomy.yml")
    git(repo, "commit", "-q", "--allow-empty", "-m", "base")
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "commit", "-q", "--allow-empty", "-m", "feat: one")
    reviewed = git(repo, "rev-parse", "HEAD")
    # A push that changes a file: an empty range is reviewed full (#1532).
    (repo / "pushed.txt").write_text("pushed\n")
    git(repo, "add", "pushed.txt")
    git(repo, "commit", "-q", "-m", "fix: two")
    head = git(repo, "rev-parse", "HEAD")
    rec = {"sha": reviewed, "count": 2, "risk": "low", "complexity": "low", "blocking": False, "cost": "6", "spent": spent_so_far}
    comments = [{"user": {"login": BOT}, "body": f"<!-- dx-review -->\nSummary\n<!-- dx-review-record {json.dumps(rec)} -->"}]
    (tmp_path / "comments.json").write_text(json.dumps(comments))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "gh").write_text(
        "#!/bin/bash\n"
        'case "$*" in\n'
        "  *'pr view'*author*) echo false ;;\n"
        f"  *'pr view'*labels*) echo {'true' if full else 'false'} ;;\n"
        f"  *'/comments'*) cat '{tmp_path}/comments.json' ;;\n"
        "esac\n")
    (bin_dir / "gh").chmod(0o755)
    out = tmp_path / "out"
    out.write_text("")
    env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", GITHUB_OUTPUT=str(out), GITHUB_REPOSITORY="o/r", RUNNER_TEMP=str(tmp_path),
               GITHUB_RUN_ID="1", GH_TOKEN="x", BOT=BOT, PR="9", HEAD=head, BASE=base, ACTION="synchronize", FLOOR="low", MAX_AUTO="5",
               MODEL="m", EFFORT="low")
    (repo / ".dx-central").symlink_to(central)
    r = subprocess.run(["bash", "-c", scope()["run"]], cwd=repo, env=env, capture_output=True, text=True, timeout=60)
    outputs = dict(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line)
    return r, outputs


def test_the_scope_step_stops_a_pull_request_past_the_ceiling(tmp_path):
    r, out = run_scope(tmp_path, 20.5, full=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert out["mode"] == "over-budget"
    assert float(out["spent"]) == 20.5 and float(out["ceiling"]) == 20


def test_the_scope_step_reviews_below_the_ceiling(tmp_path):
    r, out = run_scope(tmp_path, 12)
    assert r.returncode == 0, r.stdout + r.stderr
    assert out["mode"] == "incremental"


def test_a_repository_that_lowers_the_ceiling_is_stopped_sooner(tmp_path):
    r, out = run_scope(tmp_path, 12, repo_autonomy="budgets-usd:\n  review-per-pr: 10\n")
    assert r.returncode == 0, r.stdout + r.stderr
    assert out["mode"] == "over-budget" and float(out["ceiling"]) == 10


# review-count.py as it was before #1062: `blocking`, `line`, `serious`, and
# the usage with exit 64 for anything else, as main's is while this pull
# request's workflow runs with `central-ref: main`.
OLD_COUNT = """import sys
if len(sys.argv) < 2 or sys.argv[1] not in ("line", "serious", "blocking", "--test"):
    print(__doc__ or "usage", file=sys.stderr)
    sys.exit(64)
"""


def older_central(tmp_path):
    central = tmp_path / "central"
    (central / "scripts").mkdir(parents=True)
    for entry in ROOT.iterdir():
        if entry.name not in ("scripts", ".git"):
            (central / entry.name).symlink_to(entry)
    for script in (ROOT / "scripts").iterdir():
        if script.name != "review-count.py":
            (central / "scripts" / script.name).symlink_to(script)
    (central / "scripts/review-count.py").write_text(OLD_COUNT, encoding="utf-8")
    return central


def test_an_older_central_ref_still_chooses_the_mode(tmp_path):
    # The review of the pull request that adds `mode` runs main's scripts:
    # without it the step chooses as before instead of failing (exit 64).
    r, out = run_scope(tmp_path, 25, central=older_central(tmp_path))
    assert r.returncode == 0, r.stdout + r.stderr
    assert out["mode"] == "incremental"
    assert float(out["spent"]) == 0


def test_an_older_central_ref_honours_review_full(tmp_path):
    r, out = run_scope(tmp_path, 25, full=True, central=older_central(tmp_path))
    assert r.returncode == 0, r.stdout + r.stderr
    assert out["mode"] == "full"

GH = """
case "$*" in
  *"--json labels"*) while [ "$1" != --jq ]; do shift; done; jq -r "$2" "$DX_HAVE" ;;
  *"--json files"*) echo '[]' ;;
  api*) echo '[]' ;;
esac
"""


def run_verdict(tmp_path, mode, previous, out="", cost_file="", have=()):
    temp = tmp_path / "temp"
    temp.mkdir(parents=True, exist_ok=True)
    (temp / "open-threads.json").write_text("[]", encoding="utf-8")
    (temp / "previous.json").write_text(json.dumps(previous), encoding="utf-8")
    (tmp_path / "have").write_text(json.dumps({"labels": [{"name": n} for n in have]}), encoding="utf-8")
    env = {"OUT": out, "MODE": mode, "PR": "8", "BOT": BOT, "SHA": "a" * 40, "FLOOR": "low", "REASONS": "none", "TRUSTED": "true",
           "COUNT": str(previous.get("count", 0)), "LAST": previous.get("sha", ""), "MODEL": "claude-opus-5-5", "MAX_AUTO": "5",
           "KIND": "", "BASE": "c" * 40, "BODY": "the description", "EXECUTION_FILE": cost_file, "VERIFY_EXECUTION_FILE": "",
           "OWN": "false", "SPENT": str(previous.get("spent", 0)), "CEILING": "20",
           "GITHUB_SERVER_URL": "https://github.com", "DX_HAVE": str(tmp_path / "have")}
    return run(step("claude-review.yml", "verdict"), tmp_path, env=env, stubs={"gh": GH})


PREV = {"sha": "b" * 40, "count": 3, "risk": "low", "complexity": "low", "blocking": False, "type": "fix", "findings": [],
        "description_matches": True, "text": "", "spent": 21.4}


def test_the_verdict_step_stops_and_asks_with_the_amount(tmp_path):
    ran = run_verdict(tmp_path, "over-budget", PREV)
    gh = ran.of("gh")
    assert ["pr", "edit", "8", "--repo", "o/r", "--add-label", "needs-human"] in gh, gh
    bodies = [c[c.index("--body") + 1] for c in gh if c[:2] == ["pr", "comment"]]
    assert len(bodies) == 1, gh
    stop = bodies[0]
    assert stop.startswith("<!-- dx-autopilot-stop -->")
    assert "$21.4" in stop and "$20" in stop
    assert "> Log: " in stop and stop.count("**Next:**") == 1
    # Nobody reviewed the head: the old verdict stands, it never merges on its own.
    assert ran.output["fresh"] == "false" and ran.output["risk"] == "medium"


def test_the_stop_is_posted_once(tmp_path):
    ran = run_verdict(tmp_path, "over-budget", PREV, have=("needs-human",))
    assert not [c for c in ran.of("gh") if c[:2] == ["pr", "comment"]]


def test_a_review_adds_its_cost_to_the_record(tmp_path):
    log = tmp_path / "exec.json"
    log.write_text(json.dumps([{"type": "result", "total_cost_usd": 2.5, "num_turns": 4}]), encoding="utf-8")
    out = {"risk": "low", "complexity": "low", "blocking": False, "type": "fix", "description_matches": True, "summary": "Clean.",
           "findings": [], "lessons": [], "resolved_threads": []}
    ran = run_verdict(tmp_path, "incremental", {**PREV, "spent": 6}, out=json.dumps(out), cost_file=str(log))
    gh = ran.of("gh")
    bodies = [c[c.index("--body") + 1] for c in gh if c[:2] == ["pr", "comment"]]
    record = [b for b in bodies if "dx-review-record" in b]
    assert record, (gh, ran.stderr[-2000:])
    rec = json.loads(re.search(r"<!-- dx-review-record (\{.*\}) -->", record[0]).group(1))
    assert rec["spent"] == 8.5


def test_no_model_runs_when_over_budget():
    job = yaml.safe_load((FLOWS / "claude-review.yml").read_text(encoding="utf-8"))["jobs"]["review"]
    for s in job["steps"]:
        cond = str(s.get("if", ""))
        if "anthropics/claude-code-action" in str(s.get("uses", "")):
            assert "over-budget" not in cond
            assert "mode == 'full'" in cond or "steps." in cond
