#!/usr/bin/env python3
"""What an issue waits for (#1363): GitHub's own "blocked by" relation, the
one place an issue's dependencies are kept, read and judged here.

An accepted issue waits for every issue that blocks it, in this repository
or in another of the organisation, and starts on its own once each is done.
A blocker is done when it is closed as completed; when the autopilot opened
a pull request for it, that one is merged too; a parent split into parts,
with no pull request of its own, is done when its parts are, a part closed
as not planned aside: it was dropped, the parent closed as completed without
it, and nobody is asked about it. A blocker of
the engine's own repository (org.CENTRAL) that merged a released type
(next-version.py's BUMP_OF_TYPE, or a `!`) is done for another repository
only once the newest published release carries its merge commit; inside the
engine's repository the merge is enough. So is a part of a split (#1370:
split.part_of its body) in another repository of the organisation, merged
with a released type too: done for the part it blocks once the newest published vX.Y.Z
release of its repository carries its merge commit; a repository that never
published one, and a part in the same repository, wait for the merge alone. A blocker closed as not planned,
or reverted (reopened, or its merged pull request reverted by a merged
`revert:` one) holds the issue, which asks whoever decides there, once: go
on without it, or drop it.

The relation is written on the issue's page or under its optional
`### Depends on` heading (`#12`, `owner/repo#12`), which the G1 check turns
into the relation before the issue can wait for its acceptance. The check
refuses an issue blocked by itself, a circle, a blocker that does not exist
or cannot be read and one outside the organisation. The relation is sealed
at the acceptance (receipts.py); the hourly sweep undoes a change by anyone
who does not decide there, and the start refuses while it differs from the
seal. On a public issue, a blocker in a private repository is "an issue in
a private repository", never its name, number or link.

  depends.py blockers   the blockers of NUMBER not done yet, as JSON:
                        [{ref, why, name}] (why: open, pull request,
                        release, unreadable, changed, not planned,
                        reverted); exit 2 when the relation cannot be read
  (milestone_blockers, #1442: the open issues of a release issue's
  milestone, read by `release-issue.py waits`)
  depends.py repos      the organisation's other repositories the relation
                        of NUMBER (and BODY's `Depends on`, when given; on
                        a public issue, its public repositories alone)
                        names, space-separated (the second, read-only
                        token's repositories)
  depends.py check      the G1 check of the relation: the `Depends on`
                        entries of BODY (and EXTRA, the fit check's
                        model-found ones) and the live relation, as JSON
                        {link: [refs], refused: [reasons]}; exit 1 when
                        refused. On a public issue, a `Depends on` entry
                        in a private or unreadable repository is refused
                        with one reason that names nothing
  depends.py live       the relation of NUMBER now, as a JSON list of refs
                        as the seal holds them (`id:N` for a private
                        blocker of a public issue)
                        (the acceptance's seal, receipts.py BLOCKED_BY)
  depends.py link       each ref of LINK (space-separated) written as a
                        `blocked_by` of NUMBER; exit 1, saying which, when
                        GitHub refuses one
  depends.py guard      the sweep's guard: the live relation against the
                        seal; a change by a decider sealed, any other undone
  depends.py ask        next-step's STEP (JSON) with a blocker not planned or
                        reverted: the one question to whoever decides here
                        (a `dx-autopilot-stop` comment), once per blocker
                        (the board's `dependency_asked`)
  depends.py answered   a decider's ANSWER to it (QUESTION, the stop
                        comment answered, must be this question, a blocker
                        must still ask it, and ANSWER's first line must be
                        `go on` or `drop` alone): `go on` takes those
                        blockers off (and out of the seal), `drop` closes
                        the issue as not planned
  depends.py migrate    the `dx-depends` marks of #1347 in the bot's G1
                        comment written as the relation, sealed, stripped
  depends.py --test     self-test

Environment: GH_TOKEN; GITHUB_REPOSITORY (owner/name, the issue's); NUMBER;
BODY (a file, check); LINK (link); DEPS_TOKEN (optional: the token that
reads the other repositories, else GH_TOKEN); DX_API_FIXTURE (a JSON file
{path: response} standing in for GitHub's API, for the tests); the
receipts' RECEIPTS_FIXTURE.
"""
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import org  # noqa: E402

REF = re.compile(r"^(?:([A-Za-z0-9-]+)/([A-Za-z0-9._-]+))?#([0-9]+)$")
ENTRY = re.compile(r"(?<![\w/])((?:[A-Za-z0-9-]+/[A-Za-z0-9._-]+)?#[0-9]+)\b")
MARK = re.compile(r"^<!-- dx-depends: #(\d+) -->\n?", re.M)
HEADING = "Depends on"
PRIVATE = "an issue in a private repository"
UNREAD = "its dependencies"
MAX_NODES = 50
MAX_DEPTH = 3
MAX_PAGES = 30
RELEASED = {"breaking", "feat", "fix", "perf"}
TYPE = re.compile(r"^(\w+)(?:\([^)]*\))?(!)?:")
VERSION = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
ASKS = ("not planned", "reverted")


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --- refs ---------------------------------------------------------------

def parse(text, home):
    """(owner/repo, number) of a ref `#12` or `owner/repo#12` (HOME's repo
    when it names none), None when it is not one. Pure."""
    m = REF.match(str(text or "").strip())
    if not m:
        return None
    repo = f"{m.group(1)}/{m.group(2)}" if m.group(1) else home
    return repo, int(m.group(3))


def ref(repo, number):
    return f"{repo}#{int(number)}"


# A blocker the seal names by its GitHub id (#1394's review): a public
# issue's seal lives on its public receipts branch, so a blocker in a
# repository not known to be public is sealed as `id:<its issue id>`.
KEY = "id:"


def norm(text, home):
    """TEXT as a full ref `owner/repo#n` (an int or `#n` is HOME's), or ""
    when it is not one. Pure."""
    if isinstance(text, int):
        return ref(home, text)
    got = parse(text, home)
    return ref(*got) if got else ""


def short(r, home):
    """`#n` for a ref of HOME, else the full ref; a seal key (`id:N`, a
    private blocker of a public issue) as "a private issue". Pure."""
    if str(r).startswith(KEY):
        return "a private issue"
    got = parse(r, home)
    if not got:
        return str(r)
    return f"#{got[1]}" if got[0].lower() == (home or "").lower() else ref(*got)


def url(r):
    got = parse(r, "")
    return f"https://github.com/{got[0]}/issues/{got[1]}" if got and got[0] else ""


def label(r, public, private):
    """How a blocker R is named where it is read: on a PUBLIC issue, one in
    a PRIVATE repository is "an issue in a private repository", with no
    name, number or link (#1363 C8). Pure."""
    return PRIVATE if public and private else r


def in_org(r, owner=None):
    got = parse(r, "")
    return bool(got and got[0].split("/")[0].lower() == (owner or org.ORG).lower())


def depends_on(body, home):
    """The refs under BODY's `### Depends on` heading, in order, and the
    entries that are not one: (refs, bad). Pure."""
    text, inside, fenced = [], False, False
    for line in (body or "").splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        m = None if fenced else re.match(r"^#{1,6}\s+(.*?)\s*#*\s*$", line)
        if m:
            inside = m.group(1).strip().lower() == HEADING.lower()
            continue
        if inside:
            text.append(line)
    refs, bad = [], []
    for line in text:
        item = re.sub(r"^\s*(?:[-*+]|\d+\.)\s+", "", line).strip()
        if not item or item.lower() in ("_no response_", "none", "nothing", "-"):
            continue
        found = ENTRY.findall(item)
        if not found:
            bad.append(item[:80])
        for f in found:
            r = norm(f, home)
            if r and r not in refs:
                refs.append(r)
    return refs, bad


def ask_key(r, public, private):
    """The board's `dependency_asked` for R: the ref, or a hash of it for a
    private blocker on a public issue, never its name. Pure."""
    if public and private:
        return "private:" + hashlib.sha256(r.encode("utf-8")).hexdigest()[:16]
    return r


# --- the verdict ----------------------------------------------------------

def released_type(title):
    """Whether a pull request titled TITLE is a type the engine's release
    carries (next-version.py's BUMP_OF_TYPE, or any `!`). Pure."""
    m = TYPE.match(str(title or "").strip())
    return bool(m and (m.group(2) or m.group(1).lower() in RELEASED))


def dropped(part):
    """Whether PART, of a parent closed as completed, was closed as not
    planned: it counts for nothing. One that could not be read never is, nor
    one closed for another reason (a duplicate). Pure."""
    return not part.get("unreadable") and str(part.get("state") or "").lower() == "closed" \
        and str(part.get("state_reason") or "").lower() == "not_planned"


def judge(b, home, central=None):
    """The verdict on one blocker B (as `read_blocker` reads it) for an
    issue of HOME: ("done", ""), ("wait", why) or ("ask", why). Pure.

    B: {ref, state, state_reason, unreadable, reverted, released (None when
    no release is needed), part (#1370: a split's part in another
    repository that publishes releases, whose merge waits for one), prs:
    [{merged, labels, title}], parts: [B]}."""
    central = central or org.CENTRAL
    if b.get("unreadable"):
        return "wait", "unreadable"
    state, reason = str(b.get("state") or "").lower(), str(b.get("state_reason") or "").lower()
    if state == "open":
        return ("ask", "reverted") if reason == "reopened" else ("wait", "open")
    if reason != "completed":
        return "ask", "not planned"
    if b.get("reverted"):
        return "ask", "reverted"
    prs = b.get("prs") or []
    ours = [p for p in prs if "autopilot" in (p.get("labels") or [])]
    if ours and not any(p.get("merged") for p in ours):
        return "wait", "pull request"
    for part in b.get("parts") or []:
        if dropped(part):
            continue
        verdict, why = judge(part, home, central)
        if verdict != "done":
            return verdict, why
    got = parse(b.get("ref"), home)
    if got and got[0].lower() == central.lower() and (home or "").lower() != central.lower():
        if any(p.get("merged") and released_type(p.get("title")) for p in prs) and not b.get("released"):
            return "wait", "release"
    if b.get("part") and (home or "").lower() != str((got or ("",))[0]).lower() \
            and any(p.get("merged") and released_type(p.get("title")) for p in prs) and not b.get("released"):
        return "wait", "release"
    return "done", ""


def entries(blockers, home, public, central=None):
    """The blockers not done, each {ref, why, name, ask?}, in order. Pure."""
    out = []
    for b in blockers:
        verdict, why = judge(b, home, central)
        if verdict == "done":
            continue
        e = {"ref": b["ref"], "why": why, "name": label(short(b["ref"], home), public, b.get("private"))}
        if verdict == "ask":
            e["ask"] = ask_key(b["ref"], public, b.get("private"))
        out.append(e)
    return out


def changed(sealed, live):
    """Whether the live relation LIVE is not the one SEALED (None: never
    sealed, nothing to compare). Pure."""
    return sealed is not None and set(sealed) != set(live)


WHY = {
    "open": "still open: it starts on its own once {n} closes as completed",
    "pull request": "closed, but the autopilot's pull request for it is not merged: it starts once that one merges",
    "release": "merged, but no published release of its repository carries it yet: it starts once that release is out",
    "unreadable": "could not be read: it waits, and the sweep reads it again",
    "milestone": "still open on its milestone: it starts on its own once {n} closes",
    "not planned": "closed as not planned: whoever decides here says whether it goes on without it or is dropped",
    "reverted": "reverted (reopened, or its change undone): whoever decides here says whether it goes on without it or is dropped",
}


def wait_words(blocked, home):
    """(who, why) of an issue that waits on BLOCKED (`blockers`' entries; a
    number or a `#n`/`owner/repo#n` of #1347's boards too), the first named
    with its full URL (rule 7), a private one never. Pure."""
    first = (blocked or ["unknown"])[0]
    if isinstance(first, dict):
        name, why, r = str(first.get("name") or first.get("ref") or ""), str(first.get("why") or "open"), str(first.get("ref") or "")
    else:
        r = norm(str(first) if not isinstance(first, int) else first, home) if str(first).lstrip("#").isdigit() or parse(str(first), home) else ""
        name, why = (short(r, home) if r else ""), "open"
    if why == "changed" or not name or name == UNREAD:
        return UNREAD, "its dependencies were changed since its acceptance or could not be read: it waits, and the sweep settles them"
    words = WHY.get(why, WHY["open"]).format(n=name)
    if name == PRIVATE:
        return name, f"it depends on {PRIVATE}, {words}"
    link = url(r)
    return name, f"it depends on {name}" + (f" ({link})" if link else "") + f", {words}"


GO_ON = ("go on", "go on without it", "without it")
DROP = ("drop", "drop it", "drop this issue", "drop the issue")


def choice(text):
    """What a decider's answer to the question on a blocker not planned or
    reverted chose (#1363 C3): "go on" (without it), "drop" (the issue), or
    None. Only an explicit answer counts: its first line is one of GO_ON or
    DROP and nothing else (backticks and a final `.`/`!` aside), so "drop
    the second column", an answer to another question, changes nothing.
    Pure."""
    first = next((line for line in str(text or "").splitlines() if line.strip()), "")
    t = re.sub(r"\s+", " ", first.replace("`", "").strip().lower()).rstrip(".!").strip()
    return "go on" if t in GO_ON else "drop" if t in DROP else None


def ask_text(why, who):
    """The one question (#1363 C3) on the issue, a `dx-autopilot-stop`
    comment the answer flow reads: WHY, next-step's words (a private
    blocker unnamed), WHO, whoever decides here. Pure."""
    return (f"{STOP}\n{ASK_MARK}\n**The autopilot waits for a decision:** {why}.\n\n"
            f"{who[:1].upper() + who[1:]} answers in one comment: `go on` without it (the bot takes the dependency off, "
            "and the issue starts once nothing else holds it), or `drop` this issue (the bot closes it as not planned).\n\n"
            "🤖 AI-generated · Claude Opus 5.6 (Anthropic)")


STOP = "<!-- dx-autopilot-stop -->"
# The question is this one (`answered` acts only on an answer to it).
ASK_MARK = "<!-- dx-depends-ask -->"


# --- the G1 check -----------------------------------------------------------

def cycle(start, edges):
    """A circle through START in EDGES ({ref: [refs]}), as the list of refs
    in order back to START, or []. Pure; each node is walked once."""
    path, seen = [start], set()

    def walk(node):
        for nxt in edges.get(node) or []:
            if nxt == start:
                return path + [start]
            if nxt in seen:
                continue
            seen.add(nxt)
            path.append(nxt)
            got = walk(nxt)
            if got:
                return got
            path.pop()
        return []

    return walk(start)


SECRET_REASON = ("an entry under `Depends on` is in a repository that is private or cannot be read from here: "
                 "a public issue's text can name only public issues (a maintainer can link another on the issue's page)")


def check(home_ref, wanted, graph, owner=None, hidden=(), secret=()):
    """The reasons the relation of HOME_REF is refused (#1363 C6): WANTED,
    its blockers (the live ones and the `Depends on` ones), and GRAPH,
    {ref: {"exists": bool, "blocked_by": [refs]}} as read. HIDDEN, the refs
    in a private repository on a public issue, are named "an issue in a
    private repository"; SECRET, the `Depends on` entries of a public issue
    in a repository that is private or cannot be read, are refused with one
    reason that names none of them, the same whether they exist or not (no
    oracle on what a private repository holds). Pure."""
    home = parse(home_ref, "")[0]
    hidden = set(hidden)

    def name(r):
        return PRIVATE if r in hidden else short(r, home)

    reasons = []
    for r in wanted:
        if r == home_ref:
            reasons.append(f"{short(r, home)} is blocked by itself")
        elif not in_org(r, owner):
            reasons.append(f"{r} is outside the organisation: only its own repositories' issues can block one")
        elif not (graph.get(r) or {}).get("exists"):
            reasons.append(f"{name(r)} does not exist or cannot be read")
    if secret:
        reasons.append(SECRET_REASON)
    edges = {k: list(v.get("blocked_by") or []) for k, v in graph.items()}
    edges[home_ref] = list(wanted)
    loop = cycle(home_ref, edges) if home_ref not in wanted else []
    if loop:
        reasons.append("a circle: " + " → ".join(name(r) for r in loop))
    return reasons


# --- who may change it ------------------------------------------------------

def guard(sealed, live, events, may):
    """The sweep's guard (#1363 C7): LIVE against SEALED. EVENTS, the
    issue's timeline `blocked_by_added`/`blocked_by_removed` ({event, ref,
    actor}), oldest first, say who made each change; MAY(login) whether
    `who-decides` lets them. Returns {seal, undo: [{op, ref, actor}]}: the
    changes of a decider kept (the new seal), any other undone, an unknown
    actor too (fails closed). Pure."""
    added = [r for r in live if r not in sealed]
    removed = [r for r in sealed if r not in live]
    last = {}
    for e in events or []:
        if e.get("ref"):
            last[(e.get("event"), e.get("ref"))] = e.get("actor") or ""
    seal, undo = list(sealed), []
    for r in added:
        who = last.get(("blocked_by_added", r), "")
        if who and may(who):
            seal.append(r)
        else:
            undo.append({"op": "remove", "ref": r, "actor": who or "unknown"})
    for r in removed:
        who = last.get(("blocked_by_removed", r), "")
        if who and may(who):
            seal.remove(r)
        else:
            undo.append({"op": "add", "ref": r, "actor": who or "unknown"})
    return {"seal": seal, "undo": undo}


# --- #1347's marks ----------------------------------------------------------

def marks(text, home):
    """The refs of #1347's `dx-depends` marks in TEXT, in order. Pure."""
    out = []
    for n in MARK.findall(text or ""):
        r = ref(home, n)
        if r not in out:
            out.append(r)
    return out


def strip_marks(text):
    return MARK.sub("", text or "")


# --- reading GitHub ---------------------------------------------------------

class Reader:
    """Thin readers of GitHub's API: HOME's repository with GH_TOKEN, the
    others with DEPS_TOKEN when given. DX_API_FIXTURE stands in for it."""

    def __init__(self, home, fixture=None):
        self.home = home
        path = fixture if fixture is not None else os.environ.get("DX_API_FIXTURE")
        self.fixture = json.load(open(path, encoding="utf-8")) if path else None
        self.calls = []
        self._private = {}
        self.truncated = False

    def api(self, path, repo=None, method="GET", fields=()):
        self.calls.append([method, path] + list(fields))
        if os.environ.get("DX_API_CALLS"):
            with open(os.environ["DX_API_CALLS"], "a", encoding="utf-8") as fh:
                fh.write(json.dumps([method, path] + list(fields)) + "\n")
        if self.fixture is not None:
            if method != "GET":
                key = f"{method} {path}"
                if key in self.fixture and self.fixture[key] is None:
                    raise RuntimeError(f"HTTP 422 {key}")
                return self.fixture.get(key, {})
            if path not in self.fixture or self.fixture[path] is None:
                raise RuntimeError(f"HTTP 404 Not Found: {path}")
            if isinstance(self.fixture[path], str) and self.fixture[path].startswith("HTTP "):
                # A fixture's failed read other than a 404 (a 5xx, a rate limit).
                raise RuntimeError(f"{self.fixture[path]}: {path}")
            return self.fixture[path]
        env = dict(os.environ)
        if repo and repo.lower() != self.home.lower() and os.environ.get("DEPS_TOKEN"):
            env["GH_TOKEN"] = os.environ["DEPS_TOKEN"]
        args = ["gh", "api", "-X", method, path]
        for f in fields:
            # A number typed, any text raw (-F would read `@file`).
            args += ["-F" if re.fullmatch(r"[a-z_]+=[0-9]+", f) else "-f", f]
        out = subprocess.run(args, capture_output=True, text=True, env=env)
        if out.returncode != 0:
            raise RuntimeError(out.stderr.strip()[:300] or f"gh api {path} failed")
        return json.loads(out.stdout) if out.stdout.strip() else {}

    def relation(self, repo, number):
        """The refs that block REPO#NUMBER now, with their state."""
        got = self.api(f"repos/{repo}/issues/{number}/dependencies/blocked_by?per_page=100", repo)
        out = []
        for d in got or []:
            r = ref(repo_of(d, repo), d.get("number"))
            if r not in [o["ref"] for o in out]:
                out.append({"ref": r, "id": d.get("id"), "state": d.get("state"), "state_reason": d.get("state_reason")})
        return out

    def key(self, d):
        """What the seal holds for D ({ref, id}, a blocker of the home
        repository's issue): its ref, or `id:<id>` when the home repository
        is public and the blocker's is not known to be (C8: a public seal
        names no private repository). Raises when that id is missing."""
        brepo = (parse(d["ref"], self.home) or ("", 0))[0]
        if brepo.lower() == self.home.lower() or self.private(self.home) is True or self.private(brepo) is False:
            return d["ref"]
        if not d.get("id"):
            raise RuntimeError("a private blocker has no id to seal it by")
        return f"{KEY}{int(d['id'])}"

    def keyed(self, repo, number):
        """The relation as the seal holds it: [{ref, id, key, ...}]."""
        return [dict(d, key=self.key(d)) for d in self.relation(repo, number)]

    def private(self, repo):
        if repo not in self._private:
            try:
                self._private[repo] = bool(self.api(f"repos/{repo}", repo).get("private"))
            except RuntimeError:
                self._private[repo] = None if repo.lower() == self.home.lower() else True
        return self._private[repo]

    def closing(self, repo, number):
        if self.fixture is not None:
            return self.fixture.get(f"closing {repo}#{number}", [])
        owner, name = repo.split("/", 1)
        q = ("query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){issue(number:$n){"
             "closedByPullRequestsReferences(first:20,includeClosedPrs:true){nodes{number title merged "
             "mergeCommit{oid} labels(first:30){nodes{name}}}}}}}")
        got = self.api("graphql", repo, "POST", [f"query={q}", f"o={owner}", f"r={name}", f"n={number}"])
        nodes = ((((got.get("data") or {}).get("repository") or {}).get("issue") or {}).get("closedByPullRequestsReferences") or {}).get("nodes") or []
        return [{"number": n.get("number"), "title": n.get("title"), "merged": bool(n.get("merged")),
                 "sha": (n.get("mergeCommit") or {}).get("oid") or "",
                 "labels": [x.get("name") for x in ((n.get("labels") or {}).get("nodes") or [])]} for n in nodes]

    def reverted(self, repo, pr):
        q = f'repo:{repo} is:pr is:merged in:body "Reverts #{pr}"'
        if self.fixture is not None:
            items = self.fixture.get(f"reverts {repo}#{pr}", [])
        else:
            items = (self.api(f"search/issues?q={_quote(q)}", repo) or {}).get("items") or []
        return any(re.search(rf"\bReverts #{pr}\b", str(i.get("body") or "")) for i in items)

    def newest(self, repo):
        """The newest published vX.Y.Z tag of REPO, "" when it published none."""
        rels = self.api(f"repos/{repo}/releases?per_page=100", repo) or []
        tags = [r.get("tag_name") for r in rels if not r.get("draft") and not r.get("prerelease") and VERSION.match(str(r.get("tag_name") or ""))]
        return max(tags, key=lambda t: tuple(int(x) for x in VERSION.match(t).groups())) if tags else ""

    def publishes(self, repo):
        """Whether REPO has published a vX.Y.Z release (#1370). Its releases
        read with a token that cannot (DEPS_TOKEN reads issues and pull
        requests alone, so a private repository's releases answer 404) count
        as none: the merge is enough, as before, never a wait forever. Any
        other failed read (a 5xx, a rate limit, the network) is not known,
        and raises: the blocker is unreadable, waits, and the sweep reads it
        again, never a part started before its release."""
        try:
            return bool(self.newest(repo))
        except RuntimeError as err:
            if "HTTP 404" in str(err):
                return False
            raise

    def released(self, repo, sha):
        """Whether the newest published vX.Y.Z release of REPO carries SHA."""
        top = self.newest(repo)
        if not top or not sha:
            return False
        status = (self.api(f"repos/{repo}/compare/{top}...{sha}", repo) or {}).get("status")
        return status in ("behind", "identical")

    def blocker(self, r, depth=0, seen=None):
        """One blocker as `judge` reads it; unreadable when a read fails."""
        seen = seen if seen is not None else set()
        seen.add(r)
        repo, n = parse(r, self.home)
        b = {"ref": r, "private": self.private(repo)}
        try:
            issue = self.api(f"repos/{repo}/issues/{n}", repo)
            b["state"], b["state_reason"] = issue.get("state"), issue.get("state_reason")
            if str(b["state"]).lower() != "closed":
                return b
            prs = self.closing(repo, n)
            b["prs"] = prs
            merged = [p for p in prs if p.get("merged")]
            b["reverted"] = any(self.reverted(repo, p["number"]) for p in merged)
            if not prs and depth < MAX_DEPTH:
                parts = self.api(f"repos/{repo}/issues/{n}/sub_issues?per_page=100", repo) or []
                b["parts"] = [self.blocker(ref(repo_of(p, repo), p.get("number")), depth + 1, seen)
                              for p in parts if ref(repo_of(p, repo), p.get("number")) not in seen]
            central = org.CENTRAL
            if repo.lower() == central.lower() and self.home.lower() != central.lower() \
                    and any(released_type(p.get("title")) for p in merged):
                b["released"] = all(self.released(repo, p.get("sha")) for p in merged if released_type(p.get("title")))
            elif repo.lower() != self.home.lower() and any(released_type(p.get("title")) for p in merged) \
                    and split_part_of(issue.get("body")) and self.publishes(repo):
                # #1370: a part of another repository that publishes
                # releases, merged with a type a release carries: done once
                # its release carries the merge. Any other type never
                # brings a release, and its merge is enough.
                b["part"] = True
                b["released"] = all(self.released(repo, p.get("sha")) for p in merged if released_type(p.get("title")))
        except (RuntimeError, ValueError, KeyError) as err:
            return {"ref": r, "private": b.get("private"), "unreadable": str(err)[:200]}
        return b

    def graph(self, wanted):
        """{ref: {exists, blocked_by}} from WANTED, up to MAX_NODES."""
        out, todo = {}, list(wanted)
        while todo and len(out) < MAX_NODES:
            r = todo.pop(0)
            if r in out:
                continue
            repo, n = parse(r, self.home)
            if not in_org(r, self.home.split("/")[0]):
                out[r] = {"exists": False, "blocked_by": []}
                continue
            try:
                self.api(f"repos/{repo}/issues/{n}", repo)
                rel = [d["ref"] for d in self.relation(repo, n)]
                out[r] = {"exists": True, "blocked_by": rel}
                todo += [x for x in rel if x not in out]
            except RuntimeError:
                out[r] = {"exists": False, "blocked_by": []}
        # Stopped at MAX_NODES with more to read: the check says so.
        self.truncated = any(r not in out for r in todo)
        return out

    def timeline(self, repo, number):
        """The relation's changes on the timeline: [{event, ref, actor}],
        every page of it (a busy issue's change sits past the first 100
        events). Raises when a page cannot be read or there are more than
        MAX_PAGES: a partial read never counts as an unknown actor."""
        got, page = [], 1
        while True:
            path = f"repos/{repo}/issues/{number}/timeline?per_page=100" + (f"&page={page}" if page > 1 else "")
            chunk = self.api(path, repo) or []
            if not isinstance(chunk, list):
                raise RuntimeError(f"the timeline's page {page} is not a list")
            got += chunk
            if len(chunk) < 100:
                break
            if page >= MAX_PAGES:
                raise RuntimeError(f"the timeline has more than {MAX_PAGES * 100} events: it was not read whole")
            page += 1
        out = []
        for e in got:
            if e.get("event") in ("blocked_by_added", "blocked_by_removed"):
                # GitHub's REST timeline names the other issue `blocked_by`
                # (#1766); the other keys stay as fallbacks.
                other = e.get("blocked_by") or e.get("blocking_issue") or e.get("blocked_by_issue") or e.get("issue") or {}
                r = ref(repo_of(other, repo), other["number"]) if other.get("number") else ""
                r = self.key({"ref": r, "id": other.get("id")}) if r else ""
                out.append({"event": e["event"], "ref": r, "actor": (e.get("actor") or {}).get("login") or ""})
        return out

    def link(self, repo, number, r, remove=False, bid=None):
        if str(r).startswith(KEY):
            bid = bid or int(str(r)[len(KEY):])
        else:
            brepo, n = parse(r, self.home)
            bid = bid or self.api(f"repos/{brepo}/issues/{n}", brepo).get("id")
        if not bid:
            raise RuntimeError(f"{r} has no id")
        if remove:
            return self.api(f"repos/{repo}/issues/{number}/dependencies/blocked_by/{bid}", repo, "DELETE")
        return self.api(f"repos/{repo}/issues/{number}/dependencies/blocked_by", repo, "POST", [f"issue_id={bid}"])


def _quote(text):
    from urllib.parse import quote
    return quote(text, safe="")


def repo_of(d, default):
    """owner/name of an issue as the REST API gives it (repository_url)."""
    u = str(d.get("repository_url") or "")
    m = re.search(r"/repos/([^/]+/[^/]+)$", u)
    return m.group(1) if m else default


def split_part_of(body):
    """The parent a part's BODY names (split.part_of), "" when it is no part's."""
    return _load("split_depends", "split.py").part_of(body)


def receipts():
    return _load("receipts", "receipts.py")


def blockers(reader, repo, number, sealed=None):
    """The entries of REPO#NUMBER's blockers not done; one `changed` first
    when the live relation is not the SEALED one. Raises when the relation
    cannot be read."""
    rel = reader.relation(repo, number)
    public = reader.private(repo) is not True
    out = []
    if sealed is not None and changed(sealed, [reader.key(d) for d in rel]):
        out.append({"ref": "", "why": "changed", "name": UNREAD})
    out += entries([reader.blocker(d["ref"]) for d in rel], repo, public)
    return out


def milestone_blockers(reader, repo, number, lane_label="lane:release"):
    """The open issues on the milestone of REPO#NUMBER (a release issue,
    #1442), as `blockers`' entries (why: milestone), never the issue itself,
    a pull request, or another issue labelled LANE_LABEL; [] when it is on
    no milestone. Read again at every check, so an issue added to the
    milestone later is waited for too. Raises when a read fails."""
    me = reader.api(f"repos/{repo}/issues/{number}", repo) or {}
    ms = (me.get("milestone") or {}).get("number")
    if not ms:
        return []
    got, page = [], 1
    while True:
        path = f"repos/{repo}/issues?milestone={int(ms)}&state=open&per_page=100" + (f"&page={page}" if page > 1 else "")
        chunk = reader.api(path, repo) or []
        if not isinstance(chunk, list):
            raise RuntimeError(f"the milestone's page {page} is not a list")
        got += chunk
        if len(chunk) < 100:
            break
        if page >= MAX_PAGES:
            raise RuntimeError(f"the milestone has more than {MAX_PAGES * 100} open issues: it was not read whole")
        page += 1
    out = []
    for i in got:
        n = i.get("number")
        names = [str((x or {}).get("name") if isinstance(x, dict) else x) for x in i.get("labels") or []]
        if not n or int(n) == int(number) or "pull_request" in i or lane_label in names:
            continue
        r = ref(repo, n)
        if r not in [e["ref"] for e in out]:
            out.append({"ref": r, "why": "milestone", "name": short(r, repo)})
    return out


# --- the self-test -------------------------------------------------------------

def self_test():
    failed = 0

    def check_(name, got, want):
        nonlocal failed
        print(("ok   " if got == want else "FAIL ") + name + ("" if got == want else f": got {got!r}, want {want!r}"))
        failed |= got != want

    h = "o/r"
    check_("refs: #n, owner/repo#n, and not a ref", (parse("#7", h), parse("o/x#3", h), parse("x#3", h), parse("#7; rm", h)),
           (("o/r", 7), ("o/x", 3), None, None))
    check_("depends on: the heading's entries, a bad one said",
           depends_on("### Depends on\n\n- #7\n- o/x#3 (its API)\n- soon\n\n### Problem\n\n#9\n", h), (["o/r#7", "o/x#3"], ["soon"]))
    done = {"ref": "o/r#7", "state": "closed", "state_reason": "completed", "prs": []}
    check_("done: closed as completed", judge(done, h, "o/.github"), ("done", ""))
    check_("not planned asks", judge({**done, "state_reason": "not_planned"}, h, "o/.github"), ("ask", "not planned"))
    check_("reopened asks", judge({**done, "state": "open", "state_reason": "reopened"}, h, "o/.github"), ("ask", "reverted"))
    check_("an autopilot pull request unmerged waits",
           judge({**done, "prs": [{"merged": False, "labels": ["autopilot"]}]}, h, "o/.github"), ("wait", "pull request"))
    check_("a part open holds its parent", judge({**done, "parts": [{**done, "state": "open"}]}, h, "o/.github"), ("wait", "open"))
    gone = {**done, "ref": "o/r#8", "state_reason": "not_planned"}
    check_("a dropped part counts for nothing, alone, beside a done one or in a part of a part",
           [judge({**done, "parts": parts}, h, "o/.github") for parts in ([gone], [done, gone], [{**done, "parts": [gone]}])],
           [("done", "")] * 3)
    check_("a dropped part beside one still open, reopened or unreadable: that one holds the parent",
           [judge({**done, "parts": [gone, {**done, **other}]}, h, "o/.github")
            for other in ({"state": "open"}, {"state": "open", "state_reason": "reopened"}, {"unreadable": "HTTP 500"})],
           [("wait", "open"), ("ask", "reverted"), ("wait", "unreadable")])
    check_("a part closed as a duplicate still asks", judge({**done, "parts": [{**gone, "state_reason": "duplicate"}]}, h, "o/.github"),
           ("ask", "not planned"))
    feat = {**done, "ref": "o/.github#4", "prs": [{"merged": True, "title": "feat: x", "labels": []}]}
    check_("a feat of the engine waits for its release elsewhere, not at home",
           (judge(feat, h, "o/.github"), judge({**feat, "released": True}, h, "o/.github"), judge(feat, "o/.github", "o/.github"),
            judge({**feat, "prs": [{"merged": True, "title": "docs: x"}]}, h, "o/.github")),
           (("wait", "release"), ("done", ""), ("done", ""), ("done", "")))
    part = {"ref": "o/x#4", "state": "closed", "state_reason": "completed", "part": True, "prs": [{"merged": True, "title": "fix: a"}]}
    check_("#1370 a part of another repository waits for its release, not at home, nor of a type no release carries",
           (judge(part, h), judge({**part, "released": True}, h), judge(part, "o/x"), judge({**part, "part": False}, h),
            judge({**part, "prs": [{"merged": True, "title": "docs: a"}]}, h)),
           (("wait", "release"), ("done", ""), ("done", ""), ("done", ""), ("done", "")))
    check_("released types", [released_type(t) for t in ("feat: a", "fix(x): a", "docs!: a", "docs: a", "chore: a")], [True, True, True, False, False])
    check_("a circle named in order", check("o/r#3", ["o/x#4"], {"o/x#4": {"exists": True, "blocked_by": ["o/r#3"]}}, "o"),
           ["a circle: #3 → o/x#4 → #3"])
    check_("itself, missing, outside", check("o/r#3", ["o/r#3", "o/r#5", "z/y#1"], {}, "o"),
           ["#3 is blocked by itself", "#5 does not exist or cannot be read",
            "z/y#1 is outside the organisation: only its own repositories' issues can block one"])
    check_("a public issue's private entry: one reason, naming nothing; a private node of a circle unnamed",
           (check("o/r#3", ["o/x#4"], {}, "o", secret=["o/p#1"]),
            check("o/r#3", ["o/p#4"], {"o/p#4": {"exists": True, "blocked_by": ["o/r#3"]}}, "o", hidden=["o/p#4"])),
           ([ "o/x#4 does not exist or cannot be read", SECRET_REASON], [f"a circle: #3 → {PRIVATE} → #3"]))
    check_("guard: a decider's change sealed, another's and an unknown one undone",
           guard(["o/r#1", "o/r#2"], ["o/r#2", "o/r#9"], [{"event": "blocked_by_removed", "ref": "o/r#1", "actor": "eve"},
                                                          {"event": "blocked_by_added", "ref": "o/r#9", "actor": "boss"}], lambda w: w == "boss"),
           {"seal": ["o/r#1", "o/r#2", "o/r#9"], "undo": [{"op": "add", "ref": "o/r#1", "actor": "eve"}]})
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        fx = os.path.join(tmp, "api.json")
        with open(fx, "w", encoding="utf-8") as fh:
            json.dump({"repos/o/r": {"private": False}, "repos/o/r/issues/5/timeline?per_page=100": [
                {"event": "blocked_by_added", "actor": {"login": "boss"},
                 "blocked_by": {"id": 42, "number": 42, "repository_url": "https://api.github.com/repos/o/r"}}]}, fh)
        check_("#1766 timeline: the REST shape's `blocked_by` names the blocker",
               Reader(h, fixture=fx).timeline(h, 5), [{"event": "blocked_by_added", "ref": "o/r#42", "actor": "boss"}])
    check_("private: unnamed on a public issue", (label("o/p#1", True, True), label("o/p#1", False, True), ask_key("o/p#1", True, True).startswith("private:")),
           (PRIVATE, "o/p#1", True))
    check_("wait words: a #1347 board's number and a ref", (wait_words([7], h)[0], wait_words(["#7"], h)[0], "https://github.com/o/r/issues/7" in wait_words(["o/r#7"], h)[1]),
           ("#7", "#7", True))
    check_("the answer's choice: explicit, its first line alone",
           [choice(t) for t in ("Go on without it.", "drop it", "go on, or drop?", "yes", "`go on`\n\nthanks", "drop the second column",
                                "We should go on with the plan.", "")],
           ["go on", "drop", None, None, "go on", None, None, None])
    check_("the question names no private blocker and says both answers",
           ("o/p" not in ask_text(wait_words([{"ref": "o/p#1", "why": "not planned", "name": PRIVATE}], h)[1], "x"),
            "`go on`" in ask_text("w", "x"), ask_text("w", "x").startswith(STOP)), (True, True, True))
    class _R:
        def api(self, path, repo=None):
            return {"repos/o/r/issues/5": {"milestone": {"number": 2}},
                    "repos/o/r/issues?milestone=2&state=open&per_page=100": [
                        {"number": 5}, {"number": 6, "labels": [{"name": "bug"}]}, {"number": 8, "labels": [{"name": "lane:release"}]},
                        {"number": 9, "pull_request": {}}]}[path]
    check_("#1442 milestone: its open issues, never itself, a pull request or another release issue",
           milestone_blockers(_R(), h, 5), [{"ref": "o/r#6", "why": "milestone", "name": "#6"}])
    check_("#1442 milestone: its words name it by its URL", "https://github.com/o/r/issues/6" in wait_words([{"ref": "o/r#6", "why": "milestone", "name": "#6"}], h)[1], True)
    check_("marks", (marks("<!-- dx-g1 -->\n<!-- dx-depends: #7 -->\ntext", h), strip_marks("a\n<!-- dx-depends: #7 -->\nb")), (["o/r#7"], "a\nb"))
    return 1 if failed else 0


# --- the commands ------------------------------------------------------------

def _out(**kv):
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            for k, v in kv.items():
                fh.write(f"{k}={v}\n")


def _deciders_may(repo, number):
    def may(login):
        env = dict(os.environ, GITHUB_REPOSITORY=repo, NUMBER=str(number))
        got = subprocess.run([sys.executable, os.path.join(HERE, "deciders.py"), "may", "accepted", login],
                             capture_output=True, text=True, env=env)
        # 0 is yes; 1 with its reason on stdout is a definite no. Anything
        # else, 2 (who decides unreadable), 3 (rate limit), 64 (bad call)
        # or a crash (exit 1, nothing said), is no answer about anyone, so
        # the guard undoes nothing (the review of #1394: a decider's change
        # was undone on a failed read).
        if got.returncode == 0 or (got.returncode == 1 and got.stdout.strip() and "Traceback" not in got.stderr):
            return got.returncode == 0
        raise RuntimeError(f"who decides could not be read (deciders.py exit {got.returncode}): {(got.stdout + got.stderr).strip()[:150]}")
    return may


def main(argv):
    if argv[:1] == ["--test"]:
        return self_test()
    mode = argv[0] if argv else ""
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    number = int(os.environ.get("NUMBER", "0") or 0)
    if not REF.match(f"{repo}#{number}") or not number:
        print("depends.py: GITHUB_REPOSITORY and NUMBER are needed", file=sys.stderr)
        return 64
    reader = Reader(repo)
    me = ref(repo, number)
    if mode == "blockers":
        try:
            rec = receipts()
            sealed = rec.sealed_depends(repo, number)
            print(json.dumps(blockers(reader, repo, number, sealed)))
        except (RuntimeError, ValueError, OSError, KeyError) as err:
            print(f"::warning::{me}'s dependencies could not be read: {str(err)[:200]}", file=sys.stderr)
            return 2
        return 0
    if mode == "live":
        try:
            print(json.dumps([d["key"] for d in reader.keyed(repo, number)]))
        except RuntimeError as err:
            print(f"::warning::{me}'s dependencies could not be read: {str(err)[:200]}", file=sys.stderr)
            return 2
        return 0
    if mode == "repos":
        try:
            live = [d["ref"] for d in reader.relation(repo, number)]
        except RuntimeError as err:
            print(f"::warning::{me}'s dependencies could not be read: {str(err)[:200]}", file=sys.stderr)
            return 2
        if os.environ.get("BODY"):
            # The G1 check reads its `Depends on` ones too, before they are
            # linked. Any author writes that text: on a public issue, it
            # names only public repositories (read with the issue's own
            # token, which reads no private one), so it never widens the
            # read token to a private repository (no oracle).
            public = reader.private(repo) is not True
            for r in depends_on(open(os.environ["BODY"], encoding="utf-8").read(), repo)[0]:
                if not public or reader.private(parse(r, repo)[0]) is False:
                    live.append(r)
        names = sorted({parse(r, repo)[0].split("/")[1] for r in live if in_org(r, repo.split("/")[0]) and parse(r, repo)[0].lower() != repo.lower()})
        print(" ".join(names))
        return 0
    if mode == "check":
        body = open(os.environ["BODY"], encoding="utf-8").read() if os.environ.get("BODY") else ""
        refs, bad = depends_on(body, repo)
        # The fit check's model-found dependencies (EXTRA), linked the same way.
        for x in (os.environ.get("EXTRA") or "").split():
            r = norm(x, repo)
            if r and r not in refs:
                refs.append(r)
        try:
            live = [d["ref"] for d in reader.relation(repo, number)]
        except RuntimeError as err:
            live, bad = [], bad + [f"(its relation could not be read: {str(err)[:120]})"]
        owner = repo.split("/")[0]
        public = reader.private(repo) is not True
        # On a public issue, the text's entries in another repository that
        # is private or cannot be read are refused, unread, with one reason
        # that names none (the same for one that exists and one that does
        # not); the live relation, which only a writer links, is read.
        secret = [r for r in refs if public and r not in live and in_org(r, owner)
                  and parse(r, repo)[0].lower() != repo.lower() and reader.private(parse(r, repo)[0]) is not False]
        wanted = live + [r for r in refs if r not in live and r not in secret]
        graph = reader.graph([r for r in wanted if r != me])
        hidden = [r for r in set(graph) | set(wanted) if public and in_org(r, owner) and parse(r, repo)[0].lower() != repo.lower()
                  and reader.private(parse(r, repo)[0]) is True]
        reasons = [f"`{b}` under `{HEADING}` is not an issue (`#12` or `owner/repo#12`)" for b in bad] + check(me, wanted, graph, owner, hidden, secret)
        if reader.truncated:
            reasons.append(f"its dependencies reach more than {MAX_NODES} issues: they were not read whole, so a circle cannot be ruled out")
        link = [r for r in refs if r not in live and r != me and r not in secret]
        print(json.dumps({"link": link, "refused": reasons}))
        _out(refused=json.dumps(reasons), link=" ".join(link))
        return 1 if reasons else 0
    if mode == "link":
        failed = []
        for r in (os.environ.get("LINK") or "").split():
            if not parse(r, repo):
                failed.append(r[:80])
                continue
            try:
                reader.link(repo, number, norm(r, repo))
                print(f"{me} is blocked by {short(norm(r, repo), repo)}.")
            except RuntimeError as err:
                failed.append(short(norm(r, repo), repo))
                print(f"::warning::{me}: GitHub refused the dependency on {short(norm(r, repo), repo)}: {str(err)[:200]}", file=sys.stderr)
        if failed:
            print("GitHub refused the dependency on " + ", ".join(failed))
            return 1
        return 0
    if mode == "guard":
        rec = receipts()
        try:
            sealed = rec.sealed_depends(repo, number)
            if sealed is None:
                print(f"{me}: no relation sealed; nothing to guard.")
                return 0
            live = [d["key"] for d in reader.keyed(repo, number)]
            if not changed(sealed, live):
                return 0
            try:
                events = reader.timeline(repo, number)
            except RuntimeError as err:
                # Undo nothing on a partial read: a decider's change could be
                # past it. The start still waits while the relation is not the
                # sealed one, and the next sweep reads it again.
                print(f"::warning::{me}: its timeline could not be read whole ({str(err)[:120]}): nothing is undone; its start waits.", file=sys.stderr)
                return 2
            got = guard(sealed, live, events, _deciders_may(repo, number))
        except (RuntimeError, ValueError, OSError) as err:
            print(f"::warning::{me}: its relation could not be guarded: {str(err)[:200]}", file=sys.stderr)
            return 2
        failed = 0
        for u in got["undo"]:
            try:
                reader.link(repo, number, u["ref"], remove=u["op"] == "remove")
                print(f"::warning::{me}: {u['actor']} does not decide here: their change of {short(u['ref'], repo)} is undone.")
            except RuntimeError as err:
                failed = 2
                print(f"::warning::{me}: the change of {short(u['ref'], repo)} could not be undone: {str(err)[:200]}", file=sys.stderr)
        if set(got["seal"]) != set(sealed):
            rec.seal_depends(repo, number, got["seal"], "guard")
        return failed
    if mode == "ask":
        # #1363 C3: next-step's step (STEP, JSON) asks whoever decides here,
        # once while the board's `dependency_asked` holds the same key.
        step = json.loads(os.environ.get("STEP") or "{}")
        key = str(step.get("ask") or "")
        if not key:
            return 0
        rec = [sys.executable, os.path.join(HERE, "receipts.py"), "state"]
        got = subprocess.run(rec + ["get", "dependency_asked"], capture_output=True, text=True)
        if got.returncode not in (0,):
            print(f"::warning::{me}'s board could not be read: nothing is asked now; the sweep asks again.", file=sys.stderr)
            return 2
        if (json.loads(got.stdout or "null") or "") == key:
            print(f"{me}: already asked about this blocker.")
            return 0
        who = subprocess.run([sys.executable, os.path.join(HERE, "deciders.py"), "who", "answer"], capture_output=True, text=True)
        who = who.stdout.strip() if who.returncode == 0 and who.stdout.strip() else "whoever decides here"
        # Recorded first, so a board that cannot be written asks nothing
        # (no question posted every pass); a post that fails clears it.
        wrote = subprocess.run(rec + ["set", f"dependency_asked={json.dumps(key)}"], capture_output=True, text=True)
        if wrote.returncode != 0:
            print(f"::warning::{me}: its board could not record the question ({(wrote.stderr or '').strip()[:120]}): nothing is asked now; the sweep asks again.", file=sys.stderr)
            return 2
        try:
            reader.api(f"repos/{repo}/issues/{number}/comments", repo, "POST", [f"body={ask_text(str(step.get('why') or ''), who)}"])
        except RuntimeError as err:
            subprocess.run(rec + ["set", "dependency_asked="], capture_output=True, text=True)
            print(f"::warning::{me}: the question could not be posted ({str(err)[:120]}): the sweep asks again.", file=sys.stderr)
            return 2
        print(f"{me}: whoever decides here is asked about its blocker.")
        return 0
    if mode == "answered":
        # #1363 C3: a decider's answer (ANSWER, its text) to that question:
        # `go on` takes the blockers not planned or reverted off (the seal
        # too), `drop` closes the issue as not planned.
        # It acts only when the question answered (QUESTION, the body of
        # the engine's last `dx-autopilot-stop` comment) is this one, a
        # blocker still asks it, and the answer is an explicit one.
        state = [sys.executable, os.path.join(HERE, "receipts.py"), "state"]
        asked = subprocess.run(state + ["get", "dependency_asked"], capture_output=True, text=True)
        if asked.returncode != 0 or not json.loads(asked.stdout or "null"):
            print(f"{me}: nothing was asked about its blockers.")
            return 0
        if ASK_MARK not in (os.environ.get("QUESTION") or ""):
            print(f"{me}: the answer is to another question than its blockers': nothing changes.")
            return 0
        what = choice(os.environ.get("ANSWER"))
        if not what:
            print(f"{me}: the answer is neither `go on` nor `drop` alone: nothing changes.")
            return 0
        rec = receipts()
        try:
            rel = reader.keyed(repo, number)
            read = [(d, reader.blocker(d["ref"])) for d in rel]
            gone = [d for d, b in read if judge(b, repo)[0] == "ask"]
            if not gone and any(b.get("unreadable") for _, b in read):
                # A blocker this token cannot read (the review of #1394: a
                # private one in another repository, read without
                # DEPS_TOKEN) is "could not tell", never a stale question:
                # the question stays, and the next answer is read again.
                print(f"::warning::{me}: a blocker could not be read: the answer is not applied, the question stays.", file=sys.stderr)
                return 2
            if not gone:
                # The question is stale: its blocker was done, or taken off.
                subprocess.run(state + ["set", "dependency_asked="], capture_output=True, text=True)
                print(f"{me}: no blocker asks the question any more: nothing changes.")
                return 0
            if what == "drop":
                reader.api(f"repos/{repo}/issues/{number}", repo, "PATCH", ["state=closed", "state_reason=not_planned"])
                print(f"{me}: dropped, closed as not planned.")
            else:
                # Sealed first (the review of #1394): a removal the seal
                # does not hold yet is one the guard would put back.
                sealed = rec.sealed_depends(repo, number)
                left = [d["key"] for d in rel if d not in gone]
                rec.seal_depends(repo, number, [r for r in (sealed if sealed is not None else left) if r not in [d["key"] for d in gone]], "answer")
                for d in gone:
                    reader.link(repo, number, d["ref"], remove=True, bid=d.get("id"))
                print(f"{me}: it goes on without {len(gone)} of its blockers.")
        except (RuntimeError, ValueError, OSError) as err:
            print(f"::warning::{me}: the answer could not be applied: {str(err)[:200]}", file=sys.stderr)
            return 2
        subprocess.run(state + ["set", "dependency_asked="], capture_output=True, text=True)
        return 0
    if mode == "migrate":
        body = os.environ.get("COMMENT_BODY")
        if body is None:
            print("depends.py migrate: COMMENT_BODY is needed", file=sys.stderr)
            return 64
        refs = marks(body, repo)
        if not refs:
            return 0
        rec = receipts()
        try:
            rel = reader.keyed(repo, number)
            live = [d["key"] for d in rel]
            for r in refs:
                if r not in [d["ref"] for d in rel]:
                    reader.link(repo, number, r)
            sealed = rec.sealed_depends(repo, number)
            # The seal takes the marks; the live relation only when nothing
            # was sealed yet, so a pending change by someone who does not
            # decide here is left to the guard, not sealed with them.
            rec.seal_depends(repo, number, sorted(set((sealed if sealed is not None else live) + refs)), "migrate")
        except (RuntimeError, ValueError, OSError) as err:
            print(f"::warning::{me}: its #1347 marks could not be written as its relation: {str(err)[:200]}", file=sys.stderr)
            return 2
        cid = os.environ.get("COMMENT_ID")
        if cid:
            reader.api(f"repos/{repo}/issues/comments/{int(cid)}", repo, "PATCH", [f"body={strip_marks(body)}"])
        print(f"{me}: its marks are its relation now: " + " ".join(short(r, repo) for r in refs))
        return 0
    print(__doc__, file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
