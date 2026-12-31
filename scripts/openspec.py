#!/usr/bin/env python3
"""What a repository says of how it behaves, and whether a change left it
false (#1372, #2039).

A repository describes its behaviour as OpenSpec does, one
`openspec/specs/<capability>/spec.md` per capability: a requirement is a
heading `### Requirement: <name>`, a scenario of it a heading
`#### Scenario: <name>`, and a scenario names each test that proves it on a
line of its own, the file and the test's name each between backticks:

  - **TEST** `tests/test_app.py` `test_greets_by_name`

  openspec.py check --base REF --head REF --title TITLE --body-file PATH
        in the repository's checkout: what the change from the merge base of
        BASE and HEAD to HEAD must still say of the behaviour it alters.
        Prints one finding a line, `error<TAB>text` or `warning<TAB>text`,
        or one line that says why nothing is asked. Exit 0 with no error, 1
        with one, 2 when it could not run (the reason on stderr). A change
        of behaviour that changes no requirement is an error, which names
        the requirements it leaves as they were: those whose own test
        changed (the block of that test, not merely its file), else those
        that name a changed file. A requirement whose test changed is asked
        for too when only another requirement changed.
  openspec.py mode REPOSITORY
        what an error does in REPOSITORY: `required` fails the conventions
        check, `warn` only warns. Its repos.yml `behaviour-description`,
        else org.yml's
  openspec.py --test
        self-test

Everything is read from git, between two commits, as text: nothing of the
repository is imported or run. scripts/conventions.sh runs `check`, so the
conventions check and the local review give the same answer; the rule is
rules/behaviour-description.md. `parse` is the reader every other script
that reads a description goes through.
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CENTRAL = os.path.join(HERE, "..")
sys.path.insert(0, HERE)

KEY = "behaviour-description"
MODES = ("warn", "required")
FOLDER = "openspec/"
SPEC = re.compile(r"openspec/specs/[^/]+/spec\.md")
# Caps against a huge or hostile file (the job has 5 minutes): a description
# past them cannot be read, which is never a pass; a test file past MAX_TEST
# counts as changed whole.
MAX_SPEC, MAX_SPECS, MAX_TEST = 1 << 20, 1000, 2 << 20
# The most names one finding lists; the rest are counted.
NAMED = 5
HEADING = re.compile(r" {0,3}(#{1,6})(?:[ \t]+(.*))?$")
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)$")
TEST = re.compile(r"- \*\*TEST\*\* +`([^`]+)` +`([^`]+)`$")
# What separates two paths in a requirement's text.
PATHS = re.compile(r"[\w.@+/-]+")


class Unread(Exception):
    """The check cannot tell: said, and never a pass."""


# --- the description, as text -------------------------------------------------

def unfenced(text):
    """(line, whether it is outside code fences) of every line of TEXT."""
    fence = ""
    for line in str(text or "").replace("\r\n", "\n").split("\n"):
        m = FENCE.match(line)
        if fence:
            yield line, False
            if m and m.group(1).startswith(fence) and not m.group(2).strip():
                fence = ""
        elif m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence = m.group(1)
            yield line, False
        else:
            yield line, True


def heading(line):
    """(level, title) of a Markdown heading, (0, "") for any other line."""
    m = HEADING.match(line.rstrip())
    if not m:
        return 0, ""
    title = (m.group(2) or "").strip()
    bare = title.rstrip("#")
    if bare != title and (not bare or bare[-1] in " \t"):
        title = bare.rstrip()
    return len(m.group(1)), title


def named(title, word):
    """The name of a heading `WORD: <name>`, "" for another."""
    return title[len(word) + 1:].strip() if title.startswith(word + ":") else ""


def parse(text):
    """The requirements of a description, in file order: [{name, text,
    scenarios: [{name, text, tests: [(file, name)]}]}]. `text` goes from the
    heading, itself included, to the next requirement, scenario or higher
    heading, so a requirement's leaves its scenarios out. Headings and TEST
    lines inside a code fence are text. A text with no requirement gives [].
    Pure."""
    out, requirement, scenario = [], None, None
    for line, outside in unfenced(text):
        level, title = heading(line) if outside else (0, "")
        if level == 3 and named(title, "Requirement"):
            requirement, scenario = {"name": named(title, "Requirement"), "text": [], "scenarios": []}, None
            out.append(requirement)
        elif level == 4 and requirement and named(title, "Scenario"):
            scenario = {"name": named(title, "Scenario"), "text": [], "tests": []}
            requirement["scenarios"].append(scenario)
        elif 0 < level < 4:
            requirement = scenario = None
        part = scenario or requirement
        if part is None:
            continue
        part["text"].append(line)
        m = TEST.match(line.strip()) if outside and scenario else None
        if m:
            scenario["tests"].append((m.group(1), m.group(2)))
    for requirement in out:
        for part in [requirement, *requirement["scenarios"]]:
            part["text"] = "\n".join(part["text"])
    return out


def whole(requirement):
    """A requirement's words, its scenarios' too, however they are wrapped."""
    return " ".join(" ".join([requirement["text"], *(s["text"] for s in requirement["scenarios"])]).split())


# --- the block of a test ------------------------------------------------------

DEFINES = {"def", "function", "func", "fn", "fun", "sub", "void", "class", "@test"}
# The words a test or a function starts with, where an unfinished block ends.
STARTS = DEFINES | {"it", "test", "describe", "public", "protected", "private", "static", "abstract", "final", "async"}
QUOTES = "'\"`"
ABOVE = ("@", "#", "//", "/*", "*")


def indent(line):
    return len(line) - len(line.lstrip())


def defines(line, name):
    """Whether LINE defines the test NAME: `def name`, `function name(`,
    `name() {` or a call with the name as its first string (`it('name',`)."""
    at = line.find(name)
    while at >= 0:
        before, after = line[:at], line[at + len(name):]
        words = before.split()
        if before[-1:] and before[-1] in QUOTES:
            opened = before[:-1].rstrip()
            if after[:1] == before[-1] and (opened.endswith("(") or opened == "@test"):
                return True
        elif not (after[:1].isalnum() or after[:1] == "_"):
            if words and words[-1] in DEFINES and before[-1].isspace():
                return True
            if not words and after.lstrip().startswith("()"):
                return True
        at = line.find(name, at + 1)
    return False


def quoted(line, quote):
    """The triple quote still open after LINE, QUOTE the one open before it."""
    at = 0
    while True:
        found = [(line.find(q, at), q) for q in ([quote] if quote else ['"""', "'''"])]
        found = [f for f in found if f[0] >= 0]
        if not found:
            return quote
        at, q = min(found)
        at, quote = at + 3, "" if quote else q


def end_of(lines, at, python):
    """The last line of the block that starts at line AT."""
    depth, end = indent(lines[at]), at
    quote = quoted(lines[at], "") if python else ""
    for n in range(at + 1, len(lines)):
        line, inside = lines[n], quote
        quote = quoted(line, quote) if python else ""
        if not line.strip():
            continue
        here, text = indent(line), line.strip()
        closes = here == depth and text[0] in ")]}"
        if inside or here > depth or (python and closes):
            end = n
        elif python:
            break
        elif closes or (here == depth and text == "end"):
            end = n
            if text[-1] not in "([{":
                break
        elif end == at and here == depth and text == "{":
            end = n
        elif end == at or re.split(r"[\s(.]", text, maxsplit=1)[0] in STARTS:
            break
        else:  # text of a string that keeps no indentation
            end = n
    return end


def start_of(lines, at):
    """The first line of what sits on the block at line AT: its decorators,
    attributes and comment."""
    depth, start = indent(lines[at]), at
    for n in range(at - 1, -1, -1):
        if not lines[n].strip():
            break
        here, text = indent(lines[n]), lines[n].strip()
        if here == depth and text.startswith(ABOVE):
            start = n
        elif here < depth or (here == depth and text[0] not in ")]}"):
            break
    return start


def block(lines, name, python):
    for at, line in enumerate(lines):
        if name and defines(line, name):
            return lines[start_of(lines, at):end_of(lines, at, python) + 1]
    return None


def block_of(path, text, name):
    """The lines of the test NAME in TEXT, the file PATH's, or None when it
    is not there. A name is the test's own, or its class and its own
    (`TestApp::test_x`); a parameter (`test_x[a]`) is its test's. Read by
    its indentation, whatever the language, never parsed nor run. Pure."""
    lines, python = str(text or "").split("\n"), str(path).endswith(".py")
    parts = [p.split("[")[0] or p for p in name.split("::")]
    for way in ([name], parts, parts[-1:]):
        found = lines
        for part in way:
            found = block(found, part, python) if found else None
        if found:
            return "\n".join(line.rstrip() for line in found)
    return None


# --- what changed, from git ---------------------------------------------------

def git(*args):
    got = subprocess.run(["git", "--literal-pathspecs", "-c", "core.quotepath=off", *args], capture_output=True, timeout=120, check=False)
    if got.returncode:
        raise Unread(f"git {args[0]}: {got.stderr.decode('utf-8', 'replace')}")
    return got.stdout


def commit(ref):
    return git("rev-parse", "--verify", "--quiet", "--end-of-options", ref + "^{commit}").decode().strip()


def changed_files(base, head):
    """Every path the change touches, a renamed file's two."""
    out = git("diff", "--no-ext-diff", "--no-renames", "--name-only", "-z", base, head)
    return [p.decode("utf-8", "replace") for p in out.split(b"\0") if p]


def described(sha):
    """Every requirement the commit SHA describes, with its `path`."""
    out = []
    for entry in git("ls-tree", "-r", "-l", "-z", "--full-tree", sha, "--", "openspec/specs").split(b"\0"):
        meta, _, path = entry.decode("utf-8", "replace").partition("\t")
        if not SPEC.fullmatch(path):
            continue
        _, kind, blob, size = meta.split()
        if kind != "blob":
            continue
        if int(size) > MAX_SPEC:
            raise Unread(f"{path} is {size} bytes, more than the {MAX_SPEC} a description may be")
        out.append((path, blob))
    if len(out) > MAX_SPECS:
        raise Unread(f"{len(out)} descriptions, more than the {MAX_SPECS} it reads")
    return [{**r, "path": path} for path, blob in out for r in parse(git("cat-file", "blob", blob).decode("utf-8", "replace"))]


def file_at(sha, path):
    """The text of PATH at SHA: "" when it is not there, None when it is too
    large to read."""
    try:
        if int(git("cat-file", "-s", f"{sha}:{path}")) > MAX_TEST:
            return None
        return git("cat-file", "blob", f"{sha}:{path}").decode("utf-8", "replace")
    except Unread:
        return ""


def tests_changed(requirements, changed, read_base, read_head):
    """Those of REQUIREMENTS one of whose tests changed: the block of the
    test, among the CHANGED files; READ_BASE and READ_HEAD give a file's
    text at each side ("" when missing, None when it is not read)."""
    texts, blocks, out = {}, {}, []
    for r in requirements:
        for test in dict.fromkeys(t for s in r["scenarios"] for t in s["tests"]):
            path, name = test
            if path not in changed:
                continue
            if path not in texts:
                texts[path] = (read_base(path), read_head(path))
            if test not in blocks:
                blocks[test] = None in texts[path] or block_of(path, texts[path][0], name) != block_of(path, texts[path][1], name)
            if blocks[test]:
                out.append(r)
                break
    return out


def naming(requirements, changed):
    """Those of REQUIREMENTS whose text or test file names a CHANGED file."""
    return [r for r in requirements if any(p.rstrip(".") in changed for p in PATHS.findall(whole(r)))]


# --- the check ----------------------------------------------------------------

def clean(text, limit=200):
    """TEXT, which is anyone's, as part of one printed line: no control or
    direction character, so no name starts a line or a workflow command."""
    text = " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f -‮⁦-⁩]", " ", str(text)).split())
    text = text.encode("utf-8", "replace").decode("utf-8")
    return text if len(text) <= limit else text[:limit - 1] + "…"


def listed(items):
    """A few of ITEMS, the rest counted."""
    return ", ".join(items[:NAMED]) + (f" and {len(items) - NAMED} more" if len(items) > NAMED else "")


def names(requirements):
    many = "requirements" if len(requirements) > 1 else "requirement"
    return f"the {many} " + listed([f"\"{clean(r['name'])}\" ({clean(r['path'])})" for r in requirements])


NONE = "`Behaviour: none, <reason>` in the description's What changes"


def judge(changed, before, after, read_base, read_head):
    """The findings, [(level, text)], of a change to the paths CHANGED that
    finds the requirements BEFORE and leaves AFTER, or why nothing is asked,
    [("", text)]. Pure but for the two readers."""
    asked = [p for p in changed if not p.startswith(FOLDER)]
    if not asked:
        return [("", "Nothing is asked of openspec/: no changed file is one a repository behaves by.")]
    kept = {(r["name"], whole(r)) for r in after} & {(r["name"], whole(r)) for r in before}
    same = [r for r in before if (r["name"], whole(r)) in kept]
    updated = [r for r in before + after if (r["name"], whole(r)) not in kept]
    left = tests_changed(same, set(changed), read_base, read_head)
    files = listed([clean(p) for p in asked])
    if left:
        return [("error", f"This change alters a behaviour already described and leaves its description as it was: {names(left)}, whose test "
                          "changed. Change what it says with the code (rules/behaviour-description.md).")]
    if updated:
        return [("", f"The description changed with the behaviour: {names(list({r['name']: r for r in updated}.values()))}.")]
    told = naming(same, set(changed))
    if told:
        return [("error", f"This change alters behaviour ({files}) and leaves the description of it as it was: {names(told)} names what changed. "
                          f"Change what it says, or add a requirement, with the code; if no behaviour changes, write {NONE} (rules/behaviour-description.md).")]
    return [("error", f"This change alters behaviour ({files}) that no requirement describes: add a `### Requirement: <name>` with its scenarios to "
                      f"openspec/specs/<capability>/spec.md; if no behaviour changes, write {NONE} (rules/behaviour-description.md).")]


def check(base, head):
    base, head = commit(base), commit(head)
    start = git("merge-base", base, head).decode().strip()
    return judge(changed_files(start, head), described(start), described(head), lambda p: file_at(start, p), lambda p: file_at(head, p))


# --- the setting --------------------------------------------------------------

def mode_of(conf, repos, name):
    """What an error does in repository NAME: its repos.yml
    `behaviour-description`, else org.yml's (`warn` by default)."""
    import repos_conf
    mode = repos_conf.value(repos, name, KEY) or conf.get(KEY) or "warn"
    if mode not in MODES:
        raise ValueError(f"`{KEY}` is `{mode}`: warn or required")
    return mode


# --- self-test ----------------------------------------------------------------

def self_test():
    failed = []

    def ok(name, got, want):
        print(("ok   " if got == want else "FAIL ") + name + ("" if got == want else f": got {got!r}, want {want!r}"))
        if got != want:
            failed.append(name)

    one = "### Requirement: A thing\nIt SHALL.\n\n#### Scenario: Now\n- **TEST** `t/a.py` `test_a`\n"
    ok("parse: a closing run of #, and one that is part of the name", [r["name"] for r in parse("### Requirement: In C# ###\n### Requirement: In C#\n")], ["In C#", "In C#"])
    ok("parse: a fence closes only with its own mark", [r["name"] for r in parse("~~~\n```\n### Requirement: no\n~~~\n### Requirement: yes\n")], ["yes"])
    ok("parse: a longer fence is not closed by a shorter one", parse("````\n```\n### Requirement: no\n```\n````\n"), [])
    ok("parse: a scenario of no requirement, and one after another heading", (parse("#### Scenario: x\n"), parse(one + "## Other\n#### Scenario: y\n")[0]["scenarios"][0]["name"]), ([], "Now"))
    ok("parse: a TEST line of the one form", [parse(one.replace("- **TEST** `t/a.py` `test_a`", line))[0]["scenarios"][0]["tests"] for line in
                                              ("  - **TEST** `a` `b c`", "- TEST `a` `b`", "- **TEST** a b", "- **TEST** `a`", "```\n- **TEST** `a` `b`\n```")],
       [[("a", "b c")], [], [], [], []])
    ok("parse: the texts put together are the text", "\n".join([parse(one)[0]["text"], parse(one)[0]["scenarios"][0]["text"]]), one)

    python = "class TestA:\n    @mark(\n        1,\n    )\n    def test_x(\n        self,\n    ):\n        assert '''\nzero\n''' == 1\n\n    def test_y(self):\n        pass\n\n\nclass TestB:\n    def test_x(self):\n        return 2\n"
    ok("block: a Python test, its decorator and a string with no indentation", block_of("t.py", python, "test_x").split("\n")[0::7], ["    @mark(", "zero"])
    ok("block: it ends where the next test starts", "test_y" in block_of("t.py", python, "test_x"), False)
    ok("block: of its class", block_of("t.py", python, "TestB::test_x"), "    def test_x(self):\n        return 2")
    ok("block: a parameter is its test's", block_of("t.py", python, "test_y[a-1]"), "    def test_y(self):\n        pass")
    ok("block: a name that is only the start of another", block_of("t.py", python, "test"), None)
    js = "describe('a', () => {\n  // says it\n  it('greets a person', async () => {\n    run(`\nx\n`);\n  });\n  it('waves', () => expect(1).toBe(1));\n  it('leaves', () => {});\n});\n"
    ok("block: a JavaScript test by its title", block_of("t.js", js, "greets a person"), "\n".join(js.split("\n")[1:7]))
    ok("block: one of a single line", block_of("t.js", js, "waves"), "  it('waves', () => expect(1).toBe(1));")
    php = "class T {\n    /**\n     * @dataProvider d\n     */\n    public function test_a(\n        int $n\n    ): void {\n        go();\n    }\n\n    public function test_b(): void\n    {\n        go();\n    }\n}\n"
    ok("block: a PHP test, its comment and its signature on several lines", block_of("t.php", php, "test_a"), "\n".join(php.split("\n")[1:9]))
    ok("block: a PHP test whose brace has its own line", block_of("t.php", php, "test_b"), "\n".join(php.split("\n")[10:14]))
    ok("block: a shell function, and a bats test", (block_of("t.sh", "a() {\n  x\n}\nb() {\n  y\n}\n", "b"), block_of("t.bats", "@test \"b c\" {\n  y\n}\n", "b c")),
       ("b() {\n  y\n}", "@test \"b c\" {\n  y\n}"))
    ok("clean: one line, no control character, held to its length", (clean("a\r\nb\x1b[1m c"), len(clean("x" * 999))), ("a b [1m c", 200))
    many = [{"name": f"n{i}", "path": "p"} for i in range(NAMED + 2)]
    ok("names: a few, the rest counted", names(many).endswith("\"n4\" (p) and 2 more"), True)
    was = parse(one)[0] | {"path": "p"}
    ok("judge: a requirement moved to another file is not a changed one",
       judge(["t/a.py", "a.py"], [was], [was | {"path": "q"}], lambda p: "def test_a():\n    1\n", lambda p: "def test_a():\n    2\n")[0][0], "error")
    ok("judge: a test file too large to read counts as changed", judge(["t/a.py"], [was], [was], lambda p: "", lambda p: None)[0][0], "error")
    print(f"{len(failed)} failed" if failed else "all tests passed")
    return 1 if failed else 0


def options(argv):
    """`--name value` pairs of `check`, every one of them asked for."""
    wanted = ("--base", "--head", "--title", "--body-file")
    got = dict(zip(argv[0::2], argv[1::2]))
    return got if len(argv) == 2 * len(wanted) and set(got) == set(wanted) else None


def main(argv):
    if argv == ["--test"]:
        return self_test()
    if argv[:1] == ["mode"] and len(argv) == 2:
        import org
        print(mode_of(org.load(), org.load(os.path.join(CENTRAL, "repos.yml")), argv[1]))
        return 0
    given = options(argv[1:]) if argv[:1] == ["check"] else None
    if given is None:
        print(__doc__, file=sys.stderr)
        return 2
    found = check(given["--base"], given["--head"])
    for level, text in found:
        print(f"{level}\t{text}" if level else text)
    return 1 if any(level == "error" for level, _ in found) else 0


if __name__ == "__main__":
    # A name with a character the terminal's encoding lacks is still printed.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as e:  # noqa: BLE001  not told is 2, never the 1 of a finding
        print(clean(f"{type(e).__name__}: {e}" if not isinstance(e, Unread) else e, 500), file=sys.stderr)
        sys.exit(2)
