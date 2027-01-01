#!/usr/bin/env python3
"""The one next step of an item, from its facts alone (#1984, #2028).

  step_table.py decide FILE [NUMBER] [--steps FILE] [--now TIME]
                       the step of the item whose facts FILE holds, as JSON:
                       what `facts.py read` printed, of one item, or of a
                       repository's with the item's NUMBER; --steps: the key
                       `steps` of its board, as JSON; --now: ISO, else now
  step_table.py --test its self-test

Exit 0; 2 on a file or a call it does not know.

decide(facts, waits, steps, now) -> {step, why, fact, since, reason}

Pure: it reads no GitHub, no file and no clock. `waits` is facts.waits()'s
(policy/waits.yml), `steps` the board's key of that name ({} with none).
`step` is one of STEPS; `why`, of a round alone, one of WHYS; `fact` and
`since` name what a wait or an ask lacks, and since when; `reason` says it in
words. A `now` that is no time raises ValueError. scripts/step_run.py calls it:
beside today's step in a repository at `decision-engine: compare`, and to carry
its step out in one at `table` (#2029).

ROWS holds the table, one list for each kind of item. The first row whose
facts (`when`) all answer as it asks gives the step. An answer that did not
come (`pending`, `unknown`, a fact the file lacks, a value this table does not
know) is never taken for another: when nothing else rules the row out, the
table stops there and waits for that fact.

What the engine tries is tried once while nothing changes: a row's step, then
its `then`; for an answer that did not come, or a wait, RUNGS of that fact.
Each one has the fact's longest time (policy/waits.yml) to change something;
with none left a person is asked, once. A fact whose longest time is `none`
waits as long as it takes.

The board's key `steps`, which step_run.py writes and nothing else does:

  {step, head, engine, facts, times, at, by, asked}

  step, head  the step, and the head it was for (null on an issue)
  facts       digest(facts) then: the names, the states and the values, never
              the times read, nor the reason of an `unknown`, which changes
              with each failure
  engine      the engine's commit that wrote it
  times       how many times that step was written for the same head, digest
              and engine
  at          when it was written the first of those times: a repeat raises
              `times` and leaves `at`
  by          the claim's random id; null once the step failed, so that the
              next call of step_run.py takes it again
  asked       the digest a person was asked about; it stays while `step` moves

A wait is written only where the key holds nothing of this head and digest, so
it never takes the place of a step that was tried.
"""
import collections
import datetime
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import facts as facts_mod  # noqa: E402  FACTS, STATES, waits(): no read of GitHub here

STEPS = ("none", "wait", "unaccept", "seal", "start", "round", "update", "run-check", "review", "respec", "decide", "enqueue", "ask")
# `answer`, a round for a person's answer, has no row: no fact says yet that
# one came (tests/table/bugs.yml, #1692).
WHYS = ("conflict", "drop", "checks", "review", "answer")
ISSUE, PULL = facts_mod.ISSUE, facts_mod.PULL

# The checks that say what another part of the engine judged: red, they are
# that part's answer, not the change's. The review and the decision are jobs of
# a workflow that is called, so GitHub names them after who calls it
# (`review / Claude review`); the verdict is dilux-gate's own check, by its
# whole name. A job of the change's that is only named like one is not one.
JUDGED = {"Claude review": "review", "Auto-merge decision": "decision", "Merge verdict": "decision"}
CALLED = ("Claude review", "Auto-merge decision")


# --- what a value says ----------------------------------------------------------
# Where one state says two things, the word for which: "no:dirty". None when
# the value says neither, which is no answer.

def of_merge_state(state, value):
    return "" if state == "yes" else value if value in ("dirty", "behind") else None


def judged(name):
    """Which part of the engine the check NAME is the answer of, or `others`."""
    caller, _, job = str(name).rpartition(" / ")
    return JUDGED.get(job, "others") if bool(caller) == (job in CALLED) else "others"


def of_checks(state, value):
    """Whose the red checks are: `others`, when one is the change's own, else
    `review` or `decision`, the engine's own judgement at this head."""
    if state == "yes":
        return ""
    if not isinstance(value, list) or not value:
        return None
    whose = {judged(name) for name in value}
    return "others" if "others" in whose else "review" if "review" in whose else "decision"


def of_spec(state, value):
    return "" if state == "no" else value if value in ("match", "changed", "unsealed") else None


def of_drop(state, value):
    """Who took it out of the merge queue, or for what."""
    if state == "no":
        return ""
    reason = str((value.get("reason") if isinstance(value, dict) else "") or "").lower()
    if not reason:
        return None
    if reason == "manual":
        by = value.get("by")
        return None if not by else "engine" if by in (facts_mod.org.APP, facts_mod.org.BOT) else "person"
    return "check" if reason in ("failed_checks", "ci_failure") else "other"


def of_what_is(state, value):
    """A fact that is there or not yet, never a `no`."""
    return "" if state == "yes" else None


SAYS = {"merge_state": of_merge_state, "checks_green": of_checks, "spec": of_spec, "dropped": of_drop, "head": of_what_is, "checks_finished": of_what_is}


def answer(facts, name):
    """What the fact NAME answers, as the rows ask for it: {"no", "no:dirty"};
    None when the answer did not come."""
    fact = facts.get(name)
    fact = fact if isinstance(fact, dict) else {}
    state = fact.get("state")
    if state not in ("yes", "no"):
        return None
    said = SAYS[name](state, fact.get("value")) if name in SAYS else ""
    return None if said is None else {state, f"{state}:{said}"}


# --- the table ----------------------------------------------------------------------

Row = collections.namedtuple("Row", "step why fact when then says")


def row(step, fact, says, when, why=None, then=()):
    """One row: its step (and a round's why); the fact the step is about,
    which a tried step waits on; what it says; the facts it depends on, each
    with the answers it asks for; the steps after its own, in order."""
    return Row(step, why, fact, {name: (asked,) if isinstance(asked, str) else tuple(asked) for name, asked in when.items()}, tuple(then), says)


# Of both kinds, first: it is over, or something has it already.
HELD = (
    ("needs_human", "a person has it"),
    ("claimed", "a person claimed it"),
    ("asked", "the autopilot asked a question, and its answer has not come"),
    ("round_running", "a round of the autopilot works on it"),
    ("model_limited", "a job of it waits for the model's usage limit"),
    ("rate_limited", "a job of it waits for GitHub's API rate limit"),
    ("infra_failed", "its last run failed for the infrastructure"),
)
FIRST = [
    row("none", "open", "it is closed", {"open": "no"}),
    row("wait", "board", "its board was edited by hand", {"open": "yes", "board": "no"}),
] + [row("wait", name, says, {"open": "yes", "board": "yes", name: "yes"}) for name, says in HELD]
# What every row after those depends on: nothing has the item.
FREE = {"open": "yes", "board": "yes", **{name: "no" for name, _ in HELD}}

TAKEN = {**FREE, "accepted": "yes", "accepted_by_decider": "yes", "prd_sealed": "yes"}
WORKABLE = {**TAKEN, "held": "no", "blocked": "no", "parts_open": "no"}
OURS = {**FREE, "autopilots": "yes", "draft": "no", "queued": "no", "head": "yes"}
GOOD = {**OURS, "merge_state": "yes", "required_started": "yes", "dropped": "no", "checks_finished": "yes"}
REVIEWED = {**GOOD, "review": "yes"}

ROWS = {
    ISSUE: FIRST + [
        row("none", "accepted", "nobody accepted it", {**FREE, "accepted": "no"}),
        row("unaccept", "accepted_by_decider", "who accepted it does not decide here", {**FREE, "accepted": "yes", "accepted_by_decider": "no"}),
        row("unaccept", "prd_sealed", "its PRD is not the one sealed when it was accepted",
            {**FREE, "accepted": "yes", "accepted_by_decider": "yes", "prd_sealed": "no"}),
        row("wait", "held", "a person holds it", {**TAKEN, "held": "yes"}),
        row("wait", "blocked", "an issue it depends on is not done", {**TAKEN, "held": "no", "blocked": "yes"}),
        row("wait", "parts_open", "a part of it is open", {**TAKEN, "held": "no", "blocked": "no", "parts_open": "yes"}),
        row("respec", "spec", "its Spec changed since it was sealed, with its pull request open",
            {**WORKABLE, "spec": "yes:changed", "pull_request": "yes"}),
        row("wait", "continue_asked", "the autopilot was asked to go on, and no run took it", {**WORKABLE, "continue_asked": "yes"}),
        row("none", "pull_request", "its pull request has its own next step", {**WORKABLE, "continue_asked": "no", "pull_request": "yes"}),
        row("start", "pull_request", "it is accepted, sealed and free, with no pull request",
            {**WORKABLE, "continue_asked": "no", "pull_request": "no"}),
    ],
    PULL: FIRST + [
        # GitHub starts no run of a pull request in conflict: before its checks.
        row("round", "merge_state", "it conflicts with its base", {**OURS, "merge_state": "no:dirty"}, why="conflict", then=("start",)),
        # Of anybody's pull request, before `autopilots`: with no push to a
        # branch that is not the engine's, a person then finds why.
        row("run-check", "required_started", "GitHub could not start a workflow its base requires",
            {**FREE, "draft": "no", "head": "yes", "merge_state": ("yes", "no:behind"), "required_started": "no"}),
        row("none", "autopilots", "it is not the autopilot's", {**FREE, "autopilots": "no"}),
        # A draft too, as today's sweep does (#563): GitHub merges the base in,
        # with no model. Never under a run: FREE asks that no round works on it.
        row("update", "merge_state", "it is behind its base", {**FREE, "autopilots": "yes", "queued": "no", "head": "yes", "merge_state": "no:behind"}),
        row("wait", "draft", "it is a draft: the run of its issue works on it", {**FREE, "autopilots": "yes", "draft": "yes"}),
        row("wait", "queued", "it is in the merge queue", {**FREE, "autopilots": "yes", "draft": "no", "queued": "yes"}),
        # Before the checks at its head: the drop is of its merge group.
        row("wait", "dropped", "a person took it out of the merge queue", {**OURS, "merge_state": "yes", "required_started": "yes", "dropped": "yes:person"}),
        row("round", "dropped", "the merge queue dropped it for a check of its group",
            {**OURS, "merge_state": "yes", "required_started": "yes", "dropped": "yes:check"}, why="drop", then=("start",)),
        row("enqueue", "dropped", "the merge queue dropped it with no check of its own failed",
            {**OURS, "merge_state": "yes", "required_started": "yes", "dropped": ("yes:other", "yes:engine")}),
        row("round", "checks_green", "a check failed at its head", {**GOOD, "checks_green": "no:others"}, why="checks", then=("run-check",)),
        row("round", "review", "the review blocks it at its head",
            {**GOOD, "checks_green": ("yes", "no:review", "no:decision"), "review": "no"}, why="review", then=("review",)),
        row("review", "checks_green", "the review's check is red, and its verdict does not block", {**REVIEWED, "checks_green": "no:review"}),
        row("decide", "decision", "everything is green, and its merge decision asked a person or failed",
            {**REVIEWED, "checks_green": ("yes", "no:decision"), "decision": "no"}),
        row("decide", "checks_green", "its merge decision merges it, and what the engine judged at its head is red",
            {**REVIEWED, "checks_green": "no:decision", "decision": "yes"}),
        row("enqueue", "decision", "everything is green, and its merge decision merges it",
            {**REVIEWED, "checks_green": "yes", "decision": "yes"}, then=("decide",)),
    ],
}

# The engine's own steps for an answer that did not come, or a wait that is
# past its longest time, in order. A fact that is not here has none.
RUNGS = {
    "infra_failed": ("start",),
    "round_running": ("start",),
    "prd_sealed": ("seal",),
    "continue_asked": ("start",),
    "draft": ("start",),
    "merge_state": ("update",),
    "checks_finished": ("run-check",),
    "checks_green": ("run-check",),
    "required_started": ("run-check",),
    "review": ("review",),
    "decision": ("decide",),
}
# A limit's own: the step of the job it stopped; a round or a run, `start`.
LIMITED = ("model_limited", "rate_limited")
LIMITED_JOBS = {"review": "review", "decision": "decide"}
# Never on a branch that is not the autopilot's.
ON_THE_BRANCH = ("round", "update", "start")


def rungs(facts, kind, name):
    fact = facts.get(name) if isinstance(facts.get(name), dict) else {}
    if name in LIMITED:
        value = fact.get("value")
        # A limit that was not read stopped no job anyone knows of.
        out = (LIMITED_JOBS.get(value.get("job") if isinstance(value, dict) else None, "start"),) if fact.get("state") == "yes" else ()
    else:
        out = RUNGS.get(name, ())
    if fact.get("state") != "pending":
        # A seal that could not be read may be there: it is not written over.
        out = tuple(step for step in out if step != "seal")
    if kind == PULL and "yes" not in (answer(facts, "autopilots") or ()):
        out = tuple(step for step in out if step not in ON_THE_BRANCH)
    return out


# --- the decision -------------------------------------------------------------------

def digest(facts):
    """What the facts say, as one short text: names, states and values. Not
    when each was read or became so, nor why one is `unknown`."""
    said = []
    for name in sorted(facts):
        fact = facts[name] if isinstance(facts[name], dict) else {}
        state = fact.get("state") if fact.get("state") in facts_mod.STATES else "unknown"
        said.append([name, state, None if state == "unknown" else fact.get("value")])
    return hashlib.sha256(json.dumps(said, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def when_of(text):
    """The time TEXT says (ISO, or a datetime), None when it says none."""
    if not isinstance(text, datetime.datetime):
        try:
            text = datetime.datetime.fromisoformat(re.sub(r"[zZ]$", "+00:00", str(text or "")))
        except ValueError:
            return None
    return text if text.tzinfo else text.replace(tzinfo=datetime.timezone.utc)


def kind_of(facts):
    """Which item's facts these are: facts.py always gives a kind's facts
    whole, so one of a pull request alone tells. With only those both kinds
    have it says an issue, whose own rows that act all ask for `accepted`."""
    return PULL if any(facts_mod.FACTS[name].of == (PULL,) for name in facts if name in facts_mod.FACTS) else ISSUE


def longest(waits, name):
    """(minutes, or None when it has no longest time; whether they count from
    the limit's reset)."""
    limit = (waits.get("facts") or {}).get(name, waits["default"])
    if limit == "none":
        return None, False
    return (limit["after-reset"], True) if isinstance(limit, dict) else (limit, False)


def words(value):
    """A fact's value, short, for a reason."""
    if value in (None, "", [], {}):
        return ""
    return facts_mod.short(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False), 160)


def decide(facts, waits, steps, now):
    """The one next step of the item whose FACTS these are."""
    asked_at, now = now, when_of(now)
    if now is None:
        raise ValueError(f"`now` is no time: {asked_at!r}")
    facts, steps = facts if isinstance(facts, dict) else {}, steps if isinstance(steps, dict) else {}
    kind = kind_of(facts)
    for one in ROWS[kind]:
        missing = None
        for name, asked in one.when.items():
            said = answer(facts, name)
            if said is None:
                missing = missing or name
            elif not said & set(asked):
                break
        else:
            if missing:
                state = (facts.get(missing) or {}).get("state") if isinstance(facts.get(missing), dict) else None
                says = f"`{missing}` is not there yet" if state == "pending" else f"`{missing}` could not be told"
                return climbed(facts, waits, steps, now, missing, says, rungs(facts, kind, missing))
            if one.step == "none":
                return given("none", one.says)
            if one.step == "wait":
                return climbed(facts, waits, steps, now, one.fact, one.says, rungs(facts, kind, one.fact))
            return climbed(facts, waits, steps, now, one.fact, one.says, (one.step, *one.then), one)
    # ROWS leaves nothing out (the self-test holds it): with a table that
    # did, nothing is done and a person hears of it.
    return given("ask", "no row of the table answers for it", fact="open", since=facts_mod.stamp(now))


def given(step, reason, why=None, fact=None, since=None):
    return {"step": step, "why": why, "fact": fact, "since": since, "reason": reason}


def climbed(facts, waits, steps, now, name, says, ladder, acts=None):
    """The step for the fact NAME: LADDER's first when a row ACTS; else a
    wait, then each one of LADDER once the fact, or the step tried before it,
    had its longest time; then a person, once."""
    fact = facts.get(name) if isinstance(facts.get(name), dict) else {}
    said_now = digest(facts)
    head = facts["head"].get("value") if isinstance(facts.get("head"), dict) else None
    same = (steps.get("head") or None) == (head or None) and steps.get("facts") == said_now
    tried = ladder.index(steps["step"]) if same and steps.get("step") in ladder else -1
    asked = bool(steps.get("asked")) and steps["asked"] == said_now
    detail = words(fact.get("value"))
    says = f"{says} ({detail})" if detail else says
    if acts and tried < 0 and not asked:
        return given(acts.step, says, acts.why)

    written = when_of(steps.get("at"))
    if tried >= 0:
        since = written or now
    else:
        # A fact that does not say since when counts from what the board wrote
        # while the facts said the same: a step tried before they changed says
        # nothing of how long this one is missing.
        since = when_of(fact.get("since")) or (written if same else None) or now
    minutes, from_reset = longest(waits, name)
    count = since
    if from_reset and tried < 0 and isinstance(fact.get("value"), dict):
        count = when_of(fact["value"].get("reset")) or since
    stamp = facts_mod.stamp(since)
    waited = f"{says}; `{steps['step']}` was tried at {stamp}" if tried >= 0 else says
    if asked:
        return given("wait", f"{waited}: a person was asked", fact=name, since=stamp)
    if minutes is None:
        return given("wait", f"{waited}: it has no longest time", fact=name, since=stamp)
    if now - count < datetime.timedelta(minutes=minutes):
        return given("wait", f"{waited}: until {facts_mod.stamp(count + datetime.timedelta(minutes=minutes))}", fact=name, since=stamp)
    if tried + 1 < len(ladder):
        return given(ladder[tried + 1], f"{waited}: past its {minutes} minutes")
    return given("ask", f"{waited}: past its {minutes} minutes, and the engine has nothing left to try", fact=name, since=stamp)


# --- the command ----------------------------------------------------------------------

def read_json(path):
    with open(path, encoding="utf-8") as f:
        found = json.load(f)
    if not isinstance(found, dict):
        raise ValueError(f"{path} holds no object")
    return found


def decide_command(argv, now):
    """(exit code, what to print) of `decide`."""
    where, options, rest = [], {}, list(argv)
    while rest:
        one = rest.pop(0)
        if one in ("--steps", "--now") and rest:
            options[one] = rest.pop(0)
        elif one.startswith("--"):
            return 2, f"{one} is no option, or lacks its value"
        else:
            where.append(one)
    if len(where) not in (1, 2):
        return 2, "decide takes a file, and the item's number when it holds a repository's"
    now = when_of(options.get("--now", now))
    if now is None:
        return 2, "--now is no time: 2026-01-02T03:04:05Z"
    try:
        found = read_json(where[0])
        steps = read_json(options["--steps"]) if "--steps" in options else {}
        waits = facts_mod.waits()
    except (OSError, ValueError) as err:
        return 2, f"it could not be read: {facts_mod.short(err)}"
    item = found
    if len(where) == 2:
        item = found.get(where[1])
        if not isinstance(item, dict):
            return 2, f"{where[0]} has no item {where[1]}"
    if not set(item) & set(facts_mod.FACTS):
        return 2, f"{where[0]} holds no item's facts" + ("" if len(where) == 2 else ": a repository's needs the item's number")
    return 0, json.dumps(decide(item, waits, steps, now), indent=2, ensure_ascii=False)


# --- the self-test ----------------------------------------------------------------------

# One value for each answer a row can ask for beyond the state.
VALUES = {"merge_state": {"dirty": "dirty", "behind": "behind"}, "spec": {"match": "match", "changed": "changed", "unsealed": "unsealed"},
          "checks_green": {"others": ["unit"], "review": ["review / Claude review"], "decision": ["Merge verdict"]},
          "dropped": {"person": {"reason": "manual", "by": "ann"}, "check": {"reason": "failed_checks", "by": "q"},
                      "other": {"reason": "queue_cleared", "by": "q"}, "engine": {"reason": "manual", "by": facts_mod.org.APP}}}


def fact_that(name, asked, now):
    state, _, said = asked.partition(":")
    return facts_mod.said(state, VALUES.get(name, {}).get(said), None, now)


def every_answer(name):
    """Each answer NAME can give, as a row asks for it."""
    each = [f"{state}:{said}" for state in ("yes", "no") for said in ("", *VALUES.get(name, ()))]
    return [one for one in each if one in (answer({name: fact_that(name, one, None)}, name) or ())]


def self_test():
    failed = []

    def check(what, got, want):
        print(("ok   " if got == want else "FAIL ") + what)
        if got != want:
            failed.append(what)
            print(f"     got  {got!r}\n     want {want!r}")
    now, waits = "2026-01-02T03:04:05Z", facts_mod.waits()
    rows = [(kind, one) for kind in ROWS for one in ROWS[kind]]
    check("every step, why and fact of the table is one there is",
          [one for kind, one in rows if one.step not in STEPS or not set(one.then) <= set(STEPS) or (one.step == "round") != (one.why in WHYS)
           or any(name not in facts_mod.FACTS or kind not in facts_mod.FACTS[name].of for name in (*one.when, one.fact))], [])
    check("every rung is a step, of a fact", [n for n in RUNGS if n not in facts_mod.FACTS or not set(RUNGS[n]) <= set(STEPS)], [])
    check("no row asks for an answer that did not come, nor for one no value gives",
          [(one.says, name) for _, one in rows for name, asked in one.when.items() if not all(any(a in (one, one.split(":")[0]) for one in every_answer(name)) for a in asked)], [])

    # Every combination of answers has a row: walked as a tree, each fact
    # answered only once a row asks for it.
    def uncovered(kind, facts):
        for one in ROWS[kind]:
            ruled_out = open_ = None
            for name, asked in one.when.items():
                if name not in facts:
                    open_ = open_ or name
                elif not answer(facts, name) & set(asked):
                    ruled_out = name
                    break
            if ruled_out:
                continue
            if open_:
                return [gap for said in every_answer(open_) for gap in uncovered(kind, {**facts, open_: fact_that(open_, said, now)})]
            return []
        return [facts]
    check("every combination of answers has its row", [len(uncovered(kind, {})) for kind in ROWS], [0, 0])

    free = {name: fact_that(name, asked[0], now) for name, asked in ROWS[ISSUE][-1].when.items()}
    check("an accepted issue with nothing in its way starts", decide(free, waits, {}, now)["step"], "start")
    check("nothing read: a wait, never a step", [decide(f, waits, {}, now)["step"] for f in ({}, {"open": 3}, None)], ["wait"] * 3)
    check("the digest is of what the facts say, not of when nor why",
          [digest({"open": facts_mod.said(state, value, since, at)}) == digest({"open": facts_mod.said("unknown", "HTTP 502", None, now)})
           for state, value, since, at in (("unknown", "HTTP 504", now, "x"), ("yes", None, None, now))], [True, False])
    check("a call it does not know", [decide_command(argv, now)[0] for argv in ([], ["a", "1", "2"], ["/nowhere"], ["a", "--steps"], ["a", "--now", "x"])], [2] * 5)
    check("the engine's own checks, by their names", [of_checks("no", v) for v in (["a / review / Claude review", "Merge verdict"], ["Merge verdict"], ["Merge verdict", "unit"], None)],
          ["review", "decision", "others", None])
    print("step_table self-test:", "FAIL" if failed else "ok")
    return 1 if failed else 0


def main(argv):
    if argv == ["--test"]:
        return self_test()
    if argv[:1] == ["decide"]:
        code, text = decide_command(argv[1:], datetime.datetime.now(datetime.timezone.utc))
        print(text, file=sys.stderr if code else sys.stdout)
        return code
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
