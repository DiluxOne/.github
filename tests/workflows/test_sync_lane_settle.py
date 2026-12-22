"""#1532 C2, C3: a sync lane's issue whose commit compare reports `ahead`
of is accepted by the lane when its pull request is decided, so the
maintainer is not asked to accept it by hand; a compare that cannot be
read is read again and then said "could not be read", never "not merged",
and writes nothing.

`autonomy.py::settle` is the pure verdict; auto-merge.yml's "A sync run's
pull request" step runs `autonomy.py lane-settle` and writes the lane's
decision on the receipts, as issue-accepted.yml does."""
import importlib.util
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import run, step  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
REPO = "DiluxOne/diluxone-offload-wordpress"
SHA = "0123456789abcdef0123456789abcdef01234567"
POLICY_SHA = "f" * 40


def autonomy():
    spec = importlib.util.spec_from_file_location("autonomy_1532", ROOT / "scripts/autonomy.py")
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(ROOT / "scripts"))
    spec.loader.exec_module(mod)
    assert callable(getattr(mod, "settle", None)), "autonomy.py has no settle: the lane is not asked again"
    return mod


def sync_issue(mod, author="soydiloreto", number=31):
    files = {"AGENTS.md": "# AGENTS.md\n"}
    body = ("The organisation keeps some files the same.\n\n🤖 AI-generated · scripts/sync-repos.py\n\n"
            + mod.sync_marker("org-sync", REPO, "files", SHA, files))
    return {"number": number, "author": {"login": author}, "body": body, "lastEditedAt": None, "issueType": {"name": "Task"},
            "labels": {"nodes": [{"name": "lane:org-sync"}]},
            "timelineItems": {"nodes": [{"__typename": "LabeledEvent", "label": {"name": "lane:org-sync"},
                                         "actor": {"__typename": "User", "login": author}}]}}


def policy(mod):
    return mod.merge(mod.load(str(ROOT / "policy/autonomy.yml")), {}, REPO)


def settle(mod, issue, merged):
    return mod.settle(policy(mod), issue, None, REPO, "", {"org": lambda _sha, _contents=False: {"merged": merged}})


def test_c2_settle_accepts_an_issue_whose_commit_compare_reports_ahead_of():
    mod = autonomy()
    act, why = settle(mod, sync_issue(mod), True)
    assert act == "accept", why
    assert why.startswith("accepted by policy")


def test_c2_settle_refuses_what_the_lane_does_not_take():
    mod = autonomy()
    act, why = settle(mod, sync_issue(mod, author="someone"), True)
    assert act == "refuse", why
    # A refusal before the compare is read is never `unread`, even when the
    # compare would not read.
    assert settle(mod, sync_issue(mod, author="someone"), None)[0] == "refuse"
    act, why = settle(mod, sync_issue(mod), False)
    assert (act, "not merged" in why) == ("refuse", True), why


def test_c3_an_unread_compare_is_read_again_then_said_unread_not_unmerged(monkeypatch):
    mod = autonomy()
    calls = []
    monkeypatch.setattr(mod, "gh_bytes", lambda *a: calls.append(a) or "")
    facts = mod.read_org(SHA, sleep=lambda _s: None)
    assert len(calls) == mod.ORG_COMPARE_TRIES >= 2
    act, why = mod.settle(policy(mod), sync_issue(mod), None, REPO, "", {"org": lambda sha, _c=False: facts})
    assert act == "unread", why
    assert "could not be read" in why and "not merged" not in why
    # Read again and answered on a later try: accepted.
    answers = iter(["", "ahead"])
    monkeypatch.setattr(mod, "gh_bytes", lambda *a: next(answers))
    facts = mod.read_org(SHA, sleep=lambda _s: None)
    assert mod.settle(policy(mod), sync_issue(mod), None, REPO, "", {"org": lambda sha, _c=False: facts})[0] == "accept"


# --- auto-merge.yml's sync step, with a stand-in central checkout ---------

RECEIPTS_STUB = """import json, os, sys
keep = {k: os.environ.get(k, "") for k in ("NUMBER", "LANE", "DECIDED", "POLICY_REF", "EVIDENCE_JSON", "HEAD", "RULE")}
with open(os.environ["DX_RECEIPTS"], "a") as f:
    f.write(json.dumps([sys.argv[1:], keep]) + "\\n")
if sys.argv[1:] == ["lane"]:
    sys.exit(int(os.environ.get("LANE_IN_FORCE_RC", "1")))
"""


def central(tmp_path):
    """$RUNNER_TEMP/central: this repository, with receipts.py and
    merge-method.py standing in (they record their calls)."""
    c = tmp_path / "temp" / "central"
    (c / "scripts").mkdir(parents=True)
    for entry in ROOT.iterdir():
        if entry.name not in ("scripts", ".git"):
            (c / entry.name).symlink_to(entry)
    for entry in (ROOT / "scripts").iterdir():
        # No config-overlay.sh: the step then reads this repository's
        # configuration as it is.
        if entry.name not in ("receipts.py", "merge-method.py", "credits.py", "config-overlay.sh"):
            (c / "scripts" / entry.name).symlink_to(entry)
    for name in ("receipts.py", "merge-method.py", "credits.py"):
        (c / "scripts" / name).write_text(RECEIPTS_STUB)
    return c


GH = """case "$*" in
  *closingIssuesReferences*) echo 31 ;;
  *"issue view"*) echo org-sync ;;
  *contents/.github/autonomy.yml*) echo "HTTP 404: Not Found" >&2; exit 1 ;;
esac
"""
GIT = """case "$*" in
  *rev-parse*) echo %s ;;
esac
""" % POLICY_SHA


def run_sync_step(tmp_path, merged, in_force_rc="1"):
    mod = autonomy()
    central(tmp_path)
    issue = tmp_path / "issue.json"
    issue.write_text(json.dumps(sync_issue(mod)))
    org = tmp_path / "org.json"
    org.write_text(json.dumps({"merged": merged}))
    receipts = tmp_path / "receipts.jsonl"
    receipts.write_text("")
    s = step("auto-merge.yml", "lane")
    env = {"GH_TOKEN": "x", "PR": "32", "PR_AUTHOR": "soydiloreto", "HEAD_REF": "chore/org-sync-31", "BASE_REF": "main",
           "HEAD_SHA": "a" * 40, "BASE_SHA": "b" * 40, "CENTRAL_REF": "main", "DX_AUTOPILOT": "", "RISK": "low",
           "COMPLEXITY": "low", "BLOCKING": "false", "DESCRIPTION_OK": "true", "GITHUB_REPOSITORY": REPO,
           "LANE_ISSUE": str(issue), "LANE_ORG": str(org), "DX_RECEIPTS": str(receipts), "LANE_IN_FORCE_RC": in_force_rc}
    ran = run(s, tmp_path, env=env, stubs={"gh": GH, "git": GIT, "sleep": ":"}, central=False)
    written = [json.loads(line) for line in receipts.read_text().splitlines() if line.strip()]
    return ran, written


def lane_writes(written):
    return [env for argv, env in written if argv == ["lane-decision"]]


def test_c2_the_sync_pull_requests_decision_accepts_its_issue_on_the_receipts(tmp_path):
    ran, written = run_sync_step(tmp_path, True)
    assert ran.code == 0, ran.stdout + ran.stderr
    writes = lane_writes(written)
    assert len(writes) == 1, written
    w = writes[0]
    assert (w["NUMBER"], w["LANE"], w["DECIDED"], w["POLICY_REF"]) == ("31", "org-sync", "policy", POLICY_SHA)
    assert json.loads(w["EVIDENCE_JSON"])["verdict"] == "accept"
    assert "accepted by policy" in ran.stdout


def test_c2_a_lane_decision_already_in_force_is_not_written_again(tmp_path):
    ran, written = run_sync_step(tmp_path, True, in_force_rc="0")
    assert ran.code == 0, ran.stdout + ran.stderr
    assert lane_writes(written) == [], written


def test_c2_receipts_that_cannot_be_read_write_nothing(tmp_path):
    ran, written = run_sync_step(tmp_path, True, in_force_rc="2")
    assert ran.code == 0, ran.stdout + ran.stderr
    assert lane_writes(written) == [], written


def test_c3_an_unread_compare_writes_nothing_and_says_it_could_not_be_read(tmp_path):
    ran, written = run_sync_step(tmp_path, None)
    assert ran.code == 0, ran.stdout + ran.stderr
    assert lane_writes(written) == [], written
    said = [line for line in ran.stdout.splitlines() if "could not be read; the next decision tries again" in line]
    assert said, ran.stdout
    assert not any("not merged" in line for line in said), said


def test_c2_a_commit_not_merged_writes_nothing(tmp_path):
    ran, written = run_sync_step(tmp_path, False)
    assert ran.code == 0, ran.stdout + ran.stderr
    assert lane_writes(written) == [], written
