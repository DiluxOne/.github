"""#1544 C5: a workflow patch that adds a permission the accepted issue
asks for by name is pushed to the pull request, and the second review is
asked for it. `workflows-check` reads the issue's PRD, which counts only
when its seal holds (receipts.py verify-prd); each widening line of
`no-widening.py workflow-patch` is named when its name (a permission as
`scope: write`, a secret, a trigger) is a whole token of the PRD's Scope
or Acceptance criteria. Being named only lets the patch reach the pull
request: at the head, G7 sees the same widening and asks the second
review whether the issue asks for it."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests" / "workflows"))
from accepted_fx import seal  # noqa: E402
from test_autopilot_workflow_widening import WRITE, Round, board, repo_with, widening  # noqa: E402


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


autonomy = load("autonomy_1544_c5", "autonomy.py")
ap = load("autopilot_1544_c5", "autopilot.py")
PRD = """### Problem

The nightly build cannot push its report.

### Scope

- The nightly job gets `contents: write` to push its report to the branch.

### Out of scope

- Nothing else.

### Acceptance criteria

- C1: Given the nightly run, when it ends, then its report is pushed.

### Criticality

Normal
"""
LINE = ".github/workflows/nightly.yml: job build gets contents it did not have"


def test_c5_a_permission_the_prd_names_is_named():
    assert ap.workflows_named([LINE], PRD) == [LINE]
    assert ap.workflows_named([".github/workflows/nightly.yml: the workflow's permissions raised (contents)"], PRD) != []
    # Named only in the Scope or the Acceptance criteria, as a whole token.
    elsewhere = PRD.replace("`contents: write`", "a write").replace("Nothing else.", "`contents: write`")
    assert ap.workflows_named([LINE], elsewhere) == []
    assert ap.workflows_named([LINE], PRD.replace("`contents: write`", "`subcontents: write`")) == []
    assert ap.workflows_named([LINE], PRD.replace("`contents: write`", "`contents: read`")) == []


def test_c5_a_secret_and_a_trigger_named_by_the_prd_are_named():
    prd = PRD.replace("`contents: write`", "`secrets.DEPLOY_KEY` and a `workflow_dispatch` trigger")
    lines = [".github/workflows/nightly.yml: job build reads or passes DEPLOY_KEY",
             ".github/workflows/nightly.yml: a new workflow_dispatch trigger"]
    assert ap.workflows_named(lines, prd) == lines
    assert ap.workflows_named([".github/workflows/nightly.yml: job build reads or passes OTHER_KEY"], prd) == []


def test_2050_a_secret_passed_to_a_called_workflow_is_named_by_its_key():
    # `(passes X)` is the key a secret is passed under: read as the name X,
    # and every name of the line must still be one the PRD asks for.
    at = ".github/workflows/nightly.yml: job build reads or passes "
    prd = PRD.replace("`contents: write`", "`DEPLOY_KEY`")
    both = PRD.replace("`contents: write`", "`DEPLOY_KEY` and `secrets.OTHER_KEY`")
    for line in (at + "(passes DEPLOY_KEY), DEPLOY_KEY", at + "(passes DEPLOY_KEY)"):
        assert ap.workflows_named([line], prd) == [line], line
        assert ap.workflows_named([line], PRD) == [], line
    # One secret passed under the name of another: both must be named.
    for line in (at + "(passes DEPLOY_KEY), OTHER_KEY", at + "(passes OTHER_KEY), DEPLOY_KEY"):
        assert ap.workflows_named([line], prd) == [], line
        assert ap.workflows_named([line], both) == [line], line


def test_2050_what_is_not_wholly_a_passed_key_has_no_name():
    at = ".github/workflows/nightly.yml: job build reads or passes "
    prd = PRD.replace("`contents: write`", "`DEPLOY_KEY`, (inherit), (every secret), passes")
    for keys in ("(every secret), (passes DEPLOY_KEY), DEPLOY_KEY", "(inherit), DEPLOY_KEY", "(every secret)", "(inherit)",
                 "(passes DEPLOY_KEY", "passes DEPLOY_KEY)", "(passes )", "(passes)", "(passes DEPLOY_KEY) x", "x (passes DEPLOY_KEY)",
                 "(passes (passes DEPLOY_KEY))", "(passes DEPLOY_KEY DEPLOY_KEY)", "(passes DEPLOY.KEY)", "(passes DEPLOY_KEY),"):
        assert ap.workflows_named([at + keys], prd) == [], keys


def test_c5_what_has_no_name_is_never_named():
    prd = PRD + "\nsomeone/action@v1 attacker contents: write\n"
    for line in (".github/workflows/nightly.yml: someone/action@v1 is not pinned to a full commit SHA",
                 ".github/workflows/nightly.yml: attacker/x@" + "d" * 40 + " runs the code of attacker, which no workflow here uses yet",
                 ".github/workflows/nightly.yml: job build is new code that holds a secret or a write permission",
                 ".github/workflows/nightly.yml: job build changes what it runs, and holds a secret or a write permission",
                 ".github/workflows/run.sh: not a workflow file, which no check can read",
                 ".github/workflows/nightly.yml: job build reads or passes (inherit)",
                 ".github/workflows/nightly.yml: job build gets * it did not have",
                 "the check could not tell (exit 2): boom"):
        assert ap.workflows_named([line], prd) == [], line


def accepted_round(tmp_path, monkeypatch, body=PRD, sealed=PRD, labels=("accepted",)):
    r = Round(tmp_path, monkeypatch, WRITE)
    seal(r.fx, 7, sealed)
    fake = ap_gh = r.ap.gh

    def gh(*args, **kw):
        if args[:3] == ("issue", "view", "7"):
            return __import__("json").dumps({"body": body, "labels": [{"name": n} for n in labels]})
        return fake(*args, **kw)
    monkeypatch.setattr(r.ap, "gh", gh)
    del ap_gh
    return r


def test_c5_the_named_patch_is_pushed_and_kept_on_the_board(tmp_path, monkeypatch):
    r = accepted_round(tmp_path, monkeypatch)
    assert r.check() == 0
    o = r.outputs()
    assert o.get("go") == "true", (o, board(r.fx, 8))
    st = board(r.fx, 8)
    assert any("contents" in line for line in st["workflows_asked"]["lines"]), st
    assert "workflows_refused" not in st
    assert r.push() == 0
    [(branch, _)] = r.pushed
    assert branch == "feat/7-daily"
    assert "needs-human" not in r.labels["7"] + r.labels["8"]


def test_c5_an_edited_prd_does_not_count(tmp_path, monkeypatch):
    edited = PRD.replace("C1: Given", "C1: Given anything,")
    r = accepted_round(tmp_path, monkeypatch, body=edited, sealed=PRD)
    assert r.check() == 0
    assert r.outputs().get("go") != "true" and r.pushed == []
    assert "workflows_refused" in board(r.fx, 8)


def test_c5_a_policy_lanes_issue_names_nothing(tmp_path, monkeypatch):
    # Only a person's accepted issue (PERSON_LANES): an issue of a policy
    # lane is refused as before, whatever its PRD names.
    r = accepted_round(tmp_path, monkeypatch, labels=("accepted", "lane:platform"))
    assert r.check() == 0
    assert r.outputs().get("go") != "true" and r.pushed == []
    assert "workflows_refused" in board(r.fx, 8)
    assert ap.workflows_may_name({"where": "o/r"}, ["accepted", "lane:delegated"]) is True


def test_c5_the_organisations_own_repository_names_nothing(tmp_path, monkeypatch):
    # Only in a product: in DiluxOne/.github the engine's path (#1421)
    # stays, and the named patch is refused as before.
    r = accepted_round(tmp_path, monkeypatch)
    engine = autonomy.merge(autonomy.load(str(ROOT / "policy" / "autonomy.yml")), {}, "DiluxOne/.github")
    monkeypatch.setattr(r.ap.autonomy, "policy_in_force", lambda: engine)
    assert r.check() == 0
    assert r.outputs().get("go") != "true" and r.pushed == []
    assert "workflows_refused" in board(r.fx, 8)


def test_c5_at_the_head_the_second_review_is_asked(tmp_path, monkeypatch):
    repo, base, head, _ = repo_with(tmp_path, WRITE)
    import os
    import subprocess
    env = {k: v for k, v in os.environ.items() if k not in ("REPO_AUTONOMY", "ORG_AUTONOMY")}
    env["GITHUB_REPOSITORY"] = "DiluxOne/diluxone-fm"
    run = subprocess.run([sys.executable, str(ROOT / "scripts/no-widening.py"), "check", base, head, "human-issue"],
                         cwd=repo, capture_output=True, text=True, env=env)
    lines = [l for l in run.stdout.splitlines() if l.strip()]
    assert run.returncode == 1 and any("contents" in l for l in lines), run.stdout + run.stderr
    there = autonomy.merge(autonomy.load(str(ROOT / "policy" / "autonomy.yml")), {}, "DiluxOne/diluxone-fm")
    files = [".github/workflows/nightly.yml"]
    assert ap.second_review_asked(there, files, [], [], None, widening=lines) is True
    asks = autonomy.engine_asks(there, files, lines)
    assert any(a.startswith("Widens: .github/workflows/nightly.yml: ") and "contents" in a for a in asks), asks
    assert widening(repo, base, head)[0] == 1
