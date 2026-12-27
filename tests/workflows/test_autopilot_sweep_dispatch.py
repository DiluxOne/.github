"""#1177 C1, C3, C4: the sweep restarts on the events that free it.

C1: an autopilot pull request of a repository that closes, merged or not,
runs that repository's issues.yml `autopilot-sweep` job, which calls
autopilot-sweep.yml: called, it sweeps nothing in the caller's run; its
`dispatch` job asks DiluxOne/.github to run autopilot-sweep.yml for that
`repo` and `number` (scripts/autopilot.py dispatch-sweep).
C3: a `repo` or `number` off its pattern stops the run before any token is
minted, and both are read only through `env:`.
C4: the hourly run and a dispatched one sweep through the same matrix job,
one concurrency group per repository, never cancelled, and no group for
the whole workflow."""
import re
from pathlib import Path
from unittest import mock

import yaml

try:
    import steps  # tests/workflows/steps.py: it runs a workflow's step with stubs
except ModuleNotFoundError:  # Test first's base has no steps.py (#845): there each call to it fails an assertion
    steps = mock.Mock(**{f"{n}.side_effect": AssertionError("tests/workflows/steps.py is missing") for n in ("evaluate", "run", "step", "workflow")})

ROOT = Path(__file__).resolve().parents[2]
FLOWS = ROOT / ".github" / "workflows"
CALLERS = (ROOT / "workflow-templates" / "issues.yml", FLOWS / "issues.yml")
APP_TOKEN = "actions/create-github-app-token@"


def load(path):
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def sweep_wf():
    return load(FLOWS / "autopilot-sweep.yml")


def job_step(job, name):
    return next(s for s in sweep_wf()["jobs"][job]["steps"] if name in (s.get("id"), s.get("name")))


def holds(expr, ctx):
    """EXPR, a job's `if`, on CTX: every path it names and CTX leaves out is ''."""
    full = {p: "" for p in re.findall(r"\b(?:github|needs|inputs|vars|matrix)\.[A-Za-z0-9_.*-]+", expr)}
    full.update({"true": True, "false": False})
    full.update(ctx)
    return steps.evaluate(expr, full)


def closed(merged, labels, base="main", head="o/r"):
    return {"github.event_name": "pull_request", "github.repository": "o/r", "github.event.action": "closed",
            "github.event.pull_request.head.repo.full_name": head, "github.event.pull_request.merged": merged,
            "github.event.pull_request.base.ref": base, "github.event.repository.default_branch": "main",
            "github.event.pull_request.labels.*.name": labels}


def test_c1_an_autopilot_pull_request_that_closes_merged_or_not_calls_the_sweep():
    for path in CALLERS:
        job = load(path)["jobs"]["autopilot-sweep"]
        assert holds(job["if"], closed(False, ["autopilot"])) is True, path
        assert holds(job["if"], closed(True, ["autopilot"])) is True, path
        # A person's pull request merged into the default branch still does.
        assert holds(job["if"], closed(True, [])) is True, path
        # A person's closed without a merge frees nothing; a fork's never here.
        assert holds(job["if"], closed(False, [])) is False, path
        assert holds(job["if"], closed(False, ["autopilot"], head="someone/r")) is False, path
        assert job["with"]["repo"] == "${{ github.repository }}", path


def test_c1_called_it_dispatches_and_sweeps_nothing_in_the_callers_run():
    jobs = sweep_wf()["jobs"]
    called = {"github.event_name": "pull_request"}
    assert holds(jobs["dispatch"]["if"], called) is True
    assert holds(jobs["repos"]["if"], called) is False
    # The sweep needs the list only the dispatched or hourly run makes.
    # #1439: and the runner pool's counts, read once by the `pool` job.
    assert jobs["sweep"]["needs"] == ["repos", "pool"]
    assert holds(jobs["pool"]["if"], called) is False
    for event in ("schedule", "workflow_dispatch"):
        assert holds(jobs["dispatch"]["if"], {"github.event_name": event}) is False, event
        assert holds(jobs["repos"]["if"], {"github.event_name": event}) is True, event
        assert holds(jobs["pool"]["if"], {"github.event_name": event}) is True, event
    # The dispatch job runs the engine's scripts alone, never the caller's code.
    run = "\n".join(s.get("run", "") for s in jobs["dispatch"]["steps"])
    assert not any(str(s.get("uses", "")).startswith("actions/checkout@") for s in jobs["dispatch"]["steps"])
    assert "autopilot.py sweep" not in run and "update-branch" not in run
    assert job_step("dispatch", "The organisation's scripts")["env"]["REF"] == "${{ job.workflow_sha }}"


def test_c1_the_dispatch_asks_autopilot_sweep_yml_for_that_repo_and_number(tmp_path):
    ask = job_step("dispatch", "Ask for the sweep")
    assert ask["env"]["WORKFLOW_REF"] == "${{ job.workflow_ref }}"
    # A caller that names no number gives its pull request's.
    assert "github.event.pull_request.number" in ask["env"]["NUMBER"]
    ran = steps.run(ask, tmp_path, stubs={"gh": ""},
                    env={"REPO": "o/r", "NUMBER": "12", "GH_TOKEN": "t",
                         "WORKFLOW_REF": "o/.github/.github/workflows/autopilot-sweep.yml@refs/tags/v7"})
    assert ran.code == 0, ran.stdout + ran.stderr
    # #1533: first the pending sweeps (none read here: it asks all the same).
    assert ran.of("gh") == [["api", "repos/o/.github/actions/workflows/autopilot-sweep.yml/runs?per_page=50"],
                            ["workflow", "run", "autopilot-sweep.yml", "--repo", "o/.github", "--ref", "v7",
                             "-f", "repo=o/r", "-f", "number=12"]], ran.calls


def test_c1_the_dispatch_token_is_for_the_engines_repository_alone_and_may_only_dispatch():
    tokens = [s for s in sweep_wf()["jobs"]["dispatch"]["steps"] if str(s.get("uses", "")).startswith(APP_TOKEN)]
    assert len(tokens) == 1
    got = tokens[0]["with"]
    assert got["repositories"] == ".github" and "owner" not in got
    assert {k: v for k, v in got.items() if k.startswith("permission-")} == {"permission-actions": "write", "permission-metadata": "read"}


def stops(job, tmp_path, **env):
    s = job_step(job, "The inputs")
    return steps.run(s, tmp_path, env=dict({"OWNER": "DiluxOne", "REPO": "DiluxOne/x", "NUMBER": ""}, **env))


def test_c3_a_repo_or_number_off_its_pattern_stops_before_any_token(tmp_path):
    for job in ("dispatch", "repos"):
        assert stops(job, tmp_path / job / "ok", NUMBER="12").code == 0, job
        bad = stops(job, tmp_path / job / "repo", REPO="DiluxOne/x; rm -rf /")
        assert bad.code != 0 and "OWNER/NAME" in bad.stdout, (job, bad.stdout)
        bad = stops(job, tmp_path / job / "number", NUMBER="1 2")
        assert bad.code != 0 and "not digits" in bad.stdout, (job, bad.stdout)
        # Another organisation's repository is refused too.
        assert stops(job, tmp_path / job / "owner", REPO="someone/x").code != 0, job
        names = [s.get("name") for s in sweep_wf()["jobs"][job]["steps"]]
        first_token = next(i for i, s in enumerate(sweep_wf()["jobs"][job]["steps"]) if str(s.get("uses", "")).startswith(APP_TOKEN))
        assert names.index("The inputs") < first_token, job
    # The hourly run's empty repo is valid.
    assert stops("repos", tmp_path / "hourly", REPO="").code == 0


def test_c3_the_inputs_reach_a_shell_only_through_env():
    text = (FLOWS / "autopilot-sweep.yml").read_text(encoding="utf-8")
    for job in sweep_wf()["jobs"].values():
        for s in job.get("steps", []):
            assert "${{" not in s.get("run", ""), s.get("name")
    assert "inputs.number" in text and "inputs.repo" in text
    for s in (job_step("dispatch", "The inputs"), job_step("repos", "The inputs")):
        assert s["env"]["REPO"] == "${{ inputs.repo }}"


def test_c4_one_concurrency_group_per_repository_for_the_hourly_and_the_dispatched_run(tmp_path):
    wf = sweep_wf()
    assert "concurrency" not in wf
    sweep = wf["jobs"]["sweep"]
    assert sweep["concurrency"] == {"group": "autopilot-sweep-${{ matrix.repo }}", "cancel-in-progress": False}
    assert sweep["strategy"]["matrix"]["repo"] == "${{ fromJSON(needs.repos.outputs.list) }}"
    assert sweep["strategy"]["fail-fast"] is False
    # Search's 30 calls a minute are shared: a few entries at a time, each
    # waiting on the limit (scripts/gh-wait.sh) before its first gh.
    assert sweep["strategy"]["max-parallel"] <= 3
    names = [s.get("name") for s in sweep["steps"]]
    wait = next(s for s in sweep["steps"] if "gh-wait.sh --install" in s.get("run", ""))
    assert names.index(wait["name"]) < names.index("The flow's old labels onto the boards")
    # Every step of the sweep reads its repository from the matrix entry.
    for s in sweep["steps"]:
        if "REPO" in (s.get("env") or {}):
            assert s["env"]["REPO"] == "${{ matrix.repo }}", s.get("name")
    # A dispatched run's list is its one repository, with no token.
    ran = steps.run(job_step("repos", "list"), tmp_path, stubs={"gh": "exit 1"}, env={"REPO": "o/r", "OWNER": "o", "GH_TOKEN": ""})
    assert ran.code == 0 and ran.output["list"] == '["o/r"]', ran.stdout + ran.stderr
    assert ran.of("gh") == []


def test_c4_the_hourly_list_is_the_repositories_with_something_to_sweep(tmp_path):
    gh = ('case "$*" in\n'
          '  "search prs --owner o --state open --label autopilot "*) printf "o/a\\no/b\\n" ;;\n'
          # #1438: the candidates of acceptance (autopilot.py candidates).
          '  *search/issues*\'label:"accepted"\'*"-f page="*) echo \'{"total_count": 2, "items": ['
          '{"number": 1, "repository_url": "https://api.github.com/repos/o/b"}, {"number": 2, "repository_url": "https://api.github.com/repos/o/c"}]}\' ;;\n'
          '  *search/issues*) echo \'{"total_count": 0, "items": []}\' ;;\n'
          '  "search issues --owner o --state open --label autopilot:core-wait "*) echo "o/d" ;;\n'
          "esac\n")
    ran = steps.run(job_step("repos", "list"), tmp_path, stubs={"gh": gh}, env={"REPO": "", "OWNER": "o", "GH_TOKEN": "t"})
    assert ran.code == 0, ran.stdout + ran.stderr
    assert ran.output["list"] == '["o/a","o/b","o/c","o/d"]'
    # A search that fails fails the run, never an empty sweep.
    failed = steps.run(job_step("repos", "list"), tmp_path / "failed", stubs={"gh": "exit 1"}, env={"REPO": "", "OWNER": "o", "GH_TOKEN": "t"})
    assert failed.code != 0
