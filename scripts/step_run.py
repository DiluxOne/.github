#!/usr/bin/env python3
"""What the table of the next step says, carried out or set beside today's
step (#1984, #2029). scripts/facts.py reads the item, scripts/step_table.py
decides; this is the only one of the three that acts.

  step_run.py run OWNER/NAME NUMBER
                       the item's one next step, carried out, or none: prints
                       {step, done, reason} as JSON. Only in a repository
                       whose `decision-engine` is `table` (repos.yml,
                       settings.py); in any other it reads nothing and
                       carries out nothing, and says so
  step_run.py beside OWNER/NAME NUMBER --today JSON
                       the table's step compared with the one today's code
                       takes: a line in table-differences.jsonl when they
                       differ. It writes nothing on GitHub and always exits
                       0: what went wrong is a `::warning::`
  step_run.py --test   its self-test

`run` exits 0 with its answer, whatever it is; 2 on a call it does not know.

beside: JSON is {by, what, why}: the pass that decided, its own word for what
it does, and its reason. TODAY says which of the table's steps each word is; a
caller may give `step`, a word of the table's, in the place of `what`. `none`
and `wait` are the same here: neither does anything. A word that is not known
is written as a difference, never guessed. The table is asked with the
longest times and no key `steps`, which only `run` writes. A line is

  {at, repo, number, by, today: {what, why},
   table: {step, why, fact, since, reason}, states: {fact: state}}

with the facts' states, never their values, and the reasons cut to 200
characters. It goes to the file TABLE_DIFFERENCES names, else to
table-differences.jsonl in the working directory. Its `gh` lets GraphQL
queries through and refuses anything else.

Environment: GH_TOKEN; TABLE_DIFFERENCES.
"""
import datetime
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import facts as facts_mod  # noqa: E402  the one reader of GitHub
import settings  # noqa: E402  decision_engine()
import step_table  # noqa: E402  the table

DIFFERENCES = "table-differences.jsonl"
IDLE = ("none", "wait")
# Which of the table's steps each word of today's passes is (autopilot.py
# sweep_step, sweep_start, and the sweep's own `dropped`). A round and a start
# are the same label on the issue, whose run tells them apart; what the
# answer to a drop is depends on what its group's checks say.
TODAY = {
    "": IDLE,
    "note": IDLE,
    "wait": IDLE,
    "update": ("update",),
    "continue": ("round", "start"),
    "rerun": ("run-check",),
    "dropped": ("round", "enqueue", "wait"),
    "start": ("start",),
    "say": ("ask",),
}


def clock():
    return datetime.datetime.now(datetime.timezone.utc)


# --- beside today's step ----------------------------------------------------------

def only_queries(call):
    """CALL (facts.run_gh), for GraphQL queries alone: anything else raises before it runs."""
    def ask(args, input=None):
        try:
            query = json.loads(input)["query"] if list(args) == ["api", "graphql", "--input", "-"] else ""
        except (KeyError, TypeError, ValueError):
            query = ""
        if not re.match(r"\s*query\b", str(query)) or re.search(r"\b(?:mutation|subscription)\b", str(query)):
            raise RuntimeError("only a query of GitHub's goes through here")
        return call(args, input=input)
    return ask


def agree(today, step):
    """Whether TODAY's answer is the table's STEP."""
    if "step" in today:
        same = IDLE if today["step"] in IDLE else (today["step"],)
    else:
        same = TODAY.get(today["what"], ())
    return step in same or (step in IDLE and bool(set(same) & set(IDLE)))


def answer_of(text):
    """TODAY's answer from its JSON; ValueError on one that says nothing."""
    found = json.loads(text)
    word = "step" if isinstance(found, dict) and "step" in found else "what"
    if not isinstance(found, dict) or not isinstance(found.get(word), str):
        raise ValueError("--today is {by, what, why}, `what` a word")
    return found


def beside(repo, number, today, gh, now):
    """The line that says where the table differs from TODAY's answer on the
    item; None when it does not."""
    facts = facts_mod.read_item(repo, number, only_queries(gh), now)
    said = step_table.decide(facts, facts_mod.waits(), {}, now)
    if agree(today, said["step"]):
        return None
    return {"at": facts_mod.stamp(now), "repo": repo, "number": int(number), "by": facts_mod.short(today.get("by"), 80),
            "today": {"what": facts_mod.short(today.get("step", today.get("what")), 80), "why": facts_mod.short(today.get("why"))},
            "table": {**said, "reason": facts_mod.short(said["reason"])}, "states": {name: one["state"] for name, one in facts.items()}}


def beside_command(argv):
    """`beside`: it never fails who calls it."""
    try:
        if len(argv) != 4 or argv[2] != "--today" or not re.fullmatch(r"[0-9]{1,9}", argv[1]):
            raise ValueError("beside OWNER/NAME NUMBER --today JSON")
        line = beside(argv[0], argv[1], answer_of(argv[3]), facts_mod.run_gh, clock())
        if line is None:
            return 0
        with open(os.environ.get("TABLE_DIFFERENCES") or DIFFERENCES, "a", encoding="utf-8") as out:
            out.write(json.dumps(line, ensure_ascii=False) + "\n")
        print(f"{line['repo']}#{line['number']}: the table says {line['table']['step']}, and today's step is {line['today']['what'] or 'nothing'}: {line['table']['reason']}")
    except Exception as err:  # noqa: BLE001  today's step goes on, whatever this one's fault is
        print(f"::warning::The table was not compared with today's step: {facts_mod.short(f'{type(err).__name__}: {err}')}")
    return 0


# --- the step, carried out -----------------------------------------------------------

def answered(step, done, reason):
    return {"step": step, "done": done, "reason": facts_mod.short(reason, 400)}


def run_command(repo, number):
    """`run`: what it prints."""
    engine = settings.decision_engine(repo)
    if engine != "table":
        return answered("none", False, f"`decision-engine` of {repo} is `{engine}`: the table carries out nothing there")
    return answered("none", False, "the table's steps are not carried out yet (#1984)")


# --- the self-test ---------------------------------------------------------------------

def self_test():
    failed = []

    def check(what, got, want):
        print(("ok   " if got == want else "FAIL ") + what)
        if got != want:
            failed.append(what)
            print(f"     got  {got!r}\n     want {want!r}")
    check("every word of today's is one of the table's steps", [w for w, steps in TODAY.items() if not steps or not set(steps) <= set(step_table.STEPS)], [])
    check("the same answer, by today's word or by the table's",
          [agree(t, s) for t, s in (({"what": "continue"}, "round"), ({"what": ""}, "wait"), ({"what": "dropped"}, "none"), ({"step": "wait"}, "none"), ({"step": "seal"}, "seal"))], [True] * 5)
    check("another answer, and a word that is not known",
          [agree(t, s) for t, s in (({"what": "update"}, "round"), ({"what": ""}, "ask"), ({"what": "?"}, "wait"), ({"step": "?"}, "none"))], [False] * 4)
    print("step_run self-test:", "FAIL" if failed else "ok")
    return 1 if failed else 0


def main(argv):
    if argv == ["--test"]:
        return self_test()
    if argv[:1] == ["beside"]:
        return beside_command(argv[1:])
    if argv[:1] == ["run"] and len(argv) == 3 and re.fullmatch(r"[0-9]{1,9}", argv[2]):
        print(json.dumps(run_command(argv[1], argv[2]), ensure_ascii=False))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
