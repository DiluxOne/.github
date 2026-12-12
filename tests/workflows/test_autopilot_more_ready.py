"""#1104: `/autopilot more` on an issue whose autopilot pull request is ready
for review (not a draft). The continue runs a ready pull request only as a
fix round, which it starts from `answered_stop` on its board (#1009): `more`
writes it, with the extension at the cap, and alone below it (a ready pull
request does not continue by itself, unlike a draft)."""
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
