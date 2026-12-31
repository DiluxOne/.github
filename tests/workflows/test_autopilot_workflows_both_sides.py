"""#1338: a round merges `main` into an autopilot branch that already
carries a workflow change the engine pushed (#1304), and `main` changed
another workflow (the organisation's sync). git's own merge keeps
workflows from both sides, which the work job's token may not write, so
`api-commit.py` refused it (#1322) and the pull request got `needs-human`.
Now `workflows_split` makes such a merge again on `main`'s workflows, the
apply job pushes every commit in order with no workflow path, and the
branch's part goes into the round's workflow patch, which the `workflows`
job checks with `no-widening.py workflow-patch` and pushes itself. Real
git repositories; GitHub stood in by a bare one (tests/repro/test_issue_1320.py's
stand-in), which refuses any tree entry under `.github/workflows/` outside
the engine's repository, as GitHub does for the bot's token."""
import importlib.util
import json
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


R1320 = _load("repro_1320_helpers_1338", ROOT / "tests/repro/test_issue_1320.py")
GitHub, Repo, git = R1320.GitHub, R1320.Repo, R1320.git

CI = ".github/workflows/plugin-checks.yml"
ISSUES = ".github/workflows/issues.yml"
CI_BASE = """name: Plugin checks
on:
  pull_request:
permissions:
  contents: read
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - run: echo php 8.2
      - run: make one
      - run: make two
      - run: make three
      - run: make four
      - run: make test
"""
ISSUES_BASE = """name: Issues
on:
  issues:
permissions:
  contents: read
jobs:
  triage:
    runs-on: ubuntu-latest
    steps:
      - run: echo triage
"""


@pytest.fixture(autouse=True)
def no_engine(monkeypatch):
    monkeypatch.delenv("ENGINE", raising=False)
    monkeypatch.setenv("DX_BOT_LOGIN", "dilux-bot")
    monkeypatch.setenv("DX_BOT_ID", "1")


def both_sides(tmp, branch_ci=None, before=True, after=True):
    """The shape of DiluxOne/diluxone-mail-wordpress#107: `main` has two
    workflows; the branch on GitHub changes plugin-checks.yml (PHP 8.3, the
    change the engine pushed); `main` then changes issues.yml and another
    line of plugin-checks.yml. A round commits (`before`), merges `main`
    cleanly, commits again (`after`). Returns (repo, the branch on GitHub,
    main, the round's last commit)."""
    r = Repo(tmp)
    r.commit("chore: base", {"a.txt": "a\n", CI: CI_BASE, ISSUES: ISSUES_BASE})
    git(r.work, "push", "-q", "origin", "main")
    r.checkout("-b", "feat/107-x")
    r.commit("feat: the branch's work (C1)", {"b.txt": "b\n"})
    r.commit("chore(autopilot): apply the workflow patch",
             {CI: branch_ci if branch_ci is not None else CI_BASE.replace("php 8.2", "php 8.3")})
    git(r.work, "push", "-q", "origin", "feat/107-x")
    branch = r.head()
    r.checkout("main")
    main = r.commit("chore: sync the workflows", {"m.txt": "m\n", ISSUES: ISSUES_BASE.replace("echo triage", "echo triage v2"),
                                                  CI: CI_BASE.replace("make test", "make test-all")})
    git(r.work, "push", "-q", "origin", "main")
    r.checkout("feat/107-x")
    if before:
        r.commit("feat: before the merge (C2)", {"c.txt": "c\n"})
    git(r.work, "merge", "-q", "--no-edit", "main")
    if after:
        r.commit("feat: after the merge (C3)", {"d.txt": "d\n"})
    git(r.work, "fetch", "-q", "origin")
    return r, branch, main, r.head()


def round_of(tmp, **kw):
    """The apply job's part of a round (workflows-split, then api-commit.py
    push with the work job's token, then the `workflows` job's check and
    commit of the patch on the pushed head): a dict of what each step gave,
    never raising, so the base fails on an assertion."""
    ap = _load("autopilot_1338", ROOT / "scripts/autopilot.py")
    commit = _load("api_commit_1338", ROOT / "scripts/api-commit.py")
    r, branch, main, new = both_sides(tmp, **kw)
    out = {"repo": r, "branch": branch, "main": main, "new": new, "api": GitHub(r.origin, tmp)}
    try:
        head, patch = ap.workflows_split("origin/feat/107-x", new, cwd=str(r.work))
    except RuntimeError as exc:
        out["refused"] = f"split: {exc}"
        return out
    out["patch"] = patch.decode("utf-8")
    git(r.work, "checkout", "-q", "-B", "feat/107-x", head)
    try:
        out["pushed"] = commit.push("o/r", "feat/107-x", api=out["api"], cwd=str(r.work))
    except RuntimeError as exc:
        out["refused"] = str(exc)
        return out
    # The `workflows` job: a clone of the pushed head, the patch applied and
    # committed there with git alone, then checked against that head.
    work = tmp / "head"
    git(tmp, "clone", "-q", str(r.origin), str(work))
    git(work, "checkout", "-q", "--detach", out["pushed"])
    if out["patch"]:
        out["applied"] = ap.workflows_commit(str(work), out["patch"], 107)
        out["widening"] = ap.workflows_widening(str(work), out["pushed"], out["applied"])
    else:
        out["applied"], out["widening"] = out["pushed"], ([], 0)
    out["work"] = work
    return out


# --- C1: the merge is pushed, both parents, the same tree in the end ---------

def test_c1_a_merge_with_workflows_from_both_sides_is_pushed_and_ends_at_the_same_tree(tmp_path):
    got = round_of(tmp_path)
    assert "refused" not in got, got.get("refused")
    r, origin = got["repo"], got["repo"].origin
    merges = [c for c in git(origin, "rev-list", "--merges", f"{got['branch']}..{got['pushed']}").split()]
    assert len(merges) == 1
    assert git(origin, "rev-parse", f"{merges[0]}^2").strip() == got["main"]
    assert git(origin, "merge-base", "--is-ancestor", got["branch"], merges[0]).strip() == ""
    # The engine's push of the patch leaves the branch at the local tree.
    assert got["widening"] == ([], 0), got["widening"]
    assert git(got["work"], "rev-parse", f"{got['applied']}^{{tree}}").strip() == r.head(f"{got['new']}^{{tree}}")


# --- C2: both sides changed the same file: the pushed file has both ---------

def test_c2_the_same_workflow_changed_on_both_sides_has_both_changes_once_pushed(tmp_path):
    got = round_of(tmp_path)
    assert "refused" not in got, got.get("refused")
    # The merge as the apply job pushed it holds main's file; the patch
    # holds the branch's line alone, and the engine's push both.
    merge = git(got["repo"].origin, "rev-list", "--merges", "-n", "1", got["pushed"]).strip()
    assert git(got["repo"].origin, "show", f"{merge}:{CI}") == CI_BASE.replace("make test", "make test-all")
    assert [p for p, _ in patch_files(got["patch"])] == [CI]
    pushed = git(got["work"], "show", f"{got['applied']}:{CI}")
    assert "echo php 8.3" in pushed and "make test-all" in pushed and "php 8.2" not in pushed
    assert git(got["work"], "show", f"{got['applied']}:{ISSUES}") == ISSUES_BASE.replace("echo triage", "echo triage v2")


def patch_files(patch):
    return _load("autopilot_1338_files", ROOT / "scripts/autopilot.py").workflows_files(patch)


# --- C3: the round's other commits, before and after the merge, in order ----

def test_c3_the_commits_before_and_after_the_merge_reach_the_branch_in_order(tmp_path):
    got = round_of(tmp_path)
    assert "refused" not in got, got.get("refused")
    origin = got["repo"].origin
    line = git(origin, "log", "--first-parent", "--reverse", "--format=%s", f"{got['branch']}..{got['pushed']}").splitlines()
    assert line[0] == "feat: before the merge (C2)"
    assert line[1].startswith("Merge branch 'main'")
    assert line[2] == "feat: after the merge (C3)"
    assert len(line) == 3
    for f, text in (("c.txt", "c\n"), ("d.txt", "d\n"), ("m.txt", "m\n"), ("b.txt", "b\n")):
        assert git(origin, "show", f"{got['pushed']}:{f}") == text


# --- C4: a widening in the branch's part is not pushed, and is named --------

WIDENINGS = {
    "trigger": (CI_BASE.replace("on:\n  pull_request:\n", "on:\n  pull_request:\n  push:\n"), "trigger"),
    "permission": (CI_BASE.replace("  contents: read\n", "  contents: write\n"), "contents"),
    "secret": (CI_BASE.replace("      - run: echo php 8.2\n", "      - run: echo php 8.2\n        env:\n          T: ${{ secrets.DEPLOY_TOKEN }}\n"),
               "DEPLOY_TOKEN"),
}


@pytest.mark.parametrize("kind", sorted(WIDENINGS))
def test_c4_a_merge_whose_workflows_widen_main_s_is_refused_naming_the_file(tmp_path, kind):
    branch_ci, named = WIDENINGS[kind]
    got = round_of(tmp_path, branch_ci=branch_ci)
    assert "refused" not in got, got.get("refused")
    lines, rc = got["widening"]
    assert rc != 0, lines
    assert any(l.startswith(f"{CI}:") and named in l for l in lines), lines
    # The workflows job refuses it: nothing of it is on the branch.
    assert git(got["repo"].origin, "rev-parse", "refs/heads/feat/107-x").strip() == got["pushed"]
    assert git(got["repo"].origin, "show", f"{got['pushed']}:{CI}") == CI_BASE.replace("make test", "make test-all")


# --- C5: the work job's token writes no workflow -----------------------------

@pytest.mark.parametrize("shape", [{}, {"before": False, "after": False}, {"branch_ci": WIDENINGS["trigger"][0]}])
def test_c5_no_request_of_the_apply_job_carries_a_workflow_path(tmp_path, shape):
    got = round_of(tmp_path, **shape)
    assert "refused" not in got, got.get("refused")
    workflows = [git(got["repo"].work, "show", f"{got['new']}:{p}").encode() for p in (CI, ISSUES)]
    assert got["api"].workflow_sent(workflows) == ([], False)
    assert all(m in ("GET", "POST", "PATCH") for m, _ in got["api"].calls)
    # The workflow write is the engine's: the patch alone, under .github/workflows/.
    ap = _load("autopilot_1338_c5", ROOT / "scripts/autopilot.py")
    assert got["patch"] and all(p.startswith(".github/workflows/") for p in ap.workflows_paths(got["patch"]))


# --- C6: no job gets a permission, secret or token it lacked ----------------

ENGINE_ONLY = "${{ github.repository == format('{0}/.github', github.repository_owner) && 'write' || '' }}"


def jobs_access():
    """Each job of autopilot.yml: its `permissions:`, the secrets it names,
    and the scopes of each App token it mints."""
    wf = yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8"))
    out = {}
    for name, job in wf["jobs"].items():
        apps = [{k: v for k, v in (s.get("with") or {}).items() if k.startswith("permission-")}
                for s in job.get("steps") or [] if "create-github-app-token" in str(s.get("uses", ""))]
        out[name] = {"permissions": job.get("permissions"), "secrets": sorted(set(re.findall(r"secrets\.([A-Z0-9_]+)", json.dumps(job)))),
                     "apps": apps}
    return wf.get("permissions"), out


def test_c6_no_job_gets_a_permission_secret_or_token_it_did_not_have():
    top, jobs = jobs_access()
    assert top == {}
    # #1400: the model's tokens, all ten, which only the chooser's step names.
    model = sorted(["ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN"] + [f"CLAUDE_CODE_OAUTH_TOKEN_{n}" for n in range(2, 11)])
    # The jobs that run the agent hold no App key and read the code alone.
    for agent in ("spec", "work"):
        assert jobs[agent] == {"permissions": {"contents": "read"}, "secrets": model, "apps": []}
    assert jobs["verify"] == {"permissions": {"contents": "read"}, "secrets": [], "apps": []}
    # A token that may write workflows: the `workflows` job's, after the
    # check, and the apply job's in the organisation's own repository alone.
    writers = {(name, i, app["permission-workflows"]) for name, j in jobs.items() for i, app in enumerate(j["apps"]) if "permission-workflows" in app}
    assert writers == {("workflows", 1, "write"), ("apply", 0, ENGINE_ONLY)}
    assert jobs["workflows"]["apps"] == [
        {"permission-contents": "read", "permission-issues": "write", "permission-pull-requests": "write"},
        {"permission-contents": "write", "permission-workflows": "write"}]
    bot = {"permission-actions": "read", "permission-checks": "read", "permission-contents": "write",
           "permission-issues": "write", "permission-pull-requests": "write"}
    # #1439 C5: and, for an agent's step that ran out of time, the runner
    # pool's queue read across the organisation: runs and jobs alone.
    assert jobs["apply"]["apps"] == [{**bot, "permission-workflows": ENGINE_ONLY}, bot,
                                     {"permission-actions": "read", "permission-metadata": "read"}]
    for name in ("where", "prep", "draft", "apply", "workflows", "rate-limited"):
        assert jobs[name]["permissions"] == {} and jobs[name]["secrets"] == ["DILUX_BOT_PRIVATE_KEY"], name
    # #1357: the split's model reads the code, and the issue's body the draft
    # job hands it, with no key and no `issues:`;
    # its parts are opened by a job with the key and no model.
    assert jobs["split"] == {"permissions": {"contents": "read"}, "secrets": model, "apps": []}
    # #2062: so do the agents that check what the Spec says of the code.
    assert jobs.get("refute") == {"permissions": {"contents": "read"}, "secrets": model, "apps": []}
    # #1369: in a family, the list read, every repository's metadata read,
    # and, for the opening alone, the parts' repositories with the same
    # two as the job's own token; a private split left half open reads its
    # record first, with a token that only reads the record's home.
    assert jobs["parts"] == {"permissions": {}, "secrets": ["DILUX_BOT_PRIVATE_KEY"], "apps": [
        {"permission-contents": "read", "permission-issues": "write"}, {"permission-actions": "write", "permission-metadata": "read"},
        {"permission-contents": "read"}, {"permission-metadata": "read"}, {"permission-contents": "read", "permission-issues": "read"},
        {"permission-contents": "read", "permission-issues": "write"}]}
    # #1786: the workflow patch's second review holds the model's tokens and
    # a token that only reads; the job that pushes holds none of the model's.
    assert jobs.get("workflows-review") == {"permissions": {}, "secrets": sorted(model + ["DILUX_BOT_PRIVATE_KEY"]), "apps": [
        {"permission-contents": "read", "permission-issues": "read", "permission-pull-requests": "read"}]}
    assert set(jobs) == {"where", "prep", "spec", "refute", "draft", "split", "parts", "work", "verify", "apply", "workflows-review", "workflows",
                         "rate-limited"}


# --- #1439: the runner pool's read-only token, and no other ------------------
# The maintainer approved one new token on #1776 (option a): minted over the
# whole installation from DILUX_BOT_PRIVATE_KEY with `actions: read` and
# `metadata: read` and nothing else, in the sweep's `pool` job and in
# autopilot.yml's end (`apply`). The other tokens over the whole installation
# stay as they were before #1439 (BEFORE_1439), and no other is let in.

POOL_TOKEN = {"client-id": "${{ vars.DILUX_BOT_CLIENT_ID }}", "private-key": "${{ secrets.DILUX_BOT_PRIVATE_KEY }}",
              "owner": "${{ github.repository_owner }}", "permission-actions": "read", "permission-metadata": "read"}
POOL_PLACES = {("autopilot-sweep.yml", "pool"), ("autopilot.yml", "apply")}
BEFORE_1439 = {
    ("autopilot-sweep.yml", "repos"): {"permission-issues": "read", "permission-pull-requests": "read", "permission-metadata": "read"},
    ("autopilot-sweep.yml", "sweep"): {"permission-metadata": "read"},
    ("autopilot.yml", "draft"): {"permission-metadata": "read"},
    ("autopilot.yml", "parts"): {"permission-metadata": "read"}}


def pool_token_problems(workflows):
    """What breaks the approval in WORKFLOWS ({file: parsed yaml}): every
    App token that names no repository is either the runner pool's, exactly
    POOL_TOKEN in a job of POOL_PLACES (one there, and the pool job holds
    nothing else), or the one its job had before #1439. Returns the
    problems."""
    found, problems = set(), []
    for file, wf in workflows.items():
        for name, job in (wf.get("jobs") or {}).items():
            for step in job.get("steps") or []:
                if "create-github-app-token" not in str(step.get("uses", "")):
                    continue
                with_ = {k: str(v).strip() for k, v in (step.get("with") or {}).items()}
                if "repositories" in with_:
                    continue
                perms = {k: v for k, v in with_.items() if k.startswith("permission-")}
                if BEFORE_1439.get((file, name)) == perms:
                    continue
                if with_ != POOL_TOKEN:
                    problems.append(f"{file} job `{name}`: a token over the whole installation with {perms or 'every permission'}")
                elif (file, name) not in POOL_PLACES:
                    problems.append(f"{file} job `{name}`: the runner pool's token outside the jobs it was approved for")
                elif (file, name) in found:
                    problems.append(f"{file} job `{name}`: the runner pool's token twice")
                else:
                    found.add((file, name))
    problems += [f"{f} job `{n}`: the runner pool's token is missing" for f, n in sorted(POOL_PLACES - found)]
    pool = (workflows.get("autopilot-sweep.yml") or {}).get("jobs", {}).get("pool")
    if pool is not None:
        secrets = sorted(set(re.findall(r"secrets\.([A-Z0-9_]+)", json.dumps(pool))))
        if pool.get("permissions") != {} or secrets != ["DILUX_BOT_PRIVATE_KEY"]:
            problems.append(f"autopilot-sweep.yml job `pool`: permissions {pool.get('permissions')}, secrets {secrets}")
    return problems


def _shipped():
    return {f: yaml.safe_load((ROOT / ".github/workflows" / f).read_text(encoding="utf-8")) for f in ("autopilot-sweep.yml", "autopilot.yml")}


def _token_steps(wf, job):
    return [s for s in wf["jobs"][job]["steps"] if "create-github-app-token" in str(s.get("uses", ""))]


def test_1439_the_runner_pools_token_is_the_approved_one_and_no_other():
    assert pool_token_problems(_shipped()) == []
    # The end mints it only for an agent's step that ran out of time.
    end = [s for s in _token_steps(_shipped()["autopilot.yml"], "apply") if "repositories" not in (s.get("with") or {})]
    assert len(end) == 1 and "needs.work.outputs.timed-out == 'true'" in end[0]["if"]


@pytest.mark.parametrize("change", ["wider", "write", "repository-key", "elsewhere", "twice", "gone", "pool-secret", "pool-permission", "older-wider"])
def test_1439_anything_beyond_the_approved_token_is_refused(change):
    wfs = _shipped()
    sweep, ap = wfs["autopilot-sweep.yml"], wfs["autopilot.yml"]
    pool = _token_steps(sweep, "pool")[0]
    if change == "wider":
        pool["with"]["permission-contents"] = "read"
    elif change == "write":
        pool["with"]["permission-actions"] = "write"
    elif change == "repository-key":
        pool["with"]["private-key"] = "${{ secrets.OTHER_KEY }}"
    elif change == "elsewhere":
        sweep["jobs"]["sweep"]["steps"].insert(0, json.loads(json.dumps(pool)))
    elif change == "twice":
        ap["jobs"]["apply"]["steps"].insert(0, json.loads(json.dumps(pool)))
    elif change == "gone":
        sweep["jobs"]["pool"]["steps"].remove(pool)
    elif change == "pool-secret":
        sweep["jobs"]["pool"]["env"] = {"X": "${{ secrets.ANTHROPIC_API_KEY }}"}
    elif change == "pool-permission":
        sweep["jobs"]["pool"]["permissions"] = {"actions": "read"}
    elif change == "older-wider":
        repos = [t for t in _token_steps(sweep, "repos") if "repositories" not in t["with"]][0]
        repos["with"]["permission-actions"] = "read"
    assert pool_token_problems(wfs) != []


def test_1439_the_suppressions_cover_the_runner_pools_token_alone():
    # zizmor's github-app finding sits on a token's `owner:` line, and a
    # suppression names the fingerprint of that line: each of the two
    # entries of #1439 must match the pool token's line and no other.
    import hashlib
    fp = lambda line: hashlib.sha1(" ".join(line.split()).encode()).hexdigest()[:12]
    entries = yaml.safe_load((ROOT / ".github/review-suppressions.yml").read_text(encoding="utf-8"))["suppressions"]
    for file in ("autopilot-sweep.yml", "autopilot.yml"):
        mine = [e for e in entries if e["rule"] == "zizmor.github-app" and e["file"] == f".github/workflows/{file}"]
        assert len(mine) == 1, file
        lines = (ROOT / ".github/workflows" / file).read_text(encoding="utf-8").splitlines()
        hits = [l.strip() for l in lines if fp(l) == mine[0]["fingerprint"]]
        assert hits == ["owner: ${{ github.repository_owner }} # the runner pool's read, across the organisation (#1439)"], (file, hits)
