#!/usr/bin/env python3
"""The one next step of an item, from its facts alone (#1984, #2028).

  step_table.py decide FILE [NUMBER] [--steps FILE] [--now TIME] [--engine SHA]
                       the step of the item whose facts FILE holds, as JSON:
                       what `facts.py read` printed, of one item, or of a
                       repository's with the item's NUMBER; --steps: the key
                       `steps` of its board, as JSON; --now: ISO, else now;
                       --engine: the commit of the engine that asks, else
                       these scripts' own
  step_table.py --test its self-test

Exit 0; 2 on a file or a call it does not know.

decide(facts, waits, steps, now, engine=None) -> {step, why, fact, since,
reason}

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
table stops there and waits for that fact. A merge decision that ended in a
wait did come, though facts.py says `pending` of it: nothing but another
decision changes it, so it is a `no`, decided again once the rows before its
own are passed (#2113).

What the engine tries is tried once while nothing changes: a row's step, then
its `then`; for an answer that did not come, or a wait, RUNGS of that fact.
Each one has the fact's longest time (policy/waits.yml) to change something;
with none left a person is asked, once. A fact whose longest time is `none`
waits as long as it takes. What a tried step gets is the fact's `tried` time
where the policy has one, and a fact that could not be told (`unknown`) is
waited for its `unread` time where it has one: `main_red` waits for main's fix
as long as it takes, and for a read that fails only so long (#2117).

`engine` is the commit of the engine that asks. A step the board says another
engine wrote is not one tried: what a newer release may mend is tried again
under it. A person asked about the same facts is not asked again for a
release: the new engine's step is tried, and then it waits. With none given,
as step_run.py asks today, a step is one tried whichever engine wrote it.

The board's key `steps`, which step_run.py writes and nothing else does:

  {step, head, engine, facts, times, at, by, asked}

  step, head  the step, and the head it was for (null on an issue)
  facts       digest(facts) then: the names, the states and the values, never
              the times read, nor the reason of an `unknown`, which changes
              with each failure, nor how many runs and rounds are done, which
              the step itself changes: only whether one is left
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
WHYS = ("conflict", "drop", "checks", "review", "answer")
ISSUE, PULL = facts_mod.ISSUE, facts_mod.PULL

# Which part of the engine a red check is the answer of (facts.py judged).
JUDGED, judged = facts_mod.JUDGED, facts_mod.judged
# What a step itself counts up: only whether one is left is in the digest, or
# each round would make the next one look like the first.
COUNTED = ("runs", "rounds", "drop_rounds")


# --- what a value says ----------------------------------------------------------
# Where one state says two things, the word for which: "no:dirty". None when
# the value says neither, which is no answer.

def of_merge_state(state, value):
    return "" if state == "yes" else value if value in ("dirty", "behind") else None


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
    # Whose check failed, once the engine has read it: until then its own.
    return "check" if reason in ("failed_checks", "ci_failure") and value.get("check") != "other" else "other"


def of_what_is(state, value):
    """A fact that is there or not yet, never a `no`."""
    return "" if state == "yes" else None


def one_of(state, words, key=None):
    """What says a value that is there with STATE: one of WORDS, itself or
    under KEY."""
    def of(now, value):
        if now != state:
            return ""
        said = value.get(key) if key and isinstance(value, dict) else None if key else value
        return said if isinstance(said, str) and said in words else None
    return of


def of_issue(state, value):
    """An acceptance this pull request waited for, or one it had."""
    if state == "no":
        return ""
    waited = value.get("waited") if isinstance(value, dict) else None
    return None if not isinstance(waited, bool) else "waited" if waited else ""


# Why a stop of the engine's own is over.
STOPS = ("older", "limit", "setup", "answered")
SAYS = {"merge_state": of_merge_state, "checks_green": of_checks, "spec": of_spec, "dropped": of_drop, "head": of_what_is, "checks_finished": of_what_is,
        "stop_over": one_of("yes", STOPS), "complete": one_of("no", ("answered", "waiting")), "split": one_of("yes", ("open", "done")),
        "dependabot": one_of("yes", ("open", "closed", "merged", "duplicate"), "now"), "named_by": one_of("yes", ("open", "merged"), "now"), "issue_accepted": of_issue,
        "failure": one_of("yes", facts_mod.CAUSES, "why"), "verdict": one_of("no", ("fixable", "old", "person"), "why"),
        "judged": one_of("no", ("range", "criteria", "second", "spec"))}
# The one `pending` that is an answer, by its fact and its value: a merge
# decision that ended in a wait (facts.DECISIONS). One not made yet has no
# value, and one that waits on another repository says `elsewhere`.
ENDED_IN_A_WAIT = ("decision", "wait")


def answer(facts, name):
    """What the fact NAME answers, as the rows ask for it: {"no", "no:dirty"};
    None when the answer did not come."""
    fact = facts.get(name)
    fact = fact if isinstance(fact, dict) else {}
    state = fact.get("state")
    if state == "pending" and (name, fact.get("value")) == ENDED_IN_A_WAIT:
        state = "no"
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
    # A person's label, or a stop of the engine's that stands. The rows below
    # do not ask for `needs_human` again: with one that is over, they answer.
    row("wait", "needs_human", "a person has it", {"open": "yes", "board": "yes", "needs_human": "yes", "stop_over": "no"}),
] + [row("wait", name, says, {"open": "yes", "board": "yes", name: "yes"}) for name, says in HELD]
# What every row after those depends on: nothing has the item.
FREE = {"open": "yes", "board": "yes", **{name: "no" for name, _ in HELD}}
ANSWERED = {"needs_human": "yes", "stop_over": "yes:answered"}

# An issue.
SEALED = {**FREE, "accepted": "yes", "accepted_by_decider": "yes", "prd_sealed": "yes"}
TAKEN = {**SEALED, "complete": "yes"}
WHOLE = {**TAKEN, "held": "no", "blocked": "no", "parts_open": "no"}
WORKABLE = {**WHOLE, "split": "no", "dependabot": ("no", "yes:open", "yes:closed"), "named_by": ("no", "yes:open")}
STARTS = {**WORKABLE, "continue_asked": "no", "pull_request": "no", "named_by": "no", "closed_by_person": "no", "core": "no"}

# A pull request of the autopilot's, for an issue that is accepted.
MINE = {**FREE, "autopilots": "yes", "names_issue": "yes", "issue_accepted": "yes"}
OURS = {**MINE, "draft": "no", "queued": "no", "head": "yes"}
MERGES = {**OURS, "merge_state": "yes", "required_started": "yes"}
# The verdict before the checks: one that alone never ended is decided again.
GOOD = {**MERGES, "dropped": "no", "verdict": ("yes", "no:fixable", "no:old", "no:person"), "checks_finished": "yes"}
RED = {**GOOD, "checks_green": "no:others"}
REVIEWED = {**GOOD, "checks_green": ("yes", "no:review", "no:decision"), "review": "yes"}
JUDGED_ALL = {**REVIEWED, "judged": "yes"}
DECIDED = {**JUDGED_ALL, "checks_green": ("yes", "no:decision")}


def fixed(fact, says, when, why, then):
    """A fix round for FACT, while the pull request has a run and a round
    left; with none, a wait that ends in one question."""
    return [row("wait", "runs", f"{says}, and its runs are spent", {**when, "runs": "no"}),
            row("wait", "rounds", f"{says}, and its fix rounds are spent", {**when, "runs": "yes", "rounds": "no"}),
            row("round", fact, says, {**when, "runs": "yes", "rounds": "yes"}, why=why, then=then)]


def drafted(unfinished):
    """A draft that is not finished: the run of its issue works on it, and
    starts again when it stood still, while one is left."""
    return [row("wait", "runs", "it is a draft, and its runs are spent", {**MINE, "draft": "yes", **unfinished, "runs": "no"}),
            row("wait", "draft", "it is a draft: the run of its issue works on it", {**MINE, "draft": "yes", **unfinished, "runs": "yes"})]


ROWS = {
    ISSUE: FIRST + [
        row("none", "accepted", "nobody accepted it", {**FREE, "accepted": "no"}),
        row("unaccept", "accepted_by_decider", "who accepted it does not decide here", {**FREE, "accepted": "yes", "accepted_by_decider": "no"}),
        row("unaccept", "prd_sealed", "its PRD is not the one sealed when it was accepted",
            {**FREE, "accepted": "yes", "accepted_by_decider": "yes", "prd_sealed": "no"}),
        row("seal", "complete", "it was incomplete, and somebody who decides answered what was missing", {**SEALED, "complete": "no:answered"}),
        row("wait", "complete", "it is incomplete, and nobody who decides answered yet", {**SEALED, "complete": "no:waiting"}),
        row("wait", "held", "a person holds it", {**TAKEN, "held": "yes"}),
        row("wait", "blocked", "an issue it depends on is not done", {**TAKEN, "held": "no", "blocked": "yes"}),
        row("wait", "parts_open", "a part of it is open", {**TAKEN, "held": "no", "blocked": "no", "parts_open": "yes"}),
        # Its parts did the work: it never starts whole again.
        row("none", "split", "its parts are done, and its end closes it", {**WHOLE, "split": "yes:done"}),
        row("wait", "split", "it was split, and a part of it is not done", {**WHOLE, "split": "yes:open"}),
        row("none", "dependabot", "Dependabot's pull request merged, or an older issue is for the same group",
            {**WHOLE, "split": "no", "dependabot": ("yes:merged", "yes:duplicate")}),
        row("none", "named_by", "its pull request merged, and GitHub had not linked the two",
            {**WHOLE, "split": "no", "dependabot": ("no", "yes:open", "yes:closed"), "named_by": "yes:merged"}),
        row("respec", "spec", "its Spec changed since it was sealed, with its pull request open",
            {**WORKABLE, "spec": "yes:changed", "pull_request": "yes"}),
        row("wait", "continue_asked", "the autopilot was asked to go on, and no run took it", {**WORKABLE, "continue_asked": "yes"}),
        row("none", "pull_request", "its pull request has its own next step", {**WORKABLE, "continue_asked": "no", "pull_request": "yes"}),
        row("none", "named_by", "its pull request, which GitHub did not link, has its own next step",
            {**WORKABLE, "continue_asked": "no", "pull_request": "no", "named_by": "yes:open"}),
        row("wait", "closed_by_person", "its pull request was closed unmerged, and nobody who decides said to go on since",
            {**WORKABLE, "continue_asked": "no", "pull_request": "no", "named_by": "no", "closed_by_person": "yes"}),
        row("wait", "core", "another item holds the engine's core",
            {**WORKABLE, "continue_asked": "no", "pull_request": "no", "named_by": "no", "closed_by_person": "no", "core": "yes"}),
        row("start", "pull_request", "it is accepted and sealed, with no pull request, and the engine's stop of it is over",
            {**STARTS, "needs_human": "yes", "stop_over": tuple(f"yes:{why}" for why in STOPS)}),
        # The last one: what an issue nothing stops answers, whole.
        row("start", "pull_request", "it is accepted, sealed and free, with no pull request", {**STARTS, "needs_human": "no"}),
    ],
    PULL: FIRST + [
        # Nothing is done on the autopilot's own before its issue is told and accepted.
        row("wait", "names_issue", "no issue it is for can be told", {**FREE, "autopilots": "yes", "names_issue": "no"}),
        row("wait", "issue_accepted", "its issue is not accepted", {**FREE, "autopilots": "yes", "names_issue": "yes", "issue_accepted": "no"}),
        row("start", "issue_accepted", "it waited for its issue to be accepted, and it is", {**MINE, "issue_accepted": "yes:waited"}),
        # Of anybody's pull request: with no push to a branch that is not the
        # engine's, a person then finds why. A sync's own gets a new head first.
        row("run-check", "required_started", "GitHub could not start a workflow its base requires",
            {**FREE, "draft": "no", "head": "yes", "merge_state": ("yes", "no:behind"), "required_started": "no", "sync": "no"}),
        row("run-check", "required_started", "GitHub could not start a workflow its base requires",
            {**FREE, "draft": "no", "head": "yes", "merge_state": ("yes", "no:behind"), "required_started": "no", "sync": "yes"}, then=("update",)),
        row("review", "judged", "its review judged an empty range", {**FREE, "autopilots": "no", "sync": "yes", "judged": "no:range"}),
        row("none", "autopilots", "it is not the autopilot's", {**FREE, "autopilots": "no"}),
        row("start", "stop_over", "somebody who decides answered its stop", {**MINE, **ANSWERED, "draft": "yes"}),
        # The answer gives the round, whatever is spent.
        row("round", "stop_over", "somebody who decides answered its stop", {**OURS, **ANSWERED}, why="answer", then=("start",)),
        # GitHub starts no run of a pull request in conflict: before its checks.
        row("round", "merge_state", "it conflicts with its base", {**OURS, "merge_state": "no:dirty"}, why="conflict", then=("start",)),
        # A draft too, as today's sweep does (#563): GitHub merges the base in,
        # with no model. Never under a run: FREE asks that no round works on it.
        row("update", "merge_state", "it is behind its base", {**MINE, "queued": "no", "head": "yes", "merge_state": "no:behind"}),
        # At the cap too: the checks and the finish are all that is left.
        row("start", "draft", "it is a draft with every criterion met and nothing red", {**MINE, "draft": "yes", "criteria": "yes", "failure": "no"}),
    ] + drafted({"criteria": "no"}) + drafted({"criteria": "yes", "failure": tuple(f"yes:{why}" for why in facts_mod.CAUSES)}) + [
        row("wait", "queued", "it is in the merge queue", {**MINE, "draft": "no", "queued": "yes"}),
        # Before the checks at its head: the drop is of its merge group.
        row("wait", "dropped", "a person took it out of the merge queue", {**MERGES, "dropped": "yes:person"}),
        row("wait", "drop_rounds", "the merge queue dropped it for a check of its group, and its rounds are spent",
            {**MERGES, "dropped": "yes:check", "drop_rounds": "no"}),
        row("round", "dropped", "the merge queue dropped it for a check of its group", {**MERGES, "dropped": "yes:check", "drop_rounds": "yes"},
            why="drop", then=("start",)),
        row("enqueue", "dropped", "the merge queue dropped it with no check of its own failed", {**MERGES, "dropped": ("yes:other", "yes:engine")}),
        row("wait", "main_red", "its red checks are red on the default branch too", {**RED, "main_red": "yes"}),
        row("update", "failure", "a check failed, in a run too old for GitHub to run again", {**RED, "main_red": "no", "failure": "yes:old"}, then=("start",)),
        row("wait", "failure", "GitHub's API rate limit stopped a check", {**RED, "main_red": "no", "failure": "yes:limit"}),
        row("run-check", "failure", "a check was cancelled, or its set-up failed", {**RED, "main_red": "no", "failure": ("yes:cancelled", "yes:setup")}, then=("start",)),
    ] + fixed("checks_green", "a check failed at its head", {**RED, "main_red": "no", "failure": ("yes:own", "no")}, "checks", ("run-check",))
    + fixed("review", "the review blocks it at its head", {**REVIEWED, "review": "no"}, "review", ("review",)) + [
        row("review", "judged", "the review at its head did not judge all there is now",
            {**REVIEWED, "judged": ("no:range", "no:criteria", "no:second", "no:spec")}, then=("decide",)),
        row("review", "checks_green", "the review's check is red, and its verdict does not block", {**JUDGED_ALL, "checks_green": "no:review"}),
    ] + fixed("verdict", "the merge verdict refuses what a round can fix", {**DECIDED, "verdict": "no:fixable"}, "review", ("decide",)) + [
        row("decide", "verdict", "the merge verdict refuses it, and what it judged may have changed", {**DECIDED, "verdict": ("no:old", "no:person")}),
        row("decide", "decision", "everything is green, and its merge decision asked a person, failed or waited", {**DECIDED, "verdict": "yes", "decision": "no"}),
        row("decide", "checks_green", "its merge decision merges it, and what the engine judged at its head is red",
            {**DECIDED, "verdict": "yes", "checks_green": "no:decision", "decision": "yes"}),
        row("enqueue", "decision", "everything is green, and its merge decision merges it",
            {**DECIDED, "verdict": "yes", "checks_green": "yes", "decision": "yes"}, then=("decide",)),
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
    "failure": ("run-check",),
    "verdict": ("decide",),
    "review": ("review",),
    "judged": ("review",),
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
    when each was read or became so, nor why one is `unknown`, nor how many
    of what a step counts up are done."""
    said = []
    for name in sorted(facts):
        fact = facts[name] if isinstance(facts[name], dict) else {}
        state = state_of(fact)
        said.append([name, state, None if state == "unknown" or name in COUNTED else fact.get("value")])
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


def state_of(fact):
    """FACT's state; `unknown` when it says none there is."""
    state = fact.get("state") if isinstance(fact, dict) else None
    return state if state in facts_mod.STATES else "unknown"


def longest(waits, name, tried=False, unread=False):
    """(minutes, or None when it has no longest time; whether they count from
    the limit's reset). TRIED: of a step tried for the fact, which may have
    its own; UNREAD: of a fact that could not be told, which may too."""
    for on, key in ((tried, "tried"), (unread, "unread")):
        if on and name in (waits.get(key) or {}):
            return waits[key][name], False
    limit = (waits.get("facts") or {}).get(name, waits["default"])
    if limit == "none":
        return None, False
    return (limit["after-reset"], True) if isinstance(limit, dict) else (limit, False)


def words(value):
    """A fact's value, short, for a reason."""
    if value in (None, "", [], {}):
        return ""
    return facts_mod.short(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False), 160)


def decide(facts, waits, steps, now, engine=None):
    """The one next step of the item whose FACTS these are, as ENGINE, the
    commit of the engine that asks, gives it."""
    asked_at, now = now, when_of(now)
    if now is None:
        raise ValueError(f"`now` is no time: {asked_at!r}")
    facts, steps = facts if isinstance(facts, dict) else {}, steps if isinstance(steps, dict) else {}
    kind, answers = kind_of(facts), {}
    for one in ROWS[kind]:
        missing = None
        for name, asked in one.when.items():
            if name not in answers:
                answers[name] = answer(facts, name)
            said = answers[name]
            if said is None:
                missing = missing or name
            elif not said & set(asked):
                break
        else:
            if missing:
                state = (facts.get(missing) or {}).get("state") if isinstance(facts.get(missing), dict) else None
                says = f"`{missing}` is not there yet" if state == "pending" else f"`{missing}` could not be told"
                return climbed(facts, waits, steps, now, engine, missing, says, rungs(facts, kind, missing))
            if one.step == "none":
                return given("none", one.says)
            if one.step == "wait":
                return climbed(facts, waits, steps, now, engine, one.fact, one.says, rungs(facts, kind, one.fact))
            return climbed(facts, waits, steps, now, engine, one.fact, one.says, (one.step, *one.then), one)
    # ROWS leaves nothing out (the self-test holds it): with a table that
    # did, nothing is done and a person hears of it.
    return given("ask", "no row of the table answers for it", fact="open", since=facts_mod.stamp(now))


def given(step, reason, why=None, fact=None, since=None):
    return {"step": step, "why": why, "fact": fact, "since": since, "reason": reason}


def climbed(facts, waits, steps, now, engine, name, says, ladder, acts=None):
    """The step for the fact NAME: LADDER's first when a row ACTS; else a
    wait, then each one of LADDER once the fact, or the step tried before it,
    had its longest time; then a person, once. What another ENGINE tried is
    not tried."""
    fact = facts.get(name) if isinstance(facts.get(name), dict) else {}
    said_now = digest(facts)
    head = facts["head"].get("value") if isinstance(facts.get("head"), dict) else None
    same = (steps.get("head") or None) == (head or None) and steps.get("facts") == said_now
    others = bool(engine and steps.get("engine")) and steps["engine"] != engine
    tried = ladder.index(steps["step"]) if same and not others and steps.get("step") in ladder else -1
    asked = bool(steps.get("asked")) and steps["asked"] == said_now
    detail = words(fact.get("value"))
    says = f"{says} ({detail})" if detail else says
    if acts and tried < 0 and (others or not asked):
        return given(acts.step, says, acts.why)

    written = when_of(steps.get("at"))
    if tried >= 0:
        since = written or now
    else:
        # A fact that does not say since when counts from what the board wrote
        # while the facts said the same: a step tried before they changed says
        # nothing of how long this one is missing.
        since = when_of(fact.get("since")) or (written if same else None) or now
    minutes, from_reset = longest(waits, name, tried >= 0, state_of(fact) == "unknown")
    count = since
    if from_reset and tried < 0 and isinstance(fact.get("value"), dict):
        count = when_of(fact["value"].get("reset")) or since
    stamp = facts_mod.stamp(since)
    waited = f"{says}; `{steps['step']}` was tried at {stamp}" if tried >= 0 else says
    if asked and not others:
        return given("wait", f"{waited}: a person was asked", fact=name, since=stamp)
    if minutes is None:
        return given("wait", f"{waited}: it has no longest time", fact=name, since=stamp)
    if now - count < datetime.timedelta(minutes=minutes):
        return given("wait", f"{waited}: until {facts_mod.stamp(count + datetime.timedelta(minutes=minutes))}", fact=name, since=stamp)
    if tried + 1 < len(ladder):
        return given(ladder[tried + 1], f"{waited}: past its {minutes} minutes")
    if asked:
        return given("wait", f"{waited}: a person was asked", fact=name, since=stamp)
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
        if one in ("--steps", "--now", "--engine") and rest:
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
    engine = options.get("--engine") or facts_mod.engine_commit() or None
    return 0, json.dumps(decide(item, waits, steps, now, engine), indent=2, ensure_ascii=False)


# --- the self-test ----------------------------------------------------------------------

# One value for each answer a row can ask for beyond the state.
VALUES = {"merge_state": {"dirty": "dirty", "behind": "behind"}, "spec": {"match": "match", "changed": "changed", "unsealed": "unsealed"},
          "checks_green": {"others": ["unit"], "review": ["review / Claude review"], "decision": ["Merge verdict"]},
          "dropped": {"person": {"reason": "manual", "by": "ann"}, "check": {"reason": "failed_checks", "by": "q"},
                      "other": {"reason": "queue_cleared", "by": "q"}, "engine": {"reason": "manual", "by": facts_mod.org.APP}},
          "stop_over": {said: said for said in STOPS}, "complete": {said: said for said in ("answered", "waiting")},
          "split": {said: said for said in ("open", "done")}, "dependabot": {said: {"now": said, "item": 5} for said in ("open", "closed", "merged", "duplicate")},
          "named_by": {said: {"now": said, "item": 8} for said in ("open", "merged")}, "issue_accepted": {"": {"item": 7, "waited": False}, "waited": {"item": 7, "waited": True}},
          "failure": {said: {"why": said} for said in facts_mod.CAUSES}, "verdict": {said: {"why": said} for said in ("fixable", "old", "person")},
          "judged": {said: said for said in ("range", "criteria", "second", "spec")}}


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
