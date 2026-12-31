"""#2005: a split parent is validated on the checks the repository requires.
A check its rules do not require (`mutations`), cancelled or still running at
the part's merge commit, neither makes a met criterion read as not met nor
makes the parent wait, while the required check (`verify`) ended in success."""
import importlib.util
import json
import re
import stat
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("split_2005", ROOT / "scripts" / "split.py")
split = importlib.util.module_from_spec(spec)
spec.loader.exec_module(split)

REPO = "o/a"
MERGE = "m" * 40
ROW = {"repo": REPO, "number": 1}
BODY = "- [x] **C1** Given …\n  Test: tests/test_one.py\n"
ACTIONS = {"id": 15368, "slug": "github-actions"}
REQUIRED = "verify"
RULES = [{"type": "required_status_checks",
          "parameters": {"required_status_checks": [{"context": REQUIRED}]}}]


def run(cid, rid, name, status, conclusion):
    """A check run of the push workflow run RID."""
    return {"id": cid, "name": name, "status": status, "conclusion": conclusion, "app": ACTIONS,
            "check_suite": {"id": rid + 1000}, "head_sha": MERGE,
            "details_url": f"https://github.com/{REPO}/actions/runs/{rid}/job/{cid}",
            "workflow_run": {"id": rid, "event": "push"}}


def workflow_run(rid):
    return {"id": rid, "event": "push", "status": "completed", "conclusion": "success", "head_sha": MERGE,
            "check_suite_id": rid + 1000, "repository": {"full_name": REPO}}


class Reader:
    """depends.py's reader as _validate uses it: the merge commit's check
    runs, its workflow runs, and the rules of `main` requiring `verify`."""

    def __init__(self, checks, workflow_runs):
        self.checks, self.workflow_runs = checks, workflow_runs

    def closing(self, repo, n):
        return [{"number": 7, "merged": True, "sha": MERGE}]

    def api(self, path, repo=None, *a, **k):
        if path.endswith("/pulls/7"):
            return {"body": BODY, "head": {"sha": "h" * 40}}
        if f"/commits/{MERGE}/check-runs" in path:
            return {"total_count": len(self.checks), "check_runs": self.checks}
        if "/rules/branches/" in path:
            return RULES
        if re.search(r"/branches/[^/?]+$", path):
            return {"name": "main", "protection": {"required_status_checks": {"contexts": []}}}
        m = re.search(r"/actions/runs/(\d+)(?:\?|$)", path)
        if m:
            return next((w for w in self.workflow_runs if w["id"] == int(m.group(1))), {})
        if "/actions/runs" in path:
            return {"total_count": len(self.workflow_runs), "workflow_runs": self.workflow_runs}
        return {"default_branch": "main"}


@pytest.fixture(autouse=True)
def gh_that_knows_the_rules(tmp_path, monkeypatch):
    """Should the fix read the rules through `gh` rather than the reader, the
    same rules answer there: no network, no token."""
    fake = tmp_path / "bin" / "gh"
    fake.parent.mkdir()
    fake.write_text(f"#!{sys.executable}\n"
                    "import json, sys\n"
                    f"rules = {json.dumps(RULES)}\n"
                    "args = ' '.join(sys.argv[1:])\n"
                    "if 'rules/branches' in args:\n"
                    "    print(json.dumps([rules] if '--slurp' in args else rules))\n"
                    "elif '/branches/' in args:\n"
                    "    print(json.dumps({'protection': {'required_status_checks': {'contexts': []}}}))\n"
                    "else:\n"
                    "    print('{}')\n")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{fake.parent}:/usr/bin:/bin")


def validated(status, conclusion):
    checks = [run(1, 10, REQUIRED, "completed", "success"), run(2, 20, "mutations", status, conclusion)]
    runs = [workflow_run(10), workflow_run(20)]
    return split._validate(Reader(checks, runs), "tests/test_flow.py")(ROW, "C1")


def test_a_cancelled_check_the_repository_does_not_require_leaves_a_met_criterion_met():
    assert validated("completed", "cancelled") is True


def test_a_check_the_repository_does_not_require_still_running_is_not_waited_for():
    assert validated("in_progress", None) is True
