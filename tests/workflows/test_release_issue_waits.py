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
           "    open(os.environ['DX_CALLS'], 'a').write(json.dumps([os.path.basename(sys.argv[0])] + sys.argv[1:]) + '\\n')\n")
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
