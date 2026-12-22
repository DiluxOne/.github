"""#1512: the engine's core is shared by function, not by whole file. A Spec
names a function of a core Python file as `path::function`; two autopilot
pull requests wait for each other only when they change a common function
of a core file, or one of them names (or changes outside any function) a
whole core file. Pure `diff_functions`, `core_busy`, `core_undeclared` and
`deciders.spec_entries`, and `core_others` with gh stood in."""
import importlib.util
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


def autopilot():
    return load("autopilot_core_functions", "scripts/autopilot.py")


def deciders():
    return load("deciders_core_functions", "scripts/deciders.py")


def body(*files):
    return ("### Problem\n\nx\n\n### Spec: approach\n\nDo it.\n\n### Spec: files\n\n"
            + "".join(f"- `{f}`\n" for f in files) + "- `docs/agents.md`\n\n### Spec: tests\n\n- C1 → tests/x.py\n")


def hunk(func, line="    x = 1"):
    """A diff of scripts/autopilot.py whose one hunk changes a line of FUNC."""
    return ("diff --git a/scripts/autopilot.py b/scripts/autopilot.py\nindex 1..2 100644\n"
            "--- a/scripts/autopilot.py\n+++ b/scripts/autopilot.py\n"
            f"@@ -10,7 +10,7 @@ def {func}(repo, number):\n     a = 1\n     b = 2\n     c = 3\n-{line}\n+{line}2\n     d = 4\n")


def pr(n, issue):
    return {"number": n, "isDraft": False, "files": [{"path": "scripts/autopilot.py"}, {"path": "docs/agents.md"}],
            "closingIssuesReferences": [{"number": issue}], "author": {"login": "dilux-bot"}}


def others(ap, prs, bodies, diffs):
    def read(*args):
        if args[:2] == ("issue", "view"):
            return json.dumps({"labels": [{"name": "accepted"}], "state": "OPEN", "body": bodies[int(args[2])]})
        raise AssertionError(args)

    return ap.core_others("o/r", prs, read=read, blocked_of=lambda repo, n: [], board_of=lambda repo, n: ({}, True),
                          write=lambda repo, n, **k: None, lanes=[], core=ap.org.core(ap.org.load()), diff_of=lambda n: diffs[n])


def test_c1_specs_that_name_different_functions_both_start():
    ap, dec = autopilot(), deciders()
    core = ap.org.core(ap.org.load())
    one, two = body("scripts/autopilot.py::core_busy"), body("scripts/autopilot.py::prompt_spec")
    assert dec.spec_entries(one)[0] == "scripts/autopilot.py::core_busy"
    # who-decides and the impact check keep reading paths.
    assert dec.spec_files(one)[0] == "scripts/autopilot.py"
    # #20 started first (its pull request changes core_busy): #21 is not held by it ...
    got = others(ap, [pr(30, 20)], {20: one}, {30: hunk("core_busy")})
    assert set(got[0]["entries"]) >= {"scripts/autopilot.py::core_busy"}
    assert "scripts/autopilot.py" not in got[0]["entries"]
    assert ap.core_busy(dec.spec_entries(two), core, got) == 0
    # ... and the other way round.
    got = others(ap, [pr(31, 21)], {21: two}, {31: hunk("prompt_spec")})
    assert ap.core_busy(dec.spec_entries(one), core, got) == 0


def test_c2_specs_that_name_the_same_function_wait_in_order():
    ap, dec = autopilot(), deciders()
    core = ap.org.core(ap.org.load())
    one, two = body("scripts/autopilot.py::core_busy"), body("scripts/autopilot.py::core_busy")
    # The older one's pull request (#30, for #20) changes core_busy: #21's Spec names it too, so it waits.
    got = others(ap, [pr(30, 20)], {20: one}, {30: hunk("core_busy")})
    assert ap.core_busy(dec.spec_entries(two), core, got) == 30
    # Its Spec alone holds it, before its diff changes the function.
    got = others(ap, [pr(30, 20)], {20: one}, {30: hunk("prompt_spec")})
    assert ap.core_busy(dec.spec_entries(two), core, got) == 30
    # Both open: only the newer draft waits for the older one, never the other way round.
    both = [{"number": 30, "entries": ["scripts/autopilot.py::core_busy"]}, {"number": 31, "entries": ["scripts/autopilot.py::core_busy"]}]
    assert (ap.core_busy(dec.spec_entries(two), core, both, mine=31), ap.core_busy(dec.spec_entries(one), core, both, mine=30)) == (30, 0)
    # The same function name in another core file is another function.
    assert ap.core_busy(["scripts/org.py::core_busy"], core, [{"number": 30, "entries": ["scripts/autopilot.py::core_busy"]}]) == 0


def test_c3_a_spec_that_names_the_whole_file_waits_as_today():
    ap, dec = autopilot(), deciders()
    core = ap.org.core(ap.org.load())
    whole, func = body("scripts/autopilot.py"), body("scripts/autopilot.py::prompt_spec")
    assert dec.spec_entries(whole)[0] == "scripts/autopilot.py"
    # Another open pull request changes any one function of it: the issue waits.
    got = others(ap, [pr(30, 20)], {20: func}, {30: hunk("prompt_spec")})
    assert ap.core_busy(dec.spec_entries(whole), core, got) == 30
    # And the other way round: one whose Spec names the whole file holds it from a Spec that names a function.
    got = others(ap, [pr(30, 20)], {20: whole}, {30: hunk("core_busy")})
    assert ap.core_busy(dec.spec_entries(func), core, got) == 30
    # A malformed function entry (not a Python file, not an identifier) counts whole.
    assert ap.core_busy([".github/workflows/autopilot.yml::x", "scripts/autopilot.py::a-b"], core,
                        [{"number": 30, "entries": ["scripts/autopilot.py::core_busy"]}]) == 30


def test_c4_a_function_the_spec_does_not_name_is_undeclared_and_waits():
    ap, dec = autopilot(), deciders()
    core = ap.org.core(ap.org.load())
    spec = dec.spec_entries(body("scripts/autopilot.py::core_busy"))
    # The draft (#31)'s diff changes core_busy, which its Spec names, and prompt_spec, which it does not.
    diff = hunk("core_busy") + hunk("prompt_spec").split("index 1..2 100644\n", 1)[1].split("+++ b/scripts/autopilot.py\n", 1)[1]
    mine = ap.diff_entries(["scripts/autopilot.py", "docs/agents.md"], diff, core)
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
    assert ap.diff_entries(["scripts/autopilot.py"], None, core) == ["scripts/autopilot.py"]
    assert ap.core_undeclared(spec, ["scripts/autopilot.py"], core) == ["scripts/autopilot.py"]
