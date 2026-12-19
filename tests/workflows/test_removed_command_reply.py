"""#1323 C2: a comment that names a removed command gets a reply.

#1305 removed `/autopilot workflows`: the engine checks a workflow patch
itself and pushes a safe one with no person's comment. A maintainer who
still comments the command (diluxone-fm#508's old board told them to) got
no answer. claim.py's `REMOVED` table names each removed command and what
replaced it; `parse` reads it, and `on_comment` answers once, on an issue or
a pull request, changing no label, board or claim."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMMAND = "/autopilot workflows"


def claim():
    spec = importlib.util.spec_from_file_location("claim_removed", ROOT / "scripts/claim.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_c2_parse_reads_the_removed_command():
    c = claim()
    assert c.parse(COMMAND) == ("removed", "autopilot workflows")
    assert c.parse(COMMAND + " please\nmore text") == ("removed", "autopilot workflows")
    assert c.parse("  " + COMMAND + "  ") == ("removed", "autopilot workflows")
    # Only the first line, and only the command itself.
    assert c.parse("hello\n" + COMMAND) is None
    assert c.parse("/autopilot workflowsx") is None
    assert c.parse("/autopilot more") is None
    assert c.parse("/claim") == ("claim", "")


def run(monkeypatch, is_pr=True, login="soydiloreto", user_type="User"):
    c = claim()
    calls = []

    def fake_gh(*args, input_text=None, check=True):
        calls.append(args)
        return ""

    monkeypatch.setattr(c, "gh", fake_gh)
    monkeypatch.setattr(c, "gh_json", lambda *a: (calls.append(a), {})[1])
    monkeypatch.setattr(c, "permission", lambda repo, who: "admin")
    issue = {"number": 508}
    if is_pr:
        issue["pull_request"] = {"url": "https://api.github.com/repos/o/r/pulls/508"}
    event = {"comment": {"user": {"login": login, "type": user_type}, "body": COMMAND}, "issue": issue}
    got = c.on_comment("o/r", event, c.config({}) if hasattr(c, "config") else {}, c.now())
    return got, calls


def test_c2_a_maintainer_gets_one_reply_and_no_label_changes(monkeypatch):
    got, calls = run(monkeypatch)
    replies = [a for a in calls if a[:2] in (("issue", "comment"), ("pr", "comment"))]
    assert len(replies) == 1, calls
    body = replies[0][replies[0].index("--body") + 1]
    assert "removed" in body and "#1305" in body
    assert "pushes a safe" in body and "itself" in body
    assert "nothing" in body.lower()
    # Nothing else: no label, no board, no claim.
    assert len(calls) == 1, calls
    assert not any("--add-label" in a or "--remove-label" in a for a in calls)
    assert got == []


def test_c2_on_an_issue_too_and_never_to_a_bot(monkeypatch):
    _, calls = run(monkeypatch, is_pr=False)
    assert len([a for a in calls if a[:2] == ("issue", "comment")]) == 1
    _, calls = run(monkeypatch, login="dilux-bot[bot]", user_type="Bot")
    assert calls == []
