"""The description of a behaviour through the whole flow (#1372, #2043): the
Spec reads it and corrects it, the work writes it, and the pull request is
not marked ready without it. Every case runs the command the workflow runs
(`autopilot.py`, `openspec.py`) on a scratch repository, with `npm` and
`node` stubbed as in test_openspec_check.py, whose check and contracts this
only uses."""
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_openspec_check import GREETS, HELLO, LEAVES, ROOT, SCRIPT, SPEC, TESTS, body, described, environment, git, given, module, repo, report, tools, write  # noqa: E402

AUTOPILOT = ROOT / "scripts/autopilot.py"
BOT = {"DX_BOT_LOGIN": "dilux-bot[bot]", "DX_BOT_APP": "dilux-bot"}
# A repository that describes nothing, and the feature its change adds.
PLAIN = {"app.py": HELLO, "tests/test_app.py": TESTS}
WAVE = {"app.py": HELLO + "\n\ndef wave():\n    return 'o/'\n", "tests/test_app.py": TESTS + "\n\ndef test_waves():\n    assert app.wave() == 'o/'\n"}
WAVES = """### Requirement: It waves
The app SHALL wave.

#### Scenario: Someone comes
- **WHEN** someone comes
- **THEN** it waves
- **TEST** tests/test_app.py::test_waves
"""
CHECKLIST = """## 🎯 Acceptance criteria

<!-- dx-checklist -->
- [x] **C1** Given a person, when they come, then it waves.
  Test: tests/test_app.py
<!-- /dx-checklist -->

## 🙌 Credits

<!-- dx-credits -->
<!-- /dx-credits -->

## 🧪 How I tested it

<!-- dx-tested -->
_The autopilot fills this in when it marks the pull request ready._
"""


def script(name):
    """The module scripts/<name>.py, loaded apart from any other test's."""
    spec = importlib.util.spec_from_file_location(name.replace("-", "_") + "_2043", ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def autopilot(monkeypatch):
    for key, value in BOT.items():
        monkeypatch.setenv(key, value)
    return script("autopilot")


def commit(root, files):
    write(root, files)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "feat: more")


def pull(root, *lines):
    """The pull request's description, as the agent's job has it, every box
    ticked."""
    io = root.parent / "io"
    io.mkdir(exist_ok=True)
    (io / "pr.md").write_text(body(*lines) + "\n" + CHECKLIST, encoding="utf-8")
    return io


def helper(root, *args, name="acme/product", path=None):
    """(exit code, output, the intents left) of a command of the agent's."""
    io = root.parent / "io"
    outbox = io / "outbox.jsonl"
    outbox.unlink(missing_ok=True)
    got = subprocess.run([sys.executable, str(AUTOPILOT), *args], cwd=root, capture_output=True, text=True,
                         env=environment(GITHUB_REPOSITORY=name, DX_IO=str(io), DX_BASE=git(root, "rev-parse", "main"), NUMBER="7", PR="8",
                                         BRANCH="feat/a-thing", PATH=path or tools(root.parent), **BOT))
    intents = [json.loads(line) for line in outbox.read_text(encoding="utf-8").splitlines()] if outbox.is_file() else []
    return got.returncode, got.stdout + got.stderr, intents


def finish(root, **more):
    """(whether `finish ready` takes it, what it says)."""
    notes = root.parent / "tested.md"
    notes.write_text("Ran the tests.\n", encoding="utf-8")
    code, out, intents = helper(root, "finish", "ready", str(notes), **more)
    ready = [i["kind"] for i in intents] == ["ready"]
    assert ready == (code == 0), (code, intents, out)
    return ready, out


# --- C1: a feature's pull request is ready once the description has it, and only it ---

def test_c1_a_feature_is_ready_once_the_description_has_what_it_does(tmp_path):
    """In a repository with no `openspec/`."""
    root = repo(tmp_path, WAVE, PLAIN)
    pull(root)
    ready, out = finish(root)
    assert not ready and "app.py" in out and "### Requirement: <name>" in out, out
    assert "describe" in out, "it says the command that writes a line of the description"
    commit(root, {SPEC: described(WAVES)})
    ready, out = finish(root)
    assert ready, out
    assert given(tmp_path, "node")["files"] == {SPEC: described(WAVES)}, "OpenSpec's validator reads what it describes"


def test_c1_what_the_feature_does_not_do_is_not_described(tmp_path):
    """A requirement for what the change leaves alone names a test it does
    not touch, and one of something not there a test that is not."""
    root = repo(tmp_path, {**WAVE, SPEC: described(WAVES, LEAVES)}, PLAIN)
    pull(root)
    ready, out = finish(root)
    assert not ready and '"It says goodbye"' in out and '"It waves"' not in out, out
    commit(root, {SPEC: described(WAVES, WAVES.replace("It waves", "It bows").replace("test_waves", "test_bows"))})
    ready, out = finish(root)
    assert not ready and '"It bows"' in out and "tests/test_app.py::test_bows" in out, out
    commit(root, {SPEC: described(WAVES)})
    assert finish(root)[0]


def test_c1_a_change_of_no_behaviour_says_why_and_is_ready(tmp_path):
    root = repo(tmp_path, {"app.py": HELLO.replace("Hello ", "Hello" + " ") + "# a note\n"}, PLAIN)
    pull(root, "Behaviour: none, a note nobody sees")
    ready, out = finish(root)
    assert ready, out
    assert given(tmp_path, "npm") is None, "openspec/ did not change, so nothing is installed"


def test_c1_a_description_the_validator_refuses_is_not_ready_and_one_it_cannot_read_is(tmp_path):
    root = repo(tmp_path, {**WAVE, SPEC: described(WAVES)}, PLAIN)
    pull(root)
    invalid = tools(tmp_path, node=(report(("spec", "greeting", [("ERROR", "file", "No Purpose")])), 1))
    ready, out = finish(root, path=invalid)
    assert not ready and f"{SPEC}: file: No Purpose" in out, out
    # Not run is not invalid: said, and the conventions check decides.
    ready, out = finish(root, path=tools(tmp_path, npm=("no network", 1)))
    assert ready and "no network" in out and "could not" in out, out


def test_c1_a_check_that_could_not_run_is_said_and_refuses_nothing(tmp_path):
    root = repo(tmp_path, {**WAVE, SPEC: described(WAVES) + "x" * (3 << 20)}, PLAIN)
    pull(root)
    ready, out = finish(root)
    assert ready and "could not" in out and SPEC in out, out


def test_c1_where_the_setting_is_warn_it_is_said_and_goes_on(tmp_path):
    root = repo(tmp_path, WAVE, PLAIN)
    pull(root)
    ready, out = finish(root, name="acme/diluxone-test")
    assert ready and "### Requirement: <name>" in out, out


def github(monkeypatch, root, text):
    """(the autopilot, what it set, its pull request): #8, a draft whose
    description on GitHub is TEXT, its head the branch's, with main on
    origin, in the job that holds the key."""
    monkeypatch.chdir(root)
    for key in [k for k in environment(GITHUB_REPOSITORY="") if k in ("BRANCH", "REPRO_TEST", "GITHUB_OUTPUT")]:
        monkeypatch.delenv(key, raising=False)
    for key, value in {"GITHUB_REPOSITORY": "acme/product", "RUNNER_TEMP": str(root.parent), "PATH": tools(root.parent)}.items():
        monkeypatch.setenv(key, value)
    git(root, "update-ref", "refs/remotes/origin/main", "main")
    ap, state = autopilot(monkeypatch), {"body": text, "ready": False}

    def gh(*args, input_text=None):
        if args[:2] == ("pr", "view"):
            return json.dumps({"body": state["body"], "title": "feat: it waves", "headRefOid": git(root, "rev-parse", "HEAD"), "baseRefName": "main"})
        if args[:2] == ("issue", "view"):
            return json.dumps({"body": "", "labels": [{"name": "accepted"}]})
        if args[:2] == ("pr", "ready"):
            state["ready"] = "--undo" not in args
        if args[:2] == ("pr", "edit") and "--body-file" in args:
            state["body"] = input_text
        return ""
    for name, stub in (("gh", gh), ("question_open", lambda *a: False), ("review_push", lambda *a: ""), ("refresh_board", lambda *a: None),
                       ("note_optional_red", lambda *a, **k: [])):
        monkeypatch.setattr(ap, name, stub)
    return ap, state


def test_c1_the_one_path_that_marks_it_ready_reads_the_description_on_github(tmp_path, monkeypatch, capsys):
    """`finish ready` applied with the key, and the end's own ready: the
    check alone, never the validator, which is somebody else's code."""
    root = repo(tmp_path, {**WAVE, SPEC: described(WAVES)}, PLAIN)
    ap, state = github(monkeypatch, root, body() + "\n" + CHECKLIST)
    assert ap.mark_ready("acme/product", 8, 7, "Ran the tests.") == "" and state["ready"]
    assert given(tmp_path, "npm") is None and given(tmp_path, "node") is None
    again = tmp_path / "again"
    again.mkdir()
    root = repo(again, WAVE, PLAIN)
    for agent in (True, False):
        ap, state = github(monkeypatch, root, body() + "\n" + CHECKLIST)
        why = ap.mark_ready("acme/product", 8, 7, "Ran the tests.", agent=agent)
        assert why.startswith("Not ready:") and "app.py" in why and not state["ready"], (agent, why)
        assert "Ran the tests." not in state["body"], "nothing is written before it"
    ap, state = github(monkeypatch, root, body("Behaviour: none, a wave nobody sees") + "\n" + CHECKLIST)
    assert ap.mark_ready("acme/product", 8, 7, "Ran the tests.") == "" and state["ready"]
    # A head that is not there cannot be read: said, and no reason to hold it.
    capsys.readouterr()
    ap, state = github(monkeypatch, root, body() + "\n" + CHECKLIST)
    git(root, "update-ref", "-d", "refs/remotes/origin/main")
    assert ap.mark_ready("acme/product", 8, 7, "Ran the tests.") == "" and "could not" in capsys.readouterr().out


def test_c1_the_works_task_asks_for_the_requirements_of_its_criteria(monkeypatch):
    ap = autopilot(monkeypatch)
    text = ap.prompt_work("acme/product", 7, 8, "feat/7-a", "### Problem\n\nA.", [("C1", "Given a, when b, then c", "tests/test_a.py")], False)
    asked = [line for line in text.split("\n") if "### Requirement: <name>" in line]
    assert len(asked) == 1, "the work is not asked to describe what it builds"
    [asked] = asked
    for part in ("openspec/specs/<capability>/spec.md", "#### Scenario: <name>", "- **TEST** <file>::<name>", "a commit of its own", "does not do",
                 'Behaviour: corrected "<requirement>"', "Behaviour: none, <reason>", "describe <file>"):
        assert part in asked, part
    assert text.index("The criteria left") < text.index(asked) < text.index("1. Review your own change") < text.index("finish ready <file>")


def test_c1_a_failed_conventions_check_says_how_to_fix_the_description(monkeypatch):
    ap = autopilot(monkeypatch)
    note = ap.conventions_note("description\tThis change alters behaviour (app.py) that no requirement describes\n")
    for part in ("This change alters behaviour (app.py)", "openspec/specs/", "describe <file>", "Behaviour: none, <reason>",
                 'Behaviour: corrected "<requirement>", <what the code does>', 'Behaviour: removed "<requirement or scenario>", <why>'):
        assert part in note, part
    assert "anything else" not in note, "the description has a part of its own"
    other = ap.conventions_note("title\tx\nother\ty\n")
    assert "Behaviour:" not in other and "anything else" in other


def test_c1_it_is_required_everywhere_but_in_the_test_repository():
    def mode(name):
        return subprocess.run([sys.executable, "-I", str(SCRIPT), "mode", name], capture_output=True, text=True, env=environment()).stdout.strip()
    org = yaml.safe_load((ROOT / "org.yml").read_text(encoding="utf-8"))
    repos = yaml.safe_load((ROOT / "repos.yml").read_text(encoding="utf-8"))["repos"]
    assert {name: mode(name) for name in [*repos, ".github", "a-new-one"]} == {
        name: "warn" if name == org["test-repo"].split("/")[-1] else "required" for name in [*repos, ".github", "a-new-one"]}


def reasons(text):
    """The `none` lines of a description, each with its reason."""
    return [line["why"] for line in module().behaviour_lines(text) if line["kind"] == "none"]


def test_c1_the_pull_requests_the_engine_opens_say_why_no_behaviour_changes():
    sync, revert, bumps = script("sync-repos"), script("revert"), script("tool-bumps")
    item = {"pr": 12, "pr_title": "feat: a", "sha": "abc", "workflow": "Checks", "run_url": "https://x"}
    bodies = {"sync": sync.pr_description("callers", {"AGENTS.md": "a\n"}, {"AGENTS.md": "b\n"}, 7), "revert": revert.pr_body(item, 7),
              "tool-bumps": bumps.body_of({"tool": "a", "from": "1", "to": "2", "url": "https://x"})}
    for name, text in bodies.items():
        assert len(reasons(text)) == 1, (name, text)
    # Written where the pull request is opened: each description of the file.
    for path, many in {"scripts/release-issue.py": 1, "scripts/detect.py": 1, "scripts/install.py": 1, "scripts/family-proposal.py": 2,
                       ".github/workflows/plugin-publish-ai.yml": 1, ".github/workflows/review-learnings.yml": 1,
                       ".github/workflows/security-patch.yml": 2}.items():
        source = (ROOT / path).read_text(encoding="utf-8")
        found = re.findall(r"(?s)## (?:📝 )?What changes(.*?)(?:## (?:💡 )?Why|\{AI\})", source)
        # As the shell, Python or printf gives it: its line breaks real.
        plain = [re.sub(r"\"?\$'((?:\\n)+)'\"?", r"\1", part).replace("\\n", "\n") for part in found]
        plain = [re.sub(r'(?m)^[\s+f]*"|"[\s+]*$', "", part) for part in plain]
        assert [len(reasons("## What changes\n" + part)) for part in plain] == [1] * many, (path, plain)


def test_c1_a_security_patchs_line_says_nothing_of_the_weakness():
    source = (ROOT / ".github/workflows/security-patch.yml").read_text(encoding="utf-8")
    lines = re.findall(r"Behaviour: none, ([^\\]*)", source)
    assert len(lines) == 2, "each of its two pull requests says it"
    for line in lines:
        assert "%" not in line and "GHSA" not in line and "advisor" not in line, line


def test_c1_a_revert_says_what_it_takes_out_of_the_description(tmp_path):
    """And its description passes the check that holds any other."""
    twice = "\n#### Scenario: Twice\n- **WHEN** asked twice\n- **THEN** it greets twice\n- **TEST** tests/test_app.py::test_greets_by_name\n"
    root = repo(tmp_path, {**WAVE, SPEC: described(GREETS + twice, LEAVES.replace("SHALL say", "SHALL always say"), WAVES)}, {**PLAIN, SPEC: described(GREETS, LEAVES)})
    merged = git(root, "rev-parse", "HEAD")
    git(root, "revert", "--no-edit", "HEAD")
    revert = script("revert")
    assert hasattr(revert, "behaviour"), "scripts/revert.py: a revert that takes a requirement out says nothing of it"
    lines = revert.behaviour(str(root), environment())
    assert [(line["kind"], line["name"]) for line in module().behaviour_lines("## What changes\n\n" + "\n".join(lines))] == [
        ("removed", "Twice"), ("removed", "It waves"), ("corrected", "It greets a person by name"), ("corrected", "It says goodbye")], lines
    text = revert.pr_body({"pr": 12, "pr_title": "feat: it waves", "sha": merged, "workflow": "Checks", "run_url": "https://x"}, 7, lines)
    path = tmp_path / "revert.md"
    path.write_text(text, encoding="utf-8")
    got = subprocess.run([sys.executable, "-I", str(SCRIPT), "check", "--base", merged, "--head", "HEAD", "--title", "revert: feat: it waves", "--body-file", str(path)],
                         cwd=root, env=environment(), capture_output=True, text=True)
    assert got.returncode == 0 and "error\t" not in got.stdout, got.stdout + got.stderr
    # What cannot be read never stops a revert.
    assert revert.behaviour(str(tmp_path), environment()) == []
