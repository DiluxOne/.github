"""#1347 C2, #1363: a PRD that needs another open issue's work gets that
dependency written on the issue, by the triage's fit check: GitHub's issue
dependency (blocked by), the one place it is kept (depends.py link), and
no `dx-depends` mark any more.

The fit job's inputs give the model the other open issues; its last step
applies what scripts/prd-fit.py decides from the model's fixed answer."""
import json

from steps import run, step

WF = "issue-accepted.yml"
PRD = ("### Problem\n\nThe board does not say who owns a file.\n\n### Scope\n\n- Show each file's owner on the board.\n\n"
       "### Out of scope\n\nNothing.\n\n### Acceptance criteria\n\n"
       "C1: Given a file with an owner recorded by #7's ownership data, when the board is built, then it shows that owner.\n\n"
       "### Criticality\n\nNormal\n")
ISSUES = [{"number": 7, "title": "Record who owns each file", "body": "An ownership file."},
          {"number": 5, "title": "This issue", "body": ""}]
ANSWER = {"enough": True, "gaps": [], "dependencies": [{"number": 7, "why": "it records the owners C1 reads"},
                                                         {"number": 42, "why": "not an open issue"}]}

GH = r"""
case "$*" in
  *dx-g1*) ;;
  "api repos/o/r/issues/5 --jq .body // \"\"") cat "$DX_BODY" ;;
  "api repos/o/r/issues/7 --jq .id") echo 70007 ;;
  *"issues?state=open"*) cat "$DX_ISSUES" ;;
  *"/comments"*) echo "[]" ;;
esac
"""


def files(tmp_path):
    body, issues = tmp_path / "body.md", tmp_path / "issues.json"
    body.write_text(PRD, encoding="utf-8")
    # What GitHub's list gives, after the step's own --jq: one page.
    issues.write_text(json.dumps([{"number": i["number"], "title": i["title"], "body": i["body"]} for i in ISSUES]), encoding="utf-8")
    return {"DX_BODY": str(body), "DX_ISSUES": str(issues)}


def test_the_model_is_given_the_other_open_issues(tmp_path):
    s = step(WF, "inputs", job="fit")
    ran = run(s, tmp_path, stubs={"gh": GH}, env={"GH_TOKEN": "t", "NUMBER": "5", "DX_BOT_APP": "dilux-bot", **files(tmp_path)})
    assert ran.code == 0, ran.stdout + ran.stderr
    prompt = ran.output.get("prompt", "")
    assert '"number": 7' in prompt and "Record who owns each file" in prompt
    assert '"number": 5' not in prompt, "the issue is not its own dependency"


def test_the_dependency_is_written_on_the_issue(tmp_path):
    s = step(WF, "apply", job="fit")
    env = files(tmp_path)
    temp = tmp_path / "temp"
    temp.mkdir(parents=True, exist_ok=True)
    (temp / "issues.json").write_text(json.dumps(ISSUES), encoding="utf-8")
    issue = {"number": 7, "id": 70007, "state": "open", "repository_url": "https://api.github.com/repos/o/r"}
    api = tmp_path / "api.json"
    api.write_text(json.dumps({"repos/o/r": {"private": False}, "repos/o/r/issues/7": issue, "repos/o/r/issues/5": {"number": 5},
                               "repos/o/r/issues/5/dependencies/blocked_by?per_page=100": [],
                               "repos/o/r/issues/7/dependencies/blocked_by?per_page=100": []}), encoding="utf-8")
    ran = run(s, tmp_path, stubs={"gh": GH}, env={
        "GH_TOKEN": "t", "NUMBER": "5", "OUT": json.dumps(ANSWER), "RUN_URL": "https://github.com/o/r/actions/runs/100",
        "DX_BOT_APP": "dilux-bot", "GITHUB_REPOSITORY": "o/r", "DX_API_FIXTURE": str(api), "DX_API_CALLS": str(tmp_path / "api.jsonl"), **env})
    assert ran.code == 0, ran.stdout + ran.stderr
    calls = ran.of("gh")
    api_calls = [json.loads(line) for line in (tmp_path / "api.jsonl").read_text().splitlines()]
    assert ["POST", "repos/o/r/issues/5/dependencies/blocked_by", "issue_id=70007"] in api_calls, api_calls
    # An issue the model was not given is never linked.
    assert not any("repos/o/r/issues/42" in " ".join(c) for c in calls + api_calls), calls
    comment = next(c[c.index("--body") + 1] for c in calls if c[:2] == ["issue", "comment"])
    assert "<!-- dx-depends:" not in comment
    assert "#7: it records the owners C1 reads" in comment
    # Enough otherwise: it waits for a maintainer, its dependency said.
    added = [c[c.index("--add-label") + 1] for c in calls if "--add-label" in c]
    assert added == ["awaiting-acceptance"], calls


def test_the_acceptance_carries_no_dependency_mark(tmp_path):
    """#1363: the G1 comment the acceptance rewrites carries no
    `dx-depends` mark: the relation is GitHub's alone."""
    fx, org = tmp_path / "deciders.json", tmp_path / "org.yml"
    fx.write_text(json.dumps({"roles": {}, "codeowners": None, "files": []}), encoding="utf-8")
    org.write_text("{}\n", encoding="utf-8")
    gh = r"""
case "$*" in
  *graphql*) echo "2026-01-01T00:00:00Z" ;;
  *dx-g1*) echo 99 ;;
  "api repos/o/r/issues/comments/99 --jq .body") printf '<!-- dx-g1 -->\n<!-- dx-fit: %064d -->\n<!-- dx-depends: #7 -->\nold\n' 0 ;;
  *"/comments"*) echo "[]" ;;
esac
"""
    ran = run(step(WF, "check", job="ready"), tmp_path, stubs={"gh": gh}, env={
        "GH_TOKEN": "t", "BODY": PRD, "NUMBER": "5", "LABEL": "accepted", "ACTION": "labeled", "SENDER": "boss", "AUTHOR": "alice",
        "DX_BOT_APP": "dilux-bot", "DECIDERS_FIXTURE": str(fx), "DX_ORG_YML": str(org), "DX_REPOS_YML": str(org)})
    assert ran.code == 0, ran.stdout + ran.stderr
    patched = next(c for c in ran.of("gh") if c[:3] == ["api", "-X", "PATCH"])
    text = patched[patched.index("-f") + 1]
    assert text.startswith("body=<!-- dx-g1 -->\n**Issue ready (G1):**"), text
    assert "dx-depends" not in text
