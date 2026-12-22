"""#1438: one predicate of acceptance, read by every path that starts or
resumes work (the triage's `unblock` and `edit-start`, the sweep's core
queue and its missed start): `autopilot.py accepted`, whose pure core is
`acceptance(lane, why, seal)`. An issue is accepted when which_lane gives it
a lane (a person's `accepted`, a lane autonomy.lane_accepts verifies, its
parent for the delegated lane, an own-Bug seal) and its seal matches; a
delegated sub-issue still unsealed is accepted too (nothing seals it before
its first run). No path reads the retired `accepted-by:policy`.

Driven through the workflows' steps with a stub `gh` (tests/workflows/
steps.py) and the receipts' fixture."""
import importlib.util
import json
import os
import subprocess
import sys

from accepted_fx import graphql_case, person_issue, seal, sub_issue, write_issues
from steps import ROOT, run, step

TRIAGE = "issue-triage.yml"
AUTOPILOT = ROOT / "scripts" / "autopilot.py"


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_one_predicate", AUTOPILOT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def accepted(tmp_path, number, issues, sealed=()):
    """`autopilot.py accepted` for NUMBER, with ISSUES ({n: issue}) read
    through a stub gh and SEALED the issues whose PRD is sealed."""
    fx = tmp_path / "fx"
    fx.mkdir(parents=True, exist_ok=True)
    for n in sealed:
        seal(fx, n)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    (bin_dir / "gh").write_text('#!/bin/bash\ncase "$*" in\n' + graphql_case(write_issues(tmp_path, issues)) + "  *) exit 1 ;;\nesac\n")
    (bin_dir / "gh").chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "DX_"))}
    env.update(PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}", GITHUB_REPOSITORY="o/r", NUMBER=str(number), RECEIPTS_FIXTURE=str(fx))
    return subprocess.run([sys.executable, str(AUTOPILOT), "accepted"], env=env, capture_output=True, text=True, timeout=60)


# --- C1: a delegated sub-issue blocked by an open issue starts once the
# blocker closes as completed, with no person's step.

def test_c1_acceptance_takes_a_delegated_sub_issue_unsealed():
    ap = autopilot()
    assert hasattr(ap, "acceptance"), "scripts/autopilot.py has no acceptance"
    assert ap.acceptance("delegated", "a sub-issue of o/r#1", "unsealed")[0] is True
    assert ap.acceptance("delegated", "a sub-issue of o/r#1", "match")[0] is True
    # Any other lane needs its seal to match; a changed PRD is no acceptance.
    assert ap.acceptance("human-issue", "a person accepted it", "unsealed")[0] is False
    assert ap.acceptance("delegated", "a sub-issue of o/r#1", "changed")[0] is False
    assert ap.acceptance("human-issue", "a person accepted it", "")[0] is False
    assert ap.acceptance("human-issue", "a person accepted it", "match")[0] is True
    ok, why = ap.acceptance(None, "nobody accepted it", "match")
    assert ok is False and "nobody accepted it" in why


def test_c1_the_command_accepts_a_sub_issue_through_its_parent(tmp_path):
    done = accepted(tmp_path / "sub", 5, {5: sub_issue(5)})
    assert done.returncode == 0, done.stdout + done.stderr
    assert "delegated" in done.stdout
    # A person's issue, sealed, is accepted; unsealed it is not yet.
    assert accepted(tmp_path / "p", 6, {6: person_issue(6)}, sealed=[6]).returncode == 0
    assert accepted(tmp_path / "u", 6, {6: person_issue(6)}).returncode == 1
    # An issue with no `accepted`, no lane and no parent is not.
    none = accepted(tmp_path / "n", 8, {8: person_issue(8, labels=())}, sealed=[8])
    assert none.returncode == 1, none.stdout + none.stderr
    # One that cannot be read is neither.
    assert accepted(tmp_path / "x", 9, {}).returncode == 2


def test_c1_the_unblock_step_starts_a_delegated_sub_issue(tmp_path):
    files = write_issues(tmp_path, {5: sub_issue(5)})
    gh = ('case "$*" in\n' + graphql_case(files) +
          '  *"issues/7/dependencies/blocking"*) echo \'o/r#5\' ;;\n'
          "esac\n")
    api = {"repos/o/r": {"private": False},
           "repos/o/r/issues/5/dependencies/blocked_by?per_page=100": [{"number": 7, "state": "closed", "state_reason": "completed"}],
           "repos/o/r/issues/7": {"number": 7, "state": "closed", "state_reason": "completed"},
           "repos/o/r/issues/7/sub_issues?per_page=100": []}
    fx = tmp_path / "api.json"
    fx.write_text(json.dumps(api), encoding="utf-8")
    ran = run(step(TRIAGE, "unblocked", job="unblock"), tmp_path / "run", stubs={"gh": gh},
              env={"GH_TOKEN": "t", "NUMBER": "7", "DX_BOT_APP": "dilux-bot", "GITHUB_REPOSITORY": "o/r",
                   "DX_API_FIXTURE": str(fx), "RECEIPTS_FIXTURE": str(tmp_path / "receipts")})
    assert ran.code == 0, ran.stdout + ran.stderr
    assert ran.output.get("start", "").split() == ["o/r#5"], ran.stdout + ran.stderr


def test_c1_the_edit_start_reads_the_predicate_not_labels():
    import yaml
    job = yaml.safe_load((ROOT / ".github" / "workflows" / TRIAGE).read_text(encoding="utf-8"))["jobs"]["edit-start"]
    assert "labels.*.name, 'accepted'" not in job["if"]
    assert "lane:release" in job["if"] and "edited" in job["if"]
    assert "autopilot.py accepted" in step(TRIAGE, "step", job="edit-start")["run"]


# --- C2: an issue accepted by a lane that waited on the core starts once
# the core frees.

SEARCH_EMPTY = '{"total_count": 0, "items": []}'


def sweep_world(tmp_path, issues, found, sealed=()):
    """The sweep's core pass of o/r: ISSUES ({n: issue}) read through a stub
    gh, FOUND ({qualifier: [n]}) what each search of the candidates gives,
    SEALED the issues whose PRD is sealed. Returns (gh's body, env)."""
    fx = tmp_path / "receipts"
    fx.mkdir(parents=True, exist_ok=True)
    for n in sealed:
        seal(fx, n)
    arms = "".join(f"  *search/issues*'{q}'*) echo '{json.dumps({'total_count': len(ns), 'items': [{'number': n, 'repository_url': 'https://api.github.com/repos/o/r'} for n in ns]})}' ;;\n"
                   for q, ns in found.items())
    gh = ('case "$*" in\n' + graphql_case(write_issues(tmp_path, issues)) + arms +
          f"  *search/issues*) echo '{SEARCH_EMPTY}' ;;\n"
          "  *'--json body'*) echo body ;;\n"
          "esac\n")
    env = {"GH_TOKEN": "t", "OWNER": "o", "REPO": "o/r", "GITHUB_REPOSITORY": "o/r", "RECEIPTS_FIXTURE": str(fx),
           "DX_BOT_APP": "dilux-bot", "DX_BOT_LOGIN": "dilux-bot[bot]"}
    return gh, env


def board_set(env, number, *pairs):
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / "receipts.py"), "state", "set", *pairs],
                          env={**os.environ, **env, "NUMBER": str(number)}, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr


def test_c2_the_candidates_name_every_lane_and_a_sub_issue():
    ap = autopilot()
    assert hasattr(ap, "accept_queries") and hasattr(ap, "candidates"), "scripts/autopilot.py has no accept_queries"
    pol = {"lanes": {"platform": {"accept": "policy"}, "delegated": {"accept": "policy", "origin": {"parent": "accepted-by-a-person"}},
                     "human-issue": {"accept": "human"}}}
    got = ap.accept_queries(pol)
    assert got == ['label:"accepted"', 'label:"lane:platform"', "has:parent-issue", 'label:"autopilot:continue"']
    assert not any("accepted-by:policy" in q for q in got)
    # The searches: every page read, a short one said.
    pages = {("q1", 1): {"total_count": 2, "items": [{"number": 5, "repository_url": "https://api.github.com/repos/o/r"}]},
             ("q2", 1): {"total_count": 0, "items": []}}
    found, short, failed = ap.candidates(["q1", "q2"], "repo:o/r", lambda q, p: pages[(q.split()[2], p)])
    assert found == [("o/r", 5)] and len(short) == 1 and "found 2" in short[0] and failed == []

    def broken(q, p):
        raise RuntimeError("HTTP 502")
    found, short, failed = ap.candidates(["q1"], "repo:o/r", broken)
    assert found == [] and "could not be searched" in short[0] and failed == short


def test_c2_a_sub_issue_waiting_on_the_core_starts_once_it_frees(tmp_path):
    gh, env = sweep_world(tmp_path, {5: sub_issue(5)}, {"has:parent-issue": [5]})
    board_set(env, 5, "core_wait=3")
    ran = run(step("autopilot-sweep.yml", "Bring each one in step", job="sweep"), tmp_path / "run", stubs={"gh": gh}, env=env)
    assert ran.code == 0, ran.stdout + ran.stderr
    assert ["issue", "edit", "5", "--repo", "o/r", "--add-label", "autopilot:continue"] in ran.of("gh"), ran.stdout + ran.stderr
    # Its candidates were searched from the policy: the sub-issue's among them.
    qs = [c[c.index("-f") + 1] for c in ran.of("gh") if "search/issues" in c]
    assert any("has:parent-issue" in q for q in qs) and not any("accepted-by:policy" in q for q in qs)


def test_c2_a_candidate_no_lane_accepts_does_not_start(tmp_path):
    loose = sub_issue(5)
    loose["parent"]["labels"] = {"nodes": []}
    gh, env = sweep_world(tmp_path, {5: loose}, {"has:parent-issue": [5]})
    board_set(env, 5, "core_wait=3")
    ran = run(step("autopilot-sweep.yml", "Bring each one in step", job="sweep"), tmp_path / "run", stubs={"gh": gh}, env=env)
    assert ran.code == 0, ran.stdout + ran.stderr
    assert not [c for c in ran.of("gh") if "autopilot:continue" in c], ran.stdout
    assert "o/r#5: its core is free, but it does not start" in ran.stdout


# --- C5: no path reads the retired `accepted-by:policy` (#804). Only the
# by-hand migration that takes it off (policy-receipts.{yml,py}) names it;
# a script's docstrings, comments and self-test may still say it is retired.

RETIRED = "accepted-by:policy"
MIGRATION = {"policy-receipts.yml", "policy-receipts.py"}


def code_strings(path):
    """The string literals of a script's code that hold RETIRED: neither a
    docstring nor in its self-test (a function named self_test, or nested
    in one). Comments are not code."""
    import ast
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs, tested = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                docs.add(id(first.value))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.lstrip("_").startswith("self_test"):
            tested |= {id(n) for n in ast.walk(node)}
    return [n.lineno for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and RETIRED in n.value and id(n) not in docs | tested]


def test_c5_no_workflow_or_script_reads_the_retired_label():
    workflows = [p.name for p in sorted((ROOT / ".github" / "workflows").glob("*.y*ml"))
                 if p.name not in MIGRATION and RETIRED in p.read_text(encoding="utf-8")]
    assert workflows == [], f"{RETIRED} is read in {workflows}"
    scripts = {p.name: code_strings(p) for p in sorted((ROOT / "scripts").glob("*.py")) if p.name not in MIGRATION}
    assert {k: v for k, v in scripts.items() if v} == {}, f"{RETIRED} is read in these scripts' code"


def test_c5_the_retired_label_is_still_recorded_and_migrated():
    # Its record and its migration stay: they are what takes it off.
    assert RETIRED in (ROOT / "labels.yml").read_text(encoding="utf-8")
    assert RETIRED in (ROOT / ".github" / "workflows" / "policy-receipts.yml").read_text(encoding="utf-8")
    assert RETIRED in (ROOT / "scripts" / "policy-receipts.py").read_text(encoding="utf-8")


# The sweep's `repos` job: a candidates search that fails is no short one.

def repos_step(tmp_path, search_arm):
    """The `repos` job's "The repositories" step, every search empty but
    the candidates' (SEARCH_ARM, the stub's body for `search/issues`)."""
    gh = ('case "$*" in\n'
          f"  *search/issues*) {search_arm} ;;\n"
          "  'search '*) ;;\n"
          "  *) exit 1 ;;\n"
          "esac\n")
    return run(step("autopilot-sweep.yml", "The repositories", job="repos"), tmp_path / "run", stubs={"gh": gh},
               env={"GH_TOKEN": "t", "OWNER": "o", "REPO": ""})


def test_a_failed_candidates_search_fails_the_repos_job(tmp_path):
    ran = repos_step(tmp_path, "echo 'HTTP 502' >&2; exit 1")
    assert ran.code == 4, ran.stdout + ran.stderr
    assert "could not be searched" in ran.stdout + ran.stderr
    assert "list" not in ran.output


def test_a_short_candidates_search_only_warns_in_the_repos_job(tmp_path):
    many = json.dumps({"total_count": 1500, "items": [{"number": 1, "repository_url": "https://api.github.com/repos/o/r"}]})
    ran = repos_step(tmp_path, f"echo '{many}'")
    assert ran.code == 0, ran.stdout + ran.stderr
    assert "gave less than it found" in ran.stdout
    assert json.loads(ran.output["list"]) == ["o/r"]
