"""#1641: work finished in its own repository is sent back for work that
belongs to another. A criterion the sealed Spec places in another repository
(`- C2 → DiluxOne/other#12` on its tests) is judged by G6 from that issue:
met once it is closed as completed by a merged pull request (C1), waited on
with no fix round while it is open (C2), not met with a reason when no
issue carries it or it is outside the organisation (C3). A stopped pull
request's board never says it waits on a fix round (C4).
"""
import importlib.util
import inspect
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


AP = load("autopilot_1641", "autopilot.py")
ORG = AP.org.ORG
OTHER = f"{ORG}/other"
URL = f"https://github.com/{OTHER}/issues/12"
TEST = "tests/unit/test_here.py"

PRD = """### Problem

Two repositories share a change.

### Scope

- Both halves.

### Out of scope

- Anything else.

### Acceptance criteria

C1: Given a page, when it is opened here, then it shows the list.
C2: Given the list, when it is read in the other repository, then it is the same.

### Criticality

Normal
"""


def body(placed=f"{OTHER}#12"):
    return PRD + f"""
### Spec: approach

Two halves.

### Spec: files

- src/here.py

### Spec: tests

- C1 → {TEST}
- C2 → {placed}
"""


def decide(text, elsewhere, verdict=None):
    assert "elsewhere" in inspect.signature(AP.decide).parameters, "decide reads no state of another repository's issue"
    policy = AP.autonomy.merge(AP.autonomy.load(str(ROOT / "policy" / "autonomy.yml")), {})
    return AP.decide(policy, text, "low", "low", "false", "true", [TEST], [TEST], "", AP.BOT, AP.LANE,
                     issue_type="Bug", criteria_verdict=verdict if verdict is not None else {"C1": True, "C2": False},
                     elsewhere=elsewhere)


def state(**kw):
    return {"C2": {"url": URL, "state": "CLOSED", "reason": "COMPLETED", "merged_pr": True, **kw}}


def test_c1_a_criterion_placed_in_another_repository_is_met_by_its_issue_closed_by_a_merged_pull_request():
    assert hasattr(AP.schema, "elsewhere_of"), "issue-schema.py reads no placement from the Spec"
    assert AP.schema.elsewhere_of(body()) == {"C2": {"repo": OTHER, "issue": 12}}
    # A test line stays a test line.
    assert "C1" not in AP.schema.elsewhere_of(body())
    merges, why = decide(body(), state())
    assert merges, why
    # The review's stale `met: false` on the placed criterion refuses nothing,
    # and no test is asked for it here.
    assert "C2 met by their issues in another repository" in why, why
    # The review reads that G6 judges it from that issue.
    note = AP.schema.placed_note(AP.schema.elsewhere_of(body())["C2"])
    assert URL in note and "not this pull request" in note


WAITING = load("waiting_1641", "waiting.py")


def pr_item(head="h1", draft=False, state="SUCCESS"):
    return {"__typename": "PullRequest", "number": 9, "url": f"https://github.com/{ORG}/here/pull/9", "state": "OPEN", "isDraft": draft,
            "author": {"login": AP.BOT}, "labels": {"nodes": [{"name": "autopilot"}]}, "closingIssuesReferences": {"nodes": []},
            "repository": {"nameWithOwner": f"{ORG}/here"},
            "commits": {"nodes": [{"commit": {"oid": head, "statusCheckRollup": {"state": state, "contexts": {
                "pageInfo": {"hasNextPage": False}, "nodes": [{"__typename": "CheckRun", "name": "x", "status": "COMPLETED",
                                                              "conclusion": state}]}}}}]}}


def test_c2_an_open_issue_elsewhere_starts_no_fix_round_and_the_board_names_it(monkeypatch):
    merges, why = decide(body(), {"C2": {"url": URL, "state": "OPEN", "reason": None, "merged_pr": False}})
    assert not merges
    assert hasattr(AP, "ELSEWHERE_WAIT"), "decide has no refusal that waits on another repository's issue"
    assert why.startswith(AP.ELSEWHERE_WAIT) and URL in why and why.endswith("(G6)"), why
    # No fix round: nothing the autopilot could push here closes that issue.
    assert AP.fixable_refusal(why) == ""
    # What elsewhere-wait writes on the board, at the head decided.
    wait = AP.elsewhere_wait_of(why, "h1")
    assert wait == {"head": "h1", "ids": ["C2"], "urls": [URL]}
    assert AP.elsewhere_wait_of("the review is blocking", "h1") is None
    written = []
    monkeypatch.setattr(AP, "set_board", lambda repo, n, item, **kw: written.append(kw))
    assert AP.elsewhere_wait_apply(f"{ORG}/here", "9", why, "h1") == wait
    assert written == [{"elsewhere_wait": wait, "decision": "elsewhere"}]
    # The board names the issue it waits on, with its link, not a fix round.
    board = {"elsewhere_wait": wait, "decision": "elsewhere"}
    monkeypatch.setattr(WAITING, "board_of", lambda item, read_all=None: (dict(board), True))
    assert WAITING.blocker_of(pr_item()) == (WAITING.ELSEWHERE, WAITING.ELSEWHERE_WHO)
    got = WAITING.waits_of(pr_item(), ["boss"])
    assert got["url"] == URL and URL in got["what"] and got["role"] == WAITING.ELSEWHERE_WHO and "who" not in got, got
    assert "fix round" not in got["what"]
    # A new head is decided again: the wait is of the head it was written at.
    assert WAITING.blocker_of(pr_item(head="h2"))[0] != WAITING.ELSEWHERE
    # A later decision at the head (a merge, a person's) ends the wait.
    board["decision"] = "person"
    assert WAITING.blocker_of(pr_item())[0] != WAITING.ELSEWHERE
    board["decision"] = "elsewhere"
    # The hourly sweep decides it again, once per sweep, so it merges once
    # the issue closes.
    green = pr_item(state="SUCCESS")
    green["headRefOid"] = "h1"
    what, reason = AP.decision_rerun(green, board, "r1")
    assert what == "rerun" and reason == AP.ELSEWHERE_RERUN
    done = {**board, "elsewhere_rerun_at": AP.elsewhere_rerun_key()}
    assert AP.decision_rerun(green, done, "r1")[0] == ""


def test_c3_a_criterion_with_no_issue_or_outside_the_organisation_is_not_met_and_says_why():
    # No issue carries it.
    merges, why = decide(body(OTHER), {})
    assert not merges and f"C2: is placed in {OTHER} with no issue that carries it" in why and why.endswith("(G6)"), why
    # A repository outside the organisation, whatever its issue's state.
    outside = "someone-else/other"
    merges, why = decide(body(f"{outside}#12"), state())
    assert not merges and f"C2: is placed in {outside}, outside the organisation" in why, why
    # Closed as not planned, or with no merged pull request; or not read.
    merges, why = decide(body(), state(reason="NOT_PLANNED", merged_pr=False))
    assert not merges and f"{URL} was closed without a merged pull request" in why, why
    merges, why = decide(body(), state(merged_pr=False))
    assert not merges and f"{URL} was closed without a merged pull request" in why, why
    merges, why = decide(body(), {})
    assert not merges and f"{URL} could not be read" in why, why
    # None of these is a fix round's, nor a wait: a person's, with the reason.
    assert AP.fixable_refusal(why) == "" and not why.startswith(AP.ELSEWHERE_WAIT)
    # The organisation's name is compared case-insensitively.
    assert decide(body(f"{ORG.lower()}/other#12"), state())[0]
    # The Spec writer is told how to place a criterion in another repository.
    assert "owner/name#" in AP.prompt_spec("o/r", 7, "x")


RECEIPTS = load("receipts_1641", "receipts.py")


def test_c4_a_stopped_pull_requests_board_never_says_it_waits_on_a_fix_round(monkeypatch):
    fix_round = {"role": WAITING.AUTOPILOT, "what": WAITING.FIX_ROUND, "url": "https://github.com/o/r/pull/9", "step": f"{WAITING.FIX_ROUND}@h1"}
    board = {"waits": fix_round, "rounds": 1}
    # The stop is written through record_stop, as every stop is.
    monkeypatch.setattr(AP, "set_board", lambda repo, n, item, **kw: board.update(kw))
    monkeypatch.setattr(AP, "board_state", lambda repo, n, item: (dict(board), True))
    monkeypatch.setattr(AP, "_merge_method", lambda: type("M", (), {"engine_ref": staticmethod(lambda: "e" * 40)}))
    AP.record_stop("o/r", "9", "g6", "h1")
    assert board["stop_kind"] == "g6"
    text = RECEIPTS.pr_board_text(board)
    assert WAITING.FIX_ROUND not in text and "fix round" not in text, text
    # It waits on a maintainer, as the waiting view says of needs-human.
    assert board["waits"]["role"] == WAITING.MAINTAINER and board["waits"]["what"] == WAITING.ACTIONS["needs-human"]
    # No step and no login: the next update still mentions the maintainer once.
    assert "step" not in board["waits"] and "who" not in board["waits"]


SCHEMA = load("issue_schema_1641", "issue-schema.py")


def test_the_state_elsewhere_is_read_with_a_token_of_its_own_minted_only_when_placed(capsys, monkeypatch):
    """The maintainer's answer on #1723: one more token in the decide job,
    minted only when the sealed Spec places a criterion in another
    repository, with issues and pull requests read alone, used only by
    elsewhere-read and never given to decide or to any write."""
    import io
    import yaml
    # issue-schema.py placed: the issue's body on stdin; exit 0 when the
    # Spec places a criterion in another repository, 1 when it does not.
    monkeypatch.setattr(sys, "stdin", io.StringIO(body()))
    assert SCHEMA.main(["placed"]) == 0
    monkeypatch.setattr(sys, "stdin", io.StringIO(body(TEST.replace("here", "there"))))
    assert SCHEMA.main(["placed"]) == 1
    capsys.readouterr()
    steps = yaml.safe_load((ROOT / ".github/workflows/auto-merge.yml").read_text(encoding="utf-8"))["jobs"]["decide"]["steps"]
    ids = [s.get("id") for s in steps]
    placed = steps[ids.index("placed")]
    assert "issue-schema.py\" placed" in placed["run"] and "GITHUB_OUTPUT" in placed["run"]
    token = steps[ids.index("elsewhere-bot")]
    assert token["if"] == "steps.placed.outputs.placed == 'true'"
    w = token["with"]
    assert w["owner"] == "${{ github.repository_owner }}" and "repositories" not in w
    assert {k: v for k, v in w.items() if k.startswith("permission-")} == {"permission-issues": "read", "permission-pull-requests": "read"}
    # Only the decide step gets it, only elsewhere-read uses it, and it is
    # out of the environment of every other command the step runs.
    users = [s for s in steps if "steps.elsewhere-bot.outputs.token" in yaml.safe_dump(s)]
    assert [s.get("id") for s in users] == ["autopilot"]
    run = users[0]["run"]
    assert users[0]["env"]["ELSEWHERE_TOKEN"] == "${{ steps.elsewhere-bot.outputs.token }}"
    assert run.count("ELSEWHERE_TOKEN") == 2 and "unset ELSEWHERE_TOKEN" in run
    lines = [l for l in run.splitlines() if "$elsewhere_token" in l and '[ -n "$elsewhere_token" ]' not in l]
    assert len(lines) == 1 and "autopilot.py\" elsewhere-read" in lines[0] and lines[0].lstrip().startswith('GH_TOKEN="$elsewhere_token"')
    assert run.index("elsewhere-read") < run.index("autopilot.py\" decide)") and "export ELSEWHERE=" in run
