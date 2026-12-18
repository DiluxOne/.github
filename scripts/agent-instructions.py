#!/usr/bin/env python3
"""Whether the instructions an agent reads in a repository agree with the
organisation's block (#1303).

An agent reads more than AGENTS.md: CLAUDE.md, the files that complement
AGENTS.md wherever they live (rule files, `*.instructions.md`,
`.github/copilot-instructions.md`, `.claude/` agents, commands and skills,
a nested AGENTS.md), CONTRIBUTING.md, and the repository's own Markdown
those link to. Each paragraph of them is matched against org.yml
`instruction-contradictions` (data, with fixtures: a `pattern`, what it
`says`, the block's `rule` it contradicts, `listed` and `kept`); a
negation before the match in its sentence ("never", "do not", "nobody"),
or the engine as its subject ("the bot merges main into ..."), is no
contradiction. The organisation's block itself (between its dx:org
markers) is left out.

The patterns and the block are read from this script's own checkout (the
engine's, `.dx-central` in a workflow), never from the repository checked:
its files are only data that gets matched. Nothing of it is imported or
run, and files are capped by size and count.

  agent-instructions.py [--root DIR] [--repo NAME] [--repos FILE]
        check the checkout at DIR (the current directory by default): one
        line per finding, naming the file, the line and the rule, and an
        AGENTS.md without the organisation's current block or a CLAUDE.md
        that does not point to it (`@AGENTS.md`); exit 1 when there is
        one. Repository NAME marked `agents: false` in repos.yml (FILE, the
        engine's by default) is one agents do not work in: nothing is
        checked. With NAME, a finding fails only where `instruction-coherence`
        (its repos.yml entry, else org.yml) is `required`; under `warn` it is
        printed and the exit is 0. NAME also makes the repository's own
        GitHub URLs count as links. --annotate prints each finding as a
        GitHub annotation; --list prints the files it reads instead
  agent-instructions.py --test
        self-test (every entry's fixtures among them)
"""
import os
import posixpath
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CENTRAL = os.path.join(HERE, "..")
sys.path.insert(0, HERE)

START = "<!-- dx:org:start"
END = "<!-- dx:org:end -->"
KEY = "instruction-contradictions"
# Caps against a huge or pathological checkout (the job has 5 minutes).
MAX_FILES = 400
MAX_BYTES = 512 * 1024
# Directories never read: dependencies, and the engine's own checkouts in
# a workflow (`.dx-central`) or a run (`.dx-io`).
SKIP_DIRS = {".git", "node_modules", "vendor", ".dx-central", ".dx-io", ".venv", "venv", "dist", "build"}
# Hidden directories that hold instructions; any other is skipped.
HIDDEN_KEPT = {".github", ".claude"}
NEGATION = re.compile(r"(?i)\b(never|not|no longer|nobody|no one|don't|do not|does not|doesn't|instead of|neither|nor|without)\b|n't\b")
# The engine as the subject of what the pattern matched: it does it, and
# says so (the sweep's update of a branch, #934).
ENGINE = re.compile(r"(?i)\b(engine|bot|sweep|autopilot|workflow)\s+(itself\s+|also\s+|then\s+|already\s+)?$")
LINK = re.compile(r"\]\(([^)\s#]+\.md)(#[^)\s]*)?\)")
MODES = ("warn", "required")


def selected(path):
    """Whether PATH (relative, with `/`) is an instruction file an agent
    reads on its own."""
    parts = path.split("/")
    if any(p in SKIP_DIRS or (p.startswith(".") and p not in HIDDEN_KEPT) for p in parts[:-1]):
        return False
    name = parts[-1]
    if name in ("AGENTS.md", "CLAUDE.md"):
        return True
    if name == "CONTRIBUTING.md" and len(parts) <= 2:
        return True
    if path == ".github/copilot-instructions.md" or name.endswith(".instructions.md"):
        return True
    if len(parts) >= 2 and parts[-2] == "rules" and name.endswith(".md"):
        return True
    if parts[0] == ".claude" and len(parts) >= 3 and parts[1] in ("agents", "commands", "skills") and name.endswith(".md"):
        return True
    return False


def linked(path, text, home=""):
    """The repository's own Markdown files PATH links to by relative path,
    resolved from its directory, or by its URL on GitHub (HOME,
    `https://github.com/<org>/<repo>/blob/`, followed by any ref); none
    outside the repository."""
    out = []
    base = posixpath.dirname(path)
    for m in LINK.finditer(text):
        target = m.group(1)
        if home and target.startswith(home) and "/" in target[len(home):]:
            target, base_of = target[len(home):].split("/", 1)[1], ""
        elif "://" in target or target.startswith("/"):
            continue
        else:
            base_of = base
        resolved = posixpath.normpath(posixpath.join(base_of, target))
        if resolved.startswith("../") or resolved == "..":
            continue
        out.append(resolved)
    return out


def gather(paths, read, home=""):
    """{path: text} of the instruction files among PATHS (every file of the
    repository) and of the Markdown files they link to, READ(path) giving a
    file's text or None. Capped at MAX_FILES files of MAX_BYTES each."""
    have = set(paths)
    texts = {}
    for path in sorted(p for p in have if selected(p)):
        if len(texts) >= MAX_FILES:
            break
        text = read(path)
        if text is not None and len(text) <= MAX_BYTES:
            texts[path] = text
    for path in sorted(texts):
        for target in linked(path, texts[path], home):
            if target in texts or target not in have or len(texts) >= MAX_FILES:
                continue
            text = read(target)
            if text is not None and len(text) <= MAX_BYTES:
                texts[target] = text
    return texts


def without_block(text):
    """TEXT with the organisation's block blanked, its lines kept."""
    if START in text and END in text and text.index(START) < text.index(END):
        a, b = text.index(START), text.index(END) + len(END)
        return text[:a] + "\n" * text[a:b].count("\n") + text[b:]
    return text


def paragraphs(text):
    """(first line, text) of each paragraph: blank lines, headings and list
    items start a new one."""
    out, start, lines = [], 0, []
    for n, line in enumerate(text.splitlines(), 1):
        new_item = re.match(r"\s*([-*+]|\d+[.)])\s+|#{1,6}\s", line)
        if not line.strip() or (new_item and lines):
            if lines:
                out.append((start, "\n".join(lines)))
            lines = []
            if not line.strip():
                continue
        if not lines:
            start = n
        lines.append(line)
    if lines:
        out.append((start, "\n".join(lines)))
    return out


def kept(paragraph, at):
    """Whether the match at AT is said the other way: a negation before it
    in its sentence, or the engine as its subject."""
    before = paragraph[:at]
    cut = max(before.rfind(". "), before.rfind(".\n"), before.rfind("; "), before.rfind("! "), before.rfind("? "))
    sentence = before[cut + 1:] if cut >= 0 else before
    return bool(NEGATION.search(sentence) or ENGINE.search(" ".join(sentence.split()) + " "))


def contradictions(texts, rules):
    """(path, line, says, rule) of every paragraph of TEXTS ({path: text})
    that matches an entry of RULES (org.yml `instruction-contradictions`)
    and is not kept, the organisation's block aside. Pure."""
    out = []
    for path, text in sorted(texts.items()):
        for start, para in paragraphs(without_block(text)):
            for rule in rules:
                for m in re.finditer(str(rule.get("pattern") or "(?!)"), para):
                    if not kept(para, m.start()):
                        out.append((path, start + para[:m.start()].count("\n"), rule.get("says"), rule.get("rule")))
                        break
                else:
                    continue
                break
    return out


def safe(path):
    """A path as one printable line: a file name is the repository's, so a
    control character in it never starts a line of its own."""
    return re.sub(r"[\x00-\x1f\x7f]", "?", path)


def message(finding):
    path, line, says, rule = finding
    return (f"{safe(path)}:{line}: tells an agent {says}, which contradicts rule {rule} of the organisation's block "
            f"(agents-block.md; org.yml `{KEY}`)")


def read_checkout(root):
    """Every file's path under ROOT (relative, with `/`), and a reader."""
    paths = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and (not d.startswith(".") or d in HIDDEN_KEPT))
        rel = os.path.relpath(dirpath, root)
        for name in filenames:
            if name.endswith(".md"):
                paths.append(name if rel == "." else f"{rel.replace(os.sep, '/')}/{name}")

    def read(path):
        full = os.path.join(root, *path.split("/"))
        try:
            # A link is read only when it stays inside the checkout (a
            # CLAUDE.md that links to AGENTS.md is common).
            real, top = os.path.realpath(full), os.path.realpath(root)
            if not real.startswith(top + os.sep) or not os.path.isfile(real) or os.path.getsize(real) > MAX_BYTES:
                return None
            with open(full, encoding="utf-8", errors="replace") as fh:
                return fh.read()
        except OSError:
            return None
    return paths, read


def rules_of(conf):
    return [r for r in (conf.get(KEY) or []) if isinstance(r, dict)]


def carries(text, block):
    """Whether TEXT carries BLOCK, the organisation's current one, between
    its markers, each once: what `sync-repos.py`'s `with_block` leaves as it
    is."""
    if text.count(START) != 1 or text.count(END) != 1 or text.index(END) < text.index(START):
        return False
    a, b = text.index(START), text.index(END) + len(END)
    return text[a:b] == block.strip("\n")


def required_files(read, block):
    """What an agent would miss at the root (READ(path) gives a file's text
    or None): an AGENTS.md carrying the organisation's current block, and a
    CLAUDE.md that points to it (`@AGENTS.md`, or a link to it)."""
    out = []
    agents, claude = read("AGENTS.md"), read("CLAUDE.md")
    if agents is None:
        out.append("AGENTS.md: missing: the organisation's block reaches no agent here (`sync-repos.py files` writes it)")
    elif not carries(agents, block):
        out.append("AGENTS.md: does not carry the organisation's current block (agents-block.md; `sync-repos.py files` brings it in step)")
    if claude is None:
        out.append("CLAUDE.md: missing: Claude Code reads none of AGENTS.md here (a CLAUDE.md of one line, `@AGENTS.md`)")
    elif not re.search(r"(?m)^\s*@(\./)?AGENTS\.md\s*$", claude) and claude != agents:
        out.append("CLAUDE.md: does not point to AGENTS.md (a line of its own, `@AGENTS.md`)")
    return out


def check(root, conf, block, files=True, home=""):
    """(the finding lines of the checkout at ROOT: its contradictions and,
    with FILES, the AGENTS.md and CLAUDE.md it lacks; the files it read)."""
    paths, read = read_checkout(root)
    texts = gather(paths, read, home)
    found = [message(f) for f in contradictions(texts, rules_of(conf))]
    return (required_files(read, block) if files else []) + found, sorted(texts)


def mode_of(conf, repos, name):
    """What a finding does in repository NAME: `required` fails the check,
    `warn` only warns. Its repos.yml `instruction-coherence`, else org.yml's
    (`warn` by default); with no NAME (a local run), `required`."""
    import repos_conf
    if not name:
        return "required"
    mode = repos_conf.value(repos, name, "instruction-coherence") or conf.get("instruction-coherence") or "warn"
    if mode not in MODES:
        raise ValueError(f"`instruction-coherence` is `{mode}`: warn or required")
    return mode


def annotation(line, level):
    """A finding line as a GitHub annotation on its file and line."""
    m = re.match(r"([^:\n]+):(\d+)?:?", line)

    def prop(value):  # GitHub's escaping of a workflow command's property
        return value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A").replace(":", "%3A").replace(",", "%2C")
    text = line.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    where = f"file={prop(m.group(1))}" + (f",line={m.group(2)}" if m.group(2) else "") if m else ""
    return f"::{level} {where}::{text}" if where else f"::{level}::{text}"


def agents_work_in(repos, name):
    """Whether agents work in repository NAME: all do, unless its repos.yml
    entry says `agents: false`."""
    import repos_conf
    return repos_conf.value(repos, name, "agents", True) is not False


def self_test():
    import tempfile
    import org
    failures = []

    def ok(name, cond, detail=""):
        print(("ok   " if cond else "FAIL ") + name + ("" if cond else f": {detail}"))
        if not cond:
            failures.append(name)

    rules = rules_of(org.load())
    ok("org.yml has entries", bool(rules), rules)
    for r in rules:
        ok(f"entry has says, rule and fixtures: {r.get('says')}", all(r.get(k) for k in ("pattern", "says", "rule", "listed", "kept")), r)
        for line in r.get("listed") or []:
            got = contradictions({"CLAUDE.md": line + "\n"}, [r])
            ok(f"listed: {line}", len(got) == 1 and got[0][3] == r.get("rule"), got)
        for line in r.get("kept") or []:
            got = contradictions({"CLAUDE.md": line + "\n"}, rules)
            ok(f"kept: {line}", got == [], got)
    ok("selected: the files an agent reads",
       all(selected(p) for p in ("AGENTS.md", "CLAUDE.md", "CONTRIBUTING.md", ".github/CONTRIBUTING.md", ".github/copilot-instructions.md",
                                 "daw/rules/a.instructions.md", "rules/x.md", "sub/AGENTS.md", ".claude/skills/s/SKILL.md",
                                 ".claude/agents/a.md", ".claude/commands/c.md")))
    ok("selected: not the others",
       not any(selected(p) for p in ("README.md", "docs/x.md", "node_modules/a/AGENTS.md", ".dx-central/AGENTS.md",
                                     ".claude/settings.md", "a/b/CONTRIBUTING.md", ".cache/rules/x.md")))
    ok("linked: its own URL on GitHub, at any ref", linked("AGENTS.md", "[a](https://github.com/o/r/blob/main/docs/a.md) [b](https://github.com/o/x/blob/main/b.md)",
                                                         "https://github.com/o/r/blob/") == ["docs/a.md"])
    ok("mode_of: the repository's, else the organisation's, else warn; required locally",
       [mode_of({"instruction-coherence": "warn"}, {"repos": {"a": {"instruction-coherence": "required"}}}, "a"), mode_of({}, {}, "b"),
        mode_of({"instruction-coherence": "required"}, {}, "b"), mode_of({}, {}, "")] == ["required", "warn", "required", "required"])
    ok("annotation: on the file and its line", [annotation("a/B.md:3: x", "error"), annotation("CLAUDE.md: missing", "warning")]
       == ["::error file=a/B.md,line=3::a/B.md:3: x", "::warning file=CLAUDE.md::CLAUDE.md: missing"])
    ok("a file name never starts a line, nor breaks an annotation",
       "\n" not in message(("a\n::stop-commands::x.md", 1, "s", 13)) and annotation("a,b.md:2: x", "error").startswith("::error file=a%2Cb.md,line=2::"))
    ok("linked: relative, resolved, inside", linked("docs/a.md", "[x](../b.md) [y](c.md#s) [z](https://e/x.md) [w](../../out.md)") == ["b.md", "docs/c.md"])
    two = contradictions({"AGENTS.md": "# A\n\n" + START + "\nmerge `main` into the autopilot's branch\n" + END + "\n\nmerge `main` into the autopilot's branch\n"}, rules)
    ok("the block aside, the line named", [(p, n) for p, n, _, _ in two] == [("AGENTS.md", 7)], two)
    wrapped = contradictions({"CONTRIBUTING.md": "Intro.\n\nWhen it is behind, merge `main`\ninto the autopilot's branch.\n"}, rules)
    ok("a sentence wrapped over two lines is read whole", [n for _, n, _, _ in wrapped] == [3], wrapped)
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "docs"))
        with open(os.path.join(tmp, "CONTRIBUTING.md"), "w") as fh:
            fh.write("See [the flow](docs/flow.md).\n")
        with open(os.path.join(tmp, "docs", "flow.md"), "w") as fh:
            fh.write("Rebase the autopilot's branch on main when it is behind.\n")
        with open(os.path.join(tmp, "docs", "other.md"), "w") as fh:
            fh.write("Rebase the autopilot's branch on main when it is behind.\n")
        got = check(tmp, {KEY: rules}, "", files=False)[0]
        ok("a linked doc is read, an unlinked one is not", [g.split(":")[0] for g in got] == ["docs/flow.md"], got)
        block = START + " x -->\nrules\n" + END + "\n"
        with open(os.path.join(tmp, "AGENTS.md"), "w") as fh:
            fh.write("# A\n\n" + block + "\nOurs.\n")
        os.symlink("AGENTS.md", os.path.join(tmp, "CLAUDE.md"))
        got = required_files(read_checkout(tmp)[1], block)
        ok("a CLAUDE.md that links to AGENTS.md points to it", got == [], got)
        os.symlink("/etc/hostname", os.path.join(tmp, "rules.md"))
        ok("a link out of the checkout is not read", read_checkout(tmp)[1]("rules.md") is None)
    ok("carries: the current block, once", carries("# A\n" + block, block) and not carries("# A\n" + block + block, block)
       and not carries("# A\n" + block.replace("rules", "old"), block))
    ok("required_files: both missing", [g.split(":")[0] for g in required_files(lambda p: None, block)] == ["AGENTS.md", "CLAUDE.md"])
    ok("required_files: a CLAUDE.md with @AGENTS.md", required_files({"AGENTS.md": block, "CLAUDE.md": "# C\n\n@AGENTS.md\n"}.get, block) == [])
    ok("agents_work_in: unless `agents: false`", agents_work_in({"repos": {"a": {"agents": False}, "b": {}}}, "b")
       and not agents_work_in({"repos": {"a": {"agents": False}}}, "a") and agents_work_in({}, "z"))
    if failures:
        print(f"{len(failures)} failed")
        return 1
    print("all tests passed")
    return 0


def main(argv):
    if argv[:1] == ["--test"]:
        return self_test()
    opts = {"--root": ".", "--repo": "", "--repos": os.path.join(CENTRAL, "repos.yml")}
    flags = set()
    while argv[:1] and (argv[0] in ("--list", "--annotate") or (argv[0] in opts and len(argv) >= 2)):
        if argv[0] in opts:
            opts[argv[0]], argv = argv[1], argv[2:]
        else:
            flags.add(argv[0])
            argv = argv[1:]
    if argv:
        print(__doc__, file=sys.stderr)
        return 2
    import org
    root, name = opts["--root"], opts["--repo"]
    repos = org.load(opts["--repos"]) if name else {}
    if name and not agents_work_in(repos, name):
        print(f"{name}: `agents: false` in repos.yml, a repository agents do not work in: nothing to check.")
        return 0
    conf = org.load(os.path.join(CENTRAL, "org.yml"))
    with open(os.path.join(CENTRAL, "agents-block.md"), encoding="utf-8") as fh:
        block = fh.read()
    home = f"https://github.com/{conf.get('org')}/{name}/blob/" if name and conf.get("org") else ""
    found, read = check(root, conf, block, home=home)
    if "--list" in flags:
        print("\n".join(read))
        return 0
    mode = mode_of(conf, repos, name)
    for line in found:
        print(annotation(line, "error" if mode == "required" else "warning") if "--annotate" in flags else line)
    if found and mode == "warn":
        print(f"{len(found)} finding(s), a warning while `instruction-coherence` is `warn` (org.yml, repos.yml)")
        return 0
    if found:
        print(f"{len(found)} finding(s): the instructions agents read here do not agree with the organisation's block (docs/agents.md, \"Instructions that agree\")")
        return 1
    print("The instructions agents read agree with the organisation's block.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
