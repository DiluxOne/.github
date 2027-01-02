#!/usr/bin/env python3
"""What waits on whom (#479, #564): every open issue and pull request of the
organisation that waits on someone, with the action and its full URL,
grouped by person, in one issue the maintainer reads (pinned in
DiluxOne/.github, its body rewritten), kept up to date on every event of
an issue or a pull request (waiting-update.yml, from issues.yml and the
pull request pipelines) and swept once a day (waiting-digest.yml).

What blocks a pull request, read from GitHub, the first that applies:

  needs-human          a person has it (`needs-human`)         the maintainer
  its board edited     the state on its board, or on an issue it closes,
                       was edited by hand (#802)               the maintainer
  out of the queue     the autopilot's own, ready: a person
                       took it out of the merge queue at its
                       head (#1348, `queue_out_by`): it stays
                       out until a person queues it again     the maintainer
                       the autopilot took it out itself to
                       push a fix (`queue_out_self`)          the autopilot
  its question         the autopilot asked (`asked` on the board of the
                       issue it closes, #802), and no maintainer the maintainer
                       answered it yet (#1346: no comment of
                       theirs after it, here or on the issue)
  an acceptance        an issue it closes is not `accepted`   the maintainer
                       and no lane accepts it (a decision's
                       sub-issue, a `lane:` issue such as
                       dependabot-red's, autonomy.lane_accepts,
                       #1110, #1487)
  a failed check       a check of its head failed             its author
                       Dependabot's, in a product (#1392 C8,
                       the `dependabot-red` lane): the
                       autopilot's take of it                 the autopilot
                       Dependabot's, in DiluxOne/.github      the maintainer
                       (a cancelled check run is not a failed one, #713:
                       its concurrency group superseded it, or a person
                       stopped it; failed_checks)
                       on the autopilot's own (#741), ready (a draft's is
                       its work's): a check the pipeline fixes failed
                       (fix_check: actionlint and the scripts only in the
                       central repository) and rounds are left
                       (`rounds` on its board below autopilot-rounds):
                       the autopilot's fix round              the autopilot
                       its rounds are spent                   the maintainer
                       a check of the repository's own that
                       autopilot.py own-fix took at its head
                       (#1318, `own_fix_head`: it passes on the
                       default branch, no error of the runner
                       (#1345), no missing tool): the autopilot's fix round  the autopilot
                       the same failure after that round
                       (`own_fix_same`)                        the maintainer
                       only a check no gate covers (a
                       repository's own workflow): the hourly
                       sweep runs it again or starts its fix
                       round (#1392, autopilot.py head-checks)  the autopilot
                       the fix round only while one is queued
                       or running (`autopilot:continue`, the
                       sweep's `red_checks` at this head, or a
                       run of its issue); else the autopilot's
                       next sweep (#1392 C9)                   the autopilot
  unresolved threads   a review conversation is open          its author
                       a bot's other than dilux-bot (#1469,
                       other_bot): a check of its head is
                       queued or running: the review at that
                       head resolves what it no longer raises the autopilot
                       none running: the review still raises
                       it                                     the maintainer
  the autopilot's work an autopilot draft                     the autopilot
  a draft              someone else's draft                   its author
  its description      the autopilot's own, ready: the merge
                       decision at its head found only that the
                       description does not match the code
                       (#1318, `description_mismatch_head`):
                       the autopilot's round that corrects it  the autopilot
                       its rounds are spent, or the same
                       description after that round            the maintainer
  its refusal          the autopilot's own, ready: the merge
                       decision refuses it again at its head
                       for a kind of reason whose fix round
                       there is over (#2080, standing_refusal):
                       the text names the refusal and asks for
                       an answer in words, never for a merge;
                       ahead of a failed check when the red
                       ones are only the engine's verdict or
                       ones the refusal names                  the maintainer
  the required         the hourly sweep could not start the
  workflow did not     required workflow at its head (#1500,
  start at its head    `required_unstarted_head`: its run ended
                       in startup_failure, or there is none)  the maintainer
                       on someone else's pull request          its author
  the merge's failure  the auto-merge could not turn on at its
                       head (#1267: scripts/merge-method.py,
                       `merge_failed` on its board): its method
                       could not be read, or `gh pr merge`
                       failed; the board's text says which      the maintainer
  waits for the        the merge decision at its head waits    the checks
  required check(s)    for a required check still queued or
                       in progress (#1623: merge-method.py
                       wait, `check_wait` on its board), or
                       not created yet (#1968); once each
                       finished, the next sweep decides it
                       again                                  the autopilot
  a person's merge     the merge decision at its head said
  (the decision's)     `A human merges this one` (#1282:
                       merge-method.py person, `person_merges`
                       on its board): the text says why       the maintainer
  checks running       a check of its head is queued or in    the checks
                       progress; GitHub expects one that
                       nothing runs: the autopilot's next
                       sweep on its own (#1392 C9), else its
                       author
  a person's merge     nothing else: it is ready              the maintainer

And an issue (#564), the first that applies:

  needs-human          a person has it                         the maintainer
  its board edited     its board's state was edited by hand the maintainer
  its question         the autopilot asked (`asked` on its board) the maintainer
                       and no maintainer answered it yet (#1346)
  the claimed work     a person claimed it (`claimed`)         the claimant
  its answers          `accepted` and `incomplete` (#1459):     the maintainer
                       the fit check found it incomplete
                       after its acceptance; whoever decides
                       answers the G1 comment in one comment
  completing it        `incomplete`: the G1 comment says what  its author
  the answer           `needs-info`: the triage asked          its author
  an acceptance        complete, not `accepted` yet, and no    the maintainer
                       lane accepts it (a sub-issue, a `lane:`
                       issue, autonomy.lane_accepts, #1487)
  its closed pull      accepted, and a person closed its        the maintainer
  request              autopilot pull request unmerged with no
                       later `accepted` or answer of someone
                       who decides (#1538, `closed_hold` on its
                       board, written and cleared by the hourly
                       sweep; never once a pull request closes
                       it)
  its dependency       accepted, and the start found another
                       open issue its PRD depends on (#1347,
                       `dependency` on its board, cleared by
                       any start or sweep that finds none
                       open; never once a pull request closes
                       it)                                     that issue
  the autopilot's work accepted, nobody holds it               the autopilot

"The maintainer" is org.yml's maintainers; an outside contributor is only
ever waited on for their own step, and a maintainer never for theirs (rule
7). The item's board (scripts/receipts.py waits) names whom it waits on and
mentions that person once per waiting step: the step is the action and when
it began (the label that started it, when the question was asked, or the
head commit of a pull request). The board is read from the bot's own
comment only (#802): among the first and last 20 of each item's, else
from all of the bot's comments on it; an item not migrated yet
is read from its old labels (`autopilot:waiting`, `autopilot:round-N`).

The search reads 20 items per page (#966: 50 took more than GitHub's 10 s
and answered HTTP 504). A page GitHub answers 502, 503 or 504 is asked
again from the same cursor with a smaller page, 10 then 5, and later pages
keep the smaller size; after the third try it fails, naming the status and
the tries. Any other failure fails at once.

The issue is public: a private repository's items are counted under what
blocks them, never named.

  waiting.py              the view's body, from the organisation's open
                          issues and pull requests (GH_TOKEN, OWNER)
  waiting.py render FILE  the body from FILE, a JSON list of items as the
                          search below returns them (NOW, an ISO time,
                          defaults to now)
  waiting.py update       one item (GITHUB_REPOSITORY, NUMBER): whom it
                          waits on now, on its board, with one mention
  waiting.py publish      the view rewritten in the pinned issue of
                          VIEW_REPO (org.yml's central repository), created
                          and pinned when there is none
  waiting.py --test       self-test, from fixtures/waiting.json
"""
import datetime
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import org  # noqa: E402  the organisation's App, from org.yml (#568)
MARKER = "<!-- dx-waiting -->"
BOT_LOGINS = (org.APP, org.BOT, f"app/{org.APP}")
MAINTAINER, AUTHOR, AUTOPILOT, CHECKS, CLAIMANT = "the maintainer", "its author", "the autopilot", "the checks", "the claimant"
# #1347: an accepted issue whose PRD depends on another open issue's work
# waits on that issue (its board's `dependency`, written by the start).
DEPENDENCY, DEPENDS = "its dependency", "the issue it depends on"
# #1363: on a public issue, a blocker in a private repository is this, with
# no name, number or link (depends.py PRIVATE); unread ones are the other.
PRIVATE_DEP = "an issue in a private repository"
DEPENDENCY_KEY = re.compile(r"(?:[A-Za-z0-9-]+/[A-Za-z0-9._-]+)?#\d+|an issue in a private repository|its dependencies|whoever decides here")
# #1538: an accepted issue a person closed the autopilot's pull request of,
# unmerged (its board's `closed_hold`, {pr, at}, written by the hourly sweep).
CLOSED_HOLD = "its closed pull request"
LABEL = "run:waiting"

FIELDS = """__typename
      ... on Issue {
        number title url createdAt
        author { login }
        repository { name nameWithOwner isPrivate }
        labels(first: 30) { nodes { name } }
        assignees(first: 5) { nodes { login } }
        parent { number }
        comments(first: 20) { totalCount nodes { author { login } body createdAt } } lastComments: comments(last: 20) { nodes { author { login } body createdAt } }
        timelineItems(itemTypes: [LABELED_EVENT], last: 30) { nodes { ... on LabeledEvent { createdAt label { name } } } }
        closedByPullRequestsReferences(first: 1, includeClosedPrs: false) { totalCount }
      }
      ... on PullRequest {
        number title url createdAt isDraft
        author { login __typename }
        repository { name nameWithOwner isPrivate }
        labels(first: 30) { nodes { name } }
        reviewThreads(first: 100) { nodes { isResolved } }
        comments(first: 20) { totalCount nodes { author { login } body createdAt } } lastComments: comments(last: 20) { nodes { author { login } body createdAt } }
        commits(last: 1) { nodes { commit { oid statusCheckRollup { state contexts(first: 100) {
          pageInfo { hasNextPage endCursor }
          nodes { __typename ... on CheckRun { name conclusion status databaseId } ... on CheckRun { checkSuite { app { slug } } } ... on StatusContext { context state } } } } } } }
        closingIssuesReferences(first: 10) { nodes { number repository { nameWithOwner } labels(first: 30) { nodes { name } } parent { number }
          comments(first: 20) { totalCount nodes { author { login } body createdAt } } lastComments: comments(last: 20) { nodes { author { login } body createdAt } } } }
      }"""
QUERY = """query($q: String!, $first: Int!, $after: String) {
  search(query: $q, type: ISSUE, first: $first, after: $after) {
    pageInfo { hasNextPage endCursor }
    nodes { %s }
  }
}""" % FIELDS
ONE = """query($o: String!, $n: String!, $i: Int!) {
  repository(owner: $o, name: $n) { issueOrPullRequest(number: $i) { %s ... on Issue { state body } ... on PullRequest { state body } } }
}""" % FIELDS


def names(conn):
    return [n.get("name") for n in ((conn or {}).get("nodes") or []) if n]


def is_pr(item):
    return item.get("__typename") == "PullRequest" or "isDraft" in item


# A check run that failed (scripts/needed-a-person.py reads them the same
# way): a CANCELLED one is none (#713), superseded by a newer run of its
# concurrency group (the "What waits" view's own, for one) or stopped by a
# person, though GitHub folds it into the rollup's FAILURE.
FAILED_RUN = {"FAILURE", "TIMED_OUT", "STARTUP_FAILURE"}
FAILED_STATUS = {"FAILURE", "ERROR"}


def failed_checks(rollup):
    """The names of the head's checks that failed, from the rollup's
    contexts: a check run concluded FAILURE, TIMED_OUT or STARTUP_FAILURE,
    or a commit status FAILURE or ERROR; never a cancelled run. Pure."""
    out = []
    for c in ((rollup or {}).get("contexts") or {}).get("nodes") or []:
        if not c:
            continue
        if c.get("__typename") == "StatusContext" or "context" in c:
            if (c.get("state") or "").upper() in FAILED_STATUS:
                out.append(c.get("context") or "")
        elif (c.get("conclusion") or "").upper() in FAILED_RUN:
            out.append(c.get("name") or "")
    return out


def _verdict_check():
    """(check, app) of the engine's own verdict (org.yml `identities.gate`),
    which keeps its own wait (#1745); ("", "") unread."""
    try:
        gate = (org.load().get("identities") or {}).get("gate") or {}
    except (OSError, ValueError, AttributeError, TypeError):
        return "", ""
    return str(gate.get("check") or ""), str(gate.get("app") or "")


def uncounted_red(rollup):
    """(counted, other): the names of the head's failed checks (as
    failed_checks reads them) the sweep counts (COUNTED_APPS), and those it
    does not: a check run of another App, or a commit status (#1745). The
    engine's own verdict is neither. Pure but for org.yml."""
    counted, other = [], []
    verdict = _verdict_check()
    for c in ((rollup or {}).get("contexts") or {}).get("nodes") or []:
        if not c:
            continue
        if c.get("__typename") == "StatusContext" or "context" in c:
            if (c.get("state") or "").upper() in FAILED_STATUS:
                other.append(c.get("context") or "")
            continue
        if (c.get("conclusion") or "").upper() not in FAILED_RUN:
            continue
        app = (((c.get("checkSuite") or {}).get("app") or {}).get("slug")) or "github-actions"
        name = c.get("name") or ""
        if verdict[0] and (name, app) == verdict:
            continue
        (counted if app in COUNTED_APPS else other).append(name)
    return counted, other


def scan_wait(board, head):
    """#1745: what the pull request's board says of its code scanning at
    HEAD (autopilot.py head-checks): the same alerts after its round
    (`scan_same`), or alerts that could not be read (`scan_unread`); ""
    for neither. Its text on one line, backticks off. Pure."""
    clean = lambda t, n: " ".join(str(t or "").replace("`", "'").split())[:n]
    same = board.get("scan_same")
    if head and isinstance(same, dict) and same.get("head") == head:
        alerts = [a for a in same.get("alerts") or [] if isinstance(a, dict)]
        listed = ", ".join(clean(f"{a.get('rule')} {a.get('path')}" + (f":{a.get('line')}" if a.get("line") is not None else ""), 200)
                           for a in alerts[:5]) + (", …" if len(alerts) > 5 else "")
        return f"{SCAN_SAME}: {listed or clean(same.get('check'), 120)}"
    unread = board.get("scan_unread")
    if head and isinstance(unread, dict) and unread.get("head") == head:
        return SCAN_UNREAD.format(check=clean(unread.get("check"), 120) or "code scanning")
    return ""


def checks_state(rollup):
    """The head's checks as one state, FAILURE only for a check that failed
    (failed_checks): when GitHub's rollup says FAILURE or ERROR and no
    context failed, it is PENDING while one still runs, else SUCCESS. A
    rollup without its contexts, or with more than were read, keeps
    GitHub's state. Pure."""
    rollup = rollup or {}
    state = rollup.get("state") or ""
    contexts = rollup.get("contexts")
    if state not in ("FAILURE", "ERROR") or not isinstance(contexts, dict) or not contexts.get("nodes"):
        return state
    if failed_checks(rollup):
        return "FAILURE"
    if (contexts.get("pageInfo") or {}).get("hasNextPage"):
        return state
    running = [c for c in contexts["nodes"] if c and (
        (c.get("state") or "").upper() in ("PENDING", "EXPECTED") if (c.get("__typename") == "StatusContext" or "context" in c)
        else (c.get("status") or "COMPLETED").upper() != "COMPLETED")]
    return "PENDING" if running else "SUCCESS"


# The checks a fix round starts on (#741, autopilot.py FIX_JOBS), as the
# check runs are named: the conventions', the review's, the security
# gate's (#956) and "Test first"'s jobs (#972, an organisation check in
# every repository), and in the central repository (its own
# pull-request.yml) actionlint and the scripts too. A repository's own workflow is not among them: nothing re-runs it.
FIX_CHECKS = ("conventions /", "review /", "security-gate /", "test-first /", "actionlint", "Scripts (self-tests)", "Scripts (self-tests) /")
CENTRAL_ONLY = ("actionlint", "Scripts (self-tests)", "Scripts (self-tests) /")
FIX_ROUND, ROUNDS_SPENT = "the autopilot's fix round", "its checks fail after its rounds"
# #1392 C9: a check of the repository's own that failed on an autopilot
# pull request is the hourly sweep's (autopilot.py head-checks: run again,
# or a fix round), never a person's to run again; and a fix round or checks
# said to run only while one does: otherwise the next sweep's.
NOT_RERUN = "its own check, for the autopilot's next sweep"
NEXT_SWEEP = "the autopilot's next sweep"
# #1745: the Apps whose red checks the sweep counts (autopilot.py
# head-checks): GitHub Actions' own (re-run, then a fix round) and code
# scanning's (a fix round from its alerts). A red check of any other App,
# or a commit status, is no step of the sweep's: a person's. An App the
# rollup does not name counts as GitHub Actions', as before it.
COUNTED_APPS = ("github-actions", "github-advanced-security")
SCAN_SAME = "the same code-scanning alerts after its round"
SCAN_UNREAD = "the alerts of `{check}` could not be read: nothing starts for it"
OTHER_APP = "a red check of another App, which the autopilot neither runs again nor fixes"
# #1392 C8: a red Dependabot pull request of a product is the autopilot's
# (the `dependabot-red` lane: the sweep re-runs it, then opens its issue);
# in DiluxOne/.github no lane takes it, so a person's. Never `dependabot`.
DEPENDABOT_RED = "the autopilot's take of this red Dependabot update"
DEPENDABOT_CENTRAL = "a red Dependabot update, which no lane takes here"
DEPENDABOT_LOGINS = ("dependabot", "dependabot[bot]", "app/dependabot")
# #1469: the review's threads on a pull request of a bot other than
# dilux-bot, which cannot answer them: while a check of its head runs, the
# review at that head resolves what it no longer raises; after it, what is
# still open is a finding it still raises, whoever decides.
THREADS_SETTLE = "which the review at this head settles"
THREADS_RAISED = "the review still raises"
BOARD_EDITED = "its board edited by hand"
# #1500 C4: a required workflow GitHub did not start at the head, which the
# hourly sweep could not start again (`required_unstarted_head`).
REQUIRED_UNSTARTED = "the required workflow did not start at its head"


def other_bot(author):
    """#1469: whether AUTHOR (a pull request's `author`, or its login) is
    a bot other than dilux-bot: Dependabot, a `[bot]` or `app/` login, or
    GraphQL's `__typename` Bot. Pure."""
    login = str((author.get("login") if isinstance(author, dict) else author) or "")
    if not login or login in BOT_LOGINS:
        return False
    typename = author.get("__typename") if isinstance(author, dict) else None
    return login.lower() in DEPENDABOT_LOGINS or login.endswith("[bot]") or login.startswith("app/") or typename == "Bot"


# #1179: an autopilot pull request the merge queue kept dropping on one
# check waits on that check's bug (autopilot.py queue-bug, `queue_bug` on
# its board), a role: nobody is mentioned.
QUEUE_BUG, BUG = "the bug of its failing check", "the bug of the failing check"
# #1348: one a person took out of the merge queue stays out (`queue_out_by`
# on its board, at its head), named without a mention; one the autopilot
# took out itself to push a fix (`queue_out_self`) waits on that push.
QUEUE_OUT = "{by} took it out of the merge queue: it stays out until a person queues it again"
QUEUE_SELF = "the autopilot took it out of the merge queue to push a fix"
# #1068 C5: one whose failed checks fail at the head of the default branch
# too waits on the issue of that failure (autopilot.py main-red, `main_red`
# on its board), a role too: nobody is mentioned.
MAIN_RED, MAIN_ISSUE = "the failure on main", "the issue of the failure on main"


def main_red_checks(board):
    """#1461 C2: the inherited checks a board names (`main_red_checks`,
    autopilot.py main_red_names): strings alone, on one line, with no
    backtick nor angle bracket, at most 10 of 120 characters. Pure."""
    got = board.get("main_red_checks") if isinstance(board, dict) else None
    out = []
    for n in got if isinstance(got, list) else []:
        n = re.sub(r"[`<>]", "", " ".join(n.split()))[:120].strip() if isinstance(n, str) else ""
        if n and n not in out:
            out.append(n)
    return out[:10]
# #1641: its decision found a criterion the sealed Spec places in another
# repository whose issue is still open (the board's `elsewhere_wait`, written
# by autopilot.py elsewhere-wait at the head decided): no fix round, that issue.
ELSEWHERE, ELSEWHERE_WHO = "a criterion carried out in another repository", "the other repository's issue"
# #1318: one whose own check fails the same way after the autopilot's
# round for it (autopilot.py own-fix, `own_fix_same` on its board).
OWN_SAME = "its own check fails the same way after its round"
# #1318 C5: one whose description the review found not to match the code at
# its head (merge-method.py person, `description_mismatch_head`) waits on the
# autopilot's round that corrects it; the same description after that round
# (`description_fix_text` at `description_fix_head`), on a person.
DESCRIPTION_SAME = "its description still does not match after its round"
# #2080: one the merge decision still refuses at its head once the fix round
# it asked for there is over (standing_refusal): a comment of someone who
# decides starts a round while one is left (autopilot.py hint_of, #1127).
REFUSED_STILL = "still refused after its fix round"
REFUSED_SPENT = "still refused after its fix round, with its rounds spent"
# #1377: a ready one a round of the autopilot works on (`round_running` on
# its board, merge-method.py merge_hold), or whose lost round is being made up
# (`lost_round`, count 1), waits on the autopilot, ahead of its checks and of
# a person's merge; two lost in a row (count 2) are a person's.
# #1533: one whose merge decision or review GitHub's API rate limit stopped
# at its head (`rate_limited` at `rate_limited_head` on its board, not re-run
# yet: `rate_limited_rerun`) waits on that limit, a role: nobody is
# mentioned; the hourly sweep runs the job again once the limit reset.
RATE_LIMIT_WHO = "GitHub's API rate limit"
RATE_LIMIT_WAIT = "GitHub's API rate limit, until {when}: the engine runs its {job} again on its own then"
# #1640: a check GitHub's API rate limit cut at the head (`api_limit_checks`
# at `api_limit_head` on the board, autopilot.py head_checks_apply) waits on
# that limit too, with no fix round: it runs again after the reset, or,
# its tries spent (`api_limit_spent`), it waits one more window of the limit
# at most (autopilot.py API_LIMIT_SPENT_WAIT): then the sweep clears the keys,
# and its red check takes the usual way, which ends in a stop naming a person.
# Never while another check is red at the head (limit_alone).
API_LIMIT_WAIT = "GitHub's API rate limit stopped {jobs}, until {when}: it runs again then, and no fix round starts"
API_LIMIT_SPENT = ("GitHub's API rate limit stopped {jobs} at every try at this head: it waits on the limit for one more "
                   "window at most, then its red check takes the usual way, which asks a person")
ROUND_UNDER_WAY = "a round under way"
LOST_MAKEUP = "a lost round being made up"
LOST_TWICE = "two rounds lost in a row"


def body_text(body):
    """The review record's `text` of a description (claude-review.yml: the
    SHA-256 of the body, carriage returns off, cut to 16). Pure."""
    import hashlib
    return hashlib.sha256(str(body or "").replace("\r", "").encode("utf-8")).hexdigest()[:16]


def description_waits(pr, board, head):
    """Whether the review's description mismatch at `head` is what the
    autopilot's own ready pull request waits on (#1318 C5). Pure."""
    author = ((pr.get("author") or {}).get("login") or "")
    return ("autopilot" in names(pr.get("labels")) and author in BOT_LOGINS and not pr.get("isDraft")
            and bool(head) and board.get("description_mismatch_head") == head)


def fix_check(name, repo=None):
    """Whether a failed check of that name starts a fix round in `repo`
    (OWNER/NAME; None, the central one's gates too). Pure."""
    name = str(name or "")
    gates = FIX_CHECKS if repo in (None, org.CENTRAL) else tuple(p for p in FIX_CHECKS if p not in CENTRAL_ONLY)
    return any(name.startswith(p) if p.endswith(" /") else name == p for p in gates)


def rounds_cap(key="autopilot-rounds", default=3):
    """policy/autonomy.yml's autopilot-rounds, or its KEY."""
    import autonomy  # noqa: E402  only for a pull request of the autopilot's
    return int(autonomy.load(os.path.join(HERE, "..", "policy", "autonomy.yml")).get(key, default))


_RECEIPTS = []


def board_of(item, read_all=None):
    """(state, intact) of the item's board (#802): dilux-bot's own last
    `dx-board` comment, parsed by receipts.py (graphql_board); none is an
    empty state, and a comment by anyone else is never the board. Its
    first and last comments are read with the item; when the board is in
    neither, all of the bot's comments are read (read_all, for the
    self-test; else receipts.py bot_comments, from the item's repository)."""
    if not _RECEIPTS:
        _RECEIPTS.append(_receipts())
    rc = _RECEIPTS[0]
    if read_all is None:
        repo, number = ((item.get("repository") or {}).get("nameWithOwner"), item.get("number"))
        read_all = (lambda: [b for _, b in rc.bot_comments(repo, number)]) if repo and number else None
    return rc.graphql_board(item, BOT_LOGINS, read_all)


def answered_after(when, items, deciders):
    """Whether someone who decides (the maintainers the question's mention
    names) commented on one of the items after `when` (#1346 C4): their
    answer, before review-reply clears `asked`. A bot's comment never is.
    Pure."""
    for it in items:
        for c in list(((it or {}).get("comments") or {}).get("nodes") or []) + list(((it or {}).get("lastComments") or {}).get("nodes") or []):
            login = ((c or {}).get("author") or {}).get("login") or ""
            at = (c or {}).get("createdAt")
            if login in deciders and login not in BOT_LOGINS and not login.endswith("[bot]") and isinstance(at, str) and at > when:
                return True
    return False


def asked(item, state=None, deciders=None, also=()):
    """Whether the autopilot's question waits on the item: `asked` on its
    board (#802), or the label an item not migrated yet carries; not once
    it is answered (#1346 C4): `answered` on the board, or a comment by
    someone who decides (`deciders`, org.yml's maintainers when None) on the
    item or on `also` (its pull request) after the board's `asked`. Pure."""
    state = board_of(item)[0] if state is None else state
    if state.get("answered"):
        return False
    when = state.get("asked")
    if isinstance(when, str) and when:
        items = [item] + list(also)
        return not answered_after(when, items, org.MAINTAINERS if deciders is None else deciders)
    return bool(when) or "autopilot:waiting" in names(item.get("labels"))


def rounds_spent(labels, state=None):
    """The fix rounds already run: `rounds` on the pull request's board
    (#802), or the highest autopilot:round-N label of one not migrated
    yet. Pure."""
    old = max([int(l.rsplit("-", 1)[1]) for l in labels if re.fullmatch(r"autopilot:round-\d+", l)] or [0])
    on_board = (state or {}).get("rounds")
    return max(old, on_board if isinstance(on_board, int) else 0)


_BUGS = {}


def bug_open(url):
    """Whether the issue at URL (https://github.com/<o>/<r>/issues/<n>) is
    open (#1179), read once per run; one that cannot be read is not, so the
    pull request waits on a person rather than on a bug nobody checked."""
    if url not in _BUGS:
        m = re.fullmatch(r"https://github\.com/([\w.-]+/[\w.-]+)/issues/([0-9]+)", url)
        try:
            _BUGS[url] = bool(m) and gh("api", f"repos/{m.group(1)}/issues/{m.group(2)}", "--jq", ".state").strip() == "open"
        except RuntimeError:
            _BUGS[url] = False
    return _BUGS[url]


def rate_limit_wait(board, head):
    """The reset (epoch seconds) for which the pull request at HEAD waits
    on GitHub's API rate limit (#1533), 0 when it does not: `rate_limited`
    (a number of 12 digits at most) at `rate_limited_head` = HEAD, and no
    `rate_limited_rerun` of that reset. Pure."""
    board = board if isinstance(board, dict) else {}
    value = board.get("rate_limited")
    text = "" if value is None or isinstance(value, bool) else str(value)
    if not re.fullmatch(r"[0-9]{1,12}", text) or not head or str(board.get("rate_limited_head") or "") != head:
        return 0
    return int(text) if str(board.get("rate_limited_rerun") or "") != text else 0


def api_limit_wait(board, head):
    """The checks GitHub's API rate limit cut at HEAD (#1640), from the
    board: {checks, reset (epoch seconds, 0 unread), spent}, or None when
    the board names none at that head. Pure."""
    board = board if isinstance(board, dict) else {}
    checks = board.get("api_limit_checks")
    if not head or str(board.get("api_limit_head") or "") != head or not isinstance(checks, list):
        return None
    checks = [" ".join(str(c).replace("`", "").split())[:120] for c in checks if isinstance(c, str) and c.strip()]
    if not checks:
        return None
    reset = board.get("api_limit_reset")
    reset = reset if isinstance(reset, int) and not isinstance(reset, bool) and 0 < reset < 10 ** 12 else 0
    return {"checks": checks, "reset": reset, "spent": board.get("api_limit_spent") is True}


def limit_alone(rollup, checks):
    """Whether CHECKS (the ones GitHub's API rate limit cut, api_limit_wait)
    are the head's only failed checks, as failed_checks reads the rollup;
    the engine's own verdict is left out (#1745), as it is red with them.
    Pure but for org.yml."""
    verdict = _verdict_check()[0]
    return all(n in checks for n in failed_checks(rollup) if not (verdict and n == verdict))


def elsewhere_wait(board, head):
    """The board's `elsewhere_wait` at HEAD (#1641), with its issues' full
    URLs, or None; none once a later decision wrote its own outcome
    (`decision`, merge-method.py decision_pairs). Pure."""
    wait = board.get("elsewhere_wait") if isinstance(board, dict) else None
    if not isinstance(wait, dict) or not head or wait.get("head") != head or board.get("decision") != "elsewhere":
        return None
    urls = [u for u in wait.get("urls") or [] if isinstance(u, str) and re.fullmatch(r"https://github\.com/[A-Za-z0-9-]+/[A-Za-z0-9._-]+/issues/\d+", u)]
    return {**wait, "urls": urls} if urls else None


# #1623: a merge decision that waits for a required check still queued or
# in progress at the head (merge-method.py wait, the board's `check_wait` at
# `check_wait_head`): on those checks while one runs or, #1968, while one of
# them has no check run yet, then on the sweep.
CHECK_WAIT = "waits for the required check(s) {names}"
CHECK_WAIT_SWEEP = "its required checks finished: decided again by the next sweep"


def check_wait(board, head):
    """The check names of the board's `check_wait` at HEAD (#1623), or
    []: none at another head, or once a later decision wrote its own
    outcome (`decision` not `wait`). Pure."""
    if not isinstance(board, dict) or not head or board.get("check_wait_head") != head or board.get("decision") != "wait":
        return []
    names = board.get("check_wait")
    return [str(n) for n in names if isinstance(n, str) and n] if isinstance(names, list) else []


def refusal_line(why):
    """A refusal's reason as data on one line: no backtick, 300 characters
    at most. Pure."""
    return " ".join(str(why or "").replace("`", "'").split())[:300]


def refusal_kind(board, why):
    """The kind of the refusal WHY (autopilot.py fixable_refusal, the one
    definition), "" when no round fixes it. A reason the board cut (it ends
    in "…", merge-method.py person) is of the kind asked when the reason
    kept at the ask (`refusal_fix_why`) starts with it. Pure."""
    if not _AUTOPILOT:
        _AUTOPILOT.append(_module("autopilot", "autopilot.py"))
    kind = _AUTOPILOT[0].fixable_refusal(why)
    if kind or not str(why).endswith("…"):
        return kind
    cut, kept = (" ".join(str(t or "").replace("`", "'").split()) for t in (str(why)[:-1], board.get("refusal_fix_why")))
    return str(board.get("refusal_fix_kind") or "") if cut and kept.startswith(cut) else ""


def refusal_over(board, head, verdict=False, red=()):
    """#2080: why the merge decision still refuses the pull request at HEAD
    once the fix round it asked for there is over, on one line; "" when it
    does not, or a round is still to come, under way, lost or sent back.
    From its board: the ask is of this head (`refusal_fix_head`), its round
    ran (`rounds` grew since, or merge-method.py refusal_round_ran), and the
    reason is of a kind asked there (`refusal_fix_kinds`): the engine's
    verdict's (`verdict_refused_why`) when VERDICT says that check is red,
    else the decision's (`person_merges`). It must name each other RED check
    of the head (a job `<check> (…)` is that check's): one it does not name
    is the sweep's, as before. Pure but for the clock."""
    if not head or board.get("refusal_fix_head") != head or not isinstance(board.get("refusal_fix_rounds"), int):
        return ""
    mm = _merge_method()
    if mm.merge_hold(board, now_()) or board.get("silent_retry") == head:
        return ""
    if rounds_spent((), board) <= board["refusal_fix_rounds"] and not mm.refusal_round_ran(board, head, now_()):
        return ""
    kinds = board.get("refusal_fix_kinds")
    kinds = [k for k in (kinds if isinstance(kinds, list) else [board.get("refusal_fix_kind")]) if k]
    for key in (("verdict_refused_why", "verdict_refused_head") if verdict else None, ("person_merges", "person_merges_head")):
        why = str(board.get(key[0]) or "") if key and board.get(key[1]) == head else ""
        named = re.findall(r"[`']([^`']+)[`']", why)
        if why and refusal_kind(board, why) in kinds and all(any(r == n or r.startswith(f"{n} (") for n in named) for r in red):
            return refusal_line(why)
    return ""


def standing_refusal(pr, board, head):
    """refusal_over for the pull request PR as read: "" but for the
    autopilot's own, ready for review, and for a head whose failed checks
    were not all read. Pure but for org.yml and the clock."""
    if "autopilot" not in names(pr.get("labels")) or ((pr.get("author") or {}).get("login") or "") not in BOT_LOGINS or pr.get("isDraft"):
        return ""
    commits = (pr.get("commits") or {}).get("nodes") or []
    rollup = ((commits[-1] if commits else {}).get("commit") or {}).get("statusCheckRollup") or {}
    counted, other = uncounted_red(rollup)
    failed = failed_checks(rollup)
    if checks_state(rollup) in ("FAILURE", "ERROR") and (not failed or ((rollup.get("contexts") or {}).get("pageInfo") or {}).get("hasNextPage")):
        return ""
    return refusal_over(board, head, verdict=len(failed) > len(counted) + len(other), red=counted + other)


def refusal_wait(pr, board, head, rounds=None):
    """(what blocks it, on whom it waits) for a pull request whose refusal
    stands after its round (standing_refusal), or None: the maintainer, or
    the autopilot's round once one is asked for again (`autopilot:continue`
    on an issue it closes, which an answer adds)."""
    if not standing_refusal(pr, board, head):
        return None
    if any("autopilot:continue" in names(i.get("labels")) for i in (pr.get("closingIssuesReferences") or {}).get("nodes") or []):
        return FIX_ROUND, AUTOPILOT
    spent = rounds_spent(names(pr.get("labels")), board) >= (rounds_cap() if rounds is None else rounds)
    return (REFUSED_SPENT if spent else REFUSED_STILL), MAINTAINER


def refused_wait(board, head):
    """The board's `waits` for a pull request the engine's verdict still
    refuses at HEAD after its round, with rounds left (autopilot.py
    verdict_ask_apply), worded as waits_of does; None when none stands."""
    why = refusal_over(board, head, verdict=True)
    return {"role": MAINTAINER, "what": f"{action(REFUSED_STILL)}: {why}"} if why else None


def blocker_of(pr, rounds=None, deciders=None):
    """(what blocks it, on whom it waits) for one pull request; `rounds`,
    autopilot-rounds (policy/autonomy.yml when None); `deciders`, whose
    comment answers a question (asked). Pure but for that."""
    labels = names(pr.get("labels"))
    author = ((pr.get("author") or {}).get("login") or "")
    autopilot = "autopilot" in labels and author in BOT_LOGINS
    issues = (pr.get("closingIssuesReferences") or {}).get("nodes") or []
    if "needs-human" in labels:
        return "needs-human", MAINTAINER
    board, intact = board_of(pr)
    boards = [board_of(i) for i in issues]
    # #802: a board edited by hand reads as the most restrictive state.
    if not intact or not all(ok for _, ok in boards):
        return BOARD_EDITED, MAINTAINER
    # Only at the head the queue dropped, and while the bug is open: a new
    # head waits on its own checks, a closed bug on whoever re-queues it.
    head = ((((pr.get("commits") or {}).get("nodes") or [{}])[-1] or {}).get("commit") or {}).get("oid") or ""
    bug = str(board.get("queue_bug") or "")
    if autopilot and not pr.get("isDraft") and bug.startswith("https://github.com/") and head and board.get("queue_bug_head") == head and bug_open(bug):
        return QUEUE_BUG, BUG
    # #1348: a person took it out of the merge queue at this head
    # (autopilot.py queue-back, `queue_out_by`): it stays out until a
    # person queues it again; the autopilot took it out itself to push a
    # fix (`queue_out_self`): its round's push.
    by = str(board.get("queue_out_by") or "")
    if autopilot and not pr.get("isDraft") and by and head and board.get("queue_out_head") == head:
        return QUEUE_OUT.format(by=by), MAINTAINER
    if autopilot and head and board.get("queue_out_self") == head:
        return QUEUE_SELF, AUTOPILOT
    red = str(board.get("main_red") or "")
    # #1196: a draft too, when the agent stopped on a failure main has too
    # (`main_red_stop`), at the head it stopped at.
    if autopilot and (not pr.get("isDraft") or board.get("main_red_stop") is True) and red.startswith("https://github.com/") and head and board.get("main_red_head") == head and bug_open(red):
        return MAIN_RED, MAIN_ISSUE
    if any(asked(i, st, deciders, (pr,)) for i, (st, _) in zip(issues, boards)):
        return "its question", MAINTAINER
    if any("accepted" not in names(i.get("labels")) and i.get("laneAccepted") is not True for i in issues):
        return "an acceptance", MAINTAINER
    # #1533: its decision or review was stopped by GitHub's API rate limit
    # at this head: the engine runs it again once the limit reset, ahead of
    # the failed check that left.
    reset = rate_limit_wait(board, head)
    if reset:
        job = "review" if board.get("rate_limited_job") == "review" else "merge decision"
        when = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(reset))
        return RATE_LIMIT_WAIT.format(when=when, job=job), RATE_LIMIT_WHO
    # #1641: a criterion whose issue in another repository is still open,
    # at this head: that issue, never a fix round.
    if autopilot and elsewhere_wait(board, head):
        return ELSEWHERE, ELSEWHERE_WHO
    commits = (pr.get("commits") or {}).get("nodes") or []
    rollup = ((commits[-1] if commits else {}).get("commit") or {}).get("statusCheckRollup")
    state = checks_state(rollup)
    # #1640: a check GitHub's API rate limit cut at this head, while the
    # head is red: the limit's, ahead of the red-check rule; nobody is asked.
    # Only when they are the head's only red checks: another red one (a
    # product's, a gate's) keeps the red-check rule, which may name a person.
    limited = api_limit_wait(board, head) if state in ("FAILURE", "ERROR") else None
    if limited and limit_alone(rollup, limited["checks"]):
        jobs = ", ".join(f"`{c}`" for c in limited["checks"])
        if limited["spent"] or not limited["reset"]:
            return API_LIMIT_SPENT.format(jobs=jobs), RATE_LIMIT_WHO
        return API_LIMIT_WAIT.format(jobs=jobs, when=time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(limited["reset"]))), RATE_LIMIT_WHO
    if state in ("FAILURE", "ERROR"):
        if author.lower() in DEPENDABOT_LOGINS:
            repo = (pr.get("repository") or {}).get("nameWithOwner") or ""
            return (DEPENDABOT_CENTRAL, MAINTAINER) if repo.lower() == org.CENTRAL.lower() else (DEPENDABOT_RED, AUTOPILOT)
        if not autopilot:
            return "a failed check", AUTHOR
        # #741: the autopilot's own waits on its fix round only when one
        # starts: on a ready one, a check the pipeline fixes failed, and
        # rounds are left. A draft's checks are its own run's work.
        if pr.get("isDraft"):
            return "the autopilot's work", AUTOPILOT
        # #2080: red only for what the merge decision still refuses after
        # its round: no sweep runs the verdict again nor fixes a gate here.
        refused = refusal_wait(pr, board, head, rounds)
        if refused:
            return refused
        repo = (pr.get("repository") or {}).get("nameWithOwner") or None
        if not any(fix_check(n, repo) for n in failed_checks(rollup)):
            # #1745: a check of code scanning whose alerts stayed after its
            # round, or could not be read: a maintainer; a red check of an
            # App the sweep does not count, alone: a person, never a step
            # promised to the next sweep.
            scan = scan_wait(board, head)
            if scan:
                return scan, MAINTAINER
            counted, other = uncounted_red(rollup)
            if other and not counted:
                return f"{OTHER_APP}: {', '.join('`' + n.replace('`', '') + '`' for n in dict.fromkeys(other))}", MAINTAINER
            # #1318: a check of the repository's own that autopilot.py
            # own-fix found the change's to fix, at this head: its fix
            # round, as a gate's; the same failure after it, a person.
            if head and board.get("own_fix_same") == head:
                return OWN_SAME, MAINTAINER
            if head and board.get("own_fix_head") == head:
                if rounds_spent(labels, board) >= (rounds_cap() if rounds is None else rounds):
                    return ROUNDS_SPENT, MAINTAINER
                return FIX_ROUND, AUTOPILOT
            # #928 C3: run again on an error of the runner (update), twice
            # at most since #1345 C6: the checks, not a person.
            return ("checks running", CHECKS) if pr.get("rerun") else (NOT_RERUN, AUTOPILOT)
        if rounds_spent(labels, board) >= (rounds_cap() if rounds is None else rounds):
            return ROUNDS_SPENT, MAINTAINER
        return FIX_ROUND, AUTOPILOT
    open_threads = sum(1 for t in ((pr.get("reviewThreads") or {}).get("nodes") or []) if not t.get("isResolved"))
    if open_threads:
        count = f"{open_threads} unresolved thread{'s' if open_threads > 1 else ''}"
        # #1469: a bot's pull request never waits on its author: the review
        # at this head while one of its checks runs, else whoever decides.
        if not autopilot and other_bot(pr.get("author")):
            if state in ("PENDING", "EXPECTED") and not checks_idle(rollup):
                return f"{count}, {THREADS_SETTLE}", AUTOPILOT
            return f"{count} {THREADS_RAISED}", MAINTAINER
        return count, AUTOPILOT if autopilot else AUTHOR
    if pr.get("isDraft"):
        return ("the autopilot's work", AUTOPILOT) if autopilot else ("a draft", AUTHOR)
    # #1267: the auto-merge could not turn on at this head (its method
    # could not be read, or `gh pr merge` failed): a person, and why,
    # ahead of its checks; a later head is decided again.
    # #1318 C5: the decision at this head found only that the description
    # does not match the code: the autopilot's round corrects it, under the
    # rounds' cap; the same description after it, a person.
    if description_waits(pr, board, head):
        # #2080: refused again for it after the round G7 asked for, with or
        # without a push: no other round is asked.
        if (refusal_wait(pr, board, head, rounds) or ("", ""))[1] == MAINTAINER:
            return DESCRIPTION_SAME, MAINTAINER
        done = rounds_spent(labels, board)
        fix_rounds = board.get("description_fix_rounds")
        if ("body" in pr and board.get("description_fix_head") == head and board.get("description_fix_text") == body_text(pr.get("body"))
                and isinstance(fix_rounds, int) and done > fix_rounds):
            return DESCRIPTION_SAME, MAINTAINER
        if done >= (rounds_cap() if rounds is None else rounds):
            return ROUNDS_SPENT, MAINTAINER
        return FIX_ROUND, AUTOPILOT
    # #1345 C3: G7 refused it at this head for a finding a round fixes
    # (autopilot.py refusal-fix, `refusal_fix_head`): that round, under the
    # rounds' cap; once it ran at this head, with a push or none (#2081,
    # merge-method.py refusal_round_ran), the decision's own again.
    if autopilot and not pr.get("isDraft") and head and board.get("refusal_fix_head") == head:
        done, asked_at = rounds_spent(labels, board), board.get("refusal_fix_rounds")
        if not isinstance(asked_at, int) or (done <= asked_at and not _merge_method().refusal_round_ran(board, head, now_())):
            if done >= (rounds_cap() if rounds is None else rounds):
                return ROUNDS_SPENT, MAINTAINER
            return FIX_ROUND, AUTOPILOT
    lost = board.get("lost_round")
    if lost:
        count = lost.get("count") if isinstance(lost, dict) else None
        return (LOST_MAKEUP, AUTOPILOT) if count in (None, 1) else (LOST_TWICE, MAINTAINER)
    hold = _merge_method().merge_hold({"round_running": board.get("round_running")}, now_()) if board.get("round_running") else ""
    if hold:
        run = board.get("round_running")
        url = str(run.get("url") or "") if isinstance(run, dict) else ""
        return (f"{ROUND_UNDER_WAY}: {url}" if url.startswith("https://github.com/") else ROUND_UNDER_WAY), AUTOPILOT
    # #1500 C4: the hourly sweep could not start the required workflow at
    # this head (autopilot.py sweep required-start: a re-run or push GitHub
    # refused, a branch it may not push, or a second time): its checks
    # never come, so no merge and no "checks running".
    if head and board.get("required_unstarted_head") == head:
        return REQUIRED_UNSTARTED, MAINTAINER if autopilot else AUTHOR
    failed = str(board.get("merge_failed") or "")
    if failed and head and board.get("merge_failed_head") == head:
        return failed, MAINTAINER
    # #1623: the decision at this head waits for a required check still
    # queued or in progress (merge-method.py wait): those checks while one
    # runs, or while one of them is not created yet (#1968: nothing listed
    # runs, and it has not finished), then the next sweep's decision; never
    # a person.
    waits = check_wait(board, head)
    if waits:
        if (state in ("PENDING", "EXPECTED") and not checks_idle(rollup)) or _merge_method().not_created(rollup, waits):
            return CHECK_WAIT.format(names=", ".join(f"`{n}`" for n in waits)), CHECKS
        return CHECK_WAIT_SWEEP, AUTOPILOT
    # #1282: the decision at this head left the merge to a person, while
    # GitHub may still expect a check: the maintainer's merge, and why.
    person = str(board.get("person_merges") or "")
    if person and head and board.get("person_merges_head") == head:
        # #2080: refused again after its round: an answer in words, which
        # starts another, never a merge.
        refused = refusal_wait(pr, board, head, rounds)
        if refused:
            return refused
        return f"a person's merge: {person}", MAINTAINER
    if state in ("PENDING", "EXPECTED"):
        # #1392 C9: "checks running" only while one is queued or in
        # progress; one GitHub expects that nothing runs is the sweep's to
        # run again (autopilot.py head-checks, an absent check).
        if checks_idle(rollup):
            return (NEXT_SWEEP, AUTOPILOT) if autopilot else ("its required checks have not run", AUTHOR)
        return "checks running", CHECKS
    return "a person's merge", MAINTAINER


def checks_idle(rollup):
    """Whether the head's rollup lists its checks and none of them is
    queued or in progress (a status PENDING counts as running); False when
    the contexts were not read, or not all of them. Pure."""
    contexts = (rollup or {}).get("contexts")
    if not isinstance(contexts, dict) or (contexts.get("pageInfo") or {}).get("hasNextPage") or "nodes" not in contexts:
        return False
    for c in contexts.get("nodes") or []:
        if not c:
            return False
        if c.get("__typename") == "StatusContext" or "context" in c:
            if (c.get("state") or "").upper() == "PENDING":
                return False
        elif (c.get("status") or "COMPLETED").upper() != "COMPLETED":
            return False
    return True


def round_due(pr):
    """#1392 C9: whether a fix round of the autopilot is queued or running
    for this pull request: an issue it closes carries `autopilot:continue`,
    an issue's board has `red_checks` at this head (the sweep asked for
    it), or an autopilot run of the issue is queued or in progress (`busy`,
    set by update). None when `busy` was not read: the caller keeps its
    answer. Pure but for board_of."""
    issues = (pr.get("closingIssuesReferences") or {}).get("nodes") or []
    commits = (pr.get("commits") or {}).get("nodes") or []
    head = ((commits[-1] if commits else {}).get("commit") or {}).get("oid") or ""
    if any("autopilot:continue" in names(i.get("labels")) for i in issues):
        return True
    if head and any(board_of(i)[0].get("red_checks_head") == head for i in issues):
        return True
    if "busy" not in pr:
        return None
    return bool(pr.get("busy"))


def blocker(pr, rounds=None, deciders=None):
    """blocker_of (what blocks it, on whom it waits), where the autopilot's
    fix round is said only while one is queued or running (#1392 C9,
    round_due): else it waits on the next sweep."""
    found = blocker_of(pr, rounds, deciders)
    if found == (FIX_ROUND, AUTOPILOT) and round_due(pr) is False:
        return NEXT_SWEEP, AUTOPILOT
    return found


_LANE_ACCEPTED = {}


def lane_accepted(item, read=None, judge=None):
    """#1110 C2, #1487: each issue that lacks `accepted` but has a parent
    (a decision's sub-issue) or a `lane:<name>` label (a policy lane's
    issue, dependabot-red's among them), the pull request's closing issues
    or the issue itself, is read whole as G2 reads it (autonomy.read_issue)
    and judged with the function the gates use (autonomy.lane_accepts), with
    the run that opened it (#1546: bugfix-reproduced needs it);
    the answer is set on its node as `laneAccepted`, for blocker and
    issue_blocker. Once per issue and run; a read or judgement that fails,
    or a lane that refuses, leaves it unaccepted. An issue with neither is
    never read. read and judge are for the self-test."""
    nodes = ((item.get("closingIssuesReferences") or {}).get("nodes") or []) if is_pr(item) else [item]
    for node in nodes:
        if not node or "accepted" in names(node.get("labels")):
            continue
        if not node.get("parent") and not any(n.startswith("lane:") for n in names(node.get("labels"))):
            continue
        repo = (node.get("repository") or {}).get("nameWithOwner") or ((item.get("repository") or {}).get("nameWithOwner") or "")
        key = f"{repo}#{node.get('number')}"
        if key not in _LANE_ACCEPTED:
            try:
                import autonomy  # noqa: E402  only for a lane's issue
                issue = (read or autonomy.read_issue)(repo, node.get("number"))
                # #1748: with the reads the gates give the lane (a sync
                # lane's compare, the carry's advisory), the issue alone.
                ok = bool(issue) and (judge or (lambda i, r: autonomy.lane_accepts(autonomy.policy_in_force(), i, autonomy.read_run(i, r), r, os.environ.get("DX_AUTOPILOT", ""),
                                                                                   autonomy.issue_reads(r))))(issue, repo)[0]
            except (RuntimeError, ValueError, KeyError, TypeError, AttributeError, OSError) as err:  # fails closed: today's board
                print(f"::warning::{key}'s acceptance could not be read: {err}")
                ok = False
            _LANE_ACCEPTED[key] = ok is True
        node["laneAccepted"] = _LANE_ACCEPTED[key]
    return item


def started(issue):
    """Whether an open pull request already closes ISSUE (#1347): its
    `dependency` wait on the board is then over, whatever the key still
    says (the start clears it, autopilot.yml and the sweep). Pure."""
    refs = issue.get("closedByPullRequestsReferences") or {}
    return bool(refs.get("totalCount") or refs.get("nodes"))


def closed_hold(board):
    """The closed pull request that holds the issue, from its board's
    `closed_hold` (#1538), or None when it names none. Pure."""
    hold = board.get("closed_hold")
    return hold if isinstance(hold, dict) and isinstance(hold.get("pr"), int) else None


def hold_after_question(board):
    """Whether the board's `closed_hold` (#1538) came after its `asked`
    (#1563): both ISO 8601 UTC time strings, compared as strings, as
    answered_after does. A question asked before a person closed the pull
    request can no longer be answered usefully, so the hold goes first; a
    question asked after it, a hold with no `at` or an `asked` with no time
    (the legacy label) leave the question first. Pure."""
    at, when = (closed_hold(board) or {}).get("at"), board.get("asked")
    return isinstance(at, str) and isinstance(when, str) and bool(at) and bool(when) and at > when


# #1459: an accepted issue the fit check found incomplete.
ANSWERS = "its answers"


def issue_blocker(issue, deciders=None):
    """(what blocks it, on whom it waits) for one issue, or None when
    nothing waits on anyone (the triage has not answered yet, or it is one
    of the bot's own run: issues). Pure."""
    labels = names(issue.get("labels"))
    if any(l.startswith("run:") for l in labels):
        return None
    if "needs-human" in labels:
        return "needs-human", MAINTAINER
    board, intact = board_of(issue)
    if not intact:
        return BOARD_EDITED, MAINTAINER
    # #1487: a lane's acceptance (lane_accepted) is an acceptance.
    accepted = "accepted" in labels or issue.get("laneAccepted") is True
    # #1563: a question asked before a person closed its pull request
    # unmerged gives way to the hold, which says what moves the issue.
    if accepted and hold_after_question(board) and not started(issue):
        return CLOSED_HOLD, MAINTAINER
    if asked(issue, board, deciders):
        return "its question", MAINTAINER
    if "claimed" in labels:
        return "the claimed work", CLAIMANT
    if "incomplete" in labels:
        # #1459: accepted, then found incomplete: its answers are a
        # decider's, sealed again with the PRD, never its author's alone.
        if "accepted" in labels:
            return ANSWERS, MAINTAINER
        return "completing it", AUTHOR
    if "needs-info" in labels:
        return "the answer", AUTHOR
    if not accepted and "awaiting-acceptance" in labels:
        return "an acceptance", MAINTAINER
    if accepted and closed_hold(board) and not started(issue):
        return CLOSED_HOLD, MAINTAINER
    dep = str(board.get("dependency") or "")
    # #1363: `#7` (#1347's), `owner/repo#7` (another repository), or a
    # name that names nothing (a private blocker, unread ones).
    if accepted and DEPENDENCY_KEY.fullmatch(dep) and not started(issue):
        return DEPENDENCY, DEPENDS
    if accepted:
        return "the autopilot's work", AUTOPILOT
    return None


# What the person does, said on the board and in the mention.
ACTIONS = {
    "needs-human": "a person takes it from here (`needs-human`): read why and decide",
    BOARD_EDITED: "the state on its board was edited by hand, so the autopilot counts nothing from it: restore the bot's last board (the comment's history has it)",
    "its question": "answer the autopilot's question",
    "an acceptance": "accept it (the `accepted` label) or say why not",
    "a failed check": "fix the failed check",
    QUEUE_BUG: "the check is fixed (its bug says which), then the pull request is re-queued",
    ELSEWHERE: "the issue in the other repository is carried out and closed by its merged pull request: then the hourly sweep decides this one again; nothing is pushed here meanwhile",
    MAIN_RED: "the checks that fail on the default branch too are fixed there (the issue says which), then they run again here on their own",
    ROUNDS_SPENT: "its checks still fail after the autopilot's rounds: read the failed check and decide (take it over, close it, or give it one more round with `/autopilot more <hint>` on the issue)",
    NOT_RERUN: "a check of the repository's own failed: the autopilot's next sweep runs it again, or starts a fix round from its output",
    NEXT_SWEEP: "nothing runs for it now: the autopilot's next sweep runs its red or missing checks again, or starts its fix round",
    REQUIRED_UNSTARTED: "find why GitHub could not start the required workflow at this head (its run ended in startup_failure, or there is none, and the sweep could not start it again), then push to start it",
    "its required checks have not run": "find why its required checks did not start (a workflow that does not trigger on it, or one cancelled before its jobs)",
    OWN_SAME: "its own check fails the same way after the autopilot's round: read it and decide (take it over, or close it)",
    DESCRIPTION_SAME: "the review still finds its description does not match the code after the autopilot's round: correct it, or take it over",
    # #2080: what to do first, then the refusal: the board's row and the
    # mention keep 200 characters, and waits_of adds the reason.
    REFUSED_STILL: f"answer in words here (its next round starts from it), take it over or close it: {REFUSED_STILL}",
    REFUSED_SPENT: f"take it over, close it, or give it one more round with `/autopilot more <hint>` on the issue: {REFUSED_STILL}",
    "a draft": "finish the draft and mark it ready",
    "a person's merge": "review it and merge it",
    "the claimed work": "open the pull request for the claimed issue",
    "completing it": "complete the issue: the G1 comment says what is missing",
    ANSWERS: "answer the G1 comment's questions in one comment: the bot writes them into the PRD, seals it again, and the autopilot starts",
    "the answer": "answer what the triage asked",
    DEPENDENCY: "the issue it depends on is done and closed: then it starts on its own",
    CLOSED_HOLD: "to start it again, add `accepted` again or answer on this issue (a person who may decide); the hourly sweep then starts it",
}


def action(what):
    if what.startswith(SCAN_SAME):
        return f"{what}: read the alerts that remain after the autopilot's round and decide (fix them, or take it over)"
    if what.startswith(SCAN_UNREAD.split("{")[0]) and what.endswith(SCAN_UNREAD.split("}")[-1]):
        return f"{what}: find why the check's alerts could not be read, then push to analyse it again"
    if what.startswith(OTHER_APP):
        return f"{what}: read it and decide (fix it, or take it over)"
    if what.endswith(THREADS_SETTLE):
        return "wait for the review at this head, which resolves what it no longer raises"
    if what.endswith(THREADS_RAISED):
        return f"decide on the review's findings still raised ({what}): fix them, or settle them in their conversations"
    if what.endswith("unresolved thread") or what.endswith("unresolved threads"):
        return f"resolve the review's open conversations ({what})"
    return ACTIONS.get(what, what)


def item_blocker(item, deciders=None):
    return blocker(item, deciders=deciders) if is_pr(item) else issue_blocker(item, deciders)


def people(item, who, maintainers):
    """The logins it waits on: org.yml's maintainers, its author, or its
    claimant (an assignee, else its author); none for a role or a bot."""
    author = (item.get("author") or {}).get("login") or ""
    if who == MAINTAINER:
        found = list(maintainers)
    elif who == AUTHOR:
        found = [author]
    elif who == CLAIMANT:
        found = [a.get("login") for a in ((item.get("assignees") or {}).get("nodes") or []) if a] or [author]
    else:
        found = []
    return [p for p in found if p and p not in BOT_LOGINS and not p.endswith("[bot]")
            and p.lower() not in DEPENDABOT_LOGINS and not p.startswith("app/")]


def step_of(item, what):
    """When the waiting step began: the last time the label behind it was
    added, or a pull request's head commit; a new one is a new step."""
    if is_pr(item):
        commits = (item.get("commits") or {}).get("nodes") or []
        # #2080: each round that ends in vain at a head is a new step.
        ran = f"@{board_of(item)[0].get('round_started') or ''}" if what in (REFUSED_STILL, REFUSED_SPENT) else ""
        return f"{what}@{((commits[-1] if commits else {}).get('commit') or {}).get('oid') or ''}{ran}"
    when = board_of(item)[0].get("asked") if what == "its question" else None
    if isinstance(when, str) and when:
        # #802: when the question was asked, on the board.
        return f"{what}@{when}"
    if what == CLOSED_HOLD:
        hold = closed_hold(board_of(item)[0]) or {}
        return f"{what}@{hold.get('at') or hold.get('pr') or ''}"
    label = {"needs-human": "needs-human", "its question": "autopilot:waiting", "the claimed work": "claimed", "completing it": "incomplete", ANSWERS: "incomplete",
             "the answer": "needs-info", "an acceptance": "awaiting-acceptance", "the autopilot's work": "accepted"}.get(what, "")
    times = [e.get("createdAt") for e in ((item.get("timelineItems") or {}).get("nodes") or []) if (e.get("label") or {}).get("name") == label]
    return f"{what}@{times[-1] if times else ''}"


def waits_of(item, maintainers):
    """What the item's board says it waits on (scripts/receipts.py waits),
    or None. Pure."""
    found = item_blocker(item, maintainers)
    if not found:
        return None
    what, who = found
    logins = people(item, who, maintainers)
    role = who if who != AUTHOR else "its author"
    url = item.get("url") or ""
    if what == QUEUE_BUG:
        url = str(board_of(item)[0].get("queue_bug") or url)
    red_checks = []
    if what == MAIN_RED:
        url = str(board_of(item)[0].get("main_red") or url)
        red_checks = main_red_checks(board_of(item)[0])
    wait = {}
    if what == ELSEWHERE and is_pr(item):
        # #1641: the first issue it waits on, and every one in what.
        commits = (item.get("commits") or {}).get("nodes") or []
        wait = elsewhere_wait(board_of(item)[0], ((commits[-1] if commits else {}).get("commit") or {}).get("oid") or "") or {}
        if wait:
            url = wait["urls"][0]
    if what == DEPENDENCY:
        # #1347: the issue it waits on, by its full URL (rule 7).
        # #1363: one of another repository by its own URL; a private one
        # (on a public issue) or unread ones by the issue's own, never named.
        repo = (item.get("repository") or {}).get("nameWithOwner") or ""
        dep = str(board_of(item)[0].get("dependency") or "")
        m = re.fullmatch(r"(?:([A-Za-z0-9-]+/[A-Za-z0-9._-]+))?#(\d+)", dep)
        if m and (m.group(1) or repo):
            url = f"https://github.com/{m.group(1) or repo}/issues/{m.group(2)}"
    out = {"role": role, "what": action(what), "url": url, "step": step_of(item, what)}
    if red_checks:
        # #1461 C2: the inherited checks by name, and the issue that fixes them.
        out["what"] = (f"waits for main: {', '.join(f'`{n}`' for n in red_checks)} {'fails' if len(red_checks) == 1 else 'fail'} "
                       f"there too; {url} fixes it, then {'the autopilot continues here' if board_of(item)[0].get('main_red_stop') is True else 'they run again here'} "
                       "with no person's step")
    if wait:
        out["what"] = f"{', '.join(wait['urls'])}: {out['what']}"
    if what == CLOSED_HOLD:
        # #1538: which one was closed, and what lifts the hold.
        shut, repo = (closed_hold(board_of(item)[0]) or {}).get("pr"), (item.get("repository") or {}).get("nameWithOwner")
        out["what"] = f"a person closed its autopilot pull request #{shut} unmerged: {out['what']}"
        out["url"] = f"https://github.com/{repo}/pull/{shut}" if repo else url
    if what == "needs-human" and is_pr(item):
        # #1196 C4: the agent's stop that could not be compared with main.
        board = board_of(item)[0]
        commits = (item.get("commits") or {}).get("nodes") or []
        head = ((commits[-1] if commits else {}).get("commit") or {}).get("oid") or ""
        unknown = str(board.get("main_red_unknown") or "")
        if unknown and head and board.get("main_red_unknown_head") == head:
            out["what"] += f"; it could not compare the failed `make pre-pr` with main ({unknown})"
    if is_pr(item):
        refused = ""
        if what in (REFUSED_STILL, REFUSED_SPENT):
            commits = (item.get("commits") or {}).get("nodes") or []
            refused = standing_refusal(item, board_of(item)[0], ((commits[-1] if commits else {}).get("commit") or {}).get("oid") or "")
            out["what"] += f": {refused}"
        verdict = verdict_refused_note(item)
        for note in (queue_rounds_note(item, what), "" if refused and verdict.endswith(f": {refused}") else verdict,
                     g7_refused_note(item) if what == "needs-human" and not verdict else "", passed_second_note(item), reran_runs_note(item), too_old_note(item),
                     optional_red_note(item)):
            if note:
                out["what"] += f"; {note}"
    if logins:
        out["who"] = logins
    return out


def queue_rounds_note(item, what):
    """#1736: on a pull request the rounds cap stopped (WHAT: its rounds are
    spent, or `needs-human` for a stop of that kind), that its rounds for the
    merge queue's drops (`queue_rounds` on its board, autopilot-queue-rounds)
    are spent as well; "" when they are not. Pure but for the policy."""
    board = board_of(item)[0]
    done = board.get("queue_rounds")
    if not isinstance(done, int) or done < 1 or not (what == ROUNDS_SPENT or (what == "needs-human" and board.get("stop_kind") == "rounds")):
        return ""
    return f"its {done} rounds for the merge queue's drops are spent as well" if done >= rounds_cap("autopilot-queue-rounds", 2) else ""


def verdict_refused_note(item):
    """#1738: what `Merge verdict` refused at the head, by main's rule
    (`verdict_refused_why` on the pull request's board, at
    `verdict_refused_head`, autopilot.py verdict-ask), as data on one line;
    "" when none, or at another head. Pure."""
    board = board_of(item)[0]
    commits = (item.get("commits") or {}).get("nodes") or []
    head = ((commits[-1] if commits else {}).get("commit") or {}).get("oid") or ""
    why = " ".join(str(board.get("verdict_refused_why") or "").replace("`", "'").split())[:300]
    if not head or board.get("verdict_refused_head") != head or not why:
        return ""
    return f"`Merge verdict` refused it at this head: {why}"


def g7_refused_note(item):
    """#2080: what the merge decision (G7) refused at the head its own stop
    is for (`stop_kind` g7 at `stop_head`), in the words kept when it asked
    that refusal's round there (`refusal_fix_why`, of the kind
    `stop_refusal` names), as data on one line; "" otherwise. Pure."""
    board = board_of(item)[0]
    commits = (item.get("commits") or {}).get("nodes") or []
    head = ((commits[-1] if commits else {}).get("commit") or {}).get("oid") or ""
    why = refusal_line(board.get("refusal_fix_why"))
    if (not head or not why or board.get("stop_kind") != "g7" or board.get("stop_head") != head
            or board.get("refusal_fix_head") != head or board.get("stop_refusal") != board.get("refusal_fix_kind")):
        return ""
    return f"the merge decision refused it at this head: {why}"


def optional_red_note(item):
    """#1461 C4: the red checks at its head that the base branch does not
    require (`optional_red` on the pull request's board, at
    `optional_red_head`, written by autopilot.py's finish ready): they hold
    nothing, and are named; "" when none, or at another head. Pure."""
    board = board_of(item)[0]
    commits = (item.get("commits") or {}).get("nodes") or []
    head = ((commits[-1] if commits else {}).get("commit") or {}).get("oid") or ""
    names = main_red_checks({"main_red_checks": board.get("optional_red")})
    if not head or board.get("optional_red_head") != head or not names:
        return ""
    return "not required, red: " + ", ".join(f"`{n}`" for n in names)


def passed_second_note(item):
    """#1392 C3: the checks that failed, then passed when the sweep ran
    them again at the same head (`passed_second` on the pull request's
    board, at `passed_second_head`), each with the links of both runs; ""
    when none, or at another head. Pure."""
    board = board_of(item)[0]
    commits = (item.get("commits") or {}).get("nodes") or []
    head = ((commits[-1] if commits else {}).get("commit") or {}).get("oid") or ""
    got = board.get("passed_second")
    if not head or board.get("passed_second_head") != head or not isinstance(got, list):
        return ""
    parts = [f"`{str(p.get('check') or '?').replace('`', '')}` passed only the second time at this head "
             f"(failed: {p.get('failed_url') or 'unread'}, passed: {p.get('url') or 'unread'})"
             for p in got if isinstance(p, dict) and str(p.get("failed_url") or "").startswith("https://github.com/")
             and str(p.get("url") or "").startswith("https://github.com/")]
    return "; ".join(parts)


# #1549: how the checks of a run too old to re-run start in a new run
# (`rerun_too_old.how` on the pull request's board), in the words the board
# says; autopilot.py's too_old_start reads them from here.
TOO_OLD_HOW = {"update-branch": "the default branch merged in", "empty-commit": "one empty commit"}


def too_old_note(item):
    """#1549: the run GitHub refused to re-run for its age (`rerun_too_old`
    on the pull request's board) and how its checks run again: in a new run
    (the default branch merged in, or one empty commit), or, at the same
    head, nothing could start one and a push starts it; "" when none, or
    its link is not GitHub's. Pure."""
    board = board_of(item)[0]
    got = board.get("rerun_too_old")
    if not isinstance(got, dict) or not str(got.get("url") or "").startswith("https://github.com/"):
        return ""
    commits = (item.get("commits") or {}).get("nodes") or []
    head = ((commits[-1] if commits else {}).get("commit") or {}).get("oid") or ""
    url = str(got["url"]).split()[0]
    checks = ", ".join(f"`{' '.join(str(c).replace('`', '').split())[:120]}`" for c in got.get("checks") or [] if str(c).strip())
    said = TOO_OLD_HOW.get(got.get("how"))
    if said:
        return f"{checks or 'a check'}'s run {url} was too old for GitHub to run again: its checks run in a new run ({said})"
    if not head or got.get("head") != head:
        return ""
    return f"{checks or 'a check'}'s run {url} was too old for GitHub to run again: nothing could start a new run, a push starts it"


def reran_runs_note(item):
    """#1448 C4: the runs whose failed jobs the sweep re-ran whole, as a job
    their red jobs need did not succeed (`reran_runs` on the pull request's
    board, at `reran_runs_head`), each with its link and its red jobs; ""
    when none, or at another head. Pure."""
    board = board_of(item)[0]
    commits = (item.get("commits") or {}).get("nodes") or []
    head = ((commits[-1] if commits else {}).get("commit") or {}).get("oid") or ""
    got = board.get("reran_runs")
    if not head or board.get("reran_runs_head") != head or not isinstance(got, list):
        return ""
    parts = []
    for r in got:
        if not isinstance(r, dict) or not str(r.get("url") or "").startswith("https://github.com/"):
            continue
        url = str(r["url"]).split()[0]
        jobs = ", ".join(f"`{' '.join(str(j).replace('`', '').split())[:120]}`" for j in r.get("jobs") or [] if str(j).strip())
        parts.append(f"the sweep re-ran the failed jobs of the whole run {url} (red: {jobs or 'unread'}), as a job they need did not succeed")
    return "; ".join(parts)


def heading(who, item, maintainers):
    """The group an item is listed under: the person by name, or the role."""
    logins = people(item, who, maintainers)
    if logins:
        return ", ".join(f"`{l}`" for l in logins)
    return who


def safe_title(text):
    """A title anyone may have written, inert in the view: one line, no
    mention (a full-width at-sign), no HTML, code, table or link syntax,
    no autolink, at most 120 characters."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()[:120]
    t = t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    t = t.replace("@", "\uff20").replace("[", "(").replace("]", ")")
    t = re.sub(r"([\\`*_|!#~])", r"\\\1", t)
    return re.sub(r"(?i)\b(https?|www)\b", lambda m: m.group(1)[0] + "\u200b" + m.group(1)[1:], t)


def render(items, now, maintainers=()):
    """The view's body: every item that waits on someone, by whom, one line
    per action with its full URL, oldest first; private ones counted. Pure."""
    groups, hidden = {}, {}
    order = []
    for it in sorted(items, key=lambda i: i.get("createdAt") or ""):
        found = item_blocker(it)
        if not found:
            continue
        what, who = found
        group = heading(who, it, maintainers)
        if group not in groups:
            groups[group] = []
            order.append(group)
        if (it.get("repository") or {}).get("isPrivate"):
            hidden[(group, what)] = hidden.get((group, what), 0) + 1
            continue
        title = safe_title(it.get("title"))
        kind = "pull request" if is_pr(it) else "issue"
        groups[group].append(f"- **{action(what)}**: {it['url']} ({kind} {it['repository']['name']}#{it['number']}, {title})")
    # The maintainer first, then the people, then the autopilot and the checks.
    rank = lambda g: (0 if g == heading(MAINTAINER, {}, maintainers) else 2 if g in (AUTOPILOT, CHECKS) else 1, g)
    lines = [MARKER, f"# What waits ({now.strftime('%Y-%m-%d %H:%M')} UTC)", "",
             "Every open issue and pull request of the organisation that waits on someone, what to do and its link, by whom it waits on "
             "(#479, #564, `scripts/waiting.py`). This body is rewritten on every event of an issue or a pull request, and once a day.", ""]
    if not order:
        lines += ["Nothing waits on anyone."]
    for g in sorted(order, key=rank):
        lines += [f"## Waits on {g}", ""] + groups[g]
        lines += [f"- {n} in private repositories: **{action(what)}**" for (w, what), n in sorted(hidden.items()) if w == g]
        lines += [""]
    return "\n".join(lines).rstrip() + "\n"


def gh(*args):
    res = subprocess.run(["gh"] + list(args), capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip()[:300])
    return res.stdout


# #1440: the next pages of one pull request's head checks, after FIELDS'
# first; at most CHECKS_CAP of them.
CHECKS_REST = """query($o: String!, $n: String!, $pr: Int!, $after: String) {
  repository(owner: $o, name: $n) { pullRequest(number: $pr) { commits(last: 1) { nodes { commit { oid statusCheckRollup { contexts(first: 100, after: $after) {
    pageInfo { hasNextPage endCursor }
    nodes { __typename ... on CheckRun { name conclusion status databaseId } ... on CheckRun { checkSuite { app { slug } } } ... on StatusContext { context state } } } } } } } } }
}"""
CHECKS_CAP = 1000


def follow_contexts(item, read=None):
    """Every page of a pull request's head checks (#1440): while ITEM's
    `contexts` has a next page, CHECKS_REST reads it through READ (gh's
    stand-in) and its nodes are added, up to CHECKS_CAP. One that cannot be
    read, or a head that moved, leaves `hasNextPage` true, so the view
    keeps GitHub's state and says more checks exist than were read instead
    of judging on the first page; that is said on stderr. Returns ITEM."""
    if not isinstance(item, dict) or not is_pr(item):
        return item
    commits = (item.get("commits") or {}).get("nodes") or []
    commit = ((commits[-1] if commits else {}) or {}).get("commit") or {}
    contexts = (commit.get("statusCheckRollup") or {}).get("contexts")
    if not isinstance(contexts, dict) or not (contexts.get("pageInfo") or {}).get("hasNextPage"):
        return item
    read = read or gh
    owner, _, name = str((item.get("repository") or {}).get("nameWithOwner") or "").partition("/")
    got, page, why = list(contexts.get("nodes") or []), contexts.get("pageInfo") or {}, ""
    while page.get("hasNextPage"):
        if not page.get("endCursor") or len(got) >= CHECKS_CAP:
            why = f"read {len(got)}, the cap" if page.get("endCursor") else "its next page has no cursor"
            break
        try:
            data = json.loads(read("api", "graphql", "-f", f"query={CHECKS_REST}", "-f", f"o={owner}", "-f", f"n={name}",
                                   "-F", f"pr={int(item.get('number'))}", "-f", f"after={page['endCursor']}") or "{}")
            at = data["data"]["repository"]["pullRequest"]["commits"]["nodes"][-1]["commit"]
            more = at["statusCheckRollup"]["contexts"]
        except (RuntimeError, ValueError, TypeError, KeyError, IndexError) as err:
            why = f"its next page could not be read ({str(err)[:200]})"
            break
        if commit.get("oid") and at.get("oid") and at["oid"] != commit["oid"]:
            why = "its head moved while its checks were read"
            break
        if not more.get("nodes") and (more.get("pageInfo") or {}).get("hasNextPage"):
            why = "a page of it was empty and said more follow"
            break
        got += list(more.get("nodes") or [])
        page = more.get("pageInfo") or {}
    contexts["nodes"] = got
    contexts["pageInfo"] = dict(page, hasNextPage=bool(why) or bool(page.get("hasNextPage")))
    if why:
        print(f"{owner}/{name}#{item.get('number')}: more checks than were read: {why}.", file=sys.stderr)
    return item


# #966: the search's page sizes. 50 per page took more than GitHub's 10 s
# and answered 504; 25 answered in 4.9 s. A page that fails with a 502,
# 503 or 504 is asked again from the same cursor with the next, smaller
# size, and later pages keep it.
PAGE_SIZES = (20, 10, 5)
RETRY_STATUS = {502, 503, 504}


class HTTPError(RuntimeError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def split_include(text):
    """(status, body) of gh's `--include` output: the status of its last
    status line (a redirect or a 100 Continue comes first) and the body
    after its headers; (None, text) without one. Pure."""
    status, rest = None, text or ""
    while True:
        m = re.match(r"HTTP/[\d.]+ (\d{3})\b", rest)
        if not m:
            return status, rest
        status = int(m.group(1))
        end = re.search(r"\r?\n\r?\n", rest)
        rest = rest[end.end():] if end else ""


def gh_graphql(*args):
    """gh api graphql --include: the body; an HTTPError with the status
    when gh fails (its stdout keeps the status line even when its stderr
    says only `unexpected end of JSON input`, run 45086743475)."""
    res = subprocess.run(["gh", "api", "graphql", "--include"] + list(args), capture_output=True, text=True)
    status, body = split_include(res.stdout)
    if res.returncode != 0:
        err = res.stderr.strip()[:300]
        if status is None or status < 400:
            m = re.search(r"HTTP (50[234])\b", err)
            status = int(m.group(1)) if m else status
        raise HTTPError(status, err or f"HTTP {status}")
    return body


def fetch(owner):
    """The organisation's open issues and pull requests, in pages of
    PAGE_SIZES[0]; a page GitHub answers 502, 503 or 504 is asked again
    smaller (#966)."""
    q, after, out, size = f"org:{owner} is:open", None, [], 0
    while True:
        tried = []
        while True:
            args = ["-f", f"query={QUERY}", "-f", f"q={q}", "-F", f"first={PAGE_SIZES[size]}"] + (["-f", f"after={after}"] if after else [])
            tried.append(PAGE_SIZES[size])
            try:
                text = gh_graphql(*args)
                break
            except HTTPError as err:
                if err.status not in RETRY_STATUS:
                    raise
                if size + 1 >= len(PAGE_SIZES):
                    raise RuntimeError(f"GitHub answered HTTP {err.status} to the search {len(tried)} times "
                                       f"({', '.join(map(str, tried))} per page): {err}") from None
                size += 1
        page = json.loads(text)["data"]["search"]
        out += [follow_contexts(n) for n in page["nodes"] if n]
        if not page["pageInfo"]["hasNextPage"]:
            return out
        after = page["pageInfo"]["endCursor"]


_AUTOPILOT = []


def transient(log):
    """Whether a failed job's log shows a transient GitHub error (#928 C3:
    an HTTP 5xx, a time-out, a connection reset), which is run again once:
    autopilot.py's TRANSIENT, the one definition, which own-fix reads too
    (#1318). Pure."""
    if not _AUTOPILOT:
        _AUTOPILOT.append(_module("autopilot", "autopilot.py"))
    return _AUTOPILOT[0].transient(log)


def rerunnable(log):
    """Whether a failed check's log shows the runner's failure and not the
    change's (#1345 C6: a transient error, the runner's network, a
    registry): autopilot.py's rerunnable, the one definition. Pure."""
    if not _AUTOPILOT:
        _AUTOPILOT.append(_module("autopilot", "autopilot.py"))
    return _AUTOPILOT[0].rerunnable(log)


# #1345 C6: the attempts on which a failed check runs again, so at most two
# times (#928 C3 allowed one).
RERUN_ATTEMPTS = (1, 2)


def rerun_plan(failed, attempts):
    """The jobs to run again (#928 C3): `failed`, (job id, its log) for each
    failed check of the repository's own; `attempts`, each job's run
    attempt. All of them, when every one failed on an error of the runner
    (rerunnable: transient, its network or a registry, #1345 C6) on its
    run's first or second attempt (so at most two times, with nothing
    stored); else none, and the maintainer decides as before. Pure."""
    if not failed or any(not rerunnable(log) or attempts.get(job) not in RERUN_ATTEMPTS for job, log in failed):
        return []
    return [job for job, _ in failed]


def main_red_own(repo, number, run=None):
    """#1068 C5: an autopilot pull request whose failed check no fix round
    runs (the repository's own, Plugin Check) asks autopilot.py main-red,
    with every failed job at its head, whether the default branch fails it
    too; there it waits on that failure's issue, not on a person. True when
    it does. run is for the self-test."""
    env = dict(os.environ, GITHUB_REPOSITORY=repo, PR=str(number), MAIN_RED_HEAD="true")
    res = (run or subprocess.run)([sys.executable, os.path.join(HERE, "autopilot.py"), "main-red"], env=env, capture_output=True, text=True)
    print((res.stdout or "").strip() or (res.stderr or "").strip())
    return res.returncode == 0


def own_fix_own(repo, number, run=None):
    """#1318: an autopilot pull request whose failed check no gate covers,
    run again on no transient error and failing on the default branch
    neither, asks autopilot.py own-fix whether it is the change's to fix;
    there own-fix writes `own_fix_head` on its board and asks for the
    continue (or `own_fix_same` after a round that did not fix it), and the
    board waits on the round. True when it wrote one. run is for the
    self-test."""
    env = dict(os.environ, GITHUB_REPOSITORY=repo, PR=str(number), OWN_FIX_APPLY="true")
    res = (run or subprocess.run)([sys.executable, os.path.join(HERE, "autopilot.py"), "own-fix"], env=env, capture_output=True, text=True)
    out = (res.stdout or "").strip()
    print(out or (res.stderr or "").strip())
    try:
        got = json.loads(out.splitlines()[-1]) if out else {}
    except ValueError:
        got = {}
    return res.returncode in (0, 1) and isinstance(got, dict) and bool(got.get("fix") or got.get("same"))


def describe_fix_own(repo, number, run=None):
    """#1318 C5: an autopilot pull request whose board waits on the round
    that corrects its description asks autopilot.py describe-fix, which
    asks for the continue once per head and description. True when it did.
    run is for the self-test."""
    env = dict(os.environ, GITHUB_REPOSITORY=repo, PR=str(number))
    res = (run or subprocess.run)([sys.executable, os.path.join(HERE, "autopilot.py"), "describe-fix"], env=env, capture_output=True, text=True)
    print((res.stdout or "").strip() or (res.stderr or "").strip())
    return res.returncode == 0


def issue_busy(repo, item):
    """#1392 C9: whether an autopilot run of an issue the pull request
    closes is queued or in progress (autopilot.py runs_busy); a read that
    fails counts as busy, as the sweep counts it."""
    if not _AUTOPILOT:
        _AUTOPILOT.append(_module("autopilot", "autopilot.py"))
    for node in ((item.get("closingIssuesReferences") or {}).get("nodes") or []):
        if not node or not node.get("number"):
            continue
        try:
            if _AUTOPILOT[0].runs_busy(repo, node["number"]):
                return True
        except (RuntimeError, OSError, ValueError):
            return True
    return False


def update(repo, number, maintainers, read=None, put=None, red=None, own=None, desc=None, busy=None):
    """One item: whom it waits on now, handed to receipts.py waits (its
    board and one mention). A closed one waits on nobody. read and put are
    for the self-test, red, own and desc its stand-ins for main_red_own,
    own_fix_own and describe_fix_own. Returns the waits."""
    if read is None:
        owner, name = repo.split("/", 1)
        read = lambda: follow_contexts(json.loads(gh("api", "graphql", "-f", f"query={ONE}", "-F", f"o={owner}", "-F", f"n={name}", "-F", f"i={number}"))["data"]["repository"]["issueOrPullRequest"])
    item = read()
    if item and item.get("state") == "OPEN":
        lane_accepted(item)
    if item and item.get("state") == "OPEN" and is_pr(item) and blocker(item) == (NOT_RERUN, AUTOPILOT):
        # red: the self-test's stand-in for main_red_own.
        # The order (#1318): a failure main has too waits on its issue,
        # then own-fix. An error of the runner is the sweep's to run again
        # (#1392: autopilot.py head-checks, its attempts at the head).
        if (red or main_red_own)(repo, number) or (own or own_fix_own)(repo, number):
            item = read()
    if item and item.get("state") == "OPEN" and is_pr(item) and blocker_of(item) == (FIX_ROUND, AUTOPILOT):
        commits = (item.get("commits") or {}).get("nodes") or []
        head = ((commits[-1] if commits else {}).get("commit") or {}).get("oid") or ""
        if description_waits(item, board_of(item)[0], head):
            (desc or describe_fix_own)(repo, number)
    if item and item.get("state") == "OPEN" and is_pr(item) and blocker_of(item) == (FIX_ROUND, AUTOPILOT) and round_due(item) is None:
        # #1392 C9: whether a run of its issue is queued or in progress, so
        # the board says a fix round only while one is.
        item["busy"] = (busy or issue_busy)(repo, item)
    waits = waits_of(item, maintainers) if item and item.get("state") == "OPEN" else None
    (put or receipts_waits)(repo, number, item or {}, waits)
    return waits


def receipts_waits(repo, number, item, waits):
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as fh:
        fh.write(item.get("body") or "")
    env = dict(os.environ, GITHUB_REPOSITORY=repo, NUMBER=str(number), BODY=fh.name, WAITS_JSON=json.dumps(waits),
               ITEM="pr" if is_pr(item) else "issue")
    res = subprocess.run([sys.executable, os.path.join(HERE, "receipts.py"), "waits"], env=env, capture_output=True, text=True)
    os.unlink(fh.name)
    print(res.stdout.strip() or res.stderr.strip())
    if res.returncode not in (0, 3):
        raise RuntimeError(f"the board could not be written: {res.stderr.strip()[:300]}")


def publish(text, view_repo):
    """The view, in the open `run:waiting` issue of VIEW_REPO: its body
    rewritten, or the issue created and pinned. #1630 C4: a body equal to
    TEXT (line endings as `\\n`, trailing newlines aside) is not written
    again, nor its label."""
    found = gh("issue", "list", "--repo", view_repo, "--state", "open", "--label", LABEL, "--limit", "1", "--json", "number,body", "--jq", ".[0] // empty").strip()
    view = json.loads(found) if found else {}
    number = str(view.get("number") or "")
    if number and _same_text(view.get("body"), text):
        print(f"What waits: https://github.com/{view_repo}/issues/{number} (unchanged)")
        _step_summary(text)
        return
    gh("label", "create", LABEL, "--repo", view_repo, "--color", "C5DEF5", "--force",
       "--description", "What waits on whom (waiting.py): one pinned issue, its body rewritten on every event")
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as fh:
        fh.write(text)
    try:
        if number:
            gh("issue", "edit", number, "--repo", view_repo, "--body-file", fh.name)
        else:
            number = gh("issue", "create", "--repo", view_repo, "--title", "What waits", "--label", LABEL, "--body-file", fh.name).strip().rsplit("/", 1)[-1]
            try:
                gh("issue", "pin", number, "--repo", view_repo)
            except RuntimeError:
                print(f"::warning::#{number} could not be pinned; pin it by hand.")
    finally:
        os.unlink(fh.name)
    print(f"What waits: https://github.com/{view_repo}/issues/{number}")
    _step_summary(text)


def _same_text(published, text):
    """#1630 C4: whether the published body is TEXT, line endings as `\\n`
    and trailing newlines aside. Pure."""
    def norm(s):
        return str(s or "").replace("\r\n", "\n").rstrip("\n")
    return published is not None and norm(published) == norm(text)


def _step_summary(text):
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write(text)


def parse(ts):
    return datetime.datetime.fromisoformat(str(ts).replace("Z", "+00:00"))


def now_():
    return parse(os.environ["NOW"]) if os.environ.get("NOW") else datetime.datetime.now(datetime.timezone.utc)


def self_test():
    fails = []

    def check(name, got, want):
        print(("ok   " if got == want else "FAIL ") + name + ("" if got == want else f": got {got!r}, want {want!r}"))
        if got != want:
            fails.append(name)

    with open(os.path.join(HERE, "fixtures", "waiting.json"), encoding="utf-8") as fh:
        fx = json.load(fh)
    now = parse(fx["now"])
    boss = ["boss"]
    items = fx["prs"] + fx["issues"]
    for p in fx["prs"]:
        check(f"C7 {p['title']}: {p['want'][0]}, waits on {p['want'][1]}", blocker(p), tuple(p["want"]))
    # #713 C1: the view's own run, cancelled by its concurrency group, is no failed check.
    lone = next(p for p in fx["prs"] if p["title"] == "the autopilot's, only the view cancelled")
    roll = lone["commits"]["nodes"][0]["commit"]["statusCheckRollup"]
    check("C1 (#713) a cancelled check run is not a failed one", (failed_checks(roll), checks_state(roll)), ([], "SUCCESS"))
    rc = _merge_method()
    t0 = datetime.datetime(2026, 12, 19, 8, 0, tzinfo=datetime.timezone.utc)
    check("#1377 a round under way holds the merge; a round older than a round runs does not; a lost one does",
          (bool(rc.merge_hold({"round_running": {"at": "2026-12-19T07:30:00Z"}}, t0)), rc.merge_hold({"round_running": {"at": "2026-12-18T07:30:00Z"}}, t0),
           bool(rc.merge_hold({"lost_round": {"count": 1}}, t0))), (True, "", True))
    check("C1 (#713) its board does not say fix the failed check", waits_of(lone, boss)["what"], "review it and merge it")
    check("C1 (#713) a failed run, a timed-out one and an erroring status still fail",
          failed_checks({"contexts": {"nodes": [{"__typename": "CheckRun", "name": "a", "conclusion": "FAILURE"}, {"__typename": "CheckRun", "name": "b", "conclusion": "TIMED_OUT"},
                                                 {"__typename": "StatusContext", "context": "c", "state": "ERROR"}, {"__typename": "CheckRun", "name": "d", "conclusion": "CANCELLED"}]}}),
          ["a", "b", "c"])
    check("C1 (#713) a rollup without its contexts, or with more than were read, keeps GitHub's state",
          (checks_state({"state": "FAILURE"}), checks_state({"state": "FAILURE", "contexts": {"pageInfo": {"hasNextPage": True}, "nodes": [roll["contexts"]["nodes"][2]]}})),
          ("FAILURE", "FAILURE"))
    check("C1 (#713) the query reads the head's check runs and statuses", ("... on CheckRun { name conclusion status databaseId } ... on CheckRun { checkSuite { app { slug } } }" in FIELDS, "... on StatusContext { context state }" in FIELDS, FIELDS in ONE), (True, True, True))
    # #741 C4: the autopilot's own failed check waits on its fix round only
    # when one starts; else on the maintainer. Never "fix the failed check".
    mine = [p for p in fx["prs"] if "autopilot" in names(p.get("labels")) and checks_state(p["commits"]["nodes"][-1]["commit"].get("statusCheckRollup")) == "FAILURE"]
    check("C4 (#741) the autopilot's failed checks in the fixtures: its fix round, its rounds spent, a check no round runs",
          sorted({blocker(p)[0] for p in mine}), sorted({FIX_ROUND, ROUNDS_SPENT, NOT_RERUN}))
    check("C4 (#741) no board tells the autopilot to fix the failed check",
          [p["title"] for p in mine if waits_of(p, boss)["what"] == "fix the failed check" or blocker(p) == ("a failed check", AUTOPILOT)], [])
    scripts5 = next(p for p in fx["prs"] if p["title"] == "the autopilot's check failed")
    ws = waits_of(scripts5, boss)
    check("C4 (#741) with rounds left, the board names the fix round, and mentions nobody", (ws["what"], ws["role"], "who" in ws), (FIX_ROUND, AUTOPILOT, False))
    at_cap = next(p for p in fx["prs"] if p["title"] == "the autopilot's scripts failed at the rounds cap")
    wc = waits_of(at_cap, boss)
    check("C4 (#741) at the cap, the maintainer, named, with the action to take it over", (wc["who"], wc["role"], "take it over" in wc["what"]), (["boss"], MAINTAINER, True))
    check("C4 (#741) the cap is autopilot-rounds: the same labels, a lower cap, the maintainer",
          (blocker(scripts5, rounds=1), blocker(scripts5, rounds=2), rounds_spent(["autopilot:round-2", "autopilot:round-10", "autopilot:round-x", "autopilot:run-12"])),
          ((ROUNDS_SPENT, MAINTAINER), (FIX_ROUND, AUTOPILOT), 10))
    own = next(p for p in fx["prs"] if p["title"] == "the autopilot's, only the repository's own check failed")
    check("C4 (#741, #1392 C9) only a repository's own check failed: the autopilot's next sweep, no one mentioned, never asked to run it again",
          ("who" in waits_of(own, boss), waits_of(own, boss)["role"], "run it again" in waits_of(own, boss)["what"]), (False, AUTOPILOT, False))
    check("C4 (#741) someone else's failed check still waits on its author, to fix", waits_of(next(p for p in fx["prs"] if p["title"] == "a check failed"), boss)["what"], "fix the failed check")
    check("C4 (#741) an autopilot draft whose check failed waits on its own work, never on a fix round that a draft does not get",
          blocker(dict(scripts5, isDraft=True)), ("the autopilot's work", AUTOPILOT))
    check("C4 (#741) actionlint and the scripts start a round only in the central repository, whose pipeline runs them",
          ([fix_check("actionlint", r) for r in (org.CENTRAL, "DiluxOne/other", None)], fix_check("review / Claude review", "DiluxOne/other"), fix_check("security-gate / Security gate", "DiluxOne/other"),
           blocker(dict(scripts5, repository=dict(scripts5["repository"], nameWithOwner="DiluxOne/other")))[0],
           blocker(dict(scripts5, repository=dict(scripts5["repository"], nameWithOwner=org.CENTRAL)))[0]),
          ([True, False, True], True, True, NOT_RERUN, FIX_ROUND))
    ap = _module("autopilot", "autopilot.py")
    check("C4 (#741) the checks the board waits on a round for are the ones a round starts on (autopilot.py FIX_JOBS)",
          (FIX_CHECKS == ap.FIX_JOBS, [fix_check(n) for n in ("review / Claude review", "Scripts (self-tests)", "Scripts on macOS (the contributor's tools)", "gates / G2")]),
          (True, [True, True, False, False]))
    check("C4 (#741) the cap is policy/autonomy.yml's", rounds_cap(), int(_module("autonomy", "autonomy.py").load(os.path.join(HERE, "..", "policy", "autonomy.yml"))["autopilot-rounds"]))
    for i in fx["issues"]:
        check(f"C3 issue {i['title']}: {i['want']}", list(issue_blocker(i) or []) or None, i["want"])
    body = render(items, now, boss)
    check("C3 the body starts with its marker", body.startswith(MARKER), True)
    public = [i for i in items if not i["repository"]["isPrivate"] and item_blocker(i)]
    check("C3 issues and pull requests alike: each that waits is listed, its action with its full URL",
          [i["url"] for i in public if f"**{action(item_blocker(i)[0])}**: {i['url']} (" not in body], [])
    check("C3 issues are listed", "(issue diluxone-users-wordpress#" in body, True)
    check("C3 one line per action", len([l for l in body.splitlines() if l.startswith("- **")]), len(public))
    check("C3 grouped by person: the maintainer by name first, then the author by name, then the autopilot",
          body.index("## Waits on `boss`") < body.index("## Waits on `someone`") < body.index("## Waits on the autopilot"), True)
    check("C3 a private one is counted, never named", ("secret-repo" in body, "- 1 in private repositories: **fix the failed check**" in body), (False, True))
    check("C3 a pull request of today is listed too", "opened today" in body, True)
    check("C3 a title cannot break the link", "[x] link" in body, False)
    hostile = dict(next(i for i in public if not is_pr(i)), title="@someone @DiluxOne/team <img src=x onerror=alert(1)> `x` | https://evil.example\nnext")
    hb = render([hostile], now, boss)
    check("C3 a hostile title mentions nobody and carries no HTML, code, pipe, link or newline",
          (re.search(r"@\w", hb.split("\n", 3)[3]), "<img" in hb, "`x`" in hb, " | " in hb, "https://evil" in hb, "\nnext" in hb),
          (None, False, False, False, False, False))
    check("C3 a long title is cut", len(safe_title("a" * 500)), 120)
    check("C3 nothing waiting says so", "Nothing waits on anyone." in render([], now, boss), True)
    check("C3 the bot's own run: issues wait on nobody", issue_blocker({"labels": {"nodes": [{"name": "run:waiting"}, {"name": "needs-human"}]}}), None)
    # The board and the one mention (rule 7: each waits on its own people).
    acc = next(i for i in fx["issues"] if i["title"] == "complete, not accepted")
    w = waits_of(acc, boss)
    check("C3 an acceptance waits on the maintainer, named, with the action and its URL",
          (w["who"], w["what"], w["url"]), (["boss"], "accept it (the `accepted` label) or say why not", acc["url"]))
    inc = next(i for i in fx["issues"] if i["title"] == "incomplete, an outside contributor's")
    wi = waits_of(inc, boss)
    check("C3 an outside contributor's incomplete issue waits on them, never on the maintainer", wi["who"], ["outsider"])
    check("C3 the step is when it began: the label's last time", wi["step"], "completing it@2026-10-29T10:00:00Z")
    ans = next(i for i in fx["issues"] if i["title"] == "accepted, then found incomplete")
    wa = waits_of(ans, boss)
    check("#1459 an accepted issue found incomplete waits on whoever decides for its answers, in one comment, never on its author",
          (wa["who"], wa["what"].startswith("answer the G1 comment's questions in one comment"), wa["step"]),
          (["boss"], True, "its answers@2026-10-29T12:00:00Z"))
    pr_ready = next(p for p in fx["prs"] if p["want"] == ["a person's merge", "the maintainer"])
    check("C3 a pull request's step is its head commit", waits_of(pr_ready, boss)["step"].startswith("a person's merge@"), True)
    dep = next(i for i in fx["issues"] if i["title"] == "accepted, its dependency open")
    check("#1347 C3: an accepted issue waiting on its dependency names that issue's URL, and nobody to mention",
          (waits_of(dep, boss)["url"], "who" in waits_of(dep, boss)), ("https://github.com/DiluxOne/diluxone-users-wordpress/issues/7", False))
    started_dep = {**dep, "closedByPullRequestsReferences": {"totalCount": 1}}
    check("#1347 C3: a dependency key left on the board of an issue an open pull request already closes is no wait: the autopilot's work",
          (issue_blocker(started_dep), issue_blocker({**dep, "closedByPullRequestsReferences": {"totalCount": 0}})[0]), (("the autopilot's work", AUTOPILOT), DEPENDENCY))
    check("C3 the autopilot's work names nobody", "who" in waits_of(next(i for i in fx["issues"] if i["title"] == "accepted"), boss), False)
    rc = _receipts()
    st, said = {}, []
    for _ in range(3):
        text, st = rc.mention(st, w)
        said += [text] if text else []
    check("C3 the person is mentioned once per waiting step, never again", (len(said), said[0].startswith("@boss: accept it")), (1, True))
    later = dict(w, step="an acceptance@2026-11-01T00:00:00Z")
    check("C3 a new waiting step mentions them again, once", [bool(rc.mention(st, later)[0]), bool(rc.mention(rc.mention(st, later)[1], later)[0])], [True, False])
    # #1110 C2: a closing sub-issue the delegated lane accepts is accepted.
    sub = lambda: {"__typename": "PullRequest", "isDraft": False, "labels": {"nodes": []}, "author": {"login": "someone"},
                   "repository": {"nameWithOwner": "o/r"}, "commits": {"nodes": []},
                   "closingIssuesReferences": {"nodes": [{"number": 7, "repository": {"nameWithOwner": "o/r"}, "labels": {"nodes": []}, "parent": {"number": 1}}]}}
    reads = []
    _LANE_ACCEPTED.clear()
    yes = lane_accepted(sub(), read=lambda r, n: reads.append((r, n)) or {"number": n}, judge=lambda i, r: (True, "delegated"))
    check("#1110 C2 a sub-issue the lane accepts: accepted on the board", (yes["closingIssuesReferences"]["nodes"][0]["laneAccepted"], blocker(yes)[0] != "an acceptance"), (True, True))
    lane_accepted(sub(), read=lambda r, n: reads.append((r, n)) or {"number": n}, judge=lambda i, r: (True, "delegated"))
    check("#1110 C2 each issue is read once per run", reads, [("o/r", 7)])
    _LANE_ACCEPTED.clear()
    no = lane_accepted(sub(), read=lambda r, n: {"number": n}, judge=lambda i, r: (False, "not a person"))
    check("#1110 C2 one the lane refuses still waits on the acceptance", blocker(no)[0], "an acceptance")
    _LANE_ACCEPTED.clear()

    def broken(r, n):
        raise RuntimeError("HTTP 502")
    check("#1110 C2 a read that fails waits on the acceptance (fails closed)", blocker(lane_accepted(sub(), read=broken))[0], "an acceptance")
    _LANE_ACCEPTED.clear()
    orphan = sub()
    orphan["closingIssuesReferences"]["nodes"][0].pop("parent")
    check("#1110 C2 an issue with no parent is never read", blocker(lane_accepted(orphan, read=broken))[0], "an acceptance")
    check("#1110 C2 the query asks each closing issue for its parent", "labels(first: 30) { nodes { name } } parent { number }" in FIELDS, True)
    _LANE_ACCEPTED.clear()
    # #1487: a `lane:` issue (dependabot-red's) the lane accepts is accepted,
    # on its pull request and on its own board; one with no lane is not read.
    laned = orphan
    laned["closingIssuesReferences"]["nodes"][0]["labels"] = {"nodes": [{"name": "lane:dependabot-red"}]}
    check("#1487 C1 a closing `lane:` issue the lane accepts: accepted on the board",
          blocker(lane_accepted(laned, read=lambda r, n: {"number": n}, judge=lambda i, r: (True, "dependabot-red")))[0] != "an acceptance", True)
    _LANE_ACCEPTED.clear()
    own = {"__typename": "Issue", "number": 8, "repository": {"nameWithOwner": "o/r"}, "comments": {"nodes": []},
           "labels": {"nodes": [{"name": "lane:dependabot-red"}, {"name": "awaiting-acceptance"}]}}
    check("#1487 C1 a `lane:` issue the lane accepts waits on the autopilot, never an acceptance",
          issue_blocker(lane_accepted(dict(own), read=lambda r, n: {"number": n}, judge=lambda i, r: (True, "dependabot-red"))), ("the autopilot's work", AUTOPILOT))
    _LANE_ACCEPTED.clear()
    check("#1487 a `lane:` issue the lane refuses still waits on the acceptance",
          issue_blocker(lane_accepted(dict(own), read=lambda r, n: {"number": n}, judge=lambda i, r: (False, "a person's label")))[0], "an acceptance")
    _LANE_ACCEPTED.clear()
    plain = dict(own, labels={"nodes": [{"name": "awaiting-acceptance"}]})
    check("#1487 C2 an issue with no lane nor parent is never read, and waits on the acceptance",
          issue_blocker(lane_accepted(plain, read=broken)), ("an acceptance", MAINTAINER))
    check("#1487 the query asks an issue for its parent", "assignees(first: 5) { nodes { login } }\n        parent { number }" in FIELDS, True)
    _LANE_ACCEPTED.clear()
    puts = []
    got = update("o/r", 5, boss, read=lambda: dict(acc, state="OPEN"), put=lambda *a: puts.append(a))
    check("C3 update hands the item's waits to its board", (got, puts[0][3]), (w, w))
    puts.clear()
    update("o/r", 5, boss, read=lambda: dict(acc, state="CLOSED"), put=lambda *a: puts.append(a))
    check("C3 a closed item waits on nobody", puts[0][3], None)
    # #802 C3: the same items, their old labels migrated onto the bot's
    # board (receipts.py migrate), wait the same way.
    def migrated(node):
        node = json.loads(json.dumps(node))
        for it in [node] + list(((node.get("closingIssuesReferences") or {}).get("nodes") or [])):
            old = rc.old_labels(names(it.get("labels")))
            it["labels"] = {"nodes": [{"name": n} for n in names(it.get("labels")) if n not in old]}
            if old:
                it["comments"] = {"nodes": [{"author": {"login": org.APP}, "body": f"{rc.BOARD}\nrows\n" + rc.state_block(rc.state_from_labels(old, {}))}]}
        return node
    moved = [migrated(i) for i in items]
    check("C3 (#802) the fixtures carry the old labels the migration moves", sum(1 for i, m in zip(items, moved) if i != m) >= 4, True)
    check("C3 (#802) from the board, the same waits as from the labels",
          [(item_blocker(m), waits_of(m, boss)) for m in moved], [(item_blocker(i), waits_of(i, boss)) for i in items])
    question = next(m for m in moved if not is_pr(m) and board_of(m)[0].get("asked"))
    forged = json.loads(json.dumps(question))
    forged["comments"]["nodes"][0]["author"]["login"] = "mallory"
    check("C3 (#802) a board a person wrote is not the bot's: it asks nothing", issue_blocker(forged) == issue_blocker(question), False)
    edited = json.loads(json.dumps(question))
    edited["comments"]["nodes"][0]["body"] = edited["comments"]["nodes"][0]["body"].replace('"asked":true', '"asked":false')
    check("C3 (#802) a board edited by hand waits on the maintainer, to restore it", (issue_blocker(edited), "restore" in action(issue_blocker(edited)[0])),
          ((BOARD_EDITED, MAINTAINER), True))
    check("C3 (#802) the rounds from the board, or from an item's old labels", (rounds_spent([], {"rounds": 3}), rounds_spent(["autopilot:round-4"], {"rounds": 3}), rounds_spent([], None)), (3, 4, 0))
    check("C3 (#802) a question's step is when it was asked, on the board",
          step_of({"comments": {"nodes": [{"author": {"login": org.APP}, "body": f"{rc.BOARD}\n" + rc.state_block({"asked": "2026-11-01T00:00:00Z"})}]}}, "its question"),
          "its question@2026-11-01T00:00:00Z")
    q = {"comments": {"nodes": [{"author": {"login": org.APP}, "body": f"{rc.BOARD}\n" + rc.state_block({"asked": "2026-12-19T02:16:30Z"})}]}}
    said = lambda who, at: {"author": {"login": who}, "body": "Go on.", "createdAt": at}
    on = lambda *cs: {"comments": {"nodes": q["comments"]["nodes"] + list(cs)}}
    is_asked = globals()["asked"]  # the self-test's own `asked` below is a list
    check("#1346 C4 asked: a decider's comment after the question answers it, on the item or its pull request; `answered` too",
          (is_asked(q, None, ["boss"]), is_asked(on(said("boss", "2026-12-19T02:52:00Z")), None, ["boss"]),
           is_asked(q, None, ["boss"], ({"comments": {"nodes": [said("boss", "2026-12-19T02:52:00Z")]}},)),
           is_asked(q, {"asked": "2026-12-19T02:16:30Z", "answered": True}, ["boss"])), (True, False, False, False))
    check("#1346 C4 asked: never by a comment before it, a stranger's or the bot's",
          [is_asked(on(c), None, ["boss", org.APP]) for c in (said("boss", "2026-12-19T02:00:00Z"), said("mallory", "2026-12-19T02:52:00Z"),
                                                           said(org.APP, "2026-12-19T02:52:00Z"))], [True, True, True])
    # #966: a page GitHub answers 504 is asked again smaller.
    check("C1 (#966) gh's --include output: the last status, the body after the headers",
          (split_include("HTTP/2.0 504 Gateway Timeout\r\nA: b\r\n\r\n"), split_include("HTTP/1.1 100 Continue\n\nHTTP/2.0 200 OK\nA: b\n\n{}"), split_include("{}")),
          ((504, ""), (200, "{}"), (None, "{}")))
    asked = []
    got, err = _fake_fetch(lambda size: size > PAGE_SIZES[0] - 1, 25, asked)
    check("C1 (#966) a 504 on the first size: asked again smaller, every item back, once",
          (err, [i["number"] for i in got or []], asked[:2]), (None, list(range(1, 26)), [PAGE_SIZES[0], PAGE_SIZES[1]]))
    check("C1 (#966) later pages keep the smaller size", set(asked[1:]), {PAGE_SIZES[1]})
    asked = []
    got, err = _fake_fetch(lambda size: size > 25, 60, asked)
    check("C3 (#966) no page is larger than 25, which answered in 4.9 s; the size is the query's variable",
          (err, len(got or []), max(asked) <= 25, "first: $first" in QUERY, "first: 50" in QUERY), (None, 60, True, True, False))
    asked = []
    got, err = _fake_fetch(lambda size: True, 25, asked)
    check("C2 (#966) a 504 on every try: it fails, naming the 504 and the tries",
          (got, asked, (err or "").split(":")[0]), (None, list(PAGE_SIZES), "GitHub answered HTTP 504 to the search 3 times (20, 10, 5 per page)"))
    asked = []
    got, err = _fake_fetch(lambda size: True, 25, asked, stderr="gh: Something went wrong (HTTP 504)", status=None)
    check("C2 (#966) a stderr's HTTP 504 counts the same", len(asked), len(PAGE_SIZES))
    asked = []
    _fake_fetch(lambda size: True, 25, asked, stderr="gh: Bad Gateway (HTTP 502)", status="502 Bad Gateway")
    check("C2 (#966) a 502 is retried too", len(asked), len(PAGE_SIZES))
    got, err = _fake_fetch(lambda size: True, 25, [], stderr="gh: Bad credentials (HTTP 401)", status="401 Unauthorized")
    check("C2 (#966) another failure is not retried", err, "gh: Bad credentials (HTTP 401)")
    # #1318: a check of the repository's own that own-fix took at this
    # head waits on the fix round; the same failure after it, on a person.
    own = next(p for p in fx["prs"] if p["title"] == "the autopilot's, only the repository's own check failed")
    own_head = own["commits"]["nodes"][-1]["commit"]["oid"]
    real_board = board_of
    try:
        for keys, want in (({"own_fix_head": own_head}, (FIX_ROUND, AUTOPILOT)), ({"own_fix_head": own_head, "rounds": 9}, (ROUNDS_SPENT, MAINTAINER)),
                           ({"own_fix_same": own_head}, (OWN_SAME, MAINTAINER)), ({"own_fix_head": "older"}, (NOT_RERUN, AUTOPILOT))):
            globals()["board_of"] = lambda item, read_all=None, k=keys: (dict(k), True)
            check(f"#1318 its own check, {sorted(keys)}: {want[0]}", blocker(own, rounds=3), want)
    finally:
        globals()["board_of"] = real_board
    check("#1318 the same failure's action names the round", "after the autopilot's round" in action(OWN_SAME), True)
    # #1318 C5: a description the review found wrong at this head.
    try:
        for keys, want in (({"description_mismatch_head": own_head}, (FIX_ROUND, AUTOPILOT)),
                           ({"description_mismatch_head": own_head, "description_fix_head": own_head, "description_fix_text": body_text(""),
                             "description_fix_rounds": 0, "rounds": 1}, (DESCRIPTION_SAME, MAINTAINER))):
            globals()["board_of"] = lambda item, read_all=None, k=keys: (dict(k), True)
            ready = {"number": 1, "isDraft": False, "author": own["author"], "labels": own["labels"], "body": "",
                     "commits": {"nodes": [{"commit": {"oid": own_head, "statusCheckRollup": {"state": "SUCCESS"}}}]}}
            check(f"#1318 C5 its description, {sorted(keys)[:2]}: {want[0]}", blocker(ready, rounds=3), want)
    finally:
        globals()["board_of"] = real_board
    # #1345 C3: G7 refused it at this head for a finding a round fixes.
    try:
        for keys, want in (({"refusal_fix_head": own_head, "refusal_fix_rounds": 1, "rounds": 1}, (FIX_ROUND, AUTOPILOT)),
                           ({"refusal_fix_head": own_head, "refusal_fix_rounds": 1, "rounds": 2}, ("a person's merge", MAINTAINER)),
                           # #2081: a round that pushed nothing ran, then one sent back after a silent end.
                           ({"refusal_fix_head": own_head, "refusal_fix_rounds": 1, "rounds": 1, "refusal_fix_started": "",
                             "round_started": "2026-12-19T08:00:00Z"}, ("a person's merge", MAINTAINER)),
                           ({"refusal_fix_head": own_head, "refusal_fix_rounds": 1, "rounds": 1, "refusal_fix_started": "",
                             "round_started": "2026-12-19T08:00:00Z", "silent_retry": own_head}, (FIX_ROUND, AUTOPILOT))):
            globals()["board_of"] = lambda item, read_all=None, k=keys: (dict(k), True)
            ready = {"number": 1, "isDraft": False, "author": own["author"], "labels": own["labels"], "body": "",
                     "commits": {"nodes": [{"commit": {"oid": own_head, "statusCheckRollup": {"state": "SUCCESS"}}}]}}
            check(f"#1345 C3 G7's finding, {sorted(keys)}, rounds {keys['rounds']}: {want[0]}", blocker(ready, rounds=3), want)
        # #2080: refused again after a round that pushed nothing: the refusal, on the maintainer, never a merge.
        keys = {"refusal_fix_head": own_head, "refusal_fix_kind": "criteria", "refusal_fix_kinds": ["criteria"], "refusal_fix_rounds": 1, "rounds": 1, "refusal_fix_started": "",
                "round_started": "2026-12-19T08:00:00Z", "person_merges": "the review does not find C5 met (G6)", "person_merges_head": own_head}
        globals()["board_of"] = lambda item, read_all=None, k=keys: (dict(k), True)
        check("#2080 a refusal that stands after its round", (blocker(ready, rounds=3), waits_of(ready, boss)["what"]),
              ((REFUSED_STILL, MAINTAINER), f"{action(REFUSED_STILL)}: the review does not find C5 met (G6)"))
        check("#2080 at the rounds cap", blocker(ready, rounds=1), (REFUSED_SPENT, MAINTAINER))
    finally:
        globals()["board_of"] = real_board
    # #1267: a merge the auto-merge could not turn on at this head waits on
    # the maintainer with why, ahead of its checks; a later head is its
    # checks' again.
    held = {"merge_failed": "the merge failed: GraphQL: Pull request is not mergeable", "merge_failed_head": "h1"}
    pend = lambda head: {"number": 1, "isDraft": False, "author": {"login": "someone"}, "labels": {"nodes": []},  # noqa: E731
                         "commits": {"nodes": [{"commit": {"oid": head, "statusCheckRollup": {"state": head == "h1" and "PENDING" or "SUCCESS"}}}]}}
    real_board, globals()["board_of"] = board_of, (lambda item, read_all=None: (dict(held), True))
    try:
        check("#1267 a failed merge at the head waits on the maintainer, ahead of checks running",
              (blocker(pend("h1")), blocker(dict(pend("h1"), isDraft=True))[0]), ((held["merge_failed"], MAINTAINER), "a draft"))
        globals()["board_of"] = lambda item, read_all=None: ({"person_merges": "risk is high", "person_merges_head": "h1"}, True)
        check("#1282 a person's merge the decision said, at its head, ahead of checks running",
              (blocker(pend("h1")), blocker(dict(pend("h2"), commits={"nodes": [{"commit": {"oid": "h2", "statusCheckRollup": {"state": "PENDING"}}}]}))),
              (("a person's merge: risk is high", MAINTAINER), ("checks running", CHECKS)))
        globals()["board_of"] = lambda item, read_all=None: ({"required_unstarted_head": "h1"}, True)
        check("#1500 C4 a required workflow the sweep could not start at the head, ahead of checks running; not at a later head",
              (blocker(pend("h1")), blocker(dict(pend("h2"), commits={"nodes": [{"commit": {"oid": "h2", "statusCheckRollup": {"state": "PENDING"}}}]}))),
              ((REQUIRED_UNSTARTED, AUTHOR), ("checks running", CHECKS)))
        globals()["board_of"] = lambda item, read_all=None: (dict(held), True)
        check("#1267 at a later head, it is its checks' again", blocker(dict(pend("h2"), commits={"nodes": [{"commit": {"oid": "h2", "statusCheckRollup": {"state": "PENDING"}}}]})),
              ("checks running", CHECKS))
    finally:
        globals()["board_of"] = real_board
    # #1469: a bot's pull request (not dilux-bot) with open threads never
    # waits on its author: on the review at its head while a check runs,
    # else on whoever decides; a person's is asked as today.
    check("#1469 other_bot: Dependabot, a [bot] or app/ login, a Bot; not dilux-bot nor a person",
          [other_bot(a) for a in ("dependabot", {"login": "renovate[bot]"}, "app/x", {"login": "x", "__typename": "Bot"},
                                  {"login": "dilux-bot", "__typename": "Bot"}, {"login": "alice", "__typename": "User"}, None)],
          [True, True, True, True, False, False, False])
    thr = lambda author, state: {"number": 1, "isDraft": False, "author": {"login": author}, "labels": {"nodes": []},  # noqa: E731
                                 "reviewThreads": {"nodes": [{"isResolved": False}, {"isResolved": False}]},
                                 "commits": {"nodes": [{"commit": {"oid": "h", "statusCheckRollup": {"state": state, "contexts": {"nodes": [
                                     {"__typename": "CheckRun", "name": "review", "status": "IN_PROGRESS" if state == "PENDING" else "COMPLETED",
                                      "conclusion": None if state == "PENDING" else "SUCCESS"}]}}}}]}}
    real_board, globals()["board_of"] = board_of, (lambda item, read_all=None: ({}, True))
    try:
        check("#1469 a bot's threads, a check running: the review at this head settles them",
              blocker(thr("dependabot[bot]", "PENDING")), (f"2 unresolved threads, {THREADS_SETTLE}", AUTOPILOT))
        check("#1469 a bot's threads, no check running: whoever decides",
              blocker(thr("dependabot[bot]", "SUCCESS")), (f"2 unresolved threads {THREADS_RAISED}", MAINTAINER))
        check("#1469 a person's threads: its author, as today", blocker(thr("alice", "SUCCESS")), ("2 unresolved threads", AUTHOR))
    finally:
        globals()["board_of"] = real_board
    check("#1469 each text its own action, never 'resolve the conversations'",
          [action(f"2 unresolved threads, {THREADS_SETTLE}").startswith("wait for the review"),
           action(f"2 unresolved threads {THREADS_RAISED}").startswith("decide on the review's findings"),
           action("2 unresolved threads").startswith("resolve the review's open conversations")], [True, True, True])
    check("#1469 people() never names Dependabot nor an app",
          people({"author": {"login": "app/x"}, "assignees": {"nodes": []}}, AUTHOR, ["boss"]) + people({"author": {"login": "dependabot"}}, AUTHOR, ["boss"]), [])

    # #1440: a head's checks past the first page are followed; a page that
    # cannot be read keeps "more than were read", never judged on the first.
    def paged(ok):
        item = {"__typename": "PullRequest", "number": 4, "isDraft": False, "repository": {"nameWithOwner": "o/r"},
                "commits": {"nodes": [{"commit": {"oid": "h", "statusCheckRollup": {"state": "FAILURE", "contexts": {
                    "pageInfo": {"hasNextPage": True, "endCursor": "k1"},
                    "nodes": [{"__typename": "CheckRun", "name": "a", "status": "COMPLETED", "conclusion": "SUCCESS"}]}}}}]}}

        def read(*args):
            if not ok:
                raise RuntimeError("HTTP 502")
            assert "after=k1" in args
            return json.dumps({"data": {"repository": {"pullRequest": {"commits": {"nodes": [{"commit": {"oid": "h", "statusCheckRollup": {"contexts": {
                "pageInfo": {"hasNextPage": False, "endCursor": None},
                "nodes": [{"__typename": "CheckRun", "name": "b", "status": "COMPLETED", "conclusion": "FAILURE"}]}}}}]}}}}})
        rollup = follow_contexts(item, read)["commits"]["nodes"][0]["commit"]["statusCheckRollup"]
        return failed_checks(rollup), rollup["contexts"]["pageInfo"]["hasNextPage"], checks_idle(rollup)
    check("#1440 the next page of a head's checks is read: its failure counts", paged(True), (["b"], False, True))
    check("#1440 a next page that cannot be read stays unread: nothing judged idle on the first", paged(False), ([], True, False))
    url1641 = "https://github.com/o/other/issues/12"
    check("#1641 elsewhere_wait: at its head, with a full URL; another head or a bad URL is none",
          [bool(elsewhere_wait({"elsewhere_wait": {"head": h, "urls": [u]}, "decision": d}, "h1"))
           for h, u, d in (("h1", url1641, "elsewhere"), ("h0", url1641, "elsewhere"), ("h1", "javascript:x", "elsewhere"), ("h1", url1641, "person"))],
          [True, False, False, False])
    run = lambda name, app: {"__typename": "CheckRun", "name": name, "conclusion": "FAILURE", **({"checkSuite": {"app": {"slug": app}}} if app else {})}
    check("#1745 uncounted_red: GitHub Actions' and code scanning's are counted, an App unnamed is Actions', another App or a status is not",
          uncounted_red({"contexts": {"nodes": [run("a", "github-actions"), run("b", "github-advanced-security"), run("c", None), run("d", "sonar"),
                                                {"context": "e", "state": "ERROR"}]}}), (["a", "b", "c"], ["d", "e"]))
    check("#1461 main_red_checks: the board's inherited checks, plain, each once, at most 10",
          [main_red_checks({"main_red_checks": ["CI / unit", "a`b", "CI / unit", 3]}), main_red_checks({"main_red_checks": "x"}),
           len(main_red_checks({"main_red_checks": [f"c{i}" for i in range(20)]}))],
          [["CI / unit", "ab"], [], 10])
    check("#1745 scan_wait: the same alerts or alerts unread at its head; another head is none",
          [scan_wait({"scan_same": {"head": "h1", "alerts": [{"rule": "py/x", "path": "a.py", "line": 3}]}}, "h1"),
           scan_wait({"scan_unread": {"head": "h1", "check": "CodeQL"}}, "h1"), scan_wait({"scan_same": {"head": "h0", "alerts": []}}, "h1")],
          [f"{SCAN_SAME}: py/x a.py:3", SCAN_UNREAD.format(check="CodeQL"), ""])
    print("all tests passed" if not fails else f"{len(fails)} failed")
    return 1 if fails else 0


def _fake_fetch(refuse, total, asked, stderr="unexpected end of JSON input", status="504 Gateway Timeout"):
    """fetch against a fake gh (#966): `refuse(size)` answers a page `status`;
    else the next of `total` items. Returns (items, the error's text)."""
    def run(cmd, **_):
        args = dict(a.split("=", 1) for a in cmd if "=" in a and a.split("=", 1)[0] in ("first", "after"))
        size = int(args["first"])
        asked.append(size)
        if refuse(size):
            return subprocess.CompletedProcess(cmd, 1, f"HTTP/2.0 {status}\r\nContent-Type: text/html\r\n\r\n" if status else "", stderr)
        start = int(args.get("after", 0))
        end = min(start + size, total)
        page = {"pageInfo": {"hasNextPage": end < total, "endCursor": str(end)}, "nodes": [{"number": n} for n in range(start + 1, end + 1)]}
        return subprocess.CompletedProcess(cmd, 0, "HTTP/2.0 200 OK\r\n\r\n" + json.dumps({"data": {"search": page}}), "")
    real, subprocess.run = subprocess.run, run
    try:
        return fetch("o"), None
    except RuntimeError as err:
        return None, str(err)
    finally:
        subprocess.run = real


def _module(name, file):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _receipts():
    return _module("receipts", "receipts.py")


_MERGE_METHOD = []


def _merge_method():
    """merge-method.py (#1377: merge_hold, the merge's hold), loaded once."""
    if not _MERGE_METHOD:
        _MERGE_METHOD.append(_module("merge_method", "merge-method.py"))
    return _MERGE_METHOD[0]


def main(argv):
    if argv == ["--test"]:
        return self_test()
    maintainers = org.MAINTAINERS
    if len(argv) == 2 and argv[0] == "render":
        with open(argv[1], encoding="utf-8") as fh:
            sys.stdout.write(render(json.load(fh), now_(), maintainers))
        return 0
    if argv == ["update"]:
        update(os.environ["GITHUB_REPOSITORY"], int(os.environ["NUMBER"]), maintainers)
        return 0
    if argv == ["publish"]:
        publish(render([lane_accepted(i) for i in fetch(os.environ.get("OWNER", "DiluxOne"))], now_(), maintainers), os.environ.get("VIEW_REPO") or org.CENTRAL)
        return 0
    if not argv:
        sys.stdout.write(render([lane_accepted(i) for i in fetch(os.environ.get("OWNER", "DiluxOne"))], now_(), maintainers))
        return 0
    print(__doc__, file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
