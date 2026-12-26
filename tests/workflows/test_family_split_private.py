"""#1369 C4: given a PRD written on a public issue that affects a private
repository, when it is split, then no public text names that repository or
says what its part does.

scripts/split.py's `open_parts` with stand-ins for GitHub: the whole record
goes to a record issue in a private repository, the public parent's board
gets only its own rows and `private: true`, the public part's body says "a
private repository" for the rest, every public text passes `public_text`,
which fails closed; and scripts/autonomy.py's delegated lane accepts the
private part, a sub-issue of the record issue, from the public parent's
acceptance."""
import importlib.util
import json
import re

import pytest
from split_fx import requires, family, family_prd, github, offer_and_use
from steps import ROOT


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


split = load("split_fam_c4", "split.py")
autonomy = load("autonomy_fam_c4", "autonomy.py")

FAMILY = family("o/vault", "o/app", private=("o/vault",))
BODY = family_prd(2)
SECRETS = ("vault", "fmt_date changes its format", "fmt_date gives ISO dates", "one date format in the library")


def private_split():
    requires(split, "open_parts", "family", "record_repo")
    proposal = offer_and_use(lib="o/vault", app="o/app")
    io, calls, boards, made = github()
    records, links = [], []
    io["record_issue"] = lambda title, body: (records.append({"title": title, "body": body}) or ("o/tickets", 90))
    io["record_board"] = lambda s: records.append(json.loads(json.dumps(s)))
    io["link_in"] = lambda repo, n, under=None: links.append((repo, n, under))
    rec = split.open_parts(io, "o/app", 7, {"title": "feat: one date format", "body": BODY}, proposal,
                           family=FAMILY, record_repo="o/tickets")
    return rec, calls, boards, made, records, links


def test_no_public_text_names_the_private_repository_or_says_what_its_part_does():
    rec, _, boards, made, records, links = private_split()
    public = [m for m in made.values() if m["repo"] == "o/app"]
    assert len(public) == 1
    texts = [public[0]["title"], public[0]["body"]] + [json.dumps(b) for b in boards] + [split.board_section(b) for b in boards]
    for text in texts:
        for secret in SECRETS:
            assert secret not in text, (secret, text[:300])
    assert "a private repository" in public[0]["body"]
    # The parent's board says only that the rest is private, and its own row.
    last = boards[-1]
    assert last["private"] is True and [r["repo"] for r in last["parts"]] == ["o/app"]
    assert "a private repository" in split.board_section(last)
    # The whole record lives on the record issue, in a private repository.
    full = records[-1]
    assert {r["repo"] for r in full["parts"]} == {"o/vault", "o/app"} and full["candidates"]
    # It names its private parts' repositories, where one more part opens.
    assert full.get("private_repos") == ["o/vault"]
    # The private part is a sub-issue of the record issue, never of the public parent.
    vault = next(r for r in rec["parts"] if r["repo"] == "o/vault")
    assert ("o/vault", vault["number"], ("o/tickets", 90)) in links
    assert "o/app#7" in records[0]["body"]


def test_a_public_parent_never_names_a_private_repository_it_does_not_affect():
    # Review of #1700: no part is private, yet the family has a private
    # repository the PRD does not affect; neither its name nor its reason
    # reaches the public board or a public part, and a half-opened split
    # still reopens from what the public board stored.
    requires(split, "open_parts", "family", "record_repo")
    requires(split, "to_open", "family")
    fam = family("o/lib", "o/app", "o/vault", private=("o/vault",))
    proposal = offer_and_use(lib="o/lib", app="o/app", others=("o/vault",))
    io, _, boards, made = github()
    split.open_parts(io, "o/app", 7, {"title": "feat: one date format", "body": BODY}, proposal, family=fam, record_repo="o/tickets")
    texts = [json.dumps(b) for b in boards] + [split.board_section(b) for b in boards]
    texts += [m["title"] for m in made.values()] + [m["body"] for m in made.values()]
    for text in texts:
        assert "vault" not in text, text[:300]
    assert [c["repo"] for c in boards[-1]["candidates"]] == ["o/lib", "o/app"]
    again = split.to_open(boards[0], None, fam)
    assert not split.check(again, ["C1", "C2"], split.limits(), fam, "o/app")


def test_a_public_text_of_a_split_with_no_private_part_is_still_checked():
    requires(split, "open_parts", "family", "record_repo")
    fam = family("o/lib", "o/app", "o/vault", private=("o/vault",))
    proposal = offer_and_use(lib="o/lib", app="o/app", others=("o/vault",))
    proposal["parts"][0]["slice"] = "fmt_date gives ISO dates, as o/vault does"
    io, _, boards, made = github()
    with pytest.raises(ValueError):
        split.open_parts(io, "o/app", 7, {"title": "feat: one date format", "body": BODY}, proposal, family=fam, record_repo="o/tickets")
    assert made == {} and boards == []


def test_a_private_parents_part_in_a_public_repository_opens_nothing():
    # Review of #1700: the part's body would name the private parent and
    # carry its PRD to a public repository; it fails closed.
    requires(split, "open_parts", "family", "record_repo")
    fam = family("o/lib", "o/vault", private=("o/vault",))
    proposal = offer_and_use(lib="o/lib", app="o/vault")
    io, _, boards, made = github(home="o/vault")
    with pytest.raises(ValueError):
        split.open_parts(io, "o/vault", 7, {"title": "feat: one date format", "body": BODY}, proposal, family=fam, record_repo="o/tickets")
    assert made == {} and boards == []


def test_public_text_fails_closed():
    requires(split, "public_text")
    with pytest.raises(ValueError):
        split.public_text("Part P1 in o/vault", FAMILY)
    with pytest.raises(ValueError):
        split.public_text("see O/Vault#3", FAMILY)
    assert split.public_text("Part P1 in a private repository", FAMILY) == "Part P1 in a private repository"


def test_a_public_text_naming_it_opens_nothing():
    requires(split, "open_parts", "family", "record_repo")
    proposal = offer_and_use(lib="o/vault", app="o/app")
    proposal["contracts"][0]["shape"] = "fmt_date(d) -> str, as o/vault keeps it"
    io, calls, boards, made = github()
    io["record_issue"] = lambda title, body: ("o/tickets", 90)
    io["record_board"] = lambda s: None
    with pytest.raises(ValueError):
        split.open_parts(io, "o/app", 7, {"title": "feat: one date format", "body": BODY}, proposal, family=FAMILY, record_repo="o/tickets")
    assert made == {}


def test_the_lane_accepts_the_private_part_from_the_public_parents_acceptance():
    requires(autonomy, "delegated_accepts", "may_accept", "read_origin")
    requires(split, "record_body")
    origin = {"number": 7, "state": "OPEN", "stateReason": None, "repository": {"nameWithOwner": "o/app"},
              "labels": {"nodes": [{"name": "accepted"}]},
              "timelineItems": {"nodes": [{"__typename": "LabeledEvent", "label": {"name": "accepted"}, "actor": {"__typename": "User", "login": "boss"}}]}}
    record = {"number": 90, "state": "OPEN", "stateReason": None, "repository": {"nameWithOwner": "o/tickets"},
              "title": split.record_title("o/app#7"), "author": {"login": "dilux-bot[bot]"}, "body": split.record_body("o/app#7", "boss"), "lastEditedAt": None,
              "userContentEdits": {"nodes": []}, "labels": {"nodes": []}, "timelineItems": {"nodes": []}}
    part = {"number": 21, "authorAssociation": "NONE", "author": {"login": "dilux-bot"}, "lastEditedAt": None,
            "labels": {"nodes": []}, "userContentEdits": {"nodes": []},
            "timelineItems": {"nodes": [{"__typename": "ParentIssueAddedEvent", "createdAt": "2026-12-01T10:00:00Z"}]}, "parent": record}
    lane = {"origin": {"parent": True, "app": "dilux-bot"}}
    ok, why = autonomy.delegated_accepts("delegated", lane, part, "o/vault", lambda r, w, n: True, lambda ref: origin if ref == "o/app#7" else None)
    assert ok and "boss" in why
    # Not opened by the lane's App: no record parent.
    forged = dict(part, parent=dict(record, author={"login": "mallory"}))
    assert not autonomy.delegated_accepts("delegated", lane, forged, "o/vault", lambda r, w, n: True, lambda ref: origin)[0]
    # An origin that cannot be read is no yes.
    assert not autonomy.delegated_accepts("delegated", lane, part, "o/vault", lambda r, w, n: True, lambda ref: None)[0]


def test_a_record_edited_by_a_person_is_refused(monkeypatch):
    # Review of #1700: the record's body names the origin whose acceptance
    # its parts inherit, so only the organisation's bot may have edited it.
    requires(autonomy, "delegated_accepts", "may_accept", "read_origin")
    requires(split, "record_body")
    monkeypatch.setenv("DX_BOT_LOGIN", "dilux-bot[bot]")
    accepted = lambda n: {"number": n, "state": "OPEN", "stateReason": None, "repository": {"nameWithOwner": "o/app"},
                          "labels": {"nodes": [{"name": "accepted"}]},
                          "timelineItems": {"nodes": [{"__typename": "LabeledEvent", "label": {"name": "accepted"}, "actor": {"__typename": "User", "login": "boss"}}]}}
    read = lambda ref: accepted(int(ref.split("#")[1]))
    lane = {"origin": {"parent": True, "app": "dilux-bot"}}

    def part(origin="o/app#7", edits=None, edited="2026-12-02T10:00:00Z", history=True):
        record = {"number": 90, "state": "OPEN", "stateReason": None, "repository": {"nameWithOwner": "o/tickets"},
                  "title": split.record_title(origin), "author": {"login": "dilux-bot[bot]"}, "body": split.record_body(origin, "boss"),
                  "labels": {"nodes": []}, "timelineItems": {"nodes": []}}
        if history:
            record["lastEditedAt"] = edited if edits else None
            record["userContentEdits"] = {"nodes": [{"createdAt": edited, "editor": {"login": w} if w else None} for w in edits or []]}
        return {"number": 21, "authorAssociation": "NONE", "author": {"login": "dilux-bot"}, "lastEditedAt": None,
                "labels": {"nodes": []}, "userContentEdits": {"nodes": []},
                "timelineItems": {"nodes": [{"__typename": "ParentIssueAddedEvent", "createdAt": "2026-12-01T10:00:00Z"}]}, "parent": record}

    accepts = lambda p: autonomy.delegated_accepts("delegated", lane, p, "o/vault", lambda r, w, n: True, read)
    # Never edited, or edited by the bot alone: accepted.
    assert accepts(part())[0]
    assert accepts(part(edits=["dilux-bot[bot]"]))[0]
    # A person edited it, whether origin= changed or not: refused.
    for origin in ("o/app#7", "o/app#8"):
        ok, why = accepts(part(origin=origin, edits=["dilux-bot[bot]", "mallory"]))
        assert not ok and "edited" in why
    # An edit with no editor (a deleted account) is no yes.
    assert not accepts(part(edits=[None]))[0]
    # An edit history that could not be read fails closed.
    ok, why = accepts(part(history=False))
    assert not ok and "could not be read" in why


def test_a_marker_after_other_text_or_under_another_title_is_no_record(monkeypatch):
    # Review of #1700 at 7dbb913: a part the lane's App opened copies a
    # person's Problem section, which may hold the record's marker further
    # down; it is no record, so a sub-issue of it inherits nothing through
    # it. The marker first but another title is no record either. A real
    # record still is.
    requires(autonomy, "record_origin", "parent", "lane", "read_origin")
    requires(autonomy, "record_title", "ref")
    requires(split, "record_title", "ref")
    monkeypatch.setenv("DX_BOT_LOGIN", "dilux-bot[bot]")
    origin = {"number": 9, "state": "OPEN", "stateReason": None, "repository": {"nameWithOwner": "o/x"},
              "labels": {"nodes": [{"name": "accepted"}]},
              "timelineItems": {"nodes": [{"__typename": "LabeledEvent", "label": {"name": "accepted"}, "actor": {"__typename": "User", "login": "boss"}}]}}
    read = lambda ref: origin if ref == "o/x#9" else None
    lane = {"origin": {"parent": True, "app": "dilux-bot"}}
    mark = "<!-- dx-split-record origin=o/x#9 acceptor= -->"
    real = split.record_body("o/x#9", "boss")

    def parent(body, title=split.record_title("o/x#9")):
        return {"number": 30, "title": title, "state": "OPEN", "stateReason": None, "repository": {"nameWithOwner": "o/web"},
                "author": {"login": "dilux-bot[bot]"}, "body": body, "lastEditedAt": None,
                "userContentEdits": {"nodes": []}, "labels": {"nodes": []}, "timelineItems": {"nodes": []}}

    def sub(p):
        return {"number": 31, "authorAssociation": "MEMBER", "author": {"login": "member"}, "lastEditedAt": None,
                "labels": {"nodes": []}, "userContentEdits": {"nodes": []},
                "timelineItems": {"nodes": [{"__typename": "ParentIssueAddedEvent", "createdAt": "2026-12-01T10:00:00Z"}]}, "parent": p}

    forged = [parent("### Problem\n\nDates differ.\n" + mark), parent("\n" + mark), parent(" " + real),
              parent(real, title="feat: one date format"), parent(real, title=None)]
    for p in forged:
        assert autonomy.record_origin(p, lane, read) == (p, None), p
        assert not autonomy.delegated_accepts("delegated", lane, sub(p), "o/vault", lambda r, w, n: True, read)[0], p
    assert autonomy.record_origin(parent(real), lane, read) == (origin, None)
    assert autonomy.delegated_accepts("delegated", lane, sub(parent(real)), "o/vault", lambda r, w, n: True, read)[0]
    assert split.record_title("o/x#9") == autonomy.record_title("o/x#9")


def test_find_record_takes_the_marker_only_at_the_start_of_the_body(monkeypatch):
    # Review of #1700 at 7dbb913: find_record reads the same anchored
    # marker; an issue the bot opened with the record's title and the
    # marker after other text is no record, and a rerun opens its own.
    requires(split, "record_title", "ref")
    title = split.record_title("o/web#7")
    real = split.record_body("o/web#7", "ann")
    listed = [{"number": 4, "title": title, "body": "### Problem\n\n" + real, "author": {"login": "dilux-bot[bot]"}}]
    opened = []

    def gh(*args, **_):
        if args[:2] == ("issue", "list"):
            return json.dumps(listed)
        if args[:2] == ("issue", "create"):
            opened.append(args)
            return "https://github.com/o/.families/issues/9"
        return ""
    real_load = split._load
    monkeypatch.setattr(split, "gh", gh)
    monkeypatch.delenv("DX_BOT_LOGIN", raising=False)
    monkeypatch.setattr(split, "_load", lambda name, f: type("E", (), {"refuse": staticmethod(lambda *a: None)})
                        if f == "engine-post.py" else real_load(name, f))
    find = split._gh_io("o/web", 7, "o/.families")["record_issue"]
    assert find(title, real) == ("o/.families", 9) and len(opened) == 1
    opened.clear()
    listed.append({"number": 5, "title": title, "body": real, "author": {"login": "dilux-bot[bot]"}})
    assert find(title, real) == ("o/.families", 5) and opened == []


def selection(query):
    """The fields a GraphQL query asks for, as a tree of names (arguments
    dropped, inline fragments merged into their field)."""
    tokens = re.findall(r"\.\.\.|[A-Za-z_]\w*|[{}]", re.sub(r"\([^()]*\)", "", query))
    stack, last = [{}], None
    while tokens:
        tok = tokens.pop(0)
        if tok == "...":
            tokens.pop(0), tokens.pop(0)
            last = None
            stack.append(stack[-1])
            tokens.pop(0)
        elif tok == "{":
            stack[-1][last] = stack[-1].get(last) or {}
            stack.append(stack[-1][last])
        elif tok == "}":
            stack.pop()
        else:
            stack[-1].setdefault(tok, None)
            last = tok
    return stack[0]


def test_the_reader_asks_for_the_parents_edit_history(monkeypatch):
    # Review of #1700: read_issue run against a fake GitHub that answers,
    # for the parent, only the fields the query names; what it read then
    # goes to the delegated lane.
    requires(autonomy, "read_issue", "repository", "number")
    requires(autonomy, "delegated_accepts", "may_accept", "read_origin")
    requires(split, "record_body")
    monkeypatch.setenv("DX_BOT_LOGIN", "dilux-bot[bot]")
    origin = {"number": 7, "state": "OPEN", "stateReason": None, "repository": {"nameWithOwner": "o/app"},
              "labels": {"nodes": [{"name": "accepted"}]},
              "timelineItems": {"nodes": [{"__typename": "LabeledEvent", "label": {"name": "accepted"}, "actor": {"__typename": "User", "login": "boss"}}]}}
    lane = {"origin": {"parent": True, "app": "dilux-bot"}}
    asked = []

    def github(record):
        def gh_bytes(*args):
            query = next(a[len("query="):] for a in args if a.startswith("query="))
            asked.append(query)
            fields = selection(query)["query"]["repository"]["issue"]["parent"]
            part = {"number": 21, "authorAssociation": "NONE", "author": {"login": "dilux-bot"}, "lastEditedAt": None,
                    "labels": {"nodes": []}, "userContentEdits": {"nodes": []},
                    "timelineItems": {"nodes": [{"__typename": "ParentIssueAddedEvent", "createdAt": "2026-12-01T10:00:00Z"}]},
                    "parent": {k: v for k, v in record.items() if k in fields}}
            return json.dumps({"data": {"repository": {"issue": part}}})
        return gh_bytes

    def record(edits):
        return {"number": 90, "state": "OPEN", "stateReason": None, "repository": {"nameWithOwner": "o/tickets"},
                "title": split.record_title("o/app#7"), "author": {"login": "dilux-bot[bot]"}, "body": split.record_body("o/app#7", "boss"),
                "lastEditedAt": "2026-12-02T10:00:00Z" if edits else None,
                "userContentEdits": {"nodes": [{"createdAt": "2026-12-02T10:00:00Z", "editor": {"login": w}} for w in edits]},
                "labels": {"nodes": []}, "timelineItems": {"nodes": []}}

    def accepts(edits):
        monkeypatch.setattr(autonomy, "gh_bytes", github(record(edits)))
        issue = autonomy.read_issue("o/vault", 21)
        return autonomy.delegated_accepts("delegated", lane, issue, "o/vault", lambda r, w, n: True,
                                          lambda ref: origin if ref == "o/app#7" else None)

    ok, why = accepts(["mallory"])
    assert not ok and "edited" in why
    assert accepts([])[0]
    assert asked and all("parent" in selection(q)["query"]["repository"]["issue"] for q in asked)


def test_the_record_marker_is_defined_once():
    assert split.RECORD is autonomy.RECORD or split.RECORD.pattern == autonomy.RECORD.pattern
    assert "RECORD = re.compile" not in (ROOT / "scripts" / "split.py").read_text()


def test_a_private_split_left_half_open_reopens_from_its_record_and_opens_nothing_twice():
    # Review of #1700: the public board says only `opening` and `private`;
    # a run that fails half way is reopened from the proposal its record
    # stores, the record and the parts already open found again.
    requires(split, "open_parts", "family", "record_repo")
    requires(split, "held", "earlier", "ref", "found")
    proposal = offer_and_use(lib="o/vault", app="o/app")
    parent = {"title": "feat: one date format", "body": BODY}
    io, calls, boards, made = github()
    records, rec_boards, under = [], [], {}

    def record_issue(title, body):
        if not records:
            records.append({"title": title, "body": body})
        return ("o/tickets", 90)

    def link_in(repo, n, to=None):
        under[f"{repo}#{n}"] = to

    def block_in(repo, n, by):
        raise RuntimeError("HTTP 502")

    io.update(record_issue=record_issue, record_board=lambda s: rec_boards.append(json.loads(json.dumps(s))),
              link_in=link_in, block_in=block_in,
              existing=lambda: {m["title"]: (int(k.split("#")[1]) if m["repo"] == "o/app" else k)
                                for k, m in made.items() if under.get(k) is None},
              record_existing=lambda: {m["title"]: k for k, m in made.items() if under.get(k)})
    with pytest.raises(RuntimeError):
        split.open_parts(io, "o/app", 7, parent, proposal, family=FAMILY, record_repo="o/tickets")
    opened = dict(made)
    assert boards[-1] == {"decided": "opening", "private": True} and len(opened) == 2
    # The rerun: no proposal given, the record's board read.
    what, earlier = split.held(boards[-1], "o/app#7", rec_boards[-1])
    assert what == "open"
    io["block_in"] = lambda repo, n, by: calls.append(("block", f"{repo}#{n}", by))
    rec = split.open_parts(io, "o/app", 7, parent, None, earlier, FAMILY, "o/tickets")
    assert made == opened and len(records) == 1
    assert {r["key"] for r in rec["parts"]} == set(opened)
    assert boards[-1]["private"] is True and boards[-1]["decided"] == "split"
    assert rec_boards[-1]["decided"] == "split" and rec_boards[-1]["origin"] == "o/app#7"


def test_a_private_split_is_held_only_by_its_own_record():
    requires(split, "held", "earlier", "ref", "found")
    pending = {"decided": "opening", "private": True}
    stored = {"decided": "opening", "proposal": offer_and_use(lib="o/vault", app="o/app"), "origin": "o/app#7"}
    assert split.held(pending, "o/app#7", stored)[0] == "open"
    assert split.held(pending, "o/app#7", None)[0] == "none"
    assert split.held(pending, "o/app#8", stored)[0] == "none"
    # Every part opened, only the public board's last write lost.
    done = {"decided": "split", "parts": [{"key": "o/app#21"}], "origin": "o/app#7"}
    assert split.held(pending, "o/app#7", done) == ("done", done)
    assert split.held({"decided": "opening"}, "o/app#7", stored)[0] == "none"


def pass_io(monkeypatch, repo, number, origin=None, part_home=""):
    """split.py's real `_pass_io`, its GitHub calls stood in: what it
    creates, where, and the row it then records."""
    made = []
    gio = {"create": lambda t, b: (made.append((repo, t, b)), 31)[1],
           "link": lambda n: None,
           "create_in": lambda prepo, t, b: (made.append((prepo, t, b)), 31)[1],
           "link_in": lambda prepo, n, under=None: None,
           "existing": lambda: {}, "board": lambda s: None}
    monkeypatch.setattr(split, "_gh_io", lambda *a, **k: gio)
    monkeypatch.setattr(split, "reader", lambda r: None)
    io = split._pass_io(repo, number, "none", "", "", origin, part_home)
    io.update(read=lambda r, n: "merged", cost=lambda r, n: 0, busy=lambda r, n: False,
              validate=lambda row, c: c != "C1")
    return io, made


def merged(*rows):
    parts = []
    for i, (k, c) in enumerate(rows, 1):
        repo, number = k.split("#")
        parts.append({"part": f"P{i}", "key": k, "repo": repo, "number": int(number), "criteria": c,
                      "depends_on": [], "state": "merged", "cost": 0})
    return {"decided": "split", "extra_parts": 0, "carrier": rows[-1][0], "parts": parts}


def test_an_extra_part_of_a_split_across_repositories_is_recorded_where_it_opens(monkeypatch):
    # Review of #1700: a family split whose first part is in another
    # repository opens one more part in the parent's, and records it there.
    io, made = pass_io(monkeypatch, "o/app", 7)
    got, _, _ = split.sweep_pass(merged(("o/lib#21", ["C1"]), ("o/app#22", ["C2"])), BODY, io, parent_ref="o/app#7")
    assert [m[0] for m in made] == ["o/app"]
    assert got["parts"][-1]["repo"] == "o/app" and got["parts"][-1]["key"] == "o/app#31" and got["carrier"] == "o/app#31"


def test_a_records_extra_part_opens_in_a_private_part_never_in_a_public_one(monkeypatch):
    # Review of #1700: the record holds every part, a public one first
    # among them; one more part names the record, so it opens in a
    # private part's repository (or the record's own), never a public one.
    requires(split, "extra_home", "split", "repo")
    rec = dict(merged(("o/app#21", ["C1"]), ("o/vault#22", ["C2"])), origin="o/app#7", private_repos=["o/vault"])
    home = split.extra_home(rec, "o/tickets")
    assert home == "o/vault"
    assert split.extra_home(dict(rec, private_repos=[]), "o/tickets") == "o/tickets"
    io, made = pass_io(monkeypatch, "o/tickets", 90, origin=("o/app", 7), part_home=home)
    got, _, _ = split.sweep_pass(rec, BODY, io, parent_ref="o/tickets#90")
    assert [m[0] for m in made] == ["o/vault"] and "o/tickets#90" in made[0][2]
    assert got["parts"][-1]["repo"] == "o/vault" and got["parts"][-1]["key"] == "o/vault#31"


def test_a_records_extra_part_in_another_repository_is_finished_on_the_next_pass(monkeypatch):
    # Review of #1700: the record's extra part opens in a private part's
    # repository (extra_home), not the record's own; a pass that fails
    # before `pending_extra` is cleared leaves it a sub-issue the record's
    # `existing` lists as `owner/repo#n`. The next pass finishes it, from
    # that ref, and opens nothing twice.
    rec = dict(merged(("o/app#21", ["C1"]), ("o/vault#22", ["C2"])), origin="o/app#7", private_repos=["o/vault"])
    io, made = pass_io(monkeypatch, "o/tickets", 90, origin=("o/app", 7), part_home="o/vault")
    saved, calls = [], []

    def board(s):
        calls.append(1)
        if len(calls) > 1:
            raise RuntimeError("the board could not be written")
        saved.append(json.loads(json.dumps(s)))
    io["board"] = board
    with pytest.raises(RuntimeError):
        split.sweep_pass(rec, BODY, io, parent_ref="o/tickets#90")
    left = saved[-1]
    assert left["pending_extra"] and [m[0] for m in made] == ["o/vault"]
    io["board"] = lambda s: None
    io["existing"] = lambda: {left["pending_extra"]["title"]: "o/vault#31"}
    got, _, said = split.sweep_pass(left, BODY, io, parent_ref="o/tickets#90")
    assert [m[0] for m in made] == ["o/vault"], "opened twice"
    assert "pending_extra" not in got
    assert got["parts"][-1]["repo"] == "o/vault" and got["parts"][-1]["key"] == "o/vault#31" and got["carrier"] == "o/vault#31"


def test_an_extra_parts_title_found_in_another_repository_is_not_taken_for_it(monkeypatch):
    # Review of #1700: a sub-issue with the same title in another
    # repository than the one the part opens in is not that part.
    rec = dict(merged(("o/app#21", ["C1"]), ("o/vault#22", ["C2"])), origin="o/app#7", private_repos=["o/vault"])
    rec["extra_parts"] = 1
    rec["pending_extra"] = {"title": "What is missing on main (extra part 1)", "criteria": ["C1"], "carrier": True, "body": "b"}
    io, made = pass_io(monkeypatch, "o/tickets", 90, origin=("o/app", 7), part_home="o/vault")
    io["existing"] = lambda: {"What is missing on main (extra part 1)": "o/lib#5"}
    got, _, _ = split.sweep_pass(rec, BODY, io, parent_ref="o/tickets#90")
    assert [m[0] for m in made] == ["o/vault"]
    assert got["parts"][-1]["key"] == "o/vault#31"


def test_public_text_refuses_a_short_name_only_as_code_or_as_a_path():
    # Review of #1700: a private repository named like a common word
    # (`core`) does not refuse every text with the word; its `owner/name`,
    # a URL or a reference to it, and its name as code or as a path, are.
    fam = family("o/core", "o/app", private=("o/core",))
    for text in ("The core of the change is one date format.", "core: one format", "Docs and core."):
        assert split.public_text(text, fam) == text
    for text in ("in o/core", "https://github.com/o/core/issues/3", "see O/Core#3", "the `core` module",
                 "the `core.fmt_date` call", "edit core/dates.py", "under lib/core"):
        with pytest.raises(ValueError) as got:
            split.public_text(text, fam, "P2's text")
        assert "P2's text" in str(got.value) and "core" not in str(got.value).replace("P2's text", ""), text


def test_a_refused_text_says_which_and_why_with_no_private_name():
    # Review of #1700: what is refused is said (the parent's board then
    # says it), never the private repository's name.
    requires(split, "open_parts", "family", "record_repo")
    fam = family("o/lib", "o/app", "o/vault", private=("o/vault",))
    proposal = offer_and_use(lib="o/lib", app="o/app", others=("o/vault",))
    proposal["parts"][0]["slice"] = "fmt_date gives ISO dates, as `vault` does"
    io, _, boards, made = github()
    with pytest.raises(ValueError) as got:
        split.open_parts(io, "o/app", 7, {"title": "feat: one date format", "body": BODY}, proposal, family=fam, record_repo="o/tickets")
    why = str(got.value)
    assert "vault" not in why and "as code" in why
    assert why.startswith(("P1's", "P2's", "the parent's board")), why
