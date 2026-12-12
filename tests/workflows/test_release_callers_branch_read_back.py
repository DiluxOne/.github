"""#1112: the release lane's `point_callers` creates `ci/callers-<ref>` from
the test repository's main and commits the callers there. GitHub may answer
404 to a read of a ref it has just created, so the commit starts from the
head the branch was created at, never from that branch read back."""
import base64
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CALLER = "jobs:\n  t:\n    uses: O/.github/.github/workflows/issue-triage.yml@v7\n"


def scenarios():
    spec = importlib.util.spec_from_file_location("release_scenarios_1112", ROOT / "scripts/release-scenarios.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Opened(Exception):
    pass


def test_the_callers_commit_starts_from_the_head_the_branch_was_created_at():
    rs = scenarios()
    calls, graphql = [], []

    def run(*args, input=None):
        calls.append(args)
        if args[:2] == ("api", "repos/o/t/contents/.github/workflows"):
            return json.dumps([{"name": "issues.yml"}])
        if args[:2] == ("api", "repos/o/t/contents/.github/workflows/issues.yml"):
            return json.dumps({"content": base64.b64encode(CALLER.encode()).decode()})
        if args[:2] == ("api", "repos/o/t") and "--jq" in args:
            return "main\n"
        if args[:2] == ("pr", "list"):
            return "[]"
        if args[:2] == ("api", "repos/o/t/git/ref/heads/main"):
            return "h1\n"
        if args[:2] == ("api", "repos/o/t/git/refs"):
            return "{}"
        if args[:2] == ("api", "repos/o/t/git/ref/heads/ci/callers-v7-next"):
            # Just created, and not yet seen by this read.
            raise rs.GhError("gh api repos/o/t/git/ref/heads/ci/callers-v7-next", 1, "", "gh: Not Found (HTTP 404)")
        if args[:2] == ("api", "graphql"):
            graphql.append(json.loads(input))
            return "{}"
        if args[:2] == ("pr", "create"):
            raise Opened()
        return "[]"

    err = None
    try:
        rs.point_callers("o/t", "v7-next", run=run, central="O/.github", sleep=lambda s: None, minutes=1)
    except Opened:
        pass
    except RuntimeError as e:
        err = str(e)
    assert err is None, f"the callers did not reach v7-next: {err}"
    assert len(graphql) == 1, calls
    assert graphql[0]["variables"]["input"]["expectedHeadOid"] == "h1"
    assert graphql[0]["variables"]["input"]["branch"]["branchName"] == "ci/callers-v7-next"


def test_a_scenario_branch_is_written_from_the_head_it_was_made_at():
    rs = scenarios()
    graphql = []

    def run(*args, input=None):
        if args[:3] == ("api", "-X", "DELETE"):
            raise rs.GhError("gh api -X DELETE", 1, "", "gh: Not Found (HTTP 404)")
        if args[:2] == ("api", "repos/o/t/commits/HEAD"):
            return "h9\n"
        if args[:2] == ("api", "repos/o/t/git/refs"):
            return "{}"
        if args[:2] == ("api", "repos/o/t/git/ref/heads/test/scenario-a"):
            raise rs.GhError("gh api repos/o/t/git/ref/heads/test/scenario-a", 1, "", "gh: Not Found (HTTP 404)")
        if args[:2] == ("api", "graphql"):
            graphql.append(json.loads(input))
            return "{}"
        return "[]"

    made = rs.fresh_branch("o/t", "test/scenario-a", run)
    assert made == "h9", made
    err = None
    try:
        rs.write_file("o/t", "test/scenario-a", "scenarios/a/pull.md", "x", run, head=made)
    except (RuntimeError, TypeError) as e:
        err = str(e)
    assert err is None, err
    assert graphql and graphql[0]["variables"]["input"]["expectedHeadOid"] == "h9"
