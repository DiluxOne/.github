"""One round of the autopilot at a time for each branch, whatever started it
(#1373): a fix round is keyed by the issue its branch works on, as a round
started from the issue is, so the two wait for each other; the round that
waited starts from the branch's head and answers what is still pending."""
from steps import EXPR, evaluate, run, step, workflow

# The rounds of a pull request's fix: (workflow, job).
FIX_CALLERS = (
    ("org-pull-request.yml", "autopilot-fix"),
    ("org-pull-request.yml", "autopilot-queue"),
    ("pull-request.yml", "autopilot-fix"),
    ("pull-request-edited.yml", "autopilot-fix"),
)
CALLER_FILES = sorted({wf for wf, _ in FIX_CALLERS})


def key_of(wf, branch, tmp_path):
    """What WF's `autopilot-key` job says the round is of, for BRANCH."""
    s = step(wf, "key", job="autopilot-key")
    ran = run(s, tmp_path, env={"HEAD_REF": branch}, central=False)
    assert ran.code == 0, ran.stderr
    return ran.output.get("issue", "")


def group(inputs):
    """autopilot.yml's concurrency group for a call with INPUTS."""
    conc = workflow("autopilot.yml")["concurrency"]
    assert conc["cancel-in-progress"] is False
    ctx = {"github.repository": "o/r"}
    ctx.update({f"inputs.{k}": "" for k in ("mode", "issue", "pr", "round-of", "description-ok", "central-ref")})
    ctx.update({f"inputs.{k}": v for k, v in inputs.items()})
    return EXPR.sub(lambda m: str(evaluate(m.group(1), ctx)), conc["group"])


def caller_inputs(wf, job, key, pr="326"):
    """The inputs WF's JOB passes to autopilot.yml, its expressions read with
    the key job's output KEY and the pull request PR."""
    ctx = {"needs.autopilot-key.outputs.issue": key, "github.event.pull_request.number": pr}
    out = {}
    for name, value in (workflow(wf)["jobs"][job].get("with") or {}).items():
        if name not in ("mode", "pr", "round-of"):
            continue
        text = str(value)
        whole = EXPR.fullmatch(text.strip())
        if whole and whole.group(1).startswith("format("):
            out[name] = pr
        else:
            out[name] = EXPR.sub(lambda m: str(evaluate(m.group(1), ctx)), text)
    return out


def test_c1_the_key_job_reads_the_issue_from_the_branch(tmp_path):
    for i, wf in enumerate(CALLER_FILES):
        assert key_of(wf, "feat/287-x", tmp_path / str(i)) == "287", wf
        assert key_of(wf, "fix!/287-two-words", tmp_path / f"{i}b") == "287", wf


def test_c1_a_fix_round_waits_for_the_issues_continue_round(tmp_path):
    key = key_of("pull-request.yml", "feat/287-x", tmp_path)
    continue_round = group({"mode": "continue", "issue": "287"})
    for wf, job in FIX_CALLERS:
        fix_round = group(caller_inputs(wf, job, key))
        assert fix_round == continue_round == "autopilot-o/r-287", (wf, job, fix_round)


def test_c1_the_key_job_reads_nothing_and_holds_nothing():
    for wf in CALLER_FILES:
        jobs = workflow(wf)["jobs"]
        assert "autopilot-key" in jobs, wf
        job = jobs["autopilot-key"]
        assert job.get("permissions") == {}, wf
        s = step(wf, "key", job="autopilot-key")
        # The branch is untrusted text: through env, never in the script.
        assert "head.ref" in str(s["env"]["HEAD_REF"]), wf
        assert "${{" not in s["run"], wf
        for st in job["steps"]:
            assert "uses" not in st, wf
            assert "secrets" not in str(st), wf
        assert "issue" in job["outputs"], wf


def test_c2_every_fix_caller_passes_the_branchs_issue():
    for wf, job in FIX_CALLERS:
        j = workflow(wf)["jobs"][job]
        needs = j["needs"] if isinstance(j["needs"], list) else [j["needs"]]
        assert "autopilot-key" in needs, (wf, job)
        assert j["with"]["round-of"] == "${{ needs.autopilot-key.outputs.issue }}", (wf, job)
        # It runs when the key job did, whatever the gates before it did.
        assert j["if"].startswith("always()"), (wf, job)


def test_c2_a_round_that_waited_starts_from_the_branchs_head(tmp_path):
    s = step("autopilot.yml", "The working tree", job="work")
    # Never the event's commit: the branch as it is when the round starts.
    text = str(s)
    for sha in ("github.sha", "head.sha", "head_sha", "GITHUB_SHA"):
        assert sha not in text, sha
    ran = run(s, tmp_path, central=False, stubs={"git": "true", "base64": "echo x", "sleep": "true"},
              env={"TOKEN": "t", "BRANCH": "feat/287-x", "DEFAULT": "main", "REPRO_TEST": "",
                   "GITHUB_SERVER_URL": "https://github.com", "DX_BOT_LOGIN": "b", "DX_BOT_ID": "1"})
    assert ran.code == 0, ran.stderr
    git = ran.of("git")
    fetch = next(i for i, c in enumerate(git) if "fetch" in c)
    assert "+refs/heads/*:refs/remotes/origin/*" in git[fetch]
    checkout = git.index(["checkout", "-q", "-B", "feat/287-x", "origin/feat/287-x"])
    # The fetch is the round's own, when it starts, before the checkout.
    assert fetch < checkout
