"""The board reads an acceptance by policy as an acceptance (#1487): an
issue the `dependabot-red` lane accepted (no `accepted` label, no parent,
`lane:dependabot-red`) and its autopilot pull request never wait on the
maintainer's acceptance, nor mention them for it (C1); an issue with neither
the label nor a lane still waits on it, as before, and is never read (C2).

`waiting.update` runs with a fake `gh` on PATH that answers the issue's
GraphQL (autonomy.ISSUE_QUERY, what G2 reads) and the Dependabot pull
request it names (autonomy.read_pull)."""
import importlib.util
import json
import os
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BOT = "dilux-bot[bot]"
REPO = "DiluxOne/diluxone-slider-wordpress"
LANE = "lane:dependabot-red"


def load():
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("waiting_policy_acceptance", ROOT / "scripts/waiting.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def lane_issue(label_actor="dilux-bot"):
    """The lane's issue as ISSUE_QUERY reads it: opened by the lane's App,
    which added its label last, a Task, naming Dependabot's pull request #12,
    never edited."""
    return {
        "number": 65, "title": "Dependabot's update is red", "lastEditedAt": None,
        "body": "### Problem\n\nx\n\n<!-- dx-lane: dependabot-red pr: 12 -->\n",
        "authorAssociation": "NONE", "author": {"login": "dilux-bot"}, "issueType": {"name": "Task"},
        "labels": {"nodes": [{"name": LANE}]}, "userContentEdits": {"nodes": []}, "parent": None,
        "timelineItems": {"nodes": [{"__typename": "LabeledEvent", "label": {"name": LANE},
                                     "actor": {"__typename": "Bot", "login": label_actor}}]},
    }


def closing(labels):
    return {"number": 65, "repository": {"nameWithOwner": REPO}, "labels": {"nodes": [{"name": n} for n in labels]},
            "parent": None, "comments": {"totalCount": 0, "nodes": []}, "lastComments": {"nodes": []}}


def pull_request(labels):
    return {
        "__typename": "PullRequest", "number": 70, "title": "fix: a red update", "url": f"https://github.com/{REPO}/pull/70",
        "createdAt": "2026-12-01T11:00:00Z", "isDraft": False, "state": "OPEN", "author": {"login": BOT},
        "repository": {"name": "diluxone-slider-wordpress", "nameWithOwner": REPO, "isPrivate": False},
        "labels": {"nodes": [{"name": "autopilot"}]}, "reviewThreads": {"nodes": []},
        "comments": {"totalCount": 0, "nodes": []}, "lastComments": {"nodes": []},
        "commits": {"nodes": [{"commit": {"oid": "abc", "statusCheckRollup": {"state": "SUCCESS", "contexts": {"pageInfo": {"hasNextPage": False}, "nodes": []}}}}]},
        "closingIssuesReferences": {"nodes": [closing(labels)]},
    }


def issue_item(labels):
    return {
        "__typename": "Issue", "number": 65, "title": "Dependabot's update is red", "url": f"https://github.com/{REPO}/issues/65",
        "createdAt": "2026-12-01T10:00:00Z", "state": "OPEN", "body": "x", "author": {"login": BOT},
        "repository": {"name": "diluxone-slider-wordpress", "nameWithOwner": REPO, "isPrivate": False},
        "labels": {"nodes": [{"name": n} for n in labels]}, "assignees": {"nodes": []}, "parent": None,
        "comments": {"totalCount": 0, "nodes": []}, "lastComments": {"nodes": []},
        "timelineItems": {"nodes": []}, "closedByPullRequestsReferences": {"totalCount": 1},
    }


def fake_gh(tmp_path, monkeypatch, issue):
    data = tmp_path / "issue.json"
    data.write_text(json.dumps({"data": {"repository": {"issue": issue}}}))
    pr = tmp_path / "pr.json"
    pr.write_text(json.dumps({"number": 12, "user": {"login": "dependabot[bot]"}}))
    log = tmp_path / "gh.log"
    gh = tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    gh.write_text("#!/usr/bin/env python3\nimport sys\n"
                  f"open({str(log)!r}, 'a').write(' '.join(sys.argv[1:3]) + '\\n')\n"
                  "if sys.argv[1:3] == ['api', 'graphql'] and any('issue(number: $i)' in a for a in sys.argv):\n"
                  f"    sys.stdout.write(open({str(data)!r}).read())\n"
                  "    sys.exit(0)\n"
                  f"if sys.argv[1:3] == ['api', 'repos/{REPO}/pulls/12']:\n"
                  f"    sys.stdout.write(open({str(pr)!r}).read())\n"
                  "    sys.exit(0)\n"
                  "sys.stderr.write('unexpected call')\nsys.exit(1)\n")
    gh.chmod(gh.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{gh.parent}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("DX_BOT_LOGIN", BOT)
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    for name in ("DX_AUTOPILOT", "REPO_AUTONOMY", "ORG_AUTONOMY", "DX_BOT_APP"):
        monkeypatch.delenv(name, raising=False)
    return log


def board(tmp_path, monkeypatch, item, issue=None):
    log = fake_gh(tmp_path, monkeypatch, lane_issue() if issue is None else issue)
    waiting = load()
    puts = []
    waits = waiting.update(REPO, item["number"], ["soydiloreto"], read=lambda: item, put=lambda *a: puts.append(a))
    return waiting, waits, log, puts


def asks_acceptance(waiting, waits):
    return bool(waits) and (waits["what"] == waiting.action("an acceptance") or "an acceptance" in waits["step"])


# C1: the lane's acceptance counts, on the pull request and on the issue.

def test_c1_the_autopilot_pull_request_of_a_lane_issue_waits_on_no_acceptance(tmp_path, monkeypatch):
    waiting, waits, log, puts = board(tmp_path, monkeypatch, pull_request([LANE]))
    assert not asks_acceptance(waiting, waits)
    assert puts and puts[0][3] == waits
    assert log.read_text().count("api graphql") == 1


def test_c1_the_lane_issue_waits_on_no_acceptance_and_mentions_nobody(tmp_path, monkeypatch):
    waiting, waits, log, _ = board(tmp_path, monkeypatch, issue_item([LANE, "awaiting-acceptance"]))
    assert not asks_acceptance(waiting, waits)
    assert waits is None or not waits.get("who")
    assert log.read_text().count("api graphql") == 1


def test_c1_a_lane_label_a_person_added_still_waits_on_the_acceptance(tmp_path, monkeypatch):
    waiting, waits, _, _ = board(tmp_path, monkeypatch, issue_item([LANE, "awaiting-acceptance"]), lane_issue(label_actor="someone"))
    assert asks_acceptance(waiting, waits)
    assert waits["who"] == ["soydiloreto"]


def test_c1_a_lane_issue_that_cannot_be_read_still_waits_on_the_acceptance(tmp_path, monkeypatch):
    log = fake_gh(tmp_path, monkeypatch, None)
    waiting = load()
    waits = waiting.update(REPO, 70, ["soydiloreto"], read=lambda: pull_request([LANE]), put=lambda *a: None)
    assert asks_acceptance(waiting, waits)


# C2: neither the label nor a lane: the wait is today's, and nothing is read.

def test_c2_a_pull_request_closing_an_issue_with_no_lane_waits_on_the_acceptance(tmp_path, monkeypatch):
    waiting, waits, log, _ = board(tmp_path, monkeypatch, pull_request([]))
    assert waits["what"] == waiting.action("an acceptance")
    assert not log.exists()


def test_c2_an_issue_with_no_lane_waits_on_the_acceptance_and_mentions_the_maintainer(tmp_path, monkeypatch):
    waiting, waits, log, _ = board(tmp_path, monkeypatch, issue_item(["awaiting-acceptance"]))
    assert waits["what"] == waiting.action("an acceptance")
    assert waits["who"] == ["soydiloreto"]
    assert not log.exists()


def test_c2_a_label_that_only_contains_lane_is_no_lane_and_nothing_is_read(tmp_path, monkeypatch):
    waiting, waits, log, _ = board(tmp_path, monkeypatch, pull_request(["release-lane:x", "dependabot-red"]))
    assert waits["what"] == waiting.action("an acceptance")
    assert waits["who"] == ["soydiloreto"]
    assert not log.exists()
