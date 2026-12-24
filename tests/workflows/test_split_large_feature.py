"""#1357 C1: an accepted Feature with 11 criteria is split by the engine: it
opens its parts as sub-issues with no question and no second acceptance,
every criterion is in exactly one part with the parent's number, no pull
request opens for the parent, and what the parts share is written on its
board before the first part starts.

Driven through scripts/split.py's functions with stand-ins for GitHub,
next-step on the states the workflow builds, the delegated lane's own
check of a part, and the workflow's wiring."""
import importlib.util
import json
import re
import subprocess
import sys

import yaml
from steps import ROOT

SCRIPTS = ROOT / "scripts"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


split = load("split_c1", "split.py")
autonomy = load("autonomy_c1", "autonomy.py")

PRD = split.sample_prd(11)
SPEC = ("\n### Spec: approach\n\nExport.\n\n### Spec: files\n\n- scripts/export.py\n- tests/test_export.py\n\n"
        "### Spec: tests\n\n" + "".join(f"- C{i} → tests/test_export.py\n" for i in range(1, 12)))
BODY = PRD + SPEC
PROPOSAL = {
    "parts": [
        {"id": "P1", "title": "export one record", "slice": "a user exports one record", "criteria": ["C1", "C2", "C3", "C4"],
         "depends_on": [], "offers": ["export_row"], "uses": []},
        {"id": "P2", "title": "export a filtered list", "slice": "a user exports what a filter shows", "criteria": ["C5", "C6", "C7", "C8"],
         "depends_on": ["P1"], "offers": [], "uses": ["export_row"]},
        {"id": "P3", "title": "export on a schedule", "slice": "an admin schedules an export", "criteria": ["C9", "C10", "C11"],
         "depends_on": [], "offers": [], "uses": []}],
    "contracts": [{"name": "export_row", "shape": "export_row(id: int) -> str, one CSV line", "owner": "P1", "test": "tests/test_export_row.py"}],
    "carrier": "P2", "flow_test": "tests/test_export_flow.py"}


def next_step(state):
    out = subprocess.run([sys.executable, str(SCRIPTS / "autopilot.py"), "next-step"], input=json.dumps(state), capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def fake_github():
    calls = []
    numbers = iter(range(20, 40))

    def board(state):
        calls.append(("board", json.loads(json.dumps(state))))

    def create(title, body):
        n = next(numbers)
        calls.append(("create", n, title, body))
        return n
    io = {"board": board, "create": create, "link": lambda n: calls.append(("link", n)),
          "block": lambda n, by: calls.append(("block", n, by))}
    return io, calls


def test_eleven_criteria_are_split_and_five_are_not_asked_anything():
    decide, why = split.needs(BODY, "Feature")
    assert decide == "criteria" and "11 criteria" in why
    # The decision is the engine's: next-step answers a start of the split,
    # never a question nor a wait on a person.
    base = {"issue": {"state": "OPEN", "labels": ["accepted"], "type": "Feature"}, "repo": "o/r", "lane": "human-issue",
            "may_start": [True, "ok"], "seal": "match", "spec": True, "prs": [], "split": None}
    step = next_step(base)
    assert (step["action"], step["as"]) == ("split", "start")


def test_the_parts_open_with_every_criterion_once_and_the_contracts_first():
    assert split.check(PROPOSAL, list(split.criteria(BODY))) == []
    io, calls = fake_github()
    rec = split.open_parts(io, "o/r", 7, {"title": "feat: export", "body": BODY}, PROPOSAL)
    # What the parts share is on the parent's board before any part exists.
    first_create = next(i for i, c in enumerate(calls) if c[0] == "create")
    boards = [i for i, c in enumerate(calls) if c[0] == "board"]
    assert boards[0] < first_create
    assert [c["name"] for c in calls[boards[0]][1]["contracts"]] == ["export_row"]
    assert calls[boards[0]][1]["contracts"][0]["test"] == "tests/test_export_row.py"
    # One sub-issue per part, each linked to the parent.
    created = [c for c in calls if c[0] == "create"]
    assert len(created) == 3
    assert sorted(c[1] for c in calls if c[0] == "link") == sorted(c[1] for c in created)
    # Every criterion in exactly one part, with the parent's number.
    seen = []
    for _, n, title, body in created:
        ids = re.findall(r"^- (C\d+):", body, re.M)
        seen += ids
        for cid in ids:
            assert split.criteria(PRD)[cid] in body
        assert split.schema.check(body)["ok"], split.schema.check(body)["errors"]
    assert sorted(seen, key=lambda c: int(c[1:])) == [f"C{i}" for i in range(1, 12)]
    # The record: rows keyed by the part, its repository on the row.
    assert [r["key"] for r in rec["parts"]] == [f"o/r#{c[1]}" for c in created]
    assert all(r["repo"] == "o/r" for r in rec["parts"])
    assert rec["contracts"][0]["owner"] == rec["parts"][0]["key"]
    # The order: P2 blocked by P1; the carrier (P2) also by P3, so it merges last.
    by = [(c[1], c[2]) for c in calls if c[0] == "block"]
    p1, p2, p3 = (rec["parts"][i]["number"] for i in range(3))
    assert sorted(by) == sorted([(p2, p1), (p2, p3)])


def test_the_board_shows_the_table_and_the_contracts():
    io, _ = fake_github()
    rec = split.open_parts(io, "o/r", 7, {"title": "feat: export", "body": BODY}, PROPOSAL)
    receipts = load("receipts_c1", "receipts.py")
    text = receipts.board_text(7, True, None, None, state={"split": rec})
    assert split.HEAD in text and "export_row" in text and "o/r#20" in text


def test_no_pull_request_opens_for_the_parent():
    io, _ = fake_github()
    rec = split.open_parts(io, "o/r", 7, {"title": "feat: export", "body": BODY}, PROPOSAL)
    state = {"issue": {"state": "OPEN", "labels": ["accepted"], "type": "Feature"}, "repo": "o/r", "lane": "human-issue",
             "may_start": [True, "ok"], "seal": "match", "spec": True, "prs": [], "split": rec}
    step = next_step(state)
    assert (step["action"], step["for"]) == ("wait", "parts")
    assert "o/r#20" in step["who"]
    # And the draft job opens none for it: its split decision ends the step
    # before `autopilot.py draft`, and the end is no stop.
    jobs = yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8"))["jobs"]
    script = next(s["run"] for s in jobs["draft"]["steps"] if s.get("id") == "draft")
    assert script.index("split.py needs") < script.index("autopilot.py draft")
    assert "split=propose" in script and "split=parts" in script
    assert jobs["split"]["needs"] == ["where", "prep", "draft"] and jobs["parts"]["needs"] == ["prep", "draft", "split"] and "needs.draft.outputs.split == 'propose'" in jobs["split"]["if"]
    ap = load("autopilot_c1", "autopilot.py")
    assert ap.split_end("propose", "") and ap.split_end("parts", "") and ap.split_end("reopen", "") and not ap.split_end("", "")


def test_a_part_needs_no_second_acceptance():
    """The delegated lane accepts a part dilux-bot opened, linked to a
    parent a person accepted: nobody adds `accepted` to it."""
    lane = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))["lanes"]["delegated"]
    part = {"author": {"login": autonomy.org.APP}, "authorAssociation": "NONE", "lastEditedAt": None,
            "timelineItems": {"nodes": [{"__typename": "ParentIssueAddedEvent", "createdAt": "2026-12-01T00:00:00Z"}]},
            "parent": {"number": 7, "state": "OPEN", "repository": {"nameWithOwner": "DiluxOne/r"},
                       "labels": {"nodes": [{"name": "accepted"}]},
                       "timelineItems": {"nodes": [{"__typename": "LabeledEvent", "label": {"name": "accepted"},
                                                    "actor": {"__typename": "User", "login": "maint"}}]}}}
    ok, why = autonomy.delegated_accepts("delegated", lane, part, "DiluxOne/r")
    assert ok, why
    # A part is never split again.
    assert split.needs(BODY, "Feature", "DiluxOne/r#7")[0] == "skip"
    assert not load("autopilot_c1b", "autopilot.py").split_candidate({"type": "Feature"}, {"lane": "delegated"})


def test_the_split_job_reads_the_issue_from_the_draft_job(tmp_path):
    """The `split` job asks for no `issues:` (a caller giving `contents:
    read` alone could not start the run): the draft job, which reads the
    issue with the bot's token, hands its body over, and the split job
    reads it from there, with no call to GitHub for it."""
    from split_fx import draft_step
    from steps import run, step
    from test_split_small_whole import one_module
    body = split.sample_prd(11) + one_module(11)
    ran, _ = draft_step(tmp_path / "draft", body)
    assert ran.code == 0, ran.stdout + ran.stderr
    assert ran.output["split"] == "propose"
    assert ran.output["body"].strip() == body.strip()
    jobs = yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8"))["jobs"]
    assert "issues" not in jobs["split"]["permissions"]
    assert jobs["draft"]["outputs"]["body"] == "${{ steps.draft.outputs.body }}"
    s = step("autopilot.yml", "inputs", job="split")
    assert s["env"]["ISSUE_BODY"] == "${{ needs.draft.outputs.body }}"
    got = run(s, tmp_path / "split", stubs={"gh": "exit 1"}, env={"ISSUE_BODY": ran.output["body"]})
    assert got.code == 0, got.stdout + got.stderr
    assert (got.temp / "body.md").read_text(encoding="utf-8").strip() == body.strip()
    assert not [c for c in got.of("gh") if "issues/" in " ".join(c)]
    assert "C11" in got.output["prompt"]


def test_the_split_job_takes_the_runner_choice():
    # The split job holds no key and runs a model, as the Spec and the work
    # do: it takes their runner choice (scripts/runner-route.py), which the
    # actionlint job refused when it was a bare `ubuntu-latest`.
    jobs = yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8"))["jobs"]
    assert "DX_RUNNER_HEAVY" in jobs["split"]["runs-on"]
    assert jobs["split"]["runs-on"] == jobs["spec"]["runs-on"] == jobs["work"]["runs-on"]
    assert "where" in jobs["split"]["needs"]


def test_a_half_opened_split_opens_its_stored_proposal_not_a_second_set():
    # Review of #1607: the second create fails; the rerun's model words its
    # parts otherwise, yet no part opens twice and no second set opens.
    board, subs, created = {}, {}, []

    def create(title, body):
        if len(created) == 1 and not board.get("retried"):
            raise RuntimeError("gh issue create: HTTP 502")
        n = 20 + len(created)
        created.append((n, title))
        return n
    io = {"board": lambda state: board.update(split=json.loads(json.dumps(state))), "create": create,
          "link": lambda n: subs.__setitem__(dict(created)[n], n), "existing": lambda: dict(subs),
          "block": lambda n, by: None}
    parent = {"title": "feat: export", "body": BODY}
    try:
        split.open_parts(io, "o/r", 7, parent, PROPOSAL)
        raise AssertionError("the first run should have failed half way")
    except RuntimeError:
        pass
    assert board["split"]["decided"] == "opening" and len(created) == 1
    assert split.needs(BODY, "Feature", board=board)[0] == "opening"
    reworded = json.loads(json.dumps(PROPOSAL))
    for p in reworded["parts"]:
        p["title"] = "another wording of " + p["title"]
    board["retried"] = True
    rec = split.open_parts(io, "o/r", 7, parent, reworded, board["split"])
    titles = [t for _, t in created]
    assert len(created) == 3 and len(set(titles)) == 3
    assert not any("another wording" in t for t in titles)
    assert sorted(r["number"] for r in rec["parts"]) == [20, 21, 22]


def test_a_rerun_adds_only_the_blocked_by_links_still_missing():
    # Review of #1607: the second "blocked by" fails; the rerun finds the
    # links already made and adds only the missing ones, never one twice.
    board, subs, created, links = {}, {}, [], set()

    def create(title, body):
        n = 20 + len(created)
        created.append((n, title))
        return n

    def block(n, by):
        assert (n, by) not in links, f"#{n} blocked by #{by} twice"
        if len(links) == 1 and not board.get("retried"):
            raise RuntimeError("gh api dependencies/blocked_by: HTTP 502")
        links.add((n, by))
    io = {"board": lambda state: board.update(split=json.loads(json.dumps(state))), "create": create,
          "link": lambda n: subs.__setitem__(dict(created)[n], n), "existing": lambda: dict(subs),
          "block": block, "blocked": lambda n: {by for (m, by) in links if m == n}}
    parent = {"title": "feat: export", "body": BODY}
    try:
        split.open_parts(io, "o/r", 7, parent, PROPOSAL)
        raise AssertionError("the first run should have failed at the second link")
    except RuntimeError:
        pass
    assert len(links) == 1 and board["split"]["decided"] == "opening"
    board["retried"] = True
    rec = split.open_parts(io, "o/r", 7, parent, PROPOSAL, board["split"])
    want = {(rec_n, by_n) for rec_n, by_n in links}
    assert len(created) == 3 and len(want) == 2 and rec["parts"]
