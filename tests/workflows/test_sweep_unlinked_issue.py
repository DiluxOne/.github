"""#1580: the sweep leaves no autopilot pull request behind because GitHub
did not link it to its issue. DiluxOne/diluxone-fm#600's body says
"Closes #594." and its branch is `feat/594-...`, but GitHub gives an empty
`closingIssuesReferences`: every pass decided `continue` and then said it
closes no issue. The autopilot's own pull request now takes the issue that
its body and its branch both name; any other one stays as GitHub says."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_sweep_holds_unaccepted as held  # noqa: E402
from accepted_fx import person_issue  # noqa: E402

BODY = "## What changes\n\nCloses #7. The autopilot works it here in the open.\n"
UNLINKED = {"number": 5, "isDraft": True, "mergeStateStatus": "BLOCKED", "labels": [{"name": "autopilot"}], "headRefOid": "abc",
            "baseRefName": "main", "author": {"login": "app/dilux-bot"}, "closingIssuesReferences": [], "body": BODY,
            "headRefName": "feat/7-the-records-move", "isCrossRepository": False}


@pytest.fixture()
def ap(monkeypatch):
    monkeypatch.setenv("DX_BOT_LOGIN", "dilux-bot[bot]")
    monkeypatch.setenv("DX_BOT_APP", "dilux-bot")
    spec = importlib.util.spec_from_file_location("autopilot_1580", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def issues(ap, monkeypatch, **changes):
    """The issues pr_json gives, as every command the sweep runs reads them."""
    monkeypatch.setattr(ap, "gh", lambda *a, **k: json.dumps(dict(UNLINKED, **changes)))
    return [i["number"] for i in ap.pr_json("o/r", 5, "headRefOid,closingIssuesReferences")["closingIssuesReferences"]]


def test_c1_the_issue_its_body_and_its_branch_name(ap, monkeypatch):
    assert issues(ap, monkeypatch) == [7]


@pytest.mark.parametrize("changes", [
    {"headRefName": "feat/8-another"}, {"headRefName": "the-records-move"}, {"body": "No issue here."}, {"body": ""}, {"body": None},
    {"body": BODY + "\nCloses #9.\n"}, {"body": "It never closes #7 by itself."}, {"body": "Closes o/other#7."}],
    ids=["another branch", "no number in the branch", "no closes", "empty body", "no body", "two issues", "in a sentence", "another repository"])
def test_c2_when_they_do_not_agree_there_is_none(ap, monkeypatch, changes):
    assert issues(ap, monkeypatch, **changes) == []


@pytest.mark.parametrize("changes", [
    {"author": {"login": "someone"}}, {"labels": []}, {"isCrossRepository": True}, {"isCrossRepository": None}],
    ids=["a person's", "no autopilot label", "a fork's", "unknown origin"])
def test_c3_one_that_is_not_the_autopilots_has_none(ap, monkeypatch, changes):
    assert issues(ap, monkeypatch, **changes) == []


def test_c4_what_github_gives_goes_first(ap, monkeypatch):
    assert issues(ap, monkeypatch, closingIssuesReferences=[{"number": 3}]) == [3]


def test_c5_the_continue_is_asked_for_on_its_issue(tmp_path):
    ran = held.sweep(tmp_path, person_issue(7), tries=3, answers={"pr": UNLINKED})
    log = ran.stdout + ran.stderr
    assert "closes no issue" not in log, log
    assert [c[2] for c in held.continues(ran)] == ["7"], log


def test_c5_an_unaccepted_issue_still_holds_it(tmp_path):
    ran = held.sweep(tmp_path, person_issue(7, labels=()), tries=3, answers={"pr": UNLINKED})
    log = ran.stdout + ran.stderr
    assert not held.continues(ran), log
    assert "o/r#5: held: its issue #7 is not accepted" in ran.stdout, log


def test_c3_the_sweep_takes_no_issue_from_a_persons_text(tmp_path):
    ran = held.sweep(tmp_path, person_issue(7), tries=3, answers={"pr": dict(UNLINKED, author={"login": "someone"})})
    log = ran.stdout + ran.stderr
    assert not held.continues(ran), log
