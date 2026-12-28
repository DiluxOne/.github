"""#1421 C10: an issue labelled `security` (or another `person-merges`
label), or a pull request a person or a fork opened, behaves as today in
DiluxOne/.github: G7 leaves it to a person before anything of #1421, a
second review that says yes changes nothing, and no second review is paid
for on it."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


autonomy = load("autonomy_1421_c10", "autonomy.py")
ap = load("autopilot_1421_c10", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
HERE = autonomy.merge(ORG, {}, autonomy.CENTRAL)
HEAD = "a" * 40
TEST = "tests/workflows/test_waiting_board.py"
SPEC = (ROOT / "tests/workflows/test_engine_controls_merge.py").read_text(encoding="utf-8").split('SPEC = """', 1)[1].split('"""', 1)[0]
FILES = sorted(["policy/autonomy.yml", "scripts/waiting.py", TEST])
NO = {"answer": "no", "file": "", "line": 0, "why": ""}
FIRST = {"sha": HEAD, "reasons": {k: dict(NO) for k in ("security", "access", "rules", "no-way-back")}}


def yes_record():
    asks = getattr(autonomy, "engine_asks", lambda *a: [])(HERE, FILES, [])
    return {"sha": HEAD, "blocking": False, "proves": {}, "widens": [], "asked": {a: "yes" for a in asks}, "summary": ""}


def decide(author=ap.BOT, issue_labels=(), pr_labels=(), files=FILES):
    return ap.decide(HERE, SPEC, "high", "medium", "false", "true", list(files), list(files), "", author, "human-issue",
                     issue_type="Task", criteria_verdict={"C1": True}, issue_labels=list(issue_labels), sensitive=[], widening=[],
                     head_sha=HEAD, pr_labels=list(pr_labels), review_reasons=autonomy.review_reasons(FIRST), second_review=yes_record())


def test_c10_a_security_issue_is_a_persons_with_any_second_review():
    assert yes_record()["asked"], "no ask: the engine's asks are missing"
    for files in (FILES, sorted(["scripts/waiting.py", TEST])):
        ok, why = decide(issue_labels=["security"], files=files)
        assert not ok and why == "Security: the issue or the pull request is labelled security: a person merges it", why
        ok, why = decide(pr_labels=["security"], files=files)
        assert not ok and why.endswith("a person merges it") and "security" in why, why


def test_c10_another_person_merges_label_too():
    pol = autonomy.merge(ORG, {}, autonomy.CENTRAL)
    pol = dict(pol, **{"person-merges": ["security", "legal"]})
    ok, why = ap.decide(pol, SPEC, "high", "medium", "false", "true", FILES, FILES, "", ap.BOT, "human-issue",
                        issue_type="Task", criteria_verdict={"C1": True}, issue_labels=["legal"], sensitive=[], widening=[],
                        head_sha=HEAD, review_reasons=autonomy.review_reasons(FIRST), second_review=yes_record())
    assert not ok and "labelled legal" in why and why.endswith("a person merges it"), why


def test_c10_a_persons_or_a_forks_pull_request_is_refused_as_today():
    for author in ("someone", "", "fork-owner"):
        ok, why = decide(author=author)
        assert not ok and why == f"the autopilot's pull requests are opened by {ap.BOT}, not {author or 'unknown'}", why


def test_c10_no_second_review_is_paid_for_a_security_issue():
    assert ap.second_review_asked(HERE, FILES, ["security"], [], FIRST, SPEC, widening=[]) is False
    assert ap.second_review_asked(HERE, FILES, [], [], FIRST, SPEC, widening=[]) is True


def test_c10_the_products_keep_their_branch():
    there = autonomy.merge(ORG, {}, "DiluxOne/diluxone-fm")
    ok, why = ap.decide(there, SPEC, "high", "medium", "false", "true", [".github/autonomy.yml", TEST], [".github/autonomy.yml", TEST], "",
                        ap.BOT, "human-issue", issue_type="Task", criteria_verdict={"C1": True}, sensitive=[], widening=[],
                        head_sha=HEAD, review_reasons=autonomy.review_reasons(FIRST), second_review=yes_record())
    # #1544: a product's control takes the engine's path too: the second
    # review is asked whether the issue asks for it, never a person.
    assert not ok and why.startswith(ap.WIDENING_NOT_ASKED) and "Controls: .github/autonomy.yml" in why, why
    assert "a person" not in why, why
