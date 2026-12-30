"""#1770: a ready autopilot pull request that nothing will move (it waits on
a person, `needs-human`, or an open issue blocks its issue) lets go of the
engine's core and keeps its branch, so an accepted issue that waited only
for it starts. Runs `autopilot.py core-wait`, what the sweep asks for each
issue that waits for the core, with GitHub stood in: it prints the pull
request the issue still waits for, or nothing when it starts."""
import importlib.util
import inspect
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SHARED = ".github/workflows/autopilot.yml"
READY, ISSUE, WAITER = 1753, 1738, 1745


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_core_ready", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def ready(labels=("autopilot",), number=READY, issue=ISSUE, draft=False):
    out = {"number": number, "isDraft": draft, "files": [{"path": SHARED}], "author": {"login": "app/dilux-bot"},
           "closingIssuesReferences": [{"number": issue}]}
    if labels is not None:
        out["labels"] = [{"name": l} for l in labels]
    return out


class World:
    """GitHub as the sweep reads it: the open pull requests, the blockers of
    each issue (a RuntimeError is raised) and each issue's board."""

    def __init__(self, monkeypatch, capsys, tmp_path, prs, blocked=None):
        self.ap, self.capsys = autopilot(), capsys
        self.prs, self.blocked = prs, blocked or {}
        self.boards, self.written, self.calls = {}, [], []
        body = tmp_path / "body.md"
        body.write_text(f"### Spec: files\n\n{SHARED}\n", encoding="utf-8")
        monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
        monkeypatch.setenv("BODY", str(body))
        for name in ("PR", "FILES", "NUMBER", "GITHUB_OUTPUT"):
            monkeypatch.delenv(name, raising=False)
        self.setenv = monkeypatch.setenv
        monkeypatch.setattr(self.ap.org, "core_of", lambda *a, **k: [SHARED])
        for name in ("gh", "blockers", "board_state", "set_board"):
            monkeypatch.setattr(self.ap, name, getattr(self, "_" + name))
        monkeypatch.setattr(self.ap, "policy_lane_labels", lambda *a, **k: [])

    def _gh(self, *args, **kw):
        self.calls.append(args[:2])
        if args[:2] == ("pr", "list"):
            asked = args[args.index("--json") + 1].split(",")
            return json.dumps([{k: v for k, v in p.items() if k in asked} for p in self.prs])
        assert args[:2] == ("issue", "view"), args
        return json.dumps({"state": "OPEN", "labels": [{"name": "accepted"}], "body": ""})

    def _blockers(self, repo, number):
        got = self.blocked.get(int(number), [])
        if isinstance(got, Exception):
            raise got
        return got

    def _board_state(self, repo, number, item="issue"):
        return dict(self.boards.get(int(number), {})), True

    def _set_board(self, repo, number, item="issue", body=None, **keys):
        self.written.append((int(number), keys))
        self.boards.setdefault(int(number), {}).update(keys)

    def waits_for(self, number=WAITER):
        """(the pull request NUMBER waits for or "" when it starts, the log)."""
        self.setenv("NUMBER", str(number))
        self.capsys.readouterr()
        assert self.ap.main(["core-wait"]) == 0
        got = self.capsys.readouterr()
        return got.out.strip(), got.err


def test_c1_a_ready_one_with_needs_human_lets_the_waiter_start(monkeypatch, capsys, tmp_path):
    w = World(monkeypatch, capsys, tmp_path, [ready(["autopilot", "needs-human"])])
    busy, log = w.waits_for()
    assert busy == ""
    assert f"o/r#{READY}: its ready pull request lets go of the core (needs-human); its branch is kept." in log
    # It is only read: not closed, not turned into a draft, not edited.
    assert set(w.calls) <= {("pr", "list"), ("issue", "view")}
    # The rule itself: its own labels, never a draft's.
    rule = w.ap.core_can_move
    assert "pr_labels" in inspect.signature(rule).parameters, "the rule reads no label of the pull request"
    assert rule(False, [], [], [], pr_labels=["autopilot", "needs-human"]) is False
    assert rule(False, [], [], [], pr_labels=["autopilot"]) is True


def blocker(ref, why="open", name=None):
    """One entry of `blockers()` (depends.py `entries`)."""
    return {"ref": ref, "why": why, "name": name or ref.replace("o/r", "")}


def test_c2_a_ready_one_whose_issue_an_open_issue_blocks_lets_the_waiter_start(monkeypatch, capsys, tmp_path):
    w = World(monkeypatch, capsys, tmp_path, [ready()], {ISSUE: [blocker("o/r#1742")]})
    busy, log = w.waits_for()
    assert busy == "", log
    said = f"o/r#{READY}: its ready pull request lets go of the core (#{ISSUE} is blocked by an open issue #1742); its branch is kept."
    assert said in log
    # On its issue's board once; every sweep that finds it so says it.
    assert w.written == [(ISSUE, {"core_released": True})]
    busy, log = w.waits_for()
    assert busy == "" and said in log and len(w.written) == 1
    assert set(w.calls) <= {("pr", "list"), ("issue", "view")}
    assert w.ap.core_can_move(False, [], [], [5], pr_labels=[]) is False


def test_c2_a_private_blocker_is_never_named_in_the_log(monkeypatch, capsys, tmp_path):
    private = "an issue in a private repository"
    w = World(monkeypatch, capsys, tmp_path, [ready()], {ISSUE: [blocker("o/hidden#9", name=private)]})
    busy, log = w.waits_for()
    assert busy == "" and private in log and "hidden" not in log, log


def test_c3_a_ready_one_with_neither_holds_its_parts(monkeypatch, capsys, tmp_path):
    w = World(monkeypatch, capsys, tmp_path, [ready()])
    busy, log = w.waits_for()
    assert busy == str(READY) and w.written == [] and "lets go" not in log, log


def test_c3_a_blocker_that_is_no_open_issue_does_not_let_it_go(monkeypatch, capsys, tmp_path):
    # `blockers()` lists what is not done, closed issues too: one closed as
    # not planned, one whose change waits for its merge or its release, a
    # relation changed since it was accepted. None is an open issue.
    for why in ("not planned", "pull request", "release", "changed"):
        w = World(monkeypatch, capsys, tmp_path, [ready()], {ISSUE: [blocker("o/r#1742", why)]})
        busy, log = w.waits_for()
        assert busy == str(READY) and w.written == [] and "lets go" not in log, (why, log)
    # A reopened one is open again ("reverted", depends.py `judge`).
    w = World(monkeypatch, capsys, tmp_path, [ready()], {ISSUE: [blocker("o/r#1742", "not planned"), blocker("o/r#1743", "reverted")]})
    busy, log = w.waits_for()
    assert busy == "" and "#1743" in log and "#1742" not in log, log


def test_c4_labels_or_blockers_that_cannot_be_read_keep_it_holding(monkeypatch, capsys, tmp_path):
    unread = blocker("o/r#1742", "unreadable")
    for what, pr, blocked in (("labels", ready(labels=None), []), ("blockers", ready(), RuntimeError("HTTP 502")),
                              ("one blocker", ready(), [unread]), ("both", ready(labels=None), OSError("no network"))):
        w = World(monkeypatch, capsys, tmp_path, [pr], {ISSUE: blocked})
        busy, log = w.waits_for()
        assert busy == str(READY) and w.written == [] and "lets go" not in log, (what, log)
        # The log says a blocker could not be read, so the wait is explained.
        assert what == "labels" or f"::warning::o/r#{READY}: what blocks #{ISSUE} could not be read" in log, (what, log)
    w = World(monkeypatch, capsys, tmp_path, [ready()])
    assert w.ap.core_can_move(False, None, [], None, pr_labels=None) is True


def test_c4_a_board_that_cannot_be_written_keeps_it_holding(monkeypatch, capsys, tmp_path):
    w = World(monkeypatch, capsys, tmp_path, [ready()], {ISSUE: [blocker("o/r#1742")]})

    def refuse(*args, **keys):
        raise RuntimeError("HTTP 403")

    monkeypatch.setattr(w.ap, "set_board", refuse)
    busy, log = w.waits_for()
    assert busy == str(READY) and "lets go" not in log and "::warning::" in log, log


def test_c5_once_its_label_and_blocker_are_gone_it_holds_again(monkeypatch, capsys, tmp_path):
    started = 1760  # a draft that started while it let go, of issue 1750
    w = World(monkeypatch, capsys, tmp_path, [ready(["autopilot", "needs-human"])], {ISSUE: [blocker("o/r#1742")]})
    assert w.waits_for()[0] == ""
    # The label comes off, the blocker is still open: it lets go still.
    w.prs = [ready()]
    assert w.waits_for()[0] == "" and w.boards[ISSUE] == {"core_released": True}
    # Its blocker closes too: it holds, and an issue that has not started waits.
    w.blocked = {}
    busy, log = w.waits_for()
    assert busy == str(READY) and "lets go" not in log, log
    # What started meanwhile goes on: its own draft does not wait for it.
    w.prs = [ready(), ready(number=started, issue=1750, draft=True)]
    assert w.waits_for(1750)[0] == ""
    # Nor is it written again.
    assert w.written == [(ISSUE, {"core_released": True})]


def test_c5_needs_human_off_it_holds_again_in_its_old_place(monkeypatch, capsys, tmp_path):
    w = World(monkeypatch, capsys, tmp_path, [ready(["autopilot", "needs-human"])])
    assert w.waits_for()[0] == ""
    w.prs = [ready()]
    # Nothing was written while it waited on a person (#1486 C2).
    assert w.waits_for()[0] == str(READY) and w.written == []
