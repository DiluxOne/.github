"""#1708: the daily shared-files run of scripts/sync-repos.py replaces its
own open pull request when what it holds is not what a run writes now (C1),
leaves it open when it is, from the same sources (C2), leaves a pull request
with a person's commit as it is (C3), and closes nothing when the new one
cannot be opened (C4). sync_files against a stand-in for gh."""
import base64
import importlib.util
import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TITLE = "Keep the organisation's shared files in step"
BRANCH = "chore/5-org-shared-files"
OWNERS = ".github/CODEOWNERS"
NEW = "* @o/maintainers\n"
SHA = "a" * 40
OLD_SHA = "b" * 40
BLOCK = "<!-- dx:org:start (kept in step by DiluxOne/.github) -->\nThe rules.\n<!-- dx:org:end -->\n"
CONF = {"files": {OWNERS: NEW}, "repos": {"r": {}}}
REPO = {"name": "r", "visibility": "PRIVATE", "defaultBranchRef": {"name": "main"}}


@pytest.fixture(scope="module")
def sync():
    spec = importlib.util.spec_from_file_location("sync_repos_replace", ROOT / "scripts/sync-repos.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Out:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr


def bot(login="dilux-bot[bot]", name=None):
    """A commit as GitHub's REST API lists it: LOGIN None has no account."""
    return {"author": {"login": login} if login is not None else None, "commit": {"author": {"name": name or login}}}


def stand_in(sync, monkeypatch, head, sources=SHA, commits=None, pr_create_fails=False, fail=()):
    """A repository whose default branch holds the CODEOWNERS of an older
    run, with the open pull request #6 of the sync on BRANCH holding HEAD
    ({path: text}) and closing issue #5, whose marker names SOURCES (the
    org commit; None: no marker). The calls whose first two words FAIL
    names fail. The calls gh got."""
    calls = []
    sync_mod = sync
    marker = sync_mod.autonomy.sync_marker(sync_mod.LANE, "o/r", "files", sources, head) if sources else ""
    issue_body = f"{marker}\n### Problem\n\nOld.\n"
    base = {OWNERS: "* @old\n", "AGENTS.md": sync_mod.with_block("# AGENTS.md\n", BLOCK), "CLAUDE.md": "@AGENTS.md\n"}
    view = {"number": 6, "headRefName": BRANCH, "body": "## What\n\nCloses #5\n",
            "files": [{"path": p} for p in head]}
    commits = commits if commits is not None else [bot()]

    def gh(*args, check=True, input_text=None):
        calls.append(args if input_text is None else args + ("<input>", input_text))
        if args[:2] in fail:
            if check:
                raise RuntimeError(f"gh {' '.join(args)}: HTTP 502")
            return Out("", 1, "HTTP 502")
        out = answer(args)
        if check and out.returncode != 0:
            raise RuntimeError(f"gh {' '.join(args)}: {out.stderr}")
        return out

    def answer(args):
        joined = " ".join(args)
        if args[:2] == ("pr", "list"):
            return Out(json.dumps([{"headRefName": BRANCH, "number": 6}]))
        if args[:2] == ("api", "--paginate") and args[2] == "repos/o/r/pulls/6/commits":
            # What the --jq filter gives: login and name, a tab between.
            return Out("".join(f"{(c['author'] or {}).get('login') or ''}\t{c['commit']['author']['name']}\n" for c in commits))
        if args[:2] == ("pr", "view"):
            return Out(json.dumps(view))
        if args[:2] == ("issue", "view"):
            return Out(json.dumps({"number": 5, "body": issue_body, "title": TITLE}))
        if args[:2] == ("issue", "list"):
            return Out(json.dumps([{"number": 5, "title": TITLE, "body": issue_body}]))
        if args[:2] == ("issue", "create"):
            return Out("https://github.com/o/r/issues/7\n")
        if args[:2] == ("pr", "create"):
            return Out("", 1, "HTTP 422: validation failed") if pr_create_fails else Out("https://github.com/o/r/pull/8\n")
        if args[0] == "api" and "/contents/" in joined and "Accept: application/vnd.github.raw" in args:
            path, ref = re.fullmatch(r".*?/contents/([^?]*)(?:\?ref=(.*))?", args[1]).groups()
            texts = base if ref == "main" else head
            return Out(texts[path]) if texts.get(path) is not None else Out("", 1, "gh: Not Found (HTTP 404)")
        if "/git/ref/heads/" in joined:
            return Out(json.dumps({"object": {"sha": "c" * 40}}))
        if "/contents/" in joined and "--jq" in args:
            return Out("", 1, "HTTP 404")
        return Out("{}")

    monkeypatch.setattr(sync, "gh", gh)
    monkeypatch.setattr(sync, "ORG", "o")
    monkeypatch.setattr(sync, "by_git", lambda env=None: False)
    monkeypatch.setattr(sync, "withdraw_lane", lambda full, number: None)
    monkeypatch.setattr(sync, "refresh_description", lambda full, pr: False)
    monkeypatch.setattr(sync, "org_commit", lambda: (SHA, None))
    # The sources a run writes from, at a commit: this checkout's at SHA,
    # others' at OLD_SHA, and none at a commit this checkout lacks.
    at = {SHA: {"files": CONF["files"], "agents-block.md": BLOCK},
          OLD_SHA: {"files": {OWNERS: "* @older\n"}, "agents-block.md": BLOCK}}
    monkeypatch.setattr(sync, "files_sources", lambda sha: at.get(sha), raising=False)
    return calls


def closes(calls):
    return [c for c in calls if c[:2] in (("pr", "close"), ("issue", "close"))]


def opened(calls):
    return [c for c in calls if c[:2] in (("issue", "create"), ("pr", "create"))]


def flag(call, name):
    return call[call.index(name) + 1]


def test_c1_a_stale_one_is_closed_with_its_issue_and_replaced(sync, monkeypatch, capsys):
    calls = stand_in(sync, monkeypatch, {OWNERS: "* @older\n"}, sources=OLD_SHA)
    sync.sync_files(REPO, CONF, BLOCK, False)
    made = opened(calls)
    assert [c[:2] for c in made] == [("issue", "create"), ("pr", "create")], calls
    # The issue of the same title it replaces is not reused.
    assert not any(c[:3] == ("issue", "edit", "5") for c in calls)
    # The new pull request holds what a run writes now, on the new issue's branch.
    assert flag(made[1], "--head") == "chore/7-org-shared-files"
    put = [json.loads(flag(c, "<input>")) for c in calls if c[:3] == ("api", "-X", "PUT")]
    assert [(p["branch"], base64.b64decode(p["content"]).decode()) for p in put] == [("chore/7-org-shared-files", NEW)]
    pr_close = next(c for c in closes(calls) if c[:2] == ("pr", "close"))
    issue_close = next(c for c in closes(calls) if c[:2] == ("issue", "close"))
    assert pr_close[2] == "6" and "https://github.com/o/r/pull/8" in flag(pr_close, "--comment")
    assert issue_close[2] == "5" and "https://github.com/o/r/issues/7" in flag(issue_close, "--comment")
    assert flag(issue_close, "--reason") == "not planned"
    for c in (pr_close, issue_close):
        assert flag(c, "--comment").rstrip().endswith(sync.AI_LINE)
    # Closed only once the new one exists.
    assert calls.index(pr_close) > calls.index(made[1]) and calls.index(issue_close) > calls.index(made[1])
    assert "replace" in capsys.readouterr().out


def test_c1_the_same_files_from_other_sources_are_replaced_too(sync, monkeypatch):
    calls = stand_in(sync, monkeypatch, {OWNERS: NEW}, sources=OLD_SHA)
    sync.sync_files(REPO, CONF, BLOCK, False)
    assert [c[:2] for c in opened(calls)] == [("issue", "create"), ("pr", "create")]
    assert {c[:2] for c in closes(calls)} == {("pr", "close"), ("issue", "close")}


def test_c2_sources_that_cannot_be_read_leave_it_open_and_the_run_says_so(sync, monkeypatch, capsys):
    # A failed read is no verdict: replacing on it would replace a current
    # pull request on every run.
    calls = stand_in(sync, monkeypatch, {OWNERS: NEW}, sources="d" * 40)
    sync.sync_files(REPO, CONF, BLOCK, False)
    assert not opened(calls) and not closes(calls)
    out = capsys.readouterr().out
    assert "::warning::" in out and "#6, the open pull request for the shared files, left open" in out and "could not be read" in out


def test_c1_a_dry_run_says_so_and_changes_nothing(sync, monkeypatch, capsys):
    calls = stand_in(sync, monkeypatch, {OWNERS: "* @older\n"})
    sync.sync_files(REPO, CONF, BLOCK, True)
    assert not opened(calls) and not closes(calls)
    assert "would replace #6" in capsys.readouterr().out


def test_c2_one_with_what_a_run_writes_now_from_the_same_sources_is_left_open(sync, monkeypatch, capsys):
    calls = stand_in(sync, monkeypatch, {OWNERS: NEW}, sources=SHA)
    refreshed = []
    monkeypatch.setattr(sync, "refresh_description", lambda full, pr: refreshed.append(pr["number"]) or False)
    sync.sync_files(REPO, CONF, BLOCK, False)
    assert not opened(calls) and not closes(calls)
    assert refreshed == [6]
    assert "already open, with what a run writes now; skipped" in capsys.readouterr().out


def test_c2_one_whose_issue_has_no_marker_is_judged_on_its_files(sync, monkeypatch, capsys):
    calls = stand_in(sync, monkeypatch, {OWNERS: NEW}, sources=None)
    sync.sync_files(REPO, CONF, BLOCK, True)
    assert not opened(calls) and not closes(calls)
    assert "already open, with what a run writes now; skipped" in capsys.readouterr().out


@pytest.mark.parametrize("head", [{OWNERS: "* @older\n"}, {OWNERS: NEW}])
def test_c3_one_with_a_persons_commit_is_left_as_it_is(sync, monkeypatch, capsys, head):
    calls = stand_in(sync, monkeypatch, head, sources=OLD_SHA, commits=[bot(), bot("someone")])
    refreshed = []
    monkeypatch.setattr(sync, "refresh_description", lambda full, pr: refreshed.append(pr) or False)
    sync.sync_files(REPO, CONF, BLOCK, False)
    assert not opened(calls) and not closes(calls) and not refreshed
    assert not any(c[:2] in (("pr", "edit"), ("issue", "edit")) for c in calls)
    assert "left as it is: a commit of @someone" in capsys.readouterr().out


def test_c3_dilux_bot_under_either_login_is_not_a_person(sync, monkeypatch):
    calls = stand_in(sync, monkeypatch, {OWNERS: "* @older\n"}, sources=OLD_SHA, commits=[bot("dilux-bot"), bot()])
    sync.sync_files(REPO, CONF, BLOCK, False)
    assert {c[:2] for c in closes(calls)} == {("pr", "close"), ("issue", "close")}


def test_c3_a_commit_with_no_login_is_not_dilux_bots(sync, monkeypatch, capsys):
    calls = stand_in(sync, monkeypatch, {OWNERS: "* @older\n"}, sources=OLD_SHA, commits=[bot(None, "A Person")])
    sync.sync_files(REPO, CONF, BLOCK, False)
    assert not opened(calls) and not closes(calls)
    assert "left as it is: a commit of A Person, with no GitHub login" in capsys.readouterr().out


def test_c4_when_the_new_one_cannot_be_opened_the_stale_one_stays_open(sync, monkeypatch, capsys):
    calls = stand_in(sync, monkeypatch, {OWNERS: "* @older\n"}, pr_create_fails=True)
    sync.sync_files(REPO, CONF, BLOCK, False)
    assert not closes(calls)
    out = capsys.readouterr().out
    assert "::warning::" in out and "#6 left open: the new pull request could not be opened" in out and "HTTP 422" in out


def test_c4_with_nothing_a_run_writes_now_the_stale_one_stays_open_and_the_run_says_why(sync, monkeypatch, capsys):
    calls = stand_in(sync, monkeypatch, {OWNERS: "* @older\n"})
    sync.sync_files(REPO, dict(CONF, files={OWNERS: "* @old\n"}), BLOCK, False)
    assert not closes(calls) and not opened(calls)
    out = capsys.readouterr().out
    assert "#6 left open: the new pull request could not be opened" in out and "nothing to write" in out


def test_c1_a_close_that_fails_does_not_stop_the_other_and_is_named(sync, monkeypatch, capsys):
    calls = stand_in(sync, monkeypatch, {OWNERS: "* @older\n"}, sources=OLD_SHA, fail=(("pr", "close"),))
    sync.sync_files(REPO, CONF, BLOCK, False)
    assert {c[:2] for c in closes(calls)} == {("pr", "close"), ("issue", "close")}
    out = capsys.readouterr().out
    assert "::warning::o/r: pull request #6, replaced by https://github.com/o/r/pull/8, could not be closed: HTTP 502" in out


def files_sources(sync):
    """sync-repos.py's files_sources: its absence fails an assertion, not
    an AttributeError (#845)."""
    found = getattr(sync, "files_sources", None)
    assert callable(found), "sync-repos.py has no files_sources(sha): the sources a run wrote from cannot be read"
    return found


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), "-c", "user.email=t@t", "-c", "user.name=t", *args],
                   check=True, capture_output=True, text=True)
    return subprocess.run(["git", "-C", str(cwd), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()


@pytest.fixture
def origin(tmp_path):
    """A repository of two commits, each with repos.yml and agents-block.md:
    (its path, the older commit, the newer)."""
    repo = tmp_path / "origin"
    repo.mkdir()
    git(repo, "init", "-q")
    shas = []
    for owners in ("* @older", "* @o/maintainers"):
        (repo / "repos.yml").write_text(f'files:\n  .github/CODEOWNERS: "{owners}\\n"\n')
        (repo / "agents-block.md").write_text(BLOCK)
        git(repo, "add", ".")
        shas.append(git(repo, "commit", "-q", "-m", owners))
    return repo, shas[0], shas[1]


def test_files_sources_reads_a_commit_the_checkout_has(sync, monkeypatch, origin):
    repo, older, newer = origin
    monkeypatch.setattr(sync, "CENTRAL", str(repo))
    read = files_sources(sync)
    assert read(newer) == {"files": {OWNERS: NEW}, "agents-block.md": BLOCK}
    assert read(older) == {"files": {OWNERS: "* @older\n"}, "agents-block.md": BLOCK}


def test_files_sources_fetches_an_older_commit_into_a_shallow_checkout(sync, monkeypatch, origin, tmp_path):
    # org-drift.yml's checkout holds HEAD alone.
    repo, older, newer = origin
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--depth=1", f"file://{repo}", str(clone)], check=True, capture_output=True)
    assert subprocess.run(["git", "-C", str(clone), "cat-file", "-e", f"{older}^{{commit}}"], capture_output=True).returncode != 0
    monkeypatch.setattr(sync, "CENTRAL", str(clone))
    assert files_sources(sync)(older) == {"files": {OWNERS: "* @older\n"}, "agents-block.md": BLOCK}


def test_files_sources_is_none_for_a_commit_nowhere(sync, monkeypatch, origin, tmp_path):
    repo, _older, _newer = origin
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--depth=1", f"file://{repo}", str(clone)], check=True, capture_output=True)
    monkeypatch.setattr(sync, "CENTRAL", str(clone))
    read = files_sources(sync)
    assert read("d" * 40) is None
    assert read("not a sha") is None
