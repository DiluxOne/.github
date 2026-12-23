"""#1580: the run a continue or a start on an issue begins looks for the
issue's pull request by GitHub's link. For DiluxOne/diluxone-fm#594 GitHub
gives none, though the autopilot's own #600 is open for it: the continue
would have started the issue again, with a second pull request. The two
steps now ask autopilot.py `unlinked-pr` when GitHub lists none."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import run, step  # noqa: E402

BODY = "## What changes\n\nCloses #7. The autopilot works it here in the open.\n"
OWN = {"number": 9, "author": {"login": "app/dilux-bot"}, "labels": [{"name": "autopilot"}], "closingIssuesReferences": [], "body": BODY,
       "headRefName": "feat/7-x", "isCrossRepository": False}

# gh, as the steps read it: GitHub links no pull request to #7.
GH = r'''case "$*" in
  "pr list"*) if [ -n "${PRS_DOWN:-}" ]; then echo "gh: Bad Gateway (HTTP 502)" >&2; exit 1; fi; echo "$PRS" ;;
  *closedByPullRequestsReferences*length*) echo 0 ;;
  *closedByPullRequestsReferences*) ;;
  *'--json closingIssuesReferences --jq'*) ;;
  *isCrossRepository*) jq -c '.[0]' <<<"$PRS" ;;
  *'--json state --jq'*) echo OPEN ;;
  *'--json author'*) echo dilux-bot ;;
  *headRefName*) echo feat/7-x ;;
  *'--json labels'*) echo autopilot ;;
  *isDraft,headRefOid*) echo 'true abc' ;;
  *'--json body'*) echo '## PRD' ;;
  *review-policy.yml*) echo 'gh: Not Found (HTTP 404)' >&2; exit 1 ;;
  *autonomy.yml*) exit 1 ;;
  "api repos/o/r/issues/7"*) echo Feature ;;
esac'''


def python3(others):
    """autopilot.py's new commands for real, the rest answered."""
    return f'''case "$2" in
  unlinked-pr|closing-issue) exec "{sys.executable}" "$@" ;;
  {others}
esac'''


ENV = {"DX_BOT_APP": "dilux-bot", "DX_BOT_LOGIN": "dilux-bot[bot]", "ISSUE": "7", "PR": ""}


def outputs(tmp_path):
    return dict(line.split("=", 1) for line in (tmp_path / "output").read_text().splitlines() if "=" in line)


def what(tmp_path, prs, mode="continue", **env):
    ran = run(step("autopilot.yml", "what", job="prep"), tmp_path, env=dict(ENV, MODE=mode, PRS=json.dumps(prs), **env),
              stubs={"gh": GH, "python3": python3('next-run) printf "runs=2\\nround=1\\n" ;; continue-as) echo continue ;;')})
    assert ran.code == 0, ran.stdout + ran.stderr
    return outputs(tmp_path), ran


def may(tmp_path, prs, **env):
    ran = run(step("autopilot.yml", "may", job="prep"), tmp_path, env=dict(ENV, MODE="start", AS="start", PRS=json.dumps(prs), **env),
              stubs={"gh": GH, "sleep": "", "python3": python3('lane) echo human-issue ;; blockers) echo "[]" ;; verify-prd) echo match ;; state) echo null ;;')})
    assert ran.code == 0, ran.stdout + ran.stderr
    return outputs(tmp_path), ran


def why(ran):
    """The board's reason, as no_round hands it to autopilot.py."""
    return [c for c in ran.of("python3") if "no-round" in c]


def test_c6_a_continue_resumes_the_pull_request_github_did_not_link(tmp_path):
    out, ran = what(tmp_path, [OWN])
    assert (out["mode"], out["pr"], out["branch"]) == ("continue", "9", "feat/7-x"), ran.stdout


def test_c6_with_none_open_the_continue_starts_the_issue(tmp_path):
    assert what(tmp_path, [])[0]["mode"] == "start"


def test_c6_another_issues_pull_request_is_not_taken(tmp_path):
    other = dict(OWN, body="Closes #8.", headRefName="feat/8-y")
    assert what(tmp_path, [other])[0]["mode"] == "start"


def test_c7_a_start_finds_it_open_and_starts_nothing(tmp_path):
    out, ran = may(tmp_path, [OWN])
    assert out["go"] == "false" and why(ran), ran.stdout


def test_c7_with_none_open_the_start_goes(tmp_path):
    out, ran = may(tmp_path, [])
    assert out["go"] == "true", ran.stdout + ran.stderr


@pytest.mark.parametrize("asked", [what, may], ids=["continue", "start"])
def test_c8_a_list_that_cannot_be_read_starts_nothing(tmp_path, asked):
    out, ran = asked(tmp_path, [], PRS_DOWN="1")
    assert out["go"] == "false" and out.get("mode") != "start" and why(ran), ran.stdout


def test_c1_a_round_on_the_pull_request_finds_its_issue(tmp_path):
    out, ran = what(tmp_path, [OWN], mode="fix", ISSUE="", PR="9")
    assert out["issue"] == "7", ran.stdout + ran.stderr


def test_c8_a_list_at_its_cap_with_no_match_is_not_read(monkeypatch):
    spec = importlib.util.spec_from_file_location("autopilot_1580c", ROOT / "scripts" / "autopilot.py")
    ap = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ap)
    assert hasattr(ap, "unlinked_pr"), "no way to find a pull request GitHub did not link"
    monkeypatch.setattr(ap, "OPEN_PRS_CAP", 1)
    with pytest.raises(RuntimeError):
        ap.unlinked_pr("o/r", 7, read=lambda *a: json.dumps([dict(OWN, body="Closes #8.")]))


@pytest.mark.parametrize("numbers,taken", [((9, 12), "9"), ((12, 9), "9"), ((12,), "12")], ids=["oldest first", "newest first", "only one"])
def test_1590_a_continue_resumes_the_original_not_its_duplicate(tmp_path, numbers, taken):
    """#1590: a later one for the same issue can only be a duplicate."""
    out, ran = what(tmp_path, [dict(OWN, number=n, headRefName="feat/7-x" if n == 9 else "feat/7-x-55") for n in numbers])
    assert out["pr"] == taken, ran.stdout + ran.stderr
