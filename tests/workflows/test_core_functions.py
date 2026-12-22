"""#1512: the engine's core is shared by function, not by whole file. A Spec
names a function of a core Python file as `path::function`; two autopilot
pull requests wait for each other only when they change a common function
of a core file, or one of them names (or changes outside any function) a
whole core file. Pure `diff_functions`, `core_busy`, `core_undeclared` and
`deciders.spec_entries`, and `core_others` with gh stood in."""
import importlib.util
import inspect
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def need(mod, name):
    """What the test calls, asserted there: before #1512 it is missing."""
    got = getattr(mod, name, None)
    assert callable(got), f"{name} is missing"
    return got


def autopilot():
    return load("autopilot_core_functions", "scripts/autopilot.py")


def deciders():
    return load("deciders_core_functions", "scripts/deciders.py")


def body(*files):
    return ("### Problem\n\nx\n\n### Spec: approach\n\nDo it.\n\n### Spec: files\n\n"
            + "".join(f"- `{f}`\n" for f in files) + "- `docs/agents.md`\n\n### Spec: tests\n\n- C1 → tests/x.py\n")


HEAD = ("diff --git a/scripts/autopilot.py b/scripts/autopilot.py\nindex 1..2 100644\n"
        "--- a/scripts/autopilot.py\n+++ b/scripts/autopilot.py\n")


def one_hunk(func, at=10, line="    x = 1"):
    """One hunk of scripts/autopilot.py that changes a line of FUNC."""
    return f"@@ -{at},5 +{at},5 @@ def {func}(repo, number):\n     a = 1\n     b = 2\n-{line}\n+{line}2\n     d = 4\n"


def hunk(func, line="    x = 1"):
    """A diff of scripts/autopilot.py whose one hunk changes a line of FUNC."""
    return HEAD + one_hunk(func, line=line)


def pr(n, issue):
    return {"number": n, "isDraft": False, "files": [{"path": "scripts/autopilot.py"}, {"path": "docs/agents.md"}],
            "closingIssuesReferences": [{"number": issue}], "author": {"login": "dilux-bot"}}


def others(ap, prs, bodies, diffs):
    def read(*args):
        if args[:2] == ("issue", "view"):
            return json.dumps({"labels": [{"name": "accepted"}], "state": "OPEN", "body": bodies[int(args[2])]})
        raise AssertionError(args)

    assert {"core", "diff_of"} <= set(inspect.signature(ap.core_others).parameters), "core_others reads no diff"
    return ap.core_others("o/r", prs, read=read, blocked_of=lambda repo, n: [], board_of=lambda repo, n: ({}, True),
                          write=lambda repo, n, **k: None, lanes=[], core=ap.org.core(ap.org.load()), diff_of=lambda n: diffs[n])


def test_c1_specs_that_name_different_functions_both_start():
    ap, dec = autopilot(), deciders()
    core = ap.org.core(ap.org.load())
    one, two = body("scripts/autopilot.py::core_busy"), body("scripts/autopilot.py::prompt_spec")
    assert need(dec, "spec_entries")(one)[0] == "scripts/autopilot.py::core_busy"
    # who-decides and the impact check keep reading paths.
    assert dec.spec_files(one)[0] == "scripts/autopilot.py"
    # #20 started first (its pull request changes core_busy): #21 is not held by it ...
    got = others(ap, [pr(30, 20)], {20: one}, {30: hunk("core_busy")})
    assert set(got[0]["entries"]) >= {"scripts/autopilot.py::core_busy"}
    assert "scripts/autopilot.py" not in got[0]["entries"]
    assert ap.core_busy(need(dec, "spec_entries")(two), core, got) == 0
    # ... and the other way round.
    got = others(ap, [pr(31, 21)], {21: two}, {31: hunk("prompt_spec")})
    assert ap.core_busy(need(dec, "spec_entries")(one), core, got) == 0


def test_c2_specs_that_name_the_same_function_wait_in_order():
    ap, dec = autopilot(), deciders()
    core = ap.org.core(ap.org.load())
    one, two = body("scripts/autopilot.py::core_busy"), body("scripts/autopilot.py::core_busy")
    # The older one's pull request (#30, for #20) changes core_busy: #21's Spec names it too, so it waits.
    got = others(ap, [pr(30, 20)], {20: one}, {30: hunk("core_busy")})
    assert ap.core_busy(need(dec, "spec_entries")(two), core, got) == 30
    # Its Spec alone holds it, before its diff changes the function.
    got = others(ap, [pr(30, 20)], {20: one}, {30: hunk("prompt_spec")})
    assert ap.core_busy(need(dec, "spec_entries")(two), core, got) == 30
    # Both open: only the newer draft waits for the older one, never the other way round.
    both = [{"number": 30, "entries": ["scripts/autopilot.py::core_busy"]}, {"number": 31, "entries": ["scripts/autopilot.py::core_busy"]}]
    assert (ap.core_busy(need(dec, "spec_entries")(two), core, both, mine=31), ap.core_busy(need(dec, "spec_entries")(one), core, both, mine=30)) == (30, 0)
    # The same function name in another core file is another function.
    assert ap.core_busy(["scripts/org.py::core_busy"], core, [{"number": 30, "entries": ["scripts/autopilot.py::core_busy"]}]) == 0


def test_c3_a_spec_that_names_the_whole_file_waits_as_today():
    ap, dec = autopilot(), deciders()
    core = ap.org.core(ap.org.load())
    whole, func = body("scripts/autopilot.py"), body("scripts/autopilot.py::prompt_spec")
    assert need(dec, "spec_entries")(whole)[0] == "scripts/autopilot.py"
    # Another open pull request changes any one function of it: the issue waits.
    got = others(ap, [pr(30, 20)], {20: func}, {30: hunk("prompt_spec")})
    assert ap.core_busy(need(dec, "spec_entries")(whole), core, got) == 30
    # And the other way round: one whose Spec names the whole file holds it from a Spec that names a function.
    got = others(ap, [pr(30, 20)], {20: whole}, {30: hunk("core_busy")})
    assert ap.core_busy(need(dec, "spec_entries")(func), core, got) == 30
    # A malformed function entry (not a Python file, not an identifier) counts whole.
    assert ap.core_busy([".github/workflows/autopilot.yml::x", "scripts/autopilot.py::a-b"], core,
                        [{"number": 30, "entries": ["scripts/autopilot.py::core_busy"]}]) == 30


def test_c4_a_function_the_spec_does_not_name_is_undeclared_and_waits():
    ap, dec = autopilot(), deciders()
    core = ap.org.core(ap.org.load())
    spec = need(dec, "spec_entries")(body("scripts/autopilot.py::core_busy"))
    # The draft (#31)'s diff changes core_busy, which its Spec names, and prompt_spec, which it does not.
    diff = HEAD + one_hunk("core_busy") + one_hunk("prompt_spec", at=90)
    mine = need(ap, "diff_entries")(["scripts/autopilot.py", "docs/agents.md"], diff, core)
    assert set(mine) == {"scripts/autopilot.py::core_busy", "scripts/autopilot.py::prompt_spec", "docs/agents.md"}
    assert ap.core_undeclared(spec, mine, core) == ["scripts/autopilot.py::prompt_spec"]
    # An older open pull request changes prompt_spec: the draft waits its turn.
    older = [{"number": 30, "entries": ["scripts/autopilot.py::prompt_spec"]}]
    assert ap.core_busy(spec + mine, core, older, mine=31) == 30
    # The sweep checks it again with what the board kept (`core_files`): it still waits.
    assert ap.core_busy(spec + ap.core_undeclared(spec, mine, core), core, older, mine=31) == 30
    # The comment names it.
    assert "`scripts/autopilot.py::prompt_spec`" in ap.core_comment(30, ap.core_undeclared(spec, mine, core))
    # A Spec that names the whole file covers every function of it; a diff unread counts its files whole.
    assert ap.core_undeclared(["scripts/autopilot.py"], mine, core) == []
    assert need(ap, "diff_entries")(["scripts/autopilot.py"], None, core) == ["scripts/autopilot.py"]
    assert ap.core_undeclared(spec, ["scripts/autopilot.py"], core) == ["scripts/autopilot.py"]


def raw(path, header, lines):
    return (f"diff --git a/{path} b/{path}\nindex 1..2 100644\n--- a/{path}\n+++ b/{path}\n"
            f"@@ -1,{sum(1 for l in lines if l[0] != '+')} +1,{sum(1 for l in lines if l[0] != '-')} @@{header}\n" + "".join(l + "\n" for l in lines))


def test_c5_a_change_outside_any_function_counts_as_the_whole_file():
    ap = autopilot()
    core = ap.org.core(ap.org.load())
    p = "scripts/autopilot.py"
    cases = {
        "an import, in a hunk with no context": raw(p, "", [" import os", "-import re", "+import ret", " "]),
        "a constant under its own line": raw(p, " def a():", ["     return 1", " ", "-LIMIT = 1", "+LIMIT = 2"]),
        "a line under a constant's header": raw(p, " LIMIT = {", ['     "a": 1,', '-    "b": 2,', '+    "b": 3,']),
        "a method of a class": raw(p, " class Box:", ["     def a(self):", "-        return 1", "+        return 2"]),
        "a decorator": raw(p, " def a():", ["     return 1", " ", "-@cache", "+@lru_cache", " def b():"]),
        "a column-0 line of a string": raw(p, " def a():", ['     text = """', "-Some words", "+Other words", '     """']),
        "an indented header (another diff driver)": raw(p, "     def inner():", ["         x = 1", "-        y = 2", "+        y = 3"]),
    }
    for why, diff in cases.items():
        assert need(ap, "diff_functions")(diff, core) == [p], why
    # Inside a function, the function; a new function at the end of another, both.
    assert need(ap, "diff_functions")(raw(p, " def a():", ["     x = 1", "-    y = 2", "+    y = 3"]), core) == [f"{p}::a"]
    assert need(ap, "diff_functions")(raw(p, " async def a(x):", ["     x = 1", "+", "+def b():", "+    return 2"]), core) == [f"{p}::a", f"{p}::b"]
    # A core file that is not Python, a renamed one and one with no hunk count whole; a file outside the core, never.
    assert need(ap, "diff_functions")(raw(".github/workflows/autopilot.yml", " jobs:", ["   a:", "-    x: 1", "+    x: 2"]), core) == [".github/workflows/autopilot.yml"]
    renamed = (f"diff --git a/{p} b/scripts/autopilot2.py\nsimilarity index 90%\nrename from {p}\nrename to scripts/autopilot2.py\n"
               f"--- a/{p}\n+++ b/scripts/autopilot2.py\n@@ -1,1 +1,1 @@ def a():\n-    y = 2\n+    y = 3\n")
    assert need(ap, "diff_functions")(renamed, core) == [p]
    assert need(ap, "diff_functions")(f"diff --git a/{p} b/{p}\nold mode 100644\nnew mode 100755\n", core) == [p]
    assert need(ap, "diff_functions")(raw("docs/agents.md", "", ["-a", "+b"]), core) == []
    # A changed line that looks like a file header stays a line of its hunk (a column-0 one: the whole file), never another file.
    assert need(ap, "diff_functions")(raw(p, " def a():", ["--- a/scripts/org.py", "++++ b/scripts/org.py"]), core) == [p]
    # So the change outside any function waits for any other change to the file.
    assert ap.core_busy(need(ap, "diff_functions")(cases["an import, in a hunk with no context"], core), core,
                        [{"number": 30, "entries": [f"{p}::core_busy"]}]) == 30
