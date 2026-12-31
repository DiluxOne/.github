"""#1883 C4 (P4 of #1361): a false assumption of the PRD that changes what was
asked stops the Spec and asks the maintainer, with its evidence, before any
code; one that changes only how goes on, written as the decision. And the
whole flow across the parts, in one repository: a fact refused (P1), a file
that writes the value and the revert answer (P2), a caller left out of the
impact map (P3), the assumption (P4), then main moving under a fact."""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PRD = """### Problem

The limit takes any number: `save_limit()` in `app/store.py` writes it. Each save is logged already, as the other screens' saves are.

### Scope

- The limit is ten at most, and its save is logged as today.

### Out of scope

- The rest.

### Acceptance criteria

- C1: Given a limit over ten, when it is saved, then it is refused.

### Criticality

Normal
"""
FILES = {
    "app/store.py": "def save_limit(value):\n    set_option('limit', value)\n",
    "app/screen.py": "from app.store import save_limit\n\n\ndef submit(form):\n    save_limit(form['limit'])\n",
    "app/log.py": "EVENTS = ('login', 'logout')\n",
    "cli/load.py": "import sys\n\nset_option('limit', sys.argv[1])\n",
    "docs/guide.md": "The limit.\n",
}
SAVE = "- FACT-01 quote supports: C1\n  file: app/store.py\n  line: 1\n  text: `def save_limit(value):`\n"
WRITERS = "- FACT-02 writers supports: C1\n  search: `set_option('limit'`\n  in: app/{}\n  files: app/store.py{}\n"
ALL_WRITERS = WRITERS.format(", cli/", ", cli/load.py")
EVENTS = "- FACT-03 quote supports: C1\n  file: app/log.py\n  line: 1\n  text: `EVENTS = ('login', 'logout')`\n"
FACTS = SAVE + ALL_WRITERS + EVENTS
BESIDE = "\nwrites: FACT-02\nrevert: no\n"
FALSE = "\n- ASSUME-01 false supports: PRD\n  text: `each save is logged already`\n"
SHOWN = "shown by: FACT-03\n"
WHAT = FALSE + "changes: what\n" + SHOWN
DECIDED = "the save logs nothing, because no event for one exists"
HOW = FALSE + "changes: how\n" + SHOWN + f"decided: {DECIDED}\n"
UNCHANGED = "### Spec: impact\n\n- app/screen.py: unchanged, it calls it the same way.\n"


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_") + "_1883", ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


facts, ap = load("spec-facts"), load("autopilot")


def needs(mod, *names):
    """The code as it was fails here on an assertion, not on an error."""
    for name in names:
        assert hasattr(mod, name), f"{name} exists"


def git(cwd, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    return subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True).stdout.strip()


def commit(root, path, text, subject="chore: change"):
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text(text, encoding="utf-8")
    git(root, "add", path)
    git(root, "commit", "-qm", subject)
    return git(root, "rev-parse", "HEAD")


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    """The repository, committed, at its top, with a git identity for the
    engine's own merge and its inputs' directory ignored, as the runner has."""
    root = tmp_path / "repo"
    for path, text in FILES.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")
    git(root, "init", "-q", "-b", "main")
    for key, value in (("user.name", "t"), ("user.email", "t@example.com"), ("commit.gpgsign", "false")):
        git(root, "config", key, value)
    (root / ".git" / "info" / "exclude").write_text("/.dx-io/\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "chore: base")
    (root / ".dx-io").mkdir()
    monkeypatch.chdir(root)
    return root


def spec_text(section, rest=UNCHANGED):
    return ("### Spec: approach\n\nRefuse it.\n\n### Spec: files\n\n- app/store.py\n- cli/load.py\n\n"
            f"### Spec: tests\n\n- C1 → tests/test_limit.py\n\n### Spec: facts\n\n{section}\n{rest}")


@pytest.fixture()
def helper(repo):
    """The `spec` helper as the agent runs it, with what prep leaves it:
    its exit code and what it says; `box`, what it queued."""
    d = repo / ".dx-io"
    (d / "g3.json").write_text(json.dumps({"type": "Bug", "kind": "", "prd": PRD}), encoding="utf-8")
    assert "app/screen.py" in ap.spec_prd_impact(PRD, "", "o/r", str(d)), "the map finds the caller"

    def spec(section, rest=UNCHANGED):
        (d / "draft-spec.md").write_text(spec_text(section, rest), encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ap.agent_helper(["spec", str(d / "draft-spec.md")], str(d))
        return code, out.getvalue()
    spec.box = lambda: ap.read_outbox(str(d / "outbox.jsonl"))[0]
    return spec


def codes(section):
    """The codes and IDs of what the check refuses, at the HEAD."""
    got = facts.check(spec_text(section), ".", git(".", "rev-parse", "HEAD"))
    return [(e["code"], e["id"]) for e in got["errors"] if e["code"] != "A-FALSE"]


def draft_of(section):
    return ap.draft("7", "Bug", "The limit takes any number", PRD + "\n" + spec_text(section))


# --- The flow, from a false fact to a kept Spec --------------------------------

def test_c4_the_whole_flow_from_a_false_fact_to_the_draft(helper):
    code, said = helper(FACTS.replace("def save_limit(value)", "def store_limit(value)") + BESIDE)
    assert code == 1 and "FACT-01: E-NO-TEXT: " in said and helper.box() == [], said
    code, said = helper(SAVE + WRITERS.format("", "") + EVENTS + "\nwrites: FACT-02\n")
    assert code == 1 and "FACT-02: writer-missing: " in said and "cli/load.py" in said and "revert-missing" in said, said
    code, said = helper(FACTS + BESIDE, rest="")
    assert code == 1 and "app/screen.py" in said and helper.box() == [], said
    code, said = helper(FACTS + BESIDE + HOW)
    assert code == 0 and [i["kind"] for i in helper.box()] == ["spec"], said
    log = ap.decision_log(ap.draft("7", "Bug", "The limit takes any number", PRD + "\n" + helper.box()[0]["text"])["body"])
    assert [DECIDED in line for _, line in log] == [True], log


# --- C4: it changes what was asked ---------------------------------------------

def test_c4_one_that_changes_what_was_asked_leaves_only_a_stop_with_the_evidence(helper):
    code, said = helper(FACTS + BESIDE + WHAT)
    box = helper.box()
    assert [i["kind"] for i in box] == ["stop"], said
    assert code == 0 and "End now" in said, said
    text = box[0]["text"]
    for part in ("ASSUME-01", "each save is logged already", "FACT-03", "EVENTS = ('login', 'logout')", "app/log.py:1", "?"):
        assert part in text, (part, text)
    assert "FACT-01" not in text, "only the facts that show it"
    assert ap.threats_left(str(Path(".dx-io"))) is False, "nothing more is queued at the end"


def test_c4_it_is_asked_before_the_threats_and_the_impact(helper):
    code, said = helper(FACTS + BESIDE + WHAT, rest="### Spec: architecture\n\nThe password's screen.\n")
    assert [i["kind"] for i in helper.box()] == ["stop"], said


def test_c4_evidence_that_does_not_hold_is_corrected_before_anybody_is_asked(helper):
    code, said = helper(FACTS.replace("'logout'", "'saved'") + BESIDE + WHAT)
    assert code == 1 and "FACT-03: E-NO-TEXT: " in said and helper.box() == [], said


def test_c4_the_stop_says_where_the_checker_found_it_and_carries_no_markup(repo):
    needs(facts, "premise_stop")
    commit(repo, "app/log.py", "# @someone\nEVENTS = ('login', 'logout')\n")
    section = (SAVE + ALL_WRITERS + EVENTS + "- FACT-04 absent supports: C1\n  text: `@someone `x`\n  in: app/\n  control: `def `\n" + BESIDE
               + WHAT.replace(SHOWN, "shown by: FACT-03, FACT-02, FACT-04\n").replace("each save", "@org/all each save"))
    report = facts.check(spec_text(section), ".", git(".", "rev-parse", "HEAD"))
    assert report["ok"], report
    text = facts.premise_stop(spec_text(section), report)
    assert "app/log.py:2" in text and "app/log.py:1" not in text, "moved: where it is, not the hint"
    assert "cli/load.py:3" in text and "``@someone `x``" in text, text
    assert "`@org/all each save is logged already`" in text


def test_c4_a_long_stop_is_cut_with_the_rest_counted(repo):
    needs(facts, "premise_stop")
    many = "".join(f"\n- ASSUME-{n:02d} false supports: PRD\n  text: `{'long ' * 60}{n}`\nchanges: what\n{SHOWN}" for n in range(1, 40))
    text = spec_text(FACTS + BESIDE + many)
    got = facts.premise_stop(text, facts.check(text, ".", git(".", "rev-parse", "HEAD")))
    assert len(got) <= ap.INTENTS["stop"] and ap.valid_intent({"kind": "stop", "text": got})
    shown = got.count("  - FACT-03")
    assert 0 < shown < 39 and " more " in got and got.rstrip().endswith("?"), got


def test_c4_evidence_in_many_files_never_pushes_itself_out_of_the_stop(repo):
    needs(facts, "premise_stop")
    for n in range(20):
        commit(repo, f"{'deep/' * 40}f{n:02d}.py", "set_option('many', 1)\n")
    section = SAVE + ALL_WRITERS + "- FACT-03 writers supports: C1\n  search: `set_option('many'`\n  in: deep/\n  files: {}\n".format(
        ", ".join(f"{'deep/' * 40}f{n:02d}.py" for n in range(20))) + BESIDE + WHAT
    report = facts.check(spec_text(section), ".", git(".", "rev-parse", "HEAD"))
    assert report["ok"], report
    text = facts.premise_stop(spec_text(section), report)
    assert "FACT-03: `set_option('many'` is in " in text and " and 17 more" in text and len(text) <= ap.INTENTS["stop"], text


def test_c4_a_draft_is_never_opened_from_one(repo):
    try:
        said = f"opened: {draft_of(FACTS + BESIDE + WHAT)['title']}"
    except ValueError as err:
        said = str(err)
    assert "ASSUME-01" in said and "a maintainer decides first" in said, said


def test_c4_where_no_facts_are_required_it_still_asks(helper):
    (Path(".dx-io") / "g3.json").write_text(json.dumps({"type": "Docs", "kind": "", "prd": PRD}), encoding="utf-8")
    code, said = helper(FACTS + WHAT)
    assert (code, [i["kind"] for i in helper.box()]) == (0, ["stop"]), said


# --- C4: it changes only how -----------------------------------------------------

def test_c4_one_that_changes_only_how_goes_on_and_the_decision_is_written(helper):
    code, said = helper(FACTS + BESIDE + HOW)
    assert code == 0 and [i["kind"] for i in helper.box()] == ["spec"], said
    log = [line for _, line in ap.decision_log(draft_of(FACTS + BESIDE + HOW)["body"])]
    assert len(log) == 1 and ap.DECISION_LINE.match(log[0]), log
    assert DECIDED in log[0] and "ASSUME-01" in log[0] and "FACT-03" in log[0]
    assert log[0].index(DECIDED) < log[0].index("ASSUME-01"), "the decision first"


def test_c4_a_long_decision_still_names_its_assumption_and_facts(repo):
    log = ap.decision_log(draft_of(FACTS + BESIDE + HOW.replace(DECIDED, "because " * 90))["body"])
    assert len(log) == 1 and "ASSUME-01" in log[0][1] and "FACT-03" in log[0][1], log


def test_c4_a_spec_with_no_such_assumption_goes_through_as_before(helper):
    for beside in ("", "\n- ASSUME-01 unverified supports: PRD\n  text: `x`\n", "\n- ASSUME-01 false supports: C1\n  text: `x`\n"):
        assert codes(FACTS + BESIDE + beside) == [], beside
        assert ap.NO_DECISIONS in draft_of(FACTS + BESIDE + beside)["body"]


# --- C4: each refusal goes back to the author ------------------------------------

@pytest.mark.parametrize("lines,want", [
    (SHOWN, ("premise-missing", "ASSUME-01")),
    ("changes: maybe\n" + SHOWN, ("premise-missing", "ASSUME-01")),
    ("changes: what\nchanges: how\n" + SHOWN + "decided: x\n", ("premise-missing", "ASSUME-01")),
    ("changes: what\n", ("premise-unshown", "ASSUME-01")),
    ("changes: what\nshown by: FACT-09\n", ("premise-unshown", "ASSUME-01")),
    ("changes: what\nshown by: FACT-03, the log\n", ("premise-unshown", "ASSUME-01")),
    ("changes: how\n" + SHOWN, ("premise-undecided", "ASSUME-01")),
    ("changes: how\n" + SHOWN + "decided: none.\n", ("premise-undecided", "ASSUME-01")),
])
def test_c4_one_not_said_whole_is_refused_with_its_id(helper, lines, want):
    assert codes(FACTS + BESIDE + FALSE + lines) == [want]
    code, said = helper(FACTS + BESIDE + FALSE + lines)
    assert code == 1 and f"{want[1]}: {want[0]}: " in said and helper.box() == [], said
    assert getattr(facts, "PREMISE_FORMAT", "missing") in said, "the author is told the form"


def test_c4_a_changes_line_under_no_such_assumption_is_refused(repo):
    assert codes(SAVE + "changes: what\n" + ALL_WRITERS + EVENTS + BESIDE) == [("premise-missing", "FACT-01")]
    assert codes("changes: how\n\n" + FACTS + BESIDE) == [("premise-missing", None)]
    assert codes(FACTS + BESIDE + "\n- ASSUME-01 false supports: C1\n  text: `x`\nchanges: what\n") == [("premise-missing", "ASSUME-01")]


def test_c4_what_a_line_says_is_not_repeated_in_its_refusal(repo):
    word = "ghp_" + "a1" * 12
    text = spec_text(FACTS + BESIDE + FALSE + f"changes: {word}\nshown by: {word}\n")
    said = facts.lines(facts.check(text, ".", git(".", "rev-parse", "HEAD")))
    assert len(said) == 2 and word not in "".join(said), said


def test_c4_the_form_the_prompt_teaches_is_the_one_the_code_reads(repo):
    needs(facts, "PREMISE_FORMAT", "premises")
    assert facts.PREMISE_FORMAT.strip() in ap.prompt_spec("o/r", 7, PRD, issue_type="Bug")
    assert facts.PREMISE_FORMAT.strip() not in ap.prompt_spec("o/r", 7, PRD, issue_type="Task")
    taught = "### Spec: facts\n\n" + ap.SPEC_FACTS_FORMAT + "\n" + facts.PREMISE_FORMAT
    assert facts.premise_errors(taught) == []
    assert [p["changes"] for p in facts.premises(taught)] == [["what"], ["how"]]


# --- main moves under a fact -------------------------------------------------------

@pytest.fixture()
def moved(repo):
    """A branch that changed a line FACT-01 quotes, and main, which changed
    the one FACT-03 quotes, with the Spec where the round reads it."""
    (repo / ".dx-io" / "spec.md").write_text(spec_text(FACTS + BESIDE + HOW), encoding="utf-8")
    git(repo, "checkout", "-q", "-b", "fix/7-limit")
    commit(repo, "app/store.py", "def save_limit(value, most=10):\n    set_option('limit', min(value, most))\n")
    git(repo, "checkout", "-q", "main")
    commit(repo, "app/log.py", "EVENTS = ('login', 'logout', 'saved')\n")
    git(repo, "update-ref", "refs/remotes/origin/main", "main")
    git(repo, "checkout", "-q", "fix/7-limit")
    return repo


def note(root):
    path = root / ".dx-io" / "facts-unverified.md"
    return path.read_text(encoding="utf-8") if path.exists() else None


def test_c4_after_a_merge_of_main_the_note_names_the_gone_fact_alone(moved, capfd):
    assert ap.merge_main("main") == (0, [])
    said = note(moved)
    assert said and "FACT-03" in said and "unverified" in said and "C1" in said and "E-NO-TEXT" in said, said
    assert "FACT-01" not in said and "FACT-02" not in said, "what the branch itself changed is not main's"
    assert git(moved, "log", "-1", "--format=%s") == "Merge origin/main"
    assert capfd.readouterr().out == ""
    assert len(git(moved, "worktree", "list").splitlines()) == 1 and git(moved, "status", "--porcelain") == ""


def test_c4_a_new_file_of_main_that_writes_the_value_unsettles_its_fact(moved):
    git(moved, "checkout", "-q", "main")
    commit(moved, "app/log.py", FILES["app/log.py"])
    commit(moved, "app/more.py", "set_option('limit', 3)\n")
    git(moved, "update-ref", "refs/remotes/origin/main", "main")
    git(moved, "checkout", "-q", "fix/7-limit")
    assert ap.merge_main("main") == (0, [])
    said = note(moved)
    assert said and "FACT-02" in said and "app/more.py" in said and "FACT-03" not in said, said


def test_c4_a_merge_left_in_conflict_is_checked_too_and_an_old_note_goes(moved):
    commit(moved, "app/log.py", "EVENTS = ('in', 'out')\n")
    rc, left = ap.merge_main("main")
    assert rc == 1 and [f["path"] for f in left] == ["app/log.py"] and "FACT-03" in (note(moved) or "")
    git(moved, "checkout", "-q", "main")
    commit(moved, "app/log.py", FILES["app/log.py"])
    git(moved, "update-ref", "refs/remotes/origin/main", "main")
    git(moved, "checkout", "-q", "fix/7-limit")
    ap.merge_main("main")
    assert note(moved) is None, "every fact holds again"


def test_c4_a_dry_run_or_no_spec_writes_nothing(moved):
    ap.merge_main("main", dry_run=True)
    assert note(moved) is None
    (moved / ".dx-io" / "spec.md").unlink()
    assert ap.merge_main("main") == (0, []) and note(moved) is None


@pytest.mark.parametrize("how", ["timeout", "breaks"])
def test_c4_a_check_that_could_not_run_marks_every_fact_and_never_fails_the_round(moved, monkeypatch, capfd, how):
    needs(facts, "recheck")
    real = ap._load

    def patched(name, file):
        mod = real(name, file)
        if file == "spec-facts.py" and how == "timeout":
            mod.TIMEOUT = 0.001
        if file == "spec-facts.py" and how == "breaks":
            mod.recheck = lambda *_: 1 / 0
        return mod
    monkeypatch.setattr(ap, "_load", patched)
    assert ap.merge_main("main") == (0, [])
    said, out = note(moved), capfd.readouterr()
    assert said and "unverified" in said and out.out == "" and "could not be checked" in out.err, (said, out)
    if how == "timeout":
        assert all(f"FACT-0{n}" in said for n in (1, 2, 3)), said


def test_c4_no_hook_of_the_repository_runs_and_nothing_is_checked_out(moved, tmp_path):
    needs(facts, "recheck")
    hook = moved / ".git" / "hooks" / "post-checkout"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(f"#!/bin/sh\ntouch {tmp_path}/ran\n", encoding="utf-8")
    hook.chmod(0o755)
    text = (moved / ".dx-io" / "spec.md").read_text(encoding="utf-8")
    got = facts.recheck(str(moved), "origin/main", text)
    assert [(f["id"], f["state"], f["supports"], f["code"]) for f in got] == [("FACT-03", "unverified", ["C1"], "E-NO-TEXT")]
    assert not (tmp_path / "ran").exists()
    assert {f["id"] for f in facts.recheck(str(moved), "origin/gone", text)} == {"FACT-01", "FACT-02", "FACT-03"}


def test_c4_the_work_is_asked_for_a_test_that_settles_them(repo):
    said = ap.prompt_work("o/r", 7, 9, "fix/7-limit", PRD, [("C1", "x", "")], False)
    assert ".dx-io/facts-unverified.md" in said
    part = next(p for p in said.split("\n\n") if "facts-unverified.md" in p)
    assert "a test that settles it" in part and "`unverified`" in part and "`finish stop`" in part and "`decision`" in part
