"""#1538: an autopilot pull request a person closed unmerged holds its issue
only until a later decision on it. C1: `accepted` added after the close by a
person who may add it lifts the hold. C2: so does a comment after the close by
a person who may answer. Before the close, by a bot, by someone who does not
decide, or unread, the hold stands. scripts/autopilot.py's pure closed_hold,
and autopilot-sweep.yml's "Start a missed one" with the real `closed-hold`,
`continue-held` and `sweep start`, the issue's timeline from a gh stand-in
and deciders.py from its fixture."""
import json

import pytest

import steps
from test_autopilot_sweep_start import CENTRAL, PRD, REAL, ROOT, continued, load

CLOSED_AT = "2026-12-20T01:21:00Z"
BEFORE, AFTER = "2026-12-20T01:00:00Z", "2026-12-22T05:50:00Z"
PRS = [{"number": 12, "body": "Closes #9.", "state": "CLOSED", "mergedAt": None, "closedAt": CLOSED_AT}]
# The commands of this change run for real, whatever the older stand-in does.
FAKE = CENTRAL.replace('["continue-held"])', '["continue-held"], ["closed-hold"])')


def labeled(at, login="boss", label="accepted", kind="User"):
    return {"event": "labeled", "created_at": at, "label": {"name": label}, "actor": {"login": login, "type": kind}}


def commented(at, login="boss", kind="User"):
    return {"event": "commented", "created_at": at, "body": "go on", "user": {"login": login, "type": kind}, "actor": {"login": login, "type": kind}}


def held(events, prs=PRS, accept=("boss",), answer=("boss",)):
    ap = load()
    assert hasattr(ap, "closed_hold"), "a closed pull request holds the issue for ever"
    return ap.closed_hold(prs, 9, events, set(accept), set(answer))


def event(kind, at, login="boss", bot=False):
    return {"kind": kind, "at": at, "login": login, "bot": bot}


def test_the_hold_stands_until_a_later_decision():
    stands = {"pr": 12, "at": CLOSED_AT}
    assert held([]) == stands
    assert held([event("accepted", BEFORE), event("answer", BEFORE)]) == stands
    assert held([event("accepted", CLOSED_AT)]) == stands
    assert held([event("accepted", AFTER)]) is None
    assert held([event("answer", AFTER)]) is None


def test_only_a_person_who_may_decide_that_lifts_it():
    assert held([event("accepted", AFTER, "eve"), event("answer", AFTER, "eve")])
    assert held([event("accepted", AFTER, bot=True), event("answer", AFTER, bot=True)])
    # Each action by its own list.
    assert held([event("accepted", AFTER)], accept=())
    assert held([event("answer", AFTER)], answer=())


def test_the_last_one_closed_holds_and_one_with_no_time_is_never_lifted():
    twice = PRS + [{"number": 15, "body": "Closes #9.", "state": "CLOSED", "mergedAt": None, "closedAt": "2026-12-23T00:00:00Z"}]
    assert held([event("accepted", AFTER)], prs=twice) == {"pr": 15, "at": "2026-12-23T00:00:00Z"}
    timeless = [dict(PRS[0], closedAt=None)]
    assert held([event("accepted", AFTER)], prs=timeless) == {"pr": 12, "at": None}
    # None closed unmerged for this issue: nothing holds.
    assert held([], prs=[dict(PRS[0], body="Closes #90."), dict(PRS[0], mergedAt="t", state="MERGED"), dict(PRS[0], state="OPEN")]) is None


def sweep(tmp_path, events, labels=("accepted",), prs=PRS, board="{}", timeline=None, roles=None, **env):
    fake = f"REAL = {REAL!r}\n" + FAKE
    waiting = ('import json, os\nopen(os.environ["DX_CALLS"], "a").write(json.dumps(["waiting.py", os.environ["GITHUB_REPOSITORY"], os.environ["NUMBER"]]) + "\\n")\n')
    files = {".dx-central/scripts/autopilot.py": fake, ".dx-central/scripts/receipts.py": fake, ".dx-central/scripts/waiting.py": waiting}
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "issue.json").write_text(json.dumps({"body": PRD, "labels": [{"name": l} for l in labels]}))
    (tmp_path / "prs.json").write_text(json.dumps(prs))
    (tmp_path / "timeline.json").write_text(json.dumps([events]))
    (tmp_path / "deciders.json").write_text(json.dumps({"roles": roles or {"boss": "admin", "eve": "read"}, "codeowners": "* @boss\n", "files": [], "acceptor": ""}))
    gh = ('case "$*" in\n'
          f'  "issue view 9"*) cat {tmp_path / "issue.json"} ;;\n'
          f'  "pr list"*) cat {tmp_path / "prs.json"} ;;\n'
          f'  "api repos/o/r/issues/9/timeline"*) {timeline or "cat " + str(tmp_path / "timeline.json")} ;;\n'
          '  "api repos/o/r/issues/9 "*) echo Feature ;;\n'
          '  "api repos/o/r/contents/.github/"*) echo "lanes: {}" ;;\n'
          "esac\n")
    ran = steps.run(steps.step("autopilot-sweep.yml", "Start a missed one", job="sweep"), tmp_path, central=False, files=files,
                    stubs={"gh": gh, "sleep": ""},
                    env=dict({"REPO": "o/r", "OWNER": "o", "GH_TOKEN": "t", "FAKE_BOARD": board, "DECIDERS_FIXTURE": str(tmp_path / "deciders.json")}, **env))
    assert ran.code == 0, ran.stdout + ran.stderr
    return ran


def boards(ran):
    """What the sweep wrote of the hold on the issue's board, None when it
    took it off."""
    wrote = [a.removeprefix("closed_hold=") for c in ran.calls if c[:3] == ["receipts.py", "state", "set"] for a in c[3:] if a.startswith("closed_hold=")]
    return [json.loads(value) if value else None for value in wrote]


@pytest.mark.parametrize("decision", [labeled(AFTER), commented(AFTER)], ids=["C1 accepted", "C2 an answer"])
def test_a_later_decision_starts_it_again(tmp_path, decision):
    ran = sweep(tmp_path, [labeled(BEFORE), decision])
    assert len(continued(ran)) == 1, ran.stdout
    # One whose continue is already on it and stale is asked again too.
    ran = sweep(tmp_path / "stale", [decision], labels=("accepted", "autopilot:continue"), FAKE_STALE="1")
    assert len(continued(ran)) == 1, ran.stdout


def test_the_hold_comes_off_the_board_before_it_starts(tmp_path):
    ran = sweep(tmp_path, [labeled(AFTER)], board=json.dumps({"closed_hold": {"pr": 12, "at": CLOSED_AT}}))
    assert boards(ran) == [None], ran.calls
    # Whom it waits on is written again with it.
    assert ["waiting.py", "o/r", "9"] in ran.calls
    first = next(i for i, c in enumerate(ran.calls) if "closed_hold=" in c)
    assert first < ran.calls.index(["gh"] + continued(ran)[0])


@pytest.mark.parametrize("events", [[], [labeled(BEFORE), commented(BEFORE)], [labeled(AFTER, "eve"), commented(AFTER, "eve")],
                                    [labeled(AFTER, "dilux-bot[bot]", kind="Bot"), commented(AFTER, "dilux-bot[bot]", kind="Bot")],
                                    [labeled(AFTER, label="expedite")]],
                         ids=["nothing", "before the close", "who may not decide", "a bot", "another label"])
def test_the_hold_stands_and_is_written_on_the_board_once(tmp_path, events):
    ran = sweep(tmp_path, events)
    assert not continued(ran), ran.stdout
    assert boards(ran) == [{"pr": 12, "at": CLOSED_AT}]
    assert ["waiting.py", "o/r", "9"] in ran.calls
    # Said already: neither the board nor whom it waits on is written again.
    ran = sweep(tmp_path / "again", events, board=json.dumps({"closed_hold": {"at": CLOSED_AT, "pr": 12}}))
    assert not continued(ran) and not boards(ran) and ["waiting.py", "o/r", "9"] not in ran.calls


def test_what_cannot_be_read_starts_nothing_and_asks_nobody(tmp_path):
    for name, more in (("timeline", {"timeline": "exit 1"}), ("deciders", {"DECIDERS_FIXTURE": "/nonexistent"})):
        ran = sweep(tmp_path / name, [labeled(AFTER)], **more)
        assert not continued(ran) and not boards(ran), (name, ran.stdout)


def test_an_issue_with_no_closed_pull_request_reads_no_timeline(tmp_path):
    ran = sweep(tmp_path, [], prs=[])
    assert len(continued(ran)) == 1, ran.stdout
    assert not [c for c in ran.of("gh") if "timeline" in " ".join(c)]
