"""#1363 C8: a public issue blocked by a private one. When its board is
written, nothing names the private repository.

depends.py names a blocker in a private repository, on a public issue,
"an issue in a private repository" (no name, number or link): in
`blockers`' `name`, next-step's `who` and `why` (which autopilot.yml's
"May it start" writes on the board, `dependency`, and in its log), the
question's key (`dependency_asked`, a hash) and its comment; waiting.py's
digest then points at the issue itself."""
import importlib.util
import json
import os
import subprocess
import sys

from steps import ROOT, step

AUTOPILOT = ROOT / "scripts" / "autopilot.py"
DEPENDS = ROOT / "scripts" / "depends.py"
SECRET = "o/hidden"


def blocked(tmp_path, reason=None, state="open"):
    blocker = {"number": 7, "state": state, "state_reason": reason, "repository_url": f"https://api.github.com/repos/{SECRET}"}
    api = {"repos/o/r": {"private": False}, f"repos/{SECRET}": {"private": True}, f"repos/{SECRET}/issues/7": blocker,
           f"repos/{SECRET}/issues/7/sub_issues?per_page=100": [],
           "repos/o/r/issues/5/dependencies/blocked_by?per_page=100": [blocker]}
    (tmp_path / "api.json").write_text(json.dumps(api), encoding="utf-8")
    env = dict(os.environ, GITHUB_REPOSITORY="o/r", NUMBER="5", DX_API_FIXTURE=str(tmp_path / "api.json"),
               RECEIPTS_FIXTURE=str(tmp_path / "receipts"))
    out = subprocess.run([sys.executable, str(AUTOPILOT), "blockers"], env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def next_step(entries):
    state = {"issue": {"state": "OPEN", "labels": ["accepted"], "blocked_by": entries}, "repo": "o/r",
             "lane": "human-issue", "may_start": [True, "ok"], "seal": "match", "spec": False, "prs": []}
    return json.loads(subprocess.run([sys.executable, str(AUTOPILOT), "next-step"], input=json.dumps(state), capture_output=True, text=True).stdout)


def test_the_board_and_the_words_name_no_private_repository(tmp_path):
    got = blocked(tmp_path)
    assert [e["name"] for e in got] == ["an issue in a private repository"]
    step_ = next_step(got)
    # What "May it start" writes on the board (`.name // .who`) and logs (`.why`).
    assert step_["who"] == "an issue in a private repository"
    assert "hidden" not in json.dumps({k: v for k, v in step_.items()})
    may = step("autopilot.yml", "May it start", job="prep")["run"]
    assert "dependency=$(jq -c '.name // .who'" in may


def test_the_question_names_no_private_repository(tmp_path):
    step_ = next_step(blocked(tmp_path, "not_planned", "closed"))
    assert step_["ask"].startswith("private:") and "hidden" not in step_["ask"]
    spec = importlib.util.spec_from_file_location("depends", DEPENDS)
    dep = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dep)
    assert "hidden" not in dep.ask_text(step_["why"], "whoever decides here")


def test_the_waiting_digest_points_at_the_issue_itself():
    spec = importlib.util.spec_from_file_location("waiting", ROOT / "scripts" / "waiting.py")
    waiting = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(waiting)
    rc = waiting._receipts()
    body = ("<!-- dx-board -->\n**The issue's board**\n\n" + rc.state_block({"dependency": "an issue in a private repository"}))
    item = {"__typename": "Issue", "number": 5, "title": "t", "url": "https://github.com/o/r/issues/5", "createdAt": "2026-10-29T08:00:00Z",
            "author": {"login": "someone"}, "repository": {"name": "r", "nameWithOwner": "o/r", "isPrivate": False},
            "labels": {"nodes": [{"name": "accepted"}]}, "assignees": {"nodes": []}, "timelineItems": {"nodes": []},
            "comments": {"totalCount": 1, "nodes": [{"author": {"login": waiting.org.BOT}, "body": body}]}}
    assert waiting.issue_blocker(item)[0] == waiting.DEPENDENCY
    w = waiting.waits_of(item, ["boss"])
    assert w["url"] == "https://github.com/o/r/issues/5"
    assert "hidden" not in json.dumps(w)
