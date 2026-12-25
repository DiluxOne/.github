"""#1654: the `dependabot-red` lane closes Dependabot's pull request as
superseded only once the autopilot's own pull request of its issue changes
files. The draft the workflow opens from the Spec, before any code, carries
nothing: Dependabot's update stays open, and so does it when the files could
not be read."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PRODUCT = "DiluxOne/diluxone-offload-wordpress"
MINE_URL = f"https://github.com/{PRODUCT}/pull/31"
ISSUE_URL = f"https://github.com/{PRODUCT}/issues/30"


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def dependabot_pr():
    return {"number": 12, "title": "Bump lodash", "author": {"login": "dependabot[bot]"}, "state": "OPEN",
            "headRefName": "dependabot/npm_and_yarn/lodash-4.17.21", "url": f"https://github.com/{PRODUCT}/pull/12"}


FIX = [{"step": "fix", "check": "unit", "why": "`unit` failed twice at this head"}]


def issue_with(mine, **kw):
    issue = {"number": 30, "state": "OPEN", "labels": ["lane:dependabot-red"], "prs": [mine], "url": ISSUE_URL}
    issue.update(kw)
    return issue


def mine_pr(**kw):
    pr = {"number": 31, "url": MINE_URL, "state": "OPEN"}
    pr.update(kw)
    return pr


def test_c1_an_empty_pull_request_leaves_dependabots_open():
    ap = load("autopilot_1654_c1")
    what, why = ap.dependabot_red_step(PRODUCT, dependabot_pr(), FIX, issue_with(mine_pr(changedFiles=0)))
    assert what == "" and MINE_URL in why and "changes no files" in why
    # Its issue closed as completed with an empty pull request: still open.
    closed = issue_with(mine_pr(changedFiles=0, state="MERGED"), state="CLOSED", stateReason="COMPLETED")
    assert ap.dependabot_red_step(PRODUCT, dependabot_pr(), FIX, closed)[0] == ""
