"""The review's "the description does not match the code" starts a fix round
that corrects it (#1318 C5), under the same caps, instead of waiting on a
person's merge: the merge decision writes `description_mismatch_head` on the
pull request's board (scripts/merge-method.py person, DESCRIPTION_MISMATCH),
the board waits on the autopilot's fix round, waiting.py asks for the
continue once per head and description (autopilot.py describe-fix), whose
next-step answers `fix`, a round told to rewrite the description from the
review's summary. Once the description matches, the merge decision is the
lane's as usual."""
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest
import yaml
from steps import evaluate

ROOT = Path(__file__).resolve().parents[2]
REPO = "o/r"
BOT = "dilux-bot[bot]"
HEAD, NEWER = "h" * 40, "n" * 40
BODY = "## 📝 What changes\n\nIt adds a cache.\n\nCloses #7.\n"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def ap(monkeypatch):
    monkeypatch.setenv("DX_BOT_LOGIN", BOT)
    monkeypatch.setenv("DX_BOT_APP", "dilux-bot")
    return load("autopilot_1318_c5", "autopilot.py")


@pytest.fixture()
def wt(monkeypatch):
    monkeypatch.setenv("DX_BOT_LOGIN", BOT)
    monkeypatch.setenv("DX_BOT_APP", "dilux-bot")
    return load("waiting_1318_c5", "waiting.py")


@pytest.fixture()
def mm():
    mod = load("merge_method_1318", "merge-method.py")
    # #1377: its board read first, with no round under way on it.
    mod.read_board = lambda repo, pr: ({}, True)
    return mod


def need(mod, *names):
    missing = [n for n in names if not hasattr(mod, n)]
    assert not missing, f"missing: {', '.join(missing)}"


def text_of(body):
    """The review record's `text`, as claude-review.yml hashes the body."""
    return hashlib.sha256(body.replace("\r", "").encode("utf-8")).hexdigest()[:16]


def pr_item(wt, board, head=HEAD, body=BODY, state="SUCCESS"):
    rc = wt._receipts()
    return {"__typename": "PullRequest", "number": 9, "title": "t", "url": f"https://github.com/{REPO}/pull/9", "isDraft": False, "state": "OPEN", "body": body,
            "author": {"login": BOT}, "labels": {"nodes": [{"name": "autopilot"}]}, "repository": {"nameWithOwner": REPO, "name": "r", "isPrivate": False},
            "reviewThreads": {"nodes": []}, "comments": {"nodes": [{"author": {"login": BOT}, "body": f"{rc.BOARD}\nrows\n" + rc.state_block(board)}]},
            "commits": {"nodes": [{"commit": {"oid": head, "statusCheckRollup": {"state": state, "contexts": {"nodes": [
                {"__typename": "CheckRun", "name": "review / Claude review", "conclusion": "SUCCESS", "status": "COMPLETED"}]}}}}]},
            "closingIssuesReferences": {"nodes": [{"number": 7, "repository": {"nameWithOwner": REPO}, "labels": {"nodes": [{"name": "accepted"}]}}]}}


MISMATCH = {"person_merges": "the description does not match the code", "person_merges_head": HEAD, "description_mismatch_head": HEAD}


# The merge decision says why, and writes the mismatch at the head.

def test_the_decision_writes_the_mismatch_at_its_head(mm, monkeypatch, capsys):
    said = []
    monkeypatch.setattr(mm, "board", lambda repo, pr, *pairs: (said.append(pairs), (True, ""))[1])
    monkeypatch.setenv("DESCRIPTION_MISMATCH", "true")
    mm.person(REPO, 9, HEAD, "the description does not match the code")
    assert 'description_mismatch_head="%s"' % HEAD in said[-1], said
    # Not a mismatch (an edit after the review, or another reason): cleared.
    monkeypatch.setenv("DESCRIPTION_MISMATCH", "false")
    mm.person(REPO, 9, HEAD, "the description changed after the review")
    assert "description_mismatch_head=" in said[-1] and not any(p.startswith('description_mismatch_head="') for p in said[-1])


def test_a_merge_clears_it(mm, monkeypatch, capsys):
    said = []
    monkeypatch.setattr(mm, "method", lambda repo, base: ("squash", "the rules allow it"))
    monkeypatch.setattr(mm, "gh", lambda *a: (0, "", ""))
    monkeypatch.setattr(mm, "board_has_failure", lambda repo, pr: True)
    monkeypatch.setattr(mm, "board", lambda repo, pr, *pairs: (said.append(pairs), (True, ""))[1])
    for k, v in {"GITHUB_REPOSITORY": REPO, "PR": "9", "HEAD": HEAD, "BODY": "b", "BASE_REF": "main"}.items():
        monkeypatch.setenv(k, v)
    assert mm.merge() == 0
    assert "description_mismatch_head=" in said[-1] and "person_merges=" in said[-1]


def test_the_workflows_pass_the_mismatch_to_the_decision():
    am = yaml.safe_load((ROOT / ".github/workflows/auto-merge.yml").read_text(encoding="utf-8"))
    assert "description-mismatch" in am[True]["workflow_call"]["inputs"]
    steps = {s.get("id"): s for s in am["jobs"]["decide"]["steps"] if s.get("id")}
    assert steps["autopilot"]["env"]["DESCRIPTION_MISMATCH"] == "${{ inputs.description-mismatch }}"
    for name in ("pull-request.yml", "pull-request-edited.yml", "org-pull-request.yml", "../../workflow-templates/test-pull-request.yml"):
        wf = yaml.safe_load((ROOT / ".github/workflows" / name).read_text(encoding="utf-8"))
        calls = [j for j in wf["jobs"].values() if "/auto-merge.yml" in str(j.get("uses", ""))]
        assert calls and all(j["with"].get("description-mismatch") == "${{ needs.review.outputs.description-mismatch }}" for j in calls), name


# The board waits on the autopilot's fix round, not a person's merge.

def test_the_board_waits_on_the_fix_round(wt):
    need(wt, "DESCRIPTION_SAME")
    item = pr_item(wt, MISMATCH)
    assert wt.blocker(item, rounds=3) == (wt.FIX_ROUND, wt.AUTOPILOT)
    assert "who" not in wt.waits_of(item, ["boss"])
    assert wt.blocker(pr_item(wt, dict(MISMATCH, rounds=3)), rounds=3) == (wt.ROUNDS_SPENT, wt.MAINTAINER)
    # At a newer head, the decision there holds, not this one.
    # (#1392 C9: with nothing queued or running there, the next sweep's.)
    assert wt.blocker(pr_item(wt, MISMATCH, head=NEWER, state="PENDING"), rounds=3) == (wt.NEXT_SWEEP, wt.AUTOPILOT)
    # Once it matches, the decision's own: a person's merge for another reason, or the lane's.
    other = {"person_merges": "risk is high", "person_merges_head": HEAD}
    assert wt.blocker(pr_item(wt, other), rounds=3) == ("a person's merge: risk is high", wt.MAINTAINER)
    assert wt.blocker(pr_item(wt, {"rounds": 1}), rounds=3) == ("a person's merge", wt.MAINTAINER)


def test_the_same_description_after_its_round_asks_the_maintainer(wt):
    need(wt, "DESCRIPTION_SAME")
    asked = dict(MISMATCH, description_fix_head=HEAD, description_fix_text=text_of(BODY), description_fix_rounds=1)
    # Asked, its round not run yet: still the round's.
    assert wt.blocker(pr_item(wt, dict(asked, rounds=1)), rounds=3) == (wt.FIX_ROUND, wt.AUTOPILOT)
    # The round ran and the description is the same: the maintainer.
    assert wt.blocker(pr_item(wt, dict(asked, rounds=2)), rounds=3) == (wt.DESCRIPTION_SAME, wt.MAINTAINER)
    assert "take it over" in wt.waits_of(pr_item(wt, dict(asked, rounds=2)), ["boss"])["what"]
    # It rewrote it, and the review still says it does not match: another round.
    assert wt.blocker(pr_item(wt, dict(asked, rounds=2), body=BODY + "More.\n"), rounds=3) == (wt.FIX_ROUND, wt.AUTOPILOT)


def test_describe_fix_asks_for_the_continue_once_per_head_and_text(ap, monkeypatch):
    need(ap, "describe_fix_apply")
    calls, boards = [], []
    monkeypatch.setattr(ap, "gh", lambda *a, **k: calls.append(a) or "")
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", body=None, **k: boards.append(k))
    edits = lambda: [c for c in calls if c[:2] == ("issue", "edit")]  # noqa: E731
    assert ap.describe_fix_apply(REPO, 9, HEAD, BODY, MISMATCH, 7, []) is True
    assert boards == [{"description_fix_head": HEAD, "description_fix_text": text_of(BODY), "description_fix_rounds": 0}]
    assert edits() == [("issue", "edit", "7", "--repo", REPO, "--add-label", "autopilot:continue")]
    asked = dict(MISMATCH, description_fix_head=HEAD, description_fix_text=text_of(BODY), description_fix_rounds=0)
    assert ap.describe_fix_apply(REPO, 9, HEAD, BODY, asked, 7, []) is False
    assert ap.describe_fix_apply(REPO, 9, HEAD, BODY + "x", MISMATCH, 7, ["autopilot:continue"]) is True
    assert ap.describe_fix_apply(REPO, 9, HEAD, BODY, dict(MISMATCH, description_mismatch_head=NEWER), 7, []) is False
    assert len(edits()) == 1


def test_update_asks_describe_fix_when_the_board_waits_on_it(wt):
    need(wt, "describe_fix_own")
    asked = []
    wt.update(REPO, 9, ["boss"], read=lambda: pr_item(wt, MISMATCH), put=lambda *a: None, desc=lambda r, n: asked.append(n) or True)
    assert asked == [9]
    asked.clear()
    wt.update(REPO, 9, ["boss"], read=lambda: pr_item(wt, {"rounds": 1}), put=lambda *a: None, desc=lambda r, n: asked.append(n) or True)
    assert asked == []


# The continue runs the round, whose prompt names the review's mismatches.

def test_next_step_answers_fix_under_the_caps(ap):
    need(ap, "description_mismatch")
    state = lambda **pr: {"issue": {"state": "OPEN", "labels": []}, "lane": "x", "round": pr.pop("rnd", 1), "rounds": 3,  # noqa: E731
                          "pr": dict({"number": 9, "author_is_bot": True, "draft": False, "merge": "clean", "head": HEAD, "labels": ["autopilot"]}, **pr)}
    step = ap.next_step(state(description_mismatch=True))
    assert (step["action"], step["as"]) == ("fix", "fix") and "description" in step["why"]
    assert ap.next_step(state(description_mismatch=True, rnd=4))["for"] == "claim"
    assert ap.next_step(state())["action"] != "fix"


def test_the_record_says_a_mismatch_only_at_its_head_and_text(ap):
    need(ap, "description_mismatch")
    rec = {"sha": HEAD, "description_matches": False, "text": text_of(BODY)}
    # gh's --jq ends the body with one newline the review's hash has not.
    assert ap.description_mismatch(rec, HEAD, BODY + "\n") is True
    assert ap.description_mismatch(rec, NEWER, BODY + "\n") is False
    assert ap.description_mismatch(rec, HEAD, BODY + "edited\n") is False
    assert ap.description_mismatch(dict(rec, description_matches=True), HEAD, BODY + "\n") is False
    assert ap.description_mismatch(None, HEAD, BODY) is False


def test_the_continue_runs_the_round_with_the_description_wrong():
    wf = yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8"))
    what = next(s for s in wf["jobs"]["prep"]["steps"] if s.get("id") == "what")
    assert "autopilot.py description-mismatch" in what["run"] and "description_mismatch: $description_mismatch" in what["run"]
    agent_env = [s["env"]["DESCRIPTION_OK"] for j in wf["jobs"].values() for s in j.get("steps") or [] if "DESCRIPTION_OK" in (s.get("env") or {})]
    assert agent_env
    for expr in agent_env:
        inner = expr.strip()[3:-2].strip()
        ctx = {"steps.what.outputs.description_mismatch": "true", "inputs.description-ok": "true", "needs.prep.outputs.description_mismatch": "true"}
        assert evaluate(inner, {k: v for k, v in ctx.items() if k in inner}) == "false"
        ctx = {k: ("false" if "mismatch" in k else "true") for k in ctx}
        assert evaluate(inner, {k: v for k, v in ctx.items() if k in inner}) == "true"


def test_the_rounds_prompt_points_at_the_reviews_mismatches(ap):
    prompt = ap.prompt_fix(REPO, 9, "1", 3, description_ok="false")
    assert "does not match" in prompt and "review.md" in prompt and "describe <file>" in prompt


def test_no_description_round_once_the_rounds_are_spent(ap, monkeypatch):
    need(ap, "describe_fix_apply")
    calls = []
    monkeypatch.setattr(ap, "gh", lambda *a, **k: calls.append(a) or "")
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", body=None, **k: None)
    assert ap.describe_fix_apply(REPO, 9, HEAD, BODY, dict(MISMATCH, rounds=3), 7, [], cap=3) is False
    assert not calls


def test_a_failed_label_leaves_the_board_unwritten_and_the_next_call_retries(ap, monkeypatch):
    # The label first, the board second: a label that cannot be added
    # leaves no `description_fix_head`, so the next event asks again.
    need(ap, "describe_fix_apply")
    board, edits = dict(MISMATCH), []

    def gh(*a, **k):
        if a[:2] == ("issue", "edit"):
            edits.append(a)
            if len(edits) == 1:
                raise RuntimeError("HTTP 502")
        return ""

    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", body=None, **k: board.update(k))
    with pytest.raises(RuntimeError):
        ap.describe_fix_apply(REPO, 9, HEAD, BODY, dict(board), 7, [])
    assert "description_fix_head" not in board
    assert ap.describe_fix_apply(REPO, 9, HEAD, BODY, dict(board), 7, []) is True
    assert len(edits) == 2 and board.get("description_fix_head") == HEAD
