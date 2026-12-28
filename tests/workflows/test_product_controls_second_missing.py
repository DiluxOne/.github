"""#1544 C2: a product's autopilot pull request of an issue a person
accepted that changes one of the engine's controls there, with no second
review at its head, does not merge: the refusal is "second review
missing", the second review is asked for (claude-review.yml computes the
asks in every repository, not only DiluxOne/.github, and runs it), the
decision asks the review of that head again, and nobody is asked to
merge it."""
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


autonomy = load("autonomy_1544_c2", "autonomy.py")
ap = load("autopilot_1544_c2", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
PRODUCT = "DiluxOne/diluxone-fm"
THERE = autonomy.merge(ORG, {}, PRODUCT)
HEAD = "d" * 40
CONTROL = ".github/review-policy.yml"
TEST = "tests/e2e/player.spec.ts"
CHECK = "E2E tests"
DECL = {"tests": [{"paths": ["tests/e2e/**"], "check": CHECK}]}
FILES = sorted([CONTROL, TEST])
SPEC = (ROOT / "tests/workflows/test_product_controls_merge.py").read_text(encoding="utf-8").split('SPEC = """', 1)[1].split('"""', 1)[0]
NO = {"answer": "no", "file": "", "line": 0, "why": ""}
FIRST = {"reasons": {k: dict(NO) for k in ("security", "access", "rules", "no-way-back")}}


def decide(second_review=None, widening=(), files=FILES):
    return ap.decide(THERE, SPEC, "medium", "medium", "false", "true", list(files), list(files), "", ap.BOT, "human-issue",
                     issue_type="Task", criteria_verdict={"C1": True}, sensitive=[], widening=list(widening),
                     head_checks={CHECK: "success", ap.TEST_FIRST_CHECK: "success"}, required_checks=[CHECK, ap.TEST_FIRST_CHECK],
                     decl=DECL, pr_type="feat", head_sha=HEAD, review_reasons=[], second_review=second_review)


def test_c2_no_second_review_at_the_head_does_not_merge_and_asks_nobody():
    stale = {"sha": "0" * 40, "blocking": False, "proves": {}, "widens": [], "asked": {f"Controls: {CONTROL}": "yes"}, "summary": "x"}
    for rec in (None, stale):
        ok, why = decide(rec)
        assert not ok, why
        assert why.startswith(ap.SECOND_MISSING) and f"Controls: {CONTROL}" in why, why
        assert "a person" not in why and "merge it" not in why, why
    line = ".github/workflows/ci.yml: job a gets contents: write it did not have"
    ok, why = decide(None, widening=[line], files=[".github/workflows/ci.yml", TEST])
    assert not ok and why.startswith(ap.SECOND_MISSING) and f"Widens: {line}" in why, why


def test_c2_the_second_review_is_asked_for_in_a_product():
    assert ap.second_review_asked(THERE, FILES, [], [], FIRST, SPEC, widening=[]) is True
    line = ".github/workflows/ci.yml: job a gets contents: write it did not have"
    assert ap.second_review_asked(THERE, [".github/workflows/ci.yml"], [], [], FIRST, SPEC, widening=[line]) is True
    # Nothing that asks: none is paid for.
    assert ap.second_review_asked(THERE, ["src/player.php"], [], [], FIRST, SPEC, widening=[]) is False
    # A `security` label keeps a control a person's: no second review for it.
    assert ap.second_review_asked(THERE, FILES, ["security"], [], FIRST, SPEC, widening=[]) is False


def test_c2_the_engine_asks_of_a_product_reach_the_brief(tmp_path, monkeypatch):
    files = tmp_path / "files"
    files.write_text(CONTROL + "\n")
    widening = tmp_path / "widening"
    widening.write_text("")
    policy = tmp_path / "autonomy.yml"
    policy.write_text("")
    ran = subprocess.run([sys.executable, str(ROOT / "scripts/autopilot.py"), "engine-asks"], capture_output=True, text=True,
                         env={"PATH": "/usr/bin:/bin", "GITHUB_REPOSITORY": PRODUCT, "FILES": str(files), "WIDENING": str(widening),
                              "REPO_AUTONOMY": str(policy), "ORG_AUTONOMY": str(ROOT / "policy" / "autonomy.yml")})
    assert ran.returncode == 0, ran.stderr
    assert ran.stdout.splitlines()[:1] == [f"Controls: {CONTROL}"], ran.stdout


def git_repo(work, changed):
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


def asked_step(tmp_path, changed):
    base, head = git_repo(tmp_path / "work", changed)
    s = step("claude-review.yml", "second")
    record = {**FIRST, "sha": head}
    comments = tmp_path / "comments.json"
    comments.write_text(json.dumps([{"user": {"login": "dilux-bot[bot]"},
                                     "body": f"<!-- dx-review -->\nok\n<!-- dx-review-record {json.dumps(record)} -->"}]))
    gh = (f'case "$*" in *"/comments"*) cat {comments} ;; *closingIssuesReferences*) echo 5 ;; *"issue view"*) echo "body" ;; '
          '*"/issues/"*) : ;; esac')
    ran = run(s, tmp_path, stubs={"gh": gh},
              env={"LABELS": "autopilot", "AUTHOR": "dilux-bot[bot]", "DX_BOT_LOGIN": "dilux-bot[bot]", "PR": "9", "BASE": base, "SHA": head,
                   "KIND": "", "GH_TOKEN": "t", "GITHUB_REPOSITORY": PRODUCT})
    assert ran.code == 0, ran.stderr
    return ran.output.get("asked")


def test_c2_the_review_runs_the_second_review_in_a_product(tmp_path):
    assert asked_step(tmp_path / "control", [CONTROL]) == "true"
    # A change that touches no control and widens nothing pays for none:
    # what it widens is read in a product too, never "unknown" by default.
    assert asked_step(tmp_path / "nothing", ["docs/player.md"]) == "false"


def test_c2_the_decision_asks_the_review_again_never_a_person(tmp_path):
    why = f"second review missing: it is asked for Controls: {CONTROL}, and no second review read this head: it runs at the head"
    calls = decide_step(tmp_path / "asked", why, exits={"rereview": 0}, env={"GITHUB_REPOSITORY": PRODUCT})
    assert [c[:2] for c in calls][-1] == ["autopilot.py", "rereview"], calls
    assert not any(c[:2] == ["merge-method.py", "person"] for c in calls), calls



def test_c2_a_dependabot_widening_pays_for_no_second_review(tmp_path):
    # Dependabot's widening is a person's (dependabot_decide): the step
    # reads none for it, as before #1544; a read that cannot tell (here
    # git fails but for the diff) would otherwise ask the second review.
    record = {**FIRST, "sha": HEAD}
    comments = tmp_path / "comments.json"
    comments.write_text(json.dumps([{"user": {"login": "dilux-bot[bot]"},
                                     "body": f"<!-- dx-review -->\nok\n<!-- dx-review-record {json.dumps(record)} -->"}]))
    gh = f'case "$*" in *"/comments"*) cat {comments} ;; *closingIssuesReferences*) echo 5 ;; *"issue view"*) echo "body" ;; *"/issues/"*) : ;; esac'
    git = 'case "$1" in diff) printf ".github/workflows/ci.yml\\n" ;; *) exit 1 ;; esac'
    env = {"LABELS": "dependencies", "DX_BOT_LOGIN": "dilux-bot[bot]", "PR": "9", "BASE": "b" * 40, "SHA": HEAD,
           "KIND": "", "GH_TOKEN": "t", "GITHUB_REPOSITORY": PRODUCT}
    ran = run(step("claude-review.yml", "second"), tmp_path / "dependabot", stubs={"gh": gh, "git": git},
              env=dict(env, AUTHOR="dependabot[bot]", BRANCH="dependabot/github_actions/x"))
    assert ran.code == 0 and ran.output.get("asked") == "false", ran.stdout + ran.stderr
    ran = run(step("claude-review.yml", "second"), tmp_path / "bot", stubs={"gh": gh, "git": git},
              env=dict(env, AUTHOR="dilux-bot[bot]", LABELS="autopilot", BRANCH="feat/7-x"))
    assert ran.code == 0 and ran.output.get("asked") == "true", ran.stdout + ran.stderr
