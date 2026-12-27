"""#1738: a `Merge verdict` that refuses for what a fix round can fix asks.

merge-verdict.yml's engine rule can fail the verdict of an autopilot's pull
request of this repository with a refusal a round fixes (fixable_refusal:
"widening not asked: ...", "evidence missing: ..."). Its job `asks`, after
the job that holds dilux-gate's key, runs `scripts/autopilot.py verdict-ask`:
the board says what was refused, a fix round is asked for once per head
while rounds are left (refusal_fix_apply), and with the rounds spent the
issue asks in words (widening_stop_apply, evidence_stop_apply). A head that
moved, or a pull request that is not the bot's own autopilot one, asks
nothing.

The writes are faked: gh, the board and the stop's record are kept in
memory, never sent to GitHub."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

spec = importlib.util.spec_from_file_location("autopilot_1738", ROOT / "scripts" / "autopilot.py")
ap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ap)

REPO = "DiluxOne/.github"
PR, ISSUE = 1700, 1699
HEAD = "f3d59fa0" + "0" * 32
WIDENING = ("widening not asked: Widens: .github/workflows/x.yml: job a gets issues: write it did not have; "
            "Widens: a search without its filter")
EVIDENCE = "evidence missing: The second review, by another model, blocks: the test does not reach the code it names"


class Fake:
    """The pull request, its issue's labels and its board, in memory."""

    def __init__(self, monkeypatch, board=None, head=HEAD, author="dilux-bot[bot]", labels=("autopilot",), draft=False, cap=3):
        self.board = dict(board or {})
        self.calls = []
        self.stops = []
        self.info = {"headRefOid": head, "isDraft": draft, "author": {"login": author},
                     "labels": [{"name": n} for n in labels], "closingIssuesReferences": [{"number": ISSUE}]}
        monkeypatch.setattr(ap, "gh", self.gh)
        monkeypatch.setattr(ap, "set_board", self.set_board)
        monkeypatch.setattr(ap, "pr_json", lambda repo, pr, fields: dict(self.info))
        monkeypatch.setattr(ap, "board_state", lambda repo, n, item="issue": (dict(self.board), True))
        monkeypatch.setattr(ap, "board_rounds_cap", lambda: cap)
        monkeypatch.setattr(ap, "record_stop", lambda repo, pr, kind, head="", refusal="": self.record(kind))

    def gh(self, *args, **kw):
        self.calls.append(args)
        if args[:2] == ("issue", "view"):
            return "[]"
        return ""

    def set_board(self, repo, number, item="issue", body=None, **keys):
        for k, v in keys.items():
            if v is None:
                self.board.pop(k, None)
            else:
                self.board[k] = v

    def record(self, kind):
        self.stops.append(kind)
        self.set_board(REPO, PR, "pr", stop_kind=kind, stop_head=self.info["headRefOid"])

    def ask(self, head=HEAD, why=WIDENING):
        fn = getattr(ap, "verdict_ask", None)
        assert fn is not None, "autopilot.py has no verdict_ask (#1738)"
        return fn(REPO, PR, head, why)

    def continues(self):
        return [c for c in self.calls if c[:2] == ("issue", "edit") and "autopilot:continue" in c]

    def comments(self):
        return [c for c in self.calls if c[:2] == ("issue", "comment")]


def test_c1_a_widening_refused_asks_one_round_with_its_reason_once_per_head(monkeypatch):
    fake = Fake(monkeypatch, board={"rounds": 1})
    got, _ = fake.ask()
    assert got == "asked", got
    assert len(fake.continues()) == 1, fake.calls
    assert fake.board["refusal_fix_head"] == HEAD and fake.board["refusal_fix_kind"] == "widening", fake.board
    assert fake.board["refusal_fix_why"].startswith("widening not asked: "), fake.board
    # The board says what the verdict refused.
    assert fake.board["verdict_refused_head"] == HEAD, fake.board
    assert fake.board["verdict_refused_why"].startswith("widening not asked: "), fake.board
    assert not fake.comments() and not fake.stops, fake.calls
    # A second run at the same head asks for none.
    fake.calls.clear()
    again, _ = fake.ask()
    assert again in ("asked", ""), again
    assert not fake.continues() and not fake.comments() and not fake.stops, fake.calls


def test_c1_the_command_exits_zero_and_reads_its_input_from_the_environment(monkeypatch):
    fake = Fake(monkeypatch, board={"rounds": 0})
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("PR", str(PR))
    monkeypatch.setenv("HEAD", HEAD)
    monkeypatch.setenv("WHY", WIDENING)
    assert ap.main(["verdict-ask"]) == 0
    assert len(fake.continues()) == 1, fake.calls


def test_c1_the_board_shows_what_the_verdict_refused_at_its_head_only(monkeypatch):
    waiting = importlib.util.spec_from_file_location("waiting_1738", ROOT / "scripts" / "waiting.py")
    w = importlib.util.module_from_spec(waiting)
    waiting.loader.exec_module(w)
    board = {"verdict_refused_head": HEAD, "verdict_refused_why": WIDENING}
    monkeypatch.setattr(w, "board_of", lambda item, read_all=None: (dict(board), True))
    item = {"commits": {"nodes": [{"commit": {"oid": HEAD}}]}, "url": "https://github.com/DiluxOne/.github/pull/1700"}
    assert hasattr(w, "verdict_refused_note"), "waiting.py has no verdict_refused_note (#1738)"
    note = w.verdict_refused_note(item)
    assert "Merge verdict" in note and "widening not asked" in note, note
    item["commits"]["nodes"][0]["commit"]["oid"] = "1" * 40
    assert w.verdict_refused_note(item) == ""


def test_c2_with_the_rounds_spent_its_issue_asks_in_words_and_nobody_to_merge(monkeypatch):
    fake = Fake(monkeypatch, board={"rounds": 3}, cap=3)
    got, _ = fake.ask()
    assert got == "stopped", got
    assert not fake.continues(), fake.calls
    comments = fake.comments()
    assert len(comments) == 1 and str(ISSUE) in comments[0], fake.calls
    body = comments[0][comments[0].index("--body") + 1]
    assert body.count("wanted for this issue? Answer yes or no here.") == 2, body
    assert "a search without its filter" in body, body
    assert "merge" not in body.lower().replace("does not merge", ""), body
    assert fake.stops == ["g7"], fake.stops
    assert any(c[:2] == ("pr", "edit") and "needs-human" in c for c in fake.calls), fake.calls
    assert fake.board["verdict_refused_head"] == HEAD, fake.board
    # The stop is written once at a head.
    fake.calls.clear()
    again, _ = fake.ask()
    assert again == "" and not fake.comments() and fake.stops == ["g7"], fake.calls


def test_c2_the_round_that_ran_at_this_head_with_rounds_left_stops_nothing(monkeypatch):
    fake = Fake(monkeypatch, board={"rounds": 2, "refusal_fix_head": HEAD, "refusal_fix_rounds": 1}, cap=3)
    got, _ = fake.ask()
    assert got == "" and not fake.comments() and not fake.continues() and not fake.stops, fake.calls


def test_c3_a_blocking_second_review_asks_one_round_with_its_summary(monkeypatch):
    fake = Fake(monkeypatch, board={"rounds": 0})
    got, _ = fake.ask(why=EVIDENCE)
    assert got == "asked", got
    assert len(fake.continues()) == 1, fake.calls
    assert fake.board["refusal_fix_kind"] == "evidence", fake.board
    assert "the test does not reach the code it names" in fake.board["refusal_fix_why"], fake.board
    assert "the test does not reach the code it names" in fake.board["verdict_refused_why"], fake.board
    fake.calls.clear()
    fake.ask(why=EVIDENCE)
    assert not fake.continues() and not fake.comments(), fake.calls


def test_c4_a_head_that_moved_or_a_pull_request_not_the_autopilots_asks_nothing(monkeypatch):
    cases = (dict(head="2" * 40), dict(author="someone"), dict(labels=()), dict(draft=True))
    for case in cases:
        fake = Fake(monkeypatch, board={"rounds": 0}, **case)
        got, said = fake.ask()
        assert got == "", (case, got)
        assert not fake.calls and not fake.stops and not fake.board.get("verdict_refused_head"), (case, fake.calls, fake.board)
    # The same with the rounds spent: no stop either.
    fake = Fake(monkeypatch, board={"rounds": 3}, head="2" * 40, cap=3)
    assert fake.ask()[0] == "" and not fake.calls and not fake.stops


def test_c4_a_refusal_no_round_fixes_asks_nothing(monkeypatch):
    # #1738: only the two refusals of main's rule the issue names; G7's own
    # (a description that does not match, a criterion unmet) are auto-merge.yml's.
    for why in ("a required check is red: Lint", "accept asked: x", "second review missing", "",
                "the description does not match the code"):
        fake = Fake(monkeypatch, board={"rounds": 0})
        assert fake.ask(why=why)[0] == "", why
        assert not fake.calls and fake.board == {"rounds": 0}, (why, fake.calls)


def test_c5_no_job_that_holds_dilux_gates_key_holds_a_token_that_writes(monkeypatch):
    import yaml

    wf = yaml.safe_load((ROOT / ".github/workflows/merge-verdict.yml").read_text(encoding="utf-8"))
    jobs = wf["jobs"]
    writes = lambda job: [s for s in job.get("steps") or [] if "create-github-app-token" in str(s.get("uses") or "")
                          and any(k.startswith("permission-") and v == "write" and k != "permission-checks"
                                  for k, v in (s.get("with") or {}).items())]
    keyed = [k for k, j in jobs.items() if "DX_GATE_" in yaml.safe_dump(j)]
    assert keyed == ["verdict"], keyed
    for name in keyed:
        job = jobs[name]
        assert set((job.get("permissions") or {}).values()) <= {"read"}, job.get("permissions")
        assert not writes(job), name
    # The job that asks writes with dilux-bot's token of its own, after the
    # key's job, with no environment and a GITHUB_TOKEN that only reads.
    asks = jobs.get("asks")
    assert asks is not None, "merge-verdict.yml has no job `asks` (#1738)"
    assert asks.get("needs") in ("verdict", ["verdict"]), asks.get("needs")
    assert "environment" not in asks, asks.get("environment")
    assert asks.get("permissions") == {"contents": "read"}, asks.get("permissions")
    tokens = writes(asks)
    assert len(tokens) == 1 and tokens[0]["with"]["private-key"] == "${{ secrets.DILUX_BOT_PRIVATE_KEY }}", tokens
    assert {k for k, v in tokens[0]["with"].items() if k.startswith("permission-")} == {"permission-issues", "permission-pull-requests"}
    assert "needs.verdict.outputs.state == 'failure'" in asks["if"] and "needs.verdict.outputs.pr" in asks["if"], asks["if"]
    for step in asks["steps"]:
        if str(step.get("uses") or "").startswith("actions/checkout"):
            assert step["with"]["ref"] == "${{ github.event.repository.default_branch }}" and step["with"]["persist-credentials"] is False
        run = str(step.get("run") or "")
        assert "${{" not in run, step
    run = [s for s in asks["steps"] if s.get("run")]
    assert run and "autopilot.py verdict-ask" in run[-1]["run"] and set(run[-1]["env"]) >= {"PR", "HEAD", "WHY", "GH_TOKEN"}, run
    # The key's job gives what was refused, from main's own steps.
    outs = jobs["verdict"].get("outputs") or {}
    assert {"pr", "head", "issue", "state", "why"} <= set(outs), outs
    assert all("steps." in str(v) for v in outs.values()), outs
