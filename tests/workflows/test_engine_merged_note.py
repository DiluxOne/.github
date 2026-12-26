"""#1421 C8: when the engine's change that needed the second review merges,
the bot mentions, once, whoever accepted its issue, on the pull request:
each control it changed and each widening, and how to undo it. The note
is built by merged_note, planned by merged_note_plan from the merged
pull request, its comments (the second review's record at its head, and
the note's marker, so a re-run posts nothing) and its issue's timeline,
and posted by pull-request-engine.yml's `merged-note` job on the run of
the push to main (#1610: no secret in pull-request.yml)."""
import importlib.util
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load("autopilot_1421_c8", "autopilot.py")
SHA = "8" * 40
HEAD = "a" * 40
ASKS = ["Controls: policy/autonomy.yml", "Widens: .github/workflows/x.yml: job a gets contents: write"]


def fn(name):
    f = getattr(ap, name, None)
    assert f is not None, f"autopilot.{name} is missing"
    return f


def test_c8_the_note_names_the_accepter_what_changed_and_the_undo():
    text = fn("merged_note")(ASKS, "soydiloreto", SHA, 9)
    assert text.startswith("<!-- dx-engine-merged -->"), text
    assert "@soydiloreto" in text, text
    assert "policy/autonomy.yml" in text and "job a gets contents: write" in text, text
    assert f"git revert {SHA}" in text, text
    assert ap.AI_LINE in text


def test_c8_no_accepter_mentions_nobody():
    text = fn("merged_note")(ASKS, "", SHA, 9)
    assert "@" not in text.replace(ap.AI_LINE, ""), text


def record_comment(asked, sha=HEAD):
    rec = {"sha": sha, "blocking": False, "proves": {}, "tests": {}, "widens": [], "asked": {a: "yes" for a in asked}, "summary": ""}
    return {"user": {"login": "dilux-bot[bot]"}, "body": ap.second_comment(rec)}


PULL = {"number": 9, "merged_at": "2026-12-21T00:00:00Z", "merge_commit_sha": SHA, "user": {"login": "dilux-bot[bot]"},
        "labels": [{"name": "autopilot"}], "head": {"sha": HEAD}}
ISSUE = {"timelineItems": {"nodes": [
    {"__typename": "LabeledEvent", "label": {"name": "accepted"}, "actor": {"__typename": "User", "login": "soydiloreto"}}]}}


def plan(pulls=(PULL,), comments=None, issue=ISSUE):
    comments = [record_comment(ASKS)] if comments is None else comments
    return fn("merged_note_plan")(list(pulls), comments, issue, SHA)


def test_c8_a_merge_that_needed_the_second_review_is_told_once():
    got = plan()
    assert got and got[0] == 9 and "@soydiloreto" in got[1] and "policy/autonomy.yml" in got[1], got
    told = {"user": {"login": "dilux-bot[bot]"}, "body": got[1]}
    assert plan(comments=[record_comment(ASKS), told]) is None


def test_c8_nothing_to_tell_without_a_second_review_or_of_another_pull_request():
    assert plan(comments=[]) is None
    assert plan(comments=[record_comment(ASKS, sha="b" * 40)]) is None
    assert plan(pulls=[dict(PULL, user={"login": "someone"})]) is None
    assert plan(pulls=[dict(PULL, merge_commit_sha="c" * 40)]) is None
    forged = {"user": {"login": "someone"}, "body": record_comment(ASKS)["body"]}
    assert plan(comments=[forged]) is None


def test_c8_the_accepter_is_the_last_person_to_add_accepted():
    bot = {"__typename": "LabeledEvent", "label": {"name": "accepted"}, "actor": {"__typename": "Bot", "login": "dilux-bot"}}
    assert "@" not in plan(issue={"timelineItems": {"nodes": [bot]}})[1].replace(ap.AI_LINE, "")
    other = {"__typename": "LabeledEvent", "label": {"name": "accepted"}, "actor": {"__typename": "User", "login": "maint2"}}
    assert "@maint2" in plan(issue={"timelineItems": {"nodes": ISSUE["timelineItems"]["nodes"] + [other]}})[1]


def test_c8_the_push_to_main_posts_it():
    assert "merged-note" not in yaml.safe_load((ROOT / ".github/workflows/pull-request.yml").read_text(encoding="utf-8"))["jobs"]
    wf = yaml.safe_load((ROOT / ".github/workflows/pull-request-engine.yml").read_text(encoding="utf-8"))
    job = wf["jobs"].get("merged-note")
    assert job, "pull-request-engine.yml has no merged-note job"
    assert "workflow_run.event == 'push'" in job["if"] and "head_branch == 'main'" in job["if"] and "DiluxOne/.github" in job["if"], job["if"]
    assert "workflow_run.head_sha" in job["steps"][-1]["env"]["SHA"]
    run = " ".join(s.get("run", "") for s in job["steps"])
    assert "autopilot.py merged-note" in run, run


def run_cli(monkeypatch, pulls, comments):
    """Runs `autopilot.py merged-note` itself, with gh faked, and gives its
    exit code and the notes it posted (#1434's review: it fell through to
    the usage fallback and exited 64 after posting)."""
    posted = []

    def gh(*args, input_text=None):
        if args[:2] == ("api", f"repos/DiluxOne/.github/commits/{SHA}/pulls"):
            return ap.json.dumps(pulls)
        if args[:2] == ("pr", "comment"):
            posted.append(args)
            return ""
        raise AssertionError(f"unexpected gh {args}")

    monkeypatch.setenv("GITHUB_REPOSITORY", "DiluxOne/.github")
    monkeypatch.setenv("SHA", SHA)
    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap, "issue_comments", lambda repo, number: comments)
    monkeypatch.setattr(ap, "pr_json", lambda repo, pr, fields: {"closingIssuesReferences": [{"number": 7}]})
    monkeypatch.setattr(ap.autonomy, "read_issue", lambda repo, number: ISSUE)
    return ap.main(["merged-note"]), posted


def test_c8_the_command_exits_0_when_it_posts_the_note(monkeypatch):
    code, posted = run_cli(monkeypatch, [PULL], [record_comment(ASKS)])
    assert code == 0 and len(posted) == 1 and "@soydiloreto" in posted[0][-1], (code, posted)


def test_c8_the_command_exits_0_when_told_already(monkeypatch):
    told = {"user": {"login": "dilux-bot[bot]"}, "body": plan()[1]}
    code, posted = run_cli(monkeypatch, [PULL], [record_comment(ASKS), told])
    assert code == 0 and not posted, (code, posted)


def test_c8_the_command_exits_0_on_a_push_that_is_no_merge(monkeypatch):
    code, posted = run_cli(monkeypatch, [dict(PULL, merge_commit_sha="c" * 40)], [])
    assert code == 0 and not posted, (code, posted)
