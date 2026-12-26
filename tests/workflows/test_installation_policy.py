"""What an installation of the engine asks for (#1732, C6): one data file,
policy/installation.yml, each item `required`, `optional` or `own-repo`. The
engine API check compares it with the last release's copy: a new `required`
item, or one that becomes `required` (or a permission of the App asked at a
higher level), breaks an installation; an optional or own-repo one does not,
and nor does a release with no such file. install.py and
docs/installing.md are held to it."""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/engine-api.py"
POLICY = ROOT / "policy/installation.yml"
NAME = re.compile(r"\b(?:DX|DILUX|CLAUDE|ANTHROPIC)_[A-Z0-9_]*[A-Z0-9]\b")

BASE_POLICY = """\
items:
  - {id: organisation-app, kind: app, level: required, since: v6.5.0, why: the App}
  - {id: issues, kind: permission, access: write, level: required, since: v6.5.0, why: labels}
  - {id: checks, kind: permission, access: read, level: required, since: v6.5.0, why: checks}
  - {id: DILUX_BOT_PRIVATE_KEY, kind: secret, level: required, since: v1.0.0, why: the key}
  - {id: DX_RUNNER_HEAVY, kind: variable, level: optional, since: v5.9.0, why: runners}
"""


def policy():
    return yaml.safe_load(POLICY.read_text(encoding="utf-8"))["items"]


def by_id():
    return {i["id"]: i for i in policy()}


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "engine"
    (r / "policy").mkdir(parents=True)
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.email", "t@example.com")
    git(r, "config", "user.name", "t")
    (r / "policy/installation.yml").write_text(BASE_POLICY, encoding="utf-8")
    git(r, "add", "-A")
    git(r, "commit", "-qm", "base")
    git(r, "tag", "v7.58.0")
    return r


def check(repo, items_added="", replace=None, title="feat: more", labels="[]"):
    text = BASE_POLICY
    for old, new in (replace or {}).items():
        assert old in text
        text = text.replace(old, new)
    (repo / "policy").mkdir(exist_ok=True)
    (repo / "policy/installation.yml").write_text(text + items_added, encoding="utf-8")
    env = dict(os.environ, TITLE=title, LABELS=labels)
    env.pop("GITHUB_STEP_SUMMARY", None)
    return subprocess.run([sys.executable, str(SCRIPT), "check", "--root", str(repo)], env=env, capture_output=True, text=True)


@pytest.mark.parametrize("added,named", [
    ("  - {id: other-app, kind: app, level: required, since: v7.59.0, why: a second App}\n", "other-app"),
    ("  - {id: workflows, kind: permission, access: write, level: required, since: v7.59.0, why: x}\n", "workflows"),
    ("  - {id: DX_NEW_SECRET, kind: secret, level: required, since: v7.59.0, why: x}\n", "DX_NEW_SECRET"),
    ("  - {id: DX_NEW_VAR, kind: variable, level: required, since: v7.59.0, why: x}\n", "DX_NEW_VAR"),
])
def test_c6_a_new_required_item_breaks_and_is_named(repo, added, named):
    out = check(repo, added)
    assert out.returncode == 1, out.stdout + out.stderr
    assert f"`{named}`" in out.stdout
    assert "installation" in out.stdout


def test_c6_an_item_that_becomes_required_or_a_permission_asked_higher_breaks(repo):
    out = check(repo, replace={"DX_RUNNER_HEAVY, kind: variable, level: optional": "DX_RUNNER_HEAVY, kind: variable, level: required"})
    assert out.returncode == 1 and "`DX_RUNNER_HEAVY`" in out.stdout
    out = check(repo, replace={"id: checks, kind: permission, access: read": "id: checks, kind: permission, access: write"})
    assert out.returncode == 1 and "`checks`" in out.stdout


@pytest.mark.parametrize("added", [
    "  - {id: DX_GATE_PRIVATE_KEY, kind: secret, level: own-repo, since: v7.54.0, why: this repository's alone}\n",
    "  - {id: CLAUDE_CODE_OAUTH_TOKEN_2, kind: secret, level: optional, since: unreleased, why: more tokens}\n",
    "  - {id: dilux-gate, kind: app, level: own-repo, since: v7.54.0, why: the verdict}\n",
])
def test_c6_an_optional_or_own_repo_item_passes(repo, added):
    out = check(repo, added)
    assert out.returncode == 0, out.stdout + out.stderr


def test_c6_a_marked_pull_request_passes_and_a_removed_item_breaks_nothing(repo):
    assert check(repo, "  - {id: DX_NEW, kind: secret, level: required, since: v7.59.0, why: x}\n", title="feat!: more").returncode == 0
    out = check(repo, replace={"  - {id: DILUX_BOT_PRIVATE_KEY, kind: secret, level: required, since: v1.0.0, why: the key}\n": ""})
    assert out.returncode == 0, out.stdout


def test_c6_a_release_with_no_file_has_nothing_to_compare(tmp_path):
    r = tmp_path / "old"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.email", "t@example.com")
    git(r, "config", "user.name", "t")
    (r / "README.md").write_text("x\n", encoding="utf-8")
    git(r, "add", "-A")
    git(r, "commit", "-qm", "base")
    git(r, "tag", "v7.58.0")
    out = check(r, "  - {id: DX_NEW, kind: secret, level: required, since: v7.59.0, why: x}\n")
    assert out.returncode == 0, out.stdout + out.stderr


def test_c6_the_policy_file_is_well_formed():
    seen = set()
    for item in policy():
        assert set(item) >= {"id", "kind", "level", "since", "why"}, item
        assert item["kind"] in ("app", "permission", "secret", "variable", "ruleset"), item
        assert item["level"] in ("required", "optional", "own-repo"), item
        assert (item["kind"] == "permission") == ("access" in item), item
        assert (item["kind"], item["id"]) not in seen, item
        seen.add((item["kind"], item["id"]))


def test_c6_dilux_gate_is_own_repo_and_the_extra_claude_tokens_are_optional():
    items = by_id()
    assert items["dilux-gate"]["level"] == "own-repo"
    assert items["dilux-gate"]["since"] == "v7.54.0"
    for n in range(2, 11):
        assert items[f"CLAUDE_CODE_OAUTH_TOKEN_{n}"]["level"] == "optional"
    for need in ("organisation-app", "DILUX_BOT_PRIVATE_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "DILUX_BOT_CLIENT_ID",
                 "DX_BOT_LOGIN", "DX_BOT_APP", "DX_BOT_ID"):
        assert items[need]["level"] == "required", need
    assert items["DX_RUNNER_HEAVY"]["level"] == "optional"


def install():
    import importlib.util
    spec = importlib.util.spec_from_file_location("install", ROOT / "scripts/install.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_c6_install_py_reads_the_apps_permissions_from_the_policy():
    perms = {i["id"]: i["access"] for i in policy() if i["kind"] == "permission" and i["level"] == "required"}
    assert install().APP_PERMISSIONS == perms
    assert "APP_PERMISSIONS = {\n" not in (ROOT / "scripts/install.py").read_text(encoding="utf-8"), "no second list"


def named_in_doc(item, text):
    if item["id"] in text:
        return True
    m = re.fullmatch(r"(.+)_(\d+)", item["id"])
    return bool(m) and 2 <= int(m.group(2)) <= 10 and f"{m.group(1)}_2` up to `{m.group(1)}_10" in text


def test_c6_install_py_and_docs_installing_name_what_the_policy_asks_and_nothing_else():
    items = by_id()
    doc = (ROOT / "docs/installing.md").read_text(encoding="utf-8")
    steps = install().steps("Acme", "acme-bot")
    for item in policy():
        if item["level"] in ("required", "optional"):
            assert named_in_doc(item, doc), f"docs/installing.md does not name {item['id']}"
        if item["kind"] in ("secret", "variable") and item["level"] in ("required", "optional"):
            assert named_in_doc(item, steps.replace("CLAUDE_CODE_OAUTH_TOKEN_2 up to CLAUDE_CODE_OAUTH_TOKEN_10",
                                                    "CLAUDE_CODE_OAUTH_TOKEN_2` up to `CLAUDE_CODE_OAUTH_TOKEN_10")), \
                f"install.py's steps do not name {item['id']}"
    for name in set(NAME.findall(doc)) | set(NAME.findall(steps)):
        assert name in items, f"{name} is named as needed but missing from policy/installation.yml"
        assert items[name]["level"] != "own-repo", f"{name} is this repository's alone, not the installation's"
