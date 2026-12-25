"""What waits on whom (C3, #564): issues.yml (here and in the template every
repository copies) and the pull request pipelines run the update on their
events, so the view and the item's board are current within minutes; the
daily run stays as a sweep."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / ".github/workflows"


def load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def events(doc):
    # PyYAML reads the key `on` as True.
    return doc.get("on") or doc.get(True)


def test_issues_yml_runs_the_update_on_every_issue_and_pull_request_event():
    for path, uses in ((WF / "issues.yml", "./.github/workflows/waiting-update.yml"),
                       (ROOT / "workflow-templates/issues.yml", "DiluxOne/.github/.github/workflows/waiting-update.yml@v7")):
        doc = load(path)
        on = events(doc)
        assert {"issues", "issue_comment", "pull_request"} <= set(on) and "pull_request_target" not in on, path
        job = doc["jobs"]["waiting"]
        assert job["uses"] == uses and job["if"] == "github.event_name != 'schedule' && (github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository)"
        assert job["permissions"] == {"contents": "read"}
        assert job["secrets"] == {"DILUX_BOT_PRIVATE_KEY": "${{ secrets.DILUX_BOT_PRIVATE_KEY }}"}


def test_the_pull_request_pipelines_run_it_after_the_review_for_their_own_branches():
    # #1610: here it runs in pull-request-engine.yml, after its review and
    # merge decision, for a pull request its `read` accepted (never a fork's).
    job = load(WF / "pull-request-engine.yml")["jobs"]["waiting"]
    assert job["uses"] == "./.github/workflows/waiting-update.yml" and job["needs"] == ["read", "review", "auto-merge"]
    assert job["if"].startswith("always() && needs.read.outputs.go == 'true'")
    assert job["with"]["pull-request"] == "${{ needs.read.outputs.number }}"
    for name, uses in (("org-pull-request.yml", "DiluxOne/.github/.github/workflows/waiting-update.yml@v7"),):
        job = load(WF / name)["jobs"]["waiting"]
        assert job["uses"] == uses and job["needs"] == ["review", "auto-merge"], name
        assert job["if"].startswith("always() && github.event_name == 'pull_request'")
        assert "github.event.pull_request.head.repo.full_name == github.repository" in job["if"], "a fork's has no secrets: issues.yml covers it"


def test_the_update_reads_the_item_then_rewrites_the_view_and_never_runs_a_pull_requests_code():
    doc = load(WF / "waiting-update.yml")
    assert set(events(doc)) == {"workflow_call"}
    update, view = doc["jobs"]["update"], doc["jobs"]["view"]
    cond = " ".join(update["if"].split())
    for event in ("issues", "issue_comment", "pull_request"):
        assert f"github.event_name == '{event}'" in cond
    assert "pull_request_target" not in cond
    assert "github.event.pull_request.head.repo.full_name == github.repository" in cond
    assert "github.event.comment.user.type == 'Bot'" in cond, "the bot's own comments (the board, the mention) start nothing"
    assert "'run:'" in cond, "nor do the bot's run: issues, the view among them"
    assert update["concurrency"]["cancel-in-progress"] is False, "queued, so a mention is never posted twice"
    # #1004: the view keeps no group shared between items; it asks
    # waiting-digest.yml, whose runs replace each other, for the rewrite.
    assert view["needs"] == "update" and "concurrency" not in view
    runs = [s.get("run", "") for s in update["steps"]]
    assert any("waiting.py update" in r for r in runs)
    assert any("waiting-digest.yml/dispatches" in s.get("run", "") for s in view["steps"])
    text = (WF / "waiting-update.yml").read_text(encoding="utf-8")
    assert "actions/checkout" not in text, "only DiluxOne/.github's scripts, fetched by git"
    # The event's text never reaches a script but through env:.
    for job in (update, view):
        for step in job["steps"]:
            assert "github.event" not in step.get("run", "")


def test_the_daily_digest_is_the_sweep_of_the_same_view():
    steps = load(WF / "waiting-digest.yml")["jobs"]["digest"]["steps"]
    assert any(s.get("run") == "python3 scripts/waiting.py publish" for s in steps)


def test_the_board_is_written_with_a_token_for_the_items_repository_that_may_write_issues():
    # #619: an owner-wide token, minted for the whole installation, had its
    # board comment answered with HTTP 403.
    update = load(WF / "waiting-update.yml")["jobs"]["update"]
    assert update["permissions"] == {}, "the callers grant contents: read, no more"
    token = next(s for s in update["steps"] if s.get("id") == "bot")
    assert token["uses"].startswith("actions/create-github-app-token@")
    got = token["with"]
    assert "owner" not in got, "never a token for every repository of the installation"
    assert got["repositories"] == "${{ github.event.repository.name }}"
    asked = {k[len("permission-"):]: v for k, v in got.items() if k.startswith("permission-")}
    # #928 C3: actions: write, to read a failed job's log and run it again once.
    assert asked == {"issues": "write", "pull-requests": "write", "checks": "read", "contents": "read", "statuses": "read", "actions": "write",
                     "metadata": "read"}
    board = next(s for s in update["steps"] if "waiting.py update" in s.get("run", ""))
    assert board["env"]["GH_TOKEN"] == "${{ steps.bot.outputs.token }}"


def test_the_update_may_comment_on_a_pull_request():
    # #633: a comment on a pull request needs pull-requests: write; with
    # read alone every same-repository pull request failed the required
    # workflow with HTTP 403.
    doc = load(WF / "waiting-update.yml")
    token = next(s for s in doc["jobs"]["update"]["steps"] if s.get("id") == "bot")
    assert token["with"]["permission-issues"] == "write"
    assert token["with"]["permission-pull-requests"] == "write"


def test_the_view_may_read_a_private_repositorys_commits():
    # #641: the view's search reads each pull request's last commit; in a
    # private repository the commits answer HTTP 403 without contents: read.
    # #1004: waiting-digest.yml does every rewrite of the view.
    doc = load(WF / "waiting-digest.yml")
    token = next(s for s in doc["jobs"]["digest"]["steps"] if s.get("id") == "bot")
    assert token["with"]["permission-contents"] == "read"
    assert token["with"]["permission-statuses"] == "read"
