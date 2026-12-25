"""#1462 C1, C3: a fix round leaves alone a red check that another open
accepted issue fixes. `red_checks_elsewhere` (pure) matches the check to the
issue, by its exact name or by a file its autopilot pull request changes
named in the check's output; `prompt_fix` says to leave it red and names
#A, the issue's board names #A (receipts.py `board_text`), and
`push_branch` refuses to push a commit to that pull request's files outside
the round's own Spec. With no match, all of it is as before (C3)."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MUTATION = {"check": "tests / mutation", "url": "https://github.com/o/r/actions/runs/9/job/1", "conclusion": "failure", "limit": None, "minutes": 4}
UNIT = {"check": "tests / unit", "url": "https://github.com/o/r/actions/runs/9/job/2", "conclusion": "failure", "limit": None, "minutes": 2}
LOG = ("### tests / mutation (failure, https://github.com/o/r/actions/runs/9/job/1)\n\n"
       "Traceback (most recent call last):\n  File \"scripts/mutate.py\", line 120, in price\nAssertionError: kill map\n\n"
       "### tests / unit (failure, https://github.com/o/r/actions/runs/9/job/2)\n\nFAILED tests/test_header.py::test_title\n")
ISSUES = [{"number": 182, "title": "fix: the mutation job prices a kill map wrong", "body": "The mutation job fails on main."},
          {"number": 90, "title": "docs: a page", "body": "Nothing about checks."}]
PRS = [{"number": 190, "title": "fix: price the kill map once", "body": "Closes #182.", "author": {"login": "app/dilux-bot"},
        "files": [{"path": "scripts/mutate.py"}, {"path": "tests/test_mutate.py"}], "closingIssuesReferences": [{"number": 182}]}]
SPEC = "### Spec: files\n\n- src/header.php\n- tests/test_header.py\n"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(ROOT / "scripts"))
    spec.loader.exec_module(mod)
    return mod


def autopilot():
    return load("autopilot_red_elsewhere", "autopilot.py")


def matcher(ap):
    fn = getattr(ap, "red_checks_elsewhere", None)
    assert fn is not None, "the round has no way to match a red check to the issue that fixes it"
    return fn


def test_c1_the_red_check_is_matched_to_the_issue_that_fixes_it():
    ap = autopilot()
    got = matcher(ap)([MUTATION, UNIT], LOG, ISSUES, PRS)
    assert got == [{"check": "tests / mutation", "issue": 182, "pr": 190, "files": ["scripts/mutate.py", "tests/test_mutate.py"]}]
    # By the check's exact name in the issue alone, with no pull request yet.
    named = [{"number": 200, "title": "fix: `tests / unit` fails on main", "body": ""}]
    assert matcher(ap)([UNIT], "", named, []) == [{"check": "tests / unit", "issue": 200, "pr": None, "files": []}]
    # A name inside another word is not the check's name.
    assert matcher(ap)([UNIT], "", [{"number": 201, "title": "fix: tests / units", "body": ""}], []) == []
    # A longer path that only ends in the file's name is not the file.
    other = "### tests / mutation (failure, u)\n\nFile \"old_scripts/mutate.py\", line 3\n"
    assert matcher(ap)([MUTATION], other, ISSUES, PRS) == []
    # Several issues: the lowest number first.
    two = [dict(ISSUES[0]), {"number": 150, "title": "fix: `tests / mutation`", "body": ""}]
    assert matcher(ap)([MUTATION], LOG, two, PRS)[0]["issue"] == 150


def test_c1_the_prompt_leaves_it_red_and_names_the_issue():
    ap = autopilot()
    found = matcher(ap)([MUTATION, UNIT], LOG, ISSUES, PRS)
    prompt = ap.prompt_fix("o/r", "8", 2, 5, red_checks=[MUTATION, UNIT], elsewhere=found)
    assert "`tests / mutation` is fixed by #182 (pull request #190): leave it red" in prompt
    assert "scripts/mutate.py" in prompt
    # It is no longer among the checks the round fixes first; the other is.
    first = ap.red_checks_note([c for c in [MUTATION, UNIT] if c["check"] != "tests / mutation"])
    assert first and first in prompt and ap.red_checks_note([MUTATION, UNIT]) not in prompt


def loader(ap):
    fn = getattr(ap, "red_checks_elsewhere_load", None)
    assert fn is not None, "the round reads no open issue or pull request that may fix a red check"
    return fn


def test_c1_the_board_names_the_issue():
    rc = load("receipts_red_elsewhere", "receipts.py")
    state = {"red_checks_elsewhere": [{"check": "tests / mutation", "issue": 182, "pr": 190, "files": ["scripts/mutate.py"]}]}
    board = rc.board_text(7, True, None, None, state=state)
    assert "| Red checks fixed elsewhere | `tests / mutation`: #182, pull request #190 |" in board
    assert "Red checks fixed elsewhere" not in rc.board_text(7, True, None, None, state={})


def push(ap, monkeypatch, board, changed, spec=SPEC):
    pushed = []
    monkeypatch.setenv("BRANCH", "fix/7-header")
    monkeypatch.setattr(ap, "adopted_record", lambda comments: None)
    monkeypatch.setattr(ap, "issue_comments", lambda repo, n: [])
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item="issue": (board, True))
    monkeypatch.setattr(ap, "gh", lambda *a, **k: json.dumps({"body": "### Problem\n\nx\n\n" + spec}))
    if changed is not None:  # None: the real git history of the working directory
        monkeypatch.setattr(ap, "branch_changed_files", lambda branch: list(changed), raising=False)
    monkeypatch.setattr(ap, "leave_queue", lambda repo, pr: "")
    monkeypatch.setattr(ap, "api_push", lambda branch: pushed.append(branch) or 0)
    return ap.push_branch("o/r", "8", "7"), pushed


def test_c1_the_round_commits_nothing_to_the_fixing_pull_requests_files(monkeypatch, capsys):
    ap = autopilot()
    board = {"red_checks_elsewhere": [{"check": "tests / mutation", "issue": 182, "pr": 190, "files": ["scripts/mutate.py"]}]}
    rc, pushed = push(ap, monkeypatch, board, ["src/header.php", "scripts/mutate.py"])
    out = capsys.readouterr().out
    assert rc != 0 and pushed == []
    assert "Not pushed:" in out and "#182" in out and "scripts/mutate.py" in out
    # A file the round's own Spec lists is its own to change.
    rc, pushed = push(ap, monkeypatch, board, ["scripts/mutate.py"], spec=SPEC + "- scripts/mutate.py\n")
    assert rc == 0 and pushed == ["fix/7-header"]


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def test_c1_a_merge_of_main_is_not_the_rounds_work(tmp_path, monkeypatch, capsys):
    # On a real history: main changes the fixing pull request's file (#182's
    # fix merged), the round merges main into its branch and commits its
    # own file. Only the round's own file is its work, and the push goes.
    repo = tmp_path / "work"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "t@example.com")
    git(repo, "config", "user.name", "t")
    for f in ("src/header.php", "scripts/mutate.py"):
        (repo / f).parent.mkdir(parents=True, exist_ok=True)
        (repo / f).write_text("a\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    git(repo, "checkout", "-q", "-b", "fix/7-header")
    git(repo, "update-ref", "refs/remotes/origin/fix/7-header", "HEAD")
    git(repo, "checkout", "-q", "main")
    (repo / "scripts/mutate.py").write_text("fixed\n")
    git(repo, "commit", "-qam", "fix(mutate): price a kill map once (#190)")
    git(repo, "checkout", "-q", "fix/7-header")
    git(repo, "merge", "-q", "--no-ff", "-m", "Merge origin/main", "main")
    (repo / "src/header.php").write_text("b\n")
    git(repo, "commit", "-qam", "fix(header): the title (C1)")
    monkeypatch.chdir(repo)
    ap = autopilot()
    assert ap.branch_changed_files("fix/7-header") == ["src/header.php"]
    board = {"red_checks_elsewhere": [{"check": "tests / mutation", "issue": 182, "pr": 190, "files": ["scripts/mutate.py"]}]}
    rc, pushed = push(ap, monkeypatch, board, None)
    assert rc == 0 and pushed == ["fix/7-header"], capsys.readouterr().out
    # The round's own commit to the fixing pull request's file is still refused.
    (repo / "scripts/mutate.py").write_text("mine\n")
    git(repo, "commit", "-qam", "fix(mutate): the round's own way")
    rc, pushed = push(ap, monkeypatch, board, None)
    assert rc != 0 and pushed == [] and "Not pushed:" in capsys.readouterr().out


def test_c1_the_matches_are_read_and_go_on_the_board():
    ap = autopilot()
    written = []

    def read(*args):
        if args[:2] == ("issue", "list"):
            return json.dumps(ISSUES + [{"number": 7, "title": "tests / mutation, its own", "body": ""}])
        stranger = {"number": 191, "title": "tests / unit", "body": "", "author": {"login": "someone"}, "files": [{"path": "tests/test_header.py"}],
                    "closingIssuesReferences": [{"number": 90}]}
        return json.dumps(PRS + [stranger, dict(PRS[0], number=8, closingIssuesReferences=[{"number": 7}])])

    asked = []
    got = loader(ap)("o/r", "7", "8", [MUTATION, UNIT], LOG, read=lambda *a: asked.append(a) or read(*a),
                     write=lambda repo, n, **k: written.append((n, k)))
    assert [m["issue"] for m in got] == [182]
    # The open pull requests are read as every other list of them (#1440), to the engine's cap.
    pr_list = [a for a in asked if a[:2] == ("pr", "list")]
    assert pr_list and pr_list[0][pr_list[0].index("--limit") + 1] == str(ap.OPEN_PRS_CAP)
    assert written == [("7", {"red_checks_elsewhere": got})]


# C3: a red check nothing fixes is handled as today.
def test_c3_no_match_changes_nothing(monkeypatch):
    ap = autopilot()
    assert matcher(ap)([UNIT], LOG, ISSUES, PRS) == []
    assert matcher(ap)([], LOG, ISSUES, PRS) == []
    assert ap.prompt_fix("o/r", "8", 2, 5, red_checks=[UNIT], elsewhere=[]) == ap.prompt_fix("o/r", "8", 2, 5, red_checks=[UNIT])
    rc, pushed = push(ap, monkeypatch, {}, ["src/header.php", "scripts/mutate.py"])
    assert rc == 0 and pushed == ["fix/7-header"]


def test_c3_a_list_that_cannot_be_read_is_a_warning_and_no_match(capsys):
    ap = autopilot()

    def read(*args):
        raise RuntimeError("HTTP 502")

    assert loader(ap)("o/r", "7", "8", [UNIT], LOG, read=read, write=lambda *a, **k: None) == []
    assert "::warning::" in capsys.readouterr().err


def test_c3_no_red_check_reads_nothing_and_clears_the_board():
    ap = autopilot()
    asked, written = [], []
    got = loader(ap)("o/r", "7", "8", [], LOG, read=lambda *a: asked.append(a) or "[]",
                                       write=lambda repo, n, **k: written.append(k))
    assert got == [] and asked == [] and written == [{"red_checks_elsewhere": None}]
