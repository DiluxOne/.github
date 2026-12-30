"""#1881 (P2 of #1361): what a Spec's facts say beside the pinned checker's
own (scripts/spec-facts.py extra_errors): every file of the commit that writes
what the change puts a rule on (`writes:`), whatever the fact's `in:` searched,
and whether a revert undoes the change (`revert:`, `stays:`, `put right:`)."""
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

The limit takes any number.

### Scope

- The limit is ten at most.

### Out of scope

- The rest.

### Acceptance criteria

- C1: Given a limit over ten, when it is saved, then it is refused.

### Criticality

Normal
"""
FILES = {
    "app/screen.py": "def save(value):\n    set_option('limit', value)\n",
    "app/read.py": "def limit():\n    return get_option('limit')\n",
    "cli/load.py": "import sys\n\nset_option('limit', sys.argv[1])\n",
    "docs/guide.md": "The limit.\n",
}
NO = "revert: no\n"


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_") + "_1881", ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


facts, schema, ap = load("spec-facts"), load("issue-schema"), load("autopilot")


def git(cwd, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    return subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    """A small repository where two files write one setting, at its top."""
    root = tmp_path / "repo"
    for path, text in FILES.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "chore: base")
    monkeypatch.chdir(root)
    return root


def writers(where="app/", files="app/screen.py", search="set_option('limit'", fid="FACT-01"):
    return f"- {fid} writers supports: C1\n  search: `{search}`\n  in: {where}\n  files: {files}\n"


def spec_text(section):
    return ("### Spec: approach\n\nRefuse it.\n\n### Spec: files\n\n- app/screen.py\n\n"
            f"### Spec: tests\n\n- C1 → tests/test_limit.py\n\n### Spec: facts\n\n{section}\n")


def g3(repo, section, typ="Bug"):
    where = {"checkout": str(repo), "commit": git(repo, "rev-parse", "HEAD")}
    return schema.check(PRD + "\n" + spec_text(section), "spec", issue_type=typ, facts=where)["errors"]


def extra(repo, section, commit=None):
    """extra_errors as its contract says it is called."""
    assert hasattr(facts, "extra_errors"), "spec-facts.py extra_errors"
    return facts.extra_errors(spec_text(section), str(repo), commit or git(repo, "rev-parse", "HEAD"))


@pytest.fixture()
def helper(repo, tmp_path):
    """The `spec` helper as the agent runs it: its exit code, what it says
    and the kinds it queued."""
    d = tmp_path / "io"
    d.mkdir()
    (d / "g3.json").write_text(json.dumps({"type": "Bug", "kind": "", "prd": PRD}), encoding="utf-8")

    def spec(section):
        (d / "spec.md").write_text(spec_text(section), encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ap.agent_helper(["spec", str(d / "spec.md")], str(d))
        return code, out.getvalue(), [i["kind"] for i in ap.read_outbox(str(d / "outbox.jsonl"))[0]]
    return spec


# --- C3: every file that writes what the change puts a rule on ----------------

def test_c3_a_file_that_writes_the_setting_and_is_not_listed_is_named(repo):
    got = g3(repo, writers() + "\nwrites: FACT-01\n" + NO)
    assert len(got) == 1 and got[0].startswith("FACT-01: writer-missing: "), got
    assert "cli/load.py" in got[0] and "app/screen.py" not in got[0] and "app/read.py" not in got[0]
    both = writers("app/, cli/load.py", "app/screen.py, cli/load.py")
    assert g3(repo, both + "\nwrites: FACT-01\n" + NO) == [], "listed, it passes"


def test_c3_its_author_gets_the_file_and_corrects_the_list_in_the_same_run(helper):
    code, said, queued = helper(writers() + "\nwrites: FACT-01\n" + NO)
    assert (code, queued) == (1, []) and "FACT-01: writer-missing: " in said and "cli/load.py" in said, said
    code, said, queued = helper(writers("app/, cli/", "app/screen.py, cli/load.py") + "\nwrites: FACT-01\n" + NO)
    assert (code, queued) == (0, ["spec"]), said


def test_c3_the_contract_gives_one_error_a_fact_with_its_code_id_and_why(repo):
    (repo / "more.py").write_text("set_option('limit', 3)\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "chore: more")
    section = writers() + writers(search="get_option('limit'", files="app/read.py", fid="FACT-02")
    got = extra(repo, section + "\nwrites: FACT-01, FACT-02\nwrites: FACT-01\n" + NO)
    assert [(set(e), e["code"], e["id"]) for e in got] == [({"code", "id", "why"}, "writer-missing", "FACT-01")], got
    assert "cli/load.py" in got[0]["why"] and "more.py" in got[0]["why"]


def test_c3_the_report_carries_the_error_in_the_shape_of_the_others(repo):
    got = facts.check(spec_text(writers() + "\nwrites: FACT-01\n" + NO), str(repo), git(repo, "rev-parse", "HEAD"))
    assert got["ok"] is False and [e["code"] for e in got["errors"]] == ["writer-missing"], got
    assert set(got["errors"][0]) == {"code", "id", "line", "message"} and facts.exit_code(got) == 1


def test_c3_only_the_files_of_the_commit_count(repo):
    listed = writers("app/, cli/", "app/screen.py, cli/load.py") + "\nwrites: FACT-01\n" + NO
    (repo / "new.py").write_text("set_option('limit', 1)\n", encoding="utf-8")
    (repo / "link.py").symlink_to("app/screen.py")
    assert extra(repo, listed) == [], "a file only in the working tree"
    git(repo, "add", "link.py")
    git(repo, "commit", "-qm", "chore: link")
    assert extra(repo, listed) == [], "nor is a link followed"
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "chore: new")
    assert ["new.py" in e["why"] for e in extra(repo, listed)] == [True], "committed, it does"


def test_c3_the_search_is_the_same_literal_text(repo):
    pattern = "set_.ption('limit'"
    (repo / "app" / "pattern.txt").write_text(pattern + "\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "chore: pattern")
    assert g3(repo, writers(files="app/pattern.txt", search=pattern) + "\nwrites: FACT-01\n" + NO) == []


def test_c3_a_writes_line_that_names_no_writers_fact_is_never_a_pass(repo):
    quote = "- FACT-02 quote supports: C1\n  file: app/read.py\n  line: 1\n  text: `def limit():`\n"
    base = writers("app/, cli/", "app/screen.py, cli/load.py") + quote
    assert g3(repo, base + "\nwrites: FACT-01\n" + NO) == []
    for said, fid in (("FACT-02", "FACT-02"), ("FACT-09", "FACT-09"), ("the limit", "Spec: facts"), ("none", "Spec: facts"), ("", "Spec: facts"),
                      ("FACT-01, FACT-09", "FACT-09"), ("FACT-01,", "Spec: facts")):
        for key in ("writes", "  writes", "Writes"):
            got = g3(repo, f"{base}\nThe limit:\n{key}: {said}\n{NO}")
            assert len(got) == 1 and got[0].startswith(f"{fid}: writer-missing: "), (key, said, got)


def test_c3_what_a_line_says_is_not_repeated_and_a_refused_fact_is_the_checkers(repo):
    word = "ghp_" + "a1" * 12
    got = g3(repo, f"{writers()}\nwrites: {word}\n{NO}")
    assert len(got) == 1 and "writer-missing" in got[0] and word not in got[0], got
    got = g3(repo, writers(search=word) + "\nwrites: FACT-01\n" + NO)
    assert len(got) == 1 and got[0].startswith("FACT-01: E-SECRET: ") and word not in got[0], got
    assert extra(repo, writers(search=word) + "\nwrites: FACT-01\n" + NO) == []


def test_c3_files_that_cannot_be_read_are_never_a_pass(repo, monkeypatch):
    listed = writers("app/, cli/", "app/screen.py, cli/load.py") + "\nwrites: FACT-01\n" + NO
    head = git(repo, "rev-parse", "HEAD")
    with pytest.raises(OSError):
        extra(repo, listed, commit="0" * 40)

    def broken(*_):
        raise OSError("git could not read it")
    assert facts.check(spec_text(listed), str(repo), head)["ok"] is True
    monkeypatch.setattr(facts, "extra_errors", broken)
    got = facts.check(spec_text(listed), str(repo), head)
    assert (got["ok"], facts.exit_code(got), [e["code"] for e in got["errors"]]) == (False, 2, ["E-PATH"])


def test_c3_the_prompt_teaches_the_line():
    assert "\nwrites: FACT-03\n" in ap.SPEC_FACTS_FORMAT
    assert "`writes:`" in ap.SPEC_FACTS_FORMAT and "puts a rule on a setting" in ap.SPEC_FACTS_FORMAT


# --- C7: what a revert of the change leaves behind -----------------------------

FACT = "- FACT-01 quote supports: C1\n  file: app/read.py\n  line: 1\n  text: `def limit():`\n\n"
STAYS, RIGHT = "stays: the limits already saved\n", "put right: save each one again\n"
MISSING, INCOMPLETE = "Spec: facts: revert-missing: ", "Spec: facts: revert-incomplete: "
NO_FACT = "Spec: facts: E-SECTION: "


def test_c7_a_spec_that_says_nothing_of_a_revert_is_refused_until_it_says_yes_or_no(repo):
    got = g3(repo, FACT)
    assert len(got) == 1 and got[0].startswith(MISSING) and "`revert: yes`" in got[0] and "`revert: no`" in got[0], got
    assert g3(repo, FACT + "revert: no\n") == []
    assert g3(repo, FACT + "revert: yes\n" + STAYS + RIGHT) == []


def test_c7_said_twice_or_with_another_value_is_not_said(repo):
    for said in ("revert: no\nrevert: no\n", "revert: yes\nrevert: no\n" + STAYS + RIGHT, "revert:\n", "revert: maybe\n", "revert: no, it is small\n"):
        got = g3(repo, FACT + said)
        assert len(got) == 1 and got[0].startswith(MISSING), (said, got)
    assert "maybe" not in g3(repo, FACT + "revert: maybe\n")[0]


def test_c7_a_change_a_revert_does_not_undo_says_what_stays_and_how_it_is_put_right(repo):
    for said, lacks, has in ((RIGHT, "`stays:`", "`put right:`"), (STAYS, "`put right:`", "`stays:`")):
        got = g3(repo, FACT + "revert: yes\n" + said)
        assert len(got) == 1 and got[0].startswith(INCOMPLETE) and lacks in got[0] and has not in got[0], got
    got = g3(repo, FACT + "revert: yes\n")
    assert len(got) == 1 and got[0].startswith(INCOMPLETE) and "`stays:`" in got[0] and "`put right:`" in got[0], got


@pytest.mark.parametrize("word", ["", "none", "None.", "nothing", "n/a", "N/A", "-", "`none`."])
def test_c7_a_placeholder_says_nothing(repo, word):
    got = g3(repo, f"{FACT}revert: yes\nstays: {word}\n{RIGHT}")
    assert len(got) == 1 and got[0].startswith(INCOMPLETE) and "`stays:`" in got[0], got
    got = g3(repo, f"{FACT}revert: yes\n{STAYS}put right: {word}\n")
    assert len(got) == 1 and got[0].startswith(INCOMPLETE) and "`put right:`" in got[0], got


def test_c7_a_revert_that_undoes_it_whole_leaves_nothing_to_say(repo):
    for said in (STAYS, RIGHT, STAYS + RIGHT):
        got = g3(repo, FACT + "revert: no\n" + said)
        assert len(got) == 1 and got[0].startswith(INCOMPLETE), (said, got)


def test_c7_the_contract_gives_the_section_no_fact_id(repo):
    assert [(set(e), e["code"], e["id"]) for e in extra(repo, FACT)] == [({"code", "id", "why"}, "revert-missing", None)]
    assert [(e["code"], e["id"]) for e in extra(repo, FACT + "revert: yes\n")] == [("revert-incomplete", None)]
    got = extra(repo, writers() + "\nwrites: FACT-01\nrevert: yes\n")
    assert [e["code"] for e in got] == ["writer-missing", "revert-incomplete"], "both are said at once"


def test_c7_its_author_is_told_the_form_and_answers_in_the_same_run(helper):
    code, said, queued = helper(FACT)
    assert (code, queued) == (1, []) and MISSING in said and ap.SPEC_FACTS_FORMAT in said, said
    code, said, queued = helper(FACT + "revert: yes\n")
    assert (code, queued) == (1, []) and INCOMPLETE in said, said
    code, said, queued = helper(FACT + "revert: yes\n" + STAYS + RIGHT)
    assert (code, queued) == (0, ["spec"]), said


def test_c7_where_no_facts_are_asked_neither_is_the_line(repo):
    assert g3(repo, FACT, "Docs") == [] and g3(repo, FACT, "Task") == []
    assert [e.startswith(MISSING) for e in g3(repo, FACT)] == [True], "a Bug is asked"
    got = g3(repo, FACT + "revert: yes\n", "Docs")
    assert len(got) == 1 and got[0].startswith(INCOMPLETE), "what is written is checked either way"


def test_c7_an_assumption_alone_is_still_no_fact(repo):
    guess = "- ASSUME-01 unverified supports: C1\n  text: `the limit is a number`\n\n"
    got = g3(repo, guess)
    assert len(got) == 2 and got[0].startswith(NO_FACT) and got[1].startswith(MISSING), got
    got = g3(repo, guess + NO)
    assert len(got) == 1 and got[0].startswith(NO_FACT), got


def test_c7_the_prompt_teaches_the_lines_as_they_are_read(repo):
    form = ap.SPEC_FACTS_FORMAT
    for line in ("\nrevert: yes\n", "\nstays: ", "\nput right: ", "`revert: no`"):
        assert line in form, line
    assert form in ap.prompt_spec("o/r", 7, PRD, issue_type="Bug")
    assert [e for e in extra(repo, form) if e["code"] != "writer-missing"] == []
