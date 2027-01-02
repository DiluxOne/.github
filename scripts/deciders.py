#!/usr/bin/env python3
"""Who decides (#588): whose word steers the autopilot, and who may add
`accepted`, `autopilot:continue`, `/coauthor` and `/uncoauthor`.

The setting `who-decides` is org.yml's, with a repository's exception in
repos.yml (`repos.<name>.who-decides`); `codeowners` when neither says:

  codeowners  the code owners of the files the change touches, from the
              repository's CODEOWNERS on its default branch (.github/,
              the root, docs/; the last rule that matches a file wins). The
              files are the diff of the open pull request that closes the
              issue when the autopilot opened it (never a person's), else
              the Spec's `Spec: files` while its seal (receipts.py
              seal-spec) still matches it, else the catch-all's (`*`)
              owners; with none of those, `writers`. A repository with no
              CODEOWNERS file is `writers`. Only people named in it count:
              a team (`@org/team`) decides nothing, and a file only teams
              own lets nobody but an admin decide (it fails closed).
  acceptor    whoever gave the newest acceptance (its seal's `accepted_by`);
              before any, anyone with write access gives the first one.
  writers     anyone with write access, as before #588.

Every value needs each action's own floor too, read live: write access
(`admin`, `maintain`, `write`) to answer, accept and continue; `maintain`
or `admin` to correct the credits. A value only narrows the floor, never
widens it. An admin always decides: they can change the setting anyway.

  deciders.py setting            the value in force for GITHUB_REPOSITORY
  deciders.py may ACTION LOGIN   exit 0 when LOGIN may (ACTION: answer,
                                 accepted, continue, credits), 1 when not;
                                 prints why, naming who may
  deciders.py list ACTION [--whole]
                                 the logins on stdin (one per line) that
                                 may, one per line; one whose role could not
                                 be read is warned about on stderr and left
                                 out (#2021). With --whole, for a caller that
                                 concludes something from a login that is not
                                 in the list, it is the whole list or exit 2
  deciders.py who ACTION         who may, in words, for the bot's comment
  deciders.py --test             self-test

Environment: GH_TOKEN; GITHUB_REPOSITORY (owner/name); NUMBER (the issue);
PR (its pull request, when the caller knows it; else the open one that
closes the issue); DX_TEST_LOGIN (the test identity, its token's owner,
#739: it decides only in the test repository; unset, nobody is refused as
it). DX_ORG_YML and DX_REPOS_YML stand in for org.yml and
repos.yml, and DECIDERS_FIXTURE (a JSON file: roles, codeowners, files,
acceptor) for GitHub, in the self-test. Exit 2 when what decides could not
be read: the caller refuses, never takes it for yes; a person's permission
GitHub did not answer (#1977: a 5xx, a 401, no answer at all, a 200 whose
body is not JSON or has no `role_name`, but for `permission` `none` with an
empty `role_name`, #2021: no role, an answer) is read up to 3 times,
DX_SERVER_BACKOFF seconds (5) after the first and twice that after the
second, and then is that too, never "no access". A `list` with no --whole
goes on past such a login, and is exit 2 only when it printed nobody or at
the UNREAD_MAX-th one (#2021). Exit 3 when a read
got GitHub's API rate limit (#1200: a 403 or 429 whose headers say no call
is left, or to retry after a while; a 403 without them is a denial), with
`rate_limited=<reset, epoch seconds>` as its last line: no answer about
anyone, so the caller keeps the label and reads again after the reset.
"""
import base64
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")

VALUES = ("codeowners", "acceptor", "writers")
DEFAULT = "codeowners"
WRITE = ("admin", "maintain", "write")
MAINTAIN = ("admin", "maintain")
# Each action's floor (#588, choice 4a): `writers` widens none of them.
FLOORS = {"answer": WRITE, "accepted": WRITE, "continue": WRITE, "credits": MAINTAIN}
WHAT = {"answer": "answer the autopilot", "accepted": "add `accepted`", "continue": "add `autopilot:continue`",
        "credits": "correct the credits (`/coauthor`, `/uncoauthor`)"}
# Where GitHub reads a CODEOWNERS file, in its order.
CODEOWNERS = (".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS")


# --- the setting -----------------------------------------------------------

def setting(org_conf, repos_conf, name):
    """`who-decides` for repository NAME: its repos.yml entry, else
    org.yml's, else `codeowners`. An unknown value is an error, never a
    guess."""
    sys.path.insert(0, HERE)
    import repos_conf as rc
    value = rc.value(repos_conf or {}, name, "who-decides")
    if value is None:
        value = (org_conf or {}).get("who-decides")
    value = DEFAULT if value is None else value
    if value not in VALUES:
        raise ValueError(f"who-decides is {value!r}: one of {', '.join(VALUES)}")
    return value


# --- CODEOWNERS (pure) -------------------------------------------------------

def parse_codeowners(text):
    """[(pattern, [owners])], in the file's order. A line's `#` starts a
    comment; a pattern with no owner says the files have none."""
    rules = []
    for line in (text or "").splitlines():
        line = re.sub(r"(^|\s)#.*$", "", line).strip()
        if not line:
            continue
        parts = line.split()
        rules.append((parts[0], parts[1:]))
    return rules


def _glob(pattern):
    """GitHub's CODEOWNERS pattern as a regular expression over a path from
    the repository's root (gitignore's rules, without `!` and `[ ]`)."""
    anchored = pattern.startswith("/") or "/" in pattern.strip("/")
    directory = pattern.endswith("/")
    p = pattern.strip("/")
    out, i = [], 0
    while i < len(p):
        if p.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif p.startswith("/**", i) and i + 3 == len(p):
            out.append("/.*")
            i += 3
        elif p.startswith("**", i):
            out.append(".*")
            i += 2
        elif p[i] == "*":
            out.append("[^/]*")
            i += 1
        elif p[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(p[i]))
            i += 1
    head = "^" if anchored else "^(?:.*/)?"
    # A name with no wildcard in its last part may be a directory, and owns
    # what is under it; `docs/*` owns only what is directly in docs/, as
    # GitHub says, never docs/a/b.md.
    last = p.rsplit("/", 1)[-1]
    tail = "/.*$" if directory else ("$" if "*" in last or "?" in last else "(?:/.*)?$")
    return re.compile(head + "".join(out) + tail)


def matches(pattern, path):
    return bool(_glob(pattern).match(path.lstrip("/")))


def owners_of(rules, path):
    """The owners of PATH: the last rule that matches it wins."""
    found = []
    for pattern, owners in rules:
        if matches(pattern, path):
            found = owners
    return found


def people(owners):
    """The logins among owners (lowercase): never a team nor an e-mail."""
    return {o[1:].lower() for o in owners if o.startswith("@") and "/" not in o}


def teams(owners):
    return {o for o in owners if o.startswith("@") and "/" in o}


def catch_all(rules):
    """The owners of the catch-all rule (`*`), the last one, if any."""
    return next((o for p, o in reversed(rules) if p in ("*", "/*", "**", "/**")), [])


def sealed_spec_files(body, spec_seal, live_sha):
    """The Spec's files only when its seal covers it: SPEC_SEAL (the newest
    seal-spec receipt, or None) names LIVE_SHA, the Spec's hash now. A Spec
    with no seal, or edited since, names nothing: anyone who may edit the
    body could otherwise name a file they own and decide."""
    if not spec_seal or not live_sha or spec_seal.get("spec_sha256") != live_sha:
        return []
    return spec_files(body)


def by_autopilot(author):
    """Whether a pull request's diff counts: only when the autopilot
    (dilux-bot) opened it. A person's pull request that closes the issue
    could touch only files its author owns and make them a decider."""
    sys.path.insert(0, HERE)
    import org
    return (author or "").lower() in {a.lower() for a in (org.APP, org.BOT, f"app/{org.APP}")}


def spec_files(body):
    """The paths the Spec's `Spec: files` names, one per line: the first
    word of each, or what its backticks hold; a function it names
    (`path::function`, #1512) gives its path, once."""
    out = []
    for entry in spec_entries(body):
        path = entry.split("::", 1)[0]
        if path and path not in out:
            out.append(path)
    return out


def spec_entries(body):
    """The Spec's `Spec: files` lines as they are (#1512): a path, or a
    function of a Python file as `path::function`, the first word of each
    line or what its backticks hold."""
    out = []
    m = re.search(r"^### Spec: files\s*$(.*?)(?=^### |\Z)", body or "", re.M | re.S)
    for line in (m.group(1) if m else "").splitlines():
        line = line.strip().lstrip("-*").strip()
        if not line:
            continue
        tick = re.match(r"`([^`]+)`", line)
        word = tick.group(1) if tick else line.split()[0].rstrip(",;:")
        if word and not word.startswith("("):
            out.append(word)
    return out


# --- the decision (pure) -----------------------------------------------------

def who_may(value, action, owners=(), acceptor=""):
    """Who may do ACTION, in words, for the comment that refuses someone."""
    floor = "the maintain or admin role" if FLOORS[action] == MAINTAIN else "write access"
    if value == "codeowners" and owners:
        return f"the code owners of what it touches ({', '.join('@' + o for o in sorted(owners))}) with {floor}, or an admin"
    if value == "codeowners":
        return "an admin: the code owners of what it touches are only teams, which decide nothing here (who-decides in org.yml or repos.yml)"
    if value == "acceptor" and acceptor:
        return f"@{acceptor}, who accepted it, with {floor}, or an admin"
    return f"anyone with {floor} to the repository"


def decide(value, action, login, role, codeowners=None, files=(), acceptor=""):
    """Whether LOGIN (with ROLE on the repository, read live) may do ACTION
    under `who-decides` VALUE: {ok, value, why, who}. CODEOWNERS is the
    file's text, None when the repository has none; FILES the change's;
    ACCEPTOR the newest seal's `accepted_by`. Pure."""
    effective = "writers" if value == "codeowners" and codeowners is None else value
    owners, only_teams = set(), False
    if effective == "codeowners":
        rules = parse_codeowners(codeowners)
        listed = [owners_of(rules, f) for f in files]
        owners = set().union(*(people(o) for o in listed)) if listed else set()
        if not owners and any(teams(o) for o in listed):
            only_teams = True
        elif not owners:
            # Nothing touched yet, or no owner of what is: the catch-all's.
            owners = people(catch_all(rules))
            only_teams = not owners and bool(teams(catch_all(rules)))
            if not owners and not only_teams:
                effective = "writers"
    if effective == "acceptor" and not acceptor:
        # The first acceptance (#588, choice 2a): anyone with write.
        effective = "writers"
    who = who_may(effective, action, owners, acceptor)
    me = (login or "").lower()
    out = {"value": value, "who": who}
    if role not in FLOORS[action]:
        had = "no" if role in ("", "none", None) else role
        return dict(out, ok=False, why=f"@{login} has {had} access here; who may {WHAT[action]}: {who}.")
    if role == "admin" or effective == "writers":
        return dict(out, ok=True, why=f"@{login} may {WHAT[action]} ({role}, who-decides: {value}).")
    if effective == "acceptor" and me == acceptor.lower():
        return dict(out, ok=True, why=f"@{login} accepted it and may {WHAT[action]} ({role}).")
    if effective == "codeowners" and me in owners:
        return dict(out, ok=True, why=f"@{login} owns what it touches and may {WHAT[action]} ({role}).")
    return dict(out, ok=False, why=f"@{login} is not among those who decide here (who-decides: {value}); who may {WHAT[action]}: {who}.")


# --- reading GitHub ----------------------------------------------------------

# The test repository's kind (#563, org.py TEST_KIND).
TEST_KIND = "engine-test"


def test_identity_refused(login, identity, kinds):
    """#563: the test identity (`identity`: its token's owner,
    DX_TEST_LOGIN, #739; "" none, and nobody is refused) decides only in a
    repository of kind `engine-test` (kinds: the repository's, from
    repos.yml): elsewhere, why it may not; "" when it is another login or
    that repository. Pure."""
    if not identity or (login or "").lower() != identity.lower() or TEST_KIND in (kinds or []):
        return ""
    return f"@{login} is the test identity: it decides only in the test repository (kind `{TEST_KIND}`)."


def kinds_of(repo):
    conf = load_yaml(os.environ.get("DX_REPOS_YML") or os.path.join(ROOT, "repos.yml"))
    entry = ((conf.get("repos") or {}).get(repo.split("/", 1)[-1]) or {})
    return [k.get("kind") for k in entry.get("kinds") or [] if isinstance(k, dict)]


class RateLimited(RuntimeError):
    """GitHub's API rate limit answered, not GitHub (#1200): no answer about
    anyone. RESET is when it resets (epoch seconds)."""

    def __init__(self, reset, text=""):
        super().__init__(text or f"GitHub's API rate limit is spent until {reset}")
        self.reset = int(reset)


LIMIT_TEXT = re.compile(r"API rate limit (?:already )?exceeded|secondary rate limit|abuse detection|HTTP 429", re.I)


def split_response(text):
    """(status, {header: value}, body) of `gh api -i`'s output; (None, {},
    TEXT) when it holds no status line."""
    m = re.match(r"HTTP/[0-9.]+ (\d{3})[^\n]*\n", text or "")
    if not m:
        return None, {}, text or ""
    head, _, body = text[m.end():].replace("\r\n", "\n").partition("\n\n")
    headers = {}
    for line in head.splitlines():
        key, sep, value = line.partition(":")
        if sep:
            headers[key.strip().lower()] = value.strip()
    return int(m.group(1)), headers, body


def limit_reset(status, headers, stderr="", now=None, reset_of=None):
    """The reset (epoch seconds) when a failed answer is GitHub's rate limit,
    else None (#1200): a 403 or 429 whose headers say no call is left or to
    retry after a while; with no headers, GitHub's rate-limit message."""
    now = int(time.time()) if now is None else now
    if status in (403, 429) and headers:
        if headers.get("retry-after", "").isdigit():
            return now + int(headers["retry-after"])
        if headers.get("x-ratelimit-remaining") == "0":
            reset = headers.get("x-ratelimit-reset", "")
            return int(reset) if reset.isdigit() else now + 60
    # A secondary limit leaves calls in the headers: GitHub's message says it.
    if status in (None, 403, 429) and LIMIT_TEXT.search(stderr or ""):
        return (reset_of or rate_limit_reset)(now)
    return None


def rate_limit_reset(now):
    """The latest reset among the spent resources (`gh api rate_limit`, which
    the limit does not count), else a minute from NOW."""
    try:
        res = json.loads(subprocess.run(["gh", "api", "rate_limit"], capture_output=True, text=True).stdout or "{}").get("resources") or {}
        resets = [int(r.get("reset") or 0) for r in res.values() if isinstance(r, dict) and r.get("remaining") == 0]
    except (ValueError, OSError, AttributeError):
        resets = []
    return max(resets) if resets else now + 60


def _gh(*args):
    out = subprocess.run(["gh", *args], capture_output=True, text=True)
    if out.returncode != 0:
        status, headers, _ = split_response(out.stdout)
        reset = limit_reset(status, headers, out.stderr)
        if reset is not None:
            raise RateLimited(reset, out.stderr.strip()[:300])
        raise RuntimeError(out.stderr.strip()[:300])
    return out.stdout


# GitHub's answers about the person: they have no role there (or the token
# may not see one, which decides the same). Any other failure says nothing.
NO_ROLE = (403, 404, 422)
# How often a person's role is read before it is "could not be read" (#1977).
ROLE_READS = 3
# In most engine jobs `gh` is gh-wait.sh, which tries a 5xx DX_SERVER_TRIES
# times by itself: 3 for each of these reads, not its 4, so that all of them
# and their waits (about 60 s) end well inside the 120 s autopilot.py
# `_may_accept` gives this script. The real gh does not read it.
WRAPPER_TRIES = 3


def _backoff():
    """DX_SERVER_BACKOFF, the seconds before a read is tried again; 5 when
    it is unset or no whole number."""
    value = os.environ.get("DX_SERVER_BACKOFF", "")
    return int(value) if re.fullmatch(r"[0-9]+", value) else 5


def _api_role(repo, login, run=subprocess.run, sleep=time.sleep):
    """LOGIN's role on REPO, read with the response's headers (`gh api -i`).
    A rate limit raises RateLimited; a denial, a 404 or a 422 is GitHub's
    answer, no role (`none`), and so is a 200 whose `permission` is `none`
    and whose `role_name` is the empty string (#2021). Anything else (a 5xx,
    a 401, no status line, any other 200 that is no JSON object with a
    `role_name`) is no answer about anyone (#1977): it is read again,
    ROLE_READS times in all, then raises RuntimeError, never `none`. A
    `permission` alone never gives a role. RUN and SLEEP stand in for
    subprocess.run and time.sleep in the self-test."""
    env = dict(os.environ, DX_SERVER_TRIES=str(WRAPPER_TRIES))
    for tried in range(1, ROLE_READS + 1):
        out = run(["gh", "api", "-i", f"repos/{repo}/collaborators/{login}/permission"], capture_output=True, text=True, env=env)
        status, headers, body = split_response(out.stdout)
        said = " ".join((out.stderr or "").split())[:300]
        if out.returncode != 0:
            reset = limit_reset(status, headers, out.stderr)
            if reset is not None:
                raise RateLimited(reset, said)
            if status in NO_ROLE:
                return "none"
        else:
            try:
                data = json.loads(body)
            except ValueError:
                data = None
            role = data.get("role_name") if isinstance(data, dict) else None
            if role and isinstance(role, str):
                return role
            if role == "" and data.get("permission") == "none":
                return "none"
            said = "its answer has no `role_name`" if isinstance(data, dict) else "its answer is no JSON object"
        failure = (f"HTTP {status}" if status else "no HTTP status") + (f": {said}" if said else "")
        if tried == ROLE_READS:
            raise RuntimeError(f"@{login}'s role could not be read on {ROLE_READS} tries: {failure}")
        wait = _backoff() * 2 ** (tried - 1)
        print(f"::warning::@{login}'s role could not be read (try {tried} of {ROLE_READS}, again in {wait}s): {failure}", file=sys.stderr)
        sleep(wait)


# How many logins a `list` may fail to read before it ends (#2021): each can
# take about a minute, and autopilot.yml's `prep` job asks more than once.
UNREAD_MAX = 3


def print_list(logins, may, whole=False):
    """Prints each of LOGINS that MAY(login) allows, one per line (#2021).
    One whose role could not be read (RuntimeError) is never printed: a
    warning on stderr names it, and the next one is read. Raises
    RuntimeError when that leaves no answer: with WHOLE at the first such
    login, else at the UNREAD_MAX-th, or at the end when nobody was printed
    (an empty list would say that nobody decides). RateLimited is raised at
    once."""
    printed, unread = False, []
    for login in logins:
        try:
            allowed = may(login)
        except RateLimited:
            raise
        except RuntimeError as err:
            if whole:
                raise
            unread.append(f"@{login}")
            print(f"::warning::@{login} is left out of the list of who decides: {str(err)[:300]}", file=sys.stderr)
            if len(unread) == UNREAD_MAX:
                raise RuntimeError(f"the roles of {', '.join(unread)} could not be read; the last one: {err}") from err
            continue
        if allowed:
            print(login)
            printed = True
    if unread and not printed:
        raise RuntimeError(f"nobody of those read may, and the role of {', '.join(unread)} could not be read")


class Live:
    """What the decision reads from GitHub, once per run; DECIDERS_FIXTURE
    stands in for it."""

    def __init__(self, repo, number="", pr=""):
        self.repo, self.number, self.pr = repo, str(number or ""), str(pr or "")
        self.fixture = None
        if os.environ.get("DECIDERS_FIXTURE"):
            with open(os.environ["DECIDERS_FIXTURE"], encoding="utf-8") as fh:
                self.fixture = json.load(fh)
        self._roles = {}

    def role(self, login):
        if self.fixture is not None:
            return (self.fixture.get("roles") or {}).get(login, "none")
        if login not in self._roles:
            if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})(?:\[bot\])?", login or ""):
                self._roles[login] = "none"
            else:
                self._roles[login] = _api_role(self.repo, login)
        return self._roles[login]

    def codeowners(self):
        """The CODEOWNERS file's text on the default branch (the contents
        API with no ref), never a pull request's; None when there is none.
        Any other failure raises: it is never taken for "none"."""
        if self.fixture is not None:
            return self.fixture.get("codeowners")
        for path in CODEOWNERS:
            try:
                data = json.loads(_gh("api", f"repos/{self.repo}/contents/{path}"))
            except RuntimeError as err:
                if "404" in str(err) or "Not Found" in str(err):
                    continue
                raise
            return base64.b64decode(data.get("content") or "").decode("utf-8", "replace")
        return None

    def files(self):
        """The change's files: the autopilot's open pull request's, else the
        sealed Spec's."""
        if self.fixture is not None:
            return list(self.fixture.get("files") or [])
        pr = self.pr
        if not pr and self.number:
            refs = json.loads(_gh("issue", "view", self.number, "--repo", self.repo, "--json", "closedByPullRequestsReferences"))
            opened = [str(r["number"]) for r in refs.get("closedByPullRequestsReferences") or [] if r.get("state", "OPEN") == "OPEN"]
            pr = opened[-1] if opened else ""
        if pr and by_autopilot(_gh("api", f"repos/{self.repo}/pulls/{pr}", "--jq", ".user.login").strip()):
            names = [l for l in _gh("api", "--paginate", f"repos/{self.repo}/pulls/{pr}/files", "--jq", ".[].filename").splitlines() if l]
            if names:
                return names
        if self.number:
            body = json.loads(_gh("api", f"repos/{self.repo}/issues/{self.number}")).get("body") or ""
            return sealed_spec_files(body, self.spec_seal(), self._receipts().spec_hash(body))
        return []

    def _receipts(self):
        sys.path.insert(0, HERE)
        import receipts
        return receipts

    def spec_seal(self):
        """The newest seal-spec receipt, None before any; a failure to read
        raises (receipts.list_dir), never taken for "no seal"."""
        r = self._receipts()
        seals = [n for n in r.list_dir(self.repo, f"issues/{self.number}") if n.startswith("spec-")]
        return r.read(self.repo, f"issues/{self.number}/{seals[-1]}") if seals else None

    def acceptor(self):
        """The newest seal's `accepted_by`; "" before any, or a lane's."""
        if self.fixture is not None:
            return self.fixture.get("acceptor") or ""
        if not self.number:
            return ""
        sys.path.insert(0, HERE)
        import receipts
        last = receipts.last_seal(self.repo, int(self.number)) or {}
        by = str(last.get("accepted_by") or "")
        return "" if by.startswith("policy") and " " in by else by


def load_yaml(path):
    if not os.path.exists(path):
        return {}
    sys.path.insert(0, HERE)
    import org
    return org.load(path) or {}


def value_for(repo):
    org_conf = load_yaml(os.environ.get("DX_ORG_YML") or os.path.join(ROOT, "org.yml"))
    repos = load_yaml(os.environ.get("DX_REPOS_YML") or os.path.join(ROOT, "repos.yml"))
    return setting(org_conf, repos, repo.split("/", 1)[-1])


def context(live, value):
    """(codeowners, files, acceptor) a value needs, read only when it does."""
    if value == "codeowners":
        text = live.codeowners()
        return text, (live.files() if text is not None else []), ""
    if value == "acceptor":
        return None, [], live.acceptor()
    return None, [], ""


# --- the self-test -----------------------------------------------------------

def self_test():
    failed = 0

    def check(name, got, want):
        nonlocal failed
        print(("ok   " if got == want else "FAIL ") + name + ("" if got == want else f": got {got!r}, want {want!r}"))
        failed |= got != want

    # #1200: GitHub's rate limit is told from a denial by the answer's headers.
    st, hd, body = split_response("HTTP/2.0 403 Forbidden\r\nX-Ratelimit-Remaining: 0\r\nX-Ratelimit-Reset: 1900000000\r\n\r\n{}")
    check("#1200: a 403 whose headers say no call is left is the rate limit, its reset from them",
          (st, hd.get("x-ratelimit-remaining"), body, limit_reset(st, hd, "", now=1)), (403, "0", "{}", 1900000000))
    check("#1200: a 429 with retry-after is the rate limit, that many seconds on",
          limit_reset(429, {"retry-after": "30"}, "", now=100), 130)
    check("#1200: a 403 with calls left is a denial, never the rate limit",
          limit_reset(403, {"x-ratelimit-remaining": "4999"}, "gh: Must have push access (HTTP 403)", now=1), None)
    check("#1200: a secondary limit, calls left in its headers, is the rate limit too",
          limit_reset(403, {"x-ratelimit-remaining": "4000"}, "gh: You have exceeded a secondary rate limit (HTTP 403)", now=100,
                      reset_of=lambda now: now + 60), 160)
    check("#1200: a 404 is no rate limit", limit_reset(404, {"x-ratelimit-remaining": "0"}, "", now=1), None)
    check("#1200: no status line: the whole text is the body", split_response('{"a": 1}'), (None, {}, '{"a": 1}'))

    # #1977: a failed read of a person's permission is no role of theirs.
    wrapped, old_wait = set(), os.environ.pop("DX_SERVER_BACKOFF", None)

    def role_of(*answers):
        """(the role, or the error's kind and text; the reads; the waits) of
        _api_role over ANSWERS, one (exit, stdout, stderr) for each read."""
        left, waits = list(answers), []

        def run(args, env, **_):
            wrapped.add(env["DX_SERVER_TRIES"])
            return subprocess.CompletedProcess(args, *left.pop(0))
        with contextlib.redirect_stderr(io.StringIO()):
            try:
                got = _api_role("o/r", "ana", run, waits.append)
            except RuntimeError as err:
                got = (type(err).__name__, str(err))
        return got, len(answers) - len(left), waits

    def failed_with(line):
        return 1, f"HTTP/2.0 {line}\r\ncontent-type: text/html\r\n\r\nno", f"gh: HTTP {line[:3]}\n"

    def answered(body):
        return 0, f"HTTP/2.0 200 OK\r\ncontent-type: application/json\r\n\r\n{body}", ""
    bad, silent, garbled = failed_with("502 Bad Gateway"), (1, "", "error connecting to api.github.com\n"), answered("<html>")
    admin = answered('{"role_name": "admin"}')
    said = "@ana's role could not be read on 3 tries"
    check("#1977: a 502 is read again, after a wait, and the admin is one", role_of(bad, admin), ("admin", 2, [5]))
    check("#1977: and a third time, after twice that wait", role_of(bad, bad, admin), ("admin", 3, [5, 10]))
    check("#1977: a 502 on the 3 tries is no answer, its status named, never no role", role_of(bad, bad, bad, admin), (("RuntimeError", f"{said}: HTTP 502: gh: HTTP 502"), 3, [5, 10]))
    check("#1977: no status line is no answer", role_of(silent, silent, silent), (("RuntimeError", f"{said}: no HTTP status: error connecting to api.github.com"), 3, [5, 10]))
    check("#1977: a 200 that cannot be read is no answer", role_of(garbled, garbled, garbled), (("RuntimeError", f"{said}: HTTP 200: its answer is no JSON object"), 3, [5, 10]))
    check("#1977: nor is a 200 with no body, or one that is a list", [role_of(answered(body), admin) for body in ("", "[]")], [("admin", 2, [5])] * 2)
    for body in ("{}", '{"permission": "admin"}', '{"role_name": ""}', '{"role_name": 1}'):
        check(f"#1977: nor a 200 with no role in it: {body}", role_of(*[answered(body)] * 3), (("RuntimeError", f"{said}: HTTP 200: its answer has no `role_name`"), 3, [5, 10]))
    check("#1977: the role `none` is GitHub's answer, read once", role_of(answered('{"role_name": "none"}'), admin), ("none", 1, []))
    roleless = answered('{"permission": "none", "role_name": ""}')
    check("#2021: `permission` `none` with an empty `role_name` is GitHub's answer, no role, read once", role_of(roleless, admin), ("none", 1, []))
    check("#2021: also after a read that got none", role_of(bad, roleless, admin), ("none", 2, [5]))
    for body in ('{"permission": "none"}', '{"permission": "none", "role_name": null}', '{"permission": null, "role_name": ""}',
                 *(f'{{"permission": "{p}", "role_name": ""}}' for p in ("read", "write", "admin"))):
        check(f"#2021: any other 200 with no role in it is still no answer: {body}", role_of(*[answered(body)] * 3),
              (("RuntimeError", f"{said}: HTTP 200: its answer has no `role_name`"), 3, [5, 10]))
    check("#2021: a `role_name` with text is the role, whatever `permission` says", role_of(answered('{"permission": "none", "role_name": "triage"}')), ("triage", 1, []))
    check("#1977: a 401 is the token's, not the person's: no answer", role_of(*[failed_with("401 Unauthorized")] * 3), (("RuntimeError", f"{said}: HTTP 401: gh: HTTP 401"), 3, [5, 10]))
    check("#1977: a 403, a 404 and a 422 are answers: no role, read once",
          [role_of(failed_with(line), admin) for line in ("403 Forbidden", "404 Not Found", "422 Unprocessable Entity")], [("none", 1, [])] * 3)
    limited = (1, "HTTP/2.0 403 Forbidden\r\nX-Ratelimit-Remaining: 0\r\nX-Ratelimit-Reset: 1900000000\r\n\r\n{}", "gh: API rate limit exceeded\n")
    check("#1977: the rate limit is raised at once, on any try",
          [role_of(*[bad] * n, limited, admin) for n in range(3)], [(("RateLimited", "gh: API rate limit exceeded"), n + 1, [5, 10][:n]) for n in range(3)])
    check("#1977: gh-wait.sh, when it is the gh, tries each read 3 times, not 4", wrapped, {"3"})
    if old_wait is not None:
        os.environ["DX_SERVER_BACKOFF"] = old_wait

    def list_of(*answers, whole=False):
        """(what print_list prints, the error's kind, the logins it read,
        its warnings) over the logins a, b, ...: ANSWERS, one for each, a
        bool or the error its read raises."""
        names, read, out, err = "abcdefgh"[:len(answers)], [], io.StringIO(), io.StringIO()

        def may(login):
            read.append(login)
            got = answers[names.index(login)]
            if isinstance(got, Exception):
                raise got
            return got
        kind = ""
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                print_list(names, may, whole)
            except RuntimeError as e:
                kind = type(e).__name__
        return "".join(out.getvalue().split()), kind, "".join(read), err.getvalue().count("::warning::")
    lost, spent = RuntimeError("HTTP 502"), RateLimited(1900000000, "spent")
    check("#2021: a list goes on past a login it cannot read, warned about and never printed", list_of(True, lost, True), ("ac", "", "abc", 1))
    check("#2021: with --whole it ends there", list_of(True, lost, True, whole=True), ("a", "RuntimeError", "ab", 0))
    check("#2021: nobody printed is no answer when one was not read, and is one when all were",
          [list_of(False, lost)[:2], list_of(lost)[:2], list_of(False, False)[:2], list_of()[:2]], [("", "RuntimeError")] * 2 + [("", "")] * 2)
    check("#2021: two logins not read still leave a list; the third ends it",
          [list_of(True, lost, lost, True), list_of(True, lost, lost, lost, True)], [("ad", "", "abcd", 2), ("a", "RuntimeError", "abcd", 3)])
    check("#2021: the rate limit ends the list at once, whole or not",
          [list_of(True, lost, spent, True)[:3], list_of(True, spent, True, whole=True)[:3]], [("a", "RateLimited", "abc"), ("a", "RateLimited", "ab")])

    fix = os.path.join(HERE, "fixtures", "deciders")
    owners = open(os.path.join(fix, "CODEOWNERS"), encoding="utf-8").read()
    rules = parse_codeowners(owners)
    check("C8 (#563): the test identity decides nowhere but in the test repository",
          (bool(test_identity_refused("Acme-Test-Bot", "acme-test-bot", ["wordpress-plugin"])), test_identity_refused("acme-test-bot", "acme-test-bot", ["engine-test"]),
           test_identity_refused("ana", "acme-test-bot", [])), (True, "", ""))
    check("C3, C4 (#739): a token owner that is not {org}-test-bot is the test identity, and with none nobody is refused",
          (bool(test_identity_refused("Someone-Else", "someone-else", ["wordpress-plugin"])), test_identity_refused("someone-else", "someone-else", ["engine-test"]),
           test_identity_refused("acme-test-bot", "someone-else", ["wordpress-plugin"]), test_identity_refused("someone-else", "", ["wordpress-plugin"])), (True, "", "", ""))
    check("codeowners: the last rule that matches wins", owners_of(rules, "scripts/deciders.py"), ["@scripter"])
    check("codeowners: the catch-all owns the rest", owners_of(rules, "README.md"), ["@boss"])
    check("codeowners: a directory rule covers what is under it", owners_of(rules, "docs/a/b.md"), ["@writer"])
    check("codeowners: an unanchored name matches at any depth", owners_of(rules, "x/y/Makefile"), ["@builder"])
    check("codeowners: an anchored pattern only from the root", (owners_of(rules, "workflows/x.yml"), owners_of(rules, ".github/workflows/x.yml")), (["@boss"], ["@acme/ci"]))
    flat = parse_codeowners("docs/ @writer\ndocs/* @flat\n/src/*.py @py\n")
    check("codeowners: `docs/*` owns what is directly in docs/, as GitHub says",
          (matches("docs/*", "docs/a.md"), matches("docs/*", "docs/x/a.md")), (True, False))
    check("codeowners: a later `docs/*` takes over only docs/'s own files, never nested ones",
          (owners_of(flat, "docs/a.md"), owners_of(flat, "docs/x/a.md")), (["@flat"], ["@writer"]))
    check("codeowners: a wildcard in the last part matches no directory", (owners_of(flat, "src/a.py"), owners_of(flat, "src/a.py/b")), (["@py"], []))
    check("codeowners: a name with no wildcard still owns what is under it", (matches("Makefile", "x/Makefile/y"), matches("/docs", "docs/x/a.md")), (True, True))
    check("codeowners: a team is no person", (people(["@acme/ci", "@Boss", "a@b.c"]), teams(["@acme/ci", "@boss"])), ({"boss"}, {"@acme/ci"}))
    check("spec_files: the first word, or the backticks", spec_files("### Spec: files\n\n- scripts/a.py (new)\n- `b c.md`\n\n### Spec: tests\n\n- x\n"), ["scripts/a.py", "b c.md"])
    # A Spec counts only while its seal covers it: anyone who may edit the
    # body could otherwise name a file they own there and decide.
    sys.path.insert(0, HERE)
    import receipts
    spec_body = "### Spec: files\n\n- scripts/deciders.py\n"
    edited = "### Spec: files\n\n- docs/mine.md\n"
    seal_of = {"kind": "spec-seal", "spec_sha256": receipts.spec_hash(spec_body)}
    check("spec: a sealed Spec that still matches names its files", sealed_spec_files(spec_body, seal_of, receipts.spec_hash(spec_body)), ["scripts/deciders.py"])
    check("spec: a Spec with no seal names nothing", sealed_spec_files(spec_body, None, receipts.spec_hash(spec_body)), [])
    check("spec: a Spec edited since its seal names nothing", sealed_spec_files(edited, seal_of, receipts.spec_hash(edited)), [])
    # C1: `codeowners`, and a collaborator with write access who owns none
    # of the files the change touches.
    d = decide("codeowners", "answer", "dev", "write", owners, ["scripts/deciders.py"])
    check("C1: codeowners refuses a writer who owns nothing the change touches", d["ok"], False)
    check("C1: and says who may", "@scripter" in d["why"] and "who-decides: codeowners" in d["why"], True)
    check("C1: the owner of a touched file decides", decide("codeowners", "answer", "scripter", "write", owners, ["scripts/deciders.py"])["ok"], True)
    check("C1: an owner without write access does not (the floor)", decide("codeowners", "answer", "scripter", "triage", owners, ["scripts/deciders.py"])["ok"], False)
    check("C1: an admin always decides", decide("codeowners", "answer", "root", "admin", owners, ["scripts/deciders.py"])["ok"], True)
    check("C1: nothing touched yet: the catch-all's owners", (decide("codeowners", "answer", "boss", "write", owners, [])["ok"], decide("codeowners", "answer", "dev", "write", owners, [])["ok"]), (True, False))
    check("C1: only teams own it: nobody but an admin (fails closed)",
          (decide("codeowners", "answer", "dev", "maintain", owners, [".github/workflows/a.yml"])["ok"], "only teams" in decide("codeowners", "answer", "dev", "write", owners, [".github/workflows/a.yml"])["why"]), (False, True))
    check("C1: a CODEOWNERS with no catch-all and nothing owned: writers", decide("codeowners", "answer", "dev", "write", "docs/ @writer\n", ["src/a.py"])["ok"], True)
    with open(os.path.join(fix, "comments.json"), encoding="utf-8") as fh:
        logins = sorted({c["author"]["login"] for c in json.load(fh)})
    import subprocess as sp
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        def cli(args, fixture, org_yml="", repos_yml="", stdin="", test_login=""):
            fx, oy, ry = (os.path.join(t, n) for n in ("fx.json", "org.yml", "repos.yml"))
            with open(fx, "w", encoding="utf-8") as fh:
                json.dump(fixture, fh)
            for p, text in ((oy, org_yml), (ry, repos_yml)):
                with open(p, "w", encoding="utf-8") as fh:
                    fh.write(text or "{}\n")
            env = dict({k: v for k, v in os.environ.items() if k != "DX_TEST_LOGIN"}, DECIDERS_FIXTURE=fx, DX_ORG_YML=oy, DX_REPOS_YML=ry, GITHUB_REPOSITORY="o/r", NUMBER="7",
                       **({"DX_TEST_LOGIN": test_login} if test_login else {}))
            out = sp.run([sys.executable, os.path.abspath(__file__), *args], input=stdin, capture_output=True, text=True, env=env)
            return out.returncode, out.stdout.strip()
        roles = {"boss": "admin", "dev": "write", "scripter": "write", "stranger": "read"}
        base = {"roles": roles, "codeowners": owners, "files": ["scripts/deciders.py"]}
        check("C1 cli: may answer refuses the writer outside, exit 1", cli(["may", "answer", "dev"], base)[0], 1)
        check("C1 cli: list keeps only those who decide", cli(["list", "answer"], base, stdin="\n".join(logins)), (0, "boss\nscripter"))
        # C2: a repository's `writers` over the organisation's `codeowners`.
        check("C2: repos.yml's who-decides wins over org.yml's", setting({"who-decides": "codeowners"}, {"repos": {"r": {"kinds": [], "who-decides": "writers"}}}, "r"), "writers")
        check("C2: another repository keeps the organisation's", setting({"who-decides": "acceptor"}, {"repos": {"r": {"kinds": [], "who-decides": "writers"}}}, "s"), "acceptor")
        over = ("who-decides: codeowners\n", "repos:\n  r:\n    kinds: []\n    who-decides: writers\n")
        check("C2 cli: with writers over codeowners, a writer's answer is taken", cli(["may", "answer", "dev"], base, *over),
              (0, "@dev may answer the autopilot (write, who-decides: writers)."))
        check("C2 cli: setting says the value in force", cli(["setting"], base, *over), (0, "writers"))
        check("C2 cli: and still never someone without write", cli(["may", "answer", "stranger"], base, *over)[0], 1)
        # C3: no setting anywhere, and no CODEOWNERS file: `writers`.
        check("C3: no setting is codeowners", setting({}, {}, "r"), "codeowners")
        check("C3: codeowners with no CODEOWNERS file is writers", decide("codeowners", "answer", "dev", "write", None, ["a.py"])["ok"], True)
        check("C3 cli: no setting, no CODEOWNERS: a writer's answer is taken", cli(["may", "answer", "dev"], dict(base, codeowners=None))[0], 0)
        check("C3 cli: and the list is every writer", cli(["list", "answer"], dict(base, codeowners=None), stdin="\n".join(logins)), (0, "boss\ndev\nscripter"))
        # C4: `accepted` and `autopilot:continue` by someone outside.
        for action, label in (("accepted", "add `accepted`"), ("continue", "add `autopilot:continue`")):
            rc, why = cli(["may", action, "dev"], dict(base, files=[]))
            check(f"C4 cli: may {action} refuses a writer outside, naming who may {label}", (rc, f"who may {label}: the code owners of what it touches (@boss)" in why), (1, True))
            check(f"C4 cli: may {action} refuses someone without write, naming who may", cli(["may", action, "stranger"], dict(base, codeowners=None))[1],
                  f"@stranger has read access here; who may {label}: anyone with write access to the repository.")
        acc = dict(base, codeowners=None, acceptor="boss", roles=dict(roles, root="admin"))
        check("C4 cli: acceptor: once accepted, only the acceptor (or an admin) re-accepts or continues",
              [cli(["may", "continue", w], acc, "who-decides: acceptor\n")[0] for w in ("boss", "dev", "root")], [0, 1, 0])
        check("C4 cli: acceptor: the refusal names the acceptor", "@boss, who accepted it" in cli(["may", "continue", "dev"], acc, "who-decides: acceptor\n")[1], True)
        check("C4 cli: acceptor: before any acceptance, any writer gives the first", cli(["may", "accepted", "dev"], dict(acc, acceptor=""), "who-decides: acceptor\n")[0], 0)
        check("C4 (choice 4a): the credits keep their floor of maintain, whatever the value",
              (cli(["may", "credits", "dev"], acc, "who-decides: writers\n")[0], decide("writers", "credits", "m", "maintain")["ok"]), (1, True))
        # C3 (#739): `accepted` by the token's owner, whoever it is.
        tid = dict(base, codeowners=None, roles=dict(roles, **{"someone-else": "write"}))
        in_test, elsewhere = "repos:\n  r:\n    kinds: [{kind: engine-test}]\n", "repos:\n  r:\n    kinds: [{kind: wordpress-plugin}]\n"
        check("C3 cli: `accepted` by someone-else, DX_TEST_LOGIN=someone-else, counts in the test repository", cli(["may", "accepted", "someone-else"], tid, "", in_test, test_login="someone-else")[0], 0)
        check("C3 cli: and is refused in any other repository, naming why", cli(["may", "accepted", "someone-else"], tid, "", elsewhere, test_login="Someone-Else"),
              (1, "@someone-else is the test identity: it decides only in the test repository (kind `engine-test`)."))
        check("C3 cli: the list leaves it out there", cli(["list", "accepted"], tid, "", elsewhere, stdin="someone-else\ndev", test_login="someone-else"), (0, "dev"))
        check("C3 cli: with no DX_TEST_LOGIN, nobody is refused as the test identity", cli(["may", "accepted", "someone-else"], tid, "", elsewhere)[0], 0)
        check("C5 cli: who says who may accept again", cli(["who", "accepted"], dict(base, codeowners=None)), (0, "anyone with write access to the repository"))
        check("cli: someone the repository does not know has no access", cli(["may", "answer", "nobody"], base)[1].startswith("@nobody has no access here;"), True)
        check("cli: an unknown value is an error (exit 2), never a yes", cli(["may", "answer", "dev"], base, "who-decides: everyone\n")[0], 2)
    # C3: only GitHub's "not found" is no CODEOWNERS; any other failure is
    # never read as none (which would open the decision to every writer).
    global _gh
    real, seen = _gh, []

    def fake(*args):
        seen.append(args[1])
        if args[1].endswith("/.github/CODEOWNERS") or args[1].endswith("/contents/CODEOWNERS"):
            raise RuntimeError("HTTP 404: Not Found")
        if fail:
            raise RuntimeError("HTTP 502: Bad Gateway")
        return json.dumps({"content": base64.b64encode(b"* @boss\n").decode()})
    try:
        _gh = fake
        fail = False
        live = Live("o/r")
        live.fixture = None
        check("C3: GitHub's three places, in its order; the first found is read",
              (live.codeowners(), [s.rsplit("/contents/", 1)[1] for s in seen]), ("* @boss\n", list(CODEOWNERS)))
        fail = True
        try:
            live.codeowners()
            check("C3: a failure to read is no missing file", "none", "raised")
        except RuntimeError:
            check("C3: a failure to read is no missing file", "raised", "raised")
    finally:
        _gh = real
    # The review of #589: a writer who owns docs/ only edits the issue's
    # Spec to name docs/mine.md; the seal still covers the old one, so the
    # catch-all's owner decides, never the writer.
    body = {"now": edited}

    def issue(*args):
        if args[:2] == ("issue", "view"):
            return json.dumps({"closedByPullRequestsReferences": []})
        if args[1] == "repos/o/r/issues/7":
            return json.dumps({"body": body["now"]})
        raise RuntimeError(f"unexpected {args}")
    with tempfile.TemporaryDirectory() as t:
        os.makedirs(os.path.join(t, "issues", "7"))
        with open(os.path.join(t, "issues", "7", "spec-2026-01-01T00:00:00Z.json"), "w", encoding="utf-8") as fh:
            json.dump(seal_of, fh)
        old = os.environ.get("RECEIPTS_FIXTURE")
        os.environ["RECEIPTS_FIXTURE"] = t
        try:
            _gh = issue
            live = Live("o/r", "7")
            live.fixture = None
            files = live.files()
            check("spec: a body-edited Spec does not widen who decides", (files, decide("codeowners", "accepted", "writer", "write", owners, files)["ok"]), ([], False))
            body["now"] = spec_body
            check("spec: the sealed Spec's files count", live.files(), ["scripts/deciders.py"])
            # The review of #589: a writer's own pull request that closes
            # the issue and touches only docs/mine.md does not make them a
            # decider; only the autopilot's pull request's diff counts.
            pr = {"author": "writer"}

            def with_pr(*args):
                if args[:2] == ("issue", "view"):
                    return json.dumps({"closedByPullRequestsReferences": [{"number": 9, "state": "OPEN"}]})
                if args[1] == "repos/o/r/pulls/9":
                    return pr["author"] + "\n"
                if "repos/o/r/pulls/9/files" in args:
                    return "docs/mine.md\n"
                return issue(*args)
            _gh = with_pr
            files = live.files()
            check("pr: a person's pull request's diff does not count, the sealed Spec does",
                  (files, decide("codeowners", "accepted", "writer", "write", owners, files)["ok"]), (["scripts/deciders.py"], False))
            pr["author"] = "dilux-bot[bot]"
            check("pr: the autopilot's pull request's diff counts", live.files(), ["docs/mine.md"])
            check("pr: by_autopilot knows the App by each of its names, and no one else",
                  [by_autopilot(a) for a in ("dilux-bot[bot]", "dilux-bot", "app/dilux-bot", "Dilux-Bot[bot]", "writer", "")], [True, True, True, True, False, False])
        finally:
            _gh = real
            if old is None:
                os.environ.pop("RECEIPTS_FIXTURE", None)
            else:
                os.environ["RECEIPTS_FIXTURE"] = old
    print("all tests passed" if not failed else "some tests failed")
    return 1 if failed else 0


def main(argv):
    if argv[:1] == ["--test"]:
        return self_test()
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    try:
        value = value_for(repo)
    except ValueError as err:
        print(f"::error::{err}")
        return 2
    if argv[:1] == ["setting"]:
        print(value)
        return 0
    if len(argv) >= 2 and argv[0] in ("may", "list", "who") and argv[1] in FLOORS:
        action = argv[1]
        live = Live(repo, os.environ.get("NUMBER", ""), os.environ.get("PR", ""))
        try:
            codeowners, files, acceptor = context(live, value)
            sys.path.insert(0, HERE)
            import org
            identity, kinds = org.test_identity(), kinds_of(repo)
            if argv[0] == "may" and len(argv) == 3:
                refused = test_identity_refused(argv[2], identity, kinds)
                if refused:
                    print(refused)
                    return 1
                d = decide(value, action, argv[2], live.role(argv[2]), codeowners, files, acceptor)
                print(d["why"])
                return 0 if d["ok"] else 1
            if argv[0] == "who" and len(argv) == 2:
                print(decide(value, action, "", "none", codeowners, files, acceptor)["who"])
                return 0
            if argv[0] == "list" and argv[2:] in ([], ["--whole"]):
                print_list(sorted({l.strip() for l in sys.stdin if l.strip()}),
                           lambda login: not test_identity_refused(login, identity, kinds)
                           and decide(value, action, login, live.role(login), codeowners, files, acceptor)["ok"],
                           whole=argv[2:] == ["--whole"])
                return 0
        except RateLimited as err:
            # No answer about anyone (#1200): the caller keeps the label and
            # asks again after the reset; its last line is the reset.
            print(f"::warning::Who decides could not be read: GitHub's API rate limit is spent: {str(err)[:200]}", file=sys.stderr)
            print(f"rate_limited={err.reset}")
            return 3
        except (RuntimeError, OSError, ValueError, KeyError) as err:
            print(f"::error::Who decides could not be read: {str(err)[:300]}")
            return 2
    print(__doc__, file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
