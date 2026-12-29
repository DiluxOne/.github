"""#1392 C8: a red Dependabot pull request of a product (any adopted
repository but DiluxOne/.github) is taken by the autopilot, through the
`dependabot-red` lane the maintainer chose (option 1 on #1392): once its
required check is still red after its re-runs, the sweep opens one Task
issue that names it, lane-accepted; the autopilot works that issue on its
own branch and its pull request supersedes Dependabot's, which the sweep
closes with a link to it; when the autopilot cannot, the sweep closes both
with the reason. Dependabot's branch is never pushed to. Its board waits on
the autopilot while it is open, never on `dependabot`."""
import importlib.util
import subprocess
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import step  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PRODUCT = "DiluxOne/diluxone-offload-wordpress"
CENTRAL = "DiluxOne/.github"
BOT = "dilux-bot"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def dependabot_pr(**kw):
    pr = {"number": 12, "title": "Bump lodash from 4.17.20 to 4.17.21", "author": {"login": "dependabot[bot]"}, "state": "OPEN",
          "headRefName": "dependabot/npm_and_yarn/lodash-4.17.21", "headRefOid": "b" * 40, "url": f"https://github.com/{PRODUCT}/pull/12"}
    pr.update(kw)
    return pr


FIX = [{"step": "fix", "check": "unit", "url": f"https://github.com/{PRODUCT}/actions/runs/5/job/6", "conclusion": "failure",
        "why": "`unit` failed twice at this head", "output": "FAILED tests/test_x.py::test_y"}]
RERUN = [{"step": "rerun", "target": "job", "id": 6, "check": "unit", "why": "`unit` failed once at this head"}]


def test_c8_the_lane_is_in_the_policy_for_products_only():
    policy = yaml.safe_load((ROOT / "policy/autonomy.yml").read_text())
    lane = policy["lanes"]["dependabot-red"]
    assert lane["accept"] == "policy" and lane["type"] == "Task" and lane["origin"].get("dependabot")
    autonomy = load("autonomy_c8_check", "autonomy.py")
    assert autonomy.problems(policy) == []
    assert autonomy.lane_open(policy, "dependabot-red", PRODUCT, "")[0] is True


def test_c8_the_sweep_opens_one_issue_once_it_is_still_red():
    ap = load("autopilot_c8_step", "autopilot.py")
    # Re-runs first, as any check's: the sweep's head-checks steps.
    assert ap.dependabot_red_step(PRODUCT, dependabot_pr(), RERUN, None)[0] == "rerun"
    what, why = ap.dependabot_red_step(PRODUCT, dependabot_pr(), FIX, None)
    assert what == "open" and "unit" in why
    # Never in DiluxOne/.github, never a pull request someone else opened,
    # nothing when its checks could not be read or are green.
    assert ap.dependabot_red_step(CENTRAL, dependabot_pr(), FIX, None)[0] == ""
    assert ap.dependabot_red_step(PRODUCT, dependabot_pr(author={"login": "someone"}), FIX, None)[0] == ""
    assert ap.dependabot_red_step(PRODUCT, dependabot_pr(), [{"step": "unreadable", "why": "the head's check runs could not be read"}], None)[0] == ""
    assert ap.dependabot_red_step(PRODUCT, dependabot_pr(), [], None)[0] == ""
    # One issue: once it is open, it is not opened again.
    issue = {"number": 30, "state": "OPEN", "labels": ["lane:dependabot-red"], "prs": []}
    assert ap.dependabot_red_step(PRODUCT, dependabot_pr(), FIX, issue)[0] == ""


def test_c8_the_issue_is_a_task_the_lane_accepts():
    ap = load("autopilot_c8_issue", "autopilot.py")
    got = ap.dependabot_red_issue(PRODUCT, dependabot_pr(), FIX)
    body = got["body"]
    assert "<!-- dx-lane: dependabot-red pr: 12 -->" in body and "#12" in body and "lodash" in got["title"]
    assert "dependabot/npm_and_yarn/lodash-4.17.21" in body and "never push" in body.lower()
    assert "FAILED tests/test_x.py::test_y" in body
    out = subprocess.run([sys.executable, str(ROOT / "scripts/issue-schema.py"), "check", "--type", "Task"], input=body,
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr
    autonomy = load("autonomy_c8_accept", "autonomy.py")
    policy = yaml.safe_load((ROOT / "policy/autonomy.yml").read_text())
    app = autonomy.lane_app(policy["lanes"]["dependabot-red"].get("origin"))
    issue = {"number": 30, "author": {"login": app}, "body": body, "issueType": {"name": "Task"},
             "labels": {"nodes": [{"name": "lane:dependabot-red"}]},
             "timelineItems": {"nodes": [{"__typename": "LabeledEvent", "label": {"name": "lane:dependabot-red"}, "actor": {"login": app}}]}}
    read = {"dependabot_pr": lambda n: dependabot_pr(number=n)}
    assert autonomy.lane_accepts(policy, issue, None, PRODUCT, "", read)[0] is True
    # Never in DiluxOne/.github; never a pull request Dependabot did not open;
    # never an issue a person opened or labelled; never one it cannot read.
    assert autonomy.lane_accepts(policy, issue, None, CENTRAL, "", read)[0] is False
    assert autonomy.lane_accepts(policy, issue, None, PRODUCT, "", {"dependabot_pr": lambda n: dependabot_pr(author={"login": "mallory"})})[0] is False
    assert autonomy.lane_accepts(policy, dict(issue, author={"login": "mallory"}), None, PRODUCT, "", read)[0] is False
    by_person = dict(issue, timelineItems={"nodes": [{"__typename": "LabeledEvent", "label": {"name": "lane:dependabot-red"}, "actor": {"login": "mallory"}}]})
    assert autonomy.lane_accepts(policy, by_person, None, PRODUCT, "", read)[0] is False
    assert autonomy.lane_accepts(policy, issue, None, PRODUCT, "", {"dependabot_pr": lambda n: None})[0] is False
    assert autonomy.lane_accepts(policy, dict(issue, issueType={"name": "Bug"}), None, PRODUCT, "", read)[0] is False


def test_c8_its_pull_request_supersedes_dependabots_or_both_close():
    ap = load("autopilot_c8_close", "autopilot.py")
    mine = {"number": 31, "url": f"https://github.com/{PRODUCT}/pull/31", "state": "OPEN", "author": {"login": BOT}, "changedFiles": 3}
    issue = {"number": 30, "state": "OPEN", "labels": ["lane:dependabot-red"], "prs": [mine],
             "url": f"https://github.com/{PRODUCT}/issues/30"}
    what, why = ap.dependabot_red_step(PRODUCT, dependabot_pr(), FIX, issue)
    assert what == "supersede" and mine["url"] in why
    # The autopilot stopped (it cannot make it work): both close, with why.
    stopped = dict(issue, labels=["lane:dependabot-red", "needs-human"], prs=[], stop="the new major drops `foo()`; pin it below 5")
    what, why = ap.dependabot_red_step(PRODUCT, dependabot_pr(), FIX, stopped)
    assert what == "close" and "foo()" in why
    # Its issue closed as not planned: Dependabot's closes with it.
    assert ap.dependabot_red_step(PRODUCT, dependabot_pr(), FIX, dict(issue, state="CLOSED", stateReason="NOT_PLANNED", prs=[]))[0] == "close"
    # Comments the sweep writes: the link, the reason, what would let it in, the AI line.
    text = ap.dependabot_red_comment("supersede", why=mine["url"])
    assert mine["url"] in text and "🤖 AI-generated" in text
    text = ap.dependabot_red_comment("close", why="the new major drops `foo()`; pin it below 5")
    assert "foo()" in text and "would let" in text
    assert "run it again" not in text.lower()


def test_c8_the_board_never_waits_on_dependabot():
    wt = load("waiting_c8", "waiting.py")
    pr = {"__typename": "PullRequest", "number": 12, "url": f"https://github.com/{PRODUCT}/pull/12", "state": "OPEN", "isDraft": False,
          "author": {"login": "dependabot"}, "labels": {"nodes": [{"name": "dependencies"}]}, "repository": {"nameWithOwner": PRODUCT},
          "reviewThreads": {"nodes": []}, "closingIssuesReferences": {"nodes": []},
          "commits": {"nodes": [{"commit": {"oid": "b" * 40, "statusCheckRollup": {"state": "FAILURE", "contexts": {"nodes": [
              {"__typename": "CheckRun", "name": "unit", "status": "COMPLETED", "conclusion": "FAILURE"}]}}}}]}}
    what, who = wt.blocker(pr, rounds=5)
    assert who == wt.AUTOPILOT and "Dependabot" in what
    assert wt.people(pr, who, ["soydiloreto"]) == []
    # In DiluxOne/.github no lane takes it: a person's, never Dependabot's.
    central = dict(pr, repository={"nameWithOwner": CENTRAL}, url=f"https://github.com/{CENTRAL}/pull/12")
    assert wt.blocker(central, rounds=5)[1] == wt.MAINTAINER
    # A person's red pull request still waits on its author.
    person = dict(pr, author={"login": "someone"})
    assert wt.blocker(person, rounds=5)[1] == wt.AUTHOR


def test_c8_the_sweep_runs_it_for_every_repository():
    s = step("autopilot-sweep.yml", "Take a red Dependabot pull request")
    assert "autopilot.py dependabot-red" in s["run"]
    assert s["env"].get("REPO") == "${{ matrix.repo }}"


def fake_gh(prs, issues, mine, calls):
    import json

    def read(*args):
        calls.append(args)
        if args[:2] == ("pr", "list") and "app/dependabot" in args:
            return json.dumps(prs)
        if args[:2] == ("issue", "list"):
            return json.dumps(issues)
        if args[:2] == ("pr", "list"):
            return json.dumps(mine)
        if args[:2] == ("pr", "view") and "state,url" in args:
            # #1684: Dependabot's pull request a lane issue names, read exactly: open while listed.
            listed = [p for p in prs if int(p.get("number") or 0) == int(args[2])]
            return json.dumps({"state": listed[0].get("state") or "OPEN" if listed else "CLOSED", "url": f"https://github.com/{PRODUCT}/pull/{args[2]}"})
        if args[:2] == ("pr", "view") and "commits" in args:
            # The review of #1853: the autopilot's own commits after its start.
            return json.dumps({"commits": [{"messageHeadline": "chore(autopilot): start on #30"}, {"messageHeadline": "fix(deps): the new version"}]})
        if args[0] == "api" and "/rules/branches/" in args[1]:
            return json.dumps([[{"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": "unit"}]}}]])
        if args[0] == "api" and "/branches/" in args[1]:
            return "{}"
        if args[0] == "api" and "/check-runs" in args[1]:
            return json.dumps([{"check_runs": [{"id": i, "name": "unit", "status": "completed", "conclusion": "failure",
                                                "app": {"slug": "github-actions"}, "details_url": f"https://github.com/{PRODUCT}/actions/runs/5/job/{i}",
                                                "html_url": f"https://github.com/{PRODUCT}/actions/runs/5/job/{i}",
                                                "started_at": f"2026-12-20T1{i}:00:00Z", "completed_at": f"2026-12-20T1{i}:10:00Z"}
                                               for i in (1, 2)]}])
        if args[0] == "api" and "/actions/runs?" in args[1]:
            return json.dumps([{"workflow_runs": []}])
        if args[0] == "api" and args[1].endswith("/logs"):
            return "FAILED tests/test_x.py::test_y - AssertionError"
        return "https://github.com/x/y/issues/30\n"
    return read


def test_c8_the_sweep_opens_the_issue_then_supersedes(monkeypatch):
    ap = load("autopilot_c8_apply", "autopilot.py")
    monkeypatch.setattr(ap.autonomy, "lane_open", lambda *a: (True, "open"))
    monkeypatch.setattr(ap.autonomy, "policy_in_force", lambda: {})
    # #1429: the issue's hand-off is test_dependabot_red_accepted.py's; here the lane refuses it, offline.
    monkeypatch.setattr(ap, "dependabot_red_script", lambda script, args, env: (1, "not here", "") if script == "autonomy.py" else (0, "", ""),
                        raising=False)
    calls = []
    assert ap.dependabot_red_apply(PRODUCT, True, fake_gh([dependabot_pr()], [], [], calls)) == []
    made = [c for c in calls if c[:3] == ("api", "-X", "POST")]
    assert len(made) == 1 and made[0][3] == f"repos/{PRODUCT}/issues"
    assert "labels[]=lane:dependabot-red" in made[0] and "type=Task" in made[0]
    assert not any(c[:2] == ("pr", "close") for c in calls)
    # Its issue open and the autopilot's pull request open: Dependabot's closes with the link.
    body = ap.dependabot_red_issue(PRODUCT, dependabot_pr(), FIX)["body"]
    issue = {"number": 30, "state": "OPEN", "labels": [{"name": "lane:dependabot-red"}], "url": f"https://github.com/{PRODUCT}/issues/30", "body": body}
    mine = [{"number": 31, "url": f"https://github.com/{PRODUCT}/pull/31", "state": "OPEN", "closingIssuesReferences": [{"number": 30}], "changedFiles": 2}]
    calls = []
    assert ap.dependabot_red_apply(PRODUCT, True, fake_gh([dependabot_pr()], [issue], mine, calls)) == []
    closed = [c for c in calls if c[:2] == ("pr", "close")]
    assert len(closed) == 1 and closed[0][2] == "12" and mine[0]["url"] in closed[0][-1]
    assert not any(c[:3] == ("api", "-X", "POST") for c in calls)
    # Never a push, never in DiluxOne/.github.
    assert not any("push" in c or "git" in c for c in calls)
    calls = []
    assert ap.dependabot_red_apply(CENTRAL, True, fake_gh([dependabot_pr()], [], [], calls)) == [] and calls == []
