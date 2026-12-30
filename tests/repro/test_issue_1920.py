"""#1920: a review asked for again never runs while the old one is red.

`autopilot.py sweep decision-rerun` (the step "Run the merge decision again"
of autopilot-sweep.yml) runs the review asked for at a head (`rereview_run`)
when every check is green, or when only code scanning's are red (#1745). When
the only red check is the review's own, `review / Claude review`, the pass
says "checks not green" and runs nothing, though that red stays until the
review runs. The sweep runs here as a command, with a `gh` on PATH that logs
its calls and serves one open pull request of a product.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HEAD = "a" * 40
LATEST = "c" * 40
KEY = f"{HEAD}:description"
REVIEW = "review / Claude review"

GH_STUB = f"""#!{sys.executable}
import json, os, sys
args = sys.argv[1:]
world = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "world.json")))
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "gh.log"), "a") as log:
    log.write(json.dumps(args) + "\\n")
path = next((a for a in args if a.startswith("repos/")), "")
if args[:2] == ["api", "graphql"]:
    print(json.dumps([{{"data": {{"repository": {{"pullRequests": {{"nodes": [world["node"]]}}}}}}}}]))
elif "/rerun" in path:
    pass
elif "contents/.github/workflows/claude-review.yml" in path:
    print("description: ${{{{ steps.description.outputs.body }}}}")
elif "/check-runs" in path:
    print(json.dumps([{{"total_count": len(world["check_runs"]), "check_runs": world["check_runs"]}}]))
elif "/actions/runs?" in path:
    print(json.dumps([{{"total_count": 1, "workflow_runs": [{{
        "id": 55, "status": "completed", "head_sha": world["head"], "created_at": "2026-12-29T19:00:00Z",
        "path": ".github/workflows/org-pull-request.yml@refs/heads/main"}}]}}]))
"""


def run_ctx(tmp_path, checks, ask=True, ran=False):
    """The product's pull request #8 at HEAD with `review:full` on, its
    CHECKS (name -> conclusion), and its board: the ask for the head, run or not."""
    nodes = [{"__typename": "CheckRun", "name": n, "status": "COMPLETED" if c else "IN_PROGRESS", "conclusion": c}
             for n, c in checks.items()]
    node = {"number": 8, "isDraft": False, "headRefOid": HEAD, "baseRefName": "main", "isCrossRepository": False,
            "labels": {"nodes": [{"name": "autopilot"}, {"name": "review:full"}]},
            "commits": {"nodes": [{"commit": {"oid": HEAD, "statusCheckRollup": {"state": "FAILURE", "contexts": {
                "pageInfo": {"hasNextPage": False}, "nodes": nodes}}}}]}}
    runs = [{"id": i, "name": n, "status": "completed", "conclusion": (c or "").lower(), "app": {"slug": "github-actions"}}
            for i, (n, c) in enumerate(checks.items(), 1)]
    (tmp_path / "world.json").write_text(json.dumps({"node": node, "check_runs": runs, "head": HEAD}), encoding="utf-8")
    stub = tmp_path / "gh"
    stub.write_text(GH_STUB, encoding="utf-8")
    stub.chmod(0o755)
    fx = tmp_path / "fx"
    fx.mkdir()
    env = dict(os.environ, PATH=f"{tmp_path}:/usr/bin:/bin", RECEIPTS_FIXTURE=str(fx), GITHUB_REPOSITORY="o/r",
               DX_BOT_APP="dilux-bot", DX_BOT_LOGIN="dilux-bot[bot]", LATEST_REF=LATEST)
    for k in ("PR", "NUMBER", "BODY", "GH_TOKEN", "GITHUB_TOKEN"):
        env.pop(k, None)
    if ask:
        keys = [f"rereview={json.dumps(KEY)}"] + ([f"rereview_ran={json.dumps(KEY)}"] if ran else [])
        seed = subprocess.run([sys.executable, "scripts/receipts.py", "state", "set", *keys],
                              env=dict(env, ITEM="pr", NUMBER="8"), cwd=ROOT, capture_output=True, text=True)
        assert seed.returncode == 0, seed.stderr
    return env


def sweep(env):
    return subprocess.run([sys.executable, "scripts/autopilot.py", "sweep", "decision-rerun"],
                          env=env, cwd=ROOT, capture_output=True, text=True)


def reruns(tmp_path):
    log = tmp_path / "gh.log"
    calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    return [c for c in calls if c[:3] == ["api", "-X", "POST"]]


def test_a_review_asked_for_at_the_head_runs_once_while_only_its_own_check_is_red(tmp_path):
    env = run_ctx(tmp_path, {"build": "SUCCESS", REVIEW: "FAILURE"})
    done = sweep(env)
    assert done.returncode == 0, done.stdout + done.stderr
    asked = reruns(tmp_path)
    assert [c[3] for c in asked] == ["repos/o/r/actions/runs/55/rerun"], \
        f"the review asked for at the head did not run while only its own check is red: {done.stdout}"
    # Once per ask: the next sweep runs nothing again.
    assert sweep(env).returncode == 0
    assert len(reruns(tmp_path)) == 1


def test_no_review_runs_when_it_was_run_or_another_check_is_red_or_none_was_asked(tmp_path):
    cases = [
        ({"build": "SUCCESS", REVIEW: "FAILURE"}, True, True),
        ({"build": "FAILURE", REVIEW: "FAILURE"}, True, False),
        ({"build": None, REVIEW: "FAILURE"}, True, False),
        ({"build": "SUCCESS", REVIEW: "FAILURE"}, False, False),
    ]
    for i, (checks, ask, ran) in enumerate(cases):
        sub = tmp_path / str(i)
        sub.mkdir()
        done = sweep(run_ctx(sub, checks, ask, ran))
        assert done.returncode == 0, done.stdout + done.stderr
        assert reruns(sub) == [], (checks, ask, ran, done.stdout)
