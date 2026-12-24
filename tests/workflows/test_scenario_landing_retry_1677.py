"""#1677: a release scenario's `push` lands a file on the test repository's
main through a pull request of its own. A scenario is tried again in the same
run of the lane, so what a try lands must differ from what an earlier one
merged: the same text leaves its pull request with no diff, whose floor is
high, and it waits for a person."""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

spec = importlib.util.spec_from_file_location("release_scenarios_1677", ROOT / "scripts" / "release-scenarios.py")
rs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rs)

RUN = "51676714999-1"
BODIES = {"f": "f", "task": "t", "pull": "Closes #{issue}"}


def landed(first_issue, scenario):
    """The text of each file one try of SCENARIO writes, its issues numbered
    from FIRST_ISSUE, in the lane's run RUN."""
    io, issues = [], [first_issue]

    def gh(*a, input=None):
        io.append((a, input))
        if a[:2] == ("issue", "create"):
            issues.append(issues[-1] + 1)
            return f"https://github.com/o/t/issues/{issues[-2]}\n"
        if a[:2] == ("issue", "view"):
            return json.dumps({"labels": [], "closedByPullRequestsReferences": [{"number": 12, "repository": {"nameWithOwner": "o/t"}}]})
        if a[:3] == ("pr", "view", "12"):
            return json.dumps({"number": 12, "body": f"Closes #{first_issue}", "headRefName": "feat/9-x", "title": "feat: x"})
        if a[:3] == ("pr", "view", "14"):
            return json.dumps({"mergedAt": "2026-12-24T22:37:25Z", "state": "MERGED", "body": "Closes #13"})
        if a[:2] == ("pr", "create"):
            return "https://github.com/o/t/pull/14\n"
        if a[0] == "api" and "/contents/" in a[1] and "?ref=" in a[1]:
            raise rs.GhError("gh api: HTTP 404: Not Found", 1, "", "HTTP 404")
        return "s\n" if a[-1:] == (".sha",) else "[]"

    row = rs.play(dict({"id": "p", "opens": {"issue": {"title": "feat: x", "body": "f"}}, "expect": {}}, **scenario),
                  "o/t", "v7-next", BODIES, gh, lambda s: None, 1, run_id=RUN)
    assert row["ok"], row
    return {path: text for c in rs.commits(io) for path, text in c[3].items()}


def test_c1_a_retry_in_the_same_run_lands_another_text():
    push = {"steps": [{"push": "behind"}]}
    first, again = landed(100, push), landed(200, push)
    path = "scenarios/p/behind.md"
    assert RUN in first[path] and RUN in again[path]
    assert first[path] != again[path], "the retry's pull request would have no diff"


def test_c2_a_text_the_scenario_sets_lands_as_it_sets_it():
    before = {"before": [{"lands": "greeting", "says": "hello"}]}
    assert landed(100, before) == landed(200, before) == {"scenarios/p/greeting.md": "hello\n"}
