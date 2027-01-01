"""A GitHub that answers GraphQL from a small world, and counts (#1984,
#2027). Not a test file: pytest collects only `test_*.py`.

    fake = FakeGitHub({"o/r": repository(items=[issue(1), pull(2, closes=[1])])})
    facts.read_item("o/r", 1, fake.gh, now)
    fake.points, fake.rest

`gh(args, input=None)` takes what `gh` takes and gives what it prints. It
knows the fields of GitHub's schema the facts are read from (SCHEMA), each
with its real type, and raises AssertionError on any other field, argument or
item type, on a list asked with no size, and on two kinds' fields that GitHub
refuses to merge: a query never passes by being ignored. A value that is
refused is a null with an error at its path, and a null where the schema has
none empties what holds it, as at GitHub.

`points` adds up what each query costs as GitHub documents it: the requests
its lists need at the sizes asked for, each once for every parent it can
have, over 100, one at least; rounded up here, so never less than GitHub's.
`queries` holds each one's points and requests, `rest` every REST read.

`fail(what, how)` makes a read go wrong: WHAT is a field (`collaborators`),
a field of a type (`Issue.labels`), an item (`#12`) or every query
(`graphql`); HOW is `refused`, `failed`, `unparsable` or `limited`; `None`
ends it.

Boards and labels are written and read back with `set_board`, `board`,
`set_label` and `labels`, or by the calls the engine makes: `gh issue|pr edit
--add-label/--remove-label`, and a comment's POST, PATCH and GET.
"""
import functools
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import org  # noqa: E402
import receipts  # noqa: E402

BOT = org.APP
WHEN = "2026-01-01T00:00:00Z"
NODES_CAP = 500000

# --- the world -------------------------------------------------------------------


def sha(n):
    return f"{int(n):040x}"


def repository(items=(), collaborators=None, owners="* @boss\n", rules=(), seals=None, main=()):
    """A repository: ITEMS (`issue`, `pull`), {login: permission}, its
    CODEOWNERS or None, its base's RULES ({"contexts": […]} or {"workflows":
    […]}), what its `receipts` branch holds, {path: data}, and the checks at
    the head of MAIN, as a pull request's, a push's unless their suite says."""
    return {"items": {i["number"]: i for i in items}, "collaborators": {"boss": "ADMIN"} if collaborators is None else collaborators,
            "files": {} if owners is None else {".github/CODEOWNERS": owners}, "rules": list(rules), "seals": dict(seals or {}),
            "main": [{**c, "suite": {"event": "push", **c.get("suite", {})}} for c in main]}


def _item(kind, number, more, **own):
    item = {"kind": kind, "number": number, "author": BOT + "[bot]", "closed": None, "createdAt": WHEN, "labels": [], "events": [], "comments": [], **own}
    unknown = set(more) - set(item)
    assert not unknown, f"no such thing of an item: {sorted(unknown)}"
    item.update(more)
    for name in item["labels"]:
        if not any(e["label"] == name for e in item["events"]):
            item["events"].append({"on": True, "label": name, "by": "boss", "at": WHEN})
    return item


def issue(number, **more):
    """An open issue: `labels` (names; `events` says who added one, else
    `boss`), `assignees`, `body`, `comments` ({"by", "body"}), `blocked_by`
    and `parts` ({"number", "closed", "reason", "repo"}), `parent`,
    `reopened` (when), `hidden` (how many cross references come empty). Its
    other cross references are the pull requests whose body names it."""
    return _item("Issue", number, more, body="", assignees=[], blocked_by=[], parts=[], parent=None, reopened=None, hidden=0)


def pull(number, **more):
    """An open pull request of the autopilot's, green: `closes` (numbers),
    `checks` ({"name", "status", "conclusion", "suite"} or {"context",
    "state"}; None for a head with none yet; a suite: {"app", "workflow",
    "event", "run", "created"}), `suites` ({"path", "conclusion"}), `files`,
    `queue` (its events: {"type", "reason", "by"}), `body` and `branch`, which
    name the issue it closes unless given, `base_name`, and what its head
    commit changes (`changed`) from how many `parents`. One that merged is
    `closed` too."""
    named = [n for n in more.get("closes", []) if isinstance(n, int)]
    return _item("PullRequest", number, more, body="".join(f"Closes #{n}\n" for n in named[:1]), branch=f"feat/{(named or [number])[0]}-it", base_name="main",
                 changed=1, parents=1, draft=False, merged=False, fork=False, head=sha(number), merge_state="CLEAN", queued=None, closes=[],
                 files=["a.py"], checks=[{"name": "tests", "status": "COMPLETED", "conclusion": "SUCCESS"}], suites=[], queue=[], base=True)


def second_comment(head, when=WHEN, **record):
    text = json.dumps({"sha": head, "blocking": False, "summary": "It holds.", "tests": {}, "proves": {}, **record})
    return comment(f"<!-- dx-second-review -->\n### Second review\n<!-- dx-second-review-record {text} -->", when=when)


def comment(body, by=BOT + "[bot]", when=WHEN):
    return {"by": by, "body": body, "at": when}


def board_comment(state, kind="Issue"):
    """The engine's board, as receipts.py writes it, holding STATE."""
    title = "**The issue's board**" if kind == "Issue" else "**The pull request's board**"
    return comment(f"{receipts.BOARD}\n{title}\n\n{receipts.state_block(state)}")


def review_comment(head, blocking=False, said="", **record):
    text = json.dumps({"sha": head, "blocking": blocking, "risk": "low", "complexity": "low", **record})
    return comment(f"<!-- dx-review -->\n### Review\n\n{said}\n<!-- dx-review-record {text} -->")


def seals(number, body, by="boss", spec=True, lane=None):
    """The receipts of an accepted issue, for `repository(seals=…)`."""
    out = {f"issues/{number}/prd-20260101T000000Z.json": receipts.seal(number, body, by, "abc", WHEN)}
    if spec and receipts.spec_hash(body):
        out[f"issues/{number}/spec-20260101T000000Z.json"] = {"kind": "spec-seal", "spec_sha256": receipts.spec_hash(body), "at": WHEN}
    if lane:
        out[f"issues/{number}/lane-20260101T000000Z.json"] = receipts.lane_decision(number, lane, "abc", WHEN, None, None)
    return out


# --- GitHub's schema, as far as the facts go -----------------------------------------

SCHEMA = {
    "Query": {"repository": "Repository"},
    "Repository": {"nameWithOwner": "String!", "issues": "IssueConnection!", "pullRequests": "PullRequestConnection!", "issueOrPullRequest": "IssueOrPullRequest",
                   "pullRequest": "PullRequest", "issue": "Issue", "object": "GitObject", "collaborators": "RepositoryCollaboratorConnection",
                   "defaultBranchRef": "Ref"},
    "Issue": {"number": "Int!", "createdAt": "DateTime!", "closed": "Boolean!", "closedAt": "DateTime", "state": "IssueState!", "stateReason": "IssueStateReason",
              "author": "Actor", "body": "String!", "labels": "LabelConnection", "comments": "IssueCommentConnection!",
              "timelineItems": "IssueTimelineItemsConnection!", "assignees": "UserConnection!", "closedByPullRequestsReferences": "PullRequestConnection",
              "blockedBy": "IssueConnection!", "subIssues": "IssueConnection!", "parent": "Issue", "repository": "Repository!"},
    "PullRequest": {"number": "Int!", "createdAt": "DateTime!", "closed": "Boolean!", "closedAt": "DateTime", "state": "PullRequestState!", "author": "Actor",
                    "body": "String!", "labels": "LabelConnection", "comments": "IssueCommentConnection!", "timelineItems": "PullRequestTimelineItemsConnection!",
                    "isDraft": "Boolean!", "merged": "Boolean!", "isCrossRepository": "Boolean!", "headRefOid": "GitObjectID!",
                    "mergeStateStatus": "MergeStateStatus!", "isInMergeQueue": "Boolean!", "mergeQueueEntry": "MergeQueueEntry",
                    "files": "PullRequestChangedFileConnection", "closingIssuesReferences": "IssueConnection", "baseRef": "Ref",
                    "commits": "PullRequestCommitConnection!", "repository": "Repository!", "headRefName": "String!", "baseRefName": "String!", "mergedAt": "DateTime"},
    "PullRequestCommit": {"commit": "Commit!"},
    "Commit": {"oid": "GitObjectID!", "committedDate": "DateTime!", "checkSuites": "CheckSuiteConnection", "statusCheckRollup": "StatusCheckRollup",
               "changedFilesIfAvailable": "Int", "parents": "CommitConnection!"},
    "StatusCheckRollup": {"state": "StatusState!", "contexts": "StatusCheckRollupContextConnection!"},
    "CheckRun": {"name": "String!", "status": "CheckStatusState!", "conclusion": "CheckConclusionState", "startedAt": "DateTime", "completedAt": "DateTime",
                 "checkSuite": "CheckSuite!"},
    "StatusContext": {"context": "String!", "state": "StatusState!", "createdAt": "DateTime!"},
    "CheckSuite": {"status": "CheckStatusState!", "conclusion": "CheckConclusionState", "workflowRun": "WorkflowRun", "createdAt": "DateTime!", "app": "App"},
    "App": {"slug": "String!"}, "Workflow": {"name": "String!"},
    "WorkflowRun": {"runNumber": "Int!", "file": "WorkflowRunFile", "event": "String!", "workflow": "Workflow!"},
    "WorkflowRunFile": {"path": "String!"},
    "Ref": {"name": "String!", "rules": "RepositoryRuleConnection", "target": "GitObject"},
    "RepositoryRule": {"type": "RepositoryRuleType!", "parameters": "RuleParameters"},
    "RequiredStatusChecksParameters": {"requiredStatusChecks": "[StatusCheckConfiguration!]!"},
    "StatusCheckConfiguration": {"context": "String!"},
    "WorkflowsParameters": {"workflows": "[WorkflowFileReference!]!"},
    "WorkflowFileReference": {"path": "String!"},
    "MergeQueueEntry": {"enqueuedAt": "DateTime!"},
    "PullRequestChangedFile": {"path": "String!"},
    "Label": {"name": "String!"},
    "IssueComment": {"author": "Actor", "body": "String!", "createdAt": "DateTime!", "updatedAt": "DateTime!"},
    "User": {"login": "String!"}, "Bot": {"login": "String!"}, "Actor": {"login": "String!"},
    "LabeledEvent": {"createdAt": "DateTime!", "actor": "Actor", "label": "Label!"},
    "UnlabeledEvent": {"createdAt": "DateTime!", "actor": "Actor", "label": "Label!"},
    "AddedToMergeQueueEvent": {"createdAt": "DateTime!", "actor": "Actor"},
    "RemovedFromMergeQueueEvent": {"createdAt": "DateTime!", "actor": "Actor", "reason": "String"},
    "HeadRefForcePushedEvent": {"createdAt": "DateTime!", "actor": "Actor"},
    "CrossReferencedEvent": {"createdAt": "DateTime!", "actor": "Actor", "source": "ReferencedSubject!"},
    "ReopenedEvent": {"createdAt": "DateTime!", "actor": "Actor"},
    "Tree": {"entries": "[TreeEntry!]"}, "TreeEntry": {"name": "String!", "object": "GitObject"},
    "Blob": {"text": "String", "isTruncated": "Boolean!"},
}
UNIONS = {"IssueOrPullRequest": ("Issue", "PullRequest"), "GitObject": ("Tree", "Blob", "Commit"), "Actor": ("User", "Bot"),
          "StatusCheckRollupContext": ("CheckRun", "StatusContext"), "RuleParameters": ("RequiredStatusChecksParameters", "WorkflowsParameters"),
          "IssueTimelineItems": ("LabeledEvent", "UnlabeledEvent", "CrossReferencedEvent", "ReopenedEvent"), "ReferencedSubject": ("Issue", "PullRequest"),
          "PullRequestTimelineItems": ("LabeledEvent", "UnlabeledEvent", "AddedToMergeQueueEvent", "RemovedFromMergeQueueEvent", "PullRequestCommit",
                                       "HeadRefForcePushedEvent")}
# A list's entries, where they are not named after it.
ENTRIES = {"RepositoryCollaborator": "User"}
SIZED = {"first", "last", "after", "before"}
ARGUMENTS = {"issues": SIZED | {"states", "orderBy", "labels"}, "pullRequests": SIZED | {"states", "orderBy"}, "timelineItems": SIZED | {"itemTypes"},
             "closedByPullRequestsReferences": SIZED | {"includeClosedPrs"}, "repository": {"owner", "name"}, "object": {"expression"},
             "issue": {"number"}, "pullRequest": {"number"}, "issueOrPullRequest": {"number"}}
EVENTS = {"LABELED_EVENT": "LabeledEvent", "UNLABELED_EVENT": "UnlabeledEvent", "ADDED_TO_MERGE_QUEUE_EVENT": "AddedToMergeQueueEvent",
          "REMOVED_FROM_MERGE_QUEUE_EVENT": "RemovedFromMergeQueueEvent", "PULL_REQUEST_COMMIT": "PullRequestCommit",
          "HEAD_REF_FORCE_PUSHED_EVENT": "HeadRefForcePushedEvent", "CROSS_REFERENCED_EVENT": "CrossReferencedEvent", "REOPENED_EVENT": "ReopenedEvent"}


def base_type(kind):
    return kind.strip("[]!")


def is_list(kind):
    return base_type(kind).endswith("Connection")


def field_type(parent, name):
    if name == "__typename":
        return "String!"
    if parent.endswith("Connection"):
        entry = parent[:-len("Connection")]
        entry = ENTRIES.get(entry, entry)
        found = {"nodes": f"[{entry}]", "pageInfo": "PageInfo!", "totalCount": "Int!", "edges": f"[{parent[:-len('Connection')]}Edge]"}.get(name)
    elif parent.endswith("Edge"):
        entry = parent[:-len("Edge")]
        found = {"node": ENTRIES.get(entry, entry) + "!", "permission": "RepositoryPermission!" if entry == "RepositoryCollaborator" else None}.get(name)
    elif parent == "PageInfo":
        found = {"hasNextPage": "Boolean!", "hasPreviousPage": "Boolean!", "endCursor": "String", "startCursor": "String"}.get(name)
    else:
        found = SCHEMA.get(parent, {}).get(name)
    assert found, f"GitHub has no field `{name}` on `{parent}` that this fake knows"
    return found


# --- GraphQL ------------------------------------------------------------------------------

TOKEN = re.compile(r'\s+|,|#[^\n]*|(\.\.\.|"(?:\\.|[^"\\])*"|-?\d+|[A-Za-z_]\w*|[{}()\[\]:!$=])')


class Parser:
    def __init__(self, text):
        self.tokens, i = [], 0
        while i < len(text):
            m = TOKEN.match(text, i)
            assert m, f"no GraphQL: {text[i:i + 40]!r}"
            if m.group(1):
                self.tokens.append(m.group(1))
            i = m.end()

    def next(self, want=None):
        token = self.tokens.pop(0)
        assert want is None or token == want, f"GraphQL: {want!r} expected, {token!r} found"
        return token

    def query(self):
        kind, declared = self.next(), {}
        assert kind in ("query", "mutation"), kind
        if self.tokens[0] == "(":
            self.next("(")
            while self.tokens[0] != ")":
                self.next("$")
                name = self.next()
                self.next(":")
                kind = ""
                while self.tokens[0] not in ("$", ")"):
                    kind += self.next()
                declared[name] = kind
            self.next(")")
        fields = self.selection()
        assert not self.tokens, "GraphQL: more after the query's end"
        return declared, fields

    def value(self):
        token = self.next()
        if token == "$":
            return ("variable", self.next())
        if token == "[":
            out = []
            while self.tokens[0] != "]":
                out.append(self.value())
            self.next("]")
            return out
        if token == "{":
            out = {}
            while self.tokens[0] != "}":
                name = self.next()
                self.next(":")
                out[name] = self.value()
            self.next("}")
            return out
        if token[0] == '"':
            return json.loads(token)
        return int(token) if re.fullmatch(r"-?\d+", token) else {"true": True, "false": False, "null": None}.get(token, token)

    def selection(self):
        """[(type of the fragment or None, alias, name, arguments, fields)]"""
        self.next("{")
        out = []
        while self.tokens[0] != "}":
            if self.tokens[0] == "...":
                self.next()
                self.next("on")
                on = self.next()
                out += [(on, *field[1:]) for field in self.selection()]
                continue
            name = alias = self.next()
            if self.tokens[0] == ":":
                self.next()
                name = self.next()
            args, fields = {}, None
            if self.tokens[0] == "(":
                self.next()
                while self.tokens[0] != ")":
                    key = self.next()
                    self.next(":")
                    args[key] = self.value()
                self.next(")")
            if self.tokens[0] == "{":
                fields = self.selection()
            out.append((None, alias, name, args, fields))
        self.next("}")
        assert out, "GraphQL: an empty selection"
        return out


def checked(parent, fields, declared, used):
    """Every field known, with its arguments; and no two of one name GitHub
    refuses to merge."""
    seen = {}
    for on, alias, name, args, below in fields:
        if on:
            assert on == parent or on in UNIONS.get(parent, ()), f"`{on}` is never a `{parent}`"
        elif parent in UNIONS and name != "__typename" and parent != "Actor":
            raise AssertionError(f"GitHub has no field `{name}` on `{parent}`")
        kind = field_type(on or parent, name)
        allowed = ARGUMENTS.get(name, SIZED if is_list(kind) else set())
        assert set(args) <= allowed, f"`{name}` takes no {sorted(set(args) - allowed)}"
        for value in args.values():
            if isinstance(value, tuple):
                assert value[1] in declared, f"${value[1]} is not declared"
                used.add(value[1])
        if is_list(kind):
            assert ("first" in args) != ("last" in args), f"`{name}` is asked with neither first nor last, or both"
        for event in args.get("itemTypes", []):
            assert EVENTS[event] in UNIONS["PullRequestTimelineItems" if (on or parent) == "PullRequest" else "IssueTimelineItems"], event
        composite = base_type(kind) in SCHEMA or base_type(kind) in UNIONS or re.search(r"(Connection|Edge|PageInfo)$", base_type(kind))
        assert bool(composite) == (below is not None), f"`{name}`: a selection of fields where there is none, or none where it needs one"
        was = seen.setdefault(alias, (on, name, args, kind, below))
        if was[4] is not below or was[:3] != (on, name, args):
            if was[0] == on:
                assert was[1:3] == (name, args), f"two fields named `{alias}`"
            if below is None or was[4] is None:
                assert was[3] == kind, f"`{alias}` is {was[3]} and {kind}: GitHub refuses the query"
            else:
                shape = [re.sub(r"\w+", "", k) for k in (was[3], kind)]
                assert shape[0] == shape[1], f"`{alias}` is {was[3]} and {kind}: GitHub refuses the query"
        if below is not None:
            checked(base_type(kind), below, declared, used)


@functools.lru_cache(maxsize=64)
def parsed(query):
    """(the variables QUERY declares, its fields), every one checked: a test
    sends the same few many times."""
    declared, fields = Parser(query).query()
    used = set()
    checked("Query", fields, declared, used)
    assert used == set(declared), f"variables: declared {sorted(declared)}, used {sorted(used)}"
    return declared, fields


def cost(fields, parent, variables, parents=1):
    """(the requests the lists below need, the nodes they can give)."""
    requests = total = 0
    for on, _, name, args, below in fields:
        if below is None:
            continue
        kind, many = field_type(on or parent, name), parents
        if is_list(kind):
            size = args.get("first", args.get("last"))
            size = variables[size[1]] if isinstance(size, tuple) else size
            assert isinstance(size, int) and 1 <= size <= 100, f"`{name}` asked with {size}: 1 to 100"
            requests, many = requests + parents, parents * size
            total += many
        r, n = cost(below, base_type(kind), variables, many)
        requests, total = requests + r, total + n
    return requests, total


class Null(Exception):
    """A null where GitHub's schema has none: what holds it is null too."""


class Missing(Exception):
    """What GitHub says it could not resolve: a null, with an error."""


class FakeGitHub:
    def __init__(self, repositories):
        self.world, self.points, self.queries, self.rest, self.failing, self.next_id = repositories, 0, [], [], {}, 1
        for repo in repositories.values():
            for item in repo["items"].values():
                item["comments"] = [self._comment(c) for c in item["comments"]]

    # --- what a test does to the world

    def _comment(self, one):
        one = {"id": self.next_id, **one}
        self.next_id += 1
        return one

    def fail(self, what, how="refused"):
        assert how in (None, "refused", "failed", "unparsable", "limited"), how
        if how is None:
            self.failing.pop(what, None)
        else:
            self.failing[what] = how

    def item(self, repo, number):
        return self.world[repo]["items"][int(number)]

    def labels(self, repo, number):
        return list(self.item(repo, number)["labels"])

    def set_label(self, repo, number, name, on=True, by="boss", when=WHEN):
        item = self.item(repo, number)
        if on != (name in item["labels"]):
            item["labels"] = [*item["labels"], name] if on else [n for n in item["labels"] if n != name]
            item["events"].append({"on": on, "label": name, "by": by, "at": when})

    def board(self, repo, number):
        """The state on the item's board, {} with none."""
        found = [c["body"] for c in self.item(repo, number)["comments"] if c["by"] == BOT + "[bot]" and c["body"].startswith(receipts.BOARD)]
        return receipts.parse_state(found[-1])[0] if found else {}

    def set_board(self, repo, number, **keys):
        """KEYS on the item's board, None takes one off: as `state set`."""
        item = self.item(repo, number)
        state = {k: v for k, v in {**self.board(repo, number), **keys}.items() if v is not None}
        new = board_comment(state, item["kind"])
        for one in item["comments"][::-1]:
            if one["by"] == new["by"] and one["body"].startswith(receipts.BOARD):
                one["body"] = new["body"]
                return
        item["comments"].append(self._comment(new))

    # --- gh

    def gh(self, args, input=None):
        args = [str(a) for a in args]
        if args[:2] == ["api", "graphql"]:
            assert args[2:] == ["--input", "-"], f"the fake reads a query from its input: {args[2:]}"
            asked = json.loads(input)
            return self.graphql(asked["query"], asked.get("variables") or {})
        if args[:1] in (["issue"], ["pr"]) and args[1:2] == ["edit"]:
            repo = args[args.index("--repo") + 1]
            for flag, on in (("--add-label", True), ("--remove-label", False)):
                for i, arg in enumerate(args):
                    if arg == flag:
                        for name in args[i + 1].split(","):
                            self.set_label(repo, args[2], name, on, by=BOT + "[bot]")
            return ""
        if args[:1] == ["api"]:
            return self.rest_call(args[1:], input)
        raise AssertionError(f"the fake knows no `gh {' '.join(args[:3])}`")

    def rest_call(self, args, input):
        method, fields, path, i = None, {}, None, 0
        while i < len(args):
            if args[i] in ("-X", "--method"):
                method, i = args[i + 1], i + 1
            elif args[i] in ("-f", "-F", "--field", "--raw-field"):
                key, _, value = args[i + 1].partition("=")
                fields[key], i = value, i + 1
            elif args[i] == "--input":
                fields, i = json.loads(input), i + 1
            elif args[i] in ("--jq", "-H"):
                i += 1
            elif not args[i].startswith("-"):
                path = args[i]
            i += 1
        method = method or ("POST" if fields else "GET")
        if method == "GET":
            self.rest.append(path)
        comments = re.fullmatch(r"repos/([^/]+/[^/]+)/issues/(\d+)/comments(?:\?.*)?", path or "")
        one = re.fullmatch(r"repos/([^/]+/[^/]+)/issues/comments/(\d+)", path or "")
        if comments:
            item = self.item(comments.group(1), comments.group(2))
            if method == "POST":
                item["comments"].append(self._comment(comment(fields["body"])))
                return json.dumps(self._rest_comment(item["comments"][-1]))
            return json.dumps([self._rest_comment(c) for c in item["comments"]])
        if one:
            found = next((c for i in self.world[one.group(1)]["items"].values() for c in i["comments"] if c["id"] == int(one.group(2))), None)
            if found is not None:
                if method == "PATCH":
                    found["body"] = fields["body"]
                return json.dumps(self._rest_comment(found))
        raise RuntimeError("gh: Not Found (HTTP 404)")

    @staticmethod
    def _rest_comment(one):
        return {"id": one["id"], "body": one["body"], "updated_at": one["at"], "user": {"login": one["by"], "type": "Bot" if one["by"].endswith("[bot]") else "User"}}

    # --- GraphQL's answer

    def graphql(self, query, variables):
        declared, fields = parsed(query)
        assert set(variables) <= set(declared), f"variables: declared {sorted(declared)}, given {sorted(variables)}"
        for name, kind in declared.items():
            assert not kind.endswith("!") or variables.get(name) is not None, f"${name} is needed"
        how = self.failing.get("graphql")
        if how == "failed":
            raise RuntimeError("gh: Something went wrong while executing your query (HTTP 502)")
        if how == "refused":
            raise RuntimeError("gh: Resource not accessible by integration (HTTP 403)")
        if how == "limited":
            return json.dumps({"errors": [{"type": "RATE_LIMITED", "message": "API rate limit exceeded"}]})
        requests, total = cost(fields, "Query", variables)
        assert total <= NODES_CAP, f"{total} nodes asked for: GitHub takes {NODES_CAP}"
        points = max(1, math.ceil(requests / 100))
        self.points += points
        self.queries.append({"points": points, "requests": requests})
        if how == "unparsable":
            return "<html>502</html>"
        self.variables, self.errors = variables, []
        try:
            data = self._object("Query", {}, fields, [])
        except Null:
            data = None
        return json.dumps({"data": data, **({"errors": self.errors} if self.errors else {})})

    def _object(self, kind, obj, fields, path):
        out = {}
        for on, alias, name, args, below in fields:
            if on and on != kind:
                continue
            args = {k: self.variables.get(v[1]) if isinstance(v, tuple) else v for k, v in args.items()}
            there, what = [*path, alias], field_type(kind, name)
            how = self.failing.get(f"{kind}.{name}") or self.failing.get(name)
            if how in ("refused", "failed"):
                self.errors.append({"path": there, "type": "FORBIDDEN" if how == "refused" else None,
                                    "message": "Resource not accessible by integration" if how == "refused" else "Something went wrong"})
                if what.endswith("!"):
                    raise Null
                out[alias] = None
                continue
            if how == "unparsable":
                out[alias] = {"?": "<html>"}
                continue
            try:
                value = kind if name == "__typename" else getattr(self, "of_" + kind, self._plain)(obj, name, args)
            except Missing as why:
                self.errors.append({"path": there, "type": "NOT_FOUND", "message": f"Could not resolve to {why}."})
                value = None
            try:
                out[alias] = self._value(what, value, below, there, args)
            except Null:
                if what.endswith("!"):
                    raise
                out[alias] = None
        return out

    def _value(self, what, value, below, path, args):
        name = base_type(what)
        if value is None:
            if what.endswith("!"):
                raise AssertionError(f"the fake's world has nothing for {'.'.join(map(str, path))}")
            return None
        if is_list(what):
            return self._object(name, self._window(value, args), below, path)
        if what.startswith("["):
            out = []
            for i, one in enumerate(value):
                try:
                    out.append(self._value(name, one, below, [*path, i], {}))
                except Null:
                    if "!]" in what:
                        raise
                    out.append(None)
            return out
        if below is None:
            return value
        kind = value.get("is", name)
        if kind in ("Issue", "PullRequest") and len(path) in (2, 4) and path[1] != "numbers" and self.failing.get(f"#{value['number']}"):
            self.errors.append({"path": path, "type": None, "message": "Something went wrong"})
            raise Null
        return self._object(kind, value, below, path)

    @staticmethod
    def _window(entries, args):
        """The page of ENTRIES asked for: a cursor is the entry's place."""
        start = int(args["after"]) if args.get("after") else 0
        found = list(enumerate(entries, 1))[start:]
        cut = found[:args["first"]] if "first" in args else found[-args["last"]:]
        return {"total": len(entries), "page": cut, "more": bool(cut) and cut[-1][0] < len(entries), "before": bool(cut) and cut[0][0] > 1}

    def _plain(self, obj, name, args):
        if "page" in obj:
            return {"nodes": [one for _, one in obj["page"]], "edges": [one for _, one in obj["page"]], "totalCount": obj["total"],
                    "pageInfo": {"hasNextPage": obj["more"], "hasPreviousPage": obj["before"], "endCursor": str(obj["page"][-1][0]) if obj["page"] else None,
                                 "startCursor": str(obj["page"][0][0]) if obj["page"] else None}}[name]
        return obj.get(name)

    @staticmethod
    def actor(login):
        return None if login is None else {"is": "Bot", "login": login[:-len("[bot]")]} if login.endswith("[bot]") else {"is": "User", "login": login}

    def at_home(self, repo, item):
        return {"is": item["kind"], "repo": repo, **item}

    def elsewhere(self, repo, one):
        """An issue named by another: `repo` when it is of another repository."""
        return {"is": "Issue", "repo": one.get("repo") or repo, "kind": "Issue", "number": one["number"], "closed": WHEN if one.get("closed") else None, "reason": one.get("reason")}

    def linked(self, repo, number):
        """The issue a pull request closes, as it is where the world has it."""
        found = self.world.get(repo, {"items": {}})["items"].get(number)
        return self.at_home(repo, found) if found else self.elsewhere(repo, {"number": number, "repo": repo})

    def of_Query(self, obj, name, args):
        repo = f"{args['owner']}/{args['name']}"
        if repo not in self.world:
            raise Missing(f"a Repository with the name '{repo}'")
        return {"repo": repo}

    def of_Repository(self, obj, name, args):
        repo = obj["repo"]
        if name == "nameWithOwner":
            return repo
        world = self.world[repo]
        if name in ("issues", "pullRequests"):
            assert args.get("states") == "OPEN", "the open ones"
            kind = "Issue" if name == "issues" else "PullRequest"
            return [self.at_home(repo, i) for n, i in sorted(world["items"].items()) if i["kind"] == kind and not i["closed"]
                    and (not args.get("labels") or set(args["labels"]) & set(i["labels"]))]
        if name in ("issueOrPullRequest", "pullRequest", "issue"):
            item = world["items"].get(args["number"])
            if item is None or (name != "issueOrPullRequest" and item["kind"].lower() != name.lower()):
                raise Missing(f"an issue or pull request with the number of {args['number']}")
            return self.at_home(repo, item)
        if name == "collaborators":
            return [{"permission": p, "node": {"is": "User", "login": login}} for login, p in world["collaborators"].items()]
        if name == "defaultBranchRef":
            return {"name": "main", "target": {"is": "Commit", "oid": sha(0), "committedDate": WHEN, "statusCheckRollup": self._rollup(world["main"])}}
        branch, _, path = args["expression"].partition(":")
        if not path:
            found = next((i for i in world["items"].values() if i.get("head") == branch), None)
            return found and {"is": "Commit", **self._commit(found)}
        if branch == "HEAD":
            return {"is": "Blob", "text": world["files"][path], "isTruncated": False} if path in world["files"] else None
        assert branch == receipts.BRANCH, args["expression"]
        inside = {p[len(path) + 1:]: d for p, d in world["seals"].items() if p.startswith(path + "/")}
        return {"is": "Tree", "entries": [{"name": n, "object": {"is": "Blob", "text": d if isinstance(d, str) else json.dumps(d), "isTruncated": False}}
                                          for n, d in sorted(inside.items())]} if inside else None

    def _shared(self, obj, name, args):
        """What an issue and a pull request both have."""
        if name == "closed":
            return bool(obj["closed"])
        if name == "closedAt":
            return obj["closed"]
        if name == "author":
            return self.actor(obj.get("author"))
        if name == "repository":
            return {"repo": obj["repo"]}
        if name == "labels":
            return [{"name": n} for n in obj["labels"]]
        if name == "comments":
            return [{"author": self.actor(c["by"]), "body": c["body"], "createdAt": c["at"], "updatedAt": c["at"]} for c in obj["comments"]]
        if name == "timelineItems":
            asked = [EVENTS[t] for t in args["itemTypes"]]
            found = [{"is": "LabeledEvent" if e["on"] else "UnlabeledEvent", "createdAt": e["at"], "actor": self.actor(e["by"]), "label": {"name": e["label"]}} for e in obj["events"]]
            if obj["kind"] == "PullRequest":
                found += [{"is": "PullRequestCommit", "commit": self._commit(obj)}]
                found += [{"is": q["type"], "createdAt": q.get("at", WHEN), "actor": self.actor(q.get("by")), "reason": q.get("reason"), "commit": self._commit(obj)} for q in obj["queue"]]
            else:
                found += [{"is": "CrossReferencedEvent", "createdAt": i["createdAt"], "actor": self.actor(i["author"]), "source": self.at_home(r, i)}
                          for r, w in self.world.items() for i in w["items"].values()
                          if i["kind"] == "PullRequest" and re.search(rf"(?<!\w){'' if r == obj['repo'] else re.escape(obj['repo'])}#{obj['number']}\b", i["body"])]
                found += [{"is": "ReopenedEvent", "createdAt": obj["reopened"], "actor": self.actor("boss")}] if obj["reopened"] else []
                # What GitHub gives of a repository its reader cannot see.
                return [None] * obj["hidden"] * ("CrossReferencedEvent" in asked) + [e for e in found if e["is"] in asked]
            return [e for e in found if e["is"] in asked]
        return obj.get(name)

    def of_Issue(self, obj, name, args):
        repo = obj["repo"]
        if name == "assignees":
            return [{"is": "User", "login": login} for login in obj["assignees"]]
        if name == "closedByPullRequestsReferences":
            return [self.at_home(r, i) for r, w in self.world.items() for i in w["items"].values()
                    if i["kind"] == "PullRequest" and (args.get("includeClosedPrs") or not i["closed"]) and (f"{repo}#{obj['number']}" in i["closes"] or (r == repo and obj["number"] in i["closes"]))]
        if name in ("blockedBy", "subIssues"):
            return [self.elsewhere(repo, one) for one in obj["blocked_by" if name == "blockedBy" else "parts"]]
        if name == "parent":
            return self.elsewhere(repo, obj["parent"]) if obj["parent"] else None
        if name == "stateReason":
            return obj.get("reason")
        return self._shared(obj, name, args)

    def of_PullRequest(self, obj, name, args):
        repo = obj["repo"]
        plain = {"isDraft": "draft", "isCrossRepository": "fork", "headRefOid": "head", "mergeStateStatus": "merge_state", "headRefName": "branch", "baseRefName": "base_name"}
        if name in plain:
            return obj[plain[name]]
        if name == "mergedAt":
            return obj["closed"] if obj["merged"] else None
        if name == "isInMergeQueue":
            return bool(obj["queued"])
        if name == "mergeQueueEntry":
            return {"enqueuedAt": obj["queued"]} if obj["queued"] else None
        if name == "files":
            return [{"path": p} for p in obj["files"]]
        if name == "closingIssuesReferences":
            return [self.linked(str(n).rpartition("#")[0] or repo, int(str(n).rpartition("#")[2])) for n in obj["closes"]]
        if name == "commits":
            return [{"commit": self._commit(obj)}]
        if name == "baseRef":
            return {"name": "main", "rules": [
                {"type": "REQUIRED_STATUS_CHECKS", "parameters": {"is": "RequiredStatusChecksParameters", "requiredStatusChecks": [{"context": c} for c in r["contexts"]]}}
                if "contexts" in r else {"type": "WORKFLOWS", "parameters": {"is": "WorkflowsParameters", "workflows": [{"path": p} for p in r["workflows"]]}}
                for r in self.world[repo]["rules"]]} if obj["base"] else None
        return self._shared(obj, name, args)

    @staticmethod
    def _rollup(checks):
        def suite(of):
            app = of.get("app", "github-actions")
            return {"status": "COMPLETED", "conclusion": None, "createdAt": of.get("created", WHEN), "app": {"slug": app}, "workflowRun": None if app != "github-actions" else {
                "runNumber": of.get("run", 1), "event": of.get("event", "pull_request"), "workflow": {"name": of.get("workflow", "CI")}, "file": None}}
        return None if checks is None else {"state": "SUCCESS", "contexts": [
            {"is": "StatusContext", "createdAt": WHEN, **c} if "context" in c else
            {"is": "CheckRun", "conclusion": None, "startedAt": WHEN, "completedAt": WHEN if c["status"] == "COMPLETED" else None, **c, "checkSuite": suite(c.get("suite", {}))}
            for c in checks]}

    @classmethod
    def _commit(cls, obj):
        return {"oid": obj["head"], "committedDate": WHEN, "statusCheckRollup": cls._rollup(obj["checks"]), "changedFilesIfAvailable": obj["changed"],
                "parents": [{"oid": sha(n)} for n in range(obj["parents"])], "checkSuites": [
            {"status": s.get("status", "COMPLETED"), "conclusion": s.get("conclusion", "SUCCESS"), "createdAt": WHEN, "app": {"slug": "github-actions"},
             "workflowRun": {"runNumber": n, "file": {"path": s["path"]}, "event": "pull_request", "workflow": {"name": s["path"]}} if s.get("path") else None}
            for n, s in enumerate(obj["suites"], 1)]}
