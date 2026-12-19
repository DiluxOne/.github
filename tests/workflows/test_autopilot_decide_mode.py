"""#1346: the autopilot takes the option it recommends, by default.

C1: with no `autopilot-mode` of its own, a repository resolves to the
organisation's default, `decide`; in that mode the Spec and the work prompts
tell the agent to take the option it recommends for a choice inside the
PRD's scope that can be undone, log it with `decision` (the option taken,
the options left out, and why) and go on, with no question.
C2: in `decide`, a choice that changes the PRD's scope, touches security,
permissions or access, deletes data or cannot be undone is still asked with
`finish ask`, the options numbered and the one it recommends.
C5: a repository whose autonomy.yml says `guided` resolves to `guided`, and
the guided prompts are today's, word for word: it asks."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def autopilot():
    return load("autopilot_1346", "scripts/autopilot.py")


def autonomy():
    return load("autonomy_1346", "scripts/autonomy.py")


PRD = ("### Problem\n\nThe label is long.\n\n### Scope\n\n- Shorten it.\n\n"
       "### Acceptance criteria\n\n- C1: Given the admin, when it opens, then the label is short.\n")


def work(ap, mode):
    return ap.prompt_work("o/r", "7", "8", "feat/7-x", PRD, [("C1", "the label is short", None)], False, None, mode)


# --- C1 ----------------------------------------------------------------------

def test_c1_default_policy_resolves_to_decide():
    au, ap = autonomy(), autopilot()
    org = au.load(str(ROOT / "policy/autonomy.yml"))
    assert org["autopilot-mode"]["default"] == "decide"
    assert au.problems(org) == []
    resolved = au.merge(org, {})
    assert resolved["autopilot-mode"]["mode"] == "decide"
    assert ap.mode_of(resolved) == "decide"
    # Unknown modes still fall back to guided.
    assert ap.mode_of({"autopilot-mode": {"mode": "auto"}}) == "guided"
    assert ap.mode_of({}) == "guided"


def test_c1_decide_prompts_take_the_recommended_option_and_log_it():
    ap = autopilot()
    w = work(ap, "decide")
    assert "take the option you recommend" in w
    assert "decision" in w and "the options you left out" in w
    assert "go on" in w
    s = ap.prompt_spec("o/r", 7, PRD, mode="decide")
    assert "take the option you recommend" in s
    # "do not pick" is only the exception (C2), after the rule to take it.
    assert s.index("take the option you recommend") < s.index("do not pick")


# --- C2 ----------------------------------------------------------------------

def test_c2_decide_still_asks_on_scope_security_access_data_irreversible():
    ap = autopilot()
    w = work(ap, "decide")
    assert "finish ask" in w
    assert "the options, numbered, and the one you recommend, with why" in w
    for what in ("changes the PRD's scope", "security", "permissions", "access", "deletes data", "cannot be undone"):
        assert what in w, what
    # Asking is the exception: the rule to take the option comes first.
    assert w.index("take the option you recommend") < w.index("finish ask")
    s = ap.prompt_spec("o/r", 7, PRD, mode="decide")
    for what in ("changes the PRD's scope", "security", "permissions", "access", "deletes data", "cannot be undone"):
        assert what in s, what
    assert "The next step asks the maintainer" in s


# --- C5 ----------------------------------------------------------------------

# Today's guided texts (#247, #482), word for word.
GUIDED_SPEC = ("\n\nWhen there is more than one reasonable way to do it, and the choice is one a maintainer would care about "
               "(what a user sees or does, behaviour, stored data, a public interface), do not pick: describe each option in "
               "Spec: approach, with the one you recommend and why. The next step asks the maintainer.")
GUIDED_WORK = ("\n\nThe Spec was the moment for questions: decide within the PRD and the Spec wherever they settle it, and ask only what neither could have foreseen. "
               "When the Spec leaves a choice open, or you meet one a maintainer would care about (what a user sees or does, "
               "behaviour, stored data, a public interface), and no answer above settles it: do not pick. Run "
               "`E=1 {helper} finish ask \"<the question: the options, numbered, and the one you recommend, with why>\"` and end. "
               "A choice of how, invisible to anyone (a name, an internal structure), is yours: log it with decision.")


def test_c5_a_repository_that_says_guided_asks_as_today():
    au, ap = autonomy(), autopilot()
    org = au.load(str(ROOT / "policy/autonomy.yml"))
    # The organisation's default is no longer guided, and a repository's own
    # `guided` still wins: it is always allowed.
    assert org["autopilot-mode"]["default"] != "guided"
    resolved = au.merge(org, {"autopilot-mode": "guided"})
    assert ap.mode_of(resolved) == "guided"
    assert ap.guided_spec("guided") == GUIDED_SPEC + ap.ASK_NOW
    assert ap.guided_work("guided", "E=1") == GUIDED_WORK.format(helper=ap.HELPER)
    w = work(ap, "guided")
    assert "do not pick" in w and "finish ask" in w
    assert "take the option you recommend" not in w
    assert "take the option you recommend" not in ap.prompt_spec("o/r", 7, PRD, mode="guided")
