"""#1304 C4: an issue whose parts are still open stays open when the pull
request that closes it merges, and its board lists the open parts.

DiluxOne/.github#1068 and #1108 closed when their pull requests in this
repository merged, while their sub-issues in the plugins were still open,
and no board showed that those parts waited. The `receipt` job of
issue-accepted.yml (on `issues: closed` as completed) reads the issue's
sub-issues; when any is open, it reopens the issue and writes `waits` on
its board, one line per open part with its full URL (`receipts.py
open_parts`). Run with gh stood in and the fixture boards
(RECEIPTS_FIXTURE)."""
import importlib.util
import json
import re
from pathlib import Path

from steps import run, step

ROOT = Path(__file__).resolve().parents[2]
A = "https://github.com/DiluxOne/diluxone-offload-wordpress/issues/170"
B = "https://github.com/DiluxOne/diluxone-mail-wordpress/issues/107"
DONE = "https://github.com/DiluxOne/sandbox-wordpress-plugin/issues/72"
NODES = [
    {"state": "OPEN", "number": 170, "url": A, "repository": {"nameWithOwner": "DiluxOne/diluxone-offload-wordpress"}},
    {"state": "CLOSED", "number": 72, "url": DONE, "repository": {"nameWithOwner": "DiluxOne/sandbox-wordpress-plugin"}},
    {"state": "OPEN", "number": 107, "url": B, "repository": {"nameWithOwner": "DiluxOne/diluxone-mail-wordpress"}},
]


def receipts():
    spec = importlib.util.spec_from_file_location("receipts_parts", ROOT / "scripts/receipts.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_c4_open_parts_lists_each_open_sub_issue_with_its_url():
    r = receipts()
    waits = r.open_parts(NODES)
    assert waits["parts"] == [A, B]
    row = r.waits_row(waits)
    assert A in row and B in row and DONE not in row
    # Nothing open: nothing waits.
    assert r.open_parts([dict(n, state="CLOSED") for n in NODES]) is None
    assert r.open_parts([]) is None and r.open_parts(None) is None
    # A URL that is not an issue on GitHub is never shown.
    assert r.open_parts([dict(NODES[0], url="https://evil.example/x")]) is None


def board(fx, number):
    path = fx / "comments" / str(number) / "board.md"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    m = re.search(r"<!-- dx-state v1 (.*?) -->", text, re.S)
    return (json.loads(m.group(1)) if m else {}), text


def test_c4_the_merge_reopens_the_issue_and_its_board_lists_the_parts(tmp_path):
    fx = tmp_path / "fx"
    fx.mkdir()
    s = step("issue-accepted.yml", "parts", "receipt")
    gh = ('case "$*" in\n'
          f"  *subIssues*) echo '{json.dumps(NODES)}' ;;\n"
          "esac\n")
    ran = run(s, tmp_path, stubs={"gh": gh}, env={"NUMBER": "1068", "RECEIPTS_FIXTURE": str(fx), "GH_TOKEN": "t",
                                                  "DX_BOT_APP": "dilux-bot", "DX_BOT_LOGIN": "dilux-bot[bot]"})
    assert ran.code == 0, ran.stdout + ran.stderr
    assert ["gh", "issue", "reopen", "1068", "--repo", "o/r"] in [c[:6] for c in ran.calls], ran.calls
    st, text = board(fx, 1068)
    assert st["waits"]["parts"] == [A, B], st
    assert A in text and B in text


def test_c4_no_open_part_leaves_the_issue_closed(tmp_path):
    fx = tmp_path / "fx"
    fx.mkdir()
    s = step("issue-accepted.yml", "parts", "receipt")
    closed = [dict(n, state="CLOSED") for n in NODES]
    gh = ('case "$*" in\n'
          f"  *subIssues*) echo '{json.dumps(closed)}' ;;\n"
          "esac\n")
    ran = run(s, tmp_path, stubs={"gh": gh}, env={"NUMBER": "1068", "RECEIPTS_FIXTURE": str(fx), "GH_TOKEN": "t"})
    assert ran.code == 0, ran.stdout + ran.stderr
    assert not [c for c in ran.calls if c[:3] == ["gh", "issue", "reopen"]], ran.calls


def test_c4_the_step_runs_after_the_receipt_on_a_merge():
    s = step("issue-accepted.yml", "parts", "receipt")
    assert "steps.receipt.outputs.pr != ''" in s["if"]
    assert "${{" not in s["run"]


def test_c4_one_page_reads_every_sub_issue():
    # GitHub allows 100 sub-issues per issue: one page of 100 reads them all.
    assert "subIssues(first:100)" in step("issue-accepted.yml", "parts", "receipt")["run"]


def project_status(tmp_path, state):
    s = step("issue-accepted.yml", "status", "project")
    gh = ('case "$*" in\n'
          f"  *'issue view'*) echo {state} ;;\n"
          "  *addProjectV2ItemById*) echo item ;;\n"
          "  *projectV2*) echo 'p f opt' ;;\n"
          "esac\n")
    return run(s, tmp_path, stubs={"gh": gh}, env={"NUMBER": "1068", "GH_TOKEN": "t", "ORG": "o", "PROJECT": "1",
                                                  "ISSUE_ID": "I_1", "STATUS": "Done"})


def test_c4_a_reopened_issue_is_not_set_done_on_its_project(tmp_path):
    ran = project_status(tmp_path, "OPEN")
    assert ran.code == 0, ran.stdout + ran.stderr
    assert not [c for c in ran.calls if "updateProjectV2ItemFieldValue" in " ".join(c)], ran.calls
    assert "not Done" in ran.stdout


def test_c4_a_closed_issue_is_set_done(tmp_path):
    ran = project_status(tmp_path, "CLOSED")
    assert ran.code == 0, ran.stdout + ran.stderr
    assert [c for c in ran.calls if "updateProjectV2ItemFieldValue" in " ".join(c)], ran.calls


def test_c4_the_project_job_runs_after_the_receipt():
    import yaml
    job = yaml.safe_load((ROOT / ".github/workflows/issue-accepted.yml").read_text(encoding="utf-8"))["jobs"]["project"]
    assert "receipt" in job["needs"] and job["if"].lstrip().startswith("always()")
