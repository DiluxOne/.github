"""#2059 C3: the facts the table of the next step lacked for 53 of its bugs,
each in each of its values, read from the fake GitHub: one item alone and in
its whole repository say the same. What GitHub refuses, or gives as something
that cannot be parsed, makes a fact `unknown` with why, never `no`."""
import functools
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/facts.py"
sys.path.insert(0, str(Path(__file__).resolve().parent))
NOW, WHEN, LATER, REPO = "2026-01-02T00:00:00Z", "2026-01-01T00:00:00Z", "2026-01-01T12:00:00Z", "acme/shop"
BODY = "### Problem\n\nIt stops.\n\n### Spec: files\n\na.py\n"
ISSUE_FACTS = ["complete", "split", "core", "dependabot", "named_by", "closed_by_person"]
PULL_FACTS = ["sync", "names_issue", "issue_accepted", "criteria", "runs", "rounds", "drop_rounds", "failure", "main_red", "verdict", "judged"]
NEW = ["stop_over", *ISSUE_FACTS, *PULL_FACTS]
ENGINE = "e" * 40


@functools.lru_cache(maxsize=1)
def facts():
    assert SCRIPT.exists(), "scripts/facts.py is not there: no reader gives an item's facts"
    spec = importlib.util.spec_from_file_location("facts", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    # Its checkout's commit, which a copy of the tree with no git has not.
    mod.engine_commit = lambda: ENGINE
    missing = [name for name in NEW if name not in mod.FACTS]
    assert not missing, f"facts.py gives no {missing}"
    # The settings files, which no read changes, parsed once for all of them.
    mod.deciders.load_yaml = functools.lru_cache(mod.deciders.load_yaml)
    mod.receipts.schema_mod.read_yaml = functools.lru_cache(mod.receipts.schema_mod.read_yaml)
    return mod


def fake():
    facts()
    import fake_github
    return fake_github


# --- the pieces of a world ---------------------------------------------------------

def head(n=2):
    return fake().sha(n)


def board(kind="PullRequest", **state):
    return fake().board_comment(state, kind)


def by_engine(name):
    return {"on": True, "label": name, "by": fake().BOT + "[bot]", "at": WHEN}


def says(body, by="boss", when=LATER):
    return fake().comment(body, by=by, when=when)


def stopped(*comments, by=None, **state):
    """An item with `needs-human`, the engine's own unless BY says whose."""
    return {"labels": ["autopilot", "needs-human"], "events": [{**by_engine("needs-human"), **({"by": by} if by else {})}],
            "comments": [board(**state), fake().review_comment(head()), *comments]}


def stop(why):
    return fake().comment(f"{facts().engine().STOP}\n**The autopilot stopped here.** {why}")


def check(name, how="SUCCESS", when=(WHEN, WHEN), **suite):
    return {"name": name, "status": "COMPLETED" if how else "IN_PROGRESS", "conclusion": how, "startedAt": when[0], "completedAt": when[1] if how else None, "suite": suite}


def verdict(how, when=(WHEN, WHEN), app="dilux-gate"):
    return check("Merge verdict", how, when, app=app)


def main_of(total, **at):
    """The TOTAL checks of the default branch's head, all green but those of
    AT: {name: (its place, how it ended, and its suite's)}."""
    checks = [check(f"check {n}") for n in range(1, total + 1)]
    for name, (place, how, *suite) in at.items():
        checks[place - 1] = check(name, how, **(suite[0] if suite else {}))
    return checks


def checklist(done, total):
    eng = facts().engine()
    boxes = "".join(f"- [{'x' if n < done else ' '}] **C{n + 1}** it holds\n" for n in range(total))
    return f"Closes #1\n\n{eng.CHECKLIST_START}\n{boxes}{eng.CHECKLIST_END}\n"


def lanes(n, pull, branch="dependabot/npm_and_yarn/dev-0123456789", **more):
    """The lane's issue N for Dependabot's PULL, as the sweep writes it."""
    body = facts().engine().dependabot_red_issue(REPO, {"number": pull, "title": "Bump it", "headRefName": branch, "headRefOid": head(pull)}, [])["body"]
    return fake().issue(n, **{"labels": ["lane:dependabot-red"], "body": body, **more})


def dependabots(n, **more):
    return fake().pull(n, **{"author": "dependabot[bot]", "labels": [], "branch": "dependabot/npm_and_yarn/dev-0123456789", **more})


def world(issue=None, pull=None, others=(), seals=None, **repo):
    """An accepted issue, 1, and the autopilot's pull request for it, 2, each
    with what the case changes (None: not there), and OTHERS."""
    gh = fake()
    items = list(others)
    if issue is not None:
        items.append(gh.issue(1, **{"body": BODY, "labels": ["accepted"], "comments": [], **issue}))
    if pull is not None:
        items.append(gh.pull(2, **{"labels": ["autopilot"], "closes": [1], "comments": [board(), gh.review_comment(head())], **pull}))
    return gh.FakeGitHub({REPO: gh.repository(items, seals=gh.seals(1, BODY) if seals is None else seals, **repo)})


def unlinked(n, **more):
    """A pull request of the autopilot's for issue 1 that GitHub did not link."""
    return fake().pull(n, **{"labels": ["autopilot"], "body": "Closes #1\n", "branch": "feat/1-it", **more})


# --- the cases -------------------------------------------------------------------------
# Of each fact, each value: (the item, the state, what its value holds, the
# world). A function, as a world needs the scripts.

CASES = {
    # A stop of the engine's, on either kind.
    "stop_over: no label": (2, "no", None, lambda: world({}, {})),
    "stop_over: a person's label": (2, "no", "a person added it", lambda: world({}, stopped(says("go on"), by="ana"))),
    "stop_over: one that stands": (2, "no", "it stands", lambda: world({}, stopped(stop("it is a product choice"), stop_kind="agent", stop_ref="0ld", stop_head=head()))),
    "stop_over: under the engine in force": (2, "no", "it stands", lambda: world({}, stopped(stop("G7 refuses it"), stop_kind="g7", stop_ref=ENGINE, stop_head=head()))),
    "stop_over: by a rule of an older engine": (2, "yes", "older", lambda: world({}, stopped(stop_kind="g7", stop_ref="0ld", stop_head=head()))),
    "stop_over: by an older engine's set-up": (2, "yes", "older", lambda: world({}, stopped(setup_stop="slow", setup_stop_head=head(), setup_stop_ref="0ld"))),
    "stop_over: by a set-up": (2, "yes", "setup", lambda: world({}, stopped(setup_stop="slow", setup_stop_head=head(), setup_stop_ref=ENGINE))),
    "stop_over: by a set-up of another head": (2, "no", "it stands", lambda: world({}, stopped(setup_stop="slow", setup_stop_head=head(9), setup_stop_ref="0ld"))),
    "stop_over: by GitHub's limit": (2, "yes", "limit", lambda: world({}, stopped(stop("gh: API rate limit exceeded (HTTP 403)")))),
    "stop_over: answered": (2, "yes", "answered", lambda: world({}, stopped(stop("which one?"), says("the first")))),
    "stop_over: answered by who does not decide": (2, "no", "it stands", lambda: world({}, stopped(stop("which one?"), says("the first", by="ana")))),
    "stop_over: answered by the engine itself": (2, "no", "it stands", lambda: world({}, stopped(stop("which one?"), says("the first", by="dilux-bot[bot]")))),
    "stop_over: answered before it": (2, "no", "it stands", lambda: world({}, stopped(stop("which one?"), says("the first", when="2025-12-31T00:00:00Z")))),
    "stop_over: a command that is no answer": (2, "no", "it stands", lambda: world({}, stopped(stop("which one?"), says("/coauthor @ana")))),
    "stop_over: one more round given": (2, "yes", "answered", lambda: world({}, stopped(stop("the rounds are spent"), says("/autopilot more")))),
    "stop_over: an issue's, answered": (1, "yes", "answered", lambda: world({"labels": ["accepted", "needs-human"], "events": [by_engine("needs-human")], "comments": [stop("which one?"), says("the first")]})),
    # An issue.
    "complete: it is": (1, "yes", None, lambda: world({})),
    "complete: it waits": (1, "no", "waiting", lambda: world({"labels": ["accepted", "incomplete"], "comments": [says("me too", by="ana")]})),
    "complete: answered": (1, "no", "answered", lambda: world({"labels": ["accepted", "incomplete"], "comments": [says("it is the second")]})),
    "split: not": (1, "no", None, lambda: world({"comments": [board("Issue", split={"decided": "whole"})]})),
    "split: a part is left": (1, "yes", "open", lambda: world({"comments": [board("Issue", split=split("merged", "started"))], "parts": [{"number": 11, "closed": True}, {"number": 12}]})),
    "split: done on its board": (1, "yes", "done", lambda: world({"comments": [board("Issue", split=split("merged", "dropped"))]})),
    "split: done on GitHub alone": (1, "yes", "done", lambda: world({"comments": [board("Issue", split=split("merged", "started"))], "parts": [{"number": n, "closed": True} for n in (11, 12)]})),
    "split: parts nobody here can see": (1, "yes", "open", lambda: world({"comments": [board("Issue", split={**split("merged"), "private": True})]})),
    "core: it does not wait": (1, "no", None, lambda: world({"comments": [board("Issue", capacity_wait=True)]})),
    "core: a ready one holds it": (1, "yes", {"item": 3}, lambda: waits_for(fake().pull(3, labels=["autopilot"], closes=[4]))),
    "core: a draft that can move holds it": (1, "yes", {"item": 3}, lambda: waits_for(fake().pull(3, labels=["autopilot"], draft=True, closes=[4]))),
    "core: a draft nobody accepted lets go": (1, "no", None, lambda: waits_for(fake().pull(3, labels=["autopilot"], draft=True, closes=[4]), labels=[])),
    "core: one a person has lets go": (1, "no", None, lambda: waits_for(fake().pull(3, labels=["autopilot", "needs-human"], closes=[4]))),
    "core: one that is blocked lets go": (1, "no", None, lambda: waits_for(fake().pull(3, labels=["autopilot"], closes=[4]), blocked_by=[{"number": 9}])),
    "core: one whose issue closed lets go": (1, "no", None, lambda: waits_for(fake().pull(3, labels=["autopilot"], closes=[4]), closed=LATER)),
    "core: one that merged lets go": (1, "no", None, lambda: waits_for(fake().pull(3, labels=["autopilot"], closes=[4], closed=LATER, merged=True))),
    "core: another issue goes first": (1, "yes", {"item": 3}, lambda: waits_for(fake().issue(3, labels=["accepted"]))),
    "dependabot: no lane's": (1, "no", None, lambda: world({"labels": ["accepted"]})),
    "dependabot: a person's copy of the mark": (1, "no", None, lambda: world(others=[lanes(1, 5, author="ana"), dependabots(5)])),
    "dependabot: open": (1, "yes", {"now": "open", "item": 5}, lambda: world(others=[lanes(1, 5), dependabots(5)])),
    "dependabot: closed": (1, "yes", {"now": "closed", "item": 5}, lambda: world(others=[lanes(1, 5), dependabots(5, closed=LATER)])),
    "dependabot: merged": (1, "yes", {"now": "merged", "item": 5}, lambda: world(others=[lanes(1, 5), dependabots(5, closed=LATER, merged=True)])),
    "dependabot: an older one is there": (7, "yes", {"now": "duplicate", "item": 1}, lambda: world(others=[
        lanes(1, 5), dependabots(5), lanes(7, 6, branch="dependabot/npm_and_yarn/dev-abcdefabcd"), dependabots(6)])),
    "dependabot: the older one": (1, "yes", {"now": "open", "item": 5}, lambda: world(others=[
        lanes(1, 5), dependabots(5), lanes(7, 6, branch="dependabot/npm_and_yarn/dev-abcdefabcd"), dependabots(6)])),
    "dependabot: another group": (7, "yes", {"now": "open", "item": 6}, lambda: world(others=[
        lanes(1, 5), dependabots(5), lanes(7, 6, branch="dependabot/npm_and_yarn/prod-abcdefabcd"), dependabots(6)])),
    "named_by: GitHub linked it": (1, "no", None, lambda: world({}, {})),
    "named_by: open": (1, "yes", {"now": "open", "item": 3}, lambda: world({"hidden": 2}, others=[unlinked(3), unlinked(4)])),
    "named_by: merged": (1, "yes", {"now": "merged", "item": 3}, lambda: world({}, others=[unlinked(3, closed=LATER, merged=True)])),
    "named_by: merged, and opened again since": (1, "no", None, lambda: world({"reopened": "2026-01-01T13:00:00Z"}, others=[unlinked(3, closed=LATER, merged=True)])),
    "named_by: merged elsewhere": (1, "no", None, lambda: world({}, others=[unlinked(3, closed=LATER, merged=True, base_name="release")])),
    "named_by: a person's": (1, "no", None, lambda: world({}, others=[unlinked(3, author="ana")])),
    "named_by: a fork's": (1, "no", None, lambda: world({}, others=[unlinked(3, fork=True)])),
    "named_by: the branch names another": (1, "no", None, lambda: world({}, others=[unlinked(3, branch="feat/9-it")])),
    "closed_by_person: never": (1, "no", None, lambda: world({}, {})),
    "closed_by_person: it was": (1, "yes", {"item": 3}, lambda: world({}, others=[unlinked(3, closed=LATER)])),
    "closed_by_person: accepted since": (1, "no", None, lambda: world({"events": [{"on": True, "label": "accepted", "by": "boss", "at": "2026-01-01T13:00:00Z"}]}, others=[unlinked(3, closed=LATER)])),
    "closed_by_person: accepted since by who does not decide": (1, "yes", {"item": 3}, lambda: world(
        {"events": [{"on": True, "label": "accepted", "by": "ana", "at": "2026-01-01T13:00:00Z"}]}, others=[unlinked(3, closed=LATER)])),
    "closed_by_person: answered since": (1, "no", None, lambda: world({"comments": [says("start again", when="2026-01-01T13:00:00Z")]}, others=[unlinked(3, closed=LATER)])),
    "closed_by_person: a later one is open": (1, "no", None, lambda: world({}, others=[unlinked(3, closed=LATER), unlinked(4)])),
    # A pull request.
    "sync: not": (2, "no", None, lambda: world({}, {})),
    "sync: a run's": (2, "yes", None, lambda: world({}, {"labels": [], "branch": "chore/1-org-shared-files"})),
    "sync: a person's branch of that name": (2, "no", None, lambda: world({}, {"labels": [], "author": "ana", "branch": "chore/1-org-shared-files"})),
    "names_issue: linked": (2, "yes", 1, lambda: world({}, {"body": "", "branch": "x"})),
    "names_issue: body and branch": (2, "yes", 1, lambda: world({}, {"closes": [], "body": "Closes #1\n", "branch": "feat/1-it"})),
    "names_issue: they do not agree": (2, "no", None, lambda: world({}, {"closes": [], "body": "Closes #1\n", "branch": "feat/9-it"})),
    "names_issue: a person's": (2, "no", None, lambda: world({}, {"closes": [], "author": "ana", "body": "Closes #1\n", "branch": "feat/1-it"})),
    "issue_accepted: it is": (2, "yes", {"item": 1, "waited": False}, lambda: world({}, {})),
    "issue_accepted: by body and branch": (2, "yes", {"item": 1, "waited": False}, lambda: world({}, {"closes": [], "body": "Closes #1\n", "branch": "feat/1-it"})),
    "issue_accepted: its board asked for it": (2, "yes", {"item": 1, "waited": True}, lambda: world({}, {"comments": [board(waits={"step": f"an acceptance@{WHEN}"})]})),
    "issue_accepted: nobody did": (2, "no", {"item": 1, "why": "not accepted"}, lambda: world({"labels": []}, {}, seals={})),
    "issue_accepted: who does not decide did": (2, "no", {"item": 1, "why": "who accepted it does not decide here"}, lambda: world(
        {"events": [{"on": True, "label": "accepted", "by": "ana", "at": WHEN}]}, {})),
    "issue_accepted: it closed": (2, "no", {"item": 1, "why": "closed"}, lambda: world({"closed": LATER}, {})),
    "issue_accepted: it names none": (2, "no", {"item": None, "why": "it names no issue"}, lambda: world({}, {"closes": [], "body": "", "branch": "x"})),
    "criteria: all": (2, "yes", {"done": 3, "total": 3}, lambda: world({}, {"body": checklist(3, 3)})),
    "criteria: some": (2, "no", {"done": 1, "total": 3}, lambda: world({}, {"body": checklist(1, 3)})),
    "criteria: none listed": (2, "no", {"done": 0, "total": 0}, lambda: world({}, {})),
    "runs: left": (2, "yes", {"done": 1}, lambda: world({}, {"comments": [board(runs=[{"n": 1, "free": False}, {"n": 2, "free": True}])]})),
    "runs: spent": (2, "no", {"done": 50}, lambda: world({}, {"comments": [board(runs=[{"n": n, "free": False} for n in range(1, 51)])]})),
    "rounds: left": (2, "yes", {"done": 0}, lambda: world({}, {})),
    "rounds: spent": (2, "no", {"done": 50}, lambda: world({}, {"comments": [board(rounds=50)]})),
    "drop_rounds: left, the fix rounds spent": (2, "yes", {"done": 0}, lambda: world({}, {"comments": [board(rounds=50)]})),
    "drop_rounds: spent, a fix round left": (2, "yes", {"done": 50}, lambda: world({}, {"comments": [board(queue_rounds=50)]})),
    "drop_rounds: spent": (2, "no", {"done": 50}, lambda: world({}, {"comments": [board(queue_rounds=50, rounds=50)]})),
    "failure: nothing red": (2, "no", None, lambda: world({}, {})),
    "failure: only the engine's own judgement": (2, "no", None, lambda: world({}, {"checks": [check("review / Claude review", "FAILURE"), verdict("FAILURE")]})),
    "failure: its own": (2, "yes", {"why": "own", "checks": ["unit"]}, lambda: world({}, {"checks": [check("tests"), check("unit", "FAILURE")]})),
    "failure: a status": (2, "yes", {"why": "own", "checks": ["ci"]}, lambda: world({}, {"checks": [{"context": "ci", "state": "FAILURE"}]})),
    "failure: cancelled": (2, "yes", {"why": "cancelled", "checks": ["unit"]}, lambda: world({}, {"checks": [check("unit", "CANCELLED")]})),
    "failure: it gathers one that was cancelled": (2, "yes", {"why": "cancelled", "checks": ["e2e", "test"]}, lambda: world({}, {"checks": [
        check("e2e", "CANCELLED", (WHEN, LATER)), check("test", "FAILURE", (LATER, LATER))]})),
    "failure: it failed, and the rest was cancelled for it": (2, "yes", {"why": "own", "checks": ["leg 1", "leg 2"]}, lambda: world({}, {"checks": [
        check("leg 1", "FAILURE", (WHEN, WHEN)), check("leg 2", "CANCELLED", (WHEN, LATER))]})),
    "failure: a run too old": (2, "yes", {"why": "old", "checks": ["unit"]}, lambda: world({}, {"checks": [check("unit", "FAILURE", created="2025-12-01T00:00:00Z")]})),
    "failure: a run GitHub refused to run again": (2, "yes", {"why": "old", "checks": ["unit"]}, lambda: world({}, {
        "checks": [check("unit", "FAILURE")], "comments": [board(rerun_too_old={"head": head(), "checks": ["unit"]})]})),
    "failure: GitHub's limit": (2, "yes", {"why": "limit", "checks": ["conventions / Conventions"], "reset": NOW}, lambda: world({}, {
        "checks": [check("conventions / Conventions", "FAILURE")], "comments": [board(api_limit_checks=["conventions / Conventions"], api_limit_head=head(), api_limit_reset=1767312000)]})),
    "failure: the limit of another head": (2, "yes", {"why": "own", "checks": ["conventions / Conventions"]}, lambda: world({}, {
        "checks": [check("conventions / Conventions", "FAILURE")], "comments": [board(api_limit_checks=["conventions / Conventions"], api_limit_head=head(9), api_limit_reset=1767312000)]})),
    "failure: a set-up": (2, "yes", {"why": "setup", "checks": ["test-first / Test first"]}, lambda: world({}, {
        "checks": [check("test-first / Test first", "FAILURE")], "comments": [board(limit_rerun_head=head())]})),
    "main_red: nothing red": (2, "no", None, lambda: world({}, {}, main=[check("unit", "FAILURE")])),
    "main_red: red there too": (2, "yes", ["unit"], lambda: world({}, {"checks": [check("unit", "FAILURE")]}, main=[check("unit", "FAILURE")])),
    "main_red: green there": (2, "no", None, lambda: world({}, {"checks": [check("unit", "FAILURE")]}, main=[check("unit")])),
    "main_red: another is its own": (2, "no", None, lambda: world({}, {"checks": [check("unit", "FAILURE"), check("lint", "FAILURE")]}, main=[check("unit", "FAILURE"), check("lint")])),
    "main_red: another workflow's": (2, "no", None, lambda: world({}, {"checks": [check("unit", "FAILURE")]}, main=[check("unit", "FAILURE", workflow="Nightly")])),
    "main_red: a pull request's run filed there": (2, "no", None, lambda: world({}, {"checks": [check("unit", "FAILURE")]}, main=[check("unit", "FAILURE", event="workflow_run")])),
    "main_red: it runs there": (2, "pending", ["unit"], lambda: world({}, {"checks": [check("unit", "FAILURE")]}, main=[check("unit", None)])),
    # More checks there than a page, or than the first and the last one (#2117).
    "main_red: green there, the 150th of 200": (2, "no", None, lambda: world({}, {"checks": [check("unit", "FAILURE")]}, main=main_of(200, unit=(150, "SUCCESS")))),
    "main_red: red there, the 150th of 300": (2, "yes", ["unit"], lambda: world({}, {"checks": [check("unit", "FAILURE")]}, main=main_of(300, unit=(150, "FAILURE")))),
    "main_red: green there, the 250th of 300": (2, "no", None, lambda: world({}, {"checks": [check("unit", "FAILURE")]}, main=main_of(300, unit=(250, "SUCCESS")))),
    "main_red: it runs there, the 1,100th of 1,200": (2, "pending", ["unit"], lambda: world({}, {"checks": [check("unit", "FAILURE")]}, main=main_of(1200, unit=(1100, None)))),
    "main_red: none of 450 there is its": (2, "no", None, lambda: world({}, {"checks": [check("unit", "FAILURE")]}, main=main_of(450))),
    "main_red: a pull request's run filed there, the 150th of 300": (2, "no", None, lambda: world({}, {"checks": [check("unit", "FAILURE")]}, main=main_of(
        300, unit=(150, "FAILURE", {"event": "workflow_run"})))),
    "verdict: none there": (2, "yes", "none", lambda: world({}, {})),
    "verdict: it passed": (2, "yes", None, lambda: world({}, {"checks": [check("unit"), verdict("SUCCESS")]})),
    "verdict: it alone has not ended": (2, "pending", None, lambda: world({}, {"checks": [check("unit"), verdict(None)]})),
    "verdict: others run too": (2, "yes", "it runs, and so do other checks", lambda: world({}, {"checks": [check("unit", None), verdict(None)]})),
    "verdict: a round fixes it": (2, "no", {"why": "fixable", "kind": "description"}, lambda: world({}, {
        "checks": [verdict("FAILURE")], "comments": [board(verdict_refused_head=head(), verdict_refused_why="the description does not match the code")]})),
    "verdict: what it refused another head for": (2, "no", {"why": "person"}, lambda: world({}, {
        "checks": [verdict("FAILURE")], "comments": [board(verdict_refused_head=head(9), verdict_refused_why="the description does not match the code")]})),
    "verdict: another check ended since": (2, "no", {"why": "old"}, lambda: world({}, {"checks": [check("unit", when=(WHEN, LATER)), verdict("FAILURE")]})),
    "verdict: a person's": (2, "no", {"why": "person"}, lambda: world({}, {"checks": [check("unit"), verdict("FAILURE", (LATER, LATER))]})),
    "verdict: a namesake's": (2, "yes", "none", lambda: world({}, {"checks": [verdict("FAILURE", app="github-actions")]})),
    "judged: no review yet": (2, "pending", None, lambda: world({}, {"comments": [board()]})),
    "judged: all": (2, "yes", None, lambda: world({}, {"comments": [board(), fake().review_comment(head(), criteria=["C1"]), fake().second_comment(head())], "body": checklist(1, 1)})),
    "judged: no criterion": (2, "no", "criteria", lambda: world({}, {"comments": [board(), fake().review_comment(head(), criteria=[])], "body": checklist(1, 1)})),
    "judged: no criterion, and it is not finished": (2, "yes", None, lambda: world({}, {"comments": [board(), fake().review_comment(head(), criteria=[])], "body": checklist(0, 1)})),
    "judged: no answer of the second review": (2, "no", "second", lambda: world({}, {
        "comments": [board(), fake().review_comment(head()), fake().second_comment(head(), when=LATER, blocking=True, summary="")]})),
    "judged: the Spec was sealed since": (2, "no", "spec", lambda: world({}, {}, seals={
        **{k: v for k, v in fake().seals(1, BODY).items() if "spec" not in k}, "issues/1/spec-2.json": {"kind": "spec-seal", "spec_sha256": facts().receipts.spec_hash(BODY), "at": LATER}})),
    "judged: an empty range": (2, "no", "range", lambda: world({}, empty_range())),
    "judged: a range that was not empty": (2, "yes", None, lambda: world({}, {**empty_range(), "changed": 2})),
    "judged: a merge": (2, "yes", None, lambda: world({}, {**empty_range(), "parents": 2})),
}


def split(*states):
    return {"decided": "split", "parts": [{"key": f"P{n}", "repo": REPO, "number": 10 + n, "state": state} for n, state in enumerate(states, 1)]}


def waits_for(holder, **issue):
    """Issue 1 waits for the core HOLDER has, whose issue is 4."""
    return world({"comments": [board("Issue", core_wait=3)]}, others=[holder, fake().issue(4, **{"labels": ["accepted"], **issue})])


def empty_range():
    record = fake().review_comment(head(), mode="incremental", description_matches=False)
    return {"changed": 0, "comments": [board(description_mismatch_head=head()), record]}


def fact_of(what):
    """The fact a case is of."""
    return next(name for name in NEW if what.startswith(f"{name}: "))


def held(value, want):
    """Whether VALUE says WANT: the whole of it, or of a dict what it names."""
    return {k: value.get(k) for k in want} == want if isinstance(want, dict) and isinstance(value, dict) else value == want


def test_every_new_fact_has_a_case_of_each_state():
    states = {}
    for what, (_, state, _, _) in CASES.items():
        states.setdefault(fact_of(what), set()).add(state)
    assert sorted(states) == sorted(NEW)
    assert all({"yes", "no"} <= found for found in states.values()), states


@pytest.mark.parametrize("what", CASES)
def test_a_new_fact_says_what_the_item_is_alone_and_in_its_repository(what):
    number, state, value, made = CASES[what]
    mod, name = facts(), fact_of(what)
    there = made()
    alone = mod.read_item(REPO, number, there.gh, NOW)
    assert (alone[name]["state"], held(alone[name]["value"], value)) == (state, True), alone[name]
    assert mod.read_repository(REPO, there.gh, NOW)[number] == alone
    assert there.rest == []


def fields():
    """Every field either query asks for, those of what an item names too."""
    mod, gh = facts(), fake()
    asked = mod.ITEM + mod.list_query("issue", True) + "".join([*mod.NAMED_WHOLE, *mod.NAMED_LEAN, mod.LANE, mod.RANGE])
    return [f"{kind}.{name}" for kind, names in gh.SCHEMA.items() for name in names if name in asked and kind != "Query"] + ["__typename", "nodes", "totalCount", *(f"#{n}" for n in range(1, 8))]


# One world of each fact where it is not what a quiet item says, and what it
# is told from is all there: a no there would be a wrong one.
MISREAD = ["stop_over: answered", "stop_over: by GitHub's limit", "stop_over: by a rule of an older engine", "complete: answered", "split: done on GitHub alone", "core: a ready one holds it",
           "dependabot: merged", "dependabot: an older one is there", "named_by: merged", "closed_by_person: it was", "sync: a run's", "issue_accepted: by body and branch",
           "criteria: all", "runs: spent", "drop_rounds: spent", "failure: GitHub's limit", "main_red: red there too", "main_red: red there, the 150th of 300", "verdict: another check ended since", "judged: the Spec was sealed since", "judged: an empty range"]


@pytest.mark.parametrize("what", MISREAD)
def test_c3_a_new_fact_that_was_not_read_is_unknown_with_why_never_no(what):
    number, _, _, made = CASES[what]
    mod, name, there = facts(), fact_of(what), made()
    was = mod.read_repository(REPO, there.gh, NOW)[number]
    unread = set()
    for field in fields():
        for how in ("refused", "failed", "unparsable"):
            there.fail(field, how)
            found = [mod.read_item(REPO, number, there.gh, NOW)]
            try:
                found.append(mod.read_repository(REPO, there.gh, NOW).get(number, {}))
            except mod.Unread:
                pass  # The list itself: nothing is said of any item.
            there.fail(field, None)
            for one in found:
                for fact in NEW:
                    if fact in one and one[fact]["state"] == "unknown":
                        assert isinstance(one[fact]["value"], str) and one[fact]["value"], (field, how, fact)
                        unread.add((fact, how))
                    elif fact in one:
                        assert one[fact] == was[fact], (field, how, fact)
    assert {(name, how) for how in ("refused", "failed", "unparsable")} <= unread, f"{name} is never unknown"


@pytest.mark.parametrize("kind", ["issue", "pull request"])
@pytest.mark.parametrize("how", ["refused", "failed", "unparsable", "limited"])
def test_c3_with_no_answer_at_all_none_of_them_is_a_no(kind, how):
    mod, there = facts(), world({}, {})
    there.fail("graphql", how)
    found = mod.read_item(REPO, 1 if kind == "issue" else 2, there.gh, NOW)
    mine = [name for name in NEW if name in mod.FACTS]
    assert {found[name]["state"] for name in mine} == {"unknown"} and all(found[name]["value"] for name in mine)


def test_c3_what_an_item_names_and_was_not_read_is_unknown():
    """The second query alone fails: the item's own facts stay, and those of
    the item it names are unknown."""
    mod = facts()
    for what, names in (("issue_accepted: it is", {"issue_accepted", "judged"}), ("core: a ready one holds it", {"core"}), ("dependabot: merged", {"dependabot"})):
        number, _, _, made = CASES[what]
        there, asked = made(), []
        was = mod.read_item(REPO, number, there.gh, NOW)

        def gh(args, input=None):
            asked.append(input)
            if len(asked) == 2:
                raise RuntimeError("gh: HTTP 504")
            return there.gh(args, input=input)
        found = mod.read_item(REPO, number, gh, NOW)
        assert {name for name in found if found[name] != was[name]} == names, what
        assert all(found[name]["state"] == "unknown" and "504" in found[name]["value"] for name in names), what


def red_with_main(checks, pull=None):
    return world({}, {"checks": [check("unit", "FAILURE")], **(pull or {})}, main=checks)


def both(there, gh):
    """`main_red` of pull request 2 read alone by GH(how many were asked) and
    in its whole repository."""
    def through():
        asked = []

        def call(args, input=None):
            asked.append(json.loads(input)["query"])
            return gh(asked, there.gh(args, input=input))
        return call
    mod = facts()
    return [mod.read_item(REPO, 2, through(), NOW)["main_red"], mod.read_repository(REPO, through(), NOW)[2]["main_red"]]


def test_a_default_branch_that_moved_between_two_pages_is_unknown_never_of_two_commits():
    """#2117: the page that has the red check is of another commit."""
    def moved(asked, answer):
        return answer.replace(f'"oid": "{head(0)}"', f'"oid": "{head(9)}"') if "main0:" in asked[-1] else answer
    there = red_with_main(main_of(300, unit=(150, "FAILURE")))
    assert [found["state"] for found in both(there, lambda asked, answer: answer)] == ["yes", "yes"]
    for found in both(there, moved):
        assert found["state"] == "unknown" and "moved" in found["value"], found


def test_a_page_of_the_default_branchs_checks_that_fails_is_unknown_with_why():
    def failed(asked, answer):
        if "main0:" in asked[-1]:
            raise RuntimeError("gh: HTTP 504")
        return answer
    for found in both(red_with_main(main_of(300, unit=(150, "FAILURE"))), failed):
        assert found["state"] == "unknown" and "504" in found["value"], found


def test_more_checks_there_than_are_ever_read_are_unknown_never_a_no():
    for found in both(red_with_main(main_of(1400, unit=(1250, "FAILURE"))), lambda asked, answer: answer):
        assert found["state"] == "unknown" and "not read" in found["value"], found


@pytest.mark.parametrize("pull,asks", [({"checks": [check("unit")]}, False), ({"checks": [check("Merge verdict", "FAILURE")]}, False), ({"checks": None}, False),
                                       ({}, True), ({"checks": [check(f"own {n}") for n in range(250)]}, True)],
                         ids=["green", "only the engine's own is red", "none yet", "red", "its own unread"])
def test_the_rest_of_the_default_branchs_checks_is_asked_for_only_where_it_is_needed(pull, asks):
    sent = []

    def seen(asked, answer):
        sent.append("main0:" in asked[-1])
        return answer
    both(red_with_main(main_of(300), pull), seen)
    assert any(sent) is asks


def test_with_no_engine_told_whether_an_older_one_stopped_it_is_unknown(monkeypatch):
    mod = facts()
    monkeypatch.setattr(mod, "engine_commit", lambda: "")
    read = lambda what: mod.read_item(REPO, 2, CASES[what][3]().gh, NOW)["stop_over"]["state"]  # noqa: E731
    assert [read(what) for what in ("stop_over: by a rule of an older engine", "stop_over: answered", "stop_over: one that stands")] == ["unknown", "yes", "no"]


def test_a_board_edited_by_hand_says_neither_that_a_stop_is_over_nor_that_a_round_is_left():
    mod = facts()
    edited = board(runs=[{"n": 1, "free": False}], stop_kind="g7", stop_ref="0ld")
    edited["body"] = edited["body"].replace('"0ld"', '"1ld"')
    there = world({}, {**stopped(), "comments": [edited, fake().review_comment(head())]})
    found = mod.read_item(REPO, 2, there.gh, NOW)
    assert {name: found[name]["state"] for name in ("board", "stop_over", "runs", "rounds", "drop_rounds")} == {
        "board": "no", "stop_over": "unknown", "runs": "unknown", "rounds": "unknown", "drop_rounds": "unknown"}


def test_an_answer_that_may_lie_among_the_comments_not_read_is_unknown():
    mod = facts()
    talk = [says(f"word {n}", by="ana", when="2026-01-01T06:00:00Z") for n in range(130)]
    there = world({"labels": ["accepted", "incomplete"], "comments": [*talk, says("it is the second", when="2026-01-01T07:00:00Z"), *talk]})
    assert mod.read_item(REPO, 1, there.gh, NOW)["complete"]["state"] == "unknown"
    # Those written since the label are all among the last ones read.
    old = [says(f"word {n}", by="ana", when="2025-12-31T00:00:00Z") for n in range(250)]
    there = world({"labels": ["accepted", "incomplete"], "comments": [*old, says("me too", by="ana")]})
    assert mod.read_item(REPO, 1, there.gh, NOW)["complete"]["value"] == "waiting"


def test_a_drop_says_whose_check_failed_and_whether_its_round_was_lost():
    drop = {"type": "RemovedFromMergeQueueEvent", "reason": "failed_checks", "by": "github-merge-queue", "at": LATER}
    fix = {"head": head(), "at": LATER, "reason": "failed_checks"}

    def dropped(**state):
        there = world({}, {"queue": [drop], "comments": [board(**state), fake().review_comment(head())]})
        found = facts().read_item(REPO, 2, there.gh, NOW)["dropped"]
        assert facts().read_repository(REPO, there.gh, NOW)[2]["dropped"] == found
        return found["value"]["check"], found["value"]["untaken"]
    assert dropped() == (None, False)
    assert dropped(queue_fix=fix, queue_answered={"head": head(), "at": "2026-01-01T23:30:00Z"}) == ("own", False)
    assert dropped(queue_fix=fix, queue_answered={"head": head(), "at": LATER}) == ("own", True)
    assert dropped(queue_back={"head": head(), "at": LATER}) == ("other", False)
    assert dropped(queue_back={"head": head(), "at": WHEN}, queue_fix={**fix, "at": WHEN}) == (None, False)


def test_a_draft_says_since_when_its_head_stands():
    found = facts().read_item(REPO, 2, world({}, {"draft": True}).gh, NOW)["draft"]
    assert (found["state"], found["since"]) == ("yes", WHEN)
