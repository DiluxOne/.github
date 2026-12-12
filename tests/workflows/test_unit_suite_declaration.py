"""The unit suite is declared once, in the kind's pack (`unit:`), and every
place that runs it runs that declaration (#1069).

On diluxone-offload-wordpress#153 the "Test first" check said a pull
request's unit test was broken at the head while the unit jobs passed on
every PHP: the sandbox (scripts/repro-sandbox.sh) ran PHPUnit on a tree with
no compiled `languages/*.mo`, which the unit jobs build first, so
`TranslationsTest` threw nine errors there and nowhere else.

Here a fake `docker` on PATH stands for the container: it answers PHPUnit's
"OK" only when the tree it mounts as /app holds the compiled `.mo`, as
`TranslationsTest` needs, and the errors otherwise."""
import json
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

import importlib.util

import pytest

ROOT = Path(__file__).resolve().parents[2]
SANDBOX = ROOT / "scripts" / "repro-sandbox.sh"
TEST = "tests/Unit/Fields/FieldsTest.php"

PO = """msgid ""
msgstr ""
"Content-Type: text/plain; charset=UTF-8\\n"

msgid "Apple"
msgstr "Manzana"
"""

FAKE_DOCKER = r"""#!/usr/bin/env python3
import glob, json, os, sys
args = sys.argv[1:]
if args[:1] == ["pull"]:
    sys.exit(0)
app = next(a[: -len(":/app:ro")] for i, a in enumerate(args) if i and args[i - 1] == "-v" and a.endswith(":/app:ro"))
mo = sorted(os.path.basename(m) for m in glob.glob(os.path.join(app, "languages", "*.mo")))
with open(os.environ["DOCKER_LOG"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps({"args": args, "mo": mo}) + "\n")
if mo:
    print("..\n\nOK (2 tests, 2 assertions)")
    sys.exit(0)
print("There were 9 errors:\n\n1) Tests\\Unit\\TranslationsTest::test_spanish\nNo languages/my-es_ES.mo\n\nERRORS!\nTests: 10, Assertions: 1, Errors: 9.")
sys.exit(2)
"""

# Where gettext is not installed (Test first's runner, which installs no
# tools for this repository's own tests), a stand-in msgfmt writes the .mo
# from the .po, so these tests run everywhere and never skip: a skipped test
# is no verdict (#1069).
FAKE_MSGFMT = r"""#!/usr/bin/env python3
import sys
args = sys.argv[1:]
out = args[args.index("-o") + 1]
src = [a for a in args if a.endswith(".po")][-1]
with open(src, "rb") as fh, open(out, "wb") as mo:
    mo.write(b"\xde\x12\x04\x95" + fh.read())
"""


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null",
                           "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True, text=True).stdout.strip()


def commit(root, files, message):
    for name, text in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-qm", message)
    return git(root, "rev-parse", "HEAD")


def make_plugin(tmp_path, own_policy="kind: wordpress-plugin\n"):
    """A wordpress-plugin repository whose committed tree has
    `languages/*.po` and no `.mo`, with its dev tools installed (vendor/,
    ignored), a base and a head that adds a unit test, and a fake docker."""
    root = tmp_path / "plugin"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    base = commit(root, {
        ".github/review-policy.yml": own_policy,
        ".gitignore": "vendor/\nlanguages/*.mo\n",
        "languages/my-es_ES.po": PO,
        "tests/Unit/TranslationsTest.php": "<?php // reads languages/my-es_ES.mo\n",
    }, "chore: base")
    head = commit(root, {TEST: "<?php // the pull request's test\n"}, "fix: the fields")
    phpunit = root / "vendor" / "bin" / "phpunit"
    phpunit.parent.mkdir(parents=True)
    phpunit.write_text("#!/bin/sh\n", encoding="utf-8")
    fake = tmp_path / "bin"
    fake.mkdir()
    docker = fake / "docker"
    docker.write_text(FAKE_DOCKER, encoding="utf-8")
    docker.chmod(docker.stat().st_mode | stat.S_IEXEC)
    if shutil.which("msgfmt") is None:
        msgfmt = fake / "msgfmt"
        msgfmt.write_text(FAKE_MSGFMT, encoding="utf-8")
        msgfmt.chmod(msgfmt.stat().st_mode | stat.S_IEXEC)
    log = tmp_path / "docker.log"
    env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_OUTPUT", "RUNNER_ENVIRONMENT", "KIND", "TEST_REF")}
    env.update(PATH=f"{fake}{os.pathsep}{os.environ['PATH']}", DOCKER_LOG=str(log), TMPDIR=str(tmp_path))
    return {"root": root, "base": base, "head": head, "env": env, "log": log}


@pytest.fixture
def plugin(tmp_path):
    return make_plugin(tmp_path)


def calls(log):
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


def outcome(stdout):
    found = re.findall(r"^outcome=([a-z]+)$", stdout, re.M)
    return found[-1] if found else ""


def test_c1_test_first_compiles_the_translations_before_the_unit_suite(plugin):
    env = dict(plugin["env"], TEST_REF=plugin["head"])
    got = subprocess.run(["bash", str(SANDBOX), "run-ref", plugin["head"], TEST], cwd=plugin["root"], env=env,
                         capture_output=True, text=True)
    runs = calls(plugin["log"])
    assert outcome(got.stdout) == "passed", got.stdout + got.stderr
    # The test alone, then with the rest of tests/Unit: both on a tree that
    # held the compiled catalogue before the container started.
    assert len(runs) == 2, runs
    assert all(r["mo"] == ["my-es_ES.mo"] for r in runs), runs
    # Compiled in the clean copy the sandbox mounts, never in the checkout.
    assert not list((plugin["root"] / "languages").glob("*.mo"))



def test_a_preparation_that_fails_is_no_verdict_and_reads_nothing_outside(tmp_path):
    """A pull request whose `.po` is a link to a runner file: the
    preparation refuses it, the test is not run, and the outcome is
    `limit` (could not run), never `broken` blamed on the change."""
    p = make_plugin(tmp_path)
    secret = tmp_path / "secret.po"
    secret.write_text(PO, encoding="utf-8")
    (p["root"] / "languages" / "my-es_ES.po").unlink()
    (p["root"] / "languages" / "my-es_ES.po").symlink_to(secret)
    head = commit(p["root"], {}, "fix: a link")
    got = subprocess.run(["bash", str(SANDBOX), "run-ref", head, TEST], cwd=p["root"], env=dict(p["env"], TEST_REF=head),
                         capture_output=True, text=True)
    assert outcome(got.stdout) == "limit", got.stdout + got.stderr
    assert calls(p["log"]) == []

def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def declared_command(env):
    out = subprocess.run(["python3", str(ROOT / "scripts" / "unit-suite.py"), "command"], env=dict(env, KIND="wordpress-plugin"),
                         check=True, capture_output=True, text=True).stdout
    suite = subprocess.run(["python3", str(ROOT / "scripts" / "unit-suite.py"), "suite"], env=dict(env, KIND="wordpress-plugin"),
                           check=True, capture_output=True, text=True).stdout.strip()
    return out.splitlines(), suite


def after_image(args):
    """What the container runs: the arguments after the php image, past
    the `timeout N` that bounds it."""
    image = next(i for i, a in enumerate(args) if a.startswith("php:") and a.endswith("-cli"))
    rest = args[image + 1:]
    assert rest[0] == "timeout", rest
    return rest[2:]


@pytest.mark.parametrize("own_policy", ["kind: wordpress-plugin\n", "high-risk: []\n"], ids=["kind-in-policy", "kind-in-repos-yml"])
def test_c2_test_first_at_the_head_runs_what_the_unit_jobs_run(tmp_path, monkeypatch, own_policy):
    """The plan of a fix's pull request in a wordpress-plugin repository
    (its kind in its own policy, or only in repos.yml, as most are), then
    its test at the head through `run_one`: passed, never broken or limit,
    and the container ran the declared command on the test and the suite."""
    p = make_plugin(tmp_path, own_policy)
    tf = load("test-first")
    plan = tf.plan(str(p["root"]), str(ROOT), "fix: the fields", p["base"], p["head"], "diluxone-offload-wordpress", 1069)
    assert plan["result"] == "run", plan["message"]
    [test] = plan["tests"]
    assert test["test"] == TEST and test["sandbox"] == "php-unit"
    for key, value in p["env"].items():
        monkeypatch.setenv(key, value)
    for key in ("GITHUB_OUTPUT", "RUNNER_ENVIRONMENT", "KIND", "TEST_REF"):
        monkeypatch.delenv(key, raising=False)
    got = tf.run_one(str(p["root"]), str(ROOT), test, p["head"], p["head"], str(tmp_path / "out"))
    assert got == "passed"
    command, suite = declared_command(p["env"])
    runs = calls(p["log"])
    assert [after_image(r["args"]) for r in runs] == [command + [TEST], command + [suite]]


def yaml_of(path):
    return load("policy").load_yaml(str(path))


OWN_UNIT_COMMANDS = ("composer test:unit", "phpunit tests/Unit", "phpunit --no-coverage", "plugin-i18n.sh\" compile", "plugin-i18n.sh compile")


def runs_the_declaration(text):
    """Whether TEXT (a job's or a script's commands) runs unit-suite.py and
    none of the unit commands of its own."""
    return "unit-suite.py" in text and not [c for c in OWN_UNIT_COMMANDS if c in text]


def steps_text(workflow, job):
    steps = yaml_of(ROOT / ".github" / "workflows" / workflow)["jobs"][job]["steps"]
    return "\n".join(str(s.get("run") or "") for s in steps)


def test_c3_the_pack_declares_the_unit_suite():
    unit = yaml_of(ROOT / "kinds" / "wordpress-plugin" / "pack.yml").get("unit") or {}
    assert {"prepare", "command", "suite"} <= set(unit)
    assert unit["suite"] == "tests/Unit"
    assert any("plugin-i18n.sh" in " ".join(step["run"]) for step in unit["prepare"])


def test_c3_the_shared_unit_job_runs_the_declaration():
    assert runs_the_declaration(steps_text("plugin-checks-wp.yml", "unit"))


def test_c3_make_pre_pr_runs_the_declaration():
    pre_pr = load("pre-pr")
    text = pre_pr.render_kind("wordpress-plugin")
    assert runs_the_declaration(text)


def test_c3_the_sandbox_runs_the_declaration():
    text = SANDBOX.read_text(encoding="utf-8")
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    assert "unit-suite.py\" prepare" in code and "unit-suite.py\" command" in code and "unit-suite.py\" suite" in code
    assert "vendor/bin/phpunit --no-coverage" not in code and "tests/Unit > " not in code


@pytest.mark.parametrize("workflow", ["test-first.yml", "issue-repro.yml"])
def test_c3_test_first_and_the_reproduction_install_the_declared_tools(workflow):
    assert "unit-suite.py\" tools" in steps_text(workflow, "run") or "unit-suite.py tools" in steps_text(workflow, "run")
