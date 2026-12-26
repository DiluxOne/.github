"""#1748: the board of a pull request that brings a repository in step
(lane `org-sync`) asked a maintainer to accept it although the lane had
accepted its issue: `lane_accepted` (scripts/waiting.py) called
`autonomy.lane_accepts` without the reads a lane judged by `sync_accepts`
or `carry_accepts` needs, so it always answered "could not be read". The
board now judges a lane's issue with the same reads the gates give it
(`autonomy.issue_reads`).

C1: an open pull request whose issue org-sync accepts does not ask for an
acceptance, and nobody is mentioned for one.
C2: the same pull request with an issue the lane refuses asks the
maintainer for the acceptance, as today.
C3: a read of GitHub that fails while the lane is judged leaves the issue
not accepted, as today.
C4: every lane of policy/autonomy.yml whose judgement reads GitHub gets
from the board the same reads the gate's `lane-accept` gives it.
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import autonomy  # noqa: E402
import waiting  # noqa: E402

REPO = "DiluxOne/diluxone-offload-wordpress"
SHA = "0123456789abcdef0123456789abcdef01234567"
BOSS = ["boss"]


def sync_issue(number=31, edited=None, actor="dilux-bot"):
    """An org-sync issue as autonomy.read_issue gives it: opened and
    labelled by dilux-bot, carrying a `files` run's marker, never edited."""
    marker = autonomy.sync_marker("org-sync", REPO, "files", SHA, {".github/CODEOWNERS": "* @soydiloreto\n"})
    return {"number": number, "author": {"login": "dilux-bot"}, "lastEditedAt": edited, "issueType": {"name": "Task"},
            "body": "The organisation keeps some files the same.\n\n🤖 AI-generated · scripts/sync-repos.py\n\n" + marker,
            "labels": {"nodes": [{"name": "lane:org-sync"}]},
            "timelineItems": {"nodes": [{"__typename": "LabeledEvent", "label": {"name": "lane:org-sync"},
                                         "actor": {"__typename": "Bot", "login": actor}}]}}


def sync_pr(number=31, labels=("lane:org-sync",)):
    """The open pull request that closes it, as the board reads it."""
    return {"__typename": "PullRequest", "number": 32, "isDraft": False, "url": f"https://github.com/{REPO}/pull/32",
            "labels": {"nodes": []}, "author": {"login": "dilux-bot"}, "repository": {"nameWithOwner": REPO},
            "commits": {"nodes": []},
            "closingIssuesReferences": {"nodes": [{"number": number, "repository": {"nameWithOwner": REPO},
                                                   "labels": {"nodes": [{"name": n} for n in labels]}}]}}


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    for k in ("DX_AUTOPILOT", "REPO_AUTONOMY", "ORG_AUTONOMY", "LANE_RUN", "LANE_ADVISORY", "LANE_RELEASED", "LANE_EQUIVALENT",
              "LANE_PR", "LANE_CHANGE", "PR", "LANE_SCOPE", "LANE_ISSUE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    waiting._LANE_ACCEPTED.clear()
    yield
    waiting._LANE_ACCEPTED.clear()


def org_fixture(tmp_path, monkeypatch, merged):
    p = tmp_path / "org.json"
    p.write_text(json.dumps({"merged": merged}), encoding="utf-8")
    monkeypatch.setenv("LANE_ORG", str(p))


def board(issue):
    """The pull request's board after lane_accepted, with the real judge."""
    item = waiting.lane_accepted(sync_pr(issue["number"] if issue else 31), read=lambda r, n: issue)
    return waiting.blocker(item), waiting.waits_of(item, BOSS)


def test_c1_an_issue_the_lane_accepts_asks_for_no_acceptance(tmp_path, monkeypatch):
    org_fixture(tmp_path, monkeypatch, True)
    (what, _who), waits = board(sync_issue())
    assert what != "an acceptance"
    # Nobody is mentioned for an acceptance: the board's wait is another.
    assert not (waits or {}).get("step", "").startswith("an acceptance")
    assert "accept it" not in (waits or {}).get("what", "")


@pytest.mark.parametrize("issue", [sync_issue(edited="2026-12-26T09:30:00Z"), sync_issue(actor="someone")],
                         ids=["edited", "label-by-someone-else"])
def test_c2_an_issue_the_lane_refuses_asks_the_maintainer(tmp_path, monkeypatch, issue):
    org_fixture(tmp_path, monkeypatch, True)
    (what, who), waits = board(issue)
    assert (what, who) == ("an acceptance", waiting.MAINTAINER)
    assert waits["step"].startswith("an acceptance") and waits["who"] == BOSS


def test_c3_a_compare_that_cannot_be_read_leaves_it_unaccepted(tmp_path, monkeypatch):
    org_fixture(tmp_path, monkeypatch, None)
    assert board(sync_issue())[0] == ("an acceptance", waiting.MAINTAINER)


def test_c3_gh_failing_on_the_compare_leaves_it_unaccepted(monkeypatch):
    monkeypatch.delenv("LANE_ORG", raising=False)
    monkeypatch.setattr(autonomy, "ORG_COMPARE_PAUSE", 0)
    monkeypatch.setattr(autonomy, "gh_bytes", lambda *a, **k: "")
    assert board(sync_issue())[0] == ("an acceptance", waiting.MAINTAINER)


def test_c3_a_read_that_raises_leaves_it_unaccepted(monkeypatch):
    monkeypatch.delenv("LANE_ORG", raising=False)

    def broken(*a, **k):
        raise RuntimeError("HTTP 502")
    monkeypatch.setattr(autonomy, "read_org", broken)
    assert board(sync_issue())[0] == ("an acceptance", waiting.MAINTAINER)
    waiting._LANE_ACCEPTED.clear()
    item = waiting.lane_accepted(sync_pr(), read=broken)
    assert waiting.blocker(item) == ("an acceptance", waiting.MAINTAINER)
