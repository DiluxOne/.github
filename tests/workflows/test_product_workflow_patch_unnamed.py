"""#1544 C6: a workflow patch that adds a permission the accepted issue
does not ask for is refused, as today (#1304 C2): nothing is pushed, the
widening goes on the board with a fix round, and nobody is called. Being
named is all or nothing: a patch with one line the PRD does not name is
refused whole, and a PRD that names the permission somewhere other than
its Scope or Acceptance criteria names nothing."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "workflows"))
from accepted_fx import seal  # noqa: E402
from test_autopilot_workflow_widening import WRITE, Round, board  # noqa: E402

PRD = """### Problem

The nightly build is slow.

### Scope

- The nightly job runs its build in parallel.

### Out of scope

- `contents: write`, which the job does not need.

### Acceptance criteria

- C1: Given the nightly run, when it builds, then it runs in parallel.

### Criticality

Normal
"""
BOTH = WRITE.replace("    permissions:\n      contents: write\n", "    permissions:\n      contents: write\n      issues: write\n")


def accepted_round(tmp_path, monkeypatch, after=WRITE, body=PRD):
    r = Round(tmp_path, monkeypatch, after)
    seal(r.fx, 7, body)
    fake = r.ap.gh

    def gh(*args, **kw):
        if args[:3] == ("issue", "view", "7"):
            return json.dumps({"body": body, "labels": [{"name": "accepted"}]})
        return fake(*args, **kw)
    monkeypatch.setattr(r.ap, "gh", gh)
    return r


def refused(r, words):
    assert r.check() == 0
    assert r.outputs().get("go") != "true" and r.pushed == []
    st = board(r.fx, 8)
    assert "workflows" not in st and "workflows_asked" not in st, st
    assert any(words in line for line in st["workflows_refused"]["lines"]), st
    assert words in st["workflows_redo"]["why"]
    assert "needs-human" not in r.labels["7"] + r.labels["8"]
    assert not any("needs-human" in c for c in r.calls)
    assert "autopilot:continue" in r.labels["7"]


def test_c6_a_permission_the_issue_does_not_ask_is_refused(tmp_path, monkeypatch):
    refused(accepted_round(tmp_path, monkeypatch), "contents")


def test_c6_one_line_unnamed_refuses_the_whole_patch(tmp_path, monkeypatch):
    body = PRD.replace("runs its build in parallel.", "runs its build in parallel, with `contents: write`.")
    refused(accepted_round(tmp_path, monkeypatch, after=BOTH, body=body), "issues")


def test_c6_the_judgement_names_nothing_the_prd_leaves_out():
    import importlib.util
    spec = importlib.util.spec_from_file_location("autopilot_1544_c6", ROOT / "scripts/autopilot.py")
    ap = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ap)
    line = ".github/workflows/nightly.yml: job build gets contents it did not have"
    # Named only in its Out of scope: not asked.
    assert ap.workflows_named([line], PRD) == []
    asked = PRD.replace("runs its build in parallel.", "runs its build in parallel, with `contents: write`.")
    assert ap.workflows_named([line, ".github/workflows/nightly.yml: job build gets issues it did not have"], asked) == [line]
