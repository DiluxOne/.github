"""#1595: a review the engine asks for in a product (`review:full` and an
edit of the description) never ran, as no run of the ruleset's pipeline
follows an edit. The sweep runs the head's last pipeline run again, once per
ask, and the review reads the description live."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import run, workflow  # noqa: E402
from test_verdict_redecided_on_policy import ap  # noqa: E402

HEAD, OTHER = "a" * 40, "b" * 40
KEY = f"{HEAD}:0123456789abcdef"
PIPE = ".github/workflows/org-pull-request.yml"


def pipeline(n, status="completed", path=PIPE, at="2026-12-23T18:00:00Z"):
    return {"id": n, "status": status, "path": path, "created_at": at}


RUNS = [pipeline(9, path=".github/workflows/ci.yml", at="2026-12-23T19:00:00Z"), pipeline(5, at="2026-12-23T17:00:00Z"), pipeline(7)]


def sweep(monkeypatch, board=None, labels=("autopilot", "review:full"), runs=RUNS, repo="o/r", fails=0, passes=2, draft=False, released=True, latest="f" * 40):
    """sweep_decision_rerun on pull request #5: the runs it ran again, its
    board, and what each pass could not handle."""
    st = {"rereview": KEY} if board is None else dict(board)
    node = {"number": 5, "isDraft": draft, "headRefOid": HEAD, "baseRefName": "main", "isCrossRepository": False,
            "labels": {"nodes": [{"name": l} for l in labels]}, "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "SUCCESS"}}}]}}
    again, refused = [], [fails]

    def gh(*args, input_text=None):
        if args[:2] == ("api", "graphql"):
            return json.dumps({"data": {"repository": {"pullRequests": {"nodes": [node]}}}})
        if args[1:3] == ("-X", "POST"):
            if refused[0]:
                refused[0] -= 1
                raise RuntimeError("HTTP 502")
            again.append(args[3])
            return ""
        if "/contents/" in args[-1]:
            assert args[-1] == "repos/DiluxOne/.github/contents/.github/workflows/claude-review.yml?ref=" + "f" * 40
            return "BODY: ${{ steps.description.outputs.body }}" if released else "BODY: ${{ github.event.pull_request.body }}"
        if f"/actions/runs?head_sha={HEAD}" in args[1]:
            return json.dumps([{"total_count": len(runs), "workflow_runs": runs}])
        raise AssertionError(args)

    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item: ({k: v for k, v in st.items() if v is not None}, True))
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item, **keys: st.update(keys))
    monkeypatch.setattr(ap, "checks_done_green", lambda rollup, but_decision=False: True)
    monkeypatch.setattr(ap, "decision_rerun", lambda *a, **k: ("", "nothing waits on a decision"))
    failed = [ap.sweep_decision_rerun(repo, latest) for _ in range(passes)]
    return again, st, failed


def test_c1_c2_the_heads_last_pipeline_run_runs_again_once(monkeypatch):
    again, st, failed = sweep(monkeypatch)
    assert again == ["repos/o/r/actions/runs/7/rerun"] and st["rereview_ran"] == KEY and failed == [[], []]


@pytest.mark.parametrize("ran", [f"{HEAD}:fedcba9876543210", f"{OTHER}:0123456789abcdef"], ids=["same head", "another head"])
def test_c2_a_new_ask_runs_it_again(monkeypatch, ran):
    assert sweep(monkeypatch, {"rereview": KEY, "rereview_ran": ran})[0] == ["repos/o/r/actions/runs/7/rerun"]


def test_c2_the_same_ask_made_again_is_a_new_one(monkeypatch):
    kept = {"rereview": KEY, "rereview_ran": KEY}
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item, **keys: kept.update(keys))
    monkeypatch.setattr(ap, "gh", lambda *a, **k: "")
    ap.rereview_apply("o/r", 5, HEAD, "text", dict(kept), force=True)
    assert kept["rereview"].startswith(f"{HEAD}:") and kept["rereview_ran"] is None


def test_c1_a_round_that_rewrites_the_description_leaves_its_ask_on_the_board(monkeypatch):
    kept = {}
    assert hasattr(ap, "round_review"), "a round's ask is not on the board"
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item, **keys: kept.update(keys))
    monkeypatch.setattr(ap, "pr_json", lambda repo, n, fields: {"headRefOid": HEAD})
    monkeypatch.setattr(ap, "gh", lambda *a, **k: "")
    ap.round_review("o/r", 5, "text")
    assert kept == {"rereview": f"{HEAD}:{ap.body_text(ap.rereview_text('text'))}", "rereview_ran": None}


def test_c1_a_round_from_before_the_ask_was_written_is_known_by_its_refusal(monkeypatch):
    board = {"refusal_fix_kind": "description", "refusal_fix_head": HEAD}
    assert sweep(monkeypatch, board)[0] == ["repos/o/r/actions/runs/7/rerun"]


@pytest.mark.parametrize("case", [
    {"labels": ("autopilot",)}, {"board": {"rereview": f"{OTHER}:0123456789abcdef"}}, {"board": {}}, {"draft": True},
    {"board": {"refusal_fix_kind": "criterion", "refusal_fix_head": HEAD}},
    {"runs": [*RUNS, pipeline(8, status="in_progress", at="2026-12-23T18:30:00Z")]}, {"repo": "DiluxOne/.github"}],
    ids=["no label", "another head", "no ask", "a draft", "another refusal", "in progress", "this repository"])
def test_c3_nothing_else_is_run_again(monkeypatch, case):
    assert sweep(monkeypatch)[0] == ["repos/o/r/actions/runs/7/rerun"]
    again, st, _ = sweep(monkeypatch, **case)
    assert again == [] and "rereview_ran" not in st


def test_c4_a_refusal_leaves_the_rest_of_the_pass_to_the_pull_request(monkeypatch):
    looked = []
    monkeypatch.setattr(ap, "kept_rereview", lambda repo, n, *a: bool(looked.append(n)))
    sweep(monkeypatch, fails=9)
    assert looked == [5, 5]


def test_c2_a_board_that_cannot_be_written_runs_nothing(monkeypatch):
    assert hasattr(ap, "rereview_run"), "nothing runs a review asked for"
    posted = []
    node = {"number": 5, "headRefOid": HEAD, "labels": {"nodes": [{"name": "review:full"}]}}
    monkeypatch.setattr(ap, "gh", lambda *a, **k: posted.append(a) if "POST" in a else ap.LIVE_DESCRIPTION if "/contents/" in a[-1] else json.dumps([{"workflow_runs": RUNS}]))

    def down(*a, **k):
        raise RuntimeError("HTTP 502")
    monkeypatch.setattr(ap, "set_board", down)
    with pytest.raises(RuntimeError):
        ap.rereview_run("o/r", node, {"rereview": KEY}, "f" * 40)
    assert posted == []


@pytest.mark.parametrize("case", [{"released": False}, {"latest": ""}], ids=["an older review", "no release read"])
def test_c5_an_ask_waits_for_the_release_whose_review_reads_the_description(monkeypatch, case):
    assert sweep(monkeypatch)[0] == ["repos/o/r/actions/runs/7/rerun"]
    again, st, failed = sweep(monkeypatch, **case)
    assert again == [] and not st.get("rereview_ran") and failed == [[], []]


def test_c4_a_refusal_is_said_and_tried_again(monkeypatch, capsys):
    again, st, failed = sweep(monkeypatch, fails=1)
    assert failed == [[5], []] and len(again) == 1 and "::warning::#5" in capsys.readouterr().out
    again, st, failed = sweep(monkeypatch, runs=[])
    assert failed == [[5], [5]] and again == [] and not st.get("rereview_ran")


def test_c5_the_mark_the_sweep_looks_for_is_in_the_review():
    assert hasattr(ap, "LIVE_DESCRIPTION"), "the sweep does not look at the release's review"
    text = (Path(ap.__file__).resolve().parent.parent / ".github/workflows/claude-review.yml").read_text(encoding="utf-8")
    assert ap.LIVE_DESCRIPTION in text


@pytest.mark.parametrize("down,read", [("", "new\nEOF\ntext"), ("1", "the event's")], ids=["read", "unread"])
def test_c5_the_review_reads_the_description_the_pull_request_has_now(tmp_path, down, read):
    wf = workflow("claude-review.yml")
    now = [s for j in wf["jobs"].values() for s in j.get("steps") or [] if s.get("id") == "description"]
    assert len(now) == 1, "no step reads the description live"
    stub = '''if [ -n "${DOWN:-}" ]; then echo "gh: HTTP 502" >&2; exit 1; fi; printf 'new\\nEOF\\ntext\\n' '''
    ran = run(now[0], tmp_path, env={"PR": "5", "EVENT_BODY": "the event's", "GH_TOKEN": "x", "GITHUB_REPOSITORY": "o/r", "DOWN": down}, stubs={"gh": stub})
    assert ran.output["body"] == read, ran.stderr
    users = [s for j in wf["jobs"].values() for s in j.get("steps") or [] if "BODY" in (s.get("env") or {})]
    assert users and all(s["env"]["BODY"] == "${{ steps.description.outputs.body }}" for s in users)
