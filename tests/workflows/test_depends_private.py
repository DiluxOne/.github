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


def text_names(tmp_path, exists):
    """A public issue whose author's `Depends on` names a private
    repository's issue (the review of #1394: the read token followed it,
    and the check told whether it existed)."""
    api = {"repos/o/r": {"private": False}, f"repos/{SECRET}": {"private": True},
           "repos/o/r/issues/5/dependencies/blocked_by?per_page=100": []}
    if exists:
        api.update({f"repos/{SECRET}/issues/7": {"number": 7, "state": "open"},
                    f"repos/{SECRET}/issues/7/dependencies/blocked_by?per_page=100": []})
    (tmp_path / "api.json").write_text(json.dumps(api), encoding="utf-8")
    (tmp_path / "body.md").write_text(f"### Depends on\n\n- {SECRET}#7\n", encoding="utf-8")
    env = dict(os.environ, GITHUB_REPOSITORY="o/r", NUMBER="5", DX_API_FIXTURE=str(tmp_path / "api.json"),
               RECEIPTS_FIXTURE=str(tmp_path / "receipts"), BODY=str(tmp_path / "body.md"))
    repos = subprocess.run([sys.executable, str(DEPENDS), "repos"], env=env, capture_output=True, text=True)
    check = subprocess.run([sys.executable, str(DEPENDS), "check"], env=env, capture_output=True, text=True)
    return repos, check


def test_a_public_issues_text_widens_no_token_and_tells_nothing(tmp_path):
    outs = [text_names(tmp_path, exists) for exists in (True, False)]
    for repos, check in outs:
        assert repos.returncode == 0 and repos.stdout.strip() == "", repos.stdout
        assert check.returncode == 1
        got = json.loads(check.stdout)
        assert got["link"] == [] and len(got["refused"]) == 1
        assert "hidden" not in check.stdout and "#7" not in check.stdout
    # The same answer whether the private issue exists or not: no oracle.
    assert outs[0][1].stdout == outs[1][1].stdout


def test_no_seal_names_the_private_repository(tmp_path):
    """The review of #1394: the seal lives on the public repository's
    receipts branch. A private blocker is sealed by its GitHub id, the
    guard still compares and restores it by that id, and no seal file
    holds the private repository's name."""
    blocker = {"number": 7, "id": 70007, "state": "open", "repository_url": f"https://api.github.com/repos/{SECRET}"}
    api = {"repos/o/r": {"private": False}, f"repos/{SECRET}": {"private": True}, f"repos/{SECRET}/issues/7": blocker,
           "repos/o/r/issues/5/dependencies/blocked_by?per_page=100": [blocker]}
    (tmp_path / "api.json").write_text(json.dumps(api), encoding="utf-8")
    fx = tmp_path / "deciders.json"
    fx.write_text(json.dumps({"roles": {"eve": "triage"}, "codeowners": None, "files": []}), encoding="utf-8")
    org = tmp_path / "org.yml"
    org.write_text("{}\n", encoding="utf-8")
    env = dict(os.environ, GITHUB_REPOSITORY="o/r", NUMBER="5", DX_API_FIXTURE=str(tmp_path / "api.json"),
               DX_API_CALLS=str(tmp_path / "calls.jsonl"), RECEIPTS_FIXTURE=str(tmp_path / "receipts"),
               DECIDERS_FIXTURE=str(fx), DX_ORG_YML=str(org), DX_REPOS_YML=str(org))
    live = subprocess.run([sys.executable, str(DEPENDS), "live"], env=env, capture_output=True, text=True)
    assert live.returncode == 0, live.stderr
    assert json.loads(live.stdout) == ["id:70007"]
    body = tmp_path / "body.md"
    body.write_text("### Problem\n\nx\n", encoding="utf-8")
    sealed = subprocess.run([sys.executable, str(ROOT / "scripts" / "receipts.py"), "seal-prd"],
                            env=dict(env, BLOCKED_BY=live.stdout, BODY=str(body), ISSUE_TYPE="Task"), capture_output=True, text=True)
    assert sealed.returncode == 0, sealed.stderr
    # Nothing changed: no `changed`, nothing undone.
    out = subprocess.run([sys.executable, str(AUTOPILOT), "blockers"], env=env, capture_output=True, text=True)
    assert "changed" not in [e["why"] for e in json.loads(out.stdout)]
    # eve, who does not decide here, takes it off: the guard puts it back by its id.
    api["repos/o/r/issues/5/dependencies/blocked_by?per_page=100"] = []
    api["repos/o/r/issues/5/timeline?per_page=100"] = [{"event": "blocked_by_removed", "actor": {"login": "eve"}, "blocking_issue": blocker}]
    (tmp_path / "api.json").write_text(json.dumps(api), encoding="utf-8")
    ran = subprocess.run([sys.executable, str(DEPENDS), "guard"], env=env, capture_output=True, text=True)
    assert ran.returncode == 0, ran.stderr
    calls = [json.loads(line) for line in (tmp_path / "calls.jsonl").read_text().splitlines()]
    assert ["POST", "repos/o/r/issues/5/dependencies/blocked_by", "issue_id=70007"] in calls
    assert "hidden" not in ran.stdout + ran.stderr
    for f in (tmp_path / "receipts").rglob("*.json"):
        assert "hidden" not in f.read_text(), f


def test_the_unblock_log_names_no_other_repository():
    """The review of #1394: the triage's unblock log named the repository
    of an issue that waited on this one; this run's log may be public and
    that repository private. Only the echo lines are read: the dispatch
    still carries it, to the sweep alone."""
    run = step("issue-triage.yml", "unblocked", job="unblock")["run"]
    said = [line for line in run.splitlines() if line.strip().startswith("echo ") and "another repository" in line]
    assert said and all("${d%#*}" not in line and "$d" not in line for line in said)
