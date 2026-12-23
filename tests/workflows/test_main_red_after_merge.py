"""A red main's issue holds no criterion a pull request cannot prove (#1548).
The PRD scripts/main-red.py writes for a failing nightly run has one
criterion per failing test, each one a pull request proves at its head;
what must hold after the merge (the next nightly run green) is no criterion
any more: the next nightly run checks it, and opens the issue again when
it is red (scripts/weekly-failure.sh). The issues already open with the old
last criterion are not held by it at G6."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUN = "https://github.com/DiluxOne/example/actions/runs/42"
SHA = "0123456789abcdef0123456789abcdef01234567"
TESTS = ["tests/E2E/states.spec.ts:189", "tests/E2E/menu.spec.ts:12"]
LATER = ("merge", "merged", "next nightly", "later run", "after the")


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


main_red = load("main_red_1548", "main-red.py")
schema = load("issue_schema_1548", "issue-schema.py")


def two_failing():
    failed = [{"id": 502, "name": "E2E", "steps": ["Run Playwright"]}]
    ann = {"502": [{"path": p.split(":")[0], "start_line": int(p.split(":")[1]), "annotation_level": "failure", "message": "boom"} for p in TESTS]}
    return main_red.prd(RUN, SHA, "2026-12-20", failed, main_red.failing_tests(failed, ann))["body"]


def criteria_lines(body):
    sections, _ = schema.parse(body)
    text = next(t for h, t in sections if h == "Acceptance criteria")
    return [line for line in text.splitlines() if line.strip()]


def test_c1_the_criteria_are_the_failing_tests_and_none_speaks_of_after_the_merge():
    body = two_failing()
    result = schema.check(body, issue_type="Bug")
    assert result["ok"], result["errors"]
    assert result["criteria"] == ["C1", "C2"]
    assert main_red.named(body) == TESTS
    for line in criteria_lines(body):
        assert not any(w in line.lower() for w in LATER), line
    # What holds after the merge is said, out of the criteria.
    assert "next nightly run" in body


def autopilot():
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    return load("autopilot_1548", "autopilot.py")


SPEC_TESTS = ["tests/E2E/states.spec.ts", "tests/E2E/menu.spec.ts"]
DECL = {"tests": [{"paths": ["tests/**"]}], "not-tests": []}


def with_spec(prd, ids):
    lines = "\n".join(f"- {i} → {p}" for i, p in ids)
    return (prd.rstrip() + "\n\n### Spec: approach\n\nFix what drifted.\n\n### Spec: files\n\nsrc/a.php\n\n"
            f"### Spec: tests\n\n{lines}\n")


def g6(ap, body, files, verdict):
    """(merges, why) of G7 with every gate but G6 met, in the person's lane."""
    policy = ap.autonomy.merge(ap.autonomy.load(str(ROOT / "policy" / "autonomy.yml")), {})
    return ap.decide(policy, body, "low", "low", "false", "true", files, files, "", ap.BOT, ap.LANE, issue_type="Bug",
                     criteria_verdict=verdict, head_checks={ap.TEST_FIRST_CHECK: "success"},
                     required_checks=[ap.TEST_FIRST_CHECK], decl=DECL, pr_type="fix", head_sha="abc1234")


def test_c2_a_pull_request_that_makes_both_tests_pass_meets_every_criterion():
    ap = autopilot()
    body = with_spec(two_failing(), [("C1", SPEC_TESTS[0]), ("C2", SPEC_TESTS[1])])
    files = ["src/a.php", *SPEC_TESTS]
    assert ap.criteria_unmet(body, set(files), set(files), {ap.TEST_FIRST_CHECK: "success"}, [ap.TEST_FIRST_CHECK], DECL, "fix") == []
    ok, why = g6(ap, body, files, {"C1": True, "C2": True})
    assert "(G6)" not in why, why
    assert ok, why


def test_c3_the_next_red_nightly_run_after_the_merge_opens_the_issue_again(tmp_path):
    from test_main_red_prd import TEST, opened, record
    # The fix merged: its `Closes #n` closed the `ci:weekly` issue, so the
    # next nightly run, red on the same test, finds none open.
    code, out, calls = record(tmp_path, open_="")
    assert code == 0, out
    bodies = opened(calls)
    assert len(bodies) == 1, calls
    body = bodies[0]
    result = schema.check(body, issue_type="Bug")
    assert result["ok"], result["errors"]
    assert main_red.named(body) == [TEST]
    for line in criteria_lines(body):
        assert not any(w in line.lower() for w in LATER), line
