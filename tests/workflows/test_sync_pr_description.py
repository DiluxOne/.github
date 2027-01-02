"""#1643: the description of a pull request scripts/sync-repos.py opens is
written from its difference (describe_files, pr_description), so the review
reads what changes in each file, not one fixed sentence for every
repository. Pure functions, and open_change against a stand-in for gh."""
import importlib.util
import json
import re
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
        if args[:2] == ("api", "--paginate") and args[2].endswith("/commits"):
            # dilux-bot's commits, as the --jq filter of #1708 lists them.
            return Out("dilux-bot[bot]\tdilux-bot[bot]\n")
        if args[:2] == ("pr", "list"):
            return Out(json.dumps([{"headRefName": pr["headRefName"], "number": pr["number"]}] if pr else []))
        if args[0] == "api" and "/contents/" in joined and "Accept: application/vnd.github.raw" in args:
            path, ref = re.fullmatch(r".*?/contents/([^?]*)(?:\?ref=(.*))?", args[1]).groups()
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


def sections(body):
    """{heading: text} of BODY's `## ` sections, in order."""
    out, heading = {}, None
    for line in body.splitlines():
        if line.startswith("## "):
            heading = line
            out[heading] = []
        elif heading is not None:
            out[heading].append(line)
    return {h: "\n".join(lines) for h, lines in out.items()}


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


WORKFLOW = ("on:\n  pull_request:\npermissions:\n  contents: read\njobs:\n"
            "  test:\n    uses: DiluxOne/.github/.github/workflows/pull-request.yml@v7\n"
            "  old:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo old\n")
WORKFLOW_NEW = ("on:\n  pull_request:\n  merge_group:\npermissions:\n  contents: read\njobs:\n"
                "  test:\n    uses: DiluxOne/.github/.github/workflows/pull-request.yml@v8\n"
                "  review:\n    uses: DiluxOne/.github/.github/workflows/claude-review.yml@v8\n")
README = "# r\n\nWhat it is.\n"
DEV = "<!-- dx:dev-build:start -->\nThe development build is on the Releases.\n<!-- dx:dev-build:end -->\n"


def test_c2_several_files_each_say_what_changes(sync):
    base = {".github/CODEOWNERS": "* @someone\n", "README.md": README, ".github/workflows/test.yml": WORKFLOW,
            "AGENTS.md": agents(TWO), "languages/es.mo": "binary"}
    wanted = {".github/CODEOWNERS": "* @soydiloreto\n", "README.md": README + "\n" + DEV, ".github/workflows/test.yml": WORKFLOW_NEW,
              "AGENTS.md": agents(THREE), "CLAUDE.md": "@AGENTS.md\n", "languages/es.mo": None}
    body = describe(sync, "-org-shared-files", base, wanted, 7)
    owners = bullet(body, ".github/CODEOWNERS")
    assert "1 line added and 1 removed" in owners and "`* soydiloreto`" not in owners and "* @soydiloreto" in owners
    assert "development build's block added" in bullet(body, "README.md")
    flow = bullet(body, ".github/workflows/test.yml")
    assert "jobs added: `review`" in flow and "jobs changed: `test`" in flow and "jobs removed: `old`" in flow and "`on`" in flow
    assert "rule 3" in bullet(body, "AGENTS.md")
    assert "created" in bullet(body, "CLAUDE.md")
    assert "removed" in bullet(body, "languages/es.mo")
    parts = sections(body)
    assert list(parts)[:2] == ["## 📝 What changes", "## 💡 Why"] and body.startswith("## 📝 What changes")
    assert all(f"`{p}`" in parts["## 📝 What changes"] for p in wanted)
    assert "GitHub reads these only from the repository" in parts["## 💡 Why"]


def test_c2_each_kind_keeps_its_own_reason(sync):
    for kind, reason in (("-org-pre-pr", "make pre-pr"), ("-org-dependabot", "GitHub reads it only"),
                         ("-org-i18n", "conflicts on a binary"), ("-org-workflow-callers", "reaches every repository only through its callers")):
        body = describe(sync, kind, {"x": "a\n"}, {"x": "b\n"}, 7)
        assert reason in sections(body)["## 💡 Why"], kind
        assert bullet(body, "x")


def test_c2_quoted_text_does_nothing_on_github(sync):
    line = bullet(describe(sync, "-org-shared-files", {"x": "a\n"}, {"x": "Closes #1 `@all` " + "y" * 300 + "\n"}, 7), "x")
    quoted = re.search(r"\+ (`[^`]*`)", line).group(1)
    assert quoted.startswith("`Closes #1 @all ") and quoted.endswith("…`") and quoted.count("`") == 2 and len(quoted) <= 123


def test_c2_a_long_list_is_cut(sync):
    wanted = {f"f{i}.txt": "x\n" for i in range(80)}
    body = describe(sync, "-org-shared-files", {}, wanted, 7)
    assert "… and 30 more files" in body and len(body) < 65536


OLD = ("## 📝 What changes\n\nAGENTS.md as DiluxOne/.github keeps them for every repository.\n\n## 💡 Why\n\n"
       "GitHub reads these only from the repository, so the organisation keeps them in step from one place.\n\n"
       "Closes #7\n\n🤖 AI-generated · scripts/sync-repos.py")


def open_pr(body=OLD, branch="chore/7-org-shared-files"):
    return {"number": 8, "body": body, "headRefName": branch, "baseRefName": "main", "files": [{"path": "AGENTS.md"}]}


def edited(calls):
    edits = [c for c in calls if c[:2] == ("pr", "edit")]
    return [c[c.index("--body") + 1] for c in edits]


def refreshes(sync, calls, pr):
    assert callable(getattr(sync, "refresh_description", None)), "sync-repos.py writes no open pull request's description again"
    return sync.refresh_description("o/r", {"headRefName": pr["headRefName"], "number": pr["number"]})


def test_c3_the_old_fixed_text_is_written_again_from_its_difference(sync, stand_in):
    pr = open_pr()
    calls = stand_in({"AGENTS.md": agents(TWO)}, {"AGENTS.md": agents(THREE)}, pr)
    assert refreshes(sync, calls, pr) is True
    bodies = edited(calls)
    assert len(bodies) == 1, calls
    body = bodies[0]
    assert "rule 3" in bullet(body, "AGENTS.md") and "A family is declared in two places" in bullet(body, "AGENTS.md")
    assert "<!-- dx:sync-description -->" in body and "Closes #7" in body.splitlines()


def test_c3_and_it_is_reviewed_again(sync, stand_in):
    """The organisation's required workflow reviews on a push, never on an
    edit alone (an edit of a head already reviewed reuses its verdict and
    leaves the description unchecked): one empty commit, through the API so
    GitHub signs it, after the edit, on the sync run's own branch."""
    pr = open_pr()
    calls = stand_in({"AGENTS.md": agents(TWO)}, {"AGENTS.md": agents(THREE)}, pr)
    refreshes(sync, calls, pr)
    edit = next(i for i, c in enumerate(calls) if c[:2] == ("pr", "edit"))
    post = next(i for i, c in enumerate(calls) if c[:4] == ("api", "-X", "POST", "repos/o/r/git/commits"))
    patch = next(i for i, c in enumerate(calls) if c[:4] == ("api", "-X", "PATCH", "repos/o/r/git/refs/heads/chore/7-org-shared-files"))
    assert edit < post < patch
    message = next(a for a in calls[post] if a.startswith("message="))
    assert len(message) - len("message=") <= 72 and message.startswith("message=chore")
    assert f"tree={'t' * 40}" in calls[post] and f"parents[]={'b' * 40}" in calls[post]


def test_c3_a_description_already_written_is_left_as_it_is(sync, stand_in):
    pr = open_pr(body="## 📝 What changes\n\n- `AGENTS.md`: x\n\n<!-- dx:sync-description -->\n\nCloses #7")
    calls = stand_in({"AGENTS.md": agents(TWO)}, {"AGENTS.md": agents(THREE)}, pr)
    assert refreshes(sync, calls, pr) is False
    assert edited(calls) == [] and not any(c[:2] == ("api", "-X") for c in calls)


def test_c3_the_issue_closed_is_the_old_body_s_else_the_branch_s(sync, stand_in):
    pr = open_pr(body="Some text.\nIt says Closes #99 in a sentence.\nCloses #12")
    calls = stand_in({"AGENTS.md": agents(TWO)}, {"AGENTS.md": agents(THREE)}, pr)
    refreshes(sync, calls, pr)
    assert "Closes #12" in edited(calls)[0].splitlines() and "Closes #99" not in edited(calls)[0]
    pr = open_pr(body="No closing line.", branch="chore/41-org-shared-files")
    calls = stand_in({"AGENTS.md": agents(TWO)}, {"AGENTS.md": agents(THREE)}, pr)
    refreshes(sync, calls, pr)
    assert "Closes #41" in edited(calls)[0].splitlines()


def test_c3_a_failed_read_edits_nothing(sync, stand_in, monkeypatch):
    pr = open_pr()
    calls = stand_in({"AGENTS.md": agents(TWO)}, {"AGENTS.md": agents(THREE)}, pr)
    real = sync.gh

    def limited(*args, **kw):
        if args[0] == "api" and "/contents/" in args[1]:
            calls.append(args)
            return Out("", 1, "HTTP 403: API rate limit exceeded")
        return real(*args, **kw)
    monkeypatch.setattr(sync, "gh", limited)
    assert refreshes(sync, calls, pr) is False
    assert edited(calls) == [] and not any(c[:2] == ("api", "-X") for c in calls)


def test_c3_a_failed_review_commit_is_made_on_the_next_run(sync, stand_in, monkeypatch):
    """The edit went through and the empty commit failed (a 5xx on the
    commit): the next run finds the description written again but no
    review commit among the pull request's commits, and makes only the
    commit; once it is there, a run does nothing."""
    pr = open_pr()
    calls = stand_in({"AGENTS.md": agents(TWO)}, {"AGENTS.md": agents(THREE)}, pr)
    real = sync.gh

    def down(*args, **kw):
        if args[:4] == ("api", "-X", "POST", "repos/o/r/git/commits"):
            calls.append(args)
            raise RuntimeError("gh api: HTTP 502")
        return real(*args, **kw)
    monkeypatch.setattr(sync, "gh", down)
    assert refreshes(sync, calls, pr) is False
    assert len(edited(calls)) == 1 and not any(c[:3] == ("api", "-X", "PATCH") for c in calls)
    pr = dict(pr, body=edited(calls)[0], commits=[{"messageHeadline": "chore: sync"}])
    calls = stand_in({"AGENTS.md": agents(TWO)}, {"AGENTS.md": agents(THREE)}, pr)
    assert refreshes(sync, calls, pr) is True
    assert edited(calls) == []
    assert any(c[:4] == ("api", "-X", "POST", "repos/o/r/git/commits") for c in calls)
    assert any(c[:4] == ("api", "-X", "PATCH", "repos/o/r/git/refs/heads/chore/7-org-shared-files") for c in calls)
    pr = dict(pr, commits=pr["commits"] + [{"messageHeadline": sync.REFRESH_COMMIT}])
    calls = stand_in({"AGENTS.md": agents(TWO)}, {"AGENTS.md": agents(THREE)}, pr)
    assert refreshes(sync, calls, pr) is False
    assert edited(calls) == [] and not any(c[:2] == ("api", "-X") for c in calls)


def test_c2_lines_that_look_like_diff_headers_are_counted(sync):
    assert callable(getattr(sync, "describe_lines", None)), "sync-repos.py says nothing of a file's lines that changed"
    said = sync.describe_lines("a\n++x\n", "---\na\n")
    assert said.startswith("1 line added and 1 removed"), said
    assert "+ `---`" in said and "− `++x`" in said, said


def test_c3_the_next_run_finds_it_and_opens_nothing_new(sync, stand_in, monkeypatch):
    pr = open_pr()
    # It holds what a run writes now (#1708: a stale one is replaced instead).
    calls = stand_in({"AGENTS.md": agents(TWO), "CLAUDE.md": "@AGENTS.md\n"}, {"AGENTS.md": agents(THREE)}, pr)
    monkeypatch.setattr(sync, "repo_kind", lambda full, default: None)
    sync.sync_files({"name": "r", "defaultBranchRef": {"name": "main"}, "visibility": "PRIVATE"}, {}, block(THREE), False)
    assert len(edited(calls)) == 1 and "rule 3" in bullet(edited(calls)[0], "AGENTS.md")
    assert not any(c[:2] in (("issue", "create"), ("pr", "create")) for c in calls)


def test_c4_a_sync_pull_request_the_review_finds_nothing_in_merges_with_no_person(sync, stand_in, monkeypatch):
    """The whole path: the issue and the description open_change writes for
    a files run, and a review that does not block and finds the description
    matches, are decided `merge` by autonomy.py sync_merge, no person asked."""
    autonomy = sync.autonomy
    sha = "0123456789abcdef0123456789abcdef01234567"
    owners, base_agents = "* @soydiloreto\n", agents(TWO)
    the_block = block(THREE) + "\n"
    wanted = {".github/CODEOWNERS": owners, "AGENTS.md": sync.with_block(base_agents, the_block)}
    calls = stand_in({"AGENTS.md": base_agents})
    monkeypatch.setattr(sync, "org_commit", lambda: (sha, None))
    sync.open_change({"name": "r"}, "main", wanted, "Keep the organisation's shared files in step", sync.prd("Shared files.", wanted),
                     "chore/{}-org-shared-files", "chore: keep the organisation's shared files in step", "",
                     "chore: keep {} in step with the organisation", mode="files")
    body = opened_body(calls)
    assert "rule 3" in bullet(body, "AGENTS.md") and "created" in bullet(body, ".github/CODEOWNERS")
    assert "<!-- dx:sync-description -->" in body
    assert ("issue", "edit", "7", "--repo", "o/r", "--add-label", "lane:org-sync") in calls
    create = next(c for c in calls if c[:2] == ("issue", "create"))
    issue = {"number": 7, "author": {"login": "dilux-bot"}, "body": create[create.index("--body") + 1], "lastEditedAt": None,
             "issueType": {"name": "Task"}, "labels": {"nodes": [{"name": "lane:org-sync"}]},
             "timelineItems": {"nodes": [{"__typename": "LabeledEvent", "label": {"name": "lane:org-sync"},
                                          "actor": {"__typename": "Bot", "login": "dilux-bot"}}]}}
    facts = {"merged": True, "repos.yml": json.dumps({"files": {".github/CODEOWNERS": owners}}), "agents-block.md": the_block, "templates": {}}
    facts["main"] = {k: facts[k] for k in ("repos.yml", "agents-block.md", "templates")}
    change = {"files": [{"status": "modified", "path": "AGENTS.md"}, {"status": "added", "path": ".github/CODEOWNERS"}],
              "head": dict(wanted), "base": {"AGENTS.md": base_agents}}
    run = {"pr": {"number": 8, "author": {"login": "dilux-bot"}, "headRefName": "chore/7-org-shared-files"},
           "change": lambda: change, "org": lambda _sha, _contents=False: facts}
    policy = autonomy.merge(autonomy.load(str(ROOT / "policy/autonomy.yml")), {})
    green = {"risk": "low", "complexity": "low", "blocking": "false", "description_ok": "true"}
    ok, why = autonomy.sync_merge(policy, issue, "o/r", "", run, green)
    assert ok is True, why
    held, why = autonomy.sync_merge(policy, issue, "o/r", "", run, dict(green, description_ok="false"))
    assert held is False and "description" in why


def test_c3_only_the_bot_s_run_writes_it_again(sync, stand_in, monkeypatch):
    """A person's run (by_git) and a dry run leave it to the daily drift run:
    a person's empty commit through the API is not signed."""
    assert callable(getattr(sync, "open_sync_pr", None)), "sync-repos.py has no step that finds the open sync pull request"
    pr = open_pr()
    for dry, person in ((True, False), (False, True)):
        calls = stand_in({"AGENTS.md": agents(TWO)}, {"AGENTS.md": agents(THREE)}, pr)
        monkeypatch.setattr(sync, "by_git", lambda env=None, person=person: person)
        assert sync.open_sync_pr("o/r", "-org-shared-files", dry)["number"] == 8
        assert edited(calls) == [] and not any(c[:2] == ("api", "-X") for c in calls)


FAMILY_BODY = ("## 📝 What changes\n\nThe `## Repo family` section of `AGENTS.md`: what this repository offers and what it needs, "
               "from its own code.\n\nBehaviour: none, the section says what the code already offers and needs\n\n## 💡 Why\n\nA maintainer accepted the organisation's families.")


def test_a_caller_s_whole_body_is_kept_as_it_was(sync, stand_in):
    """scripts/family-proposal.py passes a whole body (its own sections) and
    a branch no SYNC_KINDS names: it is used as it was, each heading once,
    with the issue it closes and the AI line."""
    calls = stand_in({"AGENTS.md": "# AGENTS.md\n"})
    sync.open_change({"name": "r"}, "main", {"AGENTS.md": "# AGENTS.md\n\n## Repo family\n\nOffers x.\n"},
                     "Declare the repository's family", "PRD.", "docs/{}-repo-family",
                     "docs: declare the repository's family", FAMILY_BODY, "docs: declare the repository's family in {}")
    body = opened_body(calls)
    assert body.count("## 📝 What changes") == 1 and body.count("## 💡 Why") == 1
    assert body.startswith(FAMILY_BODY)
    assert "as DiluxOne/.github keeps them" not in body
    assert "Closes #7" in body.splitlines()
    assert body.rstrip().endswith("🤖 AI-generated · scripts/sync-repos.py")


def test_family_proposal_still_passes_a_whole_body():
    """The fixture above is the family caller's: its body is the one
    scripts/family-proposal.py passes."""
    text = (ROOT / "scripts/family-proposal.py").read_text()
    assert json.dumps(FAMILY_BODY, ensure_ascii=False) in text and '"docs/{}-repo-family"' in text
