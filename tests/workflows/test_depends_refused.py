"""#1363 C6: a circle, or a blocker that does not exist. When the issue is
checked, it cannot be accepted and the reason names the issues.

`depends.py check` reads the issue's `Depends on` and its relation, walks
the graph (up to 50 issues) and refuses; the fit check of
issue-accepted.yml then makes the issue `incomplete` instead of
`awaiting-acceptance`, the reason in its G1 comment, with no fit mark."""
import json
import os
import subprocess
import sys

from steps import ROOT, run, step

DEPENDS = ROOT / "scripts" / "depends.py"
PRD = ("### Depends on\n\n- {deps}\n\n### Problem\n\nThe board does not say who owns a file.\n\n### Scope\n\n- Show each file's owner.\n\n"
       "### Out of scope\n\nNothing.\n\n### Acceptance criteria\n\n"
       "C1: Given a file with an owner, when the board is built, then it shows that owner.\n\n### Criticality\n\nNormal\n")


def issue(repo, n):
    return {"number": n, "id": n, "state": "open", "repository_url": f"https://api.github.com/repos/{repo}"}


def api(tmp_path):
    fx = {"repos/o/r": {"private": False}, "repos/o/x": {"private": False},
          "repos/o/r/issues/3": issue("o/r", 3), "repos/o/x/issues/4": issue("o/x", 4),
          "repos/o/r/issues/3/dependencies/blocked_by?per_page=100": [],
          # o/x#4 is blocked by o/r#3: #3 depending on it closes a circle.
          "repos/o/x/issues/4/dependencies/blocked_by?per_page=100": [issue("o/r", 3)]}
    path = tmp_path / "api.json"
    path.write_text(json.dumps(fx), encoding="utf-8")
    return path


def check(tmp_path, deps):
    body = tmp_path / "body.md"
    body.write_text(PRD.format(deps=deps), encoding="utf-8")
    env = dict(os.environ, GITHUB_REPOSITORY="o/r", NUMBER="3", BODY=str(body), DX_API_FIXTURE=str(api(tmp_path)))
    out = subprocess.run([sys.executable, str(DEPENDS), "check"], env=env, capture_output=True, text=True)
    return out.returncode, json.loads(out.stdout)


def test_a_circle_is_refused_naming_its_issues(tmp_path):
    code, got = check(tmp_path, "o/x#4")
    assert code == 1
    assert got["refused"] == ["a circle: #3 → o/x#4 → #3"]


def test_a_blocker_that_does_not_exist_is_refused(tmp_path):
    code, got = check(tmp_path, "#9")
    assert code == 1
    assert got["refused"] == ["#9 does not exist or cannot be read"]


def test_itself_is_refused(tmp_path):
    code, got = check(tmp_path, "#3")
    assert (code, got["refused"]) == (1, ["#3 is blocked by itself"])


GH = r"""
case "$*" in
  *dx-g1*) ;;
  *"/comments"*) echo "[]" ;;
esac
"""


def test_the_fit_check_makes_it_incomplete(tmp_path):
    body = tmp_path / "body.md"
    body.write_text(PRD.format(deps="o/x#4"), encoding="utf-8")
    temp = tmp_path / "temp"
    temp.mkdir(parents=True, exist_ok=True)
    (temp / "body.md").write_text(PRD.format(deps="o/x#4"), encoding="utf-8")
    (temp / "issues.json").write_text("[]", encoding="utf-8")
    out = json.dumps({"enough": True, "gaps": [], "dependencies": []})
    ran = run(step("issue-accepted.yml", "apply", job="fit"), tmp_path, stubs={"gh": GH}, env={
        "GH_TOKEN": "t", "NUMBER": "3", "OUT": out, "RUN_URL": "https://github.com/o/r/actions/runs/1", "DX_BOT_APP": "dilux-bot",
        "GITHUB_REPOSITORY": "o/r", "DX_API_FIXTURE": str(api(tmp_path))})
    assert ran.code == 0, ran.stdout + ran.stderr
    calls = ran.of("gh")
    added = [c[c.index("--add-label") + 1] for c in calls if "--add-label" in c]
    assert added == ["incomplete"], calls
    comment = next(c[c.index("--body") + 1] for c in calls if c[:2] == ["issue", "comment"])
    assert "a circle: #3 → o/x#4 → #3" in comment
    assert "dx-fit:" not in comment, "a refused relation is checked again on the next edit"
