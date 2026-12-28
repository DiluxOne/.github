"""#1426: the hourly sweep reads every open autopilot pull request again.
v7.48.0 put `isInMergeQueue` in its `gh pr view --json` list, a field the
runners' `gh` does not know: every read failed, each pull request logged
"could not be read" and nothing was retaken. The merge queue state is read
through GraphQL (`autopilot.py in-merge-queue`) and merged into the pull
request's JSON; the head's checks are read every page; and CI checks every
field of the sweep's `gh pr view` / `gh pr list` lists against the
installed `gh`'s JSON FIELDS."""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import steps  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]

# `gh pr view --help`'s JSON FIELDS in the runners' gh (2.107.0): the stub
# refuses any other field, as gh does.
RUNNER_FIELDS = set("""additions assignees author autoMergeRequest baseRefName baseRefOid body changedFiles closed closedAt
closingIssuesReferences comments commits createdAt deletions files fullDatabaseId headRefName headRefOid headRepository
headRepositoryOwner id isCrossRepository isDraft labels latestReviews maintainerCanModify mergeCommit mergeStateStatus
mergeable mergedAt mergedBy milestone number potentialMergeCommit projectCards projectItems reactionGroups reviewDecision
reviewRequests reviews state statusCheckRollup title updatedAt url""".split())

PR = {"number": 7, "isDraft": False, "mergeStateStatus": "BLOCKED", "labels": [{"name": "autopilot"}], "headRefOid": "abc",
      "baseRefName": "main", "author": {"login": "dilux-bot[bot]"}, "closingIssuesReferences": [], "body": ""}

# The fake gh: a Python script the stub runs with gh's arguments; FAKE_DATA
# is the JSON of what it answers.
FAKE = r'''
import json, os, sys
data = json.load(open(os.environ["FAKE_DATA"]))
args = sys.argv[1:]
line = " ".join(args)
def pages(key, items):
    chunks = [items[i:i + 100] for i in range(0, len(items), 100)] or [[]]
    if "--slurp" in args:
        print(json.dumps([{key: c, "total_count": len(items)} for c in chunks]))
    else:
        print(json.dumps({key: chunks[0], "total_count": len(items)}))
if args[:2] == ["search", "prs"]:
    print("o/r 7")
elif args[:1] == ["search"]:
    print("")
elif args[:2] == ["pr", "view"]:
    fields = args[args.index("--json") + 1].split(",")
    bad = [f for f in fields if f not in data["fields"]]
    if bad:
        print(f'Unknown JSON field: "{bad[0]}"', file=sys.stderr)
        sys.exit(1)
    print(json.dumps({f: data["pr"].get(f) for f in fields}))
elif args[:2] == ["api", "graphql"]:
    q = next((a for a in args if a.startswith("query=")), "")
    if "isInMergeQueue" in q and data.get("queue") is not None:
        print(json.dumps({"data": {"repository": {"pullRequest": {"id": "P", "headRefOid": "abc", "isInMergeQueue": data["queue"]}}}}))
    else:
        print("graphql: no", file=sys.stderr)
        sys.exit(1)
elif "/check-runs" in line:
    pages("check_runs", data["checks"])
elif "actions/runs?head_sha=" in line:
    pages("workflow_runs", data["runs"])
elif "/rules/branches/" in line:
    print("[[]]")
elif "/branches/" in line:
    print("{}")
elif line.endswith("/logs"):
    print("##[error]The operation was canceled.")
elif "-X" in args and "POST" in args:
    print("")
elif "search/issues" in line:
    print("0")
elif "/comments" in line and "--jq" in args:
    # gh's --jq prints one object per line: no comment, no board (#1549).
    print("")
else:
    print("[]")
'''


def check(i, conclusion="success"):
    return {"id": i, "name": f"unit-{i}", "status": "completed", "conclusion": conclusion, "app": {"slug": "github-actions"},
            "details_url": f"https://github.com/o/r/actions/runs/900/job/{i}", "html_url": f"https://github.com/o/r/runs/{i}",
            "started_at": "2026-12-20T10:00:00Z", "completed_at": "2026-12-20T10:30:00Z"}


RUNS = [{"id": 900, "name": "CI", "status": "completed", "conclusion": "cancelled", "run_attempt": 1, "path": ".github/workflows/ci.yml",
         "html_url": "https://github.com/o/r/actions/runs/900", "created_at": "2026-12-20T10:00:00Z"}]


def sweep(tmp_path, checks, queue=False, fields=RUNNER_FIELDS):
    tmp_path.mkdir(parents=True, exist_ok=True)
    fake, data = tmp_path / "fake_gh.py", tmp_path / "fake.json"
    fake.write_text(FAKE, encoding="utf-8")
    data.write_text(json.dumps({"fields": sorted(fields), "pr": PR, "queue": queue, "checks": checks, "runs": RUNS}), encoding="utf-8")
    s = steps.step("autopilot-sweep.yml", "Bring each one in step", job="sweep")
    return steps.run(s, tmp_path, stubs={"gh": f'exec python3 -I "{fake}" "$@"', "claude": "exit 1", "sleep": ""},
                     env={"REPO": "o/r", "OWNER": "o", "FAKE_DATA": str(data)})


def reruns(ran):
    return [c[-1] for c in ran.of("gh") if c[:3] == ["api", "-X", "POST"] and c[-1].endswith("/rerun")]


def test_c1_the_sweep_reads_an_open_autopilot_pr(tmp_path):
    ran = sweep(tmp_path, [check(1)])
    log = ran.stdout + ran.stderr
    assert "could not be read" not in log, log
    assert re.search(r"^o/r#7: ", ran.stdout, re.M), log
    views = [c for c in ran.of("gh") if c[:2] == ["pr", "view"]]
    assert views and all(f in RUNNER_FIELDS for c in views for f in c[c.index("--json") + 1].split(","))


def test_c1_an_unread_queue_state_counts_as_queued(tmp_path):
    # GraphQL refuses: the warning names it, the pull request is still read
    # and nothing is re-run on it this hour.
    ran = sweep(tmp_path, [check(1, "cancelled")], queue=None)
    log = ran.stdout + ran.stderr
    assert "o/r#7: whether it is in the merge queue could not be read: it counts as queued" in log, log
    assert re.search(r"^o/r#7: ", ran.stdout, re.M) and not reruns(ran), log


def test_c1_in_merge_queue_reads_graphql():
    import importlib.util
    spec = importlib.util.spec_from_file_location("autopilot_in_queue", ROOT / "scripts/autopilot.py")
    ap = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ap)
    assert hasattr(ap, "in_merge_queue"), "no in_merge_queue: the sweep cannot read the merge queue state"
    seen = []

    def answer(value):
        def call(*a):
            seen.append(a)
            return json.dumps({"data": {"repository": {"pullRequest": {"isInMergeQueue": value}}}})
        return call
    assert ap.in_merge_queue("o/r", "7", call=answer(True)) is True
    assert ap.in_merge_queue("o/r", 7, call=answer(False)) is False
    # The repository and number go as variables, never into the query.
    assert seen[0][:2] == ("api", "graphql") and "-F" in seen[0] and "p=7" in seen[0] and "o/r" not in seen[0][3]
    for bad in (answer(None), answer("yes"), lambda *a: "not json"):
        with pytest.raises(RuntimeError):
            ap.in_merge_queue("o/r", 7, call=bad)
    with pytest.raises(RuntimeError):
        ap.in_merge_queue("o/r", "7; x", call=answer(True))


def autopilot():
    import importlib.util
    spec = importlib.util.spec_from_file_location("autopilot_every_page", ROOT / "scripts/autopilot.py")
    ap = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ap)
    return ap


def test_c2_a_cancelled_check_on_the_second_page_runs_again(tmp_path):
    # 101 checks at the head, over two pages: only the last one, on the
    # second page, is red, and it was cancelled.
    checks = [check(i) for i in range(1, 101)] + [check(101, "cancelled")]
    ran = sweep(tmp_path, checks)
    log = ran.stdout + ran.stderr
    assert "could not be read" not in log, log
    assert reruns(ran) == ["repos/o/r/actions/jobs/101/rerun"], log
    # #1549: the pull request's board is read before its re-runs.
    assert any(c[:3] == ["api", "--paginate", "repos/o/r/issues/7/comments?per_page=100"] for c in ran.of("gh")), log
    pages = [c for c in ran.of("gh") if any("/check-runs" in a for a in c)]
    assert pages and all("--paginate" in c and "--slurp" in c for c in pages)
    # In the merge queue, it waits for the queue's own retry.
    queued = sweep(tmp_path / "queued", checks, queue=True)
    assert not reruns(queued), queued.stdout + queued.stderr


def test_c2_the_head_s_failed_jobs_are_read_every_page():
    ap = autopilot()
    runs = [{"id": i, "workflow_id": i, "name": f"W{i}", "status": "completed", "conclusion": "success", "created_at": "2026-12-20T10:00:00Z"}
            for i in range(1, 101)]
    runs.append({"id": 101, "workflow_id": 101, "name": "W101", "status": "completed", "conclusion": "failure", "created_at": "2026-12-20T10:00:00Z"})
    seen = []

    def read(*a):
        seen.append(a)
        if "actions/runs?head_sha=" in a[1]:
            chunks = [runs[:100], runs[100:]]
            return json.dumps([{"workflow_runs": c} for c in chunks]) if "--slurp" in a else json.dumps({"workflow_runs": chunks[0]})
        return json.dumps([{"jobs": [{"id": 5, "name": "unit", "conclusion": "failure"}]}])
    jobs = ap.head_failed_jobs("o/r", "abc", run=read)
    assert [(j["id"], j["workflow_name"]) for j in jobs] == [(5, "W101")]
    assert "--paginate" in seen[0] and "--slurp" in seen[0]


def json_lists():
    """[(subcommand, [field])] of every `gh pr view … --json <list>` and
    `gh pr list … --json <list>` in the sweep's steps, through its YAML."""
    found = []
    for _, s in steps.steps_of("autopilot-sweep.yml"):
        for line in str(s.get("run") or "").splitlines():
            for m in re.finditer(r"\bgh pr (view|list)\b[^\n|;]*?--json[ =]([A-Za-z,]+)", line):
                found.append((m.group(1), m.group(2).split(",")))
    return found


def gh_fields(sub):
    """The JSON FIELDS the installed `gh pr SUB --help` prints."""
    out = subprocess.run(["gh", "pr", sub, "--help"], capture_output=True, text=True, timeout=60,
                         env={k: v for k, v in os.environ.items() if k not in ("GH_TOKEN", "GITHUB_TOKEN")}).stdout
    m = re.search(r"^JSON FIELDS\n(.*?)(?:\n\s*\n|\Z)", out, re.S | re.M)
    assert m, f"`gh pr {sub} --help` prints no JSON FIELDS"
    return {f.strip() for f in m.group(1).replace("\n", ",").split(",") if f.strip()}


def test_c3_every_field_the_sweep_asks_gh_for_is_known():
    if not shutil.which("gh"):
        # CI's runner has the runners' gh: never passed there unchecked.
        assert not os.environ.get("CI"), "no gh on PATH: the sweep's --json fields cannot be checked"
        pytest.skip("no gh on PATH")
    lists = json_lists()
    assert {sub for sub, _ in lists} == {"view", "list"}, lists
    known = {sub: gh_fields(sub) for sub in ("view", "list")}
    unknown = [(sub, f) for sub, fields in lists for f in fields if f not in known[sub]]
    assert not unknown, f"the installed gh does not know these fields of the sweep: {unknown}"
