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
