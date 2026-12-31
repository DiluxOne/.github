"""#2017: a split parent's criterion whose merged pull request names two test
files on its `Test:` line, separated by a comma, is met when both are on main
and the checks are green; with one of them missing it is not met."""
import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("split_2017", ROOT / "scripts" / "split.py")
split = importlib.util.module_from_spec(spec)
spec.loader.exec_module(split)

REPO = "o/a"
MERGE = "m" * 40
ROW = {"repo": REPO, "number": 1}
FIRST = "tests/Integration/HeldAccountTest.php"
SECOND = "tests/Unit/DiluxOneUsers/HeldDetailsTest.php"
BODY = f"- [x] **C1** Given a held account\n  Test: {FIRST}, {SECOND}\n"
GREEN = {"id": 1, "name": "verify", "status": "completed", "conclusion": "success",
         "app": {"id": 15368}, "check_suite": {"id": 1001}}


class Reader:
    """depends.py's reader as _validate uses it: GitHub answers 404 for a path
    that is not a file on main, exactly as written (a trailing comma included)."""

    def __init__(self, on_main):
        self.on_main = set(on_main)

    def closing(self, repo, n):
        return [{"number": 7, "merged": True, "sha": MERGE}]

    def api(self, path, repo=None, *a, **k):
        if path.endswith("/pulls/7"):
            return {"body": BODY, "head": {"sha": "h" * 40}}
        m = re.search(r"/contents/([^?]+)\?ref=main$", path)
        if m:
            if m.group(1) not in self.on_main:
                raise RuntimeError(f"gh api {path}: HTTP 404 Not Found")
            return {"type": "file"}
        if f"/commits/{MERGE}/check-runs" in path:
            return {"total_count": 1, "check_runs": [GREEN]}
        if "/rules/branches/" in path:
            return []
        if re.search(r"/branches/[^/?]+$", path):
            return {"name": "main", "protection": {}}
        if "/actions/runs" in path:
            return {"total_count": 0, "workflow_runs": []}
        return {"default_branch": "main"}


def test_a_criterion_naming_two_test_files_on_main_is_met():
    assert split._validate(Reader({FIRST, SECOND}), "")(ROW, "C1") is True


def test_a_criterion_naming_two_test_files_with_one_missing_on_main_is_not_met():
    assert split._validate(Reader({FIRST}), "")(ROW, "C1") is False
    assert split._validate(Reader({SECOND}), "")(ROW, "C1") is False
