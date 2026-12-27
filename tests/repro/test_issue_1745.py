"""#1745: a red `CodeQL` check leaves an autopilot pull request stuck. The
check of code scanning is published by the App `github-advanced-security`,
which the sweep's read of the head kept out, while the board (waiting.py,
GitHub's rollup of every App) promised the next sweep's step. A red check
of code scanning with alerts starts one fix round with each alert (C1);
the same alerts after it wait on a maintainer (C2); a review asked for at
the head runs although it is red (C3); alerts that cannot be read start
nothing, said by name (C4); and a red check of an App the sweep does not
count is never promised to the next sweep (C5).
"""
import importlib.util
import inspect
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


AP = load("autopilot_1745", "autopilot.py")
WAITING = load("waiting_1745", "waiting.py")
REPO = f"{AP.org.ORG}/product"
SCAN = "github-advanced-security"
ANNOTATIONS = [
    {"path": "tests/test_api.py", "start_line": 12, "end_line": 12, "annotation_level": "failure",
     "title": "py/clear-text-logging-sensitive-data", "message": "This expression logs sensitive data (password) as clear text."},
    {"path": "src/app.py", "start_line": 40, "end_line": 41, "annotation_level": "warning",
     "title": "py/unused-import", "message": "Import of 'os' is not used."},
]


def check_runs(codeql="failure", codeql_app=SCAN):
    return [
        {"id": 10, "name": "build", "status": "completed", "conclusion": "success", "app": {"slug": "github-actions"},
         "details_url": f"https://github.com/{REPO}/actions/runs/5/job/10", "html_url": f"https://github.com/{REPO}/runs/10"},
        {"id": 11, "name": "Analyze (python)", "status": "completed", "conclusion": "success", "app": {"slug": "github-actions"},
         "details_url": f"https://github.com/{REPO}/actions/runs/6/job/11", "html_url": f"https://github.com/{REPO}/runs/11"},
        {"id": 77, "name": "CodeQL", "status": "completed", "conclusion": codeql, "app": {"slug": codeql_app},
         "details_url": f"https://github.com/{REPO}/security/code-scanning", "html_url": f"https://github.com/{REPO}/runs/77",
         "output": {"title": "2 new alerts", "summary": "2 new alerts including 1 high severity security vulnerability"}},
    ]


def reader(codeql="failure", annotations=ANNOTATIONS, codeql_app=SCAN):
    """gh's stand-in for read_head_checks: the head's check runs, no
    required check, no workflow run busy, and CodeQL's annotations."""
    calls = []

    def read(*args):
        path = args[1]
        calls.append(path)
        if "/rules/branches/" in path:
            return "[]"
        if "/branches/" in path:
            return "{}"
        if "/check-runs/77/annotations" in path:
            if isinstance(annotations, Exception):
                raise annotations
            return json.dumps([annotations])
        if "/check-runs" in path:
            runs = check_runs(codeql, codeql_app)
            return json.dumps([{"total_count": len(runs), "check_runs": runs}])
        if "/actions/runs?" in path:
            return json.dumps([{"total_count": 0, "workflow_runs": []}])
        raise RuntimeError(f"unexpected read {path}")
    read.calls = calls
    return read


def steps_at(head="h1", board=None, **kw):
    required, runs, busy = AP.read_head_checks(REPO, head, "main", read=reader(**kw), notes=[])
    if board is None:
        return AP.head_check_steps(required, runs, busy, [])
    return AP.head_check_steps(required, runs, busy, [], board=board)


def pr(head="h1"):
    return {"number": 9, "isDraft": False, "headRefOid": head, "mergeStateStatus": "CLEAN", "labels": [{"name": "autopilot"}],
            "author": {"login": AP.BOT_LOGINS[0]}}


def test_c1_a_red_code_scanning_check_with_alerts_starts_one_fix_round_with_each_alert():
    steps = steps_at()
    fix = [s for s in steps if s.get("step") == "fix"]
    assert len(fix) == 1, f"a red check of code scanning starts no fix round: {steps}"
    step = fix[0]
    assert step["check"] == "CodeQL" and step.get("scan") is True, step
    assert [(a["rule"], a["path"], a["line"]) for a in step["alerts"]] == [
        ("py/clear-text-logging-sensitive-data", "tests/test_api.py", 12), ("py/unused-import", "src/app.py", 40)], step["alerts"]
    for a in ANNOTATIONS:
        assert f"{a['title']} {a['path']}:{a['start_line']} {a['message']}" in step["output"], step["output"]
    assert "CodeQL" in step["why"], step["why"]
    # The sweep asks for the round as for any red check (#1392's path).
    what, why = AP.sweep_step(pr(), head_steps=steps)
    assert what == "continue" and why.startswith("red at its head after its re-runs") and "CodeQL" in why, (what, why)
    # The round's input carries each alert's rule, file, line and message;
    # the pull request's board takes the alerts' signature at this head.
    written = []
    failed = AP.head_checks_apply(REPO, 9, 4, "h1", fix, call=lambda *a: "", state={},
                                  board=lambda repo, n, item="issue", **kw: written.append((item, n, kw)))
    assert failed == [], failed
    issue = [kw for item, n, kw in written if item == "issue" and n == 4]
    assert issue and issue[0]["red_checks"][0]["check"] == "CodeQL" and issue[0]["red_checks_head"] == "h1", written
    for a in ANNOTATIONS:
        assert a["title"] in issue[0]["red_checks_log"] and f"{a['path']}:{a['start_line']}" in issue[0]["red_checks_log"], issue[0]
    on_pr = [kw for item, n, kw in written if item == "pr" and n == 9]
    assert on_pr and on_pr[0]["scan_fix"] == {"sig": step["sig"], "head": "h1"}, written
    # Its round's apply step reads the issue's board: a counted round (`fix`).
    assert AP.red_checks_of(fix)[0]["check"] == "CodeQL"


def pr_item(head="h2", checks=None):
    """waiting.py's item: the autopilot's ready pull request, its rollup's
    check runs (name, conclusion, App) at HEAD."""
    nodes = [{"__typename": "CheckRun", "name": n, "status": "COMPLETED", "conclusion": c,
              **({"checkSuite": {"app": {"slug": app}}} if app else {})}
             for n, c, app in (checks or [("build", "SUCCESS", "github-actions"), ("CodeQL", "FAILURE", SCAN)])]
    return {"__typename": "PullRequest", "number": 9, "url": f"https://github.com/{REPO}/pull/9", "state": "OPEN", "isDraft": False,
            "author": {"login": AP.BOT}, "labels": {"nodes": [{"name": "autopilot"}]}, "closingIssuesReferences": {"nodes": []},
            "repository": {"nameWithOwner": REPO},
            "commits": {"nodes": [{"commit": {"oid": head, "statusCheckRollup": {"state": "FAILURE", "contexts": {
                "pageInfo": {"hasNextPage": False}, "nodes": nodes}}}}]}}


def test_c2_the_same_alerts_after_its_round_start_no_second_round_and_wait_on_a_maintainer(monkeypatch):
    assert "board" in inspect.signature(AP.head_check_steps).parameters, "the sweep reads no round of code scanning already asked for"
    sig = [s for s in steps_at("h1") if s.get("step") == "fix"][0]["sig"]
    board = {"scan_fix": {"sig": sig, "head": "h1"}}
    # At the head its round was asked for: nothing again.
    assert [s for s in steps_at("h1", board=board) if s.get("check") == "CodeQL"] == []
    # After the round, at a new head, the same alerts: no second round.
    steps = steps_at("h2", board=board)
    assert [s.get("step") for s in steps] == ["scan-same"], steps
    what, why = AP.sweep_step(pr("h2"), head_steps=steps)
    assert what == "" and "CodeQL" in why and "py/unused-import" in why and "maintainer" in why, (what, why)
    # A line moved by the round is still the same alert.
    moved = [dict(a, start_line=a["start_line"] + 3) for a in ANNOTATIONS]
    assert [s.get("step") for s in steps_at("h2", board=board, annotations=moved)] == ["scan-same"]
    # Other alerts after it are a new round.
    other = [dict(ANNOTATIONS[0], message="Another sink.")]
    assert [s.get("step") for s in steps_at("h2", board=board, annotations=other)] == ["fix"]
    # The pull request's board names the alerts at that head.
    written = []
    AP.head_checks_apply(REPO, 9, 4, "h2", steps, call=lambda *a: "", state={},
                         board=lambda repo, n, item="issue", **kw: written.append((item, n, kw)))
    same = [kw["scan_same"] for item, n, kw in written if item == "pr" and "scan_same" in kw]
    assert same and same[0]["head"] == "h2" and same[0]["check"] == "CodeQL" and len(same[0]["alerts"]) == 2, written
    assert not [kw for item, n, kw in written if item == "issue"], "no round is asked for the same alerts"
    # The board says the alerts and whom it waits on.
    monkeypatch.setattr(WAITING, "board_of", lambda item, read_all=None: ({"scan_same": same[0], "scan_fix": board["scan_fix"]}, True))
    what, who = WAITING.blocker(pr_item("h2"))
    assert who == WAITING.MAINTAINER, (what, who)
    assert "py/clear-text-logging-sensitive-data tests/test_api.py:12" in what and "py/unused-import src/app.py:40" in what, what
    got = WAITING.waits_of(pr_item("h2"), ["boss"])
    assert got["role"] == WAITING.MAINTAINER and "py/unused-import" in got["what"] and "next sweep" not in got["what"], got
    # At a later head it no longer holds: the next sweep's again.
    assert WAITING.blocker(pr_item("h3"))[1] != WAITING.MAINTAINER


def sweep_node(red=("CodeQL", SCAN)):
    nodes = [{"__typename": "CheckRun", "name": "build", "status": "COMPLETED", "conclusion": "SUCCESS"},
             {"__typename": "CheckRun", "name": red[0], "status": "COMPLETED", "conclusion": "FAILURE"}]
    return {"number": 9, "isDraft": False, "headRefOid": "h1", "baseRefName": "main", "isCrossRepository": False,
            "labels": {"nodes": [{"name": "autopilot"}, {"name": "review:full"}]},
            "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "FAILURE", "contexts": {
                "pageInfo": {"hasNextPage": False}, "nodes": nodes}}}}]}}


def test_c3_a_review_asked_for_at_the_head_runs_although_code_scanning_is_red(monkeypatch):
    ran, reads = [], []

    def gh(*args):
        path = next((a for a in args if isinstance(a, str) and a.startswith("repos/")), "")
        reads.append(path)
        if "/commits/h1/check-runs" in path:
            runs = check_runs()
            runs[0]["name"] = "build"
            return json.dumps([{"total_count": len(runs), "check_runs": runs}])
        raise AssertionError(f"unexpected call {args}")

    def rereview_run(repo, node, board, latest_ref):
        ran.append(board.get("rereview"))
        done = board.get("rereview_ran") == board.get("rereview")
        board["rereview_ran"] = board.get("rereview")
        return not done

    board = {"rereview": "h1:description"}
    node = sweep_node()
    monkeypatch.setattr(AP, "gh", gh)
    monkeypatch.setattr(AP, "open_pr_nodes", lambda owner, name: [node])
    monkeypatch.setattr(AP, "rollup_rest", lambda *a, **k: "")
    monkeypatch.setattr(AP, "board_state", lambda repo, n, item="issue": (board, True))
    monkeypatch.setattr(AP, "rereview_run", rereview_run)
    for later in ("kept_rereview", "empty_range_rereview", "decision_rerun", "decision_redo"):
        monkeypatch.setattr(AP, later, lambda *a, **k: (_ for _ in ()).throw(AssertionError("a decision runs while a check is red")))
    assert AP.sweep_decision_rerun(REPO, "v1") == []
    assert ran == ["h1:description"], "the review asked for at the head did not run while only code scanning is red"
    # Once per ask: the next sweep runs nothing again.
    assert AP.sweep_decision_rerun(REPO, "v1") == []
    assert ran == ["h1:description", "h1:description"] and board["rereview_ran"] == "h1:description"
    # A red check of GitHub Actions still holds it, as before.
    ran.clear()
    monkeypatch.setattr(AP, "open_pr_nodes", lambda owner, name: [sweep_node(("build", "github-actions"))])
    assert AP.sweep_decision_rerun(REPO, "v1") == [] and ran == []
    # A check named `CodeQL` of another App is not code scanning.
    monkeypatch.setattr(AP, "gh", lambda *a: json.dumps([{"total_count": 1, "check_runs": [dict(check_runs(codeql_app="someone")[2])]}]))
    monkeypatch.setattr(AP, "open_pr_nodes", lambda owner, name: [sweep_node()])
    assert AP.sweep_decision_rerun(REPO, "v1") == [] and ran == []


def test_c4_alerts_that_cannot_be_read_start_nothing_and_the_check_is_named(monkeypatch, capsys):
    for annotations in (RuntimeError("HTTP 502"), []):
        steps = steps_at("h1", annotations=annotations)
        scan = [s for s in steps if s.get("check") == "CodeQL"]
        assert [s.get("step") for s in scan] == ["unreadable"] and scan[0].get("scan") is True, steps
        assert "CodeQL" in scan[0]["why"] and "could not be read" in scan[0]["why"], scan[0]
        # The sweep starts nothing, and says which check.
        what, why = AP.sweep_step(pr("h1"), head_steps=steps)
        assert what == "" and "`CodeQL`" in why and "nothing starts" in why, (what, why)
    assert "CodeQL" in capsys.readouterr().out, "the read that failed is not said by name"
    # The pull request's board says the same.
    written = []
    AP.head_checks_apply(REPO, 9, 4, "h1", steps, call=lambda *a: "", state={},
                         board=lambda repo, n, item="issue", **kw: written.append((item, n, kw)))
    unread = [kw["scan_unread"] for item, n, kw in written if item == "pr" and "scan_unread" in kw]
    assert unread and unread[0]["head"] == "h1" and unread[0]["check"] == "CodeQL", written
    assert not [kw for item, n, kw in written if item == "issue"], "a round started from alerts that could not be read"
    monkeypatch.setattr(WAITING, "board_of", lambda item, read_all=None: ({"scan_unread": unread[0]}, True))
    what, who = WAITING.blocker(pr_item("h1"))
    assert "`CodeQL`" in what and "could not be read" in what and who == WAITING.MAINTAINER, (what, who)
    got = WAITING.waits_of(pr_item("h1"), ["boss"])
    assert "CodeQL" in got["what"] and "next sweep" not in got["what"], got


def test_c5_a_red_check_the_sweep_does_not_count_is_never_promised_to_the_next_sweep(monkeypatch):
    promise = (WAITING.NOT_RERUN, WAITING.NEXT_SWEEP)
    monkeypatch.setattr(WAITING, "board_of", lambda item, read_all=None: ({}, True))
    for checks in ([("build", "SUCCESS", "github-actions"), ("SonarCloud Code Analysis", "FAILURE", "sonarqubecloud")],
                   [("CodeQL", "FAILURE", "someone-else")]):
        item = pr_item("h1", checks)
        what, who = WAITING.blocker(item)
        assert what not in promise and who == WAITING.MAINTAINER, (what, who)
        assert checks[-1][0] in what, what
        text = WAITING.waits_of(item, ["boss"])["what"]
        for said in promise:
            assert WAITING.ACTIONS[said] not in text, text
        assert "next sweep" not in text and "fix round" not in text, text
    # A commit status the sweep does not run either.
    item = pr_item("h1")
    item["commits"]["nodes"][0]["commit"]["statusCheckRollup"]["contexts"]["nodes"] = [
        {"__typename": "StatusContext", "context": "ci/external", "state": "FAILURE"}]
    assert WAITING.blocker(item)[0] not in promise
    # The sweep itself starts nothing for it.
    runs = [{"id": 1, "name": "SonarCloud Code Analysis", "status": "completed", "conclusion": "failure", "app": "sonarqubecloud"}]
    assert AP.head_check_steps([], runs, []) == []
    # A check the sweep counts keeps its promise: GitHub Actions', code
    # scanning's before its round, or one whose App the rollup does not name.
    for checks in ([("build", "FAILURE", "github-actions")], [("CodeQL", "FAILURE", SCAN)], [("build", "FAILURE", None)],
                   [("build", "FAILURE", "github-actions"), ("SonarCloud Code Analysis", "FAILURE", "sonarqubecloud")]):
        assert WAITING.blocker(pr_item("h1", checks)) == (WAITING.NOT_RERUN, WAITING.AUTOPILOT), checks
    # The engine's own verdict keeps its wait.
    check, app = WAITING._verdict_check()
    assert check and WAITING.blocker(pr_item("h1", [(check, "FAILURE", app)])) == (WAITING.NOT_RERUN, WAITING.AUTOPILOT)
