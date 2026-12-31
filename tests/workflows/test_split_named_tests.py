"""#2017: the test files a merged part names for a criterion, on the `Test:`
line of its pull request's checklist, decide whether the split's parent
closes, waits or opens one more part. scripts/split.py's sweep_pass with its
own validation, on a stand-in for GitHub's reader."""
import importlib.util
from urllib.parse import urlsplit

from steps import ROOT

spec = importlib.util.spec_from_file_location("split_2017_line", ROOT / "scripts" / "split.py")
split = importlib.util.module_from_spec(spec)
spec.loader.exec_module(split)

BODY = split.sample_prd(1)
FLOW = "tests/test_flow.py"
A, B = "tests/a.py", "tests/b.py"
CLOSED, EXTRA, WAITS = "closed", "extra part", "waits"


class Reader:
    """depends.py's reader as _validate uses it: the part's merged pull
    request with LINE after `Test:`, its checks green, and ON_MAIN the files
    on the default branch, by their exact path: GitHub answers 404 for any
    other, and 502 for UNREADABLE. `looked_up` is what was asked for."""

    def __init__(self, line, on_main, unreadable):
        self.line, self.on_main, self.unreadable, self.looked_up = line, {FLOW, *on_main}, unreadable, []

    def closing(self, repo, n):
        return [{"number": 7, "merged": True, "sha": "m"}]

    def api(self, path, repo=None, *a):
        if path.endswith("/pulls/7"):
            return {"body": f"- [x] **C1** Given step 1  \n  Test:{self.line}\n", "head": {"sha": "h"}}
        if path.startswith("repos/o/r/contents/"):
            name = urlsplit(path).path.removeprefix("repos/o/r/contents/")
            if name != FLOW:
                self.looked_up.append(name)
            if name == self.unreadable:
                raise RuntimeError(f"gh api {path}: HTTP 502 Bad Gateway")
            if name not in self.on_main:
                raise RuntimeError(f"gh api {path}: HTTP 404 Not Found")
            return {"type": "file"}
        if "/check-runs" in path:
            return {"total_count": 1, "check_runs": [{"status": "completed", "conclusion": "success"}]}
        return {"default_branch": "main"}


def parent(line, on_main=(), unreadable=None):
    """(what the parent does, the files looked up) in one pass of the sweep,
    its only part merged with LINE after `Test:`."""
    rd = Reader(line, on_main, unreadable)
    done = []
    rec = {"parts": [{"part": "P1", "key": "o/r#21", "repo": "o/r", "number": 21, "criteria": ["C1"], "depends_on": [], "state": "open", "cost": 0}],
           "carrier": "o/r#21", "flow_test": FLOW, "extra_parts": 0}
    io = {"read": lambda repo, n: "merged", "cost": lambda repo, n: 0, "validate": split._validate(rd, FLOW),
          "close": lambda: done.append(CLOSED), "create": lambda title, body: done.append(EXTRA) or 30, "link": lambda n: None}
    split.sweep_pass(rec, BODY, io)
    assert len(done) <= 1, done
    return (done or [WAITS])[0], rd.looked_up


def test_two_files_on_main_close_the_parent_with_no_extra_part():
    # C1
    assert parent(f" {A}, {B}", (A, B)) == (CLOSED, [A, B])


def test_one_of_two_files_missing_on_main_opens_one_more_part():
    # C2: whichever of the two it is.
    assert parent(f" {A}, {B}", (A,)) == (EXTRA, [A, B])
    assert parent(f" {A}, {B}", (B,)) == (EXTRA, [A])


def test_one_file_is_met_only_when_it_is_on_main():
    # C3: a path with no extension, a hidden directory and a note after it
    # read as they always did.
    for line, name in ((f" {A}", A), (" tests/run", "tests/run"), (" .github/tests/a.yml", ".github/tests/a.yml"),
                       (f" {A} (one, two.py)", A), (f" {A} the first case, e.g. the 2.0 one, i.e. it", A)):
        assert parent(line, (name,)) == (CLOSED, [name]), line
        assert parent(line) == (EXTRA, [name]), line


def test_a_file_is_looked_up_without_its_backquotes_comma_or_full_stop():
    # C4: one file, then two, whichever of them carries the marks.
    for line in (f" `{A}`", f" {A},", f" {A}.", f" `{A}`,", f" `{A}`.", f" `{A}.`", f" ``{A}``", f" `{A}` (one, two)."):
        assert parent(line, (A,)) == (CLOSED, [A]), line
        assert parent(line) == (EXTRA, [A]), line
    for line in (f" `{A}`, `{B}`", f" `{A}`, `{B}`.", f" {A}, {B}.", f" {A}, `{B}`", f" `{A}, {B}`", f" `{A}`, {B}, `{A}`."):
        assert parent(line, (A, B)) == (CLOSED, [A, B]), line
        assert parent(line, (A,)) == (EXTRA, [A, B]), line


def test_only_the_marks_around_a_file_are_removed():
    # C4: a path that starts with a full stop keeps it, a second file with
    # no directory counts, and a word of marks alone names no file.
    assert parent(" `.github/tests/a.yml`.", (".github/tests/a.yml",)) == (CLOSED, [".github/tests/a.yml"])
    assert parent(f" {A}, `conftest.py`.", (A,)) == (EXTRA, [A, "conftest.py"])
    assert parent(" `.`") == (EXTRA, [])


def test_an_abbreviation_after_a_file_is_a_note_s_word():
    # C4: without its last full stop, "e.g." would read as a file.
    for note in ("e.g. the 2.0 case", "i.e. the first", "etc."):
        assert parent(f" `{A}`, {note}", (A,)) == (CLOSED, [A]), note


def test_a_line_with_no_file_is_not_met():
    # C5: nothing is looked up, on this line or the next.
    for line in ("", "  ", " (to be written, later)"):
        assert parent(line, (A,)) == (EXTRA, []), line


def test_two_files_and_one_github_cannot_be_asked_for_wait():
    # C6: whichever of the two it is, and with marks around it.
    for line in (f" {A}, {B}", f" `{A}`, `{B}`."):
        assert parent(line, (A, B), unreadable=B) == (WAITS, [A, B]), line
        assert parent(line, (A, B), unreadable=A) == (WAITS, [A]), line
