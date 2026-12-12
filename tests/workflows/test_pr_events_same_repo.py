"""A pull request from a branch of the same repository (#1043 C2).

`issues.yml` runs on `pull_request` (no longer `pull_request_target`, which
GitHub blocks in public repositories): the claim, the board and the sweep
run for a head in the same repository, as they did, and a fork's head is
left to `issues-fork.yml` (C3). `claim.py event` reads the event as
`pull_request` and makes the same calls it made for `pull_request_target`."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

from steps import FUNCS, evaluate

ROOT = Path(__file__).resolve().parents[2]
CALLERS = (ROOT / "workflow-templates/issues.yml", ROOT / ".github/workflows/issues.yml")
PATH_RE = re.compile(r"\b((?:github|inputs|needs|vars|secrets|steps)\.[A-Za-z0-9_.*-]+)")


def load(path):
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def cond(expr):
    return re.sub(r"^\$\{\{\s*|\s*\}\}$", "", " ".join(str(expr).split()))


def holds(expr, **given):
    """EXPR on an event: GIVEN's paths (`__` for `.`), every other path ''."""
    expr = cond(expr)
    ctx = {p: "" for p in PATH_RE.findall(expr)}
    ctx.update({"true": True, "false": False})
    ctx.update({k.replace("__", "."): v for k, v in given.items()})
    FUNCS.setdefault("join", lambda seq, sep: sep.join(seq or []))
    return evaluate(expr, ctx)


def pull(head, action="opened", merged=False, base="main", user="a-person"):
    return {"github.event_name": "pull_request", "github.repository": "o/r", "github.event.action": action,
            "github.event.pull_request.head.repo.full_name": head, "github.event.pull_request.merged": merged,
            "github.event.pull_request.base.ref": base, "github.event.repository.default_branch": "main",
            "github.event.pull_request.number": 5, "github.event.pull_request.user.login": user,
            "github.event.issue.labels.*.name": []}


def run_if(job, event):
    return holds(job["if"], **{k.replace(".", "__"): v for k, v in event.items()})


def test_issues_yml_runs_on_pull_request_with_the_same_types():
    for path in CALLERS:
        doc = load(path)
        on = doc.get(True, doc.get("on"))
        assert "pull_request_target" not in on, path
        assert on["pull_request"]["types"] == ["opened", "reopened", "synchronize", "closed"], path


def test_the_claim_runs_for_a_same_repository_head_only():
    job = load(ROOT / ".github/workflows/issue-claim.yml")["jobs"]["claim"]
    for action in ("opened", "reopened", "synchronize", "closed"):
        assert run_if(job, pull("o/r", action)) is True, action
        assert run_if(job, pull("someone/r", action)) is False, action


def test_the_board_runs_for_a_same_repository_head_only():
    job = load(ROOT / ".github/workflows/waiting-update.yml")["jobs"]["update"]
    assert "pull_request_target" not in job["if"]
    for action in ("opened", "synchronize", "closed"):
        assert run_if(job, pull("o/r", action)) is True, action
        assert run_if(job, pull("someone/r", action)) is False, action


def test_the_sweep_runs_for_a_same_repository_merge_into_the_default_branch_only():
    for path in CALLERS:
        job = load(path)["jobs"]["autopilot-sweep"]
        assert run_if(job, pull("o/r", "closed", merged=True)) is True, path
        assert run_if(job, pull("someone/r", "closed", merged=True)) is False, path
        assert run_if(job, pull("o/r", "closed", merged=False)) is False, path
        assert run_if(job, pull("o/r", "closed", merged=True, base="other")) is False, path
        assert run_if(job, pull("o/r", "synchronize")) is False, path


def claim_event(tmp_path, name, action="synchronize"):
    """claim.py event on a pull request's event NAME, with a gh that records
    its calls and answers nothing: [argv of each gh call]."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    calls = tmp_path / f"calls-{name}.jsonl"
    calls.write_text("")
    gh = bin_dir / "gh"
    gh.write_text("#!/usr/bin/env bash\npython3 -c 'import json, sys; print(json.dumps(sys.argv[1:]))' \"$@\" >> \"$DX_CALLS\"\n"
                  "case \"$*\" in *closingIssuesReferences*) echo '{\"closingIssuesReferences\": []}';; esac\n")
    gh.chmod(0o755)
    event = tmp_path / "event.json"
    event.write_text(json.dumps({"action": action, "pull_request": {"number": 5, "merged": False, "user": {"login": "a-person", "type": "User"},
                                                                    "head": {"repo": {"full_name": "o/r"}}}}))
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "DX_EVENT"))}
    env.update({"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "DX_CALLS": str(calls), "GITHUB_REPOSITORY": "o/r",
                "GITHUB_EVENT_NAME": name, "GITHUB_EVENT_PATH": str(event), "GITHUB_OUTPUT": str(tmp_path / "out")})
    got = subprocess.run([sys.executable, str(ROOT / "scripts/claim.py"), "event"], env=env, capture_output=True, text=True, cwd=tmp_path)
    assert got.returncode == 0, got.stdout + got.stderr
    return [json.loads(line) for line in calls.read_text().splitlines() if line.strip()]


def test_claim_reads_a_pull_request_event_as_it_read_pull_request_target(tmp_path):
    # What on_pull_request asks GitHub for a push to a person's pull request:
    # the issues it closes, to move their claim's clock.
    want = [["pr", "view", "5", "--repo", "o/r", "--json", "closingIssuesReferences"]]
    assert claim_event(tmp_path, "pull_request") == want
    # And the old event's name reaches nothing any more.
    assert claim_event(tmp_path, "pull_request_target") == []
