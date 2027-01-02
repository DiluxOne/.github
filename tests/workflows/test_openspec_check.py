"""A change of behaviour comes with its description (#1372, #2039):
scripts/openspec.py reads the requirements of `openspec/specs/`, and its
`check`, which scripts/conventions.sh runs for the conventions check and the
local review, asks a pull request that changes behaviour to change the
requirement that describes it, and each requirement it adds or changes to
name tests that are there (#2040); its `validate` runs OpenSpec's own
validator. Every case runs the command, or conventions.sh, on a scratch
repository, with `npm` and `node` stubbed: "Test first" has no network, and
pull-request.yml runs the real validator on this repository's description."""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/openspec.py"
CONVENTIONS = ROOT / "scripts/conventions.sh"
SPEC = "openspec/specs/greeting/spec.md"

HELLO = "def hello(name):\n    return 'Hello ' + name\n"
TESTS = """import app


def test_greets_by_name():
    said = app.hello('Ana')
    assert said == 'Hello Ana'


def test_says_goodbye():
    assert app.bye() == 'Bye'
"""
GREETS = """### Requirement: It greets a person by name
The app SHALL greet with the name it is given.

#### Scenario: A name is given
- **WHEN** the app is given a name
- **THEN** it greets with it
- **TEST** tests/test_app.py::test_greets_by_name
"""
LEAVES = """### Requirement: It says goodbye
The app SHALL say goodbye.

#### Scenario: Someone leaves
- **WHEN** someone leaves
- **THEN** it says goodbye
- **TEST** tests/test_app.py::test_says_goodbye
"""


def described(*requirements):
    return "# greeting\n\n## Purpose\n\nHow the app greets.\n\n## Requirements\n\n" + "\n".join(requirements)


BASE = {"app.py": HELLO, "tests/test_app.py": TESTS, SPEC: described(GREETS, LEAVES)}
# The greeting changes, and its test with it.
SHOUT = {"app.py": HELLO.replace("Hello", "HELLO"), "tests/test_app.py": TESTS.replace("Hello Ana", "HELLO Ana")}


def body(*lines):
    return "## 📝 What changes\n\nA thing.\n" + "".join(line + "\n" for line in lines) + "\n## 💡 Why\n\nA reason. Closes #1.\n"


def script():
    assert SCRIPT.is_file(), "scripts/openspec.py: nothing reads the description of how the repository behaves"
    return str(SCRIPT)


def module():
    spec = importlib.util.spec_from_file_location("openspec", script())
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def git(root, *args):
    return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "-c", "commit.gpgsign=false", *args],
                          cwd=root, check=True, capture_output=True, text=True).stdout.strip()


def write(root, files):
    for path, text in files.items():
        target = root / path
        if text is None:
            target.unlink()
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")


def repo(tmp_path, change, base=None):
    """A repository whose main holds BASE and whose branch adds CHANGE
    ({path: text}, None to delete it) in one commit."""
    root = tmp_path / "product"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    write(root, BASE if base is None else base)
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", "chore: base")
    git(root, "checkout", "-q", "-b", "feat/a-thing")
    write(root, change)
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", "feat: a thing")
    return root


def environment(**extra):
    """This process's, with nothing of the run it is in."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "DX_")) and k not in ("KIND", "BEHAVIOUR", "BASE", "TITLE")}
    return {**env, "GITHUB_REPOSITORY": "acme/product", **extra}


def check(root, text, title="feat: a thing", base="main", **env):
    """(exit code, output) of `openspec.py check` on ROOT's branch."""
    path = root.parent / "body.md"
    path.write_text(text, encoding="utf-8")
    got = subprocess.run([sys.executable, "-I", script(), "check", "--base", base, "--head", "HEAD", "--title", title, "--body-file", str(path)],
                         cwd=root, env=environment(**env), capture_output=True, text=True)
    return got.returncode, got.stdout


def findings(out, level):
    return re.findall(rf"(?m)^{level}\t(.+)$", out)


def only(out, level):
    """The one finding of LEVEL."""
    found = findings(out, level)
    assert len(found) == 1, out
    return found[0]


# npm and node, as `validate` finds them on PATH: each leaves what it was given
# in <name>.json, says REPLY and ends with CODE. A REPLY of None is npm's
# install, or a report where every description is valid.
STUB = """#!{python}
import json, os, sys
name, reply, code, kept = {name!r}, {reply!r}, {code!r}, {kept!r}
files = {{}}
for folder, _, found in os.walk("."):
    for file in found:
        path = os.path.relpath(os.path.join(folder, file))
        with open(path, encoding="utf-8") as fh:
            files[path] = fh.read()
with open(os.path.join(kept, name + ".json"), "w", encoding="utf-8") as fh:
    json.dump({{"argv": sys.argv[1:], "env": dict(os.environ), "cwd": os.getcwd(), "files": files}}, fh)
if reply is None and name == "node":
    ids = sorted(p.split("/")[2] for p in files if p.startswith("openspec/specs/") and p.endswith("/spec.md"))
    reply = json.dumps({{"items": [{{"id": i, "type": "spec", "valid": True, "issues": []}} for i in ids], "version": "1.0"}})
print((reply or "").replace("ROOT", os.getcwd()), file=sys.stderr if name == "npm" else sys.stdout)
sys.exit(code)
"""


def tools(folder, npm=(None, 0), node=(None, 0)):
    """A PATH whose npm and node are stubs, each (what it says, its exit
    code), None for one that is not installed; nothing else but git, bash's
    tools and python."""
    kept = folder / "tools"
    shutil.rmtree(kept, ignore_errors=True)
    kept.mkdir()
    for name, stub in (("npm", npm), ("node", node)):
        if stub:
            path = kept / name
            path.write_text(STUB.format(python=sys.executable, name=name, reply=stub[0], code=stub[1], kept=str(kept)), encoding="utf-8")
            path.chmod(0o755)
    if npm and node:
        return f"{kept}{os.pathsep}{os.environ['PATH']}"
    (kept / "git").symlink_to(shutil.which("git"))
    return str(kept)


def given(folder, name):
    """What the stub NAME was given, None when it was not run."""
    path = folder / "tools" / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def validate(root, path=None, head="HEAD", **env):
    """(exit code, output, stderr) of `openspec.py validate` on ROOT."""
    got = subprocess.run([sys.executable, "-I", script(), "validate", "--head", head], cwd=root, capture_output=True, text=True,
                         env=environment(PATH=path or tools(root.parent), **env))
    return got.returncode, got.stdout, got.stderr


def report(*items):
    """The validator's: (type, id, [(level, where, message)]) of each."""
    return json.dumps({"items": [{"id": i, "type": t, "valid": not issues, "issues": [{"level": a, "path": b, "message": c} for a, b, c in issues]}
                                 for t, i, issues in items], "version": "1.0"})


def conventions(root, text, mode, title="feat: a thing", branch="feat/a-thing", **env):
    """(exit code, output, the errors kept for the fix round) of
    conventions.sh, as conventions.yml runs it."""
    script()
    kept = root.parent / "errors.tsv"
    kept.write_text("", encoding="utf-8")
    env = {"PATH": env.pop("PATH", None) or tools(root.parent), **env}
    got = subprocess.run(["bash", str(CONVENTIONS)], cwd=root, capture_output=True, text=True,
                         env=environment(BRANCH=branch, TITLE=title, BODY=text, BASE=git(root, "rev-parse", "main"), HEAD_REF=git(root, "rev-parse", "HEAD"),
                                         REVIEW_BOT="bot[bot]", ERRORS_FILE=str(kept), BEHAVIOUR=mode, **env))
    return got.returncode, got.stdout, kept.read_text(encoding="utf-8")


# --- C2: a described behaviour changes and its description does not ------------

def test_c2_a_described_behaviour_left_as_it_was_fails_and_is_named(tmp_path):
    code, out = check(repo(tmp_path, SHOUT), body())
    assert code == 1, out
    said = only(out, "error")
    assert '"It greets a person by name"' in said and SPEC in said, said
    # Only the one whose own test changed, not every one of the same file.
    assert "It says goodbye" not in said, said


def test_c2_the_conventions_check_fails_it_where_it_is_required(tmp_path):
    code, out, kept = conventions(repo(tmp_path, SHOUT), body(), "required")
    assert code == 1, out
    [said] = [line for line in out.splitlines() if line.startswith("::error::")]
    assert "It greets a person by name" in said, out
    # Kept for the autopilot's fix round, by what it is about.
    assert re.fullmatch(r"description\t.*It greets a person by name.*\n", kept), kept


def test_c2_while_the_setting_is_warn_it_is_a_warning(tmp_path):
    root = repo(tmp_path, SHOUT)
    for mode in ("warn", ""):
        code, out, kept = conventions(root, body(), mode)
        assert code == 0 and "Conventions OK." in out, out
        assert [line for line in out.splitlines() if line.startswith("::warning::") and "It greets a person by name" in line], out
        assert not kept and "::error::" not in out, out


def test_c2_with_its_description_changed_it_passes(tmp_path):
    changed = {**SHOUT, SPEC: described(GREETS.replace("SHALL greet", "SHALL greet, in capitals,"), LEAVES)}
    root = repo(tmp_path, changed)
    code, out = check(root, body())
    assert code == 0 and not findings(out, "error") and not findings(out, "warning"), out
    assert conventions(root, body(), "required")[0] == 0


def test_c2_another_requirement_changed_does_not_answer_for_it(tmp_path):
    changed = {**SHOUT, SPEC: described(GREETS, LEAVES.replace("SHALL say goodbye", "SHALL say goodbye once"))}
    code, out = check(repo(tmp_path, changed), body('Behaviour: corrected "It says goodbye", it says it once'))
    assert code == 1, out
    said = only(out, "error")
    assert '"It greets a person by name"' in said and "It says goodbye" not in said, said


def test_c2_the_description_only_reflowed_is_left_as_it_was(tmp_path):
    changed = {**SHOUT, SPEC: described(GREETS.replace("SHALL greet with", "SHALL greet\nwith"), LEAVES)}
    code, out = check(repo(tmp_path, changed), body())
    assert code == 1 and "It greets a person by name" in out, out


def test_c2_a_test_beside_the_described_one_is_not_its_test(tmp_path):
    """The block of the test decides, not its file: a new test beside the
    described ones, with a new requirement, leaves the others alone."""
    new = LEAVES.replace("It says goodbye", "It waves").replace("test_says_goodbye", "test_waves")
    changed = {"app.py": HELLO + "\n\ndef wave():\n    return 1\n", "tests/test_app.py": TESTS + "\n\ndef test_waves():\n    assert app.wave()\n",
               SPEC: described(GREETS, LEAVES, new)}
    code, out = check(repo(tmp_path, changed), body())
    assert code == 0, out


def test_c2_without_a_changed_test_the_requirement_that_names_the_file_is_named(tmp_path):
    base = {**BASE, SPEC: described(GREETS.replace("The app SHALL", "The app (`app.py`) SHALL"), LEAVES)}
    code, out = check(repo(tmp_path, {"app.py": SHOUT["app.py"]}, base), body())
    assert code == 1, out
    said = only(out, "error")
    assert '"It greets a person by name"' in said and "It says goodbye" not in said, said


def test_c2_a_behaviour_nothing_describes_says_how_to_describe_it(tmp_path):
    root = repo(tmp_path, {"other.py": "x = 1\n"}, {"other.py": "x = 0\n"})
    code, out = check(root, body())
    assert code == 1, out
    said = only(out, "error")
    assert "other.py" in said and "### Requirement:" in said and "Behaviour: none, <reason>" in said, said


def test_c2_a_removed_test_or_requirement(tmp_path):
    only_bye = "import app\n\n\ndef test_says_goodbye():\n    assert app.bye() == 'Bye'\n"
    gone = {"app.py": "def bye():\n    return 'Bye'\n", "tests/test_app.py": only_bye}
    code, out = check(repo(tmp_path, gone), body())
    assert code == 1 and '"It greets a person by name"' in out, out
    again = tmp_path / "again"
    again.mkdir()
    root = repo(again, {**gone, SPEC: described(LEAVES)})
    code, out = check(root, body('Behaviour: removed "It greets a person by name", nobody is greeted any more'))
    assert code == 0, out
    # Without the line, the requirement that went is asked for.
    code, out = check(root, body())
    assert code == 1 and '"It greets a person by name"' in only(out, "error"), out


def test_c2_what_changed_on_main_since_is_not_this_changes(tmp_path):
    root = repo(tmp_path, {"README.md": "Hi.\n"})
    git(root, "checkout", "-q", "main")
    write(root, SHOUT)
    git(root, "commit", "-qam", "feat: capitals")
    git(root, "checkout", "-q", "feat/a-thing")
    assert "It greets a person by name" not in check(root, body())[1]


def test_c2_a_check_that_cannot_run_is_never_a_pass(tmp_path):
    root = repo(tmp_path, SHOUT)
    code, _ = check(root, body(), base="nowhere")
    assert code == 2
    huge = {**SHOUT, SPEC: described(GREETS, LEAVES) + "x" * (3 << 20)}
    again = tmp_path / "again"
    again.mkdir()
    root = repo(again, huge)
    assert check(root, body())[0] == 2
    code, out, kept = conventions(root, body(), "required")
    assert code == 1 and kept.startswith("description\t"), out
    code, out, kept = conventions(root, body(), "warn")
    assert code == 0 and "::warning::" in out and not kept, out


def test_c2_a_name_never_starts_a_line_nor_a_command(tmp_path):
    """Names are anyone's text: no control character is printed."""
    bad = GREETS.replace("by name", "by name\r::error::x \x1b[31m\u2028::add-mask::y", 1)
    code, out = check(repo(tmp_path, SHOUT, {**BASE, SPEC: described(bad, LEAVES)}), body())
    assert code == 1 and "It greets a person by name" in out, out
    assert len(out.splitlines()) == 1 and "\x1b" not in out and "\r" not in out, repr(out)


def test_c2_dependabot_is_not_asked(tmp_path):
    root = repo(tmp_path, SHOUT)
    code, out, _ = conventions(root, "Bumps x.", "required", title="feat: bump x", branch="dependabot/pip/x", AUTHOR_TYPE="Bot")
    assert code == 0 and "It greets" not in out, out


# --- C3: a change that alters no behaviour ------------------------------------

def test_c3_a_change_that_alters_no_behaviour_says_why_and_is_asked_nothing(tmp_path):
    root = repo(tmp_path, {"app.py": "GREETING = 'Hello '\n\n\ndef hello(name):\n    return GREETING + name\n"})
    said = body("Behaviour: none, a constant gets a name and nobody sees it")
    code, out = check(root, said)
    assert code == 0 and not findings(out, "error") and not findings(out, "warning"), out
    assert "Nothing is asked" in out and "a constant gets a name and nobody sees it" in out, out
    code, out, kept = conventions(root, said, "required")
    assert code == 0 and not kept and "a constant gets a name and nobody sees it" in out, out


def test_c3_the_line_counts_only_with_its_reason_and_in_what_changes(tmp_path):
    root = repo(tmp_path, SHOUT)
    for text in (body("Behaviour: none"), body("Behaviour: none,"), body("<!-- Behaviour: none, an example -->"),
                 body("```", "Behaviour: none, an example", "```"), body("It says Behaviour: none, in a sentence"),
                 body() + "Behaviour: none, it sits under Why\n"):
        code, out = check(root, text)
        assert code == 1 and findings(out, "error"), text
    for text in (body("- Behaviour: none, a list item"), body("Behaviour: none, from GitHub's editor").replace("\n", "\r\n")):
        assert check(root, text)[0] == 0, text


def test_c3_what_no_behaviour_comes_from_asks_for_nothing(tmp_path):
    """Tests, documentation, images, licences, lock files, translations,
    issue forms, and in a product its CI: nothing is asked, with no line."""
    quiet = ("tests/test_app.py", "README.md", "docs/guide.md", "docs/shot.png", "LICENSE", "composer.lock", "web/package-lock.json",
             "languages/app-es_ES.po", ".github/ISSUE_TEMPLATE/bug.yml", ".github/workflows/ci.yml", "readme.txt")
    root = repo(tmp_path, {**{path: "x\n" for path in quiet}, SPEC: described(GREETS.replace("SHALL greet with", "SHALL greet\nwith"), LEAVES)})
    code, out = check(root, body())
    assert code == 0 and "Nothing is asked" in out and not findings(out, "warning"), out
    code, out, _ = conventions(root, body(), "required")
    assert code == 0 and "::error::" not in out, out


def test_c3_a_new_kind_of_file_is_asked_about(tmp_path):
    for n, path in enumerate(("app.zig", "languages/loader.php", "Makefile", "config/app.yml")):
        (tmp_path / str(n)).mkdir()
        code, out = check(repo(tmp_path / str(n), {path: "x\n"}), body())
        assert code == 1 and path in out, (path, out)


def test_c3_a_workflow_is_the_product_only_in_the_central_repository(tmp_path):
    root = repo(tmp_path, {".github/workflows/ci.yml": "x\n"})
    central = yaml.safe_load((ROOT / "org.yml").read_text(encoding="utf-8"))["central"]
    assert check(root, body())[0] == 0
    code, out = check(root, body(), GITHUB_REPOSITORY=central)
    assert code == 1 and ".github/workflows/ci.yml" in out, out
    # With no run to name the repository, its remote does; with none, its folder.
    assert check(root, body(), GITHUB_REPOSITORY="")[0] == 0
    git(root, "remote", "add", "origin", f"git@github.com:{central}.git")
    assert check(root, body(), GITHUB_REPOSITORY="")[0] == 1


def test_c3_a_none_that_hides_a_changed_test_is_a_warning_that_names_the_requirement(tmp_path):
    root = repo(tmp_path, SHOUT)
    code, out = check(root, body("Behaviour: none, only the wording of a test"))
    assert code == 0 and not findings(out, "error"), out
    said = only(out, "warning")
    assert '"It greets a person by name"' in said and 'Behaviour: none, "<requirement>"' in said, said
    code, out, kept = conventions(root, body("Behaviour: none, only the wording of a test"), "required")
    assert code == 0 and "::warning::" in out and not kept, out
    # A quoted word that is no requirement leaves it a plain one.
    assert findings(check(root, body('Behaviour: none, the word "capitals" in a test'))[1], "warning")


def test_c3_a_none_that_quotes_a_requirement_answers_for_that_one(tmp_path):
    answer = 'Behaviour: none, "It greets a person by name" its test reads better and asks the same'
    code, out = check(repo(tmp_path, SHOUT), body(answer))
    assert code == 0 and not findings(out, "error") and not findings(out, "warning"), out
    both = {**SHOUT, "tests/test_app.py": SHOUT["tests/test_app.py"].replace("'Bye'", "'BYE'")}
    again = tmp_path / "again"
    again.mkdir()
    code, out = check(repo(again, both), body(answer))
    assert code == 1, out
    said = only(out, "error")
    assert '"It says goodbye"' in said and "It greets a person" not in said, said


# --- C4: a scenario names tests that are there, and one the change touched -------

def naming(test, requirement=GREETS):
    """REQUIREMENT, its TEST line naming TEST instead."""
    return re.sub(r"(?m)^- \*\*TEST\*\* .*$", lambda _: f"- **TEST** {test}", requirement)


def test_c4_a_scenario_that_names_a_test_that_is_not_there_fails_naming_both(tmp_path):
    for n, test in enumerate(("tests/test_app.py::test_greets_nobody", "tests/test_gone.py::test_greets_by_name")):
        (tmp_path / str(n)).mkdir()
        root = repo(tmp_path / str(n), {**SHOUT, SPEC: described(naming(test), LEAVES)})
        code, out = check(root, body())
        assert code == 1, (test, out)
        said = only(out, "error")
        assert '"A name is given"' in said and test in said, said
        assert '"It greets a person by name"' in said and SPEC in said, said
        code, out, kept = conventions(root, body(), "required")
        assert code == 1 and re.fullmatch(r"description\t.*\n", kept) and test in kept, out


def test_c4_it_is_asked_when_only_the_description_changed(tmp_path):
    """And no line that says nothing is asked, or all is well, goes with it."""
    root = repo(tmp_path, {SPEC: described(naming("tests/test_app.py::test_greets_nobody"), LEAVES)})
    for text in (body(), body("Behaviour: none, words"), body('Behaviour: corrected "It greets a person by name", it greets nobody')):
        code, out = check(root, text)
        assert code == 1 and len(out.splitlines()) == len(findings(out, "error")), out
        assert "tests/test_app.py::test_greets_nobody" in out, out


def test_c4_a_test_is_a_path_from_the_root_and_a_text_of_that_file(tmp_path):
    big = {"tests/big.py": "def test_big():\n    pass\n" + "#" * (3 << 20)}
    tests = ("/tests/test_app.py::test_greets_by_name", "./tests/test_app.py::test_greets_by_name", "tests/../tests/test_app.py::test_greets_by_name",
             "tests//test_app.py::test_greets_by_name", "tests::test_app.py", "tests/big.py::test_big")
    for n, test in enumerate(tests):
        (tmp_path / str(n)).mkdir()
        code, out = check(repo(tmp_path / str(n), {**SHOUT, **big, SPEC: described(naming(test), LEAVES)}), body())
        assert code == 1 and test in out, (test, out)
        assert ("too large" in out) == (test == "tests/big.py::test_big"), out


def test_c4_a_scenario_with_no_test_line_and_a_requirement_with_no_scenario(tmp_path):
    form = "- **TEST** <file>::<name>"
    old = GREETS.replace("tests/test_app.py::test_greets_by_name", "`tests/test_app.py` `test_greets_by_name`")
    alone = "### Requirement: It greets a person by name\nThe app SHALL greet with the name it is given, aloud.\n"
    bare = re.sub(r"(?m)^- \*\*TEST\*\* .*\n", "", GREETS)
    for n, (text, scenario) in enumerate(((old, True), (bare, True), (alone, False))):
        assert text != GREETS
        (tmp_path / str(n)).mkdir()
        code, out = check(repo(tmp_path / str(n), {**SHOUT, SPEC: described(text, LEAVES)}), body('Behaviour: removed "A name is given", x'))
        assert code == 1, (text, out)
        said = only(out, "error")
        assert '"It greets a person by name"' in said and form in said and ('"A name is given"' in said) == scenario, said


def test_c4_one_of_its_tests_is_touched_or_a_corrected_line_names_it(tmp_path):
    changed = {"app.py": SHOUT["app.py"], "tests/test_app.py": TESTS + "\n\ndef test_waves():\n    assert app.wave()\n",
               SPEC: described(GREETS.replace("SHALL greet", "SHALL greet, in capitals,"), LEAVES)}
    root = repo(tmp_path, changed)
    # A new test beside its own is not its own.
    code, out = check(root, body())
    assert code == 1, out
    said = only(out, "error")
    assert '"It greets a person by name"' in said and 'Behaviour: corrected "<requirement>", <what the code does>' in said, said
    code, out = check(root, body('Behaviour: corrected "It greets a person by name", it always greeted in capitals'))
    assert code == 0 and not findings(out, "error"), out
    for line in ('Behaviour: corrected "It says goodbye", twice', "Behaviour: none, words", 'Behaviour: corrected "It greets a person by name"'):
        assert findings(check(root, body(line))[1], "error"), line


def test_c4_a_corrected_line_never_answers_for_a_test_that_is_not_there(tmp_path):
    root = repo(tmp_path, {SPEC: described(naming("tests/test_gone.py::test_x"), LEAVES)})
    code, out = check(root, body('Behaviour: corrected "It greets a person by name", it greets'))
    assert code == 1 and "tests/test_gone.py::test_x" in out, out


def test_c4_a_name_that_is_plain_text_counts_as_touched_with_its_file(tmp_path):
    """A shell case or a JavaScript title with spaces: found as it stands."""
    cases = 'ok "passes: it greets" 0\nok "fails: nobody" 1\n'
    base = {**BASE, "scripts/a.sh": cases}
    text = {SPEC: described(naming("scripts/a.sh::passes: it greets"), LEAVES)}
    assert check(repo(tmp_path, {**text, "scripts/a.sh": cases + 'ok "x" 0\n', "app.py": SHOUT["app.py"]}, base), body())[0] == 0
    again = tmp_path / "again"
    again.mkdir()
    code, out = check(repo(again, text, base), body())
    assert code == 1 and "corrected" in out, out


def test_c4_a_requirement_the_change_leaves_as_it_was_is_asked_nothing(tmp_path):
    base = {**BASE, SPEC: described(naming("tests/test_gone.py::test_x"), LEAVES)}
    code, out = check(repo(tmp_path, {**SHOUT, SPEC: described(naming("tests/test_gone.py::test_x").replace("SHALL greet with", "SHALL greet\nwith"), LEAVES)}, base), body("Behaviour: none, words"))
    assert code == 0 and not findings(out, "error"), out


def test_c4_what_it_prints_is_held_to_a_few(tmp_path):
    many = [naming(f"tests/test_app.py::test_gone_{n}").replace("by name", f"by name, way {n}") for n in range(50)]
    code, out = check(repo(tmp_path, {**SHOUT, SPEC: described(GREETS.replace("SHALL greet", "SHALL greet, in capitals,"), *many, LEAVES)}), body())
    said = findings(out, "error")
    assert code == 1 and len(said) == 21 and "30 more" in said[-1] and len(out.splitlines()) == 21, out


# --- C8: OpenSpec's own validator passes on what this engine describes -----------

def test_c8_this_repositorys_description_goes_through_the_validator(tmp_path):
    files = {str(p.relative_to(ROOT)): p.read_text(encoding="utf-8") for p in (ROOT / "openspec").rglob("*") if p.is_file()}
    root = repo(tmp_path, {**files, "openspec/changes/a/proposal.md": "x\n"}, {"app.py": HELLO})
    # What stands in the folder and is not committed is not the head's.
    (root / "openspec/specs/draft").mkdir()
    (root / "openspec/specs/draft/spec.md").write_text("x\n", encoding="utf-8")
    code, out, err = validate(root)
    assert code == 0 and "valid" in out, out + err
    npm, node = given(tmp_path, "npm"), given(tmp_path, "node")
    assert npm["argv"] == ["ci", "--ignore-scripts", "--no-audit", "--no-fund"]
    assert npm["files"] == {name: (ROOT / "scripts/openspec" / name).read_text(encoding="utf-8") for name in ("package.json", "package-lock.json")}
    assert node["argv"] == ["../tool/node_modules/@fission-ai/openspec/bin/openspec.js", "validate", "--all", "--strict", "--no-interactive", "--json"]
    assert os.path.normpath(os.path.join(node["cwd"], "../tool")) == npm["cwd"], "the validator is the one npm installed"
    assert node["files"] == {**files, "openspec/changes/a/proposal.md": "x\n"}
    assert not os.path.exists(npm["cwd"]) and not os.path.exists(node["cwd"]), "the temporary folders stay"


def test_c8_the_validator_gets_nothing_of_the_job(tmp_path):
    root = repo(tmp_path, {})
    code, out, err = validate(root, GITHUB_TOKEN="t", GH_TOKEN="t", NPM_TOKEN="t", NODE_OPTIONS="--x", npm_config_registry="https://x", HTTPS_PROXY="http://proxy:1")
    assert code == 0, out + err
    npm, node = given(tmp_path, "npm"), given(tmp_path, "node")
    ours = {"PATH", "HOME", "CI", "NO_COLOR", "OPENSPEC_TELEMETRY", "DO_NOT_TRACK", "OPENSPEC_NO_UPDATE_CHECK"}
    # What Python itself sets in a process with no locale, the stub's.
    added = {"LC_CTYPE", "__CF_USER_TEXT_ENCODING"}
    assert set(node["env"]) - added == ours, node["env"]
    assert set(npm["env"]) - added == ours | {"HTTPS_PROXY"}, npm["env"]
    assert node["env"]["OPENSPEC_TELEMETRY"] == "0" and node["env"]["HOME"] != os.environ.get("HOME")


def test_c8_an_invalid_description_is_said_with_the_validators_messages(tmp_path):
    root = repo(tmp_path, {"openspec/changes/shout/proposal.md": "x\n"})
    said = report(("spec", "greeting", [("ERROR", "requirements[0]", "Must have\nat least one \x1b[31mscenario"), ("INFO", "overview", "Short")]),
                  ("change", "shout", [("WARNING", "file", "No deltas in ROOT/openspec/changes/shout")]), ("config", "lifecycle", []))
    code, out, err = validate(root, tools(tmp_path, node=(said, 1)))
    assert code == 1, out + err
    assert out.splitlines() == [f"{SPEC}: requirements[0]: Must have at least one [31mscenario",
                                "openspec/changes/shout: file: No deltas in openspec/changes/shout"], out
    broken = json.dumps({"status": [{"severity": "error", "code": "unparseable_config", "message": "Could not parse ROOT/openspec/config.yaml (x)."}]})
    code, out, err = validate(root, tools(tmp_path, node=(broken, 1)))
    assert (code, out) == (1, "Could not parse openspec/config.yaml (x).\n"), out + err
    many = report(("spec", "greeting", [("ERROR", f"requirements[{n}]", "x") for n in range(50)]))
    code, out, err = validate(root, tools(tmp_path, node=(many, 1)))
    assert code == 1 and len(out.splitlines()) == 21 and "30 more" in out, out


def test_c8_a_validator_that_could_not_run_is_never_an_invalid_description_nor_a_pass(tmp_path):
    root = repo(tmp_path, {})
    valid = report(("spec", "greeting", []))
    for name, path in (("npm is not installed", dict(npm=None)), ("node is not installed", dict(node=None)),
                       ("npm ci", dict(npm=("no network", 1))), ("exit 1", dict(node=("Error: Node 18 is too old", 1))),
                       ("", dict(node=("", 0))), ("", dict(node=("[]", 0))), ("", dict(node=('{"items": [{"id": "greeting"}]}', 1))),
                       ("unknown_store", dict(node=(json.dumps({"status": [{"code": "unknown_store", "message": "x"}]}), 1))),
                       # It says all is valid and ends as a failure, or leaves a description out.
                       ("", dict(node=(valid, 1))), (SPEC, dict(node=(report(), 0)))):
        code, out, err = validate(root, tools(tmp_path, **path))
        assert code == 2 and not out and err.strip() and name in err, (path, code, out, err)
        assert len(err.splitlines()) == 1, err
    assert validate(root, head="nowhere")[0] == 2


def test_c8_with_nothing_described_nothing_is_installed(tmp_path):
    root = repo(tmp_path, {"openspec/README.md": "x\n"}, {"app.py": HELLO})
    code, out, err = validate(root)
    assert code == 0 and "othing to validate" in out, out + err
    assert given(tmp_path, "npm") is None and given(tmp_path, "node") is None


def test_c8_a_path_that_leaves_the_copy_and_a_link_are_refused(tmp_path):
    root = repo(tmp_path, {})
    blob = git(root, "rev-parse", f"HEAD:{SPEC}")

    def tree(kind, sha, name):
        """A tree of one entry; git writes a name no checkout would."""
        return subprocess.run(["git", "mktree"], cwd=root, check=True, capture_output=True, text=True, input=f"{kind} {sha}\t{name}\n").stdout.strip()

    file, link, folder = "100644 blob", "120000 blob", "040000 tree"
    for specs in (tree(folder, tree(file, blob, "spec.md"), ".."), tree(folder, tree(link, blob, "spec.md"), "a"), tree(link, blob, "a")):
        hostile = git(root, "commit-tree", "-m", "x", tree(folder, tree(folder, specs, "specs"), "openspec"))
        code, out, err = validate(root, head=hostile)
        assert code == 2 and err.strip(), out
        assert given(tmp_path, "npm") is None
    again = tmp_path / "again"
    again.mkdir()
    huge = {f"openspec/changes/a/{n}.md": "x" * (9 << 20) for n in range(4)}
    code, out, err = validate(repo(again, huge))
    assert code == 2 and "more than" in err and given(again, "npm") is None, out + err


def test_c8_the_conventions_check_runs_it_when_the_description_changed(tmp_path):
    changed = {**SHOUT, SPEC: described(GREETS.replace("SHALL greet", "SHALL greet, in capitals,"), LEAVES)}
    root = repo(tmp_path, changed)
    invalid = tools(tmp_path, node=(report(("spec", "greeting", [("ERROR", "file", "No Purpose")])), 1))
    code, out, kept = conventions(root, body(), "required", PATH=invalid)
    assert code == 1 and kept == f"description\t{kept.partition(chr(9))[2]}" and f"{SPEC}: file: No Purpose" in kept, out
    code, out, kept = conventions(root, body(), "warn", PATH=invalid)
    assert code == 0 and not kept and [line for line in out.splitlines() if line.startswith("::warning::") and "No Purpose" in line], out
    # One that could not run is never said as an invalid description.
    code, out, kept = conventions(root, body(), "required", PATH=tools(tmp_path, npm=("no network", 1)))
    assert code == 1 and len(kept.splitlines()) == 1 and "could not be validated" in kept and "no network" in kept, out
    code, out, kept = conventions(root, body(), "required")
    assert code == 0 and given(tmp_path, "node") and not kept, out


def test_c8_the_conventions_check_installs_nothing_when_it_did_not(tmp_path):
    root = repo(tmp_path, SHOUT)
    git(root, "checkout", "-q", "main")
    write(root, {SPEC: described(GREETS)})
    git(root, "commit", "-qam", "feat: main's own")
    git(root, "checkout", "-q", "feat/a-thing")
    conventions(root, body(), "required")
    assert given(tmp_path, "npm") is None, "openspec/ changed on main, not in this change"
    again = tmp_path / "again"
    again.mkdir()
    root = repo(again, {SPEC: described(GREETS)})
    code, out, _ = conventions(root, "Bumps x.", "required", title="feat: bump x", branch="dependabot/npm/x", AUTHOR_TYPE="Bot")
    assert code == 0 and given(again, "npm") is None, out


def test_c8_the_validator_is_pinned_and_the_workflows_run_it():
    folder = ROOT / "scripts/openspec"
    assert folder.is_dir(), "scripts/openspec: OpenSpec is not pinned"
    assert sorted(p.name for p in folder.iterdir() if p.name != "node_modules") == ["package-lock.json", "package.json"]
    package, lock = (json.loads((folder / name).read_text(encoding="utf-8")) for name in ("package.json", "package-lock.json"))
    assert package["dependencies"] == {"@fission-ai/openspec": "2.4.1"} == lock["packages"][""]["dependencies"]
    assert lock["packages"]["node_modules/@fission-ai/openspec"]["version"] == "2.4.1"
    for path, entry in lock["packages"].items():
        assert not path or (entry["resolved"].startswith("https://registry.npmjs.org/") and entry["integrity"].startswith("sha512-")), path
    # The real one runs on this repository in a required check, after Node.
    jobs = yaml.safe_load((ROOT / ".github/workflows/pull-request.yml").read_text(encoding="utf-8"))["jobs"]
    steps = jobs["scripts-1"]["steps"]
    [at] = [n for n, s in enumerate(steps) if s.get("run") == "python3 scripts/openspec.py validate --head HEAD"]
    assert any(str(s.get("uses")).startswith("actions/setup-node@") for s in steps[:at]) and "scripts-1" in jobs["scripts"]["needs"]
    # The conventions job has Node for it, only when openspec/ changed, and a
    # setup that fails leaves `validate` to say it could not run.
    steps = yaml.safe_load((ROOT / ".github/workflows/conventions.yml").read_text(encoding="utf-8"))["jobs"]["conventions"]["steps"]
    [node] = [n for n, s in enumerate(steps) if str(s.get("uses")).startswith("actions/setup-node@")]
    [changed] = [n for n, s in enumerate(steps) if s.get("id") == "described"]
    [conv] = [n for n, s in enumerate(steps) if str(s.get("run", "")).endswith("scripts/conventions.sh")]
    assert changed < node < conv and steps[node]["if"] == "steps.described.outputs.changed == 'true'"
    assert steps[node]["continue-on-error"] is True and steps[node]["with"] == {"node-version": "24", "package-manager-cache": False}
    assert "${{" not in steps[changed]["run"]
    person = yaml.safe_load((ROOT / "policy/autonomy.yml").read_text(encoding="utf-8"))["person-only"]
    assert "scripts/openspec/**" in person


# --- what goes from a description is said (#2042) ---------------------------------

TWICE = """
#### Scenario: Twice
- **WHEN** the app is asked twice
- **THEN** it greets twice
- **TEST** tests/test_app.py::test_greets_by_name
"""
OTHER = "openspec/specs/farewell/spec.md"


def test_removed_a_requirement_gone_is_an_error_unless_a_line_names_it(tmp_path):
    """Whatever files changed: here, only openspec/."""
    root = repo(tmp_path, {SPEC: described(GREETS)})
    code, out = check(root, body())
    said = only(out, "error")
    assert code == 1 and len(out.splitlines()) == 1, out
    assert '"It says goodbye"' in said and SPEC in said and 'Behaviour: removed "<requirement or scenario>", <why>' in said, said
    assert "Someone leaves" not in said, "a requirement's error is its scenarios' too"
    code, out = check(root, body('Behaviour: removed "It says goodbye", nobody leaves'))
    assert code == 0 and not findings(out, "error"), out
    for line in ('Behaviour: removed "It greets a person by name", x', 'Behaviour: removed "It says goodbye"', "Behaviour: none, words",
                 'Behaviour: corrected "It says goodbye", x', 'Behaviour: removed "Someone leaves", x'):
        assert '"It says goodbye"' in only(check(root, body(line))[1], "error"), line
    code, out, kept = conventions(root, body(), "required")
    assert code == 1 and re.fullmatch(r"description\t.*It says goodbye.*\n", kept), out


def test_removed_a_scenario_gone_is_an_error_unless_a_line_names_it_or_its_requirement(tmp_path):
    root = repo(tmp_path, {**SHOUT, SPEC: described(GREETS, LEAVES)}, {**BASE, SPEC: described(GREETS + TWICE, LEAVES)})
    code, out = check(root, body())
    said = only(out, "error")
    assert code == 1 and '"Twice"' in said and '"It greets a person by name"' in said, out
    for name in ("Twice", "It greets a person by name"):
        assert check(root, body(f'Behaviour: removed "{name}", once is enough'))[0] == 0, name
    for name in ("A name is given", "It says goodbye"):
        assert check(root, body(f'Behaviour: removed "{name}", once is enough'))[0] == 1, name


def test_removed_what_only_moved_is_not_gone(tmp_path):
    base = {**BASE, SPEC: described(GREETS + TWICE, LEAVES)}
    for n, change in enumerate(({SPEC: described(GREETS + TWICE), OTHER: described(LEAVES)},
                                {**SHOUT, SPEC: described(GREETS, LEAVES + TWICE), "tests/test_app.py": SHOUT["tests/test_app.py"].replace("'Bye'", "'Bye!'")})):
        (tmp_path / str(n)).mkdir()
        code, out = check(repo(tmp_path / str(n), change, base), body())
        assert code == 0 and not findings(out, "error"), out
    # A scenario another requirement already had is not where this one went.
    (tmp_path / "same").mkdir()
    both = {**BASE, SPEC: described(GREETS + TWICE, LEAVES + TWICE)}
    code, out = check(repo(tmp_path / "same", {SPEC: described(GREETS, LEAVES + TWICE)}, both), body('Behaviour: corrected "It greets a person by name", once'))
    assert code == 1 and '"Twice"' in only(out, "error"), out


def test_removed_a_requirement_renamed_says_what_became_of_the_old_name(tmp_path):
    root = repo(tmp_path, {**SHOUT, SPEC: described(GREETS.replace("It greets a person by name", "It greets in capitals"), LEAVES)})
    code, out = check(root, body())
    assert code == 1 and '"It greets a person by name"' in only(out, "error"), out
    assert check(root, body('Behaviour: removed "It greets a person by name", it is now "It greets in capitals"'))[0] == 0


def test_removed_is_asked_beside_any_other_finding(tmp_path):
    code, out = check(repo(tmp_path, {**SHOUT, SPEC: described(GREETS)}), body())
    said = findings(out, "error")
    assert code == 1 and len(said) == 2 == len(out.splitlines()), out
    assert '"It says goodbye"' in said[0] and '"It greets a person by name"' in said[1], out


def test_removed_what_a_merge_of_main_dropped_is_named(tmp_path):
    """Main's own requirement, lost when the branch merged main: the merge
    base is then main, so it is this change that takes it out."""
    waves = LEAVES.replace("It says goodbye", "It waves")
    root = repo(tmp_path, {"README.md": "Hi.\n"})
    git(root, "checkout", "-q", "main")
    write(root, {SPEC: described(GREETS, LEAVES, waves)})
    git(root, "commit", "-qam", "feat: it waves")
    git(root, "checkout", "-q", "feat/a-thing")
    assert check(root, body())[0] == 0
    git(root, "merge", "-q", "--no-ff", "--no-commit", "main")
    write(root, {SPEC: BASE[SPEC]})
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "Merge main")
    code, out = check(root, body())
    assert code == 1 and '"It waves"' in only(out, "error"), out


# --- C10: a requirement is named by what the product does ------------------------

def test_c10_a_requirement_named_by_an_issue_or_a_criterion_is_refused(tmp_path):
    names = ("It greets as #12 asks", "acme/product#12", "Issue 12: greetings", "issue #12", "What https://github.com/acme/product/issues/12 asks",
             "C1", "It greets (C10)", "Criterion 1", "The criterion C2 holds")
    named = [GREETS.replace("It greets a person by name", name) for name in names]
    root = repo(tmp_path, {**SHOUT, SPEC: described(GREETS.replace("SHALL greet", "SHALL greet, in capitals,"), *named, LEAVES)})
    code, out = check(root, body())
    said = findings(out, "error")
    assert code == 1 and len(said) == len(names), out
    for name, text in zip(names, said):
        assert f'"{name}"' in text and SPEC in text and "what the product does" in text, text
    code, out, kept = conventions(root, body(), "required")
    assert code == 1 and len(kept.splitlines()) == len(names), out


def test_c10_a_corrected_line_never_answers_for_a_name(tmp_path):
    root = repo(tmp_path, {SPEC: described(GREETS.replace("It greets a person by name", "C1"), LEAVES)})
    code, out = check(root, body('Behaviour: corrected "C1", it greets', 'Behaviour: removed "It greets a person by name", renamed'))
    assert code == 1 and '"C1"' in only(out, "error"), out


def test_c10_a_name_that_lasts_is_taken(tmp_path):
    """Numbers, letters and issues that are the product's own, and a scenario
    named as it likes: only a requirement's name is read."""
    names = ("It greets 12 people at once", "An issue is greeted once", "The A4 and the AC12 pages", "The colour #12ab34 is kept", "Every criterion is ticked", "In C# 12")
    named = [GREETS.replace("It greets a person by name", name).replace("A name is given", "C1 of #12") for name in names]
    code, out = check(repo(tmp_path, {**SHOUT, SPEC: described(GREETS.replace("SHALL greet", "SHALL greet, in capitals,"), *named, LEAVES)}), body())
    assert code == 0 and not findings(out, "error"), out


# --- C9: what an agent follows is behaviour, never documentation ---------------

def test_c9_a_rule_an_agent_follows_is_behaviour_whatever_the_title_says(tmp_path):
    for n, path in enumerate(("AGENTS.md", "CLAUDE.md", "web/AGENTS.md", "rules/tone.md", "app/rules/tone.instructions.md", ".github/copilot-instructions.md",
                              ".claude/skills/write/SKILL.md", ".claude/agents/a.md", ".claude/commands/c.md", "review-profiles/general.md",
                              "docs/architecture.md", "docs/testing-and-quality.md")):
        (tmp_path / str(n)).mkdir()
        root = repo(tmp_path / str(n), {path: "Answer in one line.\n", "README.md": "Hi.\n"})
        code, out = check(root, body(), title="docs: the tone")
        assert code == 1, (path, out)
        said = only(out, "error")
        assert path in said and "README.md" not in said, said
        assert "not docs" in said and "what an agent follows" in said, said


def test_c9_the_conventions_check_holds_it(tmp_path):
    root = repo(tmp_path, {"rules/tone.md": "Answer in one line.\n"})
    code, out, kept = conventions(root, body(), "required", title="docs: the tone", branch="docs/tone")
    assert code == 1 and "rules/tone.md" in kept and kept.startswith("description\t"), out
    # Said why, or described: it passes, under any title.
    assert conventions(root, body("Behaviour: none, a comma"), "required", title="docs: the tone", branch="docs/tone")[0] == 0


def test_c9_documentation_nobody_follows_stays_documentation(tmp_path):
    root = repo(tmp_path, {"README.md": "Hi.\n", "docs/guide.md": "Hi.\n", "skills/write/SKILL.md": "Hi.\n"})
    code, out = check(root, body(), title="docs: the guide")
    assert code == 0, out


def test_c9_a_kind_says_which_of_its_files_an_agent_follows(tmp_path):
    """A plugin for coding agents ships its skills, agents, commands and
    rules: its kind's pack names them, whoever says the kind."""
    skill = {"skills/write/SKILL.md": "Write.\n", "docs/guide.md": "Hi.\n"}
    root = repo(tmp_path, skill)
    code, out = check(root, body(), title="docs(write): words", KIND="ai-agent-plugin")
    assert code == 1 and "skills/write/SKILL.md" in out and "docs/guide.md" not in out, out
    code, out, _ = conventions(root, body(), "required", title="docs(write): words", branch="docs/words", KIND="ai-agent-plugin")
    assert code == 1 and "skills/write/SKILL.md" in out, out
    # Not given: the base's policy says it, never the change's own.
    policy = {".github/review-policy.yml": "kind: ai-agent-plugin\n"}
    for n, (base, change, want) in enumerate(((policy, skill, 1), ({}, {**skill, "README.md": "x"}, 0))):
        (tmp_path / str(n)).mkdir()
        assert check(repo(tmp_path / str(n), change, {**BASE, **base}), body())[0] == want
    # Nor there: repos.yml's entry of the repository.
    known = yaml.safe_load((ROOT / "repos.yml").read_text(encoding="utf-8"))["repos"]
    name = next(n for n, r in sorted(known.items()) if [k["kind"] for k in r.get("kinds") or []] == ["ai-agent-plugin"])
    assert check(root, body(), GITHUB_REPOSITORY=f"acme/{name}")[0] == 1


def test_c9_a_kind_that_is_none_is_refused(tmp_path):
    root = repo(tmp_path, {"README.md": "Hi.\n"})
    for kind in ("../../etc", "no-such-kind"):
        assert check(root, body(), KIND=kind)[0] == 2, kind


# --- the contracts ----------------------------------------------------------------

def test_parse_gives_the_requirements_in_order_with_their_scenarios():
    parse = module().parse
    fenced = "```markdown\n### Requirement: An example\n#### Scenario: Of the form\n```\n"
    text = described(GREETS.replace("\n#### Scenario", "\n" + fenced + "\n#### Scenario"), LEAVES)
    got = parse(text)
    assert [r["name"] for r in got] == ["It greets a person by name", "It says goodbye"]
    assert set(got[0]) == {"name", "text", "scenarios"} and set(got[0]["scenarios"][0]) == {"name", "text", "tests"}
    [scenario] = got[0]["scenarios"]
    assert scenario["name"] == "A name is given" and scenario["tests"] == [("tests/test_app.py", "test_greets_by_name")]
    assert "An example" in got[0]["text"] and "**WHEN**" not in got[0]["text"] and "**WHEN**" in scenario["text"]
    assert parse("") == [] and parse("# A page\n\n## Requirement: not one\n\n" + fenced) == []
    assert parse(text.replace("\n", "\r\n")) == got
    # It splits at the first `::`, and the name runs to the end of the line.
    [scenario] = parse(described(naming("web/a.test.js::greets: `a` person::twice")))[0]["scenarios"]
    assert scenario["tests"] == [("web/a.test.js", "greets: `a` person::twice")]
    assert parse(described(GREETS.replace("tests/test_app.py::test", "`tests/test_app.py` `test")))[0]["scenarios"][0]["tests"] == []


def test_behaviour_lines_reads_the_three_kinds():
    lines = module().behaviour_lines
    text = body("Behaviour: none, no reason to change", 'Behaviour: none, "It greets" reads the same', "- Behaviour: none, a list item",
                'Behaviour: corrected "It greets", it greets once', 'Behaviour: removed "It says goodbye", nobody left',
                'Behaviour: corrected "It greets"', "Behaviour: removed It greets, no quotes", 'Behaviour: changed "It greets", no such kind')
    assert lines(text) == [
        {"kind": "none", "name": "", "why": "no reason to change"},
        {"kind": "none", "name": "It greets", "why": '"It greets" reads the same'},
        {"kind": "none", "name": "", "why": "a list item"},
        {"kind": "corrected", "name": "It greets", "why": "it greets once"},
        {"kind": "removed", "name": "It says goodbye", "why": "nobody left"}]
    assert lines("") == lines(None) == lines("Behaviour: none, in no section") == []


def test_mode_is_the_repositorys_else_the_organisations():
    def mode(name):
        return subprocess.run([sys.executable, "-I", script(), "mode", name], capture_output=True, text=True, env=environment())
    conf = yaml.safe_load((ROOT / "org.yml").read_text(encoding="utf-8"))
    assert conf.get("behaviour-description") == "required"
    got = mode("a-repository-with-no-exception")
    assert (got.returncode, got.stdout) == (0, "required\n"), got.stderr
    mod = module()
    repos = {"repos": {"a": {"behaviour-description": "required"}, "b": {"behaviour-description": "off"}}}
    assert [mod.mode_of({"behaviour-description": "warn"}, repos, "a"), mod.mode_of({}, repos, "c"),
            mod.mode_of({"behaviour-description": "required"}, repos, "c")] == ["required", "warn", "required"]
    for wrong in (({}, repos, "b"), ({"behaviour-description": "maybe"}, repos, "c")):
        try:
            mod.mode_of(*wrong)
        except ValueError as e:
            assert "warn or required" in str(e)
        else:
            raise AssertionError(f"{wrong}: an unknown value is an error, never a guess")


def test_the_conventions_workflow_passes_the_mode():
    """conventions.yml works the mode out in a step of its own, from the
    engine's checkout, and hands it to conventions.sh."""
    script()
    steps = yaml.safe_load((ROOT / ".github/workflows/conventions.yml").read_text(encoding="utf-8"))["jobs"]["conventions"]["steps"]
    [step] = [s for s in steps if "openspec.py mode" in str(s.get("run"))]
    assert ".dx-central/scripts/openspec.py" in step["run"] and "${{" not in step["run"]
    [conv] = [s for s in steps if str(s.get("run", "")).endswith("scripts/conventions.sh")]
    assert conv["env"]["BEHAVIOUR"] == "${{ steps.%s.outputs.mode }}" % step["id"]


def test_this_repositorys_own_description_holds():
    """Its first description parses, each scenario has a test, and each test
    it names is there."""
    mod = module()
    specs = sorted((ROOT / "openspec/specs").glob("*/spec.md"))
    assert specs, "openspec/specs: this repository describes nothing of how it behaves"
    for path in specs:
        text = path.read_text(encoding="utf-8")
        assert "\n## Purpose\n" in text and "\n## Requirements\n" in text, path
        requirements = mod.parse(text)
        assert requirements, path
        assert not [r["name"] for r in requirements if re.search(r"#\d|\bC\d+\b", r["name"])], path
        for scenario in [s for r in requirements for s in r["scenarios"]]:
            assert scenario["tests"], scenario["name"]
            for file, name in scenario["tests"]:
                assert name in (ROOT / file).read_text(encoding="utf-8"), (file, name)
                assert mod.block_of(file, (ROOT / file).read_text(encoding="utf-8"), name), (file, name)
        assert all(r["scenarios"] for r in requirements), path
