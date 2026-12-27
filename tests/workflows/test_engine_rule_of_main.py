"""#1421 C6: a pull request that loosens the rule that decides its own
merge is decided by the rule of `main`, never by its own.

The maintainer's answer (Option 1, built on #1529): the verdict is
dilux-gate's check `Merge verdict`, required in the ruleset of `main` by
dilux-gate's `integration_id`, written by merge-verdict.yml, a
`workflow_run` job GitHub runs from `main`'s file, in the environment
`engine-merge`; no second verdict, App or environment. That job checks out
`main` alone, on `ubuntu-latest`, restores no cache, takes nothing the pull
request's run produced as true, reads the pull request from the API and
binds the verdict to its head SHA. G7's rule for the engine and the second
review run inside it. Until main's ruleset requires it, nothing here lets a
`person-only` change merge: G7 in the pull request's own run waits on the
verdict from `main` ("decided from main")."""
import importlib.util
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


autonomy = load("autonomy_1421_c6", "autonomy.py")
ap = load("autopilot_1421_c6", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
HERE = autonomy.merge(ORG, {}, autonomy.CENTRAL)
HEAD = "c" * 40
APP = 424242
SPEC = (ROOT / "tests" / "workflows" / "test_engine_controls_merge.py").read_text()
SPEC = re.search(r'SPEC = """(.*?)"""', SPEC, re.S).group(1)
# The change loosens the rule and the workflow that decide its own merge.
CHECK = ap.ENGINE_MERGE_CHECK
LOOSENS = sorted(["scripts/autopilot.py", ".github/workflows/auto-merge.yml", "policy/autonomy.yml",
                  "tests/workflows/test_waiting_board.py"])


def fn(mod, name):
    f = getattr(mod, name, None)
    assert f is not None, f"{name} is missing"
    return f


def second(asks, answer="yes", sha=HEAD):
    return {"sha": sha, "blocking": False, "proves": {}, "widens": [], "asked": {a: answer for a in asks}, "summary": ""}


def decide(files, record, **kw):
    return ap.decide(HERE, SPEC, "high", "medium", "false", "true", list(files), list(files), "", ap.BOT, "human-issue",
                     issue_type="Task", criteria_verdict={"C1": True}, sensitive=[], widening=[], head_sha=HEAD,
                     review_reasons=[], second_review=record, **kw)


# -- Only main's run is the source of the verdict -------------------------

def test_c6_only_a_workflow_run_from_the_default_branch_is_main():
    src = fn(ap, "engine_merge_source")
    assert src("workflow_run", "refs/heads/main", "main") is True
    assert src("workflow_run", "main", "main") is True
    for event, ref, default in (("pull_request", "refs/heads/main", "main"), ("pull_request_target", "refs/heads/main", "main"),
                                ("workflow_run", "refs/heads/feat/1-x", "main"), ("workflow_run", "refs/pull/7/merge", "main"),
                                ("workflow_run", "refs/heads/main", ""), ("", "", "")):
        assert src(event, ref, default) is False, (event, ref, default)


def test_c6_the_settings_exist_only_when_main_requires_the_apps_check():
    ready = fn(ap, "engine_merge_ready")
    check = CHECK
    rules = [{"type": "pull_request"},
             {"type": "required_status_checks", "parameters": {"required_status_checks": [
                 {"context": "Conventions"}, {"context": check, "integration_id": APP}]}}]
    assert ready(rules, str(APP)) is True
    # Another App's check of the same name, none, or no App: not ready.
    other = [{"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": check, "integration_id": 1}]}}]
    unbound = [{"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": check}]}}]
    for r, app in ((other, str(APP)), (unbound, str(APP)), ([], str(APP)), (rules, ""), (rules, "x"), (None, str(APP)), ("[]", str(APP))):
        assert ready(r, app) is False, (r, app)


# -- G7 in the pull request's own run never merges a control on its own rule

def test_c6_a_change_that_loosens_its_own_rule_waits_on_main():
    asks = autonomy.engine_asks(HERE, LOOSENS, [])
    assert asks, asks
    ok, why = decide(LOOSENS, second(asks), main_guard=False)
    assert not ok
    assert why.startswith(getattr(ap, "DECIDED_FROM_MAIN", "decided from main: ")), why
    assert "a person" not in why, why
    # Once main's ruleset requires the verdict from main, G7 may turn the
    # merge on: what merges it is then main's verdict, never this run.
    ok, why = decide(LOOSENS, second(asks), main_guard=True)
    assert ok, why


def test_c6_the_command_line_fails_closed_without_the_guard(tmp_path):
    guard = fn(ap, "engine_guard")
    rules = tmp_path / "rules"
    rules.write_text('{"type":"required_status_checks","parameters":{"required_status_checks":'
                     f'[{{"context":"{CHECK}","integration_id":{APP}}}]}}}}\n')
    conf = {"identities": {"gate": {"app": "dilux-gate", "id": APP, "check": CHECK}}}
    assert guard({}, conf) is False
    assert guard({"GATE_APP_ID": str(APP)}, conf) is False
    assert guard({"REQUIRED_CHECKS": str(rules), "GATE_APP_ID": "1"}, conf) is False
    assert guard({"REQUIRED_CHECKS": str(tmp_path / "none")}, conf) is False
    assert guard({"REQUIRED_CHECKS": str(rules)}, {}) is False
    # dilux-gate's id, from main's org.yml: no variable a person must set.
    assert guard({"REQUIRED_CHECKS": str(rules)}, conf) is True


def test_c6_the_verdict_is_dilux_gates_merge_verdict():
    """The maintainer's answer: build on merge-verdict.yml and
    merge-verdict.py; no second verdict, App or environment."""
    gate = ap.org.load()["identities"]["gate"]
    assert CHECK == gate["check"] == "Merge verdict"
    assert ap.gate_app_id() == str(gate["id"]) == "6345823"
    assert gate["environment"] == "engine-merge"


def test_c6_a_change_of_no_control_is_not_held_by_it():
    files = ["scripts/waiting.py", "tests/workflows/test_waiting_board.py"]
    ok, why = decide(files, None, main_guard=False)
    assert ok, why


# -- The verdict from main: G7 and the second review, from main's rule ----

def pr(files_author=ap.BOT, labels=("autopilot",), sha=HEAD, state="open", base="main"):
    return {"number": 7, "state": state, "user": {"login": files_author}, "labels": [{"name": n} for n in labels],
            "base": {"ref": base}, "head": {"sha": sha, "repo": {"full_name": "DiluxOne/.github"}}}


def issue(labels=("accepted",), person=True):
    actor = {"__typename": "User" if person else "Bot", "login": "maint"}
    return {"number": 1, "labels": {"nodes": [{"name": n} for n in labels]},
            "timelineItems": {"nodes": [{"__typename": "LabeledEvent", "label": {"name": "accepted"}, "actor": actor}]}}


REQUIRED = [{"context": "Conventions", "integration_id": 15368}, {"context": CHECK, "integration_id": APP}]
GREEN = [{"name": "Conventions", "app": {"id": 15368}, "status": "completed", "conclusion": "success", "head_sha": HEAD}]


def verdict(p=None, files=LOOSENS, widening=(), iss=None, sealed=True, required=REQUIRED, checks=GREEN, record=None):
    v = fn(ap, "engine_verdict")
    return v(HERE, p or pr(), HEAD, "main", list(files), list(widening), iss or issue(), sealed, required, checks, record)


def test_c6_main_asks_its_own_second_review_before_anything_merges():
    state, why = verdict()
    assert state == "review", why


def test_c6_main_applies_its_rule_not_the_pull_requests():
    asks = autonomy.engine_asks(HERE, LOOSENS, [])
    # The second review of main's job does not find the loosening asked.
    state, why = verdict(record=second(asks, answer="no"))
    assert state == "failure" and why.startswith(ap.WIDENING_NOT_ASKED), why
    state, why = verdict(record=second(asks, answer="yes"))
    assert state == "success", why
    # A record of another head is none.
    state, why = verdict(record=second(asks, sha="d" * 40))
    assert state == "failure" and why.startswith(ap.SECOND_MISSING), why


def test_c6_main_reads_required_checks_by_their_app_never_by_name():
    asks = autonomy.engine_asks(HERE, LOOSENS, [])
    spoofed = [{"name": "Conventions", "app": {"id": 999}, "status": "completed", "conclusion": "success", "head_sha": HEAD}]
    state, why = verdict(checks=spoofed, record=second(asks))
    assert state == "failure" and "Conventions" in why, why
    red = [dict(GREEN[0], conclusion="failure")]
    state, why = verdict(checks=red, record=second(asks))
    assert state == "failure" and "Conventions" in why, why


def test_c6_main_holds_the_issue_and_its_seal():
    asks = autonomy.engine_asks(HERE, LOOSENS, [])
    state, why = verdict(sealed=False, record=second(asks))
    assert state == "failure" and "sealed" in why, why
    state, why = verdict(iss=issue(person=False), record=second(asks))
    assert state == "failure" and why.startswith(ap.ACCEPT_ASKED), why
    state, why = verdict(iss=issue(labels=()), record=second(asks))
    assert state == "failure" and why.startswith(ap.ACCEPT_ASKED), why


def test_c6_main_binds_the_verdict_to_the_head():
    state, _ = verdict(p=pr(sha="d" * 40))
    assert state == "skip"
    state, _ = verdict(p=pr(state="closed"))
    assert state == "skip"
    state, _ = verdict(p=pr(base="release"))
    assert state == "skip"


def test_c6_what_is_not_the_engines_control_change_passes_as_today():
    for p, files in ((pr(files_author="someone"), LOOSENS), (pr(labels=()), LOOSENS),
                     (pr(), ["scripts/waiting.py"])):
        state, why = verdict(p=p, files=files)
        assert state == "success", why
    state, why = verdict(iss=issue(labels=("accepted", "security")))
    assert state == "success" and "a person merges it" in why, why


def test_c6_an_unknown_widening_needs_main():
    state, why = verdict(files=["scripts/waiting.py"], widening=["unknown"])
    assert state == "review", why


def test_c6_the_merge_group_carries_the_pull_requests_verdict():
    pr_of = fn(ap, "merge_group_pr")
    assert pr_of("gh-readonly-queue/main/pr-1434-71686fc11be5a23b548ea672e29086e28aa41adc") == 1434
    assert pr_of("feat/1421-x") is None
    assert pr_of("gh-readonly-queue/main/pr-x-1") is None
    carried = fn(ap, "carried_verdict")
    runs = [{"name": CHECK, "app": {"id": APP}, "conclusion": "success", "head_sha": HEAD},
            {"name": CHECK, "app": {"id": 1}, "conclusion": "success", "head_sha": HEAD}]
    assert carried(runs, HEAD, str(APP))[0] == "success"
    assert carried(runs[1:], HEAD, str(APP))[0] == "failure"
    assert carried([dict(runs[0], conclusion="failure")], HEAD, str(APP))[0] == "failure"
    assert carried([dict(runs[0], head_sha="d" * 40)], HEAD, str(APP))[0] == "failure"


def test_c6_only_the_autopilots_pull_request_carries_the_engines_rule():
    """merge-verdict.yml reads nothing more of any other pull request:
    engine-pr gives nothing for it, and its verdict is the gates' alone."""
    own = fn(ap, "engine_own_pull")
    assert own(pr()) is True
    for p in (pr(files_author="someone"), pr(labels=()), pr(files_author="someone", labels=()), None, {}):
        assert own(p) is False, p


# -- The workflows: the job that writes the verdict is main's -------------

WF = ROOT / ".github" / "workflows"


def test_c6_the_verdict_job_runs_from_main_only():
    path = WF / "merge-verdict.yml"
    text = path.read_text()
    wf = yaml.safe_load(text)
    on = wf.get(True) or wf.get("on")
    assert list(on) == ["workflow_run"], on
    assert on["workflow_run"]["workflows"][0] == "Pull request"
    assert set(on["workflow_run"]["workflows"]) <= {"Pull request", "Merge queue", "Pull request edited", "Pull request engine"}
    assert on["workflow_run"]["types"] == ["completed"]
    for name, job in wf["jobs"].items():
        assert job["runs-on"] == "ubuntu-latest", name
        env = job.get("environment")
        env = env if isinstance(env, str) else (env or {}).get("name")
        # #1738, #1749: engine-merge only on the job that holds dilux-gate's
        # key; every other job (`asks`, `follow`) holds no environment and
        # no DX_GATE_*.
        if "DX_GATE_" in yaml.safe_dump(job):
            assert env == "engine-merge", name
        else:
            assert env is None, name
        for step in job.get("steps") or []:
            uses = str(step.get("uses") or "")
            assert "actions/cache" not in uses and "download-artifact" not in uses, step
            if uses.startswith("actions/checkout"):
                ref = str((step.get("with") or {}).get("ref") or "")
                assert ref in ("${{ github.event.repository.default_branch }}", "main"), step
                assert (step.get("with") or {}).get("repository") in (None, "${{ github.repository }}"), step
    # Nothing of the pull request's run taken as true.
    for bad in ("workflow_run.head_sha }}", "artifacts", "outputs.", "head_branch }}"):
        for line in text.splitlines():
            if bad in line and "run:" not in line and not line.strip().startswith("#"):
                # needs.verdict.outputs.*: main's own job's data (#1738).
                assert (line.strip().startswith(("HEAD_SHA:", "RUN_HEAD:", "RUN_EVENT:", "HEAD_BRANCH:", "if:", "group:")) or "steps." in line
                        or "needs.verdict.outputs." in line), line
    assert "engine-verdict" in text and "second-review-brief.sh" in text and "merge-verdict.py engine" in text


def test_c6_there_is_no_second_verdict_app_or_environment():
    assert not (WF / "engine-merge.yml").exists()
    for path in WF.glob("*.yml"):
        text = path.read_text()
        assert "DX_ENGINE_MERGE" not in text and "Engine merge verdict" not in text, path.name
        if path.name != "merge-verdict.yml":
            assert "DX_GATE_PRIVATE_KEY" not in text, path.name
    envs = set()
    for path in WF.glob("*.yml"):
        for job in (yaml.safe_load(path.read_text()) or {}).get("jobs", {}).values():
            env = job.get("environment")
            name = env if isinstance(env, str) else (env or {}).get("name")
            # A reusable's environment is its caller's input, not a new one.
            if name and "${{" not in str(name):
                envs.add(name)
    assert envs <= set(ap.org.load()["environments"]), envs


def test_c6_the_second_review_runs_once_the_engine_has_reviewed():
    """#1610 moved the review into "Pull request engine", which runs after
    "Pull request" ends: the second review runs at the engine's end, on the
    head its title names (pr-run.py head), once the gates passed; at the
    end of any other run the verdict waits for it (ENGINE_RUN false); a
    merge group carries its pull request's head's verdict."""
    wf = yaml.safe_load((WF / "merge-verdict.yml").read_text())
    on = wf.get(True) or wf.get("on")
    assert "Pull request engine" in on["workflow_run"]["workflows"]
    assert "workflow.name == 'Pull request engine'" in wf["concurrency"]["group"]
    assert "workflow_run.display_title" in wf["concurrency"]["group"]
    job = wf["jobs"]["verdict"]
    steps = {s.get("id"): s for s in job["steps"] if s.get("id")}
    assert "pr-run.py head" in steps["head"]["run"]
    assert steps["head"]["env"]["TITLE"] == "${{ github.event.workflow_run.display_title }}"
    assert steps["pr"]["env"]["HEAD_AT"] == "${{ steps.head.outputs.sha }}"
    assert "steps.decide.outputs.passed == 'true'" in steps["pr"]["if"] and "!= 'merge_group'" in steps["pr"]["if"]
    assert "steps.decide.outputs.passed == 'true'" in steps["carry"]["if"] and "engine-carry" in steps["carry"]["run"]
    assert "github.event.workflow.name == 'Pull request engine'" in steps["brief"]["if"]
    names = [s.get("name") for s in job["steps"]]
    overlay = names.index("The engine's rule, on the verdict")
    assert names.index("Second review") < overlay < names.index("dilux-gate's token"), names
    rule = job["steps"][overlay]
    assert rule["env"]["ENGINE_RUN"] == "${{ github.event.workflow.name == 'Pull request engine' }}"
    # #1749: after the publish, only what was published, for `follow`.
    assert names[-2:] == ["The verdict, on the head", "What was published"], names
    assert names.count("The verdict, on the head") == 1, names
    last = job["steps"][-2]
    assert last["env"]["SHA"] == "${{ steps.head.outputs.sha }}", last


def test_c6_the_pull_requests_own_run_cannot_turn_the_guard_on_by_itself():
    am = (WF / "auto-merge.yml").read_text()
    # The guard is read from the base branch's rules through the API and
    # dilux-gate's id from main's org.yml, never a variable of the run.
    assert "ENGINE_MERGE_APP_ID" not in am and "GATE_APP_ID" not in am
    assert 'REQUIRED_CHECKS="$RUNNER_TEMP/required-checks"' in am
    # A wait on main is neither a person's merge nor a fix round.
    assert '"decided from main: "*)' in am
