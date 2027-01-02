#!/usr/bin/env python3
"""The facts' boundary (#1984, #2027): what the engine decides from is read
from GitHub in one place, scripts/facts.py, and no new key remembers on a
board that something was already tried.

  facts-boundary.py check   exit 0; or 1, with one `file:line: reason` for
                            each read of GitHub outside scripts/facts.py
                            over its file's count, and for each board key
                            that names a head, an engine version, a rerun,
                            a retry or a try and is not in KEYS
  facts-boundary.py list    the counts and the keys of the tree as it is, in
                            the form READS and KEYS below hold them
  facts-boundary.py --test  its self-test

It reads scripts/, kinds/, .github/workflows/ and .github/actions/: Python
through its syntax tree, shell and the workflows' steps as text. It reads
files alone, never GitHub.

A read is a call of `gh` under any name it is given (`gh(...)`,
`run("api", ...)`, `read("issue", "view", ...)`), a `["gh", ...]` process, a
path of the API handed to a call, or an address on api.github.com, unless it
is plainly a write: a method that writes, fields with no method (gh sends
them as a POST), a GraphQL mutation, `gh issue edit` and the like. One it
cannot tell counts as a read. A script's own self-test does not count, nor
does tests/, nor a call into scripts/facts.py.

READS holds how many reads each file has, and only goes down: a decision
that needs something new from GitHub takes it from scripts/facts.py. KEYS
holds the names the board keys have today that say something was tried: a
decision reads the facts again instead of remembering that it did.
tests/workflows/test_facts_boundary.py holds both to the tree, so what
leaves the code leaves the lists. After a merge of `main` that moved a
count, `list` prints them.

To name the read that is new, and not just any of the file's, the file is
compared with its text at the base: where the branch left origin/main, HEAD
when the working tree has changes of its own, else HEAD's first parent (a
pull request's checkout is a merge commit, whose first parent is the base;
the job takes `fetch-depth: 2` for it). With no base to read it names the
file's last reads, and says so.
"""
import ast
import difflib
import functools
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WHERE = ("scripts", "kinds", ".github/workflows", ".github/actions")
FACTS = "scripts/facts.py"
SHELL = (".sh", ".yml", ".yaml")

# How many reads of GitHub each file has. It only goes down.
READS = {
    ".github/workflows/auto-merge.yml": 45,
    ".github/workflows/autopilot-sweep.yml": 30,
    ".github/workflows/autopilot.yml": 55,
    ".github/workflows/claude-review.yml": 34,
    ".github/workflows/conventions.yml": 5,
    ".github/workflows/engine-release.yml": 1,
    ".github/workflows/flow-numbers.yml": 1,
    ".github/workflows/fork-run-approval.yml": 13,
    ".github/workflows/issue-accepted.yml": 35,
    ".github/workflows/issue-claim.yml": 4,
    ".github/workflows/issue-repro.yml": 15,
    ".github/workflows/issue-triage.yml": 12,
    ".github/workflows/merge-verdict.yml": 7,
    ".github/workflows/nightly-review.yml": 4,
    ".github/workflows/org-drift.yml": 3,
    ".github/workflows/plugin-checks-wp.yml": 1,
    ".github/workflows/plugin-publish-ai.yml": 3,
    ".github/workflows/plugin-publish-wp.yml": 2,
    ".github/workflows/plugin-release-ai.yml": 2,
    ".github/workflows/plugin-release-wp.yml": 12,
    ".github/workflows/release-watch.yml": 1,
    ".github/workflows/review-learnings.yml": 5,
    ".github/workflows/review-reply.yml": 27,
    ".github/workflows/runner-image.yml": 2,
    ".github/workflows/security-fix.yml": 7,
    ".github/workflows/security-patch.yml": 20,
    "scripts/accept-guard.sh": 1,
    "scripts/advisory.py": 13,
    "scripts/api-commit.py": 6,
    "scripts/app-token.sh": 1,
    "scripts/autonomy.py": 14,
    "scripts/autopilot.py": 189,
    "scripts/changes.sh": 5,
    "scripts/claim.py": 22,
    "scripts/conventions.sh": 3,
    "scripts/credits.py": 6,
    "scripts/deciders.py": 8,
    "scripts/decision.py": 11,
    "scripts/depends.py": 13,
    "scripts/detect.py": 10,
    "scripts/dx.sh": 6,
    "scripts/evals.py": 2,
    "scripts/families.py": 5,
    "scripts/family-proposal.py": 18,
    "scripts/fixed-review.py": 3,
    "scripts/flow-numbers.py": 7,
    "scripts/fork-pr.py": 3,
    "scripts/gh-fields.py": 1,
    "scripts/install.py": 7,
    "scripts/issue-assignee.sh": 2,
    "scripts/issue-gate.sh": 2,
    "scripts/local-review.sh": 1,
    "scripts/merge-method.py": 4,
    "scripts/milestones.py": 12,
    "scripts/needed-a-person.py": 2,
    "scripts/next-version.py": 8,
    "scripts/org.py": 1,
    "scripts/pending-run.py": 2,
    "scripts/policy-digest.sh": 3,
    "scripts/policy-receipts.py": 2,
    "scripts/pr-files.py": 3,
    "scripts/pr-run.py": 4,
    "scripts/production-version.py": 1,
    "scripts/receipts.py": 17,
    "scripts/release-issue.py": 2,
    "scripts/release-lane.py": 6,
    "scripts/release-scenarios.py": 50,
    "scripts/revert.py": 28,
    "scripts/review-eval.py": 5,
    "scripts/review-outcomes.py": 1,
    "scripts/run-issue.sh": 1,
    "scripts/runner-demand.sh": 8,
    "scripts/runner-vm/clock/clock.py": 1,
    "scripts/runner-vm/dx-runner-slot.sh": 1,
    "scripts/screenshots.py": 4,
    "scripts/second-review.py": 3,
    "scripts/split.py": 23,
    "scripts/squash-merge.sh": 1,
    "scripts/steer-guard.sh": 2,
    "scripts/sync-repos.py": 78,
    "scripts/tool-bumps.py": 5,
    "scripts/triage-act.sh": 6,
    "scripts/triage-brief.sh": 2,
    "scripts/waiting.py": 6,
    "scripts/weekly-failure.sh": 5,
    "scripts/wordpress-release.py": 3,
}

# The board keys that name a head, an engine version, a rerun, a retry or a
# try today (`*` is a part the code fills in). It only shrinks.
KEYS = set("""
    api_limit_head check_wait_head check_wait_rerun_head conflict_round_ref decision_head decision_ref decision_rerun_head
    decision_rerun_ref description_fix_head description_mismatch_head elsewhere_rerun_at empty_rereview_head expected_head_sha head_checks
    head_commit head_sha infra_rerun infra_retries infra_retry kept_rereview_head limit_lift_head limit_rerun_head limit_rerun_ref
    main_red_green_sha main_red_head main_red_retry_sha main_red_unknown_head merge_failed_head merge_failed_ref merge_held_head
    optional_red_head own_fix_head own_fix_sig_head passed_second_head passed_second_rerun_head person_merges_head queue_bug_head
    queue_out_head rate_limited_head rate_limited_rerun red_checks_head refusal_fix_head required_push_head required_unstarted_head
    reran_runs reran_runs_head rereview rereview_ran rerun_too_old respec_head respec_ref run_attempt setup_rerun_head setup_rerun_ref
    setup_stop_head setup_stop_ref silent_retry stale_stop_head stop_confirmed_ref stop_head stop_redecide_ref stop_ref stop_rule_swept
    stop_swept_head stop_swept_ref swept swept_said swept_start swept_tries verdict_refused_head verdict_rerun_policy workflows_review_retry
    workflows_swept
""".split())

# --- what is a read, what is a write ------------------------------------------

WRITES = ("POST", "PUT", "PATCH", "DELETE")
# gh's commands: what each one's subcommands do. One in neither list is a
# read, as anything that cannot be told.
GH_WRITES = {
    "issue": ("edit", "comment", "close", "reopen", "create", "lock", "unlock", "pin", "unpin", "delete", "transfer", "develop"),
    "pr": ("edit", "comment", "close", "reopen", "create", "merge", "ready", "review", "lock", "unlock", "update-branch"),
    "run": ("rerun", "cancel", "delete"),
    "release": ("create", "edit", "delete", "upload", "delete-asset"),
    "repo": ("create", "edit", "delete", "fork", "rename", "archive", "unarchive", "sync"),
    "label": ("create", "edit", "delete", "clone"),
    "workflow": ("run", "enable", "disable"),
    "secret": ("set", "delete"), "variable": ("set", "delete"), "cache": ("delete",),
    "project": ("create", "edit", "close", "delete", "copy", "link", "unlink", "item-add", "item-create", "item-edit", "item-delete",
                "item-archive", "field-create", "field-delete", "mark-template"),
}
GH_READS = {
    "issue": ("view", "list", "status"), "pr": ("view", "list", "status", "checks", "diff", "checkout"),
    "run": ("view", "list", "watch", "download"), "release": ("view", "list", "download"), "repo": ("view", "list", "clone"),
    "label": ("list",), "workflow": ("view", "list"), "search": ("issues", "prs", "code", "commits", "repos"),
    "secret": ("list",), "variable": ("list", "get"), "cache": ("list",), "ruleset": ("list", "view", "check"),
    "project": ("view", "list", "item-list", "field-list"), "attestation": ("verify", "download"),
}
# gh on this machine alone: no read of GitHub.
GH_LOCAL = ("auth", "config", "extension", "alias", "completion", "version", "--version", "help", "--help")
COMMANDS = sorted({"api"} | set(GH_WRITES) | set(GH_READS))
# Put together, so that this file does not name it itself.
HOST = ".".join(("api", "github", "com"))
# A name `gh` or a reader of the API goes by.
GH_NAME = re.compile(r"^_?gh(?:_(?:api|json|read|run|bytes|graphql|search))?$|^_?api(?:_(?:read|lines|json|get))?$")
API_PATH = re.compile(r"^/?(?:repos|orgs|users|search|installation|enterprises)/|^/?(?:graphql|rate_limit)$")
# Calls that take such words as plain data.
NOT_A_CALL = {"get", "pop", "setdefault", "print", "check", "append", "extend", "add", "join", "startswith", "endswith", "match", "search",
              "fullmatch", "compile", "sub", "split", "replace", "index", "find", "count", "getattr", "isinstance", "RuntimeError", "ValueError",
              "write", "format", "dirname", "exists"}

# Calls that run a command written as one text.
RUNS = {"run", "Popen", "call", "check_call", "check_output", "getoutput", "system"}

# What a key that remembers a try names: a head, an engine version, a rerun,
# a retry, a try.
TRIED = re.compile(r"(?:^|_)(?:head|ref|sha|version|reruns?|reran|rereview|redecide|retry|retries|retried|tried|try|tries|attempts?|swept|again)(?:_|$)")
KEY = re.compile(r"^[a-z*][a-z0-9*]*(?:_[a-z0-9*]+)*$")


class Site:
    """One place in a file: its line, and what it says there (`text`, by
    which it is found again at the base)."""

    def __init__(self, line, text):
        self.line, self.text = line, text


# --- Python -------------------------------------------------------------------

def _name(func):
    return func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""


def _self_test(node):
    """Whether a function is a script's own test: named so, or one of the
    parts of it, which take its `check`."""
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return False
    if re.search(r"(?:^|_)self_?tests?(?:_|$)|^_?tests?$", node.name):
        return True
    return node.name.endswith(("_test", "_tests")) and "check" in [a.arg for a in node.args.args]


def _token(node, names):
    """(text, known): NODE as the text it gives, with `*` for what the code
    fills in; known is False when nothing of it is written here. NAMES gives
    the texts a name of the file is set to."""
    if isinstance(node, ast.Constant):
        return str(node.value), True
    if isinstance(node, ast.JoinedStr):
        out = ""
        for part in node.values:
            if isinstance(part, ast.Constant):
                out += str(part.value)
            else:
                value = getattr(part, "value", None)
                texts = names.get(value.id, []) if isinstance(value, ast.Name) else []
                out += texts[0] if len(texts) == 1 else "*"
        return out, bool(out.strip("*"))
    if isinstance(node, ast.Name) and len(names.get(node.id, [])) == 1:
        return names[node.id][0], True
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
        left, known = _token(node.left, names)
        right = _token(node.right, names)[0] if isinstance(node.op, ast.Add) else ""
        return left + right, known
    return "*", False


def _tokens(args, names):
    out = []
    for arg in args:
        inner = arg.value if isinstance(arg, ast.Starred) else arg
        if isinstance(arg, ast.Starred) and isinstance(inner, (ast.List, ast.Tuple)):
            out += _tokens(inner.elts, names)
        else:
            out.append(_token(inner, names)[0])
    return out


def api_writes(tokens):
    """Whether the words after `gh api` are plainly a write."""
    graphql = "graphql" in tokens
    method = None
    for i, token in enumerate(tokens):
        if token in ("-X", "--method"):
            method = tokens[i + 1] if i + 1 < len(tokens) else "*"
        elif token.startswith("--method="):
            method = token.split("=", 1)[1]
        elif re.match(r"^-X.", token):
            method = token[2:]
    if graphql:
        query = [t.split("=", 1)[1] for t in tokens if t.startswith("query=")]
        return bool(query) and all(q.lstrip().startswith("mutation") for q in query)
    if method is not None:
        return method.upper() in WRITES
    if tokens and tokens[0] in WRITES:
        return True
    return any(t in ("-f", "-F", "--field", "--raw-field", "--input") for t in tokens)


def gh_kind(tokens):
    """`read`, `write` or `local` for the words after `gh`."""
    first = tokens[0] if tokens else "*"
    if first in GH_LOCAL:
        return "local"
    if first in GH_WRITES or first in GH_READS:
        return "write" if len(tokens) > 1 and tokens[1] in GH_WRITES.get(first, ()) else "read"
    return "write" if api_writes(tokens[1:] if first == "api" else tokens) else "read"


def _names(tree):
    """{name: [texts]} of the names a file sets to text."""
    out = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    text, known = _token(node.value, {})
                    out.setdefault(target.id, [])
                    if not known or text not in out[target.id]:
                        out[target.id].append(text if known else "*")
    return out


def _outside_tests(tree):
    """Every node of TREE but those of its self-test, and its docstrings."""
    todo = [tree]
    while todo:
        node = todo.pop()
        if _self_test(node):
            continue
        yield node
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.Expr) and isinstance(child.value, ast.Constant):
                continue
            todo.append(child)


@functools.lru_cache(maxsize=1)
def _parsed(text):
    """(the nodes outside its self-test, the names it sets) of a file: read
    once for its reads and its keys."""
    tree = ast.parse(text)
    return list(_outside_tests(tree)), _names(tree)


def _call_kind(node, names):
    """What a call is: `read`, `write`, `local`, or None when it is none of
    GitHub's."""
    callee = _name(node.func)
    tokens = _tokens(node.args, names)
    if callee in NOT_A_CALL:
        return None
    if callee in RUNS and re.match(r"^\s*gh\s", tokens[0] if tokens else ""):
        # A shell command written in Python.
        return "read" if shell_reads(tokens[0]) else "write"
    by_name = bool(GH_NAME.match(callee)) and bool(node.args)
    command = len(tokens) > 1 and (tokens[0] == "api" or tokens[1] in GH_WRITES.get(tokens[0], ()) + GH_READS.get(tokens[0], ()))
    path = any(API_PATH.match(t) for t in tokens[:4])
    host = any(HOST in t for t in tokens)
    if not (by_name or command or path or host):
        return None
    for word in node.keywords:
        if word.arg == "method" and _token(word.value, names)[0].upper() in WRITES:
            return "write"
    if (path or host) and any(t in WRITES for t in tokens[:3]):
        return "write"
    return gh_kind(tokens)


def python_reads(text):
    nodes, names = _parsed(text)
    found, inside = [], set()

    def take(node, kind):
        inside.update(id(n) for n in ast.walk(node) if isinstance(n, ast.Constant))
        if kind == "read":
            found.append(Site(node.lineno, ast.unparse(node)))
    for node in nodes:
        if isinstance(node, (ast.List, ast.Tuple)) and len(node.elts) > 1 and isinstance(node.elts[0], ast.Constant) and node.elts[0].value == "gh":
            take(node, gh_kind(_tokens(node.elts[1:], names)))
    for node in nodes:
        if isinstance(node, ast.Call):
            kind = _call_kind(node, names)
            if kind:
                take(node, kind)
    for node in nodes:
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in inside:
            if HOST in node.value:
                found.append(Site(node.lineno, node.value))
    return sorted(found, key=lambda s: s.line)


def python_keys(text):
    """[(key, line)] of the board keys TEXT writes that name a try: what
    set_board (`board`, where it is handed on) and `state set` are given,
    and, in a file that writes boards, the changes it gathers first (a
    dictionary, a key set in one, a table of keys, a `key=value` text). A
    dictionary of another kind whose key reads the same is found too: which
    one goes to a board cannot be told from the text."""
    nodes, names = _parsed(text)
    boards = any(isinstance(n, ast.Call) and _name(n.func) == "set_board" for n in nodes) or bool(re.search(r"""["']state["'],\s*["']set["']""", text))
    found = []

    def take(key, line, plain=False):
        if KEY.match(key) and TRIED.search(key) and (plain or "_" in key):
            found.append((key, line))
    for node in nodes:
        if isinstance(node, ast.Call):
            callee = _name(node.func)
            if callee == "set_board" or (boards and callee in ("board", "dict", "update")):
                for word in node.keywords:
                    if word.arg:
                        take(word.arg, word.value.lineno, callee == "set_board")
        if isinstance(node, (ast.Call, ast.List)):
            tokens = _tokens(node.args if isinstance(node, ast.Call) else node.elts, names)
            for i in range(len(tokens) - 1):
                if tokens[i:i + 2] == ["state", "set"]:
                    for token in tokens[i + 2:]:
                        take(token.split("=", 1)[0], node.lineno, True)
        if not boards:
            continue
        if isinstance(node, (ast.Constant, ast.JoinedStr)):
            said = _token(node, names)[0]
            if re.match(r"^[a-z][a-z0-9_]*=", said):
                take(said.split("=", 1)[0], node.lineno)
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if key is not None:
                    take(_token(key, names)[0] if not isinstance(key, ast.Name) else "", key.lineno)
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    take(value.value, value.lineno)
        if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store) and not isinstance(node.slice, ast.Name):
            take(_token(node.slice, names)[0], node.lineno)
    return sorted(set(found), key=lambda k: (k[1], k[0]))


# --- shell, and the workflows' steps ---------------------------------------------

SHELL_GH = re.compile(r"""(?<![\w./$\\-])(?:gh|"?\$\{?GH\}?"?)\s+(?=(?:%s)\b)|\[\s*["']gh["']\s*,\s*(?=["'])""" % "|".join(COMMANDS))
HOST_RE = re.compile(re.escape(HOST))
STATE_SET = re.compile(r"\bstate\s+set\s")


def _blank(match):
    return re.sub(r"[^\n]", " ", match.group(0))


def shell_text(text):
    """TEXT without its comments and its self-test, line for line."""
    text = re.sub(r"(?m)^[ \t]*#.*$", _blank, text)
    text = re.sub(r"(?ms)^(?:\w*self_?test\w*|test_all) ?\(\) ?\{$.*?^\}", _blank, text)
    return re.sub(r"""(?ms)^if \[+ "\$\{1:-\}" ==? "?--test"? \]+; then$.*?^fi$""", _blank, text)


def command_at(text, start):
    """The shell command of TEXT from START to its end: the first separator
    outside quotes and `$( )`, or the end of its line when none carries it
    on."""
    quote, depth, i = "", 0, start
    while i < len(text):
        c = text[i]
        if c == "\\" and quote != "'":
            i += 2
            continue
        if quote:
            if c == quote:
                quote = ""
        elif c in "\"'":
            quote = c
        elif c == "(":
            depth += 1
        elif c == ")":
            if not depth:
                break
            depth -= 1
        elif not depth and c in "|;&\n" and not (c == "&" and text[i - 1] in "<>"):
            break
        i += 1
    return text[start:i]


def shell_words(command):
    """The words of COMMAND, quotes off, an expansion left as it is."""
    out = []
    for m in re.finditer(r"""(?:"(?:\\.|[^"\\])*"|'[^']*'|\\.|[^\s"'\\])+""", command, re.S):
        word = re.sub(r"\\\n", "", m.group(0))
        word = re.sub(r"""^["']|["']$""", "", word)
        word = re.sub(r"""^([\w-]+=)["']""", r"\1", word).strip(",[]\"' ")
        if word:
            out.append(word)
    return out


def shell_reads(text):
    text = shell_text(text)
    found, used = [], []
    for m in SHELL_GH.finditer(text):
        command = command_at(text, m.end())
        used.append((m.start(), m.end() + len(command)))
        if gh_kind(shell_words(command)) == "read":
            found.append(Site(text.count("\n", 0, m.start()) + 1, " ".join((m.group(0) + command).split())))
    for m in HOST_RE.finditer(text):
        if any(a <= m.start() < b for a, b in used):
            continue
        begin = text.rfind("\n", 0, m.start()) + 1
        while begin > 1 and text[begin - 2] == "\\":
            begin = text.rfind("\n", 0, begin - 1) + 1
        end = m.end()
        while True:
            end = text.find("\n", end)
            if end < 0 or text[end - 1] != "\\":
                break
            end += 1
        command = text[begin:end if end >= 0 else len(text)]
        if not re.search(r"(?:-X|--request|--method)[ =]?[\"']?(?:%s)\b" % "|".join(WRITES), command):
            found.append(Site(text.count("\n", 0, m.start()) + 1, " ".join(command.split())))
    return sorted(found, key=lambda s: s.line)


def shell_keys(text):
    text = shell_text(text)
    found = []

    def take(words, line):
        for word in words:
            key = word.split("=", 1)[0]
            if "=" in word and KEY.match(key) and TRIED.search(key):
                found.append((key, line))
    for m in STATE_SET.finditer(text):
        command = command_at(text, m.end())
        for word in re.finditer(r"""(?:^|\s)["']?([a-z][a-z0-9_]*=)""", command):
            take([word.group(1)], text.count("\n", 0, m.end() + word.start(1)) + 1)
    if STATE_SET.search(text):
        for m in re.finditer(r"""\+?=\(\s*["']?([a-z][a-z0-9_]*=)""", text):
            take([m.group(1)], text.count("\n", 0, m.start()) + 1)
    return found


# --- the tree -----------------------------------------------------------------

def files(root):
    """The files looked at, from ROOT: scripts/facts.py is the one place that
    reads, so it is not among them."""
    out = []
    for where in WHERE:
        for folder, dirs, names in os.walk(os.path.join(root, where)):
            dirs[:] = [d for d in dirs if d not in ("node_modules", "__pycache__")]
            for name in names:
                path = os.path.relpath(os.path.join(folder, name), root).replace(os.sep, "/")
                if path != FACTS and is_code(os.path.join(root, path)):
                    out.append(path)
    return sorted(out)


def is_code(path):
    if path.endswith((".py",) + SHELL):
        return True
    if "." in os.path.basename(path):
        return False
    with open(path, "rb") as fh:
        return fh.read(2) == b"#!"


def is_python(path, text):
    return path.endswith(".py") or ("." not in os.path.basename(path) and "python" in text.split("\n", 1)[0])


def reads_of(path, text):
    return python_reads(text) if is_python(path, text) else shell_reads(text)


def keys_of(path, text):
    return python_keys(text) if is_python(path, text) else shell_keys(text)


def git(root, *args):
    try:
        out = subprocess.run(["git", "-C", root, *args], capture_output=True, text=True)
    except OSError:
        return None
    return out.stdout if out.returncode == 0 else None


def base_of(root):
    """The commit the tree is compared with, or None."""
    head = (git(root, "rev-parse", "HEAD") or "").strip()
    fork = (git(root, "merge-base", "HEAD", "origin/main") or "").strip()
    if fork and fork != head:
        return fork
    if (git(root, "status", "--porcelain", "--", *WHERE) or "").strip():
        return head or None
    return (git(root, "rev-parse", "--verify", "--quiet", "HEAD^1") or "").strip() or None


def newest(now, before, over):
    """The OVER sites of NOW that are the new ones, against BEFORE, the
    file's at the base: what was put in first, then the end of what was
    changed, then the file's last."""
    added, changed = [], []
    for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, [s.text for s in before], [s.text for s in now], autojunk=False).get_opcodes():
        if op == "insert":
            added += now[b1:b2]
        elif op == "replace":
            changed += now[b1:b2][::-1]
    rest = [s for s in now[::-1] if s not in added and s not in changed]
    return sorted((added + changed + rest)[:over], key=lambda s: s.line)


def check(root, reads=None, keys=None):
    """What is wrong in ROOT's tree, one `file:line: reason` each."""
    reads, keys = READS if reads is None else reads, KEYS if keys is None else keys
    errors, base = [], None
    for path in files(root):
        with open(os.path.join(root, path), encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        try:
            now, written = reads_of(path, text), keys_of(path, text)
        except SyntaxError as e:
            errors.append(f"{path}:{e.lineno or 1}: it cannot be parsed, so its reads of GitHub cannot be counted")
            continue
        over = len(now) - reads.get(path, 0)
        if over > 0:
            base = base or base_of(root)
            was = git(root, "show", f"{base}:{path}") if base else None
            # A file the base does not have is new, and so is all it reads.
            before, known = [], was is not None or bool(base and git(root, "cat-file", "-t", base))
            try:
                before = reads_of(path, was) if was is not None else []
            except SyntaxError:
                known = False
            said = "" if known else "; the base could not be read, so these are the file's last reads, not surely the new ones"
            for site in newest(now, before if known else now, over):
                errors.append(f"{path}:{site.line}: a read of GitHub outside {FACTS}: take it from the facts (the file has {len(now)} reads and its count in "
                              f"scripts/facts-boundary.py is {reads.get(path, 0)}, which only goes down{said})")
        for key, line in written:
            if key not in keys:
                errors.append(f"{path}:{line}: the board key `{key}` remembers a head, an engine version, a rerun or a retry: "
                              f"decide from the facts read again ({FACTS}), not from what was tried")
    return errors


def tree(root):
    """({file: its reads}, {key}) of ROOT's tree as it is."""
    reads, keys = {}, set()
    for path in files(root):
        with open(os.path.join(root, path), encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        count = len(reads_of(path, text))
        if count:
            reads[path] = count
        keys |= {k for k, _ in keys_of(path, text)}
    return reads, keys


# --- the self-test ----------------------------------------------------------------

def self_test():
    failed = []

    def same(what, got, want):
        print(("ok   " if got == want else "FAIL ") + what)
        if got != want:
            failed.append(what)
            print(f"     got  {got!r}\n     want {want!r}")

    def py(text):
        return [s.line for s in python_reads(text)]

    def sh(text):
        return [s.line for s in shell_reads(text)]
    same("a call of gh, by any name, is a read", py('a = gh("api", f"repos/{r}")\nb = run("issue", "view", "3")\nc = read(f"repos/{r}/pulls")\n'), [1, 2, 3])
    same("a `gh` process is a read, once", py('import subprocess\nsubprocess.run(["gh", "api", path], capture_output=True)\n'), [2])
    same("a word that is no command is not", py('d.get("run", "")\nd.get("issue")\nprint("api", "x")\nstart("run", "it")\n'), [])
    same("a write is not", py('gh("api", "-X", "POST", p)\ngh("issue", "edit", "3")\ngh("api", p, "-f", "a=b")\ngh_api("PATCH", p)\n'), [])
    same("a GET with fields is a read, as is a method nobody can tell", py('gh("api", "-X", "GET", p, "-f", "a=b")\ngh("api", "-X", how, p)\n'), [1, 2])
    same("a query reads, a mutation writes, by its name too",
         py('Q = """query { a }"""\nM = """mutation($i: ID!) { b }"""\ngh("api", "graphql", "-f", f"query={Q}")\ngh("api", "graphql", "-f", f"query={M}")\n'
            'gh("api", "graphql", "-f", f"query={other}")\n'), [3, 5])
    same("api.github.com is a read, unless its method writes",
         py(f'urlopen("https://{HOST}/x")\nAPI = "https://{HOST}"\nRequest("https://{HOST}/x", method="POST")\n'), [1, 2])
    same("a self-test does not count, nor does a docstring",
         py(f'def self_test():\n    gh("api", "x")\ndef one_test(check):\n    gh("api", "x")\ndef other():\n    """{HOST}"""\n'), [])
    same("a call into the facts does not", py("facts.read_item(repo, 3, gh, now)\nfacts.read_repository(repo, gh, now)\n"), [])
    same("a login or a version of gh does not", py('gh("auth", "status")\nsubprocess.run(["gh", "--version"])\n'), [])
    same("shell: reads, writes and comments",
         sh('x=$(gh api "repos/$r" --jq ".a | .b")\n# gh api x\ngh issue edit 3 --add-label a\ngh api -X POST "repos/$r/x"\ngh pr view 3 | cat; gh pr comment 3 --body b\n'), [1, 5])
    same("shell: a write carried on to the next line, a query over several",
         sh("gh api \\\n  -X PATCH repos/x\ngh api graphql -f query='\n  query { a }'\ngh api graphql -f query='\n  mutation { a }'\n"), [3])
    same("shell: curl", sh(f'curl -s "https://{HOST}/x"\ncurl -X POST \\\n  "https://{HOST}/x"\n'), [1])
    same("shell: a self-test does not count", sh('self_test() {\n  gh api x\n}\nif [ "${1:-}" = "--test" ]; then\n  gh api x\nfi\ngh api y\n'), [7])
    same("a key that remembers a try: set_board, the changes, a table",
         [k for k, _ in python_keys('set_board(r, n, foo_rerun_head=h, why=w)\ndone = {"bar_swept_ref": r, "waits": w}\nkeys["baz_head"] = h\nT = {A: "qux_tried"}\n'
                                      'board(r, n, f"zed_retry={x}")\n')],
         ["foo_rerun_head", "bar_swept_ref", "baz_head", "qux_tried", "zed_retry"])
    same("a shell command written in Python", py('subprocess.run("gh api repos/x", shell=True)\nos.system("gh issue edit 3 --title x")\nraise RuntimeError("gh api failed")\n'), [1])
    same("a dictionary of a file that writes no board is none", python_keys('x = {"head_sha": 1}\n'), [])
    same("a key given to `state set`, in Python and in shell",
         (python_keys('run([p, "state", "set", f"foo_retry={x}"])\n'), shell_keys('python3 receipts.py state set waits= "foo_head=\\"$h\\"" \\\n  foo_tries=1\n')),
         ([("foo_retry", 1)], [("foo_head", 1), ("foo_tries", 2)]))
    a, b, c = Site(1, "a"), Site(5, "b"), Site(9, "c")
    same("the new one is named, not the last", [s.line for s in newest([a, b, c], [Site(1, "a"), Site(4, "c")], 1)], [5])
    same("the lists hold what they say", ([v for v in READS.values() if v < 1], sorted(k for k in KEYS if not TRIED.search(k))), ([], []))
    print("facts-boundary self-test:", "FAIL" if failed else "ok")
    return 1 if failed else 0


def main(argv):
    if argv == ["--test"]:
        return self_test()
    if argv == ["list"]:
        reads, keys = tree(ROOT)
        print("\n".join(f'    "{path}": {n},' for path, n in sorted(reads.items())) + "\n\n" + "\n".join(sorted(keys)))
        return 0
    if argv == ["check"]:
        errors = check(ROOT)
        print("\n".join(errors) or f"facts-boundary: no new read of GitHub outside {FACTS}, and no new key that remembers a try")
        return 1 if errors else 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
