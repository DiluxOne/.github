"""#1369 C4, review of #1700: a hidden split whose parts are all in other
repositories leaves the public parent's board with no row of its own.

`public_view` then writes `parts_elsewhere: true` (that parts exist, never
where nor how many), and every reader of "has parts" answers yes through
one function (split.py's has_parts): `needs` never leads to a draft,
autopilot.py's next_step waits and does not start, the sweep does not start
it, and the parent closes only from its record, once every part is done.
Also the two minors of that review: a refused public text has its own
exception, and `existing()` keeps two sub-issues of the same title in
different repositories apart."""
import importlib.util
import json
import re
import subprocess
import sys

import pytest
from split_fx import family, family_prd, github, offer_and_use
from steps import ROOT, step


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


split = load("split_elsewhere", "split.py")
ap = load("autopilot_elsewhere", "autopilot.py")

# The parent is in o/web; its parts are in o/vault (private) and o/lib.
FAMILY = family("o/web", "o/vault", "o/lib", private=("o/vault",))
BODY = family_prd(2)


def hidden_elsewhere():
    proposal = offer_and_use(lib="o/vault", app="o/lib", others=("o/web",))
    io, calls, boards, made = github(home="o/web")
    records = []
    io["record_issue"] = lambda title, body: ("o/tickets", 90)
    io["record_board"] = lambda s: records.append(json.loads(json.dumps(s)))
    io["link_in"] = lambda repo, n, under=None: calls.append(("link", repo, n, under))
    rec = split.open_parts(io, "o/web", 7, {"title": "feat: one date format", "body": BODY}, proposal,
                           family=FAMILY, record_repo="o/tickets")
    return rec, boards, made, records


def test_the_public_board_says_parts_exist_and_names_no_private_repository():
    rec, boards, made, records = hidden_elsewhere()
    assert not any(m["repo"] == "o/web" for m in made.values())
    last = boards[-1]
    assert last == {"decided": "split", "private": True, "parts": [], "extra_parts": 0, "parts_elsewhere": True}
    for b in boards:
        assert "vault" not in json.dumps(b) and "vault" not in split.board_section(b)
    assert split.has_parts(last) and not split.may_write_whole(last)
    # A board with a row of its own carries no marker.
    assert "parts_elsewhere" not in split.public_view(rec, "o/lib", {"o/vault"})


def test_has_parts_is_rows_or_the_marker_and_nothing_else():
    assert split.has_parts({"parts": [{"key": "o/r#2"}]})
    assert split.has_parts({"parts": [], "parts_elsewhere": True})
    for no in (None, {}, {"decided": "whole"}, {"parts": []}, {"parts_elsewhere": "yes"}, {"private": True, "parts": []}):
        assert not split.has_parts(no), no


def test_needs_never_leads_to_a_draft():
    _, boards, _, _ = hidden_elsewhere()
    for fam in (None, FAMILY):
        decide, _ = split.needs(BODY, "Feature", board={"split": boards[-1]}, family=fam)
        assert decide == "parts"


def next_step(state):
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "autopilot.py"), "next-step"], input=json.dumps(state),
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_next_step_answers_a_wait_and_not_a_start():
    _, boards, _, _ = hidden_elsewhere()
    state = {"issue": {"state": "OPEN", "labels": ["accepted"], "type": "Feature"}, "repo": "o/web", "lane": "human-issue",
             "may_start": [True, "ok"], "seal": "match", "spec": True, "prs": [], "split": boards[-1]}
    got = next_step(state)
    assert (got["action"], got["for"]) == ("wait", "parts"), got
    assert "vault" not in json.dumps(got)


def test_an_unlinked_merge_does_not_close_it():
    pr = {"closingIssuesReferences": [], "body": "Closes #7", "baseRefName": "main", "labels": [{"name": "autopilot"}],
          "author": {"login": sorted(ap.BOT_LOGINS)[0]}, "headRefName": "feat/7-one-date-format", "isCrossRepository": False,
          "mergedAt": "2026-12-01T00:00:00Z", "number": 3}
    assert ap.closing_refs(pr)
    assert ap.close_unlinked_step(pr, "main", {"state": "OPEN"}, [], {}, True)[0] == "close"
    board = {"split": {"decided": "split", "private": True, "parts": [], "parts_elsewhere": True}}
    assert ap.close_unlinked_step(pr, "main", {"state": "OPEN"}, [], board, True)[0] == ""


def sweep_test():
    run = step("autopilot-sweep.yml", "Start a missed one")["run"]
    line = next(x for x in run.split("\n") if "split.py" in x and "jq -e" in x)
    return re.search(r"jq -e '([^']+)'", line).group(1)


def test_the_sweep_does_not_start_it():
    expr = sweep_test()
    _, boards, _, _ = hidden_elsewhere()

    def ordered(board):
        return subprocess.run(["jq", "-e", expr], input=json.dumps(board), capture_output=True, text=True).returncode == 0
    # Ordered as a split (and `continue`d before the start path), never started.
    assert ordered({"split": boards[-1]})
    assert ordered({"split": {"parts": [{"key": "o/web#2"}]}})
    for board in ({}, {"split": None}, {"split": {"decided": "whole"}}, {"split": {"parts": []}}):
        assert not ordered(board), board


def record_io(monkeypatch, state):
    """The record's sweep pass (split.py `_pass_io`, its origin the public
    parent): what it closes, through its gh calls."""
    closed = []

    def gh(*args, **_):
        if args[:2] == ("issue", "close"):
            closed.append(f"{args[args.index('--repo') + 1]}#{args[2]}")
        return ""
    monkeypatch.setattr(split, "gh", gh)
    monkeypatch.setattr(split, "_gh_io", lambda *a, **k: {"create": None, "link": None, "create_in": None, "link_in": None,
                                                          "existing": lambda: {}, "board": lambda s: None})
    monkeypatch.setattr(split, "reader", lambda r: None)
    io = split._pass_io("o/tickets", 90, "none", "", "tests/test_dates_flow.py", ("o/web", 7), "o/vault")
    io.update(read=lambda r, n: state[f"{r}#{n}"], cost=lambda r, n: 0, busy=lambda r, n: False, validate=lambda row, c: True)
    return io, closed


def test_the_parent_closes_from_its_record_only_once_every_part_is_done(monkeypatch):
    rec, _, _, records = hidden_elsewhere()
    stored = records[-1]
    assert stored["origin"] == "o/web#7" and {r["repo"] for r in stored["parts"]} == {"o/vault", "o/lib"}
    keys = [r["key"] for r in stored["parts"]]
    state = {keys[0]: "merged", keys[1]: "open"}
    io, closed = record_io(monkeypatch, state)
    got, _, _ = split.sweep_pass(stored, BODY, io, parent_ref="o/tickets#90")
    assert closed == []
    state[keys[1]] = "merged"
    split.sweep_pass(got, BODY, io, parent_ref="o/tickets#90")
    # The public origin first, the record last (review of #1700).
    assert closed == ["o/web#7", "o/tickets#90"]


def closing_io(monkeypatch, fail):
    """The record's `close` (split.py `_pass_io`) over a GitHub that keeps
    each issue's state and comments; FAIL, the issues whose first close
    fails."""
    state = {"o/web#7": "OPEN", "o/tickets#90": "OPEN"}
    comments = {k: 0 for k in state}
    failing = set(fail)

    def gh(*args, **_):
        ref = f"{args[args.index('--repo') + 1]}#{args[2]}" if "--repo" in args else ""
        if args[:2] == ("issue", "view"):
            return state[ref] + "\n"
        if args[:2] == ("issue", "close"):
            if ref in failing:
                failing.discard(ref)
                raise RuntimeError("gh: 502")
            if state[ref] == "CLOSED":
                raise RuntimeError(f"{ref} is already closed")
            state[ref] = "CLOSED"
            comments[ref] += "--comment" in args
        return ""
    monkeypatch.setattr(split, "gh", gh)
    monkeypatch.setattr(split, "_gh_io", lambda *a, **k: {"create": None, "link": None, "create_in": None, "link_in": None,
                                                          "existing": lambda: {}, "board": lambda s: None})
    monkeypatch.setattr(split, "reader", lambda r: None)
    io = split._pass_io("o/tickets", 90, "none", "", "", ("o/web", 7), "o/vault")
    return io["close"], state, comments


def test_a_record_whose_close_fails_is_closed_with_its_origin_on_the_next_pass(monkeypatch):
    # Review of #1700: the origin closes, the record's close fails; the
    # record stays open, so the next pass closes it, and the origin
    # already closed is neither closed nor commented again.
    close, state, comments = closing_io(monkeypatch, ["o/tickets#90"])
    with pytest.raises(RuntimeError):
        close()
    assert state == {"o/web#7": "CLOSED", "o/tickets#90": "OPEN"}
    close()
    assert state == {"o/web#7": "CLOSED", "o/tickets#90": "CLOSED"}
    assert comments == {"o/web#7": 1, "o/tickets#90": 1}


def test_a_record_stays_open_while_its_origins_close_fails(monkeypatch):
    close, state, comments = closing_io(monkeypatch, ["o/web#7"])
    with pytest.raises(RuntimeError):
        close()
    assert state == {"o/web#7": "OPEN", "o/tickets#90": "OPEN"}
    close()
    assert state == {"o/web#7": "CLOSED", "o/tickets#90": "CLOSED"} and comments == {"o/web#7": 1, "o/tickets#90": 1}


def test_a_record_is_found_only_when_the_bot_opened_it(monkeypatch):
    # Review of #1700: an issue with the record's title and marker that
    # someone else opened is no record; the bot's is, whichever form of
    # its login GitHub gives.
    title = split.record_title("o/web#7")
    mark = "<!-- dx-split-record origin=o/web#7 acceptor=ann -->"
    listed = []

    def gh(*args, **_):
        return json.dumps(listed) if args[:2] == ("issue", "list") else ""
    monkeypatch.setattr(split, "gh", gh)
    monkeypatch.delenv("DX_BOT_LOGIN", raising=False)
    find = split._gh_io("o/web", 7, "o/.families")["record_issue"]
    listed[:] = [{"number": 4, "title": title, "body": mark, "author": {"login": "mallory"}},
                 {"number": 3, "title": title, "body": mark, "author": None}]
    opened = []
    monkeypatch.setattr(split, "gh", lambda *a, **k: (opened.append(a), "https://github.com/o/.families/issues/9")[1]
                        if a[:2] == ("issue", "create") else gh(*a, **k))
    monkeypatch.setattr(split, "_load", lambda name, f: type("E", (), {"refuse": staticmethod(lambda *a: None)})
                        if f == "engine-post.py" else REAL_LOAD(name, f))
    assert find(title, mark) == ("o/.families", 9) and len(opened) == 1
    for form in ("app/dilux-bot", "dilux-bot[bot]", "dilux-bot"):
        opened.clear()
        listed[:] = [{"number": 4, "title": title, "body": mark, "author": {"login": "mallory"}},
                     {"number": 5, "title": title, "body": mark, "author": {"login": form}}]
        assert find(title, mark) == ("o/.families", 5) and opened == [], form


REAL_LOAD = split._load


def test_a_refused_public_text_has_its_own_exception():
    with pytest.raises(split.PublicTextRefused):
        split.public_text("in o/vault", FAMILY)
    assert issubclass(split.PublicTextRefused, ValueError)
    assert split.PublicTextRefused is not ValueError


def test_existing_keeps_two_sub_issues_of_one_title_in_different_repositories_apart(monkeypatch):
    subs = [{"title": "same", "number": 5, "repository_url": "https://api.github.com/repos/o/lib"},
            {"title": "same", "number": 6, "repository_url": "https://api.github.com/repos/o/web"}]
    monkeypatch.setattr(split, "gh", lambda *a, **k: json.dumps(subs))
    have = split._gh_io("o/web", 7)["existing"]()
    assert split.found_in(have, "same", "o/lib", "o/web") == "o/lib#5"
    assert split.found_in(have, "same", "o/web", "o/web") == 6
    assert split.found_in(have, "same", "o/vault", "o/web") is None
    assert split.found_in(have, "other", "o/web", "o/web") is None


def test_a_rerun_finds_the_part_in_its_own_repository_when_a_title_repeats():
    # The part in o/lib exists; a sub-issue of the same title in o/web does
    # not make it found there, nor hide the one in o/lib.
    proposal = offer_and_use(lib="o/lib", app="o/web")
    io, calls, _, made = github(home="o/web")
    title = split.part_title("feat: one date format", proposal["parts"][0])
    io["existing"] = lambda: split.add_found(split.add_found({}, title, 9), title, "o/lib#5")
    io["link_in"] = lambda repo, n, under=None: calls.append(("link", repo, n))
    rec = split.open_parts(io, "o/web", 7, {"title": "feat: one date format", "body": BODY}, proposal)
    assert next(r for r in rec["parts"] if r["part"] == "P1")["key"] == "o/lib#5"
    assert not any(m["repo"] == "o/lib" for m in made.values())
