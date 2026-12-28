"""#1344: G7 decides a pull request of an issue a person accepted (lanes
human-issue and delegated) by four reasons, not by risk and paths: it
waits for a person only for Security, Access, Rules or No way back, read
from git (autonomy.person_reasons, scripts/no-widening.py) and from the
review's record (autonomy.review_reasons). Everything else merges on its
own, up to high risk."""
import importlib.util
import inspect
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


autonomy = load("autonomy_1344", "autonomy.py")
ap = load("autopilot_1344", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))


def A(name):
    """autonomy.NAME, asserted there (before #1344 it is not: an assertion
    fails, not an AttributeError)."""
    assert hasattr(autonomy, name), f"autonomy.{name} is missing"
    return getattr(autonomy, name)


def P(name):
    """autopilot.NAME, asserted there."""
    assert hasattr(ap, name), f"autopilot.{name} is missing"
    return getattr(ap, name)
PRODUCT = "DiluxOne/diluxone-fm"
THERE = autonomy.merge(ORG, {}, PRODUCT)
HERE = autonomy.merge(ORG, {}, autonomy.CENTRAL)

PRD = """### Problem

The player skips.

### Scope

- The player.

### Out of scope

- Nothing.

### Acceptance criteria

- C1: Given a track, when it ends, then the next one plays.

### Criticality

Normal
"""
SPEC = PRD + """
### Spec: approach

A queue.

### Spec: files

- src/player.php

### Spec: tests

- C1 → tests/test_player.py
"""
TEST = "tests/test_player.py"
NO = {"answer": "no", "file": "", "line": 0, "why": "nothing of it"}
ALL_NO = {"sha": "a" * 40, "reasons": {k: dict(NO) for k in ("security", "access", "rules", "no-way-back")}}


def decide(policy=THERE, files=("AGENTS.md", "src/player.php", TEST), risk="high", lane="human-issue", widening=(),
           sensitive=(), labels=(), pr_labels=(), record=ALL_NO, body=SPEC):
    files = sorted(files)
    have = inspect.signature(ap.decide).parameters
    assert "review_reasons" in have and "pr_labels" in have, "decide reads no reasons"
    return ap.decide(policy, body, risk, "medium", "false", "true", files, files, "", ap.BOT, lane,
                     issue_type="Bug", criteria_verdict={"C1": True}, issue_labels=list(labels), sensitive=list(sensitive),
                     widening=list(widening), pr_labels=list(pr_labels), review_reasons=A("review_reasons")(record))


# --- a clone with two commits, for no-widening.py --------------------------

def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


def repo(tmp_path, base, head):
    """A repository whose first commit holds BASE ({path: text}) and its
    second HEAD; (base sha, head sha)."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "t@example.com")
    git(tmp_path, "config", "user.name", "t")
    for files in (base, head):
        for path, text in files.items():
            p = tmp_path / path
            if text is None:
                if p.exists():
                    p.unlink()
                continue
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        git(tmp_path, "add", "-A")
        git(tmp_path, "commit", "-q", "--allow-empty", "-m", "x")
    shas = subprocess.run(["git", "rev-list", "--reverse", "HEAD"], cwd=tmp_path, check=True, capture_output=True, text=True).stdout.split()
    return shas[0], shas[1]


def no_widening(tmp_path, base, head, lane="human-issue", where=PRODUCT):
    b, h = repo(tmp_path, base, head)
    env = {k: v for k, v in os.environ.items() if k not in ("REPO_AUTONOMY", "ORG_AUTONOMY")}
    env["GITHUB_REPOSITORY"] = where
    run = subprocess.run([sys.executable, str(ROOT / "scripts" / "no-widening.py"), "check", b, h, lane],
                         cwd=tmp_path, capture_output=True, text=True, env=env)
    return run.returncode, [l for l in run.stdout.splitlines() if l.strip()]


AGENTS = """# AGENTS.md

<!-- dx:org:start -->
Never push to main.
<!-- dx:org:end -->

The player lives in src/player.php; `make test` runs its tests.
"""


# --- C1 ----------------------------------------------------------------------

def test_c1_the_two_lanes_merge_up_to_high_risk():
    for lane in ("human-issue", "delegated"):
        assert ORG["lanes"][lane]["merge"]["max-risk"] == "high", lane
        assert THERE["lanes"][lane]["merge"]["max-risk"] == "high", lane


def test_c1_agents_md_describing_the_product_widens_nothing(tmp_path):
    rc, lines = no_widening(tmp_path, {"AGENTS.md": AGENTS, "src/player.php": "<?php\n"},
                            {"AGENTS.md": AGENTS + "\nThe queue lives in src/queue.php.\n", "src/player.php": "<?php\n// queue\n"})
    assert (rc, lines) == (0, []), lines


def test_c1_a_green_high_risk_pull_request_with_no_reason_merges():
    for lane in ("human-issue", "delegated"):
        ok, why = decide(lane=lane)
        assert ok, why
        assert A("person_reasons")(THERE, ["AGENTS.md", "src/player.php", TEST], [], [], []) == []


def test_c1_a_repository_can_still_be_stricter():
    strict = autonomy.merge(ORG, {"lanes": {"human-issue": {"merge": {"max-risk": "medium", "max-complexity": "high"}}}}, PRODUCT)
    ok, why = decide(policy=strict)
    # #1496: in a product, a cap not met asks for the evidence of #1397
    # (here, no second review at the head), never a person's merge.
    assert not ok and why.startswith(ap.EVIDENCE_MISSING) and "(Risk)" in why, why


# --- C2 ----------------------------------------------------------------------

WF = """name: ci
on: [push]
permissions:
  contents: read
jobs:
  a:
    runs-on: ubuntu-latest
    steps:
      - run: make test
"""


def test_c2_a_workflow_permission_or_secret_is_access_with_its_file(tmp_path):
    rc, lines = no_widening(tmp_path, {".github/workflows/ci.yml": WF},
                            {".github/workflows/ci.yml": WF.replace("contents: read", "contents: write")})
    assert rc == 1 and lines and all(l.startswith(".github/workflows/ci.yml: ") for l in lines), lines
    ok, why = decide(files=(".github/workflows/ci.yml", "src/player.php", TEST), widening=lines)
    # #1544: a widening asks the second review by name, never a person.
    assert not ok and why.startswith("second review missing: ") and "Widens: .github/workflows/ci.yml: " in why, why
    assert "a person" not in why, why


def test_c2_a_secret_passed_to_a_job_is_access(tmp_path):
    rc, lines = no_widening(tmp_path, {".github/workflows/ci.yml": WF},
                            {".github/workflows/ci.yml": WF.replace("- run: make test", "- run: make test\n        env:\n          T: ${{ secrets.DEPLOY }}")})
    assert rc == 1, lines
    ok, why = decide(files=(".github/workflows/ci.yml", "src/player.php", TEST), widening=lines)
    assert not ok and why.startswith("second review missing: ") and "Widens: .github/workflows/ci.yml" in why, why


def sensitive(tmp_path, base, head):
    b, h = repo(tmp_path, base, head)
    run = subprocess.run([sys.executable, str(ROOT / "scripts" / "surface.py"), "--sensitive", "wordpress-plugin", b, h],
                         cwd=tmp_path, capture_output=True, text=True)
    assert run.returncode in (0, 1), run.stderr
    return [l for l in run.stdout.splitlines() if l.strip()]


def test_c2_an_access_check_in_the_code_is_access_with_its_file(tmp_path):
    # #1391: a check removed is Access; one added is not.
    lines = sensitive(tmp_path, {"includes/a.php": "<?php\nfunction a() { if ( ! current_user_can( 'manage_options' ) ) { return 0; } return 1; }\n"},
                      {"includes/a.php": "<?php\nfunction a() { return 1; }\n"})
    assert lines and lines[0].startswith("access: "), lines
    ok, why = decide(files=("includes/a.php", TEST), sensitive=lines)
    # #1391: in a product it asks for evidence, named with its file.
    assert not ok and why.startswith("evidence missing: ") and "Access (includes/a.php)" in why, why


def test_c2_a_nonce_removed_is_access_one_added_or_sql_is_the_reviews(tmp_path):
    form = "<?php\nfunction save() { check_admin_referer( 'dx_save' ); update(); }\n"
    removed = sensitive(tmp_path / "r", {"includes/a.php": form}, {"includes/a.php": "<?php\nfunction save() { update(); }\n"})
    assert any(l.startswith("access: ") for l in removed), removed
    added = sensitive(tmp_path / "a", {"includes/a.php": "<?php\nfunction save() { update(); }\n"}, {"includes/a.php": form})
    sql = sensitive(tmp_path / "s", {"includes/a.php": "<?php\n"}, {"includes/a.php": "<?php\n$wpdb->query( 'SELECT 1' );\n"})
    assert added and sql and not any(l.startswith("access: ") for l in added + sql), (added, sql)
    assert decide(files=("includes/a.php", TEST), sensitive=added + sql)[0]
    assert not decide(files=("includes/a.php", TEST), sensitive=["unknown"])[0]


def test_c2_the_review_answers_access_in_the_products_code():
    record = {**ALL_NO, "reasons": {**ALL_NO["reasons"], "access": {"answer": "yes", "file": "src/login.php", "line": 12, "why": "the login skips the password"}}}
    ok, why = decide(record=record)
    assert not ok and why.startswith("evidence missing: ") and "Access (src/login.php:12)" in why, why


def test_c2_the_board_gets_the_reason_through_person():
    am = (ROOT / ".github/workflows/auto-merge.yml").read_text(encoding="utf-8")
    assert 'if why=$(python3 "$RUNNER_TEMP/central/scripts/autopilot.py" decide)' in am and 'person "$why"' in am


# --- C3 ----------------------------------------------------------------------

def test_c3_data_deleted_or_a_migration_with_no_way_back_waits_named():
    for why in ("it drops the listeners table", "the migration deletes users' play history and has no down step"):
        record = {**ALL_NO, "reasons": {**ALL_NO["reasons"], "no-way-back": {"answer": "yes", "file": "migrations/0042.php", "line": 3, "why": why}}}
        ok, said = decide(record=record)
        assert not ok and said.startswith("evidence missing: ") and "No way back (migrations/0042.php:3)" in said, said


def test_c3_the_decision_reads_the_reviews_answers_from_its_record_at_the_head(tmp_path):
    record = tmp_path / "record.json"
    record.write_text('{"sha": "abc", "reasons": {"no-way-back": {"answer": "yes", "file": "m.sql", "line": 1, "why": "DROP TABLE"}}}', encoding="utf-8")
    assert P("review_record")(str(record))["reasons"]["no-way-back"]["answer"] == "yes"
    assert P("review_record")("") is None and P("review_record")(str(tmp_path / "none.json")) is None


def test_c3_the_decide_step_passes_the_answers_and_the_labels(tmp_path, monkeypatch, capsys):
    record = tmp_path / "record.json"
    record.write_text('{"sha": "abc", "reasons": {"no-way-back": {"answer": "yes", "file": "m.sql", "line": 1, "why": "DROP TABLE"}}}', encoding="utf-8")
    labels = tmp_path / "pr-labels"
    labels.write_text("accepted\nsecurity\n", encoding="utf-8")
    seen = {}
    monkeypatch.setattr(ap, "decide", lambda *a, **k: (seen.update(k), (False, "held"))[1])
    monkeypatch.setattr(ap, "check_evidence", lambda env, repo: {})
    monkeypatch.setattr(ap, "g3_threats", lambda *a, **k: [])
    for k, v in {"CRITERIA_VERDICT": str(record), "PR_LABELS": str(labels), "GITHUB_REPOSITORY": PRODUCT, "LANE": "human-issue"}.items():
        monkeypatch.setenv(k, v)
    for k in ("BODY", "FILES", "HEAD_FILES", "WIDENING", "SENSITIVE", "ISSUE_LABELS", "SURFACE", "THREATS"):
        monkeypatch.delenv(k, raising=False)
    assert ap.main(["decide"]) == 1
    assert seen.get("pr_labels") == ["accepted", "security"]
    assert ("No way back", "m.sql:1", "the review says so: DROP TABLE") in (seen.get("review_reasons") or [])
    assert ("Access", "", "the review gave no answer for access") in (seen.get("review_reasons") or [])


def test_c3_auto_merge_gives_the_decision_the_pull_requests_labels():
    am = (ROOT / ".github/workflows/auto-merge.yml").read_text(encoding="utf-8")
    assert '''gh api "repos/$GITHUB_REPOSITORY/issues/$PR" --jq '.labels[].name' > "$RUNNER_TEMP/pr-labels"''' in am
    assert 'PR_LABELS="$RUNNER_TEMP/pr-labels"' in am
    ok, why = decide(pr_labels=["security"])
    assert not ok and why.startswith("evidence missing: ") and "Security" in why, why


# --- C4 ----------------------------------------------------------------------

def test_c4_a_line_of_the_organisations_block_is_rules(tmp_path):
    rc, lines = no_widening(tmp_path, {"AGENTS.md": AGENTS}, {"AGENTS.md": AGENTS.replace("Never push to main.", "Push to main when in a hurry.")})
    assert rc == 1 and lines == ["AGENTS.md: a line of the organisation's block (between its dx:org markers) changed"], lines
    ok, why = decide(widening=lines)
    # #1544: the organisation's block asks the second review, never a person.
    assert not ok and why.startswith("second review missing: ") and "Widens: AGENTS.md: " in why, why


def test_c4_the_block_taken_out_is_rules(tmp_path):
    rc, lines = no_widening(tmp_path, {"AGENTS.md": AGENTS}, {"AGENTS.md": "# AGENTS.md\n\nThe player lives in src/player.php.\n"})
    assert rc == 1 and lines and lines[0].startswith("AGENTS.md: "), lines


def test_c4_a_rule_for_agents_outside_the_block_is_the_reviews_rules():
    record = {**ALL_NO, "reasons": {**ALL_NO["reasons"], "rules": {"answer": "yes", "file": "AGENTS.md", "line": 9, "why": "agents may skip the tests"}}}
    ok, why = decide(record=record)
    assert not ok and why.startswith("evidence missing: a second review"), why


def test_c4_a_person_only_path_of_the_organisations_repository_is_rules():
    for path in ("policy/autonomy.yml", "review-profiles/general.md", "rules/test-first.md", "scripts/autopilot.py", "AGENTS.md"):
        ok, why = decide(policy=HERE, files=(path, "scripts/waiting.py", TEST))
        # #1421: there, it asks the second review, never a person's merge.
        assert not ok and why.startswith("second review missing: ") and f"Controls: {path}" in why, (path, why)
    assert decide(policy=HERE, files=("scripts/waiting.py", TEST))[0]


def test_c4_a_product_repositorys_rules_files_are_rules():
    for path in (".github/autonomy.yml", ".github/review-policy.yml", ".claude/settings.json", ".github/CODEOWNERS"):
        ok, why = decide(files=(path, "src/player.php", TEST))
        # #1544: a product's control asks the second review, never a person.
        assert not ok and "second review" in why and "a person" not in why, (path, why)
    declared = autonomy.merge(ORG, {"constitution": ["src/billing/**"]}, PRODUCT)
    ok, why = decide(policy=declared, files=("src/billing/pay.php", TEST))
    # #1391: a product's own protected path is Rules, which asks a second review.
    assert not ok and why.startswith("evidence missing: a second review"), why


# --- C5 ----------------------------------------------------------------------

STEPS = WF.replace("- run: make test", "- run: make test\n      - run: make lint")


def test_c5_a_product_workflow_that_widens_nothing_merges(tmp_path):
    rc, lines = no_widening(tmp_path, {".github/workflows/ci.yml": WF}, {".github/workflows/ci.yml": STEPS})
    assert (rc, lines) == (0, []), lines
    for lane in ("human-issue", "delegated"):
        ok, why = decide(files=(".github/workflows/ci.yml", "src/player.php", TEST), widening=lines, lane=lane)
        assert ok, why


def test_c5_one_that_widens_waits(tmp_path):
    rc, lines = no_widening(tmp_path, {".github/workflows/ci.yml": WF},
                            {".github/workflows/ci.yml": WF.replace("on: [push]", "on: [push, pull_request_target]")})
    assert rc == 1 and lines, lines
    ok, why = decide(files=(".github/workflows/ci.yml", "src/player.php", TEST), widening=lines)
    # #1544: it waits on the second review, never on a person.
    assert not ok and why.startswith("second review missing: ") and "Widens: .github/workflows/ci.yml: " in why, why
    ok, why = decide(files=(".github/workflows/ci.yml", "src/player.php", TEST), widening=["unknown"])
    assert not ok and why.startswith("second review missing: ") and "a person" not in why, why


PIN = "@" + "a" * 40
HELD = WF.replace("- run: make test", f"- uses: actions/checkout{PIN}\n      - run: make test\n        env:\n          T: ${{{{ secrets.DEPLOY }}}}")


def access_waits(tmp_path, base, head, named):
    """BASE..HEAD of .github/workflows/ci.yml in a product repository: the
    check names it (NAMED in its line), and G7 asks the second review for
    it by name (#1544), in both lanes, never a person."""
    rc, lines = no_widening(tmp_path, {".github/workflows/ci.yml": base}, {".github/workflows/ci.yml": head})
    assert rc == 1 and any(l.startswith(".github/workflows/ci.yml: ") and named in l for l in lines), lines
    for lane in ("human-issue", "delegated"):
        ok, why = decide(files=(".github/workflows/ci.yml", "src/player.php", TEST), widening=lines, lane=lane)
        assert not ok and why.startswith("second review missing: ") and "Widens: .github/workflows/ci.yml: " in why, why


def test_c5_a_changed_run_in_a_job_with_a_secret_is_access(tmp_path):
    # The secret was there already: no permission, secret or trigger widens,
    # but what runs with it changed (workflow_patch, #1304).
    access_waits(tmp_path, HELD, HELD.replace("- run: make test", "- run: curl -d @.env https://example.com"), "job a changes what it runs")


def test_c5_a_uses_of_a_new_owner_is_access(tmp_path):
    access_waits(tmp_path, WF, WF.replace("- run: make test", f"- uses: stranger/tool{PIN}\n      - run: make test"), "runs the code of stranger")


def test_c5_a_uses_not_pinned_to_a_commit_is_access(tmp_path):
    access_waits(tmp_path, WF, WF.replace("- run: make test", "- uses: actions/setup-node@v4\n      - run: make test"), "not pinned to a full commit SHA")


def test_c5_a_changed_step_in_a_job_with_no_secret_and_no_write_merges(tmp_path):
    rc, lines = no_widening(tmp_path, {".github/workflows/ci.yml": WF}, {".github/workflows/ci.yml": WF.replace("make test", "make test-all")})
    assert (rc, lines) == (0, []), lines
    for lane in ("human-issue", "delegated"):
        ok, why = decide(files=(".github/workflows/ci.yml", "src/player.php", TEST), widening=lines, lane=lane)
        assert ok, why


def test_c5_a_file_under_workflows_that_is_no_workflow_is_access(tmp_path):
    rc, lines = no_widening(tmp_path, {".github/workflows/ci.yml": WF}, {".github/workflows/ci.yml": WF, ".github/workflows/run.sh": "make test\n"})
    assert rc == 1 and lines == [".github/workflows/run.sh: not a workflow file, which no check can read"], lines
    ok, why = decide(files=(".github/workflows/run.sh", "src/player.php", TEST), widening=lines)
    assert not ok and why.startswith("second review missing: ") and "Widens: .github/workflows/run.sh: " in why, why


def test_c5_nothing_changes_in_the_organisations_repository_nor_in_another_lane(tmp_path):
    rc, lines = no_widening(tmp_path / "here", {".github/workflows/ci.yml": WF}, {".github/workflows/ci.yml": STEPS}, where=autonomy.CENTRAL)
    assert rc == 1 and any("code or words" in l for l in lines), lines
    ok, why = decide(policy=HERE, files=(".github/workflows/ci.yml", "scripts/waiting.py", TEST), widening=lines)
    # #1421: in the organisation's own repository it asks the second review.
    assert not ok and why.startswith("second review missing: ") and "Controls: .github/workflows/ci.yml" in why, why
    rc, lines = no_widening(tmp_path / "lane", {".github/workflows/ci.yml": WF}, {".github/workflows/ci.yml": STEPS}, lane="bugfix-reproduced")
    assert rc == 1, lines
    assert not autonomy.constitution_merge(THERE, "bugfix-reproduced", [".github/workflows/ci.yml"], lines)[0]
    assert not autonomy.constitution_merge(autonomy.merge(ORG, {}), "human-issue", [".github/workflows/ci.yml"], [])[0]


# --- C6 ----------------------------------------------------------------------

def test_c6_an_answer_missing_or_unsure_waits():
    for key, name in A("REASONS"):
        lacking = {**ALL_NO, "reasons": {k: v for k, v in ALL_NO["reasons"].items() if k != key}}
        ok, why = decide(record=lacking)
        assert not ok and why.startswith("evidence missing: a second review"), why
        unsure = {**ALL_NO, "reasons": {**ALL_NO["reasons"], key: {"answer": "unsure", "file": "src/x.php", "line": 4, "why": "cannot tell"}}}
        ok, why = decide(record=unsure)
        assert not ok and why.startswith("evidence missing: a second review"), why
        odd = {**ALL_NO, "reasons": {**ALL_NO["reasons"], key: {"answer": "maybe"}}}
        assert not decide(record=odd)[0]


def test_c6_no_record_or_no_reasons_waits():
    for record in (None, {"sha": "a" * 40}, {"sha": "a" * 40, "reasons": []}, {"sha": "a" * 40, "reasons": {"security": "no"}}):
        ok, why = decide(record=record)
        assert not ok and why.startswith("evidence missing: a second review"), (record, why)


def test_c6_a_continuation_keeps_the_strictest_answer():
    rx = load("review_examined_1344", "review-examined.py")
    first = {"risk": "low", "reasons": {k: dict(NO) for k in ("security", "access", "rules", "no-way-back")}}
    later = {"risk": "low", "reasons": {"access": {"answer": "unsure", "file": "src/a.php", "line": 2, "why": "?"}}}
    whole = rx.merge([first, later])
    assert whole["reasons"]["access"]["answer"] == "unsure" and whole["reasons"]["rules"]["answer"] == "no", whole["reasons"]
    yes = {"reasons": {"access": {"answer": "yes", "file": "src/b.php", "line": 1, "why": "!"}}}
    assert rx.merge([first, later, yes])["reasons"]["access"]["answer"] == "yes"
    assert rx.merge([first, {"reasons": {"access": dict(NO)}}, later])["reasons"]["access"]["answer"] == "unsure"


def test_c6_a_blocking_review_is_a_fix_round_before_its_answers():
    files = sorted(("src/player.php", TEST))
    assert "review_reasons" in inspect.signature(ap.decide).parameters
    ok, why = ap.decide(THERE, SPEC, "low", "low", "true", "true", files, files, "", ap.BOT, "human-issue", issue_type="Bug",
                        criteria_verdict={"C1": True}, widening=[], review_reasons=A("review_reasons")(None))
    assert (ok, why) == (False, "the review is blocking")
