"""#1521 C1: a sync pull request (the branch scripts/sync-repos.py opens, in
the repository, by dilux-bot) whose required workflow ended in
`startup_failure` again after the sweep's re-run is the engine's own: the
next sweep makes one empty commit on its branch through the API (the pull
request gets a new head, and the push starts the required workflow), and
no `required_unstarted_head` is written, so nobody is asked. A branch that
only looks like one (cross-repository, or opened by someone else) still
says `unstarted`."""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load():
    spec = importlib.util.spec_from_file_location("autopilot_1521", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load()
H = "a" * 40
NEW = "b" * 40
TREE = "c" * 40
REQUIRED = ".github/workflows/org-pull-request.yml"
RULES = [{"type": "workflows", "parameters": {"workflows": [{"path": REQUIRED, "repository_id": 1, "ref": "refs/heads/main"}]}}]
RUN = {"id": 7, "path": f"DiluxOne/.github/{REQUIRED}@refs/heads/main", "status": "completed",
       "conclusion": "startup_failure", "run_attempt": 2, "head_sha": H}
BRANCH = "chore/12-org-shared-files"


def sync_branch(*args):
    got = getattr(ap, "sync_branch", None)
    assert got is not None, "scripts/autopilot.py has no sync_branch (#1521)"
    return got(*args)


def node(**more):
    out = {"number": 5, "isDraft": False, "headRefOid": H, "headRefName": BRANCH, "baseRefName": "main",
           "isCrossRepository": False, "author": {"login": ap.org.APP}, "labels": {"nodes": []}}
    out.update(more)
    return out


def sweep(monkeypatch, nodes):
    """sweep_required_start with GitHub stubbed down to the API calls
    review_push makes: the commits made, the refs moved, the board's
    writes."""
    commits, refs, writes = [], [], []

    def gh(*args, input_text=None):
        if args[:2] == ("api", "graphql") and "isInMergeQueue" in " ".join(args):
            return json.dumps({"data": {"repository": {"pullRequest": {"isInMergeQueue": False}}}})
        if args[:2] == ("api", "graphql"):
            return json.dumps({"data": {"repository": {"pullRequests": {"nodes": nodes}}}})
        if "/rules/branches/" in args[1]:
            return json.dumps(RULES)
        if "head_sha=" in args[1]:
            return json.dumps({"workflow_runs": [RUN]})
        if args[:2] == ("api", "repos/o/r/pulls/5"):
            return json.dumps({"sha": H, "ref": BRANCH})
        if args[:2] == ("api", f"repos/o/r/git/commits/{H}"):
            return TREE
        if "git/commits" in " ".join(args) and "POST" in args:
            commits.append(args)
            return NEW
        if "git/refs/heads/" in " ".join(args) and "PATCH" in args:
            refs.append(args)
            return ""
        raise AssertionError(args)

    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item: ({}, True))
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", **keys: writes.append((n, keys)))
    failed = ap.sweep_required_start("o/r")
    return commits, refs, writes, failed


def test_c1_a_sync_pull_request_gets_a_new_head_and_nobody_is_asked(monkeypatch):
    commits, refs, writes, failed = sweep(monkeypatch, [node()])
    assert len(commits) == 1, "one empty commit on the sync branch"
    assert any(TREE in " ".join(c) for c in commits), "the empty commit keeps the head's tree"
    assert len(refs) == 1 and any(BRANCH in " ".join(r) for r in refs), "the branch moves to the new commit"
    assert writes == [(5, {"required_push_head": NEW})]
    assert not any("required_unstarted_head" in keys for _, keys in writes)
    assert failed == []


def test_c1_every_sync_run_branch_of_the_policy_counts():
    policy = ap.autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
    for name in ("chore/3-org-shared-files", "ci/40-org-workflow-callers", "chore/7-org-pre-pr"):
        assert sync_branch(node(headRefName=name), policy), name
    for name in ("chore/x-org-shared-files", "chore/3-org-shared-files-2", "fix/3-org-shared-files", "chore/-org-pre-pr"):
        assert not sync_branch(node(headRefName=name), policy), name


def test_c1_a_branch_that_only_looks_like_one_is_not_pushed(monkeypatch):
    for other in (node(isCrossRepository=True), node(author={"login": "someone"})):
        commits, refs, writes, failed = sweep(monkeypatch, [other])
        assert commits == [] and refs == []
        assert writes == [(5, {"required_unstarted_head": H})]


def test_c1_a_claimed_sync_pull_request_is_not_pushed(monkeypatch):
    commits, refs, writes, _ = sweep(monkeypatch, [node(labels={"nodes": [{"name": ap.CLAIMED}]})])
    assert commits == [] and writes == [(5, {"required_unstarted_head": H})]


def test_c1_the_sweep_reads_the_head_branch_name():
    assert "headRefName" in ap.OPEN_PRS
