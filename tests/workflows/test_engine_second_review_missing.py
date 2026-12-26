"""#1421 C2: the engine's pull request of a person's issue that touches a
`person-only` path, with no second review at its head, does not merge;
the second review is asked for (claude-review.yml runs it in
DiluxOne/.github too, and auto-merge.yml asks the review of that head
again), and nobody is asked to merge it."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests" / "workflows"))
from engine_steps import decide_step  # noqa: E402
from steps import run, step  # noqa: E402


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


autonomy = load("autonomy_1421_c2", "autonomy.py")
ap = load("autopilot_1421_c2", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
HERE = autonomy.merge(ORG, {}, autonomy.CENTRAL)
HEAD = "2" * 40
TEST = "tests/workflows/test_waiting_board.py"
SPEC = (ROOT / "tests/workflows/test_engine_controls_merge.py").read_text(encoding="utf-8").split('SPEC = """', 1)[1].split('"""', 1)[0]
FILES = sorted(["policy/autonomy.yml", "scripts/waiting.py", TEST])
NO = {"answer": "no", "file": "", "line": 0, "why": ""}
FIRST = {"sha": HEAD, "reasons": {k: dict(NO) for k in ("security", "access", "rules", "no-way-back")}}


def decide(second_review):
    return ap.decide(HERE, SPEC, "high", "medium", "false", "true", FILES, FILES, "", ap.BOT, "human-issue",
                     issue_type="Task", criteria_verdict={"C1": True}, sensitive=[], widening=[],
                     head_sha=HEAD, review_reasons=autonomy.review_reasons(FIRST), second_review=second_review)


def test_c2_no_second_review_at_the_head_does_not_merge_and_asks_nobody():
    for rec in (None, False, {"sha": "9" * 40, "blocking": False, "asked": {"Controls: policy/autonomy.yml": "yes"}}):
        ok, why = decide(rec)
        assert not ok, why
        assert why.startswith("second review missing: "), why
        assert "a person" not in why and "merge it" not in why, why


def test_c2_the_second_review_is_asked_for_in_the_engine():
    fn = ap.second_review_asked
    assert fn(HERE, FILES, [], [], FIRST, SPEC, widening=[]) is True


def git_repo(work, changed):
    """A repository at WORK with a base commit and a head commit that writes
    each of CHANGED: (base, head)."""
    work.mkdir(parents=True, exist_ok=True)
    git = lambda *a: subprocess.run(["git", *a], cwd=work, check=True, capture_output=True, text=True).stdout.strip()
    git("init", "-q")
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    (work / "README.md").write_text("x\n")
    git("add", "-A")
    git("commit", "-q", "--no-gpg-sign", "-m", "base")
    for path in changed:
        (work / path).parent.mkdir(parents=True, exist_ok=True)
        (work / path).write_text("changed: true\n")
    git("add", "-A")
    git("commit", "-q", "--no-gpg-sign", "-m", "head")
    return git("rev-parse", "HEAD~1"), git("rev-parse", "HEAD")


def asked_step(tmp_path, changed, repository=autonomy.CENTRAL):
    base, head = git_repo(tmp_path / "work", changed)
    s = step("claude-review.yml", "second")
    # The first review's record at the head: every reason `no`.
    record = {**FIRST, "sha": head}
    comments = tmp_path / "comments.json"
    comments.write_text(json.dumps([{"user": {"login": "dilux-bot[bot]"},
                                     "body": f"<!-- dx-review -->\nok\n<!-- dx-review-record {json.dumps(record)} -->"}]))
    gh = (f'case "$*" in *"/comments"*) cat {comments} ;; *closingIssuesReferences*) echo 5 ;; *"issue view"*) echo "body" ;; '
          '*"/issues/"*) : ;; esac')
    ran = run(s, tmp_path, stubs={"gh": gh},
              env={"LABELS": "autopilot", "AUTHOR": "dilux-bot[bot]", "DX_BOT_LOGIN": "dilux-bot[bot]", "PR": "9", "BASE": base, "SHA": head,
                   "KIND": "", "GH_TOKEN": "t", "GITHUB_REPOSITORY": repository})
    assert ran.code == 0, ran.stderr
    return ran.output.get("asked")


def test_c2_the_review_runs_the_second_review_in_diluxone_github(tmp_path):
    assert asked_step(tmp_path / "control", ["policy/autonomy.yml"]) == "true"
    # C7: a change that touches no control and widens nothing pays for none.
    assert asked_step(tmp_path / "nothing", ["docs/waiting.md"]) == "false"


def test_c2_the_decision_asks_the_review_again_never_a_person(tmp_path):
    why = "second review missing: it is asked for Controls: policy/autonomy.yml, and no second review read this head: it runs at the head"
    calls = decide_step(tmp_path / "asked", why, exits={"rereview": 0})
    assert [c[:2] for c in calls][-1] == ["autopilot.py", "rereview"], calls
    assert not any(c[:2] == ["merge-method.py", "person"] for c in calls), calls
    # Asked already (the review of this head was asked once): still nobody.
    calls = decide_step(tmp_path / "again", why, exits={"rereview": 1})
    assert not any(c[:2] == ["merge-method.py", "person"] for c in calls), calls
