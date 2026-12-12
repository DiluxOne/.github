"""#1104: `/autopilot more` on an issue whose autopilot pull request is ready
for review (not a draft). The continue runs a ready pull request only as a
fix round, which it starts from `answered_stop` on its board (#1009): `more`
writes it, with the extension at the cap, and alone below it (a ready pull
request does not continue by itself, unlike a draft)."""
import inspect
import json

from test_autopilot_more import World, board


def ready_world(tmp_path, monkeypatch, runs=5):
    w = World(tmp_path, monkeypatch, runs=runs)
    inner = w.ap.gh

    def gh(*args, input_text=None):
        if args[:2] == ("pr", "view"):
            inner(*args, input_text=input_text)
            return json.dumps({"state": "OPEN", "isDraft": False, "labels": [{"name": l} for l in w.pr_labels],
                               "author": {"login": "app/dilux-bot"}})
        return inner(*args, input_text=input_text)

    monkeypatch.setattr(w.ap, "gh", gh)
    return w


def continues(w):
    return any(c.startswith("issue edit 7") and "autopilot:continue" in c for c in w.calls)


def test_c1_at_its_cap_the_extension_comes_with_an_answer_the_continue_runs_as_a_fix(tmp_path, monkeypatch):
    w = ready_world(tmp_path, monkeypatch, runs=5)
    assert w.more("boss", "0", "/autopilot more\nput the .pot back as main has it") == 0
    st = board(w.fx, 8)
    assert len(st.get("extensions") or []) == 1
    assert st.get("answered_stop"), f"no answered_stop on the board: {st}"
    assert continues(w)
    step = w.ap.next_step({"issue": {"state": "OPEN", "labels": []}, "lane": "checked below", "runs": 0,
                           "pr": {"author_is_bot": True, "draft": False, "merge": "clean", "labels": ["autopilot"],
                                  "body": "", "answered": bool(st.get("answered_stop"))}})
    assert step.get("as") == "fix", step


def test_c2_below_its_cap_it_resumes_with_no_new_extension(tmp_path, monkeypatch):
    w = ready_world(tmp_path, monkeypatch, runs=5)
    w.ap.set_board("o/r", 8, "pr", extensions=[{"by": "boss", "at": "2026-12-12T17:33:15Z", "comment": "u"}])
    w.calls.clear()
    assert w.more("boss", "0") == 0
    st = board(w.fx, 8)
    assert len(st.get("extensions") or []) == 1, st
    assert st.get("answered_stop"), f"no answered_stop on the board: {st}"
    assert continues(w), w.calls
    [reply] = w.replies()
    assert "resumes" in reply and "not at its cap" not in reply, reply


def test_c3_a_draft_below_its_cap_is_still_below(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, runs=3)
    assert w.more("boss", "0") == 0
    st = board(w.fx, 8)
    assert "extensions" not in st and not st.get("answered_stop")
    assert not continues(w)
    [reply] = w.replies()
    assert "not at its cap" in reply


def test_an_undone_extension_takes_its_answer_back(tmp_path, monkeypatch):
    w = ready_world(tmp_path, monkeypatch, runs=5)
    inner = w.ap.gh

    def gh(*args, input_text=None):
        if args[:2] == ("issue", "edit") and "autopilot:continue" in args:
            raise RuntimeError("HTTP 502")
        return inner(*args, input_text=input_text)

    monkeypatch.setattr(w.ap, "gh", gh)
    try:
        w.more("boss", "0")
    except RuntimeError:
        pass
    st = board(w.fx, 8)
    assert not st.get("extensions") and not st.get("answered_stop"), st


def test_below_its_cap_a_ready_pull_request_resumes_after_both_extensions_too():
    from test_autopilot_more import autopilot
    ap = autopilot()
    two = [{"by": "boss", "at": "t", "comment": "u"}] * 2
    st = {"runs": [{"n": n, "free": False} for n in range(1, 11)], "extensions": two}
    assert "ready" in inspect.signature(ap.more_plan).parameters, "more_plan cannot tell a ready pull request"
    assert ap.more_plan(True, st, True, 5, False, False, True)["reply"] == "resumed"
    assert ap.more_plan(True, st, True, 5, True, False, True)["reply"] == "spent"


def test_a_failed_resume_does_not_hand_a_pull_request_that_had_no_stop_to_a_person(tmp_path, monkeypatch):
    w = ready_world(tmp_path, monkeypatch, runs=5)
    w.ap.set_board("o/r", 8, "pr", extensions=[{"by": "boss", "at": "t", "comment": "u"}])
    w.pr_labels.remove("needs-human")
    inner = w.ap.gh

    def gh(*args, input_text=None):
        if args[:2] == ("issue", "edit") and "autopilot:continue" in args:
            raise RuntimeError("HTTP 502")
        return inner(*args, input_text=input_text)

    monkeypatch.setattr(w.ap, "gh", gh)
    w.calls.clear()
    try:
        w.more("boss", "0")
    except RuntimeError:
        pass
    assert not any("--add-label needs-human" in c for c in w.calls), w.calls
    assert not board(w.fx, 8).get("answered_stop")


def test_the_fix_round_reads_the_hint_of_a_more_with_no_end_before_it():
    from test_autopilot_more import autopilot
    ap = autopilot()
    comments = [
        {"author": {"login": "boss"}, "createdAt": "2026-12-12T10:00:00Z", "body": "an older note"},
        {"author": {"login": "dilux-bot[bot]"}, "createdAt": "2026-12-12T17:30:36Z", "body": "<!-- dx-autopilot-cap --> spent"},
        {"author": {"login": "boss"}, "createdAt": "2026-12-12T17:33:00Z", "body": "/autopilot more\nput the .pot back as main has it"},
    ]
    assert "from_more" in inspect.signature(ap.answers).parameters, "answers cannot read from a /autopilot more"
    got = ap.answers(comments, {"boss"}, ended_only=True, from_more=True)
    assert "put the .pot back" in got and "an older note" not in got, got
    # The Spec's read (no FROM_MORE) still reads nothing with no end.
    assert ap.answers(comments, {"boss"}, ended_only=True) == ""


def test_the_fix_round_asks_for_the_more_hint():
    from pathlib import Path
    wf = (Path(__file__).resolve().parents[2] / ".github/workflows/autopilot.yml").read_text(encoding="utf-8")
    line = next(l for l in wf.splitlines() if "fix-answers.md" in l and "autopilot.py answers" in l)
    assert "FROM_MORE=true" in line, line


def test_the_answers_command_reads_from_more(tmp_path, monkeypatch, capsys):
    from test_autopilot_more import autopilot
    ap = autopilot()
    comments = [
        {"author": {"login": "boss"}, "createdAt": "2026-12-12T10:00:00Z", "body": "an older note"},
        {"author": {"login": "boss"}, "createdAt": "2026-12-12T17:33:00Z", "body": "/autopilot more\nput the .pot back"},
    ]
    (tmp_path / "c.json").write_text(json.dumps(comments), encoding="utf-8")
    (tmp_path / "d.txt").write_text("boss\n", encoding="utf-8")
    monkeypatch.setenv("COMMENTS", str(tmp_path / "c.json"))
    monkeypatch.setenv("DECIDERS", str(tmp_path / "d.txt"))
    monkeypatch.setenv("ENDED_ONLY", "true")
    monkeypatch.setenv("DOCUMENTS", "true")
    monkeypatch.setenv("FROM_MORE", "true")
    assert ap.main(["answers"]) == 0
    out = capsys.readouterr().out
    assert "put the .pot back" in out and "an older note" not in out, out
    monkeypatch.delenv("FROM_MORE")
    assert ap.main(["answers"]) == 0
    assert "put the .pot back" not in capsys.readouterr().out
