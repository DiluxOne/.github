"""#2078: a repository's list of required checks is applied when a push to
main changes it in repos.yml. The list itself (C1) is read from repos.yml by
the entry's place, since the repository is private and its name is not
written here. What org-adopt.yml does on a push (C2 to C4) is its `adopt`
job's steps, run with a stub `git` that gives repos.yml before the push, a
stub `python3` that records the calls of sync-repos.py, and the real `yq`."""
import json
import re
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

from steps import evaluate, run, step, steps_of, workflow  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]

PHP = ("8.0", "8.1", "8.2", "8.3", "8.4", "8.5")
REQUIRED = {
    "checks / CodeQL",
    *(f"checks / PHP {v} {what}" for v in PHP for what in ("syntax", "unit tests")),
    "checks / PHPCS (WordPress Coding Standards)",
    "checks / PHPStan",
    "checks / Psalm taint analysis",
    "checks / Required plugins (from the organisation)",
    "checks / Review rules (wordpress-plugin)",
    "checks / Translations complete (languages/*.po)",
    "checks / WordPress Plugin Check",
    "checks / i18n (wp i18n make-pot)",
    "checks / readme.txt and versions",
    "tests / Integration (single site)",
    "tests / Integration (network)",
    "tests / E2E (single)",
    "tests / E2E (network)",
}


def test_c1_the_entry_above_diluxone_users_wordpress_requires_the_26():
    listed = yaml.safe_load((ROOT / "repos.yml").read_text(encoding="utf-8"))["repos"]
    names = list(listed)
    entry = listed[names[names.index("diluxone-users-wordpress") - 1]]
    checks = entry.get("required-checks") or []
    assert len(REQUIRED) == 26
    assert len(checks) == 26, "not 26 names"
    assert set(checks) == REQUIRED
    assert not {"tests / Integration tests (wp-env)", "tests / E2E (Playwright)"} & set(checks)
    assert [k["kind"] for k in entry["kinds"]] == ["wordpress-plugin"]


GIT = """case "$1" in
  cat-file) exit 0 ;;
  show) [ "$2" = "before-sha:repos.yml" ] && cat "$DX_BEFORE" ;;
  *) exit 1 ;;
esac"""
PYTHON = """case "$2" in
  pending) printf '%s' "$DX_PENDING" ;;
  *) case " $DX_FAILS " in *" $2:$4 "*) exit 1 ;; esac ;;
esac"""


def repos(**entries):
    """A repos.yml whose repositories have these `required-checks` (None: an
    entry without the key)."""
    return {name.replace("_", "-"): {"kinds": [], **({} if checks is None else {"required-checks": checks})}
            for name, checks in entries.items()}


def push(tmp_path, before, after, pending=(), fails=()):
    """What the `adopt` job does on a push that changes repos.yml from
    BEFORE to AFTER: (the calls of sync-repos.py that write, in order; the
    names of the steps that failed)."""
    old = tmp_path / "old.yml"
    old.write_text(yaml.safe_dump({"repos": before}, sort_keys=False), encoding="utf-8")
    env = {"DX_BEFORE": str(old), "DX_PENDING": "".join(f"{n}\n" for n in pending), "DX_FAILS": " ".join(fails)}
    exprs, ctx = {"github.event.before": "before-sha", "steps.bot.outputs.token": "t"}, {}
    wrote, failed = [], []
    for _, s in steps_of("org-adopt.yml", "adopt"):
        if "run" not in s:
            continue
        cond = str(s.get("if", "")).removeprefix("${{").removesuffix("}}").strip()
        # A step with no status function in its `if` runs only after success.
        if (failed and "cancelled()" not in cond) or (cond and not evaluate(cond, ctx)):
            continue
        ran = run(s, tmp_path / (s.get("id") or s["name"]), env=env, exprs=exprs, stubs={"git": GIT, "python3": PYTHON},
                  files={"repos.yml": yaml.safe_dump({"repos": after}, sort_keys=False)})
        if s.get("id") == "new":
            assert ran.code == 0, ran.stderr
            for key in ("names", "checks"):
                ctx[f"steps.new.outputs.{key}"] = exprs[f"steps.new.outputs.{key}"] = ran.output.get(key, "")
        elif ran.code:
            failed.append(s["name"])
        for call in ran.of("python3"):
            assert call[0] == "scripts/sync-repos.py"
            if call[1] != "pending":
                wrote.append(" ".join(call[1:]))
    return wrote, failed


def test_c2_a_changed_list_is_applied_once_and_nothing_else(tmp_path):
    wrote, failed = push(tmp_path, repos(a=["x / one", "x / two (wp-env)"], b=["y"], c=None),
                         repos(a=["x / one", "x / two (network)"], b=["y"], c=None))
    assert wrote == ["own-checks --repo a"]
    assert failed == []


def test_c2_a_list_added_to_a_listed_repository_is_applied(tmp_path):
    wrote, _ = push(tmp_path, repos(a=None, b=["y"]), repos(a=["x / one"], b=["y"]))
    assert wrote == ["own-checks --repo a"]


def test_c2_one_more_name_at_the_end_of_a_list_is_a_change(tmp_path):
    wrote, _ = push(tmp_path, repos(a=["x.*"], b=["y"]), repos(a=["x.*", "z"], b=["y"]))
    assert wrote == ["own-checks --repo a"]


def test_c2_two_lists_at_once_are_each_applied_once(tmp_path):
    wrote, _ = push(tmp_path, repos(a=["x"], b=None, c=["z"]), repos(a=["x", "w"], b=["y"], c=["z"]))
    assert wrote == ["own-checks --repo a", "own-checks --repo b"]


def test_c2_one_that_fails_does_not_stop_the_next_and_the_run_is_red(tmp_path):
    wrote, failed = push(tmp_path, repos(a=["x"], b=["y"]), repos(a=["x", "w"], b=["y", "w"]), fails=["own-checks:a"])
    assert wrote == ["own-checks --repo a", "own-checks --repo b"]
    assert failed == ["Own checks"]


def test_c2_a_failed_adoption_does_not_lose_the_changed_list(tmp_path):
    wrote, failed = push(tmp_path, repos(a=["x"]), repos(a=["x", "w"], b=None), fails=["adopt:b"])
    assert wrote == ["adopt --repo b", "own-checks --repo a"]
    assert failed == ["Adopt"]


@pytest.mark.parametrize("broken", ["before", "pushed"])
def test_c2_a_repos_yml_that_cannot_be_read_fails_the_step(tmp_path, broken):
    good, bad = json.dumps({"repos": repos(a=["x"])}), "repos: {a: ["
    (tmp_path / "old.yml").write_text(bad if broken == "before" else good, encoding="utf-8")
    ran = run(step("org-adopt.yml", "new"), tmp_path, exprs={"github.event.before": "before-sha"},
              env={"DX_BEFORE": str(tmp_path / "old.yml"), "DX_PENDING": "", "DX_FAILS": ""},
              stubs={"git": GIT, "python3": PYTHON}, files={"repos.yml": bad if broken == "pushed" else good})
    assert ran.code != 0
    assert "checks" not in ran.output


def test_c3_a_change_of_another_attribute_applies_no_list(tmp_path):
    before = repos(a=["x / one"], b=None, c=["z"])
    after = repos(a=["x / one"], b=None, c=["z"])
    after["a"]["project"] = 3
    after["b"]["merge-queue"] = "on"
    after = {"c": after["c"], "b": after["b"], "a": after["a"]}   # and in another order
    assert step("org-adopt.yml", "Own checks"), "no step applies a list"
    assert push(tmp_path, before, after) == ([], [])


def test_c3_a_list_taken_out_or_emptied_applies_nothing(tmp_path):
    assert step("org-adopt.yml", "Own checks"), "no step applies a list"
    assert push(tmp_path, repos(a=["x"], b=["y"], c=["z"]), repos(a=None, b=[], c=["z"])) == ([], [])


def test_c3_a_repository_taken_out_or_added_without_a_list_applies_nothing(tmp_path):
    assert step("org-adopt.yml", "Own checks"), "no step applies a list"
    assert push(tmp_path, repos(a=["x"], b=["y"]), repos(b=["y"], d=None)) == (["adopt --repo d"], [])


def test_c4_a_new_repository_with_its_list_is_adopted_and_no_more(tmp_path):
    wrote, failed = push(tmp_path, repos(a=["x"]), repos(a=["x", "w"], b_new=["y / one"]))
    assert wrote == ["adopt --repo b-new", "own-checks --repo a"]
    assert failed == []


def test_c4_a_pending_repository_whose_list_changed_is_adopted_and_no_more(tmp_path):
    wrote, _ = push(tmp_path, repos(a=["x"], a_b=["y"]), repos(a=["x", "w"], a_b=["y", "w"]), pending=["a"])
    assert wrote == ["adopt --repo a", "own-checks --repo a-b"]


# What org-adopt.yml may do and when it runs, as it was before #2078.
TRIGGERS = {"issues": {"types": ["labeled"]}, "push": {"branches": ["main"], "paths": ["repos.yml"]}}
TOKENS = {
    "propose": {"contents": "write", "issues": "write", "pull-requests": "write", "metadata": "read"},
    "adopt": {"administration": "write", "contents": "write", "issues": "write", "pull-requests": "write",
              "workflows": "write", "actions-variables": "write", "metadata": "read",
              "organization-administration": "write", "organization-custom-properties": "admin",
              "organization-projects": "write"},
}


def test_c5_no_permission_secret_or_trigger_was_added():
    wf = workflow("org-adopt.yml")
    assert wf.get("on", wf.get(True)) == TRIGGERS   # YAML 1.1 reads `on` as true
    assert wf["permissions"] == {}
    assert {name: job["permissions"] for name, job in wf["jobs"].items()} == {n: {"contents": "read"} for n in TOKENS}
    minted = [(job, {k.removeprefix("permission-"): v for k, v in s["with"].items() if k.startswith("permission-")})
              for job, s in steps_of(wf) if "create-github-app-token" in str(s.get("uses"))]
    assert minted == list(TOKENS.items())
    text = (ROOT / ".github" / "workflows" / "org-adopt.yml").read_text(encoding="utf-8")
    assert re.findall(r"\bsecrets\b.{0,30}", text) == ["secrets.DILUX_BOT_PRIVATE_KEY }}"] * 2
    assert "github.token" not in text and "secrets: inherit" not in text
