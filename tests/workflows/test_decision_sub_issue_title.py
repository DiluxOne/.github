"""A decision's sub-issue is titled without the parent's Conventional Commit
prefix (#1110 C1): a decision titled `feat!: …` made every pull request the
autopilot opened for it `feat!:`, also where the repository has no release
or no code. Each repository's pull request picks its own type.

`decision.open_child` is called with `gh` and the engine-post check stubbed."""
import importlib.util
import json
import re
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
CC = re.compile(r"^\s*(feat|fix|docs|chore|refactor|perf|test|build|ci|style|revert)(\([^)]*\))?!?:", re.I)


def load():
    spec = importlib.util.spec_from_file_location("decision_sub_issue_title", ROOT / "scripts/decision.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


PRD = ("### Problem\n\nEvery plugin pins an old PHP.\n\n### Scope\n\n- PHP 7.4 at least.\n\n### Out of scope\n\n- Themes.\n\n"
       "### Acceptance criteria\n\n- C1: Given a plugin, when its CI runs, then PHP 7.4 is the lowest.\n\n"
       "### Criticality\n\nNormal\n\n### Repositories\n\n- all\n")


def created_title(parent_title, listed=()):
    decision = load()
    calls = []

    def gh(*args, input_text=None):
        calls.append(args)
        if args[:2] == ("issue", "list"):
            return json.dumps(list(listed))
        if args[:2] == ("issue", "create"):
            return "https://github.com/DiluxOne/mail/issues/9\n"
        if args[0] == "api" and "--jq" in args:
            return "123\n"
        return ""

    engine = mock.Mock()
    real_module = decision.module
    with mock.patch.object(decision, "gh", gh), \
            mock.patch.object(decision, "module", lambda name, file: engine if name == "engine_post" else real_module(name, file)):
        ref = decision.open_child("DiluxOne/.github", 1108, {"title": parent_title, "body": PRD, "type": "Feature"}, "mail")
    creates = [a for a in calls if a[:2] == ("issue", "create")]
    titles = [a[a.index("--title") + 1] for a in creates]
    return ref, titles, calls


def test_a_breaking_feature_decision_gives_a_title_with_no_type():
    ref, titles, _ = created_title("feat!: something")
    assert ref == "DiluxOne/mail#9"
    assert len(titles) == 1
    assert not CC.match(titles[0]), titles[0]
    assert titles[0].lower().startswith("something")


def test_no_conventional_commit_type_survives():
    for title in ("fix(ci): a thing", "Feat(scope)!: a thing", "chore: docs: a thing", "refactor!: a thing"):
        _, titles, _ = created_title(title)
        assert not CC.match(titles[0]), (title, titles[0])
        assert "a thing" in titles[0].lower()


def test_a_title_with_no_type_is_kept():
    _, titles, _ = created_title("Raise the lowest PHP")
    assert titles == ["Raise the lowest PHP"]


def test_a_half_done_run_reuses_the_sub_issue_found_by_its_new_title():
    decision = load()
    body = decision.child_body(PRD, "DiluxOne/.github#1108", "mail")
    ref, titles, calls = created_title("feat!: something", listed=[{"number": 4, "title": "Something", "body": body}])
    assert titles == []
    assert ref == "DiluxOne/mail#4"
