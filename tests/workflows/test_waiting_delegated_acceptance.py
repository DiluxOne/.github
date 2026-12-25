"""The pull request's board reads acceptance as the gates do (#1110 C2): an
autopilot pull request closing a sub-issue the delegated lane accepted
(its parent accepted by a person) never waits on a maintainer's `accepted`.

`waiting.update` runs on the pull request with a fake `gh` on PATH that
answers the sub-issue's GraphQL (autonomy.ISSUE_QUERY, what G2 reads)."""
import importlib.util
import json
import os
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BOT = "dilux-bot[bot]"


def load():
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("waiting_delegated_acceptance", ROOT / "scripts/waiting.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sub_issue(parent_label_actor="User", parent_labelled=True):
    """The sub-issue as ISSUE_QUERY reads it: opened by the bot, linked to a
    parent a person accepted, never edited after."""
    return {
        "number": 65, "title": "Something", "body": "### Problem\n\nx\n", "lastEditedAt": None,
        "authorAssociation": "NONE", "author": {"login": "dilux-bot"}, "issueType": {"name": "Feature"},
        "labels": {"nodes": []}, "userContentEdits": {"nodes": []},
        "timelineItems": {"nodes": [{"__typename": "ParentIssueAddedEvent", "createdAt": "2026-12-01T10:00:00Z"}]},
        "parent": {
            "number": 1108, "state": "OPEN", "stateReason": None, "repository": {"nameWithOwner": "DiluxOne/.github"},
            "labels": {"nodes": [{"name": "accepted"}] if parent_labelled else []},
            "timelineItems": {"nodes": [{"__typename": "LabeledEvent", "label": {"name": "accepted"},
                                         "actor": {"__typename": parent_label_actor, "login": "soydiloreto"}}]},
        },
    }


def pull_request():
    return {
        "__typename": "PullRequest", "number": 70, "title": "fix: something", "url": "https://github.com/DiluxOne/diluxone-slider-wordpress/pull/70",
        "createdAt": "2026-12-01T11:00:00Z", "isDraft": False, "state": "OPEN", "author": {"login": BOT},
        "repository": {"name": "diluxone-slider-wordpress", "nameWithOwner": "DiluxOne/diluxone-slider-wordpress", "isPrivate": False},
        "labels": {"nodes": [{"name": "autopilot"}]}, "reviewThreads": {"nodes": []},
        "comments": {"totalCount": 0, "nodes": []}, "lastComments": {"nodes": []},
        "commits": {"nodes": [{"commit": {"oid": "abc", "statusCheckRollup": {"state": "SUCCESS", "contexts": {"pageInfo": {"hasNextPage": False}, "nodes": []}}}}]},
        "closingIssuesReferences": {"nodes": [{
            "number": 65, "repository": {"nameWithOwner": "DiluxOne/diluxone-slider-wordpress"}, "labels": {"nodes": []},
            "parent": {"number": 1108}, "comments": {"totalCount": 0, "nodes": []}, "lastComments": {"nodes": []}}]},
    }


def fake_gh(tmp_path, monkeypatch, issue):
    data = tmp_path / "issue.json"
    data.write_text(json.dumps({"data": {"repository": {"issue": issue}}}))
    log = tmp_path / "gh.log"
    gh = tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    gh.write_text("#!/usr/bin/env python3\nimport sys\n"
                  f"open({str(log)!r}, 'a').write(' '.join(sys.argv[1:3]) + '\\n')\n"
                  "if sys.argv[1:3] == ['api', 'graphql'] and any('issue(number: $i)' in a for a in sys.argv):\n"
                  f"    sys.stdout.write(open({str(data)!r}).read())\n"
                  "    sys.exit(0)\n"
                  "sys.stderr.write('unexpected call')\nsys.exit(1)\n")
    gh.chmod(gh.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{gh.parent}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("DX_BOT_LOGIN", BOT)
    monkeypatch.delenv("DX_AUTOPILOT", raising=False)
    monkeypatch.delenv("REPO_AUTONOMY", raising=False)
    monkeypatch.delenv("ORG_AUTONOMY", raising=False)
    return log


def board(tmp_path, monkeypatch, issue, decides=True):
    log = fake_gh(tmp_path, monkeypatch, issue)
    waiting = load()
    # #1369 C3: the sub-issue is in another repository than its parent's,
    # so whether its acceptor decides there is read too (deciders.py).
    import autonomy
    monkeypatch.setattr(autonomy, "may_accept_live", lambda repo, who, number="": decides, raising=False)
    puts = []
    waits = waiting.update("DiluxOne/diluxone-slider-wordpress", 70, ["soydiloreto"], read=pull_request, put=lambda *a: puts.append(a))
    return waiting, waits, log


def test_a_sub_issue_accepted_by_policy_waits_on_no_acceptance(tmp_path, monkeypatch):
    waiting, waits, log = board(tmp_path, monkeypatch, sub_issue())
    assert waits is not None
    assert waits["what"] != waiting.action("an acceptance")
    assert "accepted" not in waits["what"] and "an acceptance" not in waits["step"]
    assert waits["what"] == waiting.action("a person's merge")
    assert log.read_text().count("api graphql") == 1


def test_a_parent_no_person_accepted_still_waits_on_the_acceptance(tmp_path, monkeypatch):
    waiting, waits, _ = board(tmp_path, monkeypatch, sub_issue(parent_label_actor="Bot"))
    assert waits["what"] == waiting.action("an acceptance")


def test_an_issue_that_cannot_be_read_waits_on_the_acceptance(tmp_path, monkeypatch):
    waiting, waits, _ = board(tmp_path, monkeypatch, None)
    assert waits["what"] == waiting.action("an acceptance")


def test_a_sub_issue_whose_parents_acceptor_does_not_decide_here_waits_on_the_acceptance(tmp_path, monkeypatch):
    """#1369 C3: across repositories, the parent's acceptance counts only
    where its acceptor decides."""
    waiting, waits, _ = board(tmp_path, monkeypatch, sub_issue(), decides=False)
    assert waits["what"] == waiting.action("an acceptance")
