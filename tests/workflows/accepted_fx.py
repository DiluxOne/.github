"""Fixtures for `autopilot.py accepted` (#1438): the issue as GitHub's
GraphQL gives it (autonomy.ISSUE_QUERY), a `gh` stub's case that answers
that query from a file per issue, and a seal of its PRD on the receipts'
fixture (RECEIPTS_FIXTURE).

    from accepted_fx import person_issue, sub_issue, graphql_case, seal
    files = write_issues(tmp_path, {5: sub_issue(5)})
    stub = graphql_case(files) + other_cases

Not a test file: pytest collects only `test_*.py`."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BODY = "### Problem\n\nIt breaks.\n\n### Acceptance criteria\n\nC1: Given x, when y, then z.\n"


def receipts():
    spec = importlib.util.spec_from_file_location("receipts_accepted_fx", ROOT / "scripts" / "receipts.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _labels(names):
    return {"nodes": [{"name": n} for n in names]}


def person_issue(number, labels=("accepted",), body=BODY, events=()):
    """An issue a person accepted (`accepted`, last added by a User)."""
    nodes = [{"__typename": "LabeledEvent", "createdAt": "2026-12-01T00:00:00Z", "label": {"name": "accepted"},
              "actor": {"__typename": "User", "login": "maintainer"}}] if "accepted" in labels else []
    return {"number": number, "title": f"#{number}", "body": body, "lastEditedAt": None, "authorAssociation": "MEMBER",
            "author": {"login": "someone"}, "issueType": {"name": "Task"}, "labels": _labels(labels),
            "userContentEdits": {"nodes": []}, "timelineItems": {"nodes": nodes + list(events)}, "parent": None}


def sub_issue(number, parent=1, labels=(), body=BODY, events=()):
    """A delegated sub-issue (#189): no `accepted`, no lane label, linked to
    PARENT, which a person accepted; opened by a member, never edited."""
    return {"number": number, "title": f"#{number}", "body": body, "lastEditedAt": None, "authorAssociation": "MEMBER",
            "author": {"login": "someone"}, "issueType": {"name": "Task"}, "labels": _labels(labels),
            "userContentEdits": {"nodes": []},
            "timelineItems": {"nodes": [{"__typename": "ParentIssueAddedEvent", "createdAt": "2026-12-01T00:00:00Z"}] + list(events)},
            "parent": {"number": parent, "state": "OPEN", "stateReason": None, "repository": {"nameWithOwner": "o/r"},
                       "labels": _labels(["accepted"]),
                       "timelineItems": {"nodes": [{"__typename": "LabeledEvent", "label": {"name": "accepted"},
                                                    "actor": {"__typename": "User", "login": "maintainer"}}]}}}


def write_issues(tmp_path, issues):
    """{number: path} of each issue's GraphQL answer, written under TMP_PATH."""
    d = Path(tmp_path) / "graphql"
    d.mkdir(parents=True, exist_ok=True)
    out = {}
    for n, issue in issues.items():
        p = d / f"{n}.json"
        p.write_text(json.dumps({"data": {"repository": {"issue": issue}}}), encoding="utf-8")
        out[n] = p
    return out


def graphql_case(files):
    """The `case "$*"` arms of a gh stub that answer autonomy.read_issue for
    each issue of FILES ({number: path}); to put first in the stub's case."""
    return "".join(f'  "api graphql -f query="*"-F i={n}") cat "{p}" ;;\n' for n, p in files.items())


def seal(fx, number, body=BODY):
    """A seal of BODY's PRD for issue NUMBER on the receipts' fixture FX."""
    d = Path(fx) / "issues" / str(number)
    d.mkdir(parents=True, exist_ok=True)
    (d / "prd-2026-12-01T00-00-00Z.json").write_text(json.dumps({"kind": "prd-seal", "issue": number, "prd_sha256": receipts().prd_hash(body)}),
                                                    encoding="utf-8")


def lane_issue(number, lane, run_id=42, repo="o/r", app="dilux-bot", body=BODY):
    """An issue a lane opened and labelled (autonomy.lane_accepts' general
    origin: its App, the run its marker names, LANE_RUN its run)."""
    marker = f"<!-- dx-lane: {lane} run: https://github.com/{repo}/actions/runs/{run_id} -->\n"
    issue = person_issue(number, labels=(f"lane:{lane}",), body=marker + body)
    issue["author"] = {"login": f"{app}[bot]"}
    issue["timelineItems"]["nodes"].append({"__typename": "LabeledEvent", "createdAt": "2026-12-01T00:00:00Z",
                                            "label": {"name": f"lane:{lane}"}, "actor": {"__typename": "Bot", "login": f"{app}[bot]"}})
    return issue


def lane_run(tmp_path, workflow, run_id=42):
    """LANE_RUN's file: the run that opened a lane's issue."""
    p = Path(tmp_path) / "lane-run.json"
    p.write_text(json.dumps({"id": run_id, "path": f".github/workflows/{workflow}"}), encoding="utf-8")
    return p


def search_arm(numbers=(), total=None, when="", repo="o/r"):
    """A gh stub's `case` arm that answers autopilot.py candidates' search
    (`search/issues ... -f page=N`) with NUMBERS; WHEN, a quoted piece of the
    pattern (e.g. `'label:"accepted"'`) that picks the query."""
    items = [{"number": n, "repository_url": f"https://api.github.com/repos/{repo}"} for n in numbers]
    body = json.dumps({"total_count": len(items) if total is None else total, "items": items})
    return f"  *search/issues*{when}*'-f page='*) echo '{body}' ;;\n"
