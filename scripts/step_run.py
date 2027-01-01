#!/usr/bin/env python3
"""What the table of the next step says, carried out or set beside today's
step (#1984, #2029, #2030). scripts/facts.py reads the item,
scripts/step_table.py decides; this is the only one of the three that acts.

  step_run.py run OWNER/NAME NUMBER [--at PLACE]
                       the item's one next step, carried out, or none: prints
                       {step, done, reason} as JSON. Only in a repository
                       whose `decision-engine` is `table` (repos.yml,
                       settings.py); in any other it reads nothing and
                       carries out nothing, and says so
  step_run.py sweep OWNER/NAME
                       the same for every open item of the repository that
                       has a step, the pull requests first: one line for each.
                       Exit 1, with nothing carried out, when its items could
                       not be listed; a fault in one never stops the rest
  step_run.py beside OWNER/NAME NUMBER --today JSON
                       the table's step compared with the one today's code
                       takes: a line in table-differences.jsonl when they
                       differ. It writes nothing on GitHub and always exits
                       0: what went wrong is a `::warning::`
  step_run.py --test   its self-test

next_answer() is the third way in, for `autopilot.py next-step`: the table's
step for an item, in the shape that command answers in.

`run` exits 0 with its answer, whatever it is; 2 on a call it does not know.

--at says who calls, where it is not the hourly sweep: `review-end`,
`merge-decision` (jobs of the pull request's own pipeline) or `guard` (the
acceptance's). PLACES holds the steps that caller's token may carry; any other
step, a wait or a question among them, is left to the sweep: not claimed, and
not counted as a try. The checks of that pipeline that still run (PIPELINE,
by their whole name) do not count as pending there, since the caller is one of
them; a red one always counts.

Not now (`not_now`): a step that must wait for what no fact says. The key
`steps` stays as it was, no try is counted and nobody is asked:
  - any step of a pull request but `update`, until the issue it is for is
    accepted (its fact `issue_accepted`, which most rows ask for first), and
    while that one is claimed or waits for the answer to a question;
  - a step that asks for a run or touches the branch, while an autopilot run
    of the issue is queued or in progress, or that could not be read;
  - a start over `autopilot-capacity`'s caps, and a start or a round with
    DX_AUTOPILOT off;
  - a start of an issue that the core's queue, a release, its parts or the
    fix of its reproduction have;
  - a start of an issue whose dependencies are not settled: a mark of #1347
    that is not its relation yet, a relation that is not the sealed one, a
    blocker that is closed and not done (its release is not out), or any of
    them unread. One whose blocker asks whoever decides goes on: its run asks;
  - taking `accepted` off for a PRD that is not the sealed one, while the
    acceptance's own job may still write the seal.

run: the facts and the board's key `steps` (step_table.py describes it) are
read, the table gives the step, the step is claimed, and its carrier
(CARRIERS) acts. `run` asks the table with this engine's commit, so a step
the key says another engine wrote is not one tried. The claim is the key
itself, with a random id: it is written only over the key as it was when the
step was decided, and after SETTLE seconds only the run whose id is still
there goes on. Then the head is read again: moved, or not read, nothing is
carried out and the key goes back.
A wait writes the key only where it holds nothing of this head and these
facts; `none` writes nothing. A step that failed keeps its key with `by` null,
so the next call takes it again, `times` one more; at LIMIT for the same
head, facts and engine, whoever wrote it, a person is asked: one comment with
what was tried and what is missing, and `needs-human`. `asked` goes with that
claim, and is taken back when the comment could not be written. A board
edited by hand is left alone.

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

A step that changes the facts it is for would be a first try each time, so a
person is asked in its place (`once`): a second empty commit, when the key
says the last head had `run-check` and the workflow still has no run; and a
start after the infrastructure failed INFRA_RETRIES of them; and a second new
head of a sync's branch for a workflow GitHub does not start. The step that
answers a limit, or such a failure, takes its keys off the board.

A stop that is over (`stop_over`): `needs-human` comes off with the step, and
the stop's record with it, since a run stays out while the label is on; both go
back when the step fails. A stop somebody answered gives its label up to a run
alone: on a ready pull request the answer goes on the board first
(`answered_stop`), where that run reads it. The label of the table's own
question (`asked_here`) is none of those: it stays until it is answered, or a
person takes it off.

Environment: GH_TOKEN; TABLE_DIFFERENCES; for a start, DX_AUTOPILOT,
REPO_AUTONOMY (the repository's .github/autonomy.yml, a file) and ORG_IN_USE
(the autopilot runs in use in the organisation; empty: unread); GITHUB_RUN_ID,
the caller's own run, which is never one that is in the way.
"""
import collections
import contextlib
import datetime
import functools
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import depends  # noqa: E402  the issue's relation, and its words
import facts as facts_mod  # noqa: E402  the one reader of GitHub
import receipts  # noqa: E402  the board's format, and its reads and writes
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


# --- the item's key `steps` ------------------------------------------------------------

class Board:
    """The item's board, for its key `steps` alone: read and written as
    receipts.py does (write_board), the rest of the comment as it is."""

    def __init__(self, repo, number, kind, nap):
        self.at, self.kind, self.nap, self.body = (repo, number), kind, nap, ""
        self.reader = receipts.board_reader(repo, number)

    def read(self, check=False):
        cid, self.body, at = self.reader(check)
        return cid, self.body, at

    def state(self):
        """What the board holds; HandEdited when a person changed it."""
        found, intact = receipts.parse_state(self.read()[1])
        if not intact:
            raise receipts.HandEdited("the board's state was edited by hand: nothing is carried out")
        return found

    def steps(self):
        return steps_in(self.state())

    def text(self, state):
        block = receipts.state_block(state)
        if receipts.STATE_RE.search(self.body):
            return receipts.STATE_RE.sub(lambda _: block, self.body, count=1)
        if self.body:
            return f"{self.body}\n{block}"
        if self.kind == step_table.PULL:
            return receipts.pr_board_text(state)
        # receipts.py draws the rest of an issue's with its next write.
        return f"{receipts.BOARD}\n**The issue's board**\n\n{receipts.AI}\n{block}"

    def change(self, holds, key):
        """KEY (None: off) in the place of `steps`, where HOLDS says so of
        what is there at that moment. Gives what is there then."""
        return steps_in(receipts.write_board(self.read, lambda cid, text: receipts.put_board(*self.at, cid, text), self.text,
                                             lambda state: {"steps": key} if holds(steps_in(state)) else {}, nap=self.nap))


def steps_in(state):
    """The key `steps` of a board's STATE; {} with none."""
    return state["steps"] if isinstance(state.get("steps"), dict) else {}


# --- which step ----------------------------------------------------------------------------

LIMIT = 3
LATER = datetime.timedelta(days=3650)  # past any longest time


def head_of(facts):
    """The head as the table compares it with the key's."""
    return (facts["head"].get("value") if isinstance(facts.get("head"), dict) else None) or None


def as_the_key(facts):
    """FACTS as the key is compared with them. A board that is not there yet
    is as it will be once the key is on it: writing the key must not make the
    facts another's. A head that was not read is none, whatever the reason:
    the reason changes with each failure, and a wait would never grow old."""
    board, head = facts.get("board"), facts.get("head")
    out = dict(facts)
    if isinstance(board, dict) and board.get("state") == "yes":
        out["board"] = {**board, "value": "intact"}
    if isinstance(head, dict) and head.get("state") != "yes":
        out["head"] = {**head, "value": None}
    return out


def of_these(key, facts):
    """Whether KEY was written for this head and these facts."""
    return bool(key) and (key.get("head") or None) == head_of(facts) and key.get("facts") == step_table.digest(facts)


def ladder(facts, waits, now):
    """The steps the table gives for these facts, in order, as if each were
    carried out and nothing changed: [decide()'s answers]."""
    now, key, out = step_table.when_of(now), {}, []
    for _ in range(2 * len(step_table.STEPS)):
        got = step_table.decide(facts, waits, key, now)
        # A wait this long after the last one, or after a step, has no end.
        if got["step"] in ("none", "ask") or (got["step"] == "wait" and key):
            break
        if got["step"] != "wait":
            out.append(got)
        key = {"step": got["step"], "head": head_of(facts), "facts": step_table.digest(facts), "at": facts_mod.stamp(now)}
        now += LATER
    return out


def asked_here(key, facts, engine):
    """Whether `needs-human` is this engine's own question at this head, as
    KEY says, with no answer yet: what older stops left on the item, by which
    the facts say that one is over, is not about it."""
    label, over = (facts.get(name) or {} for name in ("needs_human", "stop_over"))
    return (key.get("step"), key.get("engine"), key.get("head") or None, label.get("state")) == ("ask", engine, head_of(facts), "yes") and over.get("value") != "answered"


def next_step(facts, waits, key, engine, now):
    """decide()'s answer, as ENGINE gives it, with what only the key tells: a
    step that failed is taken again, and one taken LIMIT times is a person's
    to look at."""
    if asked_here(key, facts, engine):
        return step_table.given("wait", "a person was asked, and has it", fact="needs_human", since=key.get("at"))
    got = step_table.decide(facts, waits, key, now, engine)
    if not of_these(key, facts) or key.get("step") in (*IDLE, "ask", None) or key.get("asked") == key["facts"]:
        return got
    if key.get("engine") == engine and isinstance(key.get("times"), int) and key["times"] >= LIMIT:
        # What the step was to change, as the table says it right after.
        after = step_table.decide(facts, waits, {**key, "at": facts_mod.stamp(now)}, now, engine)
        return step_table.given("ask", f"`{key['step']}` was taken {key['times']} times for the same facts, and nothing changed", fact=after["fact"], since=key.get("at"))
    if key.get("by") is None and (key.get("engine") == engine or got["step"] == "wait"):
        return next((one for one in ladder(facts, waits, now) if one["step"] == key["step"]), got)
    return got


def tried(facts, waits, key, now):
    """What was tried for these facts, in order: [(step, why, KEY where it is
    the key's own step, else None)]."""
    if not of_these(key, facts) or key.get("step") in (*IDLE, "ask", None):
        return []
    out = []
    for one in ladder(facts, waits, now):
        out.append((one["step"], one["why"], key if one["step"] == key["step"] else None))
        if out[-1][2]:
            return out
    return [(key["step"], None, key)]


# --- what carries each step ----------------------------------------------------------------------

Item = collections.namedtuple("Item", "repo number kind head facts said gh")


class NotDone(RuntimeError):
    """The step was not carried out, and why."""


@functools.lru_cache(maxsize=1)
def autopilot():
    """autopilot.py, whose functions carry the steps out: loaded only then."""
    import autopilot as found
    return found


@functools.lru_cache(maxsize=1)
def engine_ref():
    """The engine's commit, as the merge decision writes it on a board."""
    spec = importlib.util.spec_from_file_location("merge_method", os.path.join(HERE, "merge-method.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.engine_ref()


def value_of(item, name):
    fact = item.facts.get(name)
    return fact.get("value") if isinstance(fact, dict) and fact.get("state") in ("yes", "no") else None


def state_of(item, name):
    return (item.facts.get(name) or {}).get("state")


def issue_of(item):
    """The issue the work is of: the item, or the one its facts say it is for,
    which GitHub may not have linked (#1580)."""
    if item.kind == step_table.ISSUE:
        return item.number
    found = value_of(item, "names_issue")
    if not isinstance(found, int):
        raise NotDone("no issue of its repository can be told for it, so no run can be asked for")
    return found


def said_of(item, name, key):
    """What the fact NAME's value says under KEY."""
    value = value_of(item, name)
    return value.get(key) if isinstance(value, dict) else None


def pr_board(item):
    state, intact = autopilot().board_state(item.repo, item.number, "pr")
    if not intact:
        raise NotDone("its board was edited by hand")
    return state


def carry_start(item):
    ap, issue = autopilot(), issue_of(item)
    if item.kind == step_table.PULL and said_of(item, "issue_accepted", "waited"):
        # Its board no longer asks for the acceptance that came (#1546): left
        # there, the same start would be due again. A continue that was held
        # for that acceptance is asked again by that same call.
        board, intact = ap.board_state(item.repo, issue)
        ap.accepted_waits_stale(item.repo, item.number, issue)
        if intact and board.get("held"):
            return
    ap.ask_continue(item.repo, issue)


def carry_round(item):
    ap, issue, why = autopilot(), issue_of(item), item.said["why"]
    if why == "drop":
        done, what = ap.queue_answer(item.repo, item.number, issue, ap.org.BOT)
        if not done:
            raise NotDone(what)
        return
    more = {}
    if why == "conflict":
        more = {"catchup": True}
    elif why == "checks":
        more = {"red_checks": [{"check": str(name)} for name in value_of(item, "checks_green") or []], "red_checks_head": item.head, "red_checks_log": None}
    elif why == "review" and state_of(item, "review") == "yes" and said_of(item, "verdict", "why") == "fixable":
        # What the verdict refuses, where the round reads it (#1345). The
        # label is named as if it were on: the continue below is the one ask.
        board = pr_board(item)
        ap.refusal_fix_apply(item.repo, item.number, item.head, board.get("verdict_refused_why"), board, issue, [facts_mod.CONTINUE])
    ap.ask_continue(item.repo, issue, **more)


def carry_update(item):
    """Its base merged in, which gives it a new head. One that is not behind
    gets that head another way: for checks too old to run again (#1549), or
    for a workflow GitHub could not start on a sync's branch (#1521)."""
    ap, level = autopilot(), state_of(item, "merge_state") == "yes"
    if level and state_of(item, REQUIRED) == "no":
        if ap.sweep_required_start(item.repo, only=item.number):
            raise NotDone("a workflow its base requires could not be started")
        return
    if level and said_of(item, "failure", "why") == "old":
        how, why = ap.too_old_start(item.repo, item.number, item.head, pr_board(item))
        if how == "none":
            raise NotDone(why)
        return
    ap.gh("api", "-X", "PUT", f"repos/{item.repo}/pulls/{item.number}/update-branch", "-f", f"expected_head_sha={item.head}")


def carry_run_check(item):
    """The checks at its head that can run again; a workflow its base
    requires that has no run, or that GitHub could not start."""
    ap = autopilot()
    if state_of(item, "required_started") != "no":
        base = ap.pr_json(item.repo, item.number, "baseRefName").get("baseRefName") or ""
        notes = []
        steps = ap.head_check_steps(*ap.read_head_checks(item.repo, item.head, base, notes=notes), notes, board=pr_board(item))
        again = [one for one in steps if one.get("step") == "rerun"]
        if again:
            # All of them, which also takes a limit that is over off its board:
            # a check red for another reason then no longer reads as cut by it.
            failed = ap.head_checks_apply(item.repo, item.number, None, item.head, steps, limit_board=True)
            if failed:
                raise NotDone(f"GitHub did not run again: {', '.join(map(str, failed))}")
            return
        if state_of(item, "required_started") == "yes":
            raise NotDone("no check at its head can run again")
    if ap.sweep_required_start(item.repo, only=item.number):
        raise NotDone("a workflow its base requires could not be started")


def carry_review(item):
    ap = autopilot()
    body = ap.pr_json(item.repo, item.number, "body").get("body") or ""
    # Forced: the table says once, not the board's `rereview`.
    if not ap.rereview_apply(item.repo, item.number, item.head, body, pr_board(item), force=True):
        raise NotDone("the review was not asked for")
    if ap.engine_repo(item.repo):
        return
    # In a product no run follows that edit (#1595): its pipeline runs again.
    node = {"number": item.number, "headRefOid": item.head, "isCrossRepository": state_of(item, "fork") != "no", "labels": {"nodes": [{"name": "review:full"}]}}
    if not ap.rereview_run(item.repo, node, {"rereview": f"{item.head}:step"}, engine_ref()):
        raise NotDone("its pipeline's run at this head has not ended, or reads no review asked for: nothing runs it yet")


def carry_respec(item):
    """Of an issue: its pull request's run writes the Spec's seal again."""
    ap, found = autopilot(), value_of(item, "pull_request")
    number = next((one["item"] for one in found or [] if one.get("autopilot") and isinstance(one.get("item"), int)), None)
    head = number and facts_mod.read_head(item.repo, number, item.gh)
    if not head:
        raise NotDone("its pull request, or that one's head, could not be read")
    board, intact = ap.board_state(item.repo, number, "pr")
    if not intact:
        raise NotDone("its pull request's board was edited by hand")
    ap.respec_apply(item.repo, number, head, board, item.number, [facts_mod.CONTINUE] if state_of(item, "continue_asked") == "yes" else [])


def carry_decide(item):
    """The decision again, or the review, where that is all it lacked: decided
    again with none it would say the same, and a person be asked to merge."""
    board = pr_board(item)
    why = str(board.get("person_merges") or "") if board.get("person_merges_head") == item.head else ""
    if why.startswith(autopilot().SECOND_MISSING) or why == "the description changed after the review":
        carry_review(item)
        return
    status, detail = autopilot().decision_redo(item.repo, item.number, item.head)
    if status != "rerun":
        raise NotDone(detail or "no finished run at its head holds the merge decision")


def script(name, args, env):
    """What one of the engine's scripts printed."""
    ran = subprocess.run([sys.executable, os.path.join(HERE, name), *args], env=env, capture_output=True, text=True)
    if ran.returncode != 0:
        raise NotDone(f"{name}: {facts_mod.short(ran.stderr or ran.stdout) or ran.returncode}")
    return ran.stdout


def carry_enqueue(item):
    """The merge, tied to the head the table decided on, as queue_back does."""
    base = autopilot().pr_json(item.repo, item.number, "baseRefName").get("baseRefName") or ""
    env = {**os.environ, "GITHUB_REPOSITORY": item.repo, "PR": str(item.number)}
    body = script("credits.py", ["body", item.repo, str(item.number)], env)
    script("merge-method.py", ["merge"], {**env, "HEAD": item.head, "BODY": body, "BASE_REF": base})


def carry_seal(item):
    done, why = autopilot().seal_recover(item.repo, item.number)
    if not done:
        raise NotDone(why)


def comment(item, text):
    ap = autopilot()
    ap.gh("api", "-X", "POST", f"repos/{item.repo}/issues/{item.number}/comments", "-f", f"body={text}\n\n{ap.AI_LINE}")


def carry_unaccept(item):
    ap = autopilot()
    ap.gh("issue", "edit", str(item.number), "--repo", item.repo, "--remove-label", "accepted")
    try:
        comment(item, f"`{facts_mod.ACCEPTED}` came off: {ap.inline_text(item.said['reason'])}. Whoever decides here adds it again once they read it.")
    except RuntimeError as err:
        print(f"::warning::#{item.number}: `{facts_mod.ACCEPTED}` came off, and why could not be said ({facts_mod.short(err)}).")


CARRIERS = {
    "start": carry_start,
    "round": carry_round,
    "update": carry_update,
    "run-check": carry_run_check,
    "review": carry_review,
    "respec": carry_respec,
    "decide": carry_decide,
    "enqueue": carry_enqueue,
    "seal": carry_seal,
    "unaccept": carry_unaccept,
}
ASKED = "<!-- dx-step-ask -->"


def question(item, done, plain):
    """The one comment that asks a person: what was tried for these facts,
    and what is missing. PLAIN makes GitHub's own text inert."""
    lines = []
    for step, why, key in done:
        name = f"`{step}`{f' ({why})' if why else ''}"
        if key is None:
            lines.append(f"- {name}: carried out, and nothing changed.")
        else:
            times = key.get("times") if isinstance(key.get("times"), int) else 1
            ended = "the last time it could not be carried out" if key.get("by") is None else "nothing changed"
            lines.append(f"- {name}: {'once' if times == 1 else f'{times} times'}, since {plain(key.get('at'))}: {ended}.")
    name = item.said["fact"]
    fact = item.facts.get(name) or {}
    detail = plain(step_table.words(fact.get("value")))
    missing = f"`{name}`, since {plain(item.said['since'])}" if item.said["since"] else f"`{name}`"
    needs = facts_mod.FACTS[name].says.split("; ")[0] if name in facts_mod.FACTS else ""
    return (f"{ASKED}\n**The engine has nothing left to try here, and asks a person, once.** {plain(item.said['reason'])}.\n\n"
            + ("What it tried while the facts said the same:\n\n" + "\n".join(lines) if lines else "Nothing it does changes this, so it tried nothing.")
            + f"\n\n**What it waits on:** {missing}: {plain(needs)}. It says `{fact.get('state')}` now{f' ({detail})' if detail else ''}.\n\n"
            f"**Next:** put that right, then take `{facts_mod.NEEDS_HUMAN}` off. The engine goes on by itself once this, or anything else it reads of the item, changes.")


def label_on(item):
    """`needs-human` on the item."""
    ap = autopilot()
    if item.kind == step_table.ISSUE:
        ap.gh("issue", "edit", str(item.number), "--repo", item.repo, "--add-label", "needs-human")
    else:
        ap.gh("pr", "edit", str(item.number), "--repo", item.repo, "--add-label", "needs-human")


def ask_person(item, done):
    """`ask`: one comment, and `needs-human`. The comment is the question: a
    label that could not be added asks nobody again. One left by a stop that
    is over goes on anew, or the answer to that stop would be this one's."""
    ap = autopilot()
    comment(item, question(item, done, lambda text: ap.inline_text(text, 400)))
    try:
        if stop_is_over(item):
            ap.remove_needs_human(item.repo, item.number)
        label_on(item)
    except RuntimeError as err:
        print(f"::warning::#{item.number}: a person was asked, and `{facts_mod.NEEDS_HUMAN}` could not be added ({facts_mod.short(err)}).")


# --- where it is called from -------------------------------------------------------------

PLACES = {"review-end": ("round", "update", "review", "enqueue"), "merge-decision": ("enqueue",), "guard": ("unaccept",)}
# The jobs of the engine's pipeline that may still run when one of them calls,
# by their whole name, each called by another, as step_table.JUDGED's are:
# the merge decision, the run's first two (autopilot.yml), who it waits on
# (waiting-update.yml) and the screenshots. The review is over by then, and in
# this repository its check is completed with the whole run (pr-run.py
# mirror): with no verdict at the head, the fact `review` is what is waited for.
PIPELINE = re.compile(r".+ / (?:Claude review|Auto-merge decision|Where the autopilot runs|Autopilot \((?:start|continue|fix)\) · may it run · #[0-9]+"
                      r'|What waits on whom|The "What waits" view'
                      r"|The pull requests that waited on a failure on main|Before and after|In the pull request)")


def without_the_callers(facts):
    """FACTS as one of the pipeline's jobs reads them: as they will be once
    the pipeline's own jobs end."""
    out = dict(facts)
    for name in ("checks_finished", "checks_green"):
        fact = facts.get(name)
        if not isinstance(fact, dict) or fact.get("state") != "pending" or not isinstance(fact.get("value"), list) or not fact["value"]:
            continue
        left = [one for one in fact["value"] if not PIPELINE.fullmatch(str(one))]
        out[name] = {**fact, "value": left} if left else {**fact, "state": "yes", "value": None}
    return out


# --- not now ------------------------------------------------------------------------------

BRANCHLESS = ("unaccept", "seal")  # steps of the acceptance, which no run is in the way of
RUNS = ("start", "round")          # what asks for a run of the autopilot
# The board's keys by which another pass has the issue's start, and who has it.
ELSEWHERE = {"core_wait": "it waits for a place on the engine's core", "core_started": "the core's queue started it", "release_wait": "its release waits for what it depends on",
             "repro_waits": "the fix of its reproduction goes first"}


def issue_holds(item, now):
    """Why a pull request waits for the issue it is for. The table asks for
    its acceptance in most rows, not for what it tries on a limit or a round
    that stood still; and no fact of a pull request says that a person has the
    issue or was asked there, so the issue's are read."""
    step = item.said["step"]
    if item.kind != step_table.PULL or step == "update" or state_of(item, "autopilots") == "no":
        return ""
    try:
        issue = issue_of(item)
    except NotDone:
        if step == "ask":
            return ""
        raise
    accepted = state_of(item, "issue_accepted")
    if accepted != "yes":
        return f"its issue #{issue} is not accepted by who decides" if accepted == "no" else f"whether its issue #{issue} is accepted by who decides could not be read yet"
    facts = facts_mod.read_item(item.repo, issue, item.gh, now)
    for name, says in (("claimed", "a person claimed"), ("asked", "a question waits for its answer on")):
        state = (facts.get(name) or {}).get("state")
        if state != "no":
            return f"{says} its issue #{issue}" if state == "yes" else f"whether a person has its issue #{issue} could not be read yet"
    return ""


def busy(item):
    """Why a step waits for the issue's own runs: under one, its branch moved
    would lose the run's work, and a second start would be a second run."""
    if item.said["step"] in BRANCHLESS or state_of(item, "autopilots") == "no":
        return ""
    try:
        issue = issue_of(item)
    except NotDone:
        return ""  # No issue, no run of it.
    try:
        runs = [str(one) for one in autopilot().runs_busy(item.repo, issue) if str(one) != os.environ.get("GITHUB_RUN_ID", "")]
    except FAULTS as err:
        return f"whether a run of #{issue} is in progress could not be read ({facts_mod.short(err)})"
    return f"a run of #{issue} is queued or in progress ({', '.join(runs)})" if runs else ""


def over_capacity(item, use):
    """Why a start waits for a place. USE: what one sweep counted, and how
    many it started since, whose runs GitHub does not list yet."""
    if item.said["step"] in RUNS and os.environ.get("DX_AUTOPILOT", "").strip().lower() == "off":
        return "the organisation's DX_AUTOPILOT is off"
    ap = autopilot()
    if item.said["step"] != "start" or not ap.capacity_applies(ap.org.load(), item.repo):
        return ""
    if "here" not in use:
        org = os.environ.get("ORG_IN_USE")
        try:
            use["here"] = ap.autopilot_runs_in_use(item.repo)
        except FAULTS:
            use["here"] = None
        use["org"] = False if org is None else int(org) if org.strip().isdigit() else None
    more = use.get("started", 0)
    here, org = (n if n is None or n is False else n + more for n in (use["here"], use["org"]))
    return ap.capacity_wait(here, org, ap.capacity_in_force()[0])


def elsewhere(item, board):
    """Which other pass has the issue's start, by its BOARD and its labels."""
    if item.kind != step_table.ISSUE or item.said["step"] not in ("start", "ask"):
        return ""
    for key, says in ELSEWHERE.items():
        if board.get(key):
            return says
    if autopilot().split_has_parts(board.get("split")):
        return "it is split: its parts have their own steps"
    try:
        release = item.said["step"] == "start" and "lane:release" in receipts.item_labels(item.repo, item.number)
    except FAULTS as err:
        return f"whether it is a release could not be read ({facts_mod.short(err)})"
    return "it is a release: its own pass starts it" if release else ""


G1 = "<!-- dx-g1 -->"  # the check of the PRD, where #1347 wrote its marks


def unsettled(item):
    """Why a start waits for the issue's dependencies, where the fact
    `blocked` says none: it reads GitHub's relation alone, which says nothing
    of a mark the sweep could not turn into one (depends.py migrate), nor of
    a change it could not undo (depends.py guard)."""
    if item.kind != step_table.ISSUE or item.said["step"] != "start":
        return ""
    try:
        said = [body for _, body in receipts.bot_comments(item.repo, item.number) if body.startswith(G1)]
        marks = depends.marks(said[-1], item.repo) if said else []
        if marks:
            return f"it depends on {', '.join(depends.short(one, item.repo) for one in marks)}, which is not its relation yet"
        left = autopilot().blockers(item.repo, item.number)
    except FAULTS as err:
        return f"its dependencies could not be read ({facts_mod.short(err)})"
    # Closed as not planned, or reverted: the run it asks for asks who decides.
    return "" if not left or any(one.get("ask") for one in left) else depends.wait_words(left, item.repo)[1]


def seal_to_come(item, waits, now, at):
    """Why `accepted` stays on an issue whose acceptor decides here, and whose
    last seal is of another text: an acceptance again meets the old one first."""
    if item.said["step"] != "unaccept" or state_of(item, "accepted_by_decider") != "yes":
        return ""
    minutes, since = step_table.longest(waits, "prd_sealed")[0], step_table.when_of(item.facts["accepted"].get("since"))
    young = since is not None and minutes is not None and step_table.when_of(now) - since < datetime.timedelta(minutes=minutes)
    return "who accepted it decides here, and its acceptance may still write the seal" if at == "guard" or young else ""


def not_now(item, board, waits, now, at, use):
    """Why the step is not carried out now, for what no fact says; "" when it
    is. NotDone: it cannot be, which is a try that failed."""
    return (seal_to_come(item, waits, now, at) or elsewhere(item, board) or over_capacity(item, use) or unsettled(item) or issue_holds(item, now)
            or busy(item))


# --- what would be taken for ever ------------------------------------------------------------

# The board's keys of each limit or failure that holds an item, which its run
# reads: off as the step for it is taken, so that the job runs again once.
LIMITS = {"model_limited": ("model_limited",), "rate_limited": ("rate_limited", "rate_limited_head", "rate_limited_job"),
          "infra_failed": ("infra_rerun", "infra_shutdown", "infra_retry")}
REQUIRED = "required_started"


def moved_by_us(was, facts):
    """Whether the key WAS says that the head before this one had `run-check`,
    which may have pushed an empty commit, and nothing was tried since. So
    may `update` have, on a sync's branch, which has it for nothing else."""
    steps = ("run-check", "update") if (facts.get("sync") or {}).get("state") == "yes" else ("run-check",)
    return was.get("step") in steps and bool(was.get("head")) and was["head"] != head_of(facts)


def once(said, was, facts, board):
    """SAID, or a person asked in the place of a step that changes the facts
    it is for, and so would be a first try each time."""
    fact = lambda name: facts.get(name) if isinstance(facts.get(name), dict) else {}  # noqa: E731
    if said["step"] == "run-check" and moved_by_us(was, facts) and fact(REQUIRED).get("state") in ("pending", "no" if was["step"] == "update" else ""):
        # No board key says it was pushed: `required_push_head` is retired.
        return step_table.given("ask", "the last head already had its empty commit, and a workflow its base requires did not start at this one either",
                                fact=REQUIRED, since=fact(REQUIRED).get("since"))
    if said["step"] == "start" and fact("infra_failed").get("state") == "yes" and autopilot().infra_retries_of(board) >= autopilot().INFRA_RETRIES:
        return step_table.given("ask", f"the infrastructure failed its run again after {autopilot().INFRA_RETRIES} retries", fact="infra_failed", since=fact("infra_failed").get("since"))
    return said


def stop_is_over(item):
    """Whether `needs-human` is on for a stop that no longer stands."""
    return state_of(item, "needs_human") == "yes" and state_of(item, "stop_over") == "yes"


def lifts(item):
    """Whether the step takes `needs-human` off: a run stays out while it is
    on. Of a stop somebody answered only a run does, which reads the answer."""
    return stop_is_over(item) and (item.said["step"] in RUNS or value_of(item, "stop_over") != "answered")


def over(item, board):
    """What the step changes on the item's BOARD: off it go the limit, or the
    failure of the infrastructure, that the step answers, such a retry being
    counted; and the record of a stop that is over."""
    ap, step = autopilot(), item.said["step"]
    name = next((one for one in LIMITS if state_of(item, one) == "yes"), None) if step in ("start", "review", "decide") else None
    keys = {key: None for key in LIMITS.get(name, ()) if key in board}
    if name == "infra_failed":
        keys["infra_retries"] = ap.infra_retries_of(board) + 1
    waits = board.get("waits")
    if name == "model_limited" and isinstance(waits, dict) and waits.get("role") == ap.MODEL_WHO:
        keys["waits"] = None
    if lifts(item):
        # The set-up's own stays for a check that runs again: it says why it was red.
        keys.update({key: None for key in (*ap.stop_over(), *(ap.SETUP_KEYS if step in RUNS else ())) if key in board})
    return keys


def carry_out(item, board):
    """The step's carrier, with what it answers off the board first, and the
    label of a stop that is over, as the run it asks for reads both; back on
    when the carrier failed."""
    ap, keys, kind, off = autopilot(), over(item, board), "pr" if item.kind == step_table.PULL else "issue", False
    answered = value_of(item, "stop_over") == "answered"
    if lifts(item) and answered and state_of(item, "draft") == "no" and not board.get("answered_stop"):
        # Where the run of a ready pull request reads the answer (#1009). It
        # stays there when the carrier fails: the label back on is newer than
        # the answer, which nothing else would then say.
        ap.set_board(item.repo, item.number, kind, answered_stop=(item.facts["stop_over"].get("since") or True))
    if keys:
        ap.set_board(item.repo, item.number, kind, **keys)
    try:
        if lifts(item):
            why = ap.remove_needs_human(item.repo, item.number)
            if why:
                raise NotDone(f"`{facts_mod.NEEDS_HUMAN}` could not come off: {why}")
            off = True
        CARRIERS[item.said["step"]](item)
    except Exception:
        if keys:
            ap.set_board(item.repo, item.number, kind, **{key: board.get(key) for key in keys})
        # Of an answered stop on an issue or a draft the label stays off: put
        # back, it would be newer than the answer, and hold it for ever.
        if off and not (answered and state_of(item, "draft") != "no"):
            label_on(item)
        raise


# --- the step, carried out -----------------------------------------------------------

SETTLE = 5  # seconds: a claim written at the same moment is read by then


# What a read or a write of a board raises.
FAULTS = (RuntimeError, ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError)


def answered(step, done, reason):
    return {"step": step, "done": done, "reason": facts_mod.short(reason, 400)}


def run_item(repo, number, gh, now, engine, nap=None, at=None, use=None):
    """The item's one next step, carried out or not: {step, done, reason}.
    AT: who calls (PLACES), None the sweep; USE: over_capacity's."""
    nap, waits, number = nap or time.sleep, facts_mod.waits(), int(number)
    use, unfit = {} if use is None else use, None
    facts = as_the_key(facts_mod.read_item(repo, number, gh, now))
    facts = without_the_callers(facts) if at else facts
    kind, head = step_table.kind_of(facts), head_of(facts)
    board = Board(repo, number, kind, nap)
    try:
        state = board.state()
        was = steps_in(state)
        said = once(next_step(facts, waits, was, engine, now), was, facts, state)
        step, reason, me = said["step"], said["reason"], uuid.uuid4().hex
        key = {"step": step, "head": head, "engine": engine, "facts": step_table.digest(facts), "times": 1, "at": facts_mod.stamp(now), "by": me,
               "asked": was.get("asked")}
        if step == "none":
            return answered(step, False, reason)
        if at and step not in PLACES[at]:
            return answered(step, False, f"{reason}: left to the sweep")
        if step == "wait":
            # Never in the place of a step that was tried for these facts; nor of
            # the last head's `run-check` (`once`), where the fact itself says
            # since when it is waited for; nor of a question, which says whose
            # the label is.
            if not of_these(was, facts) and not asked_here(was, facts, engine) and not (moved_by_us(was, facts) and (facts.get(said["fact"]) or {}).get("since")):
                board.change(lambda there: there == was, key)
            return answered(step, False, reason)
        if kind == step_table.PULL and facts["head"]["state"] != "yes":
            return answered(step, False, "its head could not be read: nothing is carried out on it")
        item = Item(repo, number, kind, head, facts, said, gh)
        try:
            held = not_now(item, state, waits, now, at, use)
        except NotDone as err:
            held, unfit = "", err
        if held:
            return answered(step, False, f"not now: {held}")
        if of_these(was, facts) and (was.get("step"), was.get("engine")) == (step, engine) and isinstance(was.get("times"), int):
            key.update(times=was["times"] + 1, at=was.get("at"))
        if step == "ask":
            key["asked"] = key["facts"]
        # The claim: the key as it was when the step was decided, or none. One
        # that another run wrote since, for this step or a newer one, wins.
        if board.change(lambda there: there == was, key).get("by") != me:
            return answered(step, False, "another run of the same item has its step")
    except FAULTS as err:
        return answered("none", False, f"its board could not be read or written: {err}")

    def leave(other):
        """OTHER in the place of this run's key, while it is this run's."""
        try:
            board.change(lambda there: there.get("by") == me, other or None)
            return ""
        except FAULTS as err:
            return f"; its board still says it was taken ({facts_mod.short(err)})"
    try:
        nap(SETTLE)
        if board.steps().get("by") != me:
            return answered(step, False, "another run of the same item has this step")
    except FAULTS as err:
        return answered(step, False, f"its claim could not be read back ({facts_mod.short(err)}){leave(was)}")
    if kind == step_table.PULL and facts_mod.read_head(repo, number, gh) != head:
        return answered(step, False, f"its head is no longer {str(head)[:12]}, or could not be read again: nothing is carried out on it{leave(was)}")
    try:
        # What the carriers print is the run's log; the answer is alone on stdout.
        with contextlib.redirect_stdout(sys.stderr):
            if unfit:
                raise unfit
            if step == "ask":
                ask_person(item, tried(facts, waits, was, now))
            else:
                carry_out(item, state)
    except Exception as err:  # noqa: BLE001  whatever stopped it, it was not carried out
        # A step is taken again by the next call, up to LIMIT; a question that
        # was not written was not asked.
        return answered(step, False, f"it could not be carried out: {err}{leave(was if step == 'ask' else {**key, 'by': None})}")
    if step == "start":
        use["started"] = use.get("started", 0) + 1
    return answered(step, True, reason)


def not_here(repo):
    """Why the table carries out nothing in REPO; "" where it decides."""
    engine = settings.decision_engine(repo)
    return "" if engine == "table" else f"`decision-engine` of {repo} is `{engine}`: the table carries out nothing there"


def run_command(repo, number, at=None):
    """`run`: what it prints."""
    why = not_here(repo)
    return answered("none", False, why) if why else run_item(repo, number, facts_mod.run_gh, clock(), engine_ref(), at=at)


# --- next-step's answer ------------------------------------------------------------------

ROUND = {"action": "fix", "as": "fix"}
# The table's steps a run does itself, as `autopilot.py next-step` says them.
SHAPES = {("round", "conflict"): {"action": "merge-main", "how": "conflicted", "as": "fix"}, ("round", "drop"): ROUND, ("round", "checks"): ROUND,
          ("round", "review"): ROUND, ("round", "answer"): {**ROUND, "answered": True}, ("update", None): {"action": "merge-main", "how": "clean", "as": "update"},
          ("none", None): {"action": "none"}}


def no_fact_of(today, state):
    """Whether TODAY's answer comes of what no fact says: on a pull request, a
    person's answer, which the run took off the board as it read it; a round
    that was lost, ended silently or was asked for by a refusal; a Spec to seal
    again; and what is left to do in a draft. On an issue, whether the policy
    lets it start, the core's queue, its parts and what `unsettled` says of
    its dependencies."""
    pr = state.get("pr")
    if not isinstance(pr, dict):
        return (state.get("may_start") or [True])[0] is not True or today.get("for") in ("core", "parts", "dependency")
    return bool(pr.get("draft", True) or pr.get("answered") or pr.get("lost_round") or pr.get("description_mismatch")
                or any(pr.get(key) and pr[key] == pr.get("head") for key in ("silent_retry", "refusal_fix_head", "respec_head")))


def next_answer(repo, number, today, state, gh=None, now=None):
    """What `next-step` answers for item NUMBER: TODAY's answer, from the
    caller's STATE, where the table does not decide or no fact says it; else
    the table's step, in its shape. The key `steps` is not asked: the caller
    is the run that step asked for. A fact of a pull request that this
    caller's token cannot read is no fact; of an issue, it starts nothing."""
    if not re.fullmatch(r"[0-9]{1,9}", str(number)):
        raise ValueError("STEP_ITEM is the number of an issue or of a pull request")
    if settings.decision_engine(repo) != "table" or no_fact_of(today, state):
        return today
    now = now or clock()
    facts = without_the_callers(as_the_key(facts_mod.read_item(repo, number, gh or facts_mod.run_gh, now)))
    said, kind = step_table.decide(facts, facts_mod.waits(), {}, now), step_table.kind_of(facts)
    if kind == step_table.PULL and said["step"] == "wait" and (facts.get(said["fact"]) or {}).get("state") == "unknown":
        return today
    if said["why"] == "drop" and today.get("action") in ("queue", "queue-bug"):
        return today  # The same drop, with what its check dropped before.
    if said["step"] == "start":
        if kind == step_table.PULL:
            return today  # It is that run: what it does is not in the word.
        return today if today.get("as") == "start" else {"action": "draft" if state.get("spec") else "spec", "as": "start", "why": said["reason"]}
    # A new head for another reason than being behind is the sweep's to give.
    mine = said["step"] != "update" or (facts.get("merge_state") or {}).get("state") == "no"
    shape = mine and SHAPES.get((said["step"], said["why"])) or {"action": "wait", "for": said["fact"] or said["step"], "who": "a person" if said["step"] == "ask" else "the engine"}
    return {**shape, "why": said["reason"]}


def sweep(repo, gh, now, engine, nap=None):
    """`sweep`: each open item's step, carried out. NOW gives the time. The
    pull requests go first: what is begun before what starts. Gives the exit
    code."""
    try:
        found = facts_mod.read_repository(repo, gh, now())
    except facts_mod.Unread as why:
        print(f"::error::{repo}: its open issues and pull requests could not be read ({facts_mod.short(why)}): nothing is carried out.")
        return 1
    waits, use = facts_mod.waits(), {}
    for number in sorted(found, key=lambda n: (step_table.kind_of(found[n]) == step_table.ISSUE, n)):
        try:
            # No row that says `none` asks for the key `steps`, which these facts lack.
            if step_table.decide(found[number], waits, {}, now())["step"] == "none":
                continue
            said = run_item(repo, number, gh, now(), engine, nap=nap, use=use)
            print(f"{repo}#{number}: {said['step']}{'' if said['done'] or said['step'] in IDLE else ', not carried out'}: {said['reason']}")
        except Exception as err:  # noqa: BLE001  whatever it is, the next one has its turn
            print(f"::warning::{repo}#{number}: its step could not be told: {facts_mod.short(f'{type(err).__name__}: {err}')}")
    return 0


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
    check("every step but the ones that do nothing, and the question, has its carrier", sorted(set(step_table.STEPS) - set(CARRIERS)), ["ask", "none", "wait"])
    now, waits = "2026-01-02T03:04:05Z", facts_mod.waits()
    # An issue whose own row starts it, then its continue that nothing took.
    free = {name: step_table.fact_that(name, asked[0], now) for name, asked in step_table.ROWS[step_table.ISSUE][-1].when.items()}
    taken = {**free, "continue_asked": facts_mod.said("yes", "ann", now, now)}
    held = {**free, "held": facts_mod.said("yes", "ann", now, now)}
    check("the table's own steps, in order, for the same facts", [[one["step"] for one in ladder(f, waits, now)] for f in (free, taken, held, {})], [["start"], ["start"], [], []])

    def key(**more):
        return {"step": "start", "head": None, "engine": "e", "facts": step_table.digest(free), "times": 1, "at": now, "by": "x", "asked": None, **more}
    check("a step carried out is waited for, one that failed is taken again, at three a person is asked, and asked once",
          [next_step(free, waits, k, "e", now)["step"] for k in (key(), key(by=None, times=2), key(times=3), key(times=3, asked=step_table.digest(free)))], ["wait", "start", "ask", "wait"])
    check("each place carries steps that have a carrier", [at for at, steps in PLACES.items() if not steps or not set(steps) <= set(CARRIERS)], [])
    own = {"state": "pending", "value": ["a / Auto-merge decision", "b / Autopilot (fix) · may it run · #8"]}
    check("the pipeline's own jobs that run are not waited for; any other, one only named like it, and a red one, are",
          [without_the_callers({"checks_green": f})["checks_green"] for f in (
              own, {**own, "value": [*own["value"], "unit", "Auto-merge decision"]}, {"state": "no", "value": ["a / Auto-merge decision"]}, {"state": "pending", "value": []})],
          [{"state": "yes", "value": None}, {"state": "pending", "value": ["unit", "Auto-merge decision"]}, {"state": "no", "value": ["a / Auto-merge decision"]}, {"state": "pending", "value": []}])
    ready = {"pr": {"draft": False, "head": "h"}}
    check("today's answer stands for what no fact says, and only then",
          [no_fact_of({}, s) for s in ({"pr": {"draft": True}}, {"pr": {**ready["pr"], "answered": True}}, {"pr": {**ready["pr"], "silent_retry": "h"}}, {"may_start": [False, "off"]},
                                       ready, {"pr": {**ready["pr"], "silent_retry": "another"}}, {"may_start": [True, ""]})], [True] * 4 + [False] * 3)
    check("every round and every step of a run has its shape", [key for key in SHAPES if key[0] not in step_table.STEPS] + [why for why in step_table.WHYS if ("round", why) not in SHAPES], [])
    check("another engine counts from one again", next_step(free, waits, key(by=None, times=3), "f", now)["step"], "start")
    print("step_run self-test:", "FAIL" if failed else "ok")
    return 1 if failed else 0


def main(argv):
    if argv == ["--test"]:
        return self_test()
    if argv[:1] == ["beside"]:
        return beside_command(argv[1:])
    place = argv[4] if len(argv) == 5 and argv[3] == "--at" and argv[4] in PLACES else None
    if argv[:1] == ["run"] and (len(argv) == 3 or place) and re.fullmatch(r"[0-9]{1,9}", argv[2]):
        print(json.dumps(run_command(argv[1], argv[2], place), ensure_ascii=False))
        return 0
    if argv[:1] == ["sweep"] and len(argv) == 2:
        why = not_here(argv[1])
        if why:
            print(why)
            return 0
        return sweep(argv[1], facts_mod.run_gh, clock, engine_ref())
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
