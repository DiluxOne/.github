#!/usr/bin/env python3
"""The facts of an item (#1984, #2027): what the engine decides an issue's or
a pull request's next step from, read from GitHub in one place by GraphQL.

  facts.py read OWNER/NAME            every open item's facts, as JSON by
                                      number
  facts.py read OWNER/NAME NUMBER     one item's facts, as JSON
  facts.py --test                     its self-test

Exit 0; 1 when nothing could be read; 2 on a call it does not know.

FACTS declares every fact by name: the items it is of, and what it says. An
item's facts are exactly those of its kind, each

  {"state": yes | no | pending | unknown, "value": …, "at": …, "since": …}

`pending` is what does not exist yet or still runs. `unknown` is what GitHub
refused, what failed or what could not be parsed, or a list longer than was
read, with the reason as `value`: it is never taken for a `no`. `value` is
what there is to know beside the state (a login, a label's, a SHA, a list of
numbers), never a body nor a comment's text. `at` is when it was read, `since`
when it became so as GitHub or the engine's own board tells it, null where
neither does.

Nothing decides from them yet: the table of the next step (#1984) does. This
is the only script that reads GitHub for a decision (scripts/facts-boundary.py
keeps it so), and it writes nothing there.

The reader, for other scripts:

  read_repository(repo, gh, now) -> {number: facts}   every open item
  read_item(repo, number, gh, now) -> facts           one, open or not
  read_head(repo, number, gh) -> sha, or None         a pull request's head
  read_job_log(repo, job, gh) -> text                 a job's log, as it is
  waits(path) -> dict                                 policy/waits.yml

`gh(args, input=None)` runs `gh` with the list ARGS and gives what it printed,
raising RuntimeError when it gave nothing; `now` is the time, a datetime or
ISO text. A repository with a list of items that cannot be read raises Unread:
an item nobody knows of cannot be said `unknown`.

Some facts are of another item this one names: the issue a pull request is
for, who holds the engine's core, Dependabot's pull request. Where today's
engine answers a fact's question with a pure function, the fact calls it
(`engine()`), so the two cannot drift. What only a job's log tells is what the
engine wrote on the board after it read that log.

What it costs, in GraphQL points (GitHub counts the requests each list needs,
over 100): one for an item, and one more when it names another; for a
repository, up to 25 pull requests and 50 issues a page, one query for each
page of a kind, one for the seals and one for what a first page left short
(checks past 100, a board that is not among the first or the last comments)
and the items named that are not among those read, and one more for what only
those comments name: 11 at most for 25 pull requests and 50 issues
(tests/workflows/test_facts_budget_repository.py). The checks of the default
branch's head are read whole too, but only where a pull request needs them, a
red check of its own or checks of its own still unread (#2117): the first 100
and the last with the item or the page, the next 100 in that same query for
what was left short, and one more point for each 100 past 300, up to about
1,200 (REST_ROUNDS); past that they are unread. A page GitHub does not answer
is asked for again in smaller ones, and a rate limit ends the read.

Environment: GH_TOKEN, for `read` alone.
"""
import collections
import datetime
import functools
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import deciders  # noqa: E402  who decides, pure (#588)
import org  # noqa: E402  the organisation's App (#568)
import policy  # noqa: E402  its YAML reader
import receipts  # noqa: E402  the board's and the seals' format

WAITS = os.path.join(HERE, "..", "policy", "waits.yml")
STATES = ("yes", "no", "pending", "unknown")
ISSUE, PULL = "issue", "pull request"

PULLS_A_PAGE, ISSUES_A_PAGE = (25, 10), (50, 25, 10)
ITEMS_CAP, REST_ROUNDS = 5000, 10

CLAIMED, FIRST_ISSUE, NEEDS_HUMAN = "claimed", "good first issue", "needs-human"
CONTINUE, WAITING, AUTOPILOT, ACCEPTED = "autopilot:continue", "autopilot:waiting", "autopilot", "accepted"
INCOMPLETE = "incomplete"
GREEN = ("SUCCESS", "NEUTRAL", "SKIPPED")
STARTUP_FAILURE = "STARTUP_FAILURE"
REVIEW_MARK = "<!-- dx-review -->"
REVIEW_RECORD = re.compile(r"<!-- dx-review-record (.*?) -->", re.S)
# The board's keys that name the head a merge decision ended at, and how it
# ended, where a board older than `decision_head` has no other.
DECIDED_AT = (("decision_head", None), ("person_merges_head", "person"), ("merge_failed_head", "failed"),
              ("merge_held_head", "wait"), ("check_wait_head", "wait"))
DECISIONS = {"merge": "yes", "person": "no", "failed": "no", "wait": "pending", "elsewhere": "pending"}
# The checks that say what another part of the engine judged: red, they are
# that part's answer, not the change's. The review and the decision are jobs of
# a workflow that is called, so GitHub names them after who calls it
# (`review / Claude review`); the verdict is dilux-gate's own check, by its
# whole name. A job of the change's that is only named like one is not one.
JUDGED = {"Claude review": "review", "Auto-merge decision": "decision", "Merge verdict": "decision"}
CALLED = ("Claude review", "Auto-merge decision")
# What is behind a red check, the one that says the step first: a run GitHub
# no longer runs again asks for a new head, whatever else is red beside it.
CAUSES = ("old", "own", "limit", "setup", "cancelled")
# GitHub runs a run again for this long after it was created (#1549).
RUN_AGAIN_DAYS = 30
# The most items one query asks for by the numbers other items name.
NAMED_CAP = 100


class Unread(RuntimeError):
    """What was not read, and why: put in GitHub's answer where the value
    would be, and raised by whoever asks for it."""


class Limited(Unread):
    """GitHub's API rate limit answered: nothing more is asked."""


# --- GitHub's answer ------------------------------------------------------------

def short(text, limit=200):
    return " ".join(str(text or "").split())[:limit]


def at(node, *path):
    """What is at PATH in GitHub's answer. A null GitHub gave is None, as is
    all below it; what it refused, or what the answer lacks, raises Unread."""
    for key in path:
        if node is None:
            return None
        if isinstance(node, Unread):
            raise node
        try:
            node = node[key]
        except (KeyError, IndexError, TypeError):
            raise Unread(f"GitHub's answer has no `{key}`") from None
    if isinstance(node, Unread):
        raise node
    return node


def typed(kind):
    """`at`, for a value that is of KIND or null: any other could not be
    parsed, and is not taken for an answer."""
    def get(node, *path):
        found = at(node, *path)
        if found is not None and (not isinstance(found, kind) or (kind is int and isinstance(found, bool))):
            raise Unread(f"`{path[-1]}` could not be parsed")
        return found
    return get


text, number_at, table = typed(str), typed(int), typed(dict)
# What a refused, a failed or a strange answer raises where it is read.
STRANGE = (AttributeError, KeyError, IndexError, TypeError, ValueError, OverflowError)


def flag(node, *path):
    """A yes or no of GitHub's: null is neither."""
    found = typed(bool)(node, *path)
    if found is None:
        raise Unread(f"GitHub gave no `{path[-1]}`")
    return found


def nodes(node, *path):
    """(the nodes of the list at PATH, why more exist than were read or None).
    A node that was refused raises."""
    found = at(node, *path)
    if found is None:
        raise Unread(f"GitHub gave no `{path[-1] if path else 'list'}`")
    out = []
    for i in range(len(at(found, "nodes") or [])):
        one = at(found, "nodes", i)
        if one is None:
            raise Unread(f"GitHub gave an empty entry in `{path[-1] if path else 'list'}`")
        out.append(one)
    page = found.get("pageInfo") or {}
    more = found.get("unread")
    if more is None and (page.get("hasNextPage") or page.get("hasPreviousPage")):
        more = Unread(f"more of `{path[-1] if path else 'the list'}` exist than were read")
    return out, more


def every(node, *path):
    """The nodes of a list, all of them, or Unread."""
    found, more = nodes(node, *path)
    if more:
        raise more
    return found


def marked(answer):
    """GitHub's answer with an Unread in the place of each value its `errors`
    say it could not give, so that a refused null is not an empty one."""
    errors = answer.get("errors") or []
    if any(isinstance(e, dict) and e.get("type") == "RATE_LIMITED" for e in errors):
        raise Limited("GitHub's API rate limit is spent")
    data = answer.get("data")
    if not isinstance(data, dict):
        raise Unread(f"GitHub gave no data: {short(errors[0].get('message') if errors and isinstance(errors[0], dict) else errors)}")
    for error in errors:
        error = error if isinstance(error, dict) else {"message": error}
        why = Unread(f"GitHub gave none: {short(error.get('message') or error.get('type'))}")
        path = error.get("path")
        if not isinstance(path, list) or not path:
            raise why
        where = data
        for i, key in enumerate(path):
            try:
                below = where[key]
            except (KeyError, IndexError, TypeError):
                break
            if below is None or i == len(path) - 1:
                where[key] = why
                break
            if isinstance(below, Unread):
                break
            where = below
    return data


def ask(gh, query, variables):
    """GitHub's answer to QUERY, its refused values marked."""
    try:
        text = gh(["api", "graphql", "--input", "-"], input=json.dumps({"query": query, "variables": variables}))
    except (RuntimeError, OSError, subprocess.SubprocessError) as err:
        limited = deciders.LIMIT_TEXT.search(str(err))
        raise (Limited if limited else Unread)(f"GitHub did not answer: {short(err)}") from None
    try:
        answer = json.loads(text)
    except (TypeError, ValueError):
        raise Unread("GitHub's answer could not be parsed") from None
    if not isinstance(answer, dict):
        raise Unread("GitHub's answer could not be parsed")
    return marked(answer)


# --- what is asked ------------------------------------------------------------------

COMMENT = "nodes { author { __typename login } body createdAt updatedAt }"
CHECKS = ("pageInfo { hasNextPage endCursor } nodes { __typename ... on CheckRun { name status conclusion startedAt completedAt "
          "checkSuite { createdAt app { slug } workflowRun { runNumber event workflow { name } } } } "
          "... on StatusContext { context state createdAt } }")
LABELLED = """events: timelineItems(last: 100, itemTypes: [LABELED_EVENT, UNLABELED_EVENT]) { pageInfo { hasPreviousPage } nodes { __typename
    ... on LabeledEvent { createdAt label { name } actor { __typename login } }
    ... on UnlabeledEvent { createdAt label { name } } } }"""
# Of an issue and of a pull request. `closed`, not `state`: the two kinds'
# states are two types, which one query cannot ask for under one name.
SHARED = """number createdAt closed closedAt author { __typename login }
  labels(first: 100) { pageInfo { hasNextPage } nodes { name } }
  comments(first: %(comments)d) { totalCount pageInfo { hasNextPage endCursor } """ + COMMENT + """ }
  lastComments: comments(last: %(comments)d) { """ + COMMENT + """ }
  """ + LABELLED
# Who names the issue without GitHub having linked the two, and when it was
# opened again.
MENTIONS = """mentions: timelineItems(last: 100, itemTypes: [CROSS_REFERENCED_EVENT, REOPENED_EVENT]) { pageInfo { hasPreviousPage } nodes { __typename
    ... on ReopenedEvent { createdAt }
    ... on CrossReferencedEvent { source { __typename ... on PullRequest { number createdAt body closed closedAt merged mergedAt baseRefName headRefName
      isCrossRepository author { __typename login } repository { nameWithOwner } } } } } }"""
CLOSING = "number createdAt isDraft author { __typename login } repository { nameWithOwner }"
CLOSED_BY = "closedByPullRequestsReferences(first: 10, includeClosedPrs: false) { pageInfo { hasNextPage } nodes { " + CLOSING + " %(closing)s } }"
BLOCKED_BY = "blockedBy(first: 50) { pageInfo { hasNextPage } nodes { number closed stateReason repository { nameWithOwner } } }"
OF_ISSUE = SHARED + """
  body
  assignees(first: 20) { pageInfo { hasNextPage } nodes { login } }
  """ + CLOSED_BY + """
  """ + BLOCKED_BY + """
  """ + MENTIONS + """
  subIssues(first: 100) { pageInfo { hasNextPage } nodes { number closed repository { nameWithOwner } } }
  parent { number repository { nameWithOwner } }"""
FILES = "files(first: 100) { pageInfo { hasNextPage } nodes { path } }"
LABELS = "labels(first: 100) { pageInfo { hasNextPage } nodes { name } }"
CLOSING_LISTS = LABELS + " " + FILES
OF_PULL = SHARED + """
  body headRefName isDraft merged isCrossRepository headRefOid mergeStateStatus isInMergeQueue mergeQueueEntry { enqueuedAt }
  """ + FILES + """
  closingIssuesReferences(first: 20) { pageInfo { hasNextPage } nodes { number closed repository { nameWithOwner } } }
  queue: timelineItems(last: 1, itemTypes: [ADDED_TO_MERGE_QUEUE_EVENT, REMOVED_FROM_MERGE_QUEUE_EVENT, PULL_REQUEST_COMMIT, HEAD_REF_FORCE_PUSHED_EVENT]) {
    nodes { __typename ... on RemovedFromMergeQueueEvent { createdAt reason actor { __typename login } } } }
  baseRef { rules(first: 100) { pageInfo { hasNextPage } nodes { type parameters { __typename
    ... on RequiredStatusChecksParameters { requiredStatusChecks { context } } ... on WorkflowsParameters { workflows { path } } } } } }
  commits(last: 1) { nodes { commit { oid committedDate
    checkSuites(first: 100) { pageInfo { hasNextPage } nodes { status conclusion workflowRun { runNumber file { path } } } }
    statusCheckRollup { contexts(first: 100) { totalCount """ + CHECKS + """ } %(lastchecks)s } } } }"""
LAST_CHECKS = "lastContexts: contexts(last: 100) { " + CHECKS + " }"
RECEIPT = "object(expression: %s) { ... on Tree { entries { name object { ... on Blob { text isTruncated } } } } }"
OWNERS = "\n".join(f'owners{i}: object(expression: "HEAD:{path}") {{ ... on Blob {{ text isTruncated }} }}' for i, path in enumerate(deciders.CODEOWNERS))
AROUND = ("collaborators(first: 100) { pageInfo { hasNextPage } edges { permission node { login } } }\n"
          "defaultBranchRef { name target { ... on Commit { oid statusCheckRollup { contexts(first: 100) { totalCount " + CHECKS + " } " + LAST_CHECKS + " } } } }\n" + OWNERS)
# An item another one names, read by its number. One whole, beside an item
# read alone: what an acceptance is told from, or whether it holds the core.
# Beside a repository's own, whose open items are all read, only whether it is
# closed: the one named that is not among them is.
NAMED_WHOLE = ("""number createdAt closed closedAt author { __typename login } body
  """ + LABELS + "\n  " + LABELLED + "\n  " + CLOSED_BY % {"closing": CLOSING_LISTS} + "\n  " + BLOCKED_BY + """
  parent { number repository { nameWithOwner } }""",
               """number closed closedAt merged isDraft
  """ + LABELS + """
  closingIssuesReferences(first: 5) { pageInfo { hasNextPage } nodes { number closed repository { nameWithOwner } """ + LABELS + " " + BLOCKED_BY + " } }")
NAMED_LEAN = ("number closed closedAt", "number closed closedAt merged")
# The lane's issues, the oldest first: one of the same group may be older.
LANE_LABEL = "lane:dependabot-red"
LANE = 'lane: issues(first: 100, states: OPEN, labels: ["' + LANE_LABEL + '"], orderBy: {field: CREATED_AT, direction: ASC}) { nodes { number body author { __typename login } } }'
RANGE = "object(expression: %s) { ... on Commit { changedFilesIfAvailable parents(first: 2) { totalCount } } }"

WHERE = "query($owner: String!, $name: String!%s) { repository(owner: $owner, name: $name) { %s } }"
ITEM = WHERE % (", $number: Int!, $receipts: String!", AROUND + """
  receipts: """ + RECEIPT % "$receipts" + """
  item: issueOrPullRequest(number: $number) { __typename
    ... on Issue { """ + OF_ISSUE % {"comments": 100, "closing": CLOSING_LISTS} + """ }
    ... on PullRequest { """ + OF_PULL % {"comments": 100, "lastchecks": LAST_CHECKS} + " } }")
HEAD = WHERE % (", $number: Int!", "pullRequest(number: $number) { headRefOid }")


def list_query(kind, around):
    """The query of one page of KIND's open items; AROUND: what the whole
    repository's facts need too, asked once. `numbers` says which item each
    entry is, for one GitHub gives as an error."""
    field = "issues" if kind == ISSUE else "pullRequests"
    what = OF_ISSUE % {"comments": 20, "closing": ""} if kind == ISSUE else OF_PULL % {"comments": 20, "lastchecks": ""}
    page = "(states: OPEN, first: $first, after: $after, orderBy: {field: CREATED_AT, direction: ASC})"
    return WHERE % (", $first: Int!, $after: String", (AROUND if around else "") + f"""
  numbers: {field}{page} {{ nodes {{ number }} }}
  items: {field}{page} {{ pageInfo {{ hasNextPage endCursor }} nodes {{ {what} }} }}""")


# --- putting an item together ---------------------------------------------------------

def joined(first, last, total):
    """One list of FIRST and LAST, two windows of the same TOTAL entries: what
    lies between them is said to be unread."""
    if len(first) + len(last) >= total:
        return {"nodes": first + last[max(0, len(first) + len(last) - total):] if total > len(first) else first, "unread": None}
    return {"nodes": first + last, "unread": Unread(f"{total - len(first) - len(last)} entries between the first {len(first)} and the last {len(last)} were not read")}


def windows(node, first, last):
    """NODE's list FIRST, with its window LAST when it has one, in one."""
    if last not in node:
        return
    try:
        head, tail = typed(list)(node, first, "nodes"), typed(list)(node, last, "nodes")
        whole = joined(head, tail, number_at(node, first, "totalCount"))
    except (Unread, *STRANGE) as why:
        if isinstance(node.get(first), dict):
            node[first]["unread"] = why if isinstance(why, Unread) else Unread(f"`{first}` could not be parsed")
        return
    node[first].update(whole, last=len(tail))
    if not whole["unread"]:
        node[first]["pageInfo"] = {}


def rollup_of(node):
    """The checks of a pull request's head, as GitHub gives them; None when it
    has none yet."""
    commits = every(node, "commits")
    if not commits:
        raise Unread("its head commit could not be read")
    if at(commits[-1], "commit", "oid") != at(node, "headRefOid"):
        raise Unread("its head moved while it was read")
    return at(commits[-1], "commit", "statusCheckRollup")


def prepared(node, kind):
    """The item with each list in one, its checks and comments among them."""
    if not isinstance(node, dict):
        return node if isinstance(node, Unread) else Unread("the item could not be parsed")
    try:
        windows(node, "comments", "lastComments")
        if kind == PULL:
            windows(rollup_of(node) or {}, "contexts", "lastContexts")
    except (Unread, *STRANGE):
        pass  # The facts that ask for it find it as it is.
    return node


def closing_pulls(node, repo, pulls=None):
    """An issue's closing pull requests, each with its labels and its files:
    those of PULLS, the repository's as read, where they came apart. One of
    another repository is never the autopilot's, so its lists say nothing."""
    if not isinstance(node, dict) or not isinstance(node.get("closedByPullRequestsReferences"), dict):
        return
    found = node["closedByPullRequestsReferences"].get("nodes")
    for one in found if isinstance(found, list) else []:
        if not isinstance(one, dict):
            continue
        try:
            home = text(one, "repository", "nameWithOwner")
        except Unread:
            home = None
        for key in ("labels", "files"):
            if home and home.lower() != repo.lower():
                one[key] = {"nodes": []}
            elif pulls is not None:
                there = pulls.get(one.get("number"))
                there = there.get(key) if isinstance(there, dict) else there
                one[key] = there if there is not None else Unread(f"pull request #{one.get('number')} was not among those read")


def shortfall(node, kind):
    """What a first page left short of an item: `comments` when its board, or
    an answer to its stop, may be among those not read, or a pull request's
    reviews; and `contexts` when its head has more checks than were read."""
    out = []
    try:
        if nodes(node, "comments")[1] and (kind == PULL or board_text(node) is None or NEEDS_HUMAN in names_of(node)):
            out.append("comments")
    except (Unread, *STRANGE):
        pass
    if kind == PULL:
        try:
            if nodes(rollup_of(node), "contexts")[1]:
                out.append("contexts")
        except (Unread, *STRANGE):
            pass
    return out


def main_short(repository, items):
    """The default branch's head commit, when more of its checks exist than
    were read and a pull request of ITEMS ({number: (kind, node)}) needs them:
    it has a red check of its own, or checks still unread that may be (#2117).
    Else None: nothing else asks for them."""
    def needs(node):
        try:
            return any(own_red(node))
        except (Unread, *STRANGE):
            return False  # Its own checks could not be told: main's say nothing.
    try:
        commit = table(repository, "defaultBranchRef", "target")
        short_of = nodes(commit, "statusCheckRollup", "contexts")[1]
        # Without its SHA, a later page could be another commit's.
        return commit if short_of and text(commit, "oid") and any(kind == PULL and needs(node) for kind, node in items.values()) else None
    except (Unread, *STRANGE):
        return None


class Named:
    """What the items read name and is not at hand, for the one query that
    reads it: the NUMBERS of items, WHOLE or only whether each is closed; the
    COMMITS whose own change says if a review read an empty range; and the
    LANE's issues, when one of them was read alone."""

    def __init__(self, whole):
        self.whole, self.numbers, self.commits, self.lane = whole, set(), set(), False

    def asked(self):
        """The fields that ask for it all."""
        issue, pull = NAMED_WHOLE if self.whole else NAMED_LEAN
        out = []
        for n in sorted(self.numbers)[:NAMED_CAP]:
            out.append(f"named{n}: issueOrPullRequest(number: {n}) {{ __typename ... on Issue {{ {issue} }} ... on PullRequest {{ {pull} }} }}")
            out.append(f"seals{n}: " + RECEIPT % json.dumps(f"{receipts.BRANCH}:issues/{n}"))
        out += [f"commit{sha}: " + RANGE % json.dumps(sha) for sha in sorted(self.commits)[:NAMED_CAP]]
        return out + ([LANE] if self.lane else [])

    def given(self, repository, repo):
        """{"others": {number: the item}, "commits": {sha: the commit},
        "lane": the lane's issues} from what GitHub answered, or from the
        Unread it did not; each one that was not read is one too."""
        def taken(name):
            try:
                found = at(repository, name)
                return found if found is not None else Unread(f"GitHub gave no `{name}`")
            except Unread as why:
                return why
        others = {}
        for n in self.numbers:
            others[n] = taken(f"named{n}")
            if n not in sorted(self.numbers)[:NAMED_CAP]:
                others[n] = Unread(f"more than {NAMED_CAP} items are named: #{n} was not read")
            put_seals(others[n], lambda n=n: at(repository, f"seals{n}"))
            closing_pulls(others[n], repo)
        return {"others": others, "commits": {sha: taken(f"commit{sha}") for sha in self.commits},
                "lane": taken("lane") if self.lane else None}


def named_by_items(items, repo, whole):
    """What ITEMS ({number: (kind, node)}) name that is not among them."""
    out = Named(whole)
    for number, (kind, node) in items.items():
        def put(read):
            try:
                n = read()
            except (Unread, *STRANGE):
                return None  # The fact that asks for it says why it is not told.
            if isinstance(n, int) and not isinstance(n, bool) and 0 < n < 2 ** 31 and n not in items:
                out.numbers.add(n)
            return n
        if kind == PULL:
            put(lambda: issue_of(node, repo))
            try:
                if range_asked(node):
                    out.commits.add(text(node, "headRefOid"))
            except (Unread, *STRANGE):
                pass
        elif kind == ISSUE:
            put(lambda: core_holder(node))
            if put(lambda: dependabots(node)) and whole:
                out.lane = True
    return out


def fill(gh, repo, items, named, main=None):
    """Reads what the first pages left short, and what is NAMED, in one query
    for all of them, again while a list is short. ITEMS: {number: (kind,
    node)}; MAIN: the default branch's head commit, when its checks are asked
    for too (main_short). What cannot be read stays unread, with why. What
    NAMED gives."""
    more, given = {}, named.given({}, repo)
    # Each list that is short, and the commit its pages must be of.
    short_ones = [(number, what, node["comments"] if what == "comments" else rollup_of(node)["contexts"], node.get("headRefOid"))
                  for number, (kind, node) in items.items() for what in shortfall(node, kind)]
    if main is not None:
        short_ones.append((0, "main", main["statusCheckRollup"]["contexts"], main["oid"]))
    for number, what, conn, oid in short_ones:
        try:
            cursor, total = text(conn, "pageInfo", "endCursor"), number_at(conn, "totalCount")
        except Unread:
            continue
        if cursor and total:
            more[(number, what)] = {"conn": conn, "cursor": cursor, "oid": oid, "got": [], "left": total - len(conn["nodes"])}
    asked_too = named.asked()
    for _ in range(REST_ROUNDS):
        if not more and not asked_too:
            return given
        asked, variables, types = list(asked_too), {}, ""
        for (number, what), one in more.items():
            key = f"{what}{int(number)}"
            variables[key], types = one["cursor"], types + f", ${key}: String"
            page = f"(first: 100, after: ${key})"
            if what == "comments":
                # By its kind: one request, not one for each kind it may be.
                field = "issue" if items[number][0] == ISSUE else "pullRequest"
                asked.append(f"{key}: {field}(number: {int(number)}) {{ comments{page} {{ pageInfo {{ hasNextPage endCursor }} {COMMENT} }} }}")
            elif what == "main":
                asked.append(f"{key}: defaultBranchRef {{ target {{ ... on Commit {{ oid statusCheckRollup {{ contexts{page} {{ {CHECKS} }} }} }} }} }}")
            else:
                asked.append(f"{key}: pullRequest(number: {int(number)}) {{ commits(last: 1) {{ nodes {{ commit {{ oid statusCheckRollup {{ contexts{page} {{ {CHECKS} }} }} }} }} }} }}")
        try:
            data = ask(gh, WHERE % (types, "\n".join(asked)), {**owner_name(repo), **variables})
        except Unread as why:
            for one in more.values():
                one["conn"]["unread"] = why
            return named.given(why, repo) if asked_too else given
        if asked_too:
            given, asked_too = named.given(at_or_why(data, "repository"), repo), []
        for (number, what), one in list(more.items()):
            conn = one["conn"]
            try:
                got = at(data, "repository", f"{what}{number}")
                if what != "comments":
                    commit = at(got, "target") if what == "main" else at(got, "commits", "nodes", 0, "commit")
                    if at(commit, "oid") != at(one["oid"]):
                        raise Unread("the default branch moved while its checks were read" if what == "main" else "its head moved while its checks were read")
                    got = at(commit, "statusCheckRollup")
                listed = "comments" if what == "comments" else "contexts"
                page = nodes(got, listed)[0]
                info = at(got, listed, "pageInfo") or {}
                info = info if isinstance(info, dict) else {}
            except (Unread, *STRANGE) as why:
                conn["unread"] = why if isinstance(why, Unread) else Unread("more of it could not be parsed")
                del more[(number, what)]
                continue
            one["got"] += page
            one["left"] -= len(page)
            if one["left"] > 0 and page and info.get("hasNextPage") and info.get("endCursor"):
                one["cursor"] = info["endCursor"]
                continue
            # Between the first window and the last one, where there are two.
            head = len(conn["nodes"]) - (conn.get("last") or 0)
            between = one["got"][:len(one["got"]) + min(0, one["left"])]
            conn["nodes"] = conn["nodes"][:head] + between + conn["nodes"][head:]
            conn["unread"] = Unread("more of it exist than were read") if one["left"] > 0 else None
            conn["pageInfo"] = {}
            del more[(number, what)]
    return given


def at_or_why(node, key):
    try:
        return at(node, key)
    except Unread as why:
        return why


# --- the repository's own -----------------------------------------------------------------

def who_decides(repo):
    """The setting `who-decides` in force for REPO, or Unread."""
    try:
        return deciders.value_for(repo)
    except Exception as err:  # noqa: BLE001 — a setting that cannot be read is no setting
        return Unread(f"who-decides could not be read: {short(err)}")


def test_identity(repo):
    """Who is the test identity where it decides nothing (#563): its login,
    "" where it does or there is none."""
    login = os.environ.get("DX_TEST_LOGIN", "")
    return login if login and deciders.test_identity_refused(login, login, deciders.kinds_of(repo)) else ""


@functools.lru_cache(maxsize=1)
def engine():
    """scripts/autopilot.py, whose pure functions answer what today's engine
    answers already; loaded once, and only when facts are read."""
    return receipts._autopilot()


@functools.lru_cache(maxsize=1)
def engine_commit():
    """The commit of the engine these scripts are of, "" when it cannot be
    told: the one in force, as the boards name it."""
    try:
        out = subprocess.run(["git", "-C", HERE, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


@functools.lru_cache(maxsize=None)
def policy_read(*_):
    return engine().autonomy.policy_in_force()


def policy_in_force():
    """policy/autonomy.yml, with the repository's own where the caller gives
    it (autonomy.py's REPO_AUTONOMY), or Unread."""
    try:
        return policy_read(*(os.environ.get(k) for k in ("ORG_AUTONOMY", "REPO_AUTONOMY", "GITHUB_REPOSITORY")))
    except (Exception, SystemExit) as err:  # noqa: BLE001 — a policy that cannot be read is no policy
        return Unread(f"policy/autonomy.yml could not be read: {short(err)}")


@functools.lru_cache(maxsize=1)
def gate():
    """(check, app) of the engine's merge verdict (org.yml)."""
    return engine().verdict_identity()


def main_checks(repository):
    """({key of a check: `red`, `green` or `runs`} at the default branch's
    head, why there are more or None): the newest run of each, of that
    branch's own events alone (MAIN_EVENTS): GitHub files a pull request's
    `workflow_run` under that head too (#1827)."""
    rollup = at(repository, "defaultBranchRef", "target", "statusCheckRollup")
    if rollup is None:
        if at(repository, "defaultBranchRef") is None:
            raise Unread("the default branch could not be read")
        return {}, None
    found, more = nodes(rollup, "contexts")
    last = {}
    for one in map(check_of, found):
        if one["event"] is not None and one["event"] not in engine().MAIN_EVENTS:
            continue
        if one["key"] not in last or (one["begun"] or "") >= (last[one["key"]]["begun"] or ""):
            last[one["key"]] = one
    # One cancelled there says nothing of the change.
    return {key: "runs" if not one["done"] else "red" if one["red"] and one["how"] not in ("CANCELLED", "STALE") else "green" for key, one in last.items()}, more


def tried(read):
    """What READ gives, or the Unread that says why it gave nothing."""
    try:
        return read()
    except Unread as why:
        return why
    except STRANGE:
        return Unread("it could not be parsed")


def around_of(repository, repo, now):
    """What every fact of REPO may need beside the item: who decides there,
    its CODEOWNERS and its collaborators, its default branch, the policy and
    the engine in force, each Unread when it was not read; and NOW. What is
    red at the default branch (`main`) is told once `fill` read the rest of
    its checks: here its two windows are put in one."""
    def both():
        windows(at(repository, "defaultBranchRef", "target", "statusCheckRollup") or {}, "contexts", "lastContexts")

    def owners():
        for i in range(len(deciders.CODEOWNERS)):
            blob = at(repository, f"owners{i}")
            if blob is not None:
                return whole_text(blob, "CODEOWNERS")
        return None

    def roles():
        found = at(repository, "collaborators")
        if found is None:
            raise Unread("the repository's collaborators could not be read")
        roles = {}
        for i in range(len(at(found, "edges") or [])):
            roles[(text(found, "edges", i, "node", "login") or "").lower()] = (text(found, "edges", i, "permission") or "").lower()
        return roles, bool((at(found, "pageInfo") or {}).get("hasNextPage"))
    tried(both)  # What could not be told of them is said by main_checks.
    return {"repo": repo, "value": who_decides(repo), "owners": tried(owners), "roles": tried(roles), "test identity": tried(lambda: test_identity(repo)),
            "default": tried(lambda: text(repository, "defaultBranchRef", "name")), "main": Unread("the default branch's checks were not read"),
            "policy": policy_in_force(), "now": stamp(now), "others": {}, "commits": {}, "lane": None}


def other(around, number):
    """The item NUMBER, which the fact's own item names: among those read, or
    read by its number. Raises when it was not read."""
    found = at(around, "others").get(number)
    if found is None:
        raise Unread(f"#{number} was not read")
    return at({"it": found}, "it")


def whole_text(blob, what):
    found = text(blob, "text")
    if found is None or at(blob, "isTruncated"):
        raise Unread(f"{what} could not be read whole")
    return found


def seals_of(tree):
    """The receipts of an issue, from its folder of the `receipts` branch:
    {"prd", "spec", "lane": the newest of each, parsed, or None}. A folder
    that is not there is an issue nothing was sealed for."""
    out = {"prd": None, "spec": None, "lane": None}
    entries = [] if tree is None else at(tree, "entries") or []
    named = sorted((text(entries, i, "name") or "", i) for i in range(len(entries)))
    for name, i in named:
        kind = name.split("-", 1)[0]
        if kind in out:
            out[kind] = entries[i]
    for kind, entry in out.items():
        if entry is not None:
            try:
                out[kind] = json.loads(whole_text(at(entry, "object"), f"the seal {at(entry, 'name')}"))
            except ValueError:
                raise Unread(f"the seal {at(entry, 'name')} could not be parsed") from None
            if not isinstance(out[kind], dict):
                raise Unread(f"the seal {at(entry, 'name')} could not be parsed")
    return out


# --- what the facts are read from -------------------------------------------------------------

def account(node, key):
    """Who wrote a node or did it, {__typename, login}: GitHub's word. None
    for an account that is gone."""
    found = table(node, key)
    if found is not None and not (text(found, "__typename") and text(found, "login")):
        raise Unread(f"whose the `{key}` is could not be read")
    return found


def is_bot(author):
    """Whether a node's author is the organisation's App: GitHub's word (a
    Bot with its login), never the text's."""
    return bool(author) and author.get("__typename") == "Bot" and author.get("login") in (org.APP, org.BOT)


def bot_comments(node, mark):
    """(the engine's comments that start with MARK, oldest first; why more
    comments exist than were read, or None)."""
    found, more = nodes(node, "comments")
    return [c for c in found if is_bot(account(c, "author")) and (text(c, "body") or "").startswith(mark)], more


def board_text(node):
    """The text of the item's board: the engine's last comment with its mark;
    None when it is not among those read."""
    found = bot_comments(node, receipts.BOARD)[0]
    return at(found[-1], "body") if found else None


def board(node):
    """The state on the item's board: {} with no board; Unread when it may be
    among the comments not read, or was edited by hand."""
    found = board_text(node)
    if found is None:
        more = nodes(node, "comments")[1]
        if more:
            raise Unread(f"its board was not found: {more}")
        return {}
    state, intact = receipts.parse_state(found)
    if not intact:
        raise Unread("its board was edited by hand")
    return state


def record_at(node):
    """(the review's record at the head, its comment, whether the review said
    it did not finish there): (None, None, False) when none is among the
    comments read."""
    head = text(node, "headRefOid")
    for comment in reversed(bot_comments(node, REVIEW_MARK)[0]):
        said = text(comment, "body")
        for raw in reversed(REVIEW_RECORD.findall(said)):
            try:
                record = json.loads(raw)
            except ValueError:
                raise Unread("the review's record could not be parsed") from None
            if isinstance(record, dict) and head and record.get("sha") == head:
                return record, comment, "did not finish" in REVIEW_RECORD.sub("", said)
    return None, None, False


def label(node, name):
    """(on, who added it last, since when) of a label. Who is None when the
    event that added it is not among those read, or its account is gone."""
    found, more = nodes(node, "labels")
    if name not in [text(one, "name") for one in found]:
        if more:
            raise more
        return False, None, None
    for event in reversed(nodes(node, "events")[0]):
        if text(event, "label", "name") == name:
            if text(event, "__typename") != "LabeledEvent":
                break
            return True, account(event, "actor"), text(event, "createdAt")
    return True, None, None


def ref(node, repo):
    """An issue's or a pull request's number, with its repository when it is
    another one."""
    home, number = text(node, "repository", "nameWithOwner"), number_at(node, "number")
    if home is None or number is None:
        raise Unread("which item it is could not be read")
    return number if home.lower() == repo.lower() else f"{home}#{number}"


def epoch(now):
    return datetime.datetime.fromisoformat(re.sub(r"[zZ]$", "+00:00", stamp(now))).timestamp()


def iso(seconds):
    return datetime.datetime.fromtimestamp(int(seconds), datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def stamp(now):
    """NOW as the facts say it: ISO, in UTC, to the second."""
    if isinstance(now, datetime.datetime):
        now = now if now.tzinfo else now.replace(tzinfo=datetime.timezone.utc)
        return now.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return str(now)


def head_of(node):
    """(the head's SHA, when it was committed)."""
    head = text(node, "headRefOid")
    commits = every(node, "commits")
    committed = text(commits[-1], "commit", "committedDate") if commits and text(commits[-1], "commit", "oid") == head else None
    return head, committed


def newest(node):
    """The comments of the last window: those with none unread among them."""
    last = node["comments"].get("last") or 0
    return node["comments"]["nodes"][-last:] if last else []


def after(node, since):
    """(the comments written after SINCE, why some of them may be among those
    not read, or None)."""
    found, more = nodes(node, "comments")
    # When the last window reaches back past SINCE, what was not read is older.
    if more and newest(node) and (text(newest(node)[0], "createdAt") or "") <= since:
        more = None
    return [c for c in found if (text(c, "createdAt") or "") > since], more


def answered(node, around, since):
    """When somebody who decides here answered on the item after SINCE, or
    None. A command that asks for something else (`/coauthor`) is no answer.
    Raises when that cannot be told."""
    if since is None:
        raise Unread("since when it waits for an answer could not be read")
    found, more = after(node, since)
    for one in reversed(found):
        who, said = account(one, "author") or {}, (text(one, "body") or "").lstrip()
        if who.get("__typename") != "User" or (said.startswith("/") and engine().more_hint(said) is None):
            continue
        if decides(node, around, who["login"], "answer"):
            return text(one, "createdAt")
    if more:
        raise Unread(f"whether somebody answered could not be told: {more}")
    return None


def issue_of(node, repo):
    """Which one issue a pull request is for: GitHub's link, else the one its
    body and its branch both name (autopilot.py closing_refs); None with
    none."""
    found, more = nodes(node, "closingIssuesReferences")
    refs = [ref(one, repo) for one in found]
    if refs:
        return next((n for n in refs if isinstance(n, int)), refs[0])
    if more:
        raise more
    author = account(node, "author")
    named = engine().closing_refs({"closingIssuesReferences": [], "author": author if is_bot(author) else None, "labels": names_of(node), "body": text(node, "body"),
                                   "headRefName": text(node, "headRefName"), "isCrossRepository": flag(node, "isCrossRepository")})
    return named[0]["number"] if named else None


def core_holder(node):
    """The item an issue's board says it waits for on the engine's core."""
    waits = board(node).get("core_wait")
    if not waits:
        return None
    if isinstance(waits, bool) or not re.fullmatch(r"[0-9]{1,9}", str(waits)):
        raise Unread("its board does not say which item holds the core")
    return int(waits)


def dependabots(node):
    """The pull request of Dependabot's a lane's issue is for: the mark
    counts only in an issue the App opened."""
    if not is_bot(account(node, "author")):
        return None
    found = engine().dependabot_of(text(node, "body"))
    return found[0] if found else None


def range_asked(node):
    """Whether the review at the head may have judged an empty range, as the
    board and the record say it: only then its commit is read."""
    record, state = record_at(node)[0], board(node)
    return bool(record) and engine().empty_range_verdict(state, record, None, text(node, "headRefOid")) == "unread" and record.get("mode") == "incremental"


def check_of(one):
    """A check of a rollup: its name, its key (the workflow or the App, and
    the name), whether it ended and red, how, when, and its run."""
    if text(one, "__typename") == "StatusContext":
        name, state, when = text(one, "context"), text(one, "state"), text(one, "createdAt")
        done = state not in ("PENDING", "EXPECTED")
        return {"name": name, "key": ("", name), "done": done, "red": done and state != "SUCCESS", "how": state, "begun": when, "ended": when if done else None,
                "run": None, "event": None, "created": None, "app": None}
    name, done, how = text(one, "name"), text(one, "status") == "COMPLETED", text(one, "conclusion")
    run, app = table(one, "checkSuite", "workflowRun"), text(one, "checkSuite", "app", "slug")
    flow = text(run, "workflow", "name") if run else app or ""
    return {"name": name, "key": (flow, name), "done": done, "red": done and how not in GREEN, "how": how, "begun": text(one, "startedAt"),
            "ended": text(one, "completedAt") if done else None, "run": (flow, number_at(run, "runNumber")) if run else None,
            "event": text(run, "event") if run else None, "created": text(one, "checkSuite", "createdAt"), "app": app}


def judged(name):
    """Which part of the engine the check NAME is the answer of, or `others`."""
    caller, _, job = str(name).rpartition(" / ")
    return JUDGED.get(job, "others") if bool(caller) == (job in CALLED) else "others"


def own_red(node):
    """(the red checks of the change's own at the head, why there are more
    checks than were read, or None)."""
    rollup = rollup_of(node)
    found, more = ([], None) if rollup is None else nodes(rollup, "contexts")
    red = [one for one in map(check_of, found) if one["red"]]
    return [one for one in red if judged(one["name"]) == "others"], more


# --- the facts ----------------------------------------------------------------------------------
# Each takes the item's node and what is around it, and gives (state, value,
# since). What it asks for and was not read is raised, and is `unknown`.

def yes_no(on, value=None, since=None):
    return ("yes", value, since) if on else ("no", None, None)


def fact_open(node, around):
    if flag(node, "closed"):
        return "no", "merged" if "merged" in node and flag(node, "merged") else "closed", text(node, "closedAt")
    return "yes", None, text(node, "createdAt")


def fact_board(node, around):
    found = board_text(node)
    if found is None:
        board(node)
        return "yes", "none", None
    return ("yes", "intact", None) if receipts.parse_state(found)[1] else ("no", "edited by hand", None)


def labelled(name):
    def fact(node, around):
        on, actor, since = label(node, name)
        return yes_no(on, (actor or {}).get("login"), since)
    return fact


def fact_asked(node, around):
    asked = board(node).get("asked")
    if asked:
        return "yes", None, asked if isinstance(asked, str) else None
    on, _, since = label(node, WAITING)
    return yes_no(on, None, since)


def fact_model_limited(node, around):
    limited = board(node).get("model_limited")
    if not limited:
        return "no", None, None
    reset = limited.get("reset") if isinstance(limited, dict) else None
    if isinstance(reset, bool) or not re.fullmatch(r"[0-9]{1,12}", str(reset or "")) or not int(reset):
        raise Unread("the model's limit on its board has no reset")
    if limited.get("job") == "review" and limited.get("head") and "headRefOid" in node and limited["head"] != text(node, "headRefOid"):
        return "no", None, None  # The review of an earlier head: a push since starts its own.
    return "yes", {"reset": iso(reset), "job": limited.get("job"), "run": limited.get("run")}, None


def fact_rate_limited(node, around):
    state = board(node)
    reset = state.get("rate_limited")
    if not reset:
        return "no", None, None
    if isinstance(reset, bool) or not re.fullmatch(r"[0-9]{1,12}", str(reset)):
        raise Unread("the rate limit on its board has no reset")
    if "headRefOid" in node and state.get("rate_limited_head") != text(node, "headRefOid"):
        return "no", None, None
    return "yes", {"reset": iso(reset), "job": state.get("rate_limited_job")}, None


def fact_infra_failed(node, around):
    state = board(node)
    if state.get("infra_rerun"):
        return "yes", {"run": state["infra_rerun"], "how": "shutdown" if state.get("infra_shutdown") else "failed"}, None
    entry = state.get("infra_retry")
    if entry:
        entry = entry if isinstance(entry, dict) else {}
        return "yes", {"run": entry.get("run"), "how": "out of time or of runners"}, entry.get("at")
    return "no", None, None


def fact_round_running(node, around):
    running = board(node).get("round_running")
    running = running if isinstance(running, dict) else ({} if running else None)
    return yes_no(running is not None, (running or {}).get("url"), (running or {}).get("at"))


DELEGATED = "policy (lane delegated)"  # Who accepted, in the seal autopilot.yml writes for that lane.


def delegated_accepted(last_seal, body):
    """Whether LAST_SEAL is the delegated lane's acceptance of a sub-issue
    (#2085), which leaves no decision of a lane beside it: its own words,
    whole, and BODY's PRD is still the sealed one. Pure."""
    return bool(last_seal and last_seal.get("accepted_by") == DELEGATED and receipts.verdict(body, last_seal) == "match")


def acceptance(node, around):
    """(how, who, since) of the issue's acceptance: `person`, `own-bug`,
    `lane`, `label` (someone added it, and who was not read, or an App);
    `parent` or `lane label` for one a lane has not answered yet; None."""
    on, actor, since = label(node, ACCEPTED)
    if on and (actor or {}).get("__typename") == "User":
        return "person", actor.get("login"), since
    seals, author = at(node, "seals"), account(node, "author") or {}
    lane = seals["lane"]
    if receipts.lane_in_force([lane] if lane else []):
        return "lane", lane.get("lane"), lane.get("at")
    if receipts.own_bug_accepted(seals["prd"], text(node, "body") or "", author.get("login")):
        return "own-bug", author.get("login"), seals["prd"].get("at")
    if on:
        return "label", (actor or {}).get("login"), since
    if lane is None:
        parent = table(node, "parent")
        if parent:
            if delegated_accepted(seals["prd"], text(node, "body") or ""):
                return "lane", "delegated", seals["prd"].get("at")
            return "parent", ref(parent, around["repo"]), text(node, "createdAt")
        for name in names_of(node):
            if name.startswith("lane:"):
                return "lane label", name, label(node, name)[2]
    return None, None, None


def fact_accepted(node, around):
    how, who, since = acceptance(node, around)
    if how is None:
        return "no", None, None
    return "pending" if how in ("parent", "lane label") else "yes", {"how": how, "by": who}, since


def fact_accepted_by_decider(node, around):
    how, who, since = acceptance(node, around)
    if how is None:
        return "no", None, None
    if how == "lane":
        return "yes", {"how": how, "by": who}, since
    if how in ("parent", "lane label"):
        return "pending", {"how": how, "by": who}, since
    if not who:
        raise Unread("who added `accepted` could not be read")
    if how == "label":
        return "no", {"how": how, "by": who}, since
    return "yes" if decides(node, around, who, "accepted") else "no", {"how": how, "by": who}, since


def decides(node, around, who, action):
    """Whether WHO may do ACTION on the item, as deciders.py says: raises
    when it cannot be told."""
    value, owners, files, more, acceptor = at(around, "value"), None, [], None, ""
    if value == "codeowners":
        owners = at(around, "owners")
        if owners is not None:
            files, more = touched(node)
    elif value == "acceptor":
        acceptor = str((at(sealed_of(node, around), "seals")["prd"] or {}).get("accepted_by") or "")
        acceptor = "" if acceptor.startswith("policy") and " " in acceptor else acceptor
    if who.lower() == at(around, "test identity").lower():
        return False
    roles, cut = at(around, "roles")
    role = roles.get(who.lower())
    if role is None and cut:
        raise Unread(f"@{who}'s permission was not among those read")
    said = deciders.decide(value, action, who, role or "none", owners, files, acceptor)
    if not said["ok"] and more and role in deciders.WRITE:
        raise more
    return said["ok"]


def sealed_of(node, around):
    """The issue whose seals are the item's: itself, or the one a pull
    request is for."""
    if "headRefOid" not in node:
        return node
    number = issue_of(node, around["repo"])
    if not isinstance(number, int):
        raise Unread("the issue it is for could not be told, nor who accepted it")
    return other(around, number)


def touched(node):
    """(the files the item's change touches, why there are more or None), as
    deciders.py counts them: a pull request's own; an issue's open pull
    request's when the autopilot opened it, else its Spec's while the Spec's
    seal covers it."""
    if "headRefOid" in node:
        files, more = nodes(node, "files")
        return [text(f, "path") for f in files], more
    pulls = every(node, "closedByPullRequestsReferences")
    if pulls and is_bot(account(pulls[-1], "author")):
        files, more = nodes(pulls[-1], "files")
        if files:
            return [text(f, "path") for f in files], more
    body = text(node, "body") or ""
    return deciders.sealed_spec_files(body, at(node, "seals")["spec"], receipts.spec_hash(body)), None


def fact_prd_sealed(node, around):
    seal = at(node, "seals")["prd"]
    said = receipts.verdict(text(node, "body") or "", seal)
    if said == "unsealed" and acceptance(node, around)[0]:
        # The acceptance's own job writes it.
        return "pending", said, acceptance(node, around)[2]
    return "yes" if said == "match" else "no", said, (seal or {}).get("at")


def fact_spec(node, around):
    now = receipts.spec_hash(text(node, "body") or "")
    if now is None:
        return "no", None, None
    seal = at(node, "seals")["spec"]
    if not seal:
        return "yes", "unsealed", None
    return "yes", "match" if seal.get("spec_sha256") == now else "changed", seal.get("at")


def fact_held(node, around):
    on, _, since = label(node, FIRST_ISSUE)
    if on:
        return "yes", {"why": "kept for a newcomer", "by": None}, since
    how, who, _ = acceptance(node, around)
    people, more = nodes(node, "assignees")
    for login in [text(p, "login") or "" for p in people]:
        if login not in (org.APP, org.BOT) and not login.endswith("[bot]") and not (how in ("person", "own-bug") and login == who):
            return "yes", {"why": "assigned", "by": login}, None
    pulls = every(node, "closedByPullRequestsReferences")
    ours = [text(p, "createdAt") for p in pulls if (account(p, "author") or {}).get("__typename") == "Bot" and AUTOPILOT in names_of(p)]
    for one in pulls:
        author = account(one, "author") or {}
        if author.get("__typename") == "User" and AUTOPILOT not in names_of(one) and not (ours and text(one, "createdAt") >= min(ours)):
            return "yes", {"why": f"pull request {ref(one, around['repo'])}", "by": author.get("login")}, text(one, "createdAt")
    if more:
        raise more
    return "no", None, None


def names_of(node):
    return [text(one, "name") or "" for one in every(node, "labels")]


def fact_blocked(node, around):
    found, more = nodes(node, "blockedBy")
    on = [{"item": ref(b, around["repo"]), "why": "open" if not flag(b, "closed") else "not planned"}
          for b in found if not flag(b, "closed") or text(b, "stateReason") == "NOT_PLANNED"]
    if not on and more:
        raise more
    return yes_no(on, on)


def fact_parts_open(node, around):
    found, more = nodes(node, "subIssues")
    on = [ref(s, around["repo"]) for s in found if not flag(s, "closed")]
    if not on and more:
        raise more
    return yes_no(on, on)


def fact_pull_request(node, around):
    found, more = nodes(node, "closedByPullRequestsReferences")
    on = [{"item": ref(p, around["repo"]), "autopilot": is_bot(account(p, "author")) and AUTOPILOT in names_of(p), "draft": flag(p, "isDraft")} for p in found]
    if not on and more:
        raise more
    return yes_no(on, on, text(found[0], "createdAt") if found else None)


def fact_autopilots(node, around):
    on, _, since = label(node, AUTOPILOT)
    return yes_no(on and is_bot(account(node, "author")), None, since)


def fact_draft(node, around):
    on = flag(node, "isDraft")
    return yes_no(on, None, head_of(node)[1] if on else None)


def fact_fork(node, around):
    return yes_no(flag(node, "isCrossRepository"))


def fact_closes(node, around):
    found, more = nodes(node, "closingIssuesReferences")
    if not found and more:
        raise more
    return yes_no(found, [ref(i, around["repo"]) for i in found])


def fact_head(node, around):
    head, since = head_of(node)
    if not head:
        raise Unread("its head could not be read")
    return "yes", head, since


def fact_merge_state(node, around):
    said = (text(node, "mergeStateStatus") or "").lower()
    if not said:
        raise Unread("GitHub gave no merge state")
    return "pending" if said == "unknown" else "no" if said in ("dirty", "behind") else "yes", said, None


def checks_of(node):
    """(failed, running, when the last one ended, when the first of those
    running began, why there are more or None) of the head's checks; None
    when it has none yet."""
    rollup = rollup_of(node)
    if rollup is None:
        return None
    found, more = nodes(rollup, "contexts")
    failed, running, ended, begun = [], [], [], []
    for one in found:
        if text(one, "__typename") == "StatusContext":
            name, state, when = text(one, "context"), text(one, "state"), text(one, "createdAt")
            done, green = state not in ("PENDING", "EXPECTED"), state == "SUCCESS"
        else:
            name, done, green = text(one, "name"), text(one, "status") == "COMPLETED", text(one, "conclusion") in GREEN
            when = text(one, "completedAt") if done else text(one, "startedAt")
        (ended if done else begun).append(when)
        if not done:
            running.append(name)
        elif not green:
            failed.append(name)
    return (sorted(set(failed)), sorted(set(running)), max([w for w in ended if w], default=None), min([w for w in begun if w], default=None), more) if found or more else None


def fact_checks_finished(node, around):
    found = checks_of(node)
    if found is None:
        return "pending", [], head_of(node)[1]
    _, running, ended, begun, more = found
    if running:
        return "pending", running, begun or head_of(node)[1]
    if more:
        raise more
    return "yes", None, ended


def fact_checks_green(node, around):
    found = checks_of(node)
    if found is None:
        return "pending", [], head_of(node)[1]
    failed, running, ended, begun, more = found
    if failed:
        return "no", failed, ended
    if running:
        return "pending", running, begun or head_of(node)[1]
    if more:
        raise more
    return "yes", None, ended


def fact_required_started(node, around):
    """Every check and every workflow the base requires has a run at the
    head."""
    base = at(node, "baseRef")
    if base is None:
        raise Unread("its base branch could not be read")
    contexts, paths = set(), set()
    for rule in every(base, "rules"):
        if text(rule, "type") == "REQUIRED_STATUS_CHECKS":
            contexts |= {text(c, "context") for c in at(rule, "parameters", "requiredStatusChecks")}
        elif text(rule, "type") == "WORKFLOWS":
            paths |= {text(w, "path") for w in at(rule, "parameters", "workflows")}
    head, since = head_of(node)
    missing, refused, unsure = [], [], None
    if contexts:
        rollup = rollup_of(node)
        found, more = nodes(rollup, "contexts") if rollup is not None else ([], None)
        there = {text(c, "context") if text(c, "__typename") == "StatusContext" else text(c, "name") for c in found}
        missing += sorted(contexts - there)
        unsure = more if missing else None
    if paths:
        suites, more = nodes(every(node, "commits")[-1], "commit", "checkSuites")
        for path in sorted(paths):
            # A required workflow's run may name its path from its own
            # repository, so the path is its ending.
            runs = [s for s in suites if ("/" + (text(s, "workflowRun", "file", "path") or "")).endswith("/" + path)]
            last = max(runs, key=lambda s: number_at(s, "workflowRun", "runNumber") or 0, default=None)
            if last is None:
                missing.append(path)
                unsure = unsure or more
            elif text(last, "conclusion") == STARTUP_FAILURE:
                refused.append(path)
    if refused:
        return "no", refused, since
    if unsure:
        raise unsure
    return ("pending", missing, since) if missing else ("yes", None, since)


def fact_review(node, around):
    record, comment, cut = record_at(node)
    if record is None:
        more = nodes(node, "comments")[1]
        if more:
            raise Unread(f"the review's verdict was not found: {more}")
        return "pending", None, head_of(node)[1]
    if cut:
        return "pending", "did not finish", text(comment, "updatedAt")
    blocking = record.get("blocking")
    if not isinstance(blocking, bool):
        raise Unread("the review's record does not say whether it blocks")
    return "no" if blocking else "yes", {k: record.get(k) for k in ("risk", "complexity")}, text(comment, "updatedAt")


def fact_decision(node, around):
    state, head = board(node), text(node, "headRefOid")
    said = state.get("decision")
    for key, ended in DECIDED_AT:
        if head and state.get(key) == head:
            said = ended or said
            if said not in DECISIONS:
                raise Unread("how the merge decision ended could not be read")
            return DECISIONS[said], said, None
    return "pending", None, head_of(node)[1]


def fact_queued(node, around):
    return yes_no(flag(node, "isInMergeQueue"), None, text(node, "mergeQueueEntry", "enqueuedAt"))


def fact_dropped(node, around):
    """The last thing that happened to its place in the queue is that it was
    taken out: no commit came since, and it did not go back or merge."""
    events = nodes(node, "queue")[0]
    if not events or text(events[-1], "__typename") != "RemovedFromMergeQueueEvent" or flag(node, "merged") or flag(node, "isInMergeQueue"):
        return "no", None, None
    since, head, state = text(events[-1], "createdAt"), text(node, "headRefOid"), board(node)
    # What the engine wrote once it read the group's run: a round asked for
    # (`queue_fix`), or put back as no check of its own failed (`queue_back`).
    fix, back = (state.get(k) if isinstance(state.get(k), dict) else {} for k in ("queue_fix", "queue_back"))
    whose = "own" if fix.get("head") == head and fix.get("at") == since else "other" if back.get("head") == head and str(back.get("at") or "") >= since else None
    untaken = engine().drop_untaken(state.get("queue_answered"), fix, head, since, epoch(at(around, "now")))
    return "yes", {"reason": short(text(events[-1], "reason"), 80) or None, "by": (account(events[-1], "actor") or {}).get("login"),
                   "check": whose, "untaken": untaken}, since


# --- what today's passes look for, one by one (#2059)

def last_stop(node):
    """The text of the engine's last stop on the item, "" with none."""
    found, more = bot_comments(node, engine().STOP)
    if more and not (found and any(found[-1] is one for one in newest(node))):
        raise Unread(f"its last stop was not found: {more}")
    return text(found[-1], "body") if found else ""


def fact_stop_over(node, around):
    """Whether the engine's own stop no longer stands: a person's label is
    theirs to take off, and is never over."""
    on, actor, since = label(node, NEEDS_HUMAN)
    if not on:
        return "no", None, None
    if actor is None:
        raise Unread(f"who added `{NEEDS_HUMAN}` could not be read")
    if not is_bot(actor):
        return "no", "a person added it", since
    state, head = board(node), text(node, "headRefOid") if "headRefOid" in node else None
    if state.get("answered_stop"):
        return "yes", "answered", state["answered_stop"] if isinstance(state["answered_stop"], str) else None
    when = answered(node, around, since)
    if when:
        return "yes", "answered", when
    here = {k: bool(head) and state.get(f"{k}_head") == head for k in ("setup_stop", "limit_rerun")}
    setup = bool(state.get("setup_stop")) and here["setup_stop"]
    by = state.get("setup_stop_ref") if setup else state.get("stop_ref") if state.get("stop_kind") in engine().ENGINE_STOPS else None
    if by:
        if not engine_commit():
            raise Unread("the engine in force could not be told")
        if by != engine_commit():
            return "yes", "older", None
    if setup or here["limit_rerun"]:
        return "yes", "setup", None
    if engine().stale_stop(last_stop(node)):
        return "yes", "limit", None
    return "no", "it stands", since


def fact_complete(node, around):
    on, _, since = label(node, INCOMPLETE)
    if not on:
        return "yes", None, None
    when = answered(node, around, since)
    return ("no", "answered", when) if when else ("no", "waiting", since)


def fact_core(node, around):
    number = core_holder(node)
    if number is None or not holds_core(other(around, number), around):
        return "no", None, None
    return "yes", {"item": number}, None


def holds_core(holder, around):
    """Whether the item an issue waits for still holds the core, as
    autopilot.py core_others weighs it: a pull request by core_can_move, an
    issue that goes first while it is open and no person has it."""
    if flag(holder, "closed"):
        return False
    labels = names_of(holder)
    if NEEDS_HUMAN in labels:
        return False
    if "merged" not in holder:
        return True
    issues, more = nodes(holder, "closingIssuesReferences")
    if not issues:
        if more:
            raise more
        return True
    issue, number = issues[0], ref(issues[0], around["repo"])
    if flag(issue, "closed"):
        return False
    if not isinstance(number, int):
        return True  # Another repository's: nothing says it cannot move.
    if "labels" not in issue:
        issue = other(around, number)
    found, more = nodes(issue, "blockedBy")
    blocked = any(not flag(b, "closed") for b in found)
    if more and not blocked:
        raise more
    return engine().core_can_move(flag(holder, "isDraft"), names_of(issue), engine().policy_lane_labels(at(around, "policy")), blocked, labels)


def fact_split(node, around):
    split = board(node).get("split")
    if not engine().split_has_parts(split):
        return "no", None, None
    parts = split.get("parts") or []
    left = [p for p in parts if at(p, "state") not in ("merged", "dropped")]
    if left and not split.get("private"):
        # The board says it once its hourly pass has read the parts.
        found, more = nodes(node, "subIssues")
        closed = {str(ref(one, around["repo"])) for one in found if flag(one, "closed")}
        home = around["repo"].lower()
        left = [p for p in left if (str(p.get("number")) if str(p.get("repo") or "").lower() in ("", home) else f"{p.get('repo')}#{p.get('number')}") not in closed]
    # Of parts in private repositories a public board does not say how many.
    return "yes", "open" if left or split.get("private") or not parts else "done", None


def own_named(node, around):
    """(the autopilot's pull requests whose body and branch both name the
    issue, open or not; when the issue was last opened again; why more may
    exist, or None). Anybody can write `Closes #n`: only the App's, of this
    repository, counts. An entry GitHub gives empty is of a repository that
    cannot be seen, and never the autopilot's."""
    number, conn, out, again = number_at(node, "number"), at(node, "mentions"), {}, ""
    found = at(conn, "nodes")
    if found is None:
        raise Unread("who names it could not be read")
    for i in range(len(found)):
        one = at(found, i)
        if one is None:
            continue
        if text(one, "__typename") == "ReopenedEvent":
            again = max(again, text(one, "createdAt") or "")
            continue
        pull = table(one, "source")
        if pull is None or text(pull, "__typename") != "PullRequest" or (text(pull, "repository", "nameWithOwner") or "").lower() != around["repo"].lower():
            continue
        author = account(pull, "author")
        if is_bot(author) and engine().closing_refs({"closingIssuesReferences": [], "author": author, "labels": [AUTOPILOT], "body": text(pull, "body"),
                                                     "headRefName": text(pull, "headRefName"), "isCrossRepository": flag(pull, "isCrossRepository")}) == [{"number": number}]:
            out[number_at(pull, "number")] = pull
    more = flag(conn, "pageInfo", "hasPreviousPage")
    return [out[n] for n in sorted(out)], again, Unread("more items name it than were read") if more else None


def fact_named_by(node, around):
    found, again, more = own_named(node, around)
    linked = {ref(p, around["repo"]) for p in nodes(node, "closedByPullRequestsReferences")[0]}
    now = [p for p in found if not flag(p, "closed") and p["number"] not in linked]
    if now:
        return "yes", {"now": "open", "item": now[0]["number"]}, text(now[0], "createdAt")
    # Merged into another branch, or before the issue was opened again, it
    # did not end it (autopilot.py close_unlinked_step).
    done = [p for p in found if flag(p, "merged") and (text(p, "mergedAt") or "") >= again and text(p, "baseRefName") == at(around, "default")]
    if done:
        return "yes", {"now": "merged", "item": done[-1]["number"]}, text(done[-1], "mergedAt")
    if more:
        raise more
    return "no", None, None


def fact_closed_by_person(node, around):
    found, _, more = own_named(node, around)
    if any(not flag(p, "closed") for p in found) or any(is_bot(account(p, "author")) for p in nodes(node, "closedByPullRequestsReferences")[0]):
        return "no", None, None
    number = number_at(node, "number")
    pulls = [{"number": p["number"], "body": text(p, "body"), "state": "CLOSED", "mergedAt": text(p, "mergedAt"), "closedAt": text(p, "closedAt")} for p in found]
    held = engine().closed_hold(pulls, number, [], (), ())
    if held is None:
        if more:
            raise more
        return "no", None, None
    if held["at"]:
        for one in nodes(node, "events")[0]:
            if text(one, "__typename") != "LabeledEvent" or text(one, "label", "name") != ACCEPTED or (text(one, "createdAt") or "") <= held["at"]:
                continue
            who = account(one, "actor") or {}
            if who.get("__typename") == "User" and decides(node, around, who["login"], "accepted"):
                return "no", None, None
        if answered(node, around, held["at"]):
            return "no", None, None
    return "yes", {"item": held["pr"]}, held["at"]


def fact_dependabot(node, around):
    number = dependabots(node)
    if number is None:
        return "no", None, None
    pull = other(around, number)
    if "merged" not in pull:
        raise Unread(f"#{number} is no pull request")
    if flag(pull, "merged"):
        return "yes", {"now": "merged", "item": number}, text(pull, "closedAt")
    group = lambda one: engine().dependabot_group_key(engine().dependabot_issue_branch(text(one, "body")))  # noqa: E731
    mine = number_at(node, "number")
    if group(node):
        if at(around, "lane") is None:
            raise Unread("the lane's other issues were not read")
        older = [n for n in (number_at(one, "number") for one in every(around, "lane") if dependabots(one) and group(one) == group(node)) if n < mine]
        if older:
            return "yes", {"now": "duplicate", "item": min(older)}, None
    return "yes", {"now": "closed" if flag(pull, "closed") else "open", "item": number}, None


def fact_sync(node, around):
    author = account(node, "author")
    return yes_no(is_bot(author) and engine().sync_branch({"isCrossRepository": flag(node, "isCrossRepository"), "author": author, "headRefName": text(node, "headRefName")},
                                                          at(around, "policy")))


def fact_names_issue(node, around):
    number = issue_of(node, around["repo"])
    return yes_no(number is not None, number)


def fact_issue_accepted(node, around):
    number = issue_of(node, around["repo"])
    if number is None:
        return "no", {"item": None, "why": "it names no issue"}, None
    if not isinstance(number, int):
        raise Unread(f"{number} is another repository's: who accepted it is not read here")
    issue = other(around, number)
    if "merged" in issue:
        raise Unread(f"#{number} is no issue")
    if flag(issue, "closed"):
        return "no", {"item": number, "why": "closed"}, text(issue, "closedAt")
    state, how, since = fact_accepted_by_decider(issue, around)
    if state != "yes":
        return state, {"item": number, "why": "who accepted it does not decide here" if how and state == "no" else "not accepted"}, since
    return "yes", {"item": number, "waited": engine().asks_accepted(board(node).get("waits"))}, since


def fact_criteria(node, around):
    done, total = engine().progress(text(node, "body") or "")
    return "yes" if total and done == total else "no", {"done": done, "total": total}, None


def counts(node, around):
    """(the runs that count and their cap, the fix rounds and theirs, the
    rounds for a drop and theirs, the board), from the board and the policy."""
    state, policy, eng = board(node), at(around, "policy"), engine()
    whole = lambda n: n if isinstance(n, int) and not isinstance(n, bool) else 0  # noqa: E731
    return ((eng.run_numbers(state)[1], eng.runs_cap(policy.get("autopilot-runs", 5), state)), (whole(state.get("rounds")), int(policy.get("autopilot-rounds", 3))),
            (whole(state.get("queue_rounds")), int(policy.get("autopilot-queue-rounds", 2))), state)


def left(on, done, cap):
    return "yes" if on else "no", {"done": done, "cap": cap}, None


def fact_runs(node, around):
    done, cap = counts(node, around)[0]
    return left(done < cap, done, cap)


def fact_rounds(node, around):
    _, (done, cap), _, state = counts(node, around)
    return left(engine().rounds_left(state, cap), done, cap)


def fact_drop_rounds(node, around):
    """A drop's round counts apart, then as a fix round (#1736)."""
    (runs, most), (_, rounds), (done, cap), state = counts(node, around)
    return left(engine().queue_round(state, rounds, cap, runs, most) is not None, done, cap)


def fact_failure(node, around):
    red, more = own_red(node)
    if not red:
        if more:
            raise more
        return "no", None, None
    state, head = board(node), text(node, "headRefOid")
    aged = iso(epoch(at(around, "now")) - RUN_AGAIN_DAYS * 86400)
    refused = state.get("rerun_too_old") if isinstance(state.get("rerun_too_old"), dict) else {}
    refused = (refused.get("checks") or []) if refused.get("head") == head else []
    limited = (state.get("api_limit_checks") or []) if state.get("api_limit_head") == head else []
    setup = (state.get("setup_stop") and state.get("setup_stop_head") == head) or state.get("limit_rerun_head") == head

    def cause(one):
        if (one["created"] and one["created"] <= aged) or one["name"] in refused:
            return "old"
        if one["name"] in limited:
            return "limit"
        if setup and one["name"].startswith(engine().TEST_FIRST_JOB):
            return "setup"
        if stopped(one) or any(stopped(c) and c["run"] == one["run"] and c["ended"] and one["begun"] and c["ended"] <= one["begun"] for c in red if one["run"]):
            # Itself, or a job that gathers others and began once one of its
            # run had been cancelled (#1448).
            return "cancelled"
        return "own"
    why = min(map(cause, red), key=CAUSES.index)
    # With checks left unread, `own` stands: its round gives a new head, where
    # a check too old to run again is no more. The rest is told from them all.
    if more and why not in CAUSES[:2]:
        raise more
    value = {"why": why, "checks": sorted({one["name"] for one in red})}
    if why == "limit":
        reset = state.get("api_limit_reset")
        if isinstance(reset, bool) or not re.fullmatch(r"[0-9]{1,12}", str(reset or "")) or not int(reset):
            raise Unread("the rate limit on its board has no reset")
        value["reset"] = iso(reset)
    return "yes", value, max([one["ended"] for one in red if one["ended"]], default=None)


def stopped(one):
    return str(one["how"] or "").lower() in (*engine().CANCELLED_CONCLUSIONS, "stale")


def fact_main_red(node, around):
    red, more = own_red(node)
    if not red:
        if more:
            raise more
        return "no", None, None
    main, short_of = at(around, "main")
    there = [main.get(one["key"]) for one in red]
    if "green" in there or (None in there and not short_of):
        return "no", None, None
    if more or None in there:
        raise more or short_of
    names = sorted({one["name"] for one in red})
    return "pending" if "runs" in there else "yes", names, None


def fact_verdict(node, around):
    """What the engine's merge verdict says at the head: dilux-gate's own
    check, never a namesake's."""
    name, app = gate()
    rollup = rollup_of(node)
    found, more = ([], None) if rollup is None else nodes(rollup, "contexts")
    checks = [check_of(one) for one in found]
    mine = [one for one in checks if name and one["name"] == name and one["app"] == app]
    if not mine:
        if more and name:
            raise more
        return "yes", "none", None
    last = max(mine, key=lambda one: one["begun"] or "")
    others = [one for one in checks if one not in mine]
    if not last["done"]:
        if any(not one["done"] for one in others):
            return "yes", "it runs, and so do other checks", None
        if more:
            raise more
        return "pending", None, last["begun"]
    if not last["red"]:
        return "yes", None, last["ended"]
    state = board(node)
    kind = engine().fixable_refusal(state.get("verdict_refused_why")) if state.get("verdict_refused_head") == text(node, "headRefOid") else ""
    if kind:
        return "no", {"why": "fixable", "kind": kind}, last["ended"]
    if any((one["ended"] or "") > (last["ended"] or "") for one in others if judged(one["name"]) == "others"):
        return "no", {"why": "old"}, last["ended"]
    if more:
        raise more
    return "no", {"why": "person"}, last["ended"]


def fact_judged(node, around):
    """Whether the review at the head judged all there is now."""
    record, comment, cut = record_at(node)
    if record is None or cut:
        more = nodes(node, "comments")[1]
        if record is None and more:
            raise Unread(f"the review's verdict was not found: {more}")
        return "pending", None, head_of(node)[1]
    eng, head, since = engine(), text(node, "headRefOid"), text(comment, "updatedAt")
    if range_asked(node):
        commit = at(at(around, "commits"), head)
        changed, parents = number_at(commit, "changedFilesIfAvailable"), number_at(commit, "parents", "totalCount")
        if changed is None or parents is None:
            raise Unread("what its head commit changes could not be read")
        if eng.empty_range_verdict(board(node), record, {"parents": [None] * parents, "files": [None] * changed}, head):
            return "no", "range", since
    done, total = eng.progress(text(node, "body") or "")
    if record.get("criteria") == [] and total and done == total:
        return "no", "criteria", since
    # Written at this head, so after its commit.
    said, more = after(node, head_of(node)[1] or "")
    seconds = [json_of(raw) for one in said if is_bot(account(one, "author")) and (text(one, "body") or "").startswith(eng.SECOND_MARK)
               for raw in eng.SECOND_RECORD.findall(text(one, "body"))]
    seconds = [one for one in seconds if isinstance(one, dict) and one.get("sha") == head]
    if seconds and all(eng.second_unanswered(one) for one in seconds):
        return "no", "second", since
    number = issue_of(node, around["repo"])
    if isinstance(number, int):
        seal = at(other(around, number), "seals")["spec"] or {}
        if since and str(seal.get("at") or "") > since:
            return "no", "spec", seal["at"]
    if more:
        raise Unread(f"whether a second review answered could not be told: {more}")
    return "yes", None, since


def json_of(raw):
    try:
        return json.loads(raw)
    except ValueError:
        return None


Fact = collections.namedtuple("Fact", "of says read")
BOTH, ISSUES, PULLS = (ISSUE, PULL), (ISSUE,), (PULL,)

FACTS = collections.OrderedDict((
    ("open", Fact(BOTH, "it is open; else `closed` or `merged`", fact_open)),
    ("board", Fact(BOTH, "its board can be read (`intact`, or `none` yet); no: it was edited by hand", fact_board)),
    ("needs_human", Fact(BOTH, "a person has it (`needs-human`); value: who added the label", labelled(NEEDS_HUMAN))),
    ("stop_over", Fact(BOTH, "the engine's own `needs-human` no longer stands; value: `older` (a rule or a set-up of an engine older than the one in force stopped it), `limit` (GitHub's API limit did), `setup` (a \"Test first\" that could not run) or `answered` (by somebody who decides, since); no: a person's label, a stop that stands, or no label", fact_stop_over)),
    ("claimed", Fact(BOTH, "a person claimed it (`claimed`); value: who added the label", labelled(CLAIMED))),
    ("asked", Fact(BOTH, "the autopilot asked a question on it and waits for the answer", fact_asked)),
    ("model_limited", Fact(BOTH, "a job of it waits for the model's usage limit; value: the reset, the job, its run", fact_model_limited)),
    ("rate_limited", Fact(BOTH, "a job of it waits for GitHub's API rate limit; value: the reset, the job", fact_rate_limited)),
    ("infra_failed", Fact(BOTH, "its last run failed for the infrastructure, not for the work; value: the run, how", fact_infra_failed)),
    ("round_running", Fact(BOTH, "a round of the autopilot works on it; value: its run", fact_round_running)),
    ("accepted", Fact(ISSUES, "it is accepted; value: how (person, own-bug, lane, label) and by whom; pending: its lane did not answer yet", fact_accepted)),
    ("accepted_by_decider", Fact(ISSUES, "who accepted it decides here (who-decides), or a lane did by policy", fact_accepted_by_decider)),
    ("prd_sealed", Fact(ISSUES, "its PRD is the one sealed (`match`, `changed`, `unsealed`); pending: accepted, its seal not written yet", fact_prd_sealed)),
    ("complete", Fact(ISSUES, "it is not labelled `incomplete`; no: `waiting`, or `answered` since by somebody who decides", fact_complete)),
    ("spec", Fact(ISSUES, "its Spec is there; value: against its seal (`match`, `changed`, `unsealed`)", fact_spec)),
    ("held", Fact(ISSUES, "a person holds it with no claim: kept for a newcomer, assigned, or their pull request; value: why, by whom", fact_held)),
    ("blocked", Fact(ISSUES, "an issue it depends on is open, or was closed as not planned; value: which", fact_blocked)),
    ("parts_open", Fact(ISSUES, "a sub-issue of it is open; value: which", fact_parts_open)),
    ("split", Fact(ISSUES, "the engine split it into parts; value: `open`, or `done` once every part merged or was dropped", fact_split)),
    ("core", Fact(ISSUES, "it waits for the engine's core, and the item its board names still holds it; value: which", fact_core)),
    ("dependabot", Fact(ISSUES, "a lane's issue for a pull request of Dependabot's; value: `now`, which is `open`, `closed` or `merged`, or `duplicate` when an older issue is for the same group, and which item", fact_dependabot)),
    ("pull_request", Fact(ISSUES, "an open pull request closes it; value: which, the autopilot's or not, a draft or not", fact_pull_request)),
    ("named_by", Fact(ISSUES, "a pull request of the autopilot's that GitHub did not link names it; value: `now` (`open` or `merged`), and which", fact_named_by)),
    ("closed_by_person", Fact(ISSUES, "the autopilot's pull request was closed unmerged, and nobody who decides accepted or answered since; value: which", fact_closed_by_person)),
    ("continue_asked", Fact(ISSUES, "the autopilot was asked to go on (`autopilot:continue`); value: by whom", labelled(CONTINUE))),
    ("autopilots", Fact(PULLS, "it is the autopilot's own", fact_autopilots)),
    ("sync", Fact(PULLS, "it is a run's of the organisation's sync", fact_sync)),
    ("draft", Fact(PULLS, "it is a draft; since: its head", fact_draft)),
    ("fork", Fact(PULLS, "its branch is in a fork", fact_fork)),
    ("closes", Fact(PULLS, "it closes an issue; value: which", fact_closes)),
    ("names_issue", Fact(PULLS, "which one issue it is for: GitHub's link, else the one its body and its branch both name", fact_names_issue)),
    ("issue_accepted", Fact(PULLS, "that issue is open, and accepted by somebody who decides; value: which, and `waited` when its board asked for that acceptance; no: why", fact_issue_accepted)),
    ("criteria", Fact(PULLS, "every box of its description is ticked; value: how many are, of how many", fact_criteria)),
    ("runs", Fact(PULLS, "a run of the autopilot is left; value: those done and the cap", fact_runs)),
    ("rounds", Fact(PULLS, "a fix round is left; value: those done and the cap", fact_rounds)),
    ("drop_rounds", Fact(PULLS, "a round for a drop of the merge queue is left; value: those done and the cap", fact_drop_rounds)),
    ("head", Fact(PULLS, "its head commit; value: the SHA", fact_head)),
    ("merge_state", Fact(PULLS, "nothing on its base stops it: neither a conflict nor being behind; value: GitHub's word", fact_merge_state)),
    ("checks_finished", Fact(PULLS, "every check at its head finished; value: those that run", fact_checks_finished)),
    ("checks_green", Fact(PULLS, "every check at its head passed; value: those that failed, or that run", fact_checks_green)),
    ("failure", Fact(PULLS, "a check of its own is red; value: why (`old`, its run too old to run again; `own`; `limit`, GitHub's, with the reset; `setup`; `cancelled`) and which", fact_failure)),
    ("main_red", Fact(PULLS, "every red check of its own is red at the default branch's head too, in that branch's own runs; pending: one still runs there", fact_main_red)),
    ("verdict", Fact(PULLS, "the engine's merge verdict at its head refuses nothing; no: why (`fixable` by a round, `old` when another check ended after it, `person`); pending: it alone has not ended", fact_verdict)),
    ("required_started", Fact(PULLS, "every check and workflow its base requires has a run at its head; pending: one has none; no: GitHub could not start one", fact_required_started)),
    ("review", Fact(PULLS, "the review's verdict at its head does not block; value: its risk and complexity; pending: none there yet", fact_review)),
    ("judged", Fact(PULLS, "the review at its head judged all there is now; no: `range` (an empty one), `criteria` (none), `second` (no answer of the second review), `spec` (sealed since); pending: no review there yet", fact_judged)),
    ("decision", Fact(PULLS, "the merge decision at its head: yes merges it, no leaves it to a person or failed; pending: none there yet, or it waits", fact_decision)),
    ("queued", Fact(PULLS, "it is in the merge queue", fact_queued)),
    ("dropped", Fact(PULLS, "the merge queue dropped it and its head did not move since; value: the reason, by whom, whose check failed (`own`, `other`, null when the engine has not read it), and whether the round asked for it was lost (`untaken`)", fact_dropped)),
))


def said(state, value, since, now):
    return {"state": state, "value": value, "at": now, "since": since}


def facts_of(node, kind, around, now):
    """The facts of one item: exactly those of its KIND (all of FACTS when it
    could not be told). NODE an Unread: all of them unknown, with why."""
    now, out = stamp(now), {}
    for name, fact in FACTS.items():
        if kind is not None and kind not in fact.of:
            continue
        try:
            if isinstance(node, Unread):
                raise node
            state, value, since = fact.read(node, around)
        except Unread as why:
            state, value, since = "unknown", short(why, 300), None
        except STRANGE as err:
            state, value, since = "unknown", f"it could not be parsed ({type(err).__name__})", None
        out[name] = said(state, value, since, now)
    return out


# --- the reader -----------------------------------------------------------------------------------

def owner_name(repo):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+", str(repo or "")):
        raise Unread(f"`{short(repo, 80)}` is no repository")
    owner, _, name = repo.partition("/")
    return {"owner": owner, "name": name}


def put_seals(node, read):
    if isinstance(node, dict):
        try:
            node["seals"] = seals_of(read())
        except Unread as why:
            node["seals"] = why
        except STRANGE:
            node["seals"] = Unread("its seals could not be parsed")


def read_item(repo, number, gh, now):
    """The facts of one item, for 1 point, and 1 more when it names another.
    What lies between the first and the last 100 of a long list of its own is
    not read, and what needs it is unknown. Of the default branch's checks it
    is, in the query for what the item names, where a red check of the item's
    asks for them (main_short)."""
    kind, node, around = None, None, {}
    try:
        data = ask(gh, ITEM, {**owner_name(repo), "number": int(number), "receipts": f"{receipts.BRANCH}:issues/{int(number)}"})
        node = at(data, "repository", "item")
        if node is None:
            raise Unread(f"GitHub gave no item {int(number)}")
        kind = {"Issue": ISSUE, "PullRequest": PULL}.get(text(node, "__typename"))
        around = around_of(data["repository"], repo, now)
        put_seals(node, lambda: at(data, "repository", "receipts"))
        closing_pulls(node, repo)
        prepared(node, kind)
        mine = {int(number): (kind, node)}
        around.update(fill(gh, repo, {}, named_by_items(mine, repo, True), main_short(data["repository"], mine)))
        around["main"] = tried(lambda: main_checks(data["repository"]))
        around["others"][int(number)] = node
    except Unread as why:
        node = why
    return facts_of(node, kind, around, now)


def read_list(gh, repo, kind, sizes, around):
    """({number: node}, the first page's repository) of every open item of
    KIND. A page GitHub does not answer is asked for in smaller ones."""
    found, after, first, sizes = {}, None, None, list(sizes)
    while len(found) < ITEMS_CAP:
        try:
            data = ask(gh, list_query(kind, around and first is None), {**owner_name(repo), "first": sizes[0], "after": after})
        except Limited:
            raise
        except Unread:
            if len(sizes) == 1:
                raise
            sizes.pop(0)
            continue
        repository = at(data, "repository")
        numbers = [number_at(n, "number") for n in every(repository, "numbers")]
        items = table(repository, "items")
        entries, page = typed(list)(items, "nodes"), table(items, "pageInfo")
        if entries is None or len(numbers) != len(entries) or None in numbers:
            raise Unread("which items a page holds could not be told")
        for i, number in enumerate(numbers):
            node = entries[i]
            found[number] = node if node is not None else Unread("GitHub gave the item empty")
        first = repository if first is None else first
        if not flag(page, "hasNextPage"):
            return found, first
        if not numbers or text(page, "endCursor") in (None, after):
            break
        after = page["endCursor"]
    raise Unread(f"the {kind}s could not all be listed")


def read_repository(repo, gh, now):
    """{number: facts} of every open issue and pull request. Raises Unread
    when the lists themselves cannot be read."""
    pulls, _ = read_list(gh, repo, PULL, PULLS_A_PAGE, False)
    issues, first = read_list(gh, repo, ISSUE, ISSUES_A_PAGE, True)
    around = around_of(first, repo, now)
    sealed = {}
    if issues:
        # Folders of the `receipts` branch, no list GitHub counts: 1 point.
        asked = "\n".join(f"i{int(n)}: " + RECEIPT % json.dumps(f"{receipts.BRANCH}:issues/{int(n)}") for n in issues)
        try:
            sealed = table(ask(gh, WHERE % ("", asked), owner_name(repo)), "repository")
        except Unread as why:
            sealed = why
    for number, node in issues.items():
        put_seals(node, lambda: at(sealed, f"i{number}"))
        closing_pulls(node, repo, pulls)
    if isinstance(sealed, Limited):
        # Nothing more is asked: what was left short stays unknown.
        gh = spent
    items = {**{n: (ISSUE, prepared(node, ISSUE)) for n, node in issues.items()}, **{n: (PULL, prepared(node, PULL)) for n, node in pulls.items()}}
    named = named_by_items(items, repo, False)
    around.update(fill(gh, repo, items, named, main_short(first, items)))
    around["main"] = tried(lambda: main_checks(first))
    # A board or a record found only now, among the comments read after the
    # first page, may name one more.
    late = named_by_items(items, repo, False)
    late.numbers, late.commits = late.numbers - named.numbers, late.commits - named.commits
    if late.asked():
        for what, found in fill(gh, repo, {}, late).items():
            if found:
                around[what].update(found)
    around["others"].update({n: node for n, (_, node) in items.items()})
    around["lane"] = {"nodes": lane_of(issues)}
    return {n: facts_of(node, kind, around, now) for n, (kind, node) in sorted(items.items())}


def spent(args, input=None):
    """`gh` once GitHub's rate limit answered."""
    raise RuntimeError("API rate limit exceeded")


def lane_of(issues):
    """The issues of the lane among ISSUES; one that could not be told stays
    in the list as what was not read."""
    out = []
    for _, node in sorted(issues.items()):
        try:
            if LANE_LABEL in names_of(node):
                out.append(node)
        except (Unread, *STRANGE) as why:
            out.append(why if isinstance(why, Unread) else Unread("an issue's labels could not be parsed"))
    return out


def read_head(repo, number, gh):
    """The SHA of a pull request's head now, None when it cannot be read: what
    a step checks again right before it acts."""
    try:
        head = at(ask(gh, HEAD, {**owner_name(repo), "number": int(number)}), "repository", "pullRequest", "headRefOid")
    except Unread:
        return None
    return head if re.fullmatch(r"[0-9a-f]{40}", str(head or "")) else None


def read_job_log(repo, job, gh):
    """The log of the job of the id JOB, whole, by GitHub's REST API, which
    alone gives it: what the release watch (release-lane.py) decides from,
    of no item. What `gh` raises is its caller's to take; the log may be a
    private repository's, and is never printed."""
    return gh(["api", "--allow-escape-sequences", f"repos/{repo}/actions/jobs/{int(job)}/logs"])


# --- the longest times ------------------------------------------------------------------------------

def waits(path=WAITS):
    """policy/waits.yml: {"default": minutes, "facts": {name: minutes, `none`
    or {"after-reset": minutes}}, "tried": {name: minutes}, "unread": {name:
    minutes}}: `tried` is what a step tried for that fact gets, and `unread`
    how long the fact is waited for while it could not be told, each where it
    is not the fact's own time. ValueError on one it does not know."""
    def minutes(value):
        return isinstance(value, int) and not isinstance(value, bool) and value > 0
    if not os.path.exists(path):
        raise ValueError(f"{path} is not there")
    conf = policy.load_yaml(path)
    if isinstance(conf, dict):
        conf = {"tried": {}, "unread": {}, **conf}
    if not isinstance(conf, dict) or set(conf) != {"default", "facts", "tried", "unread"} or not minutes(conf["default"]) or not all(isinstance(conf[k], dict) for k in ("facts", "tried", "unread")):
        raise ValueError(f"{path}: `default` (minutes), `facts`, `tried` and `unread` are what it holds")
    for key in ("tried", "unread"):
        for name, value in conf[key].items():
            if name not in FACTS or not minutes(value):
                raise ValueError(f"{path}: {key}: {name}: {value!r}: a fact and its minutes are what it holds")
    for name, value in conf["facts"].items():
        if name not in FACTS:
            raise ValueError(f"{path}: {name} is no fact")
        if not (minutes(value) or value == "none" or (isinstance(value, dict) and set(value) == {"after-reset"} and minutes(value["after-reset"]))):
            raise ValueError(f"{path}: {name}: {value!r} is neither minutes, `none` nor `after-reset: <minutes>`")
    return conf


# --- the command ----------------------------------------------------------------------------------

def run_gh(args, input=None):
    """`gh ARGS`: what it printed. GitHub's answer with errors in it makes gh
    fail and is printed all the same: the errors are read from it."""
    out = subprocess.run(["gh", *args], input=input, capture_output=True, text=True, timeout=300)
    if out.returncode != 0 and not out.stdout.lstrip().startswith("{"):
        raise RuntimeError(short(out.stderr) or f"gh ended with {out.returncode}")
    return out.stdout


def read_command(repo, number, gh, now):
    """(exit code, what to print) of `read`."""
    try:
        found = read_item(repo, number, gh, now) if number else read_repository(repo, gh, now)
    except Unread as why:
        return 1, f"nothing could be read: {short(why)}"
    if number and all(f["state"] == "unknown" for f in found.values()):
        return 1, f"nothing could be read: {found['open']['value']}"
    return 0, json.dumps(found, indent=2, ensure_ascii=False)


def self_test():
    failed = []

    def check(what, got, want):
        print(("ok   " if got == want else "FAIL ") + what)
        if got != want:
            failed.append(what)
            print(f"     got  {got!r}\n     want {want!r}")
    check("two windows of one list, whole, overlapping and short",
          [(joined(*w)["nodes"], bool(joined(*w)["unread"])) for w in (([1, 2], [1, 2], 2), ([1, 2], [2, 3], 3), ([1, 2], [3, 4], 4), ([1, 2], [8, 9], 9))],
          [([1, 2], False), ([1, 2, 3], False), ([1, 2, 3, 4], False), ([1, 2, 8, 9], True)])

    def got(node, *path):
        try:
            return at(node, *path)
        except Unread as why:
            return f"unread: {why}"
    answer = marked({"data": {"a": {"b": None, "c": None, "d": [{"e": None}]}},
                     "errors": [{"message": "no", "path": ["a", "b"]}, {"message": "gone", "path": ["a", "d", 0, "e", "f"]}]})
    check("a refused null is told from an empty one, whatever GitHub emptied for it",
          [got(answer, "a", "b"), got(answer, "a", "c"), got(answer, "a", "c", "x"), got(answer, "a", "d", 0, "e"), got(answer, "a", "z")],
          ["unread: GitHub gave none: no", None, None, "unread: GitHub gave none: gone", "unread: GitHub's answer has no `z`"])

    def raised(answer):
        try:
            return marked(answer)
        except Unread as why:
            return type(why).__name__
    check("an answer with no data, an error of the whole, a rate limit",
          [raised(a) for a in ({"data": None}, {"data": {}, "errors": [{"message": "x"}]}, {"errors": [{"type": "RATE_LIMITED"}]})], ["Unread", "Unread", "Limited"])
    now = "2026-01-02T03:04:05Z"
    for name, kind in ((ISSUE, ISSUE), (PULL, PULL)):
        all_of = facts_of(Unread("GitHub did not answer"), kind, {}, now)
        check(f"an unread {name}: every fact of its kind is unknown, none a no",
              (sorted(all_of), {json.dumps(f) for f in all_of.values()}),
              (sorted(n for n, f in FACTS.items() if kind in f.of), {json.dumps(said("unknown", "GitHub did not answer", None, now))}))
    check("an empty answer: nothing is a yes or a no",
          {f["state"] for kind in (ISSUE, PULL) for f in facts_of({}, kind, {}, now).values()}, {"unknown"})
    user = {"__typename": "User", "login": org.APP}
    check("a board is the App's own comment, never its namesake's",
          [is_bot(a) for a in ({"__typename": "Bot", "login": org.APP}, user, None)], [True, False, False])
    check("the time, as the facts say it", [stamp(datetime.datetime(2026, 1, 2, 3, 4, 5)), stamp(now)], [now, now])
    check("policy/waits.yml is one it knows", isinstance(waits()["default"], int), True)
    check("a repository's name goes to GitHub only when it is one", raised_by(owner_name, "a/b c"), "Unread")

    def nothing(args, input=None):
        raise RuntimeError("HTTP 502")
    check("nothing read: exit 1, for an item and for a repository",
          [read_command("o/r", n, nothing, now)[0] for n in ("3", "")] + [read_head("o/r", 3, nothing)], [1, 1, None])
    check("a job's log is asked for by its id, and given as it is",
          read_job_log("o/r", 7, lambda args: " ".join(args)), "api --allow-escape-sequences repos/o/r/actions/jobs/7/logs")
    print("facts self-test:", "FAIL" if failed else "ok")
    return 1 if failed else 0


def raised_by(call, *args):
    try:
        call(*args)
    except Unread as why:
        return type(why).__name__
    return ""


def main(argv):
    if argv == ["--test"]:
        return self_test()
    if len(argv) in (2, 3) and argv[0] == "read" and (len(argv) == 2 or re.fullmatch(r"[0-9]{1,9}", argv[2])):
        code, text = read_command(argv[1], argv[2] if len(argv) == 3 else "", run_gh, datetime.datetime.now(datetime.timezone.utc))
        print(text, file=sys.stderr if code else sys.stdout)
        return code
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
