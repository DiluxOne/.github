"""#1995: GitHub's own error on one write (`gh pr create` failing with
"GraphQL: Something went wrong while executing your query") must not throw
away a version whose scenarios all passed: the lane tries the write again and
releases the version in the same run (criterion C1)."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

GITHUB_ERROR = ("gh pr create: pull request create failed: GraphQL: Something went wrong "
                "while executing your query on 2026-12-31T00:05:58Z.")


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_release_pull_request_that_fails_once_with_githubs_own_error_is_tried_again_and_the_version_is_released(tmp_path, monkeypatch):
    lane = load("release-lane")
    monkeypatch.delenv("DX_RELEASE_TOKEN", raising=False)
    calls, creates, merged = [], [], []

    def run(*argv, input=None, env=None):
        calls.append(argv)
        line = " ".join(str(a) for a in argv)
        if line.startswith("gh pr create"):
            creates.append(argv)
            if len(creates) == 1:
                raise RuntimeError(GITHUB_ERROR)
            return "https://github.com/O/.github/pull/700\n"
        if line.startswith("gh pr merge"):
            merged.append(argv)
            return ""
        if line.startswith("gh pr view"):
            if merged:
                return json.dumps({"mergedAt": "2026-12-31T00:10:00Z", "mergeCommit": {"oid": "abc123"}, "state": "MERGED", "headRefOid": "h1"})
            return json.dumps({"mergedAt": None, "state": "OPEN", "headRefOid": "h1",
                               "statusCheckRollup": [{"name": "ci", "status": "COMPLETED"}]})
        if line.startswith("gh pr checks"):
            return json.dumps([{"name": "ci", "bucket": "pass"}])
        if line.startswith("gh run list") or line.startswith("gh pr list"):
            return "[]"
        if "rev-parse origin/main" in line or "rev-parse abc123^" in line:
            return "p1\n"
        if "changelog.py build" in line:
            return "# Changelog\n"
        if "changelog.py notes" in line:
            return "notes\n"
        if line.startswith("gh release view"):
            raise RuntimeError("release not found")
        return ""

    plan = {"version": "v7.10.1", "major": "v7", "previous": "v7.10.0", "sha": "p1"}
    try:
        out = lane.release(plan, "O/.github", run=run, sleep=lambda seconds: None, minutes=1, root=str(tmp_path))
    except RuntimeError as err:
        out = {"raised": str(err)}

    assert out.get("version") == "v7.10.1", out
    assert len(creates) == 2
    assert any(c[3:5] == ("tag", "v7.10.1") for c in calls)
