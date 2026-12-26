#!/usr/bin/env python3
"""The `gh` fields the scripts ask for (#1445 C2): every `gh <cmd> --json
<fields>` in scripts/*.py (argument lists: `run("pr", "view", n, "--json",
"number,title")`, `["gh", "run", "list", "--json", ...]`), in scripts/*.sh
and in the workflows' steps (`gh pr list --json number,title`), checked
against the fields the `gh` installed here knows, read live from `gh <cmd>
--json` with no field (gh prints the fields it knows). No listing is
committed: a `gh` upgrade of either image the jobs run on (`ubuntu-latest`
and the organisation's runner image, runner/Dockerfile) that drops a field
fails the check, which is its purpose. Only `--json` fields: GraphQL fields
are out of its scope.

A field list it cannot read (built at run time from something it cannot
follow) is named as unreadable and fails, never skipped. In Python it
follows string constants, `+`, `a if c else b`, f-strings of those,
`",".join(...)` of a list or a tuple of those (`*` and `dict.fromkeys`
included), an index of one, a name assigned only so in the same function or
at the module's top (a `for` over one included), and a parameter, from its
default and what every call of its function in the same file passes.

  gh-fields.py check [--root DIR]
        exit 1 naming each file, line, command and field `gh` does not know,
        and each unreadable one; 0 when every field is known
  gh-fields.py list [--root DIR]
        what it found, one `file:line: gh <cmd> --json <fields>` per line
  gh-fields.py --test
"""
import ast
import glob
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCES = ("scripts/*.py", "scripts/*.sh", ".github/workflows/*.yml", ".github/workflows/*.yaml")
# The commands of `gh` that take `--json` (their first word).
COMMANDS = ("pr", "issue", "run", "repo", "release", "label", "workflow", "search", "cache", "gist", "project", "ruleset",
            "secret", "variable", "codespace", "org", "attestation", "agent-task")
# The second word of a command whose first is unreadable (`run(what,
# "view", ...)`): still a `gh` command, so unreadable, never skipped.
VERBS = ("view", "list", "status", "checks")
HEADER = "Specify one or more comma-separated fields for `--json`:"


class Ask:
    """One `gh <cmd> --json <fields>`: where (`path`, `line`), the command's
    words (`cmd`, a tuple, or None when unreadable) and its field lists
    (`fields`, a set of tuples, one per way the code can build it, or None
    when unreadable)."""

    def __init__(self, path, line, cmd, fields):
        self.path, self.line, self.cmd, self.fields = path, line, cmd, fields

    def __repr__(self):
        return f"Ask({self.path!r}, {self.line}, {self.cmd!r}, {self.fields!r})"


def split_fields(text):
    """The fields of a `--json` value, in order. Pure."""
    return tuple(f.strip() for f in str(text).split(",") if f.strip())


# Python ---------------------------------------------------------------


class Env:
    """What the resolver reads of one Python source: every simple
    assignment of a name per function and at the module's top (a `for`
    over a sequence it can read included), each node's parent, the
    functions by name and every call by the name it calls."""

    def __init__(self, tree):
        self.tree, self.assigned, self.parents, self.funcs, self.calls = tree, {tree: {}}, {}, {}, {}
        for node in ast.walk(tree):
            for child in ast.iter_child_nodes(node):
                self.parents[child] = node
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.funcs.setdefault(node.name, []).append(node)
            if isinstance(node, ast.Call):
                name = node.func.id if isinstance(node.func, ast.Name) else node.func.attr if isinstance(node.func, ast.Attribute) else None
                if name:
                    self.calls.setdefault(name, []).append(node)
        self._visit(tree, tree)

    def _add(self, scope, name, value, stmt=None):
        self.assigned.setdefault(scope, {}).setdefault(name, []).append((value, stmt))

    def values(self, scope, use):
        """The values the name `use` can have from the assignments in
        `scope`: the one of the last assignment before it in a block around
        it, when no other assignment of the name comes between them, else
        every one."""
        every = self.assigned.get(scope, {}).get(use.id, [])
        around, node = set(), use
        while node in self.parents:
            node = self.parents[node]
            around.add(node)
        line = getattr(use, "lineno", 0)
        before = [(v, s) for v, s in every if s is not None and s.lineno <= line and self.parents.get(s) in around and s not in around]
        before += [(v, s) for v, s in every if s is not None and isinstance(s, (ast.For, ast.AsyncFor)) and s in around]
        if before:
            last = max(before, key=lambda x: x[1].lineno)
            if not any(s is not last[1] and (s is None or last[1].lineno < s.lineno <= line) for v, s in every):
                return [last[0]]
        return [v for v, _ in every]

    def _visit(self, node, scope):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                self.assigned.setdefault(child, {})
                self._visit(child, child)
                continue
            if isinstance(child, ast.Assign):
                for t in child.targets:
                    if isinstance(t, ast.Name):
                        self._add(scope, t.id, child.value, child)
                    else:
                        for n in ast.walk(t):
                            if isinstance(n, ast.Name):
                                self._add(scope, n.id, None, child)
            elif isinstance(child, (ast.AugAssign, ast.AnnAssign)) and isinstance(child.target, ast.Name):
                self._add(scope, child.target.id, child.value if isinstance(child, ast.AnnAssign) and child.value is not None else None,
                          child if isinstance(child, ast.AnnAssign) else None)
            elif isinstance(child, (ast.For, ast.AsyncFor, ast.comprehension)):
                if isinstance(child.target, ast.Name):
                    self._add(scope, child.target.id, ("item", child.iter), child if isinstance(child, (ast.For, ast.AsyncFor)) else None)
                else:
                    for n in ast.walk(child.target):
                        if isinstance(n, ast.Name):
                            self._add(scope, n.id, None, child if isinstance(child, (ast.For, ast.AsyncFor)) else None)
            elif isinstance(child, (ast.With, ast.AsyncWith)):
                for i in child.items:
                    for n in ast.walk(i.optional_vars) if i.optional_vars else ():
                        if isinstance(n, ast.Name):
                            self._add(scope, n.id, None, child)
            elif isinstance(child, ast.NamedExpr) and isinstance(child.target, ast.Name):
                self._add(scope, child.target.id, child.value)
            self._visit(child, scope)

    def scopes_of(self, node):
        """The functions around `node`, innermost first, then the module."""
        out = []
        while node in self.parents:
            node = self.parents[node]
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                out.append(node)
        return out + [self.tree]


LIMIT = 1024


def _cross(parts):
    """Every concatenation of one choice of each of `parts` (sets of
    tuples), or None past LIMIT. Pure."""
    out = {()}
    for p in parts:
        if p is None or len(out) * len(p) > LIMIT:
            return None
        out = {x + y for x in out for y in p}
    return out


def _param(env, fn, name, depth):
    """Every string the parameter `name` of the function `fn` can be: its
    default, and what each call of it in the same file passes (by keyword
    or by position), or None when one cannot be followed."""
    a = fn.args
    pos = a.posonlyargs + a.args
    defaults = dict(zip([x.arg for x in pos][len(pos) - len(a.defaults):], a.defaults))
    defaults.update({x.arg: d for x, d in zip(a.kwonlyargs, a.kw_defaults) if d is not None})
    index = [x.arg for x in pos].index(name) if name in [x.arg for x in pos] else None
    if isinstance(fn, ast.Lambda) or a.vararg is not None and name == a.vararg.arg or a.kwarg is not None and name == a.kwarg.arg:
        return None
    if index is not None and env.parents.get(fn) is not None and isinstance(env.parents[fn], ast.ClassDef):
        index -= 1
    out, calls = set(), env.calls.get(fn.name, [])
    if not calls:
        return None
    for call in calls:
        scopes = env.scopes_of(call)
        kw = [k for k in call.keywords if k.arg == name]
        if any(k.arg is None for k in call.keywords) and not kw:
            return None
        if kw:
            got = resolve_seq(kw[0].value, scopes, env, depth + 1, one=True)
        elif index is not None and index >= 0 and len(call.args) > index:
            if any(isinstance(x, ast.Starred) for x in call.args[:index + 1]):
                return None
            got = resolve_seq(call.args[index], scopes, env, depth + 1, one=True)
        elif name in defaults:
            got = resolve_seq(defaults[name], [env.tree], env, depth + 1, one=True)
        else:
            return None
        if got is None:
            return None
        out |= got
        if len(out) > LIMIT:
            return None
    return out


def resolve_seq(node, scopes, env, depth=0, one=False):
    """Every value `node` can be, as a set of tuples of strings: a string
    is a tuple of one (with `one`), a list or a tuple its items; None when
    it cannot be followed. `scopes` are the functions around it, innermost
    first, then the module. Pure."""
    if node is None or depth > 12:
        return None
    if isinstance(node, tuple) and node[0] == "item":
        seqs = resolve_seq(node[1], scopes, env, depth + 1)
        return None if seqs is None else {(x,) for s in seqs for x in s}
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return {(node.value,)} if one else None
    if isinstance(node, (ast.List, ast.Tuple)):
        parts = []
        for e in node.elts:
            parts.append(resolve_seq(e.value, scopes, env, depth + 1) if isinstance(e, ast.Starred) else resolve_seq(e, scopes, env, depth + 1, one=True))
        return _cross(parts)
    if isinstance(node, ast.IfExp):
        a, b = resolve_seq(node.body, scopes, env, depth + 1, one), resolve_seq(node.orelse, scopes, env, depth + 1, one)
        return None if a is None or b is None else a | b
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        a, b = resolve_seq(node.left, scopes, env, depth + 1, one), resolve_seq(node.right, scopes, env, depth + 1, one)
        if a is None or b is None or len(a) * len(b) > LIMIT:
            return None
        if one and all(len(x) == 1 for x in a | b):
            return {(x[0] + y[0],) for x in a for y in b}
        return {x + y for x in a for y in b}
    if isinstance(node, ast.JoinedStr) and one:
        out = {""}
        for v in node.values:
            inner = v.value if isinstance(v, ast.FormattedValue) else v
            if isinstance(v, ast.FormattedValue) and (v.format_spec or v.conversion not in (-1, 115)):
                return None
            got = resolve_seq(inner, scopes, env, depth + 1, one=True)
            if got is None or any(len(g) != 1 for g in got):
                return None
            out = {x + g[0] for x in out for g in got}
        return {(x,) for x in out}
    if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, int):
        items = _items(node.value, node.slice.value, scopes, env, depth + 1)
        if items is not None:
            got = [resolve_seq(n, scopes, env, depth + 1, one=True) for n in items]
            return None if any(g is None for g in got) else set().union(*got)
        seqs = resolve_seq(node.value, scopes, env, depth + 1)
        i = node.slice.value
        if seqs is None or any(not -len(s) <= i < len(s) for s in seqs):
            return None
        return {(s[i],) for s in seqs}
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        f, args = node.func, node.args
        if f.attr == "join" and len(args) == 1 and not node.keywords:
            sep, seqs = resolve_seq(f.value, scopes, env, depth + 1, one=True), resolve_seq(args[0], scopes, env, depth + 1)
            if sep is None or seqs is None or len(sep) != 1:
                return None
            return {(next(iter(sep))[0].join(s),) for s in seqs}
        if f.attr == "split" and len(args) == 1 and not node.keywords:
            sep, got = resolve_seq(args[0], scopes, env, depth + 1, one=True), resolve_seq(f.value, scopes, env, depth + 1, one=True)
            if sep is None or got is None or len(sep) != 1:
                return None
            return {tuple(g[0].split(next(iter(sep))[0])) for g in got}
        if f.attr == "fromkeys" and isinstance(f.value, ast.Name) and f.value.id == "dict" and len(args) == 1:
            seqs = resolve_seq(args[0], scopes, env, depth + 1)
            return None if seqs is None else {tuple(dict.fromkeys(s)) for s in seqs}
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("list", "tuple") and len(node.args) == 1:
        return resolve_seq(node.args[0], scopes, env, depth + 1)
    if isinstance(node, ast.Name):
        for scope in scopes:
            names = env.assigned.get(scope, {})
            if node.id in names:
                values = [resolve_seq(v, scopes, env, depth + 1, one) for v in env.values(scope, node)]
                if any(v is None for v in values):
                    return None
                return set().union(*values)
            if isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)) and node.id in _params(scope):
                return _param(env, scope, node.id, depth) if isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)) else None
        return None
    return None


def _items(node, i, scopes, env, depth):
    """The nodes the item `i` of the list or tuple `node` can be (through
    `a if c else b` and names), when its other items need not be read, or
    None. Pure."""
    if depth > 12:
        return None
    if isinstance(node, (ast.List, ast.Tuple)):
        if any(isinstance(e, ast.Starred) for e in node.elts) or not -len(node.elts) <= i < len(node.elts):
            return None
        return [node.elts[i]]
    if isinstance(node, ast.IfExp):
        a, b = _items(node.body, i, scopes, env, depth + 1), _items(node.orelse, i, scopes, env, depth + 1)
        return None if a is None or b is None else a + b
    if isinstance(node, ast.Name):
        for scope in scopes:
            names = env.assigned.get(scope, {})
            if node.id in names:
                got = [_items(v, i, scopes, env, depth + 1) if isinstance(v, ast.AST) else None for v in env.values(scope, node)]
                return None if any(g is None for g in got) else [n for g in got for n in g]
            if scope is not env.tree and node.id in _params(scope):
                return None
    return None


def _params(fn):
    a = fn.args
    names = [x.arg for x in a.posonlyargs + a.args + a.kwonlyargs]
    names += [x.arg for x in (a.vararg, a.kwarg) if x]
    return set(names)


def resolve(node, scopes, env):
    """Every string `node` can be, as a set, or None when it cannot be
    followed (`resolve_seq`). Pure."""
    got = resolve_seq(node, scopes, env, one=True)
    if got is None or any(len(g) != 1 for g in got):
        return None
    return {g[0] for g in got}


def _gh_args(elts):
    """The arguments of a `gh` call among `elts` (a call's positional
    arguments or a list's elements): without a leading "gh"."""
    if elts and isinstance(elts[0], ast.Constant) and elts[0].value == "gh":
        return elts[1:]
    return elts


def python_asks(path, text):
    """The `gh ... --json` asks of the Python source `text`. Pure."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    env = Env(tree)
    out = []
    for node in ast.walk(tree):
        elts = node.args if isinstance(node, ast.Call) else node.elts if isinstance(node, (ast.List, ast.Tuple)) else None
        if not elts:
            continue
        idx = [i for i, e in enumerate(elts) if isinstance(e, ast.Constant) and e.value == "--json"]
        if not idx or idx[0] + 1 >= len(elts):
            continue
        args = _gh_args(elts)
        if len(args) < 2 or any(isinstance(a, ast.Starred) for a in args[:2]):
            continue
        scopes = env.scopes_of(node)
        first, second = (resolve(a, scopes, env) for a in args[:2])
        if first is not None and not first <= set(COMMANDS):
            continue
        if first is None and not (second and second <= set(VERBS)):
            continue
        fields = resolve(elts[idx[0] + 1], scopes, env)
        cmds = None if first is None or second is None else {(a, b) for a in first for b in second}
        out.append(Ask(path, node.lineno, cmds, None if fields is None else {split_fields(f) for f in fields}))
    return out


# Shell and workflows --------------------------------------------------

GH_LINE = re.compile(r"(?<![\w$./-])gh\s+([a-z][a-z-]*)\s+([a-z][a-z-]*)\b(.*)")
JSON_ARG = re.compile(r"--json(?:=|\s+)(\"[^\"]*\"|'[^']*'|[^\s;|&)]+)")


def shell_asks(path, text):
    """The `gh ... --json` asks of shell text (a script, or a workflow's
    steps): a line, its continuations joined, that runs `gh <cmd> <sub>`
    with `--json <fields>`. Comments are left out. Pure."""
    out, lines = [], text.split("\n")
    i = 0
    while i < len(lines):
        start, line = i, lines[i]
        while line.rstrip().endswith("\\") and i + 1 < len(lines):
            i += 1
            line = line.rstrip()[:-1] + " " + lines[i].strip()
        i += 1
        code = line.split(" #", 1)[0] if not line.lstrip().startswith("#") else ""
        for m in GH_LINE.finditer(code):
            a, b, rest = m.group(1), m.group(2), m.group(3)
            if a not in COMMANDS:
                continue
            # Up to the next command on the line.
            rest = re.split(r"\s(?:\|\||&&|\||;)\s|\$\(|`", rest)[0]
            j = JSON_ARG.search(rest)
            if not j:
                continue
            value = j.group(1).strip("\"'")
            readable = "$" not in value and "`" not in value
            out.append(Ask(path, start + 1, {(a, b)}, {split_fields(value)} if readable else None))
    return out


def find(root=ROOT, sources=SOURCES):
    """Every ask in `root`'s sources, sorted by file and line."""
    out = []
    for pattern in sources:
        for path in sorted(glob.glob(os.path.join(root, pattern))):
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            with open(path, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
            out += python_asks(rel, text) if rel.endswith(".py") else shell_asks(rel, text)
    return sorted(out, key=lambda a: (a.path, a.line))


# gh's listing ---------------------------------------------------------


def parse_listing(text):
    """The fields `gh <cmd> --json` prints after HEADER, or None when it
    prints no such listing. Pure."""
    if HEADER not in text:
        return None
    after = text.split(HEADER, 1)[1].split("\n")
    out = set()
    for line in after[1:]:
        if not line.strip():
            if out:
                break
            continue
        if not line.startswith((" ", "\t")):
            break
        out.add(line.strip())
    return out or None


def live_listing(cmd):
    """The fields the installed `gh` knows for `cmd` (its two words), or
    None when it lists none."""
    try:
        got = subprocess.run(["gh", *cmd, "--json"], capture_output=True, text=True, timeout=60,
                             env={**os.environ, "GH_PROMPT_DISABLED": "1", "NO_COLOR": "1"})
    except (OSError, subprocess.TimeoutExpired):
        return None
    return parse_listing((got.stdout or "") + "\n" + (got.stderr or ""))


def problems(asks, listing=live_listing):
    """What fails, one line each: an unreadable command or field list, a
    command `gh` lists no fields for, and each field it does not know,
    named with its file, line and command. `listing(cmd)` gives the fields
    of a command (`live_listing`), read once each. Pure but `listing`."""
    out, known = [], {}
    for a in asks:
        where = f"{a.path}:{a.line}"
        if a.cmd is None:
            out.append(f"{where}: a `gh ... --json` whose command it cannot read; write the command's words as strings")
            continue
        if a.fields is None:
            out.append(f"{where}: `gh {' / '.join(' '.join(c) for c in sorted(a.cmd))} --json` with fields built at run time it cannot read; "
                       f"write them as strings (a constant, `+`, `x if c else y`)")
            continue
        for cmd in sorted(a.cmd):
            if cmd not in known:
                known[cmd] = listing(cmd)
            if known[cmd] is None:
                out.append(f"{where}: `gh {' '.join(cmd)}` lists no `--json` fields here")
                continue
            for fields in sorted(a.fields):
                for f in fields:
                    if f not in known[cmd]:
                        out.append(f"{where}: `gh {' '.join(cmd)} --json` has no field `{f}`")
    return list(dict.fromkeys(out))


def gh_version():
    try:
        return subprocess.run(["gh", "--version"], capture_output=True, text=True, timeout=30).stdout.split("\n")[0].strip()
    except OSError:
        return "no gh"


def self_test():
    failed = []

    def check(name, got, want):
        ok = got == want
        print(("ok   " if ok else "FAIL ") + name + ("" if ok else f": got {got!r}, want {want!r}"))
        if not ok:
            failed.append(name)

    py = '''
FIELDS = "number,title"
def a(run, repo, what, pick):
    run("pr", "view", "1", "--repo", repo, "--json", "number,body")
    fields = "labels" + (",isDraft" if pick else ",closedByPullRequestsReferences")
    run("issue" if pick else "pr", "view", "1", "--json", fields)
    run(what, "view", "1", "--json", "number")
    run("pr", "list", "--json", pick)
    run("python3", "x.py", "--json", "out")
    target = repo
    target = ("pr", repo) if pick else ("issue", repo)
    run(target[0], "view", "1", "--json", ",".join(dict.fromkeys(["number", *FIELDS.split(",")])))
    for kind in ("issue", "pr"):
        run(kind, "list", "--json", "title")
    b(run, "state")
def b(run, fields, more="url"):
    run("run", "view", "--json", fields + "," + more)
    sh(["gh", "run", "list", "--json", FIELDS])
    ap.add_argument("--json", action="store_true")
'''
    got = python_asks("s.py", py)
    check("python: constants, `+`, `if`, a module constant, a list with gh, an index, a join, a loop and a parameter",
          sorted([(a.line, a.cmd, a.fields) for a in got], key=lambda x: x[0]),
          [(4, {("pr", "view")}, {("number", "body")}),
           (6, {("issue", "view"), ("pr", "view")}, {("labels", "isDraft"), ("labels", "closedByPullRequestsReferences")}),
           (7, None, {("number",)}),
           (8, {("pr", "list")}, None),
           (12, {("issue", "view"), ("pr", "view")}, {("number", "title")}),
           (14, {("issue", "list"), ("pr", "list")}, {("title",)}),
           (17, {("run", "view")}, {("state", "url")}),
           (18, {("run", "list")}, {("number", "title")})])
    sh = 'x=$(gh pr view "$n" --repo "$r" --json state,title -q .state)\n# gh pr view --json nope\n' \
         'gh run list \\\n  --repo "$r" --json "$f"\ngh api repos/x --jq .y\ngh issue list --json=number,body | jq .\n'
    check("shell: a line, a comment left out, a continuation, an unreadable value, --json=",
          [(a.line, a.cmd, a.fields) for a in shell_asks("s.sh", sh)],
          [(1, {("pr", "view")}, {("state", "title")}), (3, {("run", "list")}, None), (6, {("issue", "list")}, {("number", "body")})])
    listing = f"{HEADER}\n  body\n  number\n  title\n\nmore\n"
    check("the listing gh prints", parse_listing(listing), {"body", "number", "title"})
    check("no listing", parse_listing("unknown command"), None)
    fake = {("pr", "view"): {"number", "body", "labels", "isDraft", "title"}, ("issue", "view"): {"labels", "isDraft", "number", "title"},
            ("run", "list"): {"number", "title"}, ("run", "view"): {"state", "url"}, ("issue", "list"): {"title"}, ("pr", "list"): {"title"}}
    check("problems: each unknown field, the unreadable ones, a command with no listing",
          problems(got + [Ask("t.sh", 2, {("gist", "x")}, {("a",)})], fake.get),
          ["s.py:6: `gh issue view --json` has no field `closedByPullRequestsReferences`",
           "s.py:6: `gh pr view --json` has no field `closedByPullRequestsReferences`",
           "s.py:7: a `gh ... --json` whose command it cannot read; write the command's words as strings",
           "s.py:8: `gh pr list --json` with fields built at run time it cannot read; write them as strings (a constant, `+`, `x if c else y`)",
           "t.sh:2: `gh gist x` lists no `--json` fields here"])
    check("problems: every field known", problems([Ask("s.py", 4, {("pr", "view")}, {("number", "body")})], fake.get), [])
    print("all tests passed" if not failed else "some tests failed")
    return 1 if failed else 0


def main(argv):
    if argv[:1] == ["--test"]:
        return self_test()
    if not argv or argv[0] not in ("check", "list"):
        print(__doc__, file=sys.stderr)
        return 2
    root = argv[argv.index("--root") + 1] if "--root" in argv else ROOT
    asks = find(root)
    if argv[0] == "list":
        for a in asks:
            cmds = "?" if a.cmd is None else " / ".join(" ".join(c) for c in sorted(a.cmd))
            fields = "?" if a.fields is None else " / ".join(",".join(f) for f in sorted(a.fields))
            print(f"{a.path}:{a.line}: gh {cmds} --json {fields}")
        return 0
    found = problems(asks)
    if found:
        print(f"{len(found)} `--json` field(s) the installed gh ({gh_version()}) does not know, or cannot be read:")
        for p in found:
            print(f"::error::{p}")
        return 1
    print(f"every `--json` field the scripts ask ({len(asks)} asks) is known to {gh_version()}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
