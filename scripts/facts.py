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
  waits(path) -> dict                                 policy/waits.yml

`gh(args, input=None)` runs `gh` with the list ARGS and gives what it printed,
raising RuntimeError when it gave nothing; `now` is the time, a datetime or
ISO text. A repository with a list of items that cannot be read raises Unread:
an item nobody knows of cannot be said `unknown`.

What it costs, in GraphQL points (GitHub counts the requests each list needs,
over 100): one for an item; for a repository, up to 25 pull requests and 50
issues a page, one query for each page of a kind, one for the seals and one
for what a first page left short (checks past 100, a board that is not among
the first or the last comments): 11 at most for 25 pull requests and 50
issues (tests/workflows/test_facts_budget_repository.py). A page GitHub does
not answer is asked for again in smaller ones, and a rate limit ends the read.

Environment: GH_TOKEN, for `read` alone.
"""
import collections
import datetime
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
GREEN = ("SUCCESS", "NEUTRAL", "SKIPPED")
STARTUP_FAILURE = "STARTUP_FAILURE"
REVIEW_MARK = "<!-- dx-review -->"
REVIEW_RECORD = re.compile(r"<!-- dx-review-record (.*?) -->", re.S)
# The board's keys that name the head a merge decision ended at, and how it
# ended, where a board older than `decision_head` has no other.
DECIDED_AT = (("decision_head", None), ("person_merges_head", "person"), ("merge_failed_head", "failed"),
              ("merge_held_head", "wait"), ("check_wait_head", "wait"))
DECISIONS = {"merge": "yes", "person": "no", "failed": "no", "wait": "pending", "elsewhere": "pending"}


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

COMMENT = "nodes { author { __typename login } body updatedAt }"
CHECKS = ("pageInfo { hasNextPage endCursor } nodes { __typename ... on CheckRun { name status conclusion startedAt completedAt } "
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
CLOSING = "number createdAt isDraft author { __typename login } repository { nameWithOwner }"
OF_ISSUE = SHARED + """
  body
  assignees(first: 20) { pageInfo { hasNextPage } nodes { login } }
  closedByPullRequestsReferences(first: 10, includeClosedPrs: false) { pageInfo { hasNextPage } nodes { """ + CLOSING + """ %(closing)s } }
  blockedBy(first: 50) { pageInfo { hasNextPage } nodes { number closed stateReason repository { nameWithOwner } } }
  subIssues(first: 100) { pageInfo { hasNextPage } nodes { number closed repository { nameWithOwner } } }
  parent { number repository { nameWithOwner } }"""
FILES = "files(first: 100) { pageInfo { hasNextPage } nodes { path } }"
CLOSING_LISTS = "labels(first: 100) { pageInfo { hasNextPage } nodes { name } } " + FILES
OF_PULL = SHARED + """
  isDraft merged isCrossRepository headRefOid mergeStateStatus isInMergeQueue mergeQueueEntry { enqueuedAt }
  """ + FILES + """
  closingIssuesReferences(first: 20) { pageInfo { hasNextPage } nodes { number repository { nameWithOwner } } }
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
AROUND = "collaborators(first: 100) { pageInfo { hasNextPage } edges { permission node { login } } }\n" + OWNERS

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
    the review's verdict at its head, may be among those not read, and
    `contexts` when its head has more checks than were read."""
    out = []
    try:
        if nodes(node, "comments")[1] and (board_text(node) is None or (kind == PULL and record_at(node)[0] is None)):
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


def fill(gh, repo, items):
    """Reads what the first pages left short, in one query for all of them,
    again while something is. ITEMS: {number: (kind, node)}. What cannot be
    read stays unread, with why."""
    more = {}
    for number, (kind, node) in items.items():
        for what in shortfall(node, kind):
            conn = node["comments"] if what == "comments" else rollup_of(node)["contexts"]
            try:
                cursor, total = text(conn, "pageInfo", "endCursor"), number_at(conn, "totalCount")
            except Unread:
                continue
            if cursor and total:
                more[(number, what)] = {"conn": conn, "cursor": cursor, "node": node, "got": [], "left": total - len(conn["nodes"])}
    for _ in range(REST_ROUNDS):
        if not more:
            return
        asked, variables, types = [], {}, ""
        for (number, what), one in more.items():
            key = f"{what}{int(number)}"
            variables[key], types = one["cursor"], types + f", ${key}: String"
            page = f"(first: 100, after: ${key})"
            if what == "comments":
                asked.append(f"{key}: issueOrPullRequest(number: {int(number)}) {{ ... on Issue {{ comments{page} {{ pageInfo {{ hasNextPage endCursor }} {COMMENT} }} }} "
                             f"... on PullRequest {{ comments{page} {{ pageInfo {{ hasNextPage endCursor }} {COMMENT} }} }} }}")
            else:
                asked.append(f"{key}: pullRequest(number: {int(number)}) {{ commits(last: 1) {{ nodes {{ commit {{ oid statusCheckRollup {{ contexts{page} {{ {CHECKS} }} }} }} }} }} }}")
        owner, _, name = repo.partition("/")
        try:
            data = ask(gh, WHERE % (types, "\n".join(asked)), {"owner": owner, "name": name, **variables})
        except Unread as why:
            for one in more.values():
                one["conn"]["unread"] = why
            return
        for (number, what), one in list(more.items()):
            conn = one["conn"]
            try:
                got = at(data, "repository", f"{what}{number}")
                if what == "contexts":
                    commit = at(got, "commits", "nodes", 0, "commit")
                    if at(commit, "oid") != at(one["node"], "headRefOid"):
                        raise Unread("its head moved while its checks were read")
                    got = at(commit, "statusCheckRollup")
                page = nodes(got, what)[0]
                info = at(got, what, "pageInfo") or {}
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


def around_of(repository, repo):
    """What every fact of REPO may need beside the item: who decides there,
    its CODEOWNERS and its collaborators, each Unread when it was not read."""
    def tried(read):
        try:
            return read()
        except Unread as why:
            return why
        except STRANGE:
            return Unread("it could not be parsed")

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
    return {"repo": repo, "value": who_decides(repo), "owners": tried(owners), "roles": tried(roles), "test identity": tried(lambda: test_identity(repo))}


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
    value, owners, files, more, acceptor = at(around, "value"), None, [], None, ""
    if value == "codeowners":
        owners = at(around, "owners")
        if owners is not None:
            files, more = touched(node)
    elif value == "acceptor":
        acceptor = str((at(node, "seals")["prd"] or {}).get("accepted_by") or "")
        acceptor = "" if acceptor.startswith("policy") and " " in acceptor else acceptor
    if who.lower() == at(around, "test identity").lower():
        return "no", {"how": how, "by": who}, since
    roles, cut = at(around, "roles")
    role = roles.get(who.lower())
    if role is None and cut:
        raise Unread(f"@{who}'s permission was not among those read")
    said = deciders.decide(value, "accepted", who, role or "none", owners, files, acceptor)
    if not said["ok"] and more and role in deciders.WRITE:
        raise more
    return "yes" if said["ok"] else "no", {"how": how, "by": who}, since


def touched(node):
    """(the files the issue's change touches, why there are more or None), as
    deciders.py counts them: its open pull request's when the autopilot
    opened it, else its Spec's while the Spec's seal covers it."""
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
    return yes_no(flag(node, "isDraft"))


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
    return "yes", {"reason": short(text(events[-1], "reason"), 80) or None, "by": (account(events[-1], "actor") or {}).get("login")}, text(events[-1], "createdAt")


Fact = collections.namedtuple("Fact", "of says read")
BOTH, ISSUES, PULLS = (ISSUE, PULL), (ISSUE,), (PULL,)

FACTS = collections.OrderedDict((
    ("open", Fact(BOTH, "it is open; else `closed` or `merged`", fact_open)),
    ("board", Fact(BOTH, "its board can be read (`intact`, or `none` yet); no: it was edited by hand", fact_board)),
    ("needs_human", Fact(BOTH, "a person has it (`needs-human`); value: who added the label", labelled(NEEDS_HUMAN))),
    ("claimed", Fact(BOTH, "a person claimed it (`claimed`); value: who added the label", labelled(CLAIMED))),
    ("asked", Fact(BOTH, "the autopilot asked a question on it and waits for the answer", fact_asked)),
    ("model_limited", Fact(BOTH, "a job of it waits for the model's usage limit; value: the reset, the job, its run", fact_model_limited)),
    ("rate_limited", Fact(BOTH, "a job of it waits for GitHub's API rate limit; value: the reset, the job", fact_rate_limited)),
    ("infra_failed", Fact(BOTH, "its last run failed for the infrastructure, not for the work; value: the run, how", fact_infra_failed)),
    ("round_running", Fact(BOTH, "a round of the autopilot works on it; value: its run", fact_round_running)),
    ("accepted", Fact(ISSUES, "it is accepted; value: how (person, own-bug, lane, label) and by whom; pending: its lane did not answer yet", fact_accepted)),
    ("accepted_by_decider", Fact(ISSUES, "who accepted it decides here (who-decides), or a lane did by policy", fact_accepted_by_decider)),
    ("prd_sealed", Fact(ISSUES, "its PRD is the one sealed (`match`, `changed`, `unsealed`); pending: accepted, its seal not written yet", fact_prd_sealed)),
    ("spec", Fact(ISSUES, "its Spec is there; value: against its seal (`match`, `changed`, `unsealed`)", fact_spec)),
    ("held", Fact(ISSUES, "a person holds it with no claim: kept for a newcomer, assigned, or their pull request; value: why, by whom", fact_held)),
    ("blocked", Fact(ISSUES, "an issue it depends on is open, or was closed as not planned; value: which", fact_blocked)),
    ("parts_open", Fact(ISSUES, "a sub-issue of it is open; value: which", fact_parts_open)),
    ("pull_request", Fact(ISSUES, "an open pull request closes it; value: which, the autopilot's or not, a draft or not", fact_pull_request)),
    ("continue_asked", Fact(ISSUES, "the autopilot was asked to go on (`autopilot:continue`); value: by whom", labelled(CONTINUE))),
    ("autopilots", Fact(PULLS, "it is the autopilot's own", fact_autopilots)),
    ("draft", Fact(PULLS, "it is a draft", fact_draft)),
    ("fork", Fact(PULLS, "its branch is in a fork", fact_fork)),
    ("closes", Fact(PULLS, "it closes an issue; value: which", fact_closes)),
    ("head", Fact(PULLS, "its head commit; value: the SHA", fact_head)),
    ("merge_state", Fact(PULLS, "nothing on its base stops it: neither a conflict nor being behind; value: GitHub's word", fact_merge_state)),
    ("checks_finished", Fact(PULLS, "every check at its head finished; value: those that run", fact_checks_finished)),
    ("checks_green", Fact(PULLS, "every check at its head passed; value: those that failed, or that run", fact_checks_green)),
    ("required_started", Fact(PULLS, "every check and workflow its base requires has a run at its head; pending: one has none; no: GitHub could not start one", fact_required_started)),
    ("review", Fact(PULLS, "the review's verdict at its head does not block; value: its risk and complexity; pending: none there yet", fact_review)),
    ("decision", Fact(PULLS, "the merge decision at its head: yes merges it, no leaves it to a person or failed; pending: none there yet, or it waits", fact_decision)),
    ("queued", Fact(PULLS, "it is in the merge queue", fact_queued)),
    ("dropped", Fact(PULLS, "the merge queue dropped it and its head did not move since; value: the reason, by whom", fact_dropped)),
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
    """The facts of one item, for 1 point. What lies between the first and the
    last 100 of a long list is not read, and what needs it is unknown."""
    kind, node, around = None, None, {}
    try:
        data = ask(gh, ITEM, {**owner_name(repo), "number": int(number), "receipts": f"{receipts.BRANCH}:issues/{int(number)}"})
        node = at(data, "repository", "item")
        if node is None:
            raise Unread(f"GitHub gave no item {int(number)}")
        kind = {"Issue": ISSUE, "PullRequest": PULL}.get(text(node, "__typename"))
        around = around_of(data["repository"], repo)
        put_seals(node, lambda: at(data, "repository", "receipts"))
        closing_pulls(node, repo)
        prepared(node, kind)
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
    around = around_of(first, repo)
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
        gh = None
    items = {**{n: (ISSUE, prepared(node, ISSUE)) for n, node in issues.items()}, **{n: (PULL, prepared(node, PULL)) for n, node in pulls.items()}}
    if gh is not None:
        fill(gh, repo, items)
    return {n: facts_of(node, kind, around, now) for n, (kind, node) in sorted(items.items())}


def read_head(repo, number, gh):
    """The SHA of a pull request's head now, None when it cannot be read: what
    a step checks again right before it acts."""
    try:
        head = at(ask(gh, HEAD, {**owner_name(repo), "number": int(number)}), "repository", "pullRequest", "headRefOid")
    except Unread:
        return None
    return head if re.fullmatch(r"[0-9a-f]{40}", str(head or "")) else None


# --- the longest times ------------------------------------------------------------------------------

def waits(path=WAITS):
    """policy/waits.yml: {"default": minutes, "facts": {name: minutes, `none`
    or {"after-reset": minutes}}}. ValueError on one it does not know."""
    def minutes(value):
        return isinstance(value, int) and not isinstance(value, bool) and value > 0
    if not os.path.exists(path):
        raise ValueError(f"{path} is not there")
    conf = policy.load_yaml(path)
    if not isinstance(conf, dict) or set(conf) != {"default", "facts"} or not minutes(conf["default"]) or not isinstance(conf["facts"], dict):
        raise ValueError(f"{path}: `default` (minutes) and `facts` are what it holds")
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
