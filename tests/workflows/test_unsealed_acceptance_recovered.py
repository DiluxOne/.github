"""#1653: an issue a person accepted whose sealing failed is sealed by the
engine when it takes it up again, in that person's name, and starts with no
second acceptance; one whose text or title changed since, or accepted by
someone who does not decide, is not. The recovery runs with GitHub and the
receipts stood in; the sweep's and the start's steps run their own scripts."""
import datetime
import importlib.util
import json
from pathlib import Path

import pytest

import steps
import test_autopilot_sweep_start as start

ROOT = Path(__file__).resolve().parents[2]
REPO, AT = "DiluxOne/x", "2026-12-22T06:42:48Z"
BEFORE, AFTER = "2026-12-22T06:29:57Z", "2026-12-22T06:50:00Z"
PRD = ("### Problem\n\nIt fails.\n\n### Scope\n\n- This.\n\n### Out of scope\n\n- That.\n\n### Acceptance criteria\n\n"
       "C1: Given a, when b, then c.\n\n### Criticality\n\nNormal\n")


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_1653", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert hasattr(mod, "seal_recover"), "the engine seals no acceptance whose sealing failed"
    return mod


def label(name="accepted", at=AT, who="boss", kind="User", event="LabeledEvent"):
    return {"__typename": event, "createdAt": at, "actor": {"__typename": kind, "login": who}, "label": {"name": name}}


def issue(events=None, **over):
    return {"state": "OPEN", "body": PRD, "lastEditedAt": BEFORE, "labels": {"nodes": [{"name": "accepted"}]},
            "timelineItems": {"nodes": [label()] if events is None else events}, **over}


def recover(monkeypatch, item, seal="unsealed", decides=("boss",), sealing=0, refused=None, minutes=None):
    """seal_recover on #9 as ITEM; the seals written and the comments made."""
    ap, seals, said = autopilot(), [], []

    def gh(*args, **kw):
        if args[:2] == ("api", "graphql"):
            return json.dumps({"data": {"repository": {"issue": item}}})
        assert args[:2] == ("issue", "comment"), args
        said.append(args[-1])
        return ""

    def script(name, args, env):
        if name == "depends.py" and args == ["check"]:
            return (0, "{}", "") if refused is None else (1, refused, "")
        if name == "depends.py":
            assert args == ["live"]
            return 0, '["o/r#3"]\n', ""
        if args == ["verify-prd"]:
            return (1 if seal == "changed" else 0), seal + "\n", ""
        assert args == ["seal-prd"]
        assert env["BLOCKED_BY"] == '["o/r#3"]', "sealed with no relation for the sweep's guard"
        seals.append((env["ACCEPTED_BY"], Path(env["BODY"]).read_text(encoding="utf-8")))
        return sealing, "{}", ""

    monkeypatch.setattr(ap, "refresh_board", lambda *a: None)
    # The runner of "Test first" has the files with no git repository.
    monkeypatch.setattr(ap, "dependabot_red_policy_ref", lambda: "0123456789ab")
    if minutes is not None:
        item["timelineItems"]["nodes"][0]["createdAt"] = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=minutes)).isoformat()
    got = ap.seal_recover(REPO, 9, gh, script, lambda who: (who in decides, "a code owner decides"))
    return got, seals, said


def test_c1_it_is_sealed_in_the_name_of_who_accepted_it(monkeypatch):
    (ok, why), seals, said = recover(monkeypatch, issue())
    assert ok, why
    assert seals == [("boss", PRD)]
    assert len(said) == 1 and "`boss`" in said[0] and "@" not in said[0]


def test_c1_a_text_never_edited_and_other_labels_since(monkeypatch):
    events = [label(who="eve", at=BEFORE), label(at=BEFORE, event="UnlabeledEvent"), label(), label("autopilot:continue", AFTER, "dilux-bot", "Bot")]
    assert recover(monkeypatch, issue(events, lastEditedAt=None))[1] == [("boss", PRD)]


@pytest.mark.parametrize("item", [
    issue(lastEditedAt=AFTER), issue(lastEditedAt=AT),
    issue([label(), {"__typename": "RenamedTitleEvent", "createdAt": AFTER}]),
], ids=["edited after", "edited the same second", "renamed after"])
def test_c2_a_change_after_the_acceptance_asks_for_it_again(monkeypatch, item):
    (ok, why), seals, said = recover(monkeypatch, item)
    assert not ok and "changed after it was accepted" in why
    assert seals == [] and said == []


@pytest.mark.parametrize("item", [
    issue([label(who="eve")]), issue([label(who="dilux-bot", kind="Bot")]), issue([]),
    issue([label(), label(at=AFTER, event="UnlabeledEvent")]),
    {k: v for k, v in issue().items() if k != "lastEditedAt"}, issue(lastEditedAt="?"),
    issue(labels={"nodes": []}), issue(state="CLOSED"), issue(body="no PRD"),
], ids=["who does not decide", "a bot", "no history", "taken off", "edits unread", "edit time unread", "no label", "closed", "not ready"])
def test_c3_nothing_is_sealed(monkeypatch, item):
    (ok, _), seals, said = recover(monkeypatch, item)
    assert not ok and seals == [] and said == []


def test_c3_an_issue_that_cannot_be_read_or_whose_seal_says_otherwise(monkeypatch):
    with pytest.raises(RuntimeError):
        recover(monkeypatch, None)
    with pytest.raises(RuntimeError):
        recover(monkeypatch, issue(), seal="error: HTTP 502")
    for seal in ("changed", "match"):
        (ok, _), seals, _ = recover(monkeypatch, issue(), seal=seal)
        assert not ok and seals == []


def test_c1_a_seal_that_cannot_be_written_is_not_said(monkeypatch):
    with pytest.raises(RuntimeError):
        recover(monkeypatch, issue(), sealing=1)
    (ok, why), _, said = recover(monkeypatch, issue(), sealing=3)
    assert not ok and "G3" in why and said == []


def test_c1_its_own_job_is_given_the_time_to_seal_it(monkeypatch):
    with pytest.raises(RuntimeError, match="may still seal it"):
        recover(monkeypatch, issue(), minutes=110)
    assert recover(monkeypatch, issue(), minutes=130)[0][0]


def test_c3_dependencies_refused_or_unread_seal_nothing(monkeypatch):
    (ok, why), seals, _ = recover(monkeypatch, issue(), refused='{"refused": ["o/r#3 depends on it"]}')
    assert not ok and "o/r#3 depends on it" in why and seals == []
    with pytest.raises(RuntimeError):
        recover(monkeypatch, issue(), refused="HTTP 502")


@pytest.mark.parametrize("who,sealed", [("boss", True), ("eve", False), ("", False)])
def test_c3_what_blocks_it_changed_since_only_by_who_decides(monkeypatch, who, sealed):
    change = {"__typename": "BlockedByRemovedEvent", "createdAt": AFTER, "actor": {"login": who}}
    (ok, _), seals, _ = recover(monkeypatch, issue([label(), change]))
    assert ok is sealed and bool(seals) is sealed


def test_c1_c2_what_the_steps_read_of_each_answer(monkeypatch, capsys):
    ap = autopilot()
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("NUMBER", "9")

    def answer(got):
        def recovered(repo, number):
            if isinstance(got, Exception):
                raise got
            return got
        monkeypatch.setattr(ap, "seal_recover", recovered)
        return ap.main(["seal-recover"]), capsys.readouterr().out.strip()

    assert answer((True, "accepted by boss")) == (0, "#9: sealed: accepted by boss")
    assert answer((False, "its text changed")) == (1, "#9: its text changed")
    assert answer(RuntimeError("HTTP 502"))[0] == 2
    assert answer(ap.SealPending("too soon")) == (3, "#9: too soon")


# The sweep's step: `accepted` refuses the unsealed issue until the recovery
# seals it (a file it leaves); FAKE_RECOVERS=0, it must not.
RECOVERING = '''import os, sys
flag = os.path.join(os.environ["RUNNER_TEMP"], "sealed")
if sys.argv[1:2] == ["seal-recover"]:
    if os.environ.get("FAKE_RECOVERS") == "0":
        print("#9: its text changed"); sys.exit(1)
    open(flag, "w").close(); print("#9: sealed: accepted by boss"); sys.exit(0)
if sys.argv[1:2] == ["accepted"] and not os.path.exists(flag):
    print("#9: not accepted: its PRD is not sealed"); sys.exit(1)
'''


@pytest.mark.parametrize("recovers", ["1", "0"])
def test_c1_c2_the_sweep_seals_it_and_starts_it(tmp_path, monkeypatch, recovers):
    monkeypatch.setattr(start, "CENTRAL", RECOVERING + start.CENTRAL)
    ran, _ = start.sweep(tmp_path, FAKE_RECOVERS=recovers)
    assert ran.code == 0, ran.stdout + ran.stderr
    assert len(start.continued(ran)) == int(recovers), ran.stdout
    if recovers == "0":
        assert "not started: #9: not accepted: its PRD is not sealed (#9: its text changed)" in ran.stdout


def test_c1_the_start_asks_for_the_recovery_before_it_refuses():
    run = steps.step("autopilot.yml", "May it start", job="prep")["run"]
    assert "autopilot.py seal-recover" in run, "the start refuses an unsealed acceptance and never tries to seal it"
    ask = run.index("autopilot.py seal-recover")
    assert run.index("The acceptance was taken back") < ask < run.index("The autopilot did not run: the issue's PRD is not the one sealed")
