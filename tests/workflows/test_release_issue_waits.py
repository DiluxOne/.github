"""#1442: an accepted release issue waits for what it depends on.

A release issue a person accepts opens no release pull request while an
issue that blocks it (GitHub's "blocked by", scripts/depends.py) is not
done, or while another issue of its milestone is open: `release-issue.py
waits` lists them, the `release` job of issue-accepted.yml writes
`release_wait` and `dependency` on its board and names each blocker by its
full URL in its `dx-release` comment, and ends. The hourly sweep's "Start a
waiting release" starts it once nothing is left (`autopilot:continue`,
added by dilux-bot), and the job then takes the person who accepted it from
the issue's timeline, never from the event's sender."""
import json
import os
import subprocess
import sys

from steps import ROOT, evaluate, run, step, workflow

RELEASE_ISSUE = ROOT / "scripts" / "release-issue.py"
HOME = "o/r"


def issue(number, state="open", reason=None, labels=(), milestone=None):
    return {"number": number, "id": 1000 + number, "state": state, "state_reason": reason,
            "labels": [{"name": l} for l in labels], "milestone": milestone,
            "repository_url": f"https://api.github.com/repos/{HOME}"}


def api(blocked_by=(), milestone=None, on_milestone=()):
    """DX_API_FIXTURE for release issue #5 of o/r."""
    me = issue(5, labels=("lane:release", "accepted"), milestone=milestone)
    fx = {f"repos/{HOME}": {"private": False}, f"repos/{HOME}/issues/5": me,
          f"repos/{HOME}/issues/5/dependencies/blocked_by?per_page=100": list(blocked_by)}
    for b in blocked_by:
        fx[f"repos/{HOME}/issues/{b['number']}"] = b
        fx[f"closing {HOME}#{b['number']}"] = []
        fx[f"repos/{HOME}/issues/{b['number']}/sub_issues?per_page=100"] = []
    if milestone:
        fx[f"repos/{HOME}/issues?milestone={milestone['number']}&state=open&per_page=100"] = [me] + [
            i for i in on_milestone if i["state"] == "open"]
    return fx


def waits(tmp_path, fx):
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "api.json"
    path.write_text(json.dumps(fx), encoding="utf-8")
    env = dict(os.environ, GITHUB_REPOSITORY=HOME, NUMBER="5", DX_API_FIXTURE=str(path),
               RECEIPTS_FIXTURE=str(tmp_path / "receipts"))
    out = subprocess.run([sys.executable, str(RELEASE_ISSUE), "waits"], env=env, capture_output=True, text=True)
    return out


def words(entries):
    env = dict(os.environ, GITHUB_REPOSITORY=HOME, WAITS=json.dumps(entries))
    out = subprocess.run([sys.executable, str(RELEASE_ISSUE), "wait-words"], env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return out.stdout


# --- C1 ---------------------------------------------------------------------

def test_c1_two_open_blockers_are_both_waited_for_and_named(tmp_path):
    out = waits(tmp_path, api(blocked_by=[issue(3), issue(4)]))
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout)
    assert [(e["ref"], e["why"]) for e in got] == [(f"{HOME}#3", "open"), (f"{HOME}#4", "open")]
    said = words(got)
    assert "https://github.com/o/r/issues/3" in said and "https://github.com/o/r/issues/4" in said


def test_c1_a_read_that_fails_waits(tmp_path):
    fx = api(blocked_by=[issue(3)])
    del fx[f"repos/{HOME}/issues/5/dependencies/blocked_by?per_page=100"]
    assert waits(tmp_path, fx).returncode == 2


def _central(tmp_path):
    """A `.dx-central` whose scripts are this repository's, but receipts.py
    and next-version.py, which record their calls."""
    scripts = tmp_path / "work" / ".dx-central" / "scripts"
    scripts.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(tmp_path / "work")], check=True)
    for f in (ROOT / "scripts").iterdir():
        if f.name not in ("receipts.py", "next-version.py"):
            (scripts / f.name).symlink_to(f)
    for p in ("policy", "kinds", "org.yml"):
        if (ROOT / p).exists():
            (tmp_path / "work" / ".dx-central" / p).symlink_to(ROOT / p)
    rec = ("import json, os, sys\n"
           "def sealed_depends(repo, number):\n    return None\n"
           "if __name__ == '__main__':\n"
           "    open(os.environ['DX_CALLS'], 'a').write(json.dumps([os.path.basename(sys.argv[0])] + sys.argv[1:]) + '\\n')\n"
           "    if sys.argv[1:3] == ['state', 'get']:\n        print(os.environ.get('BOARD_FIXTURE') or '{}')\n")
    (scripts / "receipts.py").write_text(rec, encoding="utf-8")
    nxt = rec + "    print(os.environ.get('NEXT_FIXTURE') or '{}')\n"
    (scripts / "next-version.py").write_text(nxt, encoding="utf-8")


GH = """case "$*" in
  *collaborators/*/permission*) echo admin ;;
  *"/comments"*) echo "" ;;
  *"pr create"*) echo "https://github.com/o/r/pull/77" ;;
  *) echo "" ;;
esac"""


def release_step():
    return step("issue-accepted.yml", "Open it, or say why not", job="release")


def test_c1_the_release_job_waits_before_its_plan_and_opens_nothing(tmp_path):
    text = release_step()["run"]
    assert "release-issue.py waits" in text
    assert text.index("release-issue.py waits") < text.index("release-issue.py plan >")
    _central(tmp_path)
    fx = tmp_path / "api.json"
    fx.write_text(json.dumps(api(blocked_by=[issue(3), issue(4)])), encoding="utf-8")
    ran = run(release_step(), tmp_path, central=False, stubs={"gh": GH},
              env={"NUMBER": "5", "TITLE": "Release 1.2.0", "BASE": "main", "DX_AUTOPILOT": "", "SENDER": "boss",
                   "PLANNED": "false", "CONTINUED": "false", "LABEL": "accepted", "DX_API_FIXTURE": str(fx),
                   "DX_BOT_APP": "dilux-bot", "DX_BOT_LOGIN": "dilux-bot[bot]"})
    assert ran.code == 0, ran.stdout + ran.stderr
    gh = ran.of("gh")
    assert not [c for c in gh if c[:2] == ["pr", "create"]]
    sets = [c for c in ran.of("receipts.py") if c[:2] == ["state", "set"]]
    assert sets, ran.calls
    keys = {p.split("=", 1)[0]: p.split("=", 1)[1] for c in sets for p in c[2:]}
    assert json.loads(keys["release_wait"]) == [f"{HOME}#3", f"{HOME}#4"]
    assert json.loads(keys["dependency"]) == "#3"
    said = " ".join(" ".join(c) for c in gh if "body" in " ".join(c) or "comment" in c)
    assert "https://github.com/o/r/issues/3" in said and "https://github.com/o/r/issues/4" in said
    # Nothing past the wait: no version is computed for it.
    assert not [c for c in ran.of("receipts.py") if c[:1] != ["state"]]
    assert "next-version.py" not in json.dumps(ran.calls)


# --- C2 ---------------------------------------------------------------------

def test_c2_blockers_closed_as_completed_leave_nothing_to_wait_for(tmp_path):
    done = [issue(3, state="closed", reason="completed"), issue(4, state="closed", reason="completed")]
    out = waits(tmp_path, api(blocked_by=done))
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == []


SWEEP_GH = """case "$*" in
  *"issue list"*) echo '[{"number": 5}]' ;;
  *) echo "" ;;
esac"""


def test_c2_the_sweep_starts_a_waiting_release_as_the_bot(tmp_path):
    s = step("autopilot-sweep.yml", "Start a waiting release")
    _central(tmp_path)
    fx = tmp_path / "api.json"
    fx.write_text(json.dumps(api(blocked_by=[issue(3, state="closed", reason="completed")])), encoding="utf-8")
    ran = run(s, tmp_path, central=False, stubs={"gh": SWEEP_GH},
              env={"REPO": HOME, "DX_API_FIXTURE": str(fx), "BOARD_FIXTURE": json.dumps({"release_wait": [f"{HOME}#3"], "dependency": "#3"})})
    assert ran.code == 0, ran.stdout + ran.stderr
    gh = ran.of("gh")
    listed = [c for c in gh if c[:2] == ["issue", "list"]]
    assert listed and "lane:release" in listed[0] and "accepted" in listed[0]
    assert ["issue", "edit", "5", "--repo", HOME, "--add-label", "autopilot:continue"] in gh
    sets = [c for c in ran.of("receipts.py") if c[:2] == ["state", "set"]]
    assert sets and "release_wait=" in sets[0] and "dependency=" in sets[0]


def test_c2_the_sweep_leaves_one_that_still_waits_or_never_waited(tmp_path):
    s = step("autopilot-sweep.yml", "Start a waiting release")
    _central(tmp_path / "a")
    fx = tmp_path / "api.json"
    fx.write_text(json.dumps(api(blocked_by=[issue(3)])), encoding="utf-8")
    ran = run(s, tmp_path / "a", central=False, stubs={"gh": SWEEP_GH},
              env={"REPO": HOME, "DX_API_FIXTURE": str(fx), "BOARD_FIXTURE": json.dumps({"release_wait": [f"{HOME}#3"]})})
    assert ran.code == 0, ran.stdout + ran.stderr
    assert not [c for c in ran.of("gh") if "--add-label" in c]
    _central(tmp_path / "b")
    ran = run(s, tmp_path / "b", central=False, stubs={"gh": SWEEP_GH},
              env={"REPO": HOME, "DX_API_FIXTURE": str(fx), "BOARD_FIXTURE": "{}"})
    assert ran.code == 0, ran.stdout + ran.stderr
    assert not [c for c in ran.of("gh") if "--add-label" in c]
    assert "release-issue.py waits" in s["run"]


def _event(label, sender, sender_type, labels):
    return {"github.event_name": "issues", "github.event.action": "labeled", "github.event.label.name": label,
            "github.event.sender.login": sender, "github.event.sender.type": sender_type,
            "github.event.issue.labels.*.name": list(labels), "github.event.issue.user.login": "boss",
            "github.event.issue.milestone": None, "null": None, "inputs.label": "accepted",
            "vars.DX_BOT_LOGIN": "dilux-bot[bot]"}


def test_c2_the_release_job_takes_the_bots_continue_on_an_accepted_release_issue():
    cond = workflow("issue-accepted.yml")["jobs"]["release"]["if"]
    both = ("lane:release", "accepted", "autopilot:continue")
    assert evaluate(cond, _event("autopilot:continue", "dilux-bot[bot]", "Bot", both))
    assert not evaluate(cond, _event("autopilot:continue", "eve", "User", both))
    assert not evaluate(cond, _event("autopilot:continue", "dilux-bot[bot]", "Bot", ("lane:release", "autopilot:continue")))
    assert not evaluate(cond, _event("autopilot:continue", "dilux-bot[bot]", "Bot", ("accepted", "autopilot:continue")))
    assert evaluate(cond, _event("accepted", "boss", "User", ("lane:release", "accepted")))


def _issues(actor_type, login="boss"):
    ev = [{"__typename": "LabeledEvent", "createdAt": "2026-10-02T10:00:00Z", "label": {"name": "accepted"},
           "actor": {"__typename": actor_type, "login": login}}]
    node = {"number": 5, "title": "Release 1.2.0", "state": "OPEN", "stateReason": None,
            "labels": {"nodes": [{"name": "lane:release"}, {"name": "accepted"}, {"name": "autopilot:continue"}]},
            "timelineItems": {"nodes": ev}}
    return {"data": {"repository": {"issues": {"nodes": [node]}}}}


def _continued(tmp_path, answer):
    _central(tmp_path)
    fx = tmp_path / "api.json"
    fx.write_text(json.dumps(api(blocked_by=[issue(3)])), encoding="utf-8")
    issues = tmp_path / "issues.json"
    issues.write_text(json.dumps(answer), encoding="utf-8")
    return run(release_step(), tmp_path, central=False, stubs={"gh": GH},
               env={"NUMBER": "5", "TITLE": "Release 1.2.0", "BASE": "main", "DX_AUTOPILOT": "", "SENDER": "dilux-bot[bot]",
                    "PLANNED": "false", "CONTINUED": "true", "LABEL": "accepted", "DX_API_FIXTURE": str(fx),
                    "RELEASE_ISSUES_JSON": str(issues), "DX_BOT_APP": "dilux-bot", "DX_BOT_LOGIN": "dilux-bot[bot]"})


def test_c2_on_the_bots_continue_who_is_the_person_who_accepted_it(tmp_path):
    ran = _continued(tmp_path, _issues("User"))
    assert ran.code == 0, ran.stdout + ran.stderr
    gh = ran.of("gh")
    assert ["issue", "edit", "5", "--repo", "o/r", "--remove-label", "autopilot:continue"] in gh
    roles = [c for c in gh if any("/permission" in a for a in c)]
    assert roles and all("collaborators/boss/permission" in " ".join(c) for c in roles)
    assert not [c for c in gh if "dilux-bot" in " ".join(c) and "/permission" in " ".join(c)]


def test_c2_a_bots_acceptance_starts_nothing_on_the_continue(tmp_path):
    ran = _continued(tmp_path, _issues("Bot", "dilux-bot"))
    assert ran.code == 0, ran.stdout + ran.stderr
    gh = ran.of("gh")
    assert not [c for c in gh if any("/permission" in a for a in c)]
    assert not [c for c in gh if c[:2] == ["pr", "create"]]
    assert "release-issue.py waits" not in json.dumps(ran.calls)


# --- C4 ---------------------------------------------------------------------

def test_c4_a_release_issue_on_a_milestone_waits_for_its_open_issues(tmp_path):
    ms = {"number": 2, "title": "1.3.0"}
    others = [issue(6, milestone=ms), issue(7, state="closed", reason="completed", milestone=ms),
              issue(8, labels=("lane:release",), milestone=ms)]
    out = waits(tmp_path, api(milestone=ms, on_milestone=others))
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout)
    assert [(e["ref"], e["why"]) for e in got] == [(f"{HOME}#6", "milestone")]
    assert "https://github.com/o/r/issues/6" in words(got)


def test_c4_its_blockers_and_its_milestone_together_once_each(tmp_path):
    ms = {"number": 2, "title": "1.3.0"}
    out = waits(tmp_path, api(blocked_by=[issue(6, milestone=ms)], milestone=ms, on_milestone=[issue(6, milestone=ms)]))
    assert out.returncode == 0, out.stderr
    assert [e["ref"] for e in json.loads(out.stdout)] == [f"{HOME}#6"]


def test_c4_a_milestone_that_cannot_be_read_waits(tmp_path):
    ms = {"number": 2, "title": "1.3.0"}
    fx = api(milestone=ms, on_milestone=[issue(6, milestone=ms)])
    del fx[f"repos/{HOME}/issues?milestone=2&state=open&per_page=100"]
    assert waits(tmp_path, fx).returncode == 2
