"""#1643: the description of a pull request scripts/sync-repos.py opens is
written from its difference (describe_files, pr_description), so the review
reads what changes in each file, not one fixed sentence for every
repository. Pure functions, and open_change against a stand-in for gh."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def sync():
    spec = importlib.util.spec_from_file_location("sync_repos_description", ROOT / "scripts/sync-repos.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Out:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr


def block(rules):
    """An organisation's block with RULES [(number, title)]."""
    items = "".join(f"{n}. **{t}.** What rule {n} says,\n   on two lines.\n" for n, t in rules)
    return ("<!-- dx:org:start (kept in step by DiluxOne/.github) -->\n## The organisation's rules\n\n"
            f"Read these.\n\n{items}<!-- dx:org:end -->")


def agents(rules):
    return f"# AGENTS.md\n\n{block(rules)}\n\nThis repository's own rules.\n"


TWO = [(1, "Nothing starts without an accepted issue"), (2, "The pull request's type fits")]
THREE = TWO + [(3, "A family is declared in two places")]


def bullet(body, path):
    """The one line of BODY's list that is PATH's."""
    lines = [line for line in body.splitlines() if line.startswith(f"- `{path}`")]
    assert len(lines) == 1, body
    return lines[0]


def fake_gh(calls, base, head=None, pr=None):
    """gh as GitHub answers for a repository whose default branch holds BASE
    and whose branch holds HEAD ({path: text}); PR is the open pull request
    `gh pr view` reads."""
    def gh(*args, check=True, input_text=None):
        calls.append(args)
        joined = " ".join(args)
        if args[:2] == ("issue", "list"):
            return Out("[]")
        if args[:2] == ("issue", "create"):
            return Out("https://github.com/o/r/issues/7\n")
        if args[:2] == ("pr", "create"):
            return Out("https://github.com/o/r/pull/8\n")
        if args[:2] == ("pr", "view"):
            return Out(json.dumps(pr))
        if args[:2] == ("pr", "list"):
            return Out(json.dumps([{"headRefName": pr["headRefName"], "number": pr["number"]}] if pr else []))
        if args[0] == "api" and "/contents/" in joined and "Accept: application/vnd.github.raw" in args:
            path, _, ref = args[1].split("/contents/", 1)[1].partition("?ref=")
            texts = base if ref == "main" else (head or {})
            return Out(texts[path]) if texts.get(path) is not None else Out("", 1, "gh: Not Found (HTTP 404)")
        if "/git/ref/heads/" in joined:
            return Out(json.dumps({"object": {"sha": "b" * 40}}))
        if "/git/commits/" in joined:
            return Out("t" * 40)
        if args[:3] == ("api", "-X", "POST") and args[3].endswith("/git/commits"):
            return Out("c" * 40)
        if "/contents/" in joined and "--jq" in args:
            return Out("", 1, "HTTP 404")
        return Out("{}")
    return gh


@pytest.fixture
def stand_in(sync, monkeypatch):
    """open_change and the runs with gh answered by fake_gh, through the API."""
    def use(base, head=None, pr=None):
        calls = []
        monkeypatch.setattr(sync, "gh", fake_gh(calls, base, head, pr))
        monkeypatch.setattr(sync, "ORG", "o")
        monkeypatch.setattr(sync, "by_git", lambda env=None: False)
        monkeypatch.setattr(sync, "withdraw_lane", lambda full, number: None)
        return calls
    return use


def describe(sync, *args):
    """sync.pr_description(*ARGS), once there is one."""
    assert callable(getattr(sync, "pr_description", None)), "sync-repos.py writes no description from the difference"
    return sync.pr_description(*args)


def opened_body(calls):
    create = next(c for c in calls if c[:2] == ("pr", "create"))
    return create[create.index("--body") + 1]


def test_c1_a_rule_added_is_named_with_its_file(sync):
    body = describe(sync, "-org-shared-files", {"AGENTS.md": agents(TWO)}, {"AGENTS.md": agents(THREE)}, 7)
    line = bullet(body, "AGENTS.md")
    assert "rule 3" in line and "A family is declared in two places" in line
    assert "rule 1" not in line and "rule 2" not in line


def test_c1_a_rule_changed_or_removed_is_named_too(sync):
    changed = agents(TWO).replace("What rule 2 says", "What rule 2 now says")
    line = bullet(describe(sync, "-org-shared-files", {"AGENTS.md": agents(THREE)}, {"AGENTS.md": changed}, 7), "AGENTS.md")
    assert "rule 2" in line and "The pull request's type fits" in line and "changes" in line
    assert "rule 3" in line and "removes" in line


def test_c1_the_block_added_where_there_was_none(sync):
    line = bullet(describe(sync, "-org-shared-files", {"AGENTS.md": "# AGENTS.md\n\nMine.\n"},
                                      {"AGENTS.md": agents(THREE)}, 7), "AGENTS.md")
    assert "organisation's block" in line and "added" in line and "rules 1 to 3" in line


def test_c1_the_pull_request_opened_names_the_rule_and_its_file(sync, stand_in):
    calls = stand_in({"AGENTS.md": agents(TWO)})
    sync.open_change({"name": "r"}, "main", {"AGENTS.md": agents(THREE)}, "T", "Body.", "chore/{}-org-shared-files",
                     "chore: keep the organisation's shared files in step", "", "chore: keep {} in step with the organisation")
    body = opened_body(calls)
    line = bullet(body, "AGENTS.md")
    assert "rule 3" in line and "A family is declared in two places" in line
    assert "Closes #7" in body.splitlines()
    assert body.rstrip().endswith("🤖 AI-generated · scripts/sync-repos.py")
