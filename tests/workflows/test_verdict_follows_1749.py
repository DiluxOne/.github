"""#1749: what follows the verdict of this repository's pull requests.

When `Merge verdict` refuses with "accept asked: …", the issue is told once
(C1), and a person's `accepted` decides it again at that head (C2), never a
bot's (C3). When the verdict passes at a head the engine's own rule had
stopped, `needs-human` comes off and the merge is decided again (C4), and
any other `needs-human` stays (C5). Whatever writes runs outside the job
that holds dilux-gate's key (C6).

The workflows are read with yaml.safe_load; the script's commands run with
GitHub replaced by fixtures, never against GitHub."""
import importlib.util
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
REPO = "DiluxOne/.github"
HEAD = "a" * 40
ASKED = "accept asked: Widens: policy/autonomy.yml: lanes.platform.merge.max-risk raised: only an issue a person accepted carries it; add `accepted` to its issue if it is wanted"


def load():
    spec = importlib.util.spec_from_file_location("autopilot_1749", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load()


def workflow(name):
    return yaml.safe_load((ROOT / ".github/workflows" / name).read_text(encoding="utf-8"))


def steps_text(job):
    return yaml.safe_dump(job.get("steps") or [])


class Fake:
    """GitHub as the commands see it: gh's calls recorded, answered by
    ANSWER(args) or ""."""

    def __init__(self, answer=None):
        self.calls = []
        self.answer = answer or (lambda args: "")

    def __call__(self, *args, input_text=None):
        self.calls.append(list(args))
        return self.answer(list(args))


def follow(monkeypatch, conclusion, summary, comments, pr_info=None):
    fake = Fake()
    monkeypatch.setattr(ap, "gh", fake)
    info = pr_info or {"author": {"login": ap.BOT}, "labels": [{"name": "autopilot"}],
                       "closingIssuesReferences": [{"number": 7}]}
    monkeypatch.setattr(ap, "pr_json", lambda repo, pr, fields: info)
    monkeypatch.setattr(ap, "issue_comments", lambda repo, n: comments)
    unstops = []
    monkeypatch.setattr(ap, "verdict_unstop", lambda repo, pr, head: unstops.append((repo, pr, head)) or False, raising=False)
    for k, v in {"GITHUB_REPOSITORY": REPO, "PR": "9", "HEAD": HEAD, "CONCLUSION": conclusion, "SUMMARY": summary}.items():
        monkeypatch.setenv(k, v)
    code = ap.main(["verdict-follow"])
    return code, fake.calls, unstops


def comments_of(calls):
    return [c for c in calls if c[:2] == ["issue", "comment"]]


# C1 ------------------------------------------------------------------------

def test_c1_an_accept_asked_verdict_tells_its_issue_once(monkeypatch):
    code, calls, unstops = follow(monkeypatch, "failure", ASKED, [])
    written = comments_of(calls)
    assert code == 0 and len(written) == 1, calls
    body = written[0][written[0].index("--body") + 1]
    assert written[0][2] == "7" and body.startswith(ap.ACCEPT_ASK_MARK), written
    assert f"https://github.com/{REPO}/issues/7" in body and "`accepted`" in body and "max-risk" in body, body
    assert body == ap.accept_ask_text(ASKED, REPO, 7, "9"), "the text accept-ask writes"
    assert unstops == [], "a failed verdict takes no label off"


def test_c1_a_second_run_at_the_same_head_writes_none(monkeypatch):
    done = [{"user": {"login": ap.BOT}, "body": ap.accept_ask_text(ASKED, REPO, 7, "9")}]
    code, calls, _ = follow(monkeypatch, "failure", ASKED, done)
    assert code == 0 and comments_of(calls) == [], calls


def test_c1_a_persons_comment_with_the_mark_does_not_count(monkeypatch):
    theirs = [{"user": {"login": "someone"}, "body": ap.ACCEPT_ASK_MARK}]
    _, calls, _ = follow(monkeypatch, "failure", ASKED, theirs)
    assert len(comments_of(calls)) == 1, calls


def test_c1_only_an_accept_asked_failure_and_only_the_bots_autopilot_pull_request(monkeypatch):
    _, calls, _ = follow(monkeypatch, "failure", "Gates failed: Tests", [])
    assert comments_of(calls) == [], calls
    theirs = {"author": {"login": "someone"}, "labels": [{"name": "autopilot"}], "closingIssuesReferences": [{"number": 7}]}
    _, calls, _ = follow(monkeypatch, "failure", ASKED, [], theirs)
    assert comments_of(calls) == [], calls


def test_c1_accept_ask_and_verdict_follow_share_one_function(monkeypatch):
    assert callable(getattr(ap, "accept_ask_apply", None)), "autopilot.accept_ask_apply is missing"
    fake = Fake()
    monkeypatch.setattr(ap, "gh", fake)
    monkeypatch.setattr(ap, "pr_json", lambda repo, pr, fields: {"author": {"login": ap.BOT}, "labels": [{"name": "autopilot"}],
                                                                  "closingIssuesReferences": [{"number": 7}]})
    monkeypatch.setattr(ap, "issue_comments", lambda repo, n: [])
    for k, v in {"GITHUB_REPOSITORY": REPO, "PR": "9", "WHY": ASKED}.items():
        monkeypatch.setenv(k, v)
    assert ap.main(["accept-ask"]) == 0
    assert len(comments_of(fake.calls)) == 1, fake.calls


def test_c1_the_follow_job_runs_after_the_verdict_with_the_text_through_env():
    jobs = workflow("merge-verdict.yml")["jobs"]
    verdict = jobs["verdict"]
    for out in ("pr", "issue", "head", "conclusion", "summary"):
        assert out in (verdict.get("outputs") or {}), f"the verdict job has no output {out}"
    follow_job = jobs.get("follow")
    assert follow_job, "merge-verdict.yml has no job `follow`"
    assert follow_job.get("needs") in ("verdict", ["verdict"]), follow_job.get("needs")
    steps = [s for s in follow_job.get("steps") or [] if "verdict-follow" in str(s.get("run") or "")]
    assert len(steps) == 1, "follow runs autopilot.py verdict-follow"
    assert "${{" not in steps[0]["run"], "the verdict's text reaches the script only through env"
    env = steps[0].get("env") or {}
    assert "needs.verdict.outputs.summary" in str(env.get("SUMMARY")), env
    assert "needs.verdict.outputs.conclusion" in str(env.get("CONCLUSION")), env
