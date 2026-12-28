"""#1642: `/autopilot more` on an issue whose autopilot pull request spent its
fix rounds (`autopilot-rounds`, the board's `rounds`). A decider's command
gives it one more round, with the rest of the comment as its hint, as an
extension (at most MAX_EXTENSIONS, shared with the runs); anyone else changes
nothing; and the stop at the rounds cap names the command while extensions
are left."""
import inspect

from test_autopilot_more import ISSUE_URL, World, autopilot, board
from test_autopilot_more_ready import continues, ready_world


def rounds_cap(ap):
    return int(ap.autonomy.policy_in_force().get("autopilot-rounds", 3))


def spent_world(tmp_path, monkeypatch, extensions=()):
    """Ready #8, below its runs cap (3 of 5), its rounds spent, needs-human on it."""
    w = ready_world(tmp_path, monkeypatch, runs=3)
    state = {"rounds": rounds_cap(w.ap)}
    if extensions:
        state["extensions"] = list(extensions)
    w.ap.set_board("o/r", 8, "pr", **state)
    w.calls.clear()
    return w


def test_c1_a_decider_gives_a_spent_pull_request_one_round_that_reads_the_hint(tmp_path, monkeypatch):
    w = spent_world(tmp_path, monkeypatch)
    assert w.more("boss", "0", "/autopilot more\nTry X.") == 0
    st = board(w.fx, 8)
    assert len(st.get("extensions") or []) == 1, f"no extension recorded: {st}"
    assert st["extensions"][0]["by"] == "boss"
    assert st.get("answered_stop"), f"no answered_stop on the board: {st}"
    assert "api -X DELETE repos/o/r/issues/8/labels/needs-human" in w.calls and "needs-human" not in w.pr_labels
    assert continues(w), w.calls
    [reply] = w.replies()
    assert "one more round" in reply and "extension 1 of 2" in reply, reply
    # The round's fix prompt reads the hint, after the rounds stop.
    ap = w.ap
    comments = [
        {"author": {"login": "boss"}, "createdAt": "2026-12-12T10:00:00Z", "body": "an older note"},
        {"author": {"login": "dilux-bot[bot]"}, "createdAt": "2026-12-12T17:30:36Z", "body": ap.rounds_spent(rounds_cap(ap))},
        {"author": {"login": "boss"}, "createdAt": "2026-12-12T17:33:00Z", "body": "/autopilot more\nTry X."},
    ]
    got = ap.answers(comments, {"boss"}, ended_only=True, from_more=True)
    assert got == "boss: Try X.", got


def test_c1_the_planner_treats_spent_rounds_like_the_runs_cap():
    ap = autopilot()
    st = {"runs": [{"n": n, "free": False} for n in range(1, 4)], "rounds": 5}
    assert "rounds_out" in inspect.signature(ap.more_plan).parameters, "more_plan cannot tell spent rounds"
    plan = ap.more_plan(True, st, True, 5, False, False, True, rounds_out=True)
    assert plan["go"] is True and plan["reply"] == "round", plan
    # Below both caps, a ready pull request still resumes (#1104).
    assert ap.more_plan(True, st, True, 5, False, False, True, rounds_out=False)["reply"] == "resumed"


TWO = [{"by": "boss", "at": "2026-12-12T17:33:15Z", "comment": "u"}] * 2


def test_c2_after_all_its_extensions_no_round_starts_and_the_reply_says_so(tmp_path, monkeypatch):
    w = spent_world(tmp_path, monkeypatch, extensions=TWO)
    before = board(w.fx, 8)
    assert w.more("boss", "0", "/autopilot more\nTry X.") == 0
    st = board(w.fx, 8)
    assert st == before and not st.get("answered_stop"), st
    assert not continues(w), w.calls
    assert "needs-human" in w.pr_labels
    assert not any("labels/needs-human" in c for c in w.calls), w.calls
    [reply] = w.replies()
    assert "already had its 2 extensions" in reply and "no more runs or rounds" in reply, reply


def test_c3_someone_who_does_not_decide_changes_nothing(tmp_path, monkeypatch):
    w = spent_world(tmp_path, monkeypatch)
    before = board(w.fx, 8)
    assert w.more("fork-dev", "1", "/autopilot more\nTry X.") == 0
    assert board(w.fx, 8) == before
    assert not continues(w) and "needs-human" in w.pr_labels
    assert not any("--add-label" in c or "--remove-label" in c or "labels/needs-human" in c for c in w.calls), w.calls
    assert not any(c.startswith(("pr edit", "pr comment")) for c in w.calls), w.calls
    [reply] = w.replies()
    assert "<!-- dx-autopilot-more-refused -->" in reply and "more runs or rounds" in reply and ISSUE_URL in reply, reply
    # Once answered, a repeat gets nothing at all.
    w.comments.append({"author": {"login": "dilux-bot[bot]"}, "createdAt": "2026-12-12T17:34:00Z",
                       "body": w.ap.more_reply("refused", ISSUE_URL)})
    w.calls.clear()
    assert w.more("fork-dev", "1", "/autopilot more\nTry X.") == 0
    assert board(w.fx, 8) == before and not w.replies() and not continues(w), w.calls


def test_c4_the_rounds_stop_names_the_command_while_extensions_are_left():
    ap = autopilot()
    assert "more" in inspect.signature(ap.rounds_spent).parameters, "rounds_spent cannot tell extensions left"
    assert "/autopilot more" in ap.rounds_spent(5) and "/autopilot more" in ap.rounds_spent(5, True)
    assert "/autopilot more" not in ap.rounds_spent(5, more=False)
    assert "/autopilot more" not in ap.rounds_spent(5, True, more=False)
    # Taking it over stays a way past it, either way.
    assert "take the pull request over" in ap.rounds_spent(5, more=False)


def test_c4_the_rounds_spent_command_reads_the_extensions_left(tmp_path, monkeypatch, capsys):
    w = World(tmp_path, monkeypatch, runs=3)
    monkeypatch.setenv("MAX", "5")
    monkeypatch.setenv("PR", "8")
    assert w.ap.main(["rounds-spent"]) == 0
    assert "/autopilot more" in capsys.readouterr().out
    w.ap.set_board("o/r", 8, "pr", extensions=TWO)
    assert w.ap.main(["rounds-spent"]) == 0
    assert "/autopilot more" not in capsys.readouterr().out


def test_c4_the_workflow_passes_the_pull_request_and_its_next_step_names_the_command():
    from test_autopilot_more import ROOT
    text = (ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8")
    line = next(l for l in text.splitlines() if "autopilot.py rounds-spent" in l)
    assert 'PR="$PR"' in line, line
    nxt = next(l for l in text.splitlines() if "fix rounds are spent" in l and "no_round" in l)
    assert "/autopilot more" in nxt, nxt


def test_c4_the_board_names_the_command():
    import importlib.util
    from test_autopilot_more import ROOT
    spec = importlib.util.spec_from_file_location("waiting_more", ROOT / "scripts/waiting.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    action = mod.ACTIONS[mod.ROUNDS_SPENT]
    assert "/autopilot more" in action and "take it over" in action, action
