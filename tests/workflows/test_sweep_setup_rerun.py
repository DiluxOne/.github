"""#1515: a pull request the autopilot stopped because the way's set-up
failed ("Setting up the way failed", "Setting up took longer than the
way's N minutes", which repro-run.sh prints) is no longer left to a person
once the engine is fixed. `checks-stop` records the cause, the head and the
engine's commit on the pull request's board; the hourly sweep (`sweep
setup-rerun`) re-runs its failed checks once after a newer release, and
continues the round when they pass. A stop on the change's own failure is
never re-run. Pure `setup_stop_cause` and `setup_rerun`; `checks-stop` and
`sweep setup-rerun` run here with gh stood in; the sweep's step runs with
its commands stood in (tests/workflows/steps.py)."""
import importlib.util
import json
from pathlib import Path

from steps import run, step

ROOT = Path(__file__).resolve().parents[2]
HEAD = "a" * 40
ENGINE_A = "b" * 40
ENGINE_B = "c" * 40
ENGINE_C = "d" * 40
SETUP = ("Test first: `tests/test_x.py` could not run at the base: Setting up the way failed "
         "(npm ci, exit 1): the repository's environment, not the report.")
SLOW = "Test first: `tests/test_x.py` could not run at the head: Setting up took longer than the way's 15 minutes (npx wp-env start)."
OWN_SETUP = ("Test first: `tests/test_x.py` could not run at the head: The repository's own test setup failed around the test "
             "(its setup or teardown project, before or after it): the environment, not the test or the report.")


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_setup_rerun", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    # At the base neither exists: each test fails on this assertion.
    assert callable(getattr(mod, "setup_stop_cause", None)) and callable(getattr(mod, "setup_rerun", None)), \
        "autopilot.py has no setup_stop_cause / setup_rerun"
    return mod


def green_nodes():
    return [{"__typename": "CheckRun", "name": "Test first", "status": "COMPLETED", "conclusion": "SUCCESS"},
            {"__typename": "StatusContext", "context": "ci/x", "state": "SUCCESS"}]


def red_nodes():
    return [{"__typename": "CheckRun", "name": "Test first", "status": "COMPLETED", "conclusion": "FAILURE"},
            {"__typename": "StatusContext", "context": "ci/x", "state": "SUCCESS"}]


def running_nodes():
    return [{"__typename": "CheckRun", "name": "Test first", "status": "IN_PROGRESS", "conclusion": None}]


def pr(nodes=None, head=HEAD, number=8, labels=("autopilot", "needs-human"), author="dilux-bot[bot]", draft=False):
    """An open pull request as the sweep's GraphQL (OPEN_PRS) reads it."""
    nodes = red_nodes() if nodes is None else nodes
    state = "SUCCESS" if all(n.get("conclusion", "SUCCESS") == "SUCCESS" and n.get("state", "SUCCESS") == "SUCCESS" for n in nodes) else "FAILURE"
    return {"number": number, "isDraft": draft, "headRefOid": head, "headRefName": "fix/7-x", "isCrossRepository": False,
            "author": {"login": author}, "labels": {"nodes": [{"name": l} for l in labels]},
            "commits": {"nodes": [{"commit": {"oid": head, "statusCheckRollup": {
                "state": state, "contexts": {"pageInfo": {"hasNextPage": False}, "nodes": nodes}}}}]}}


def stopped(ref=ENGINE_A, head=HEAD, cause=SETUP, **more):
    """The board checks-stop leaves on a stop the way's set-up caused."""
    return dict({"setup_stop": cause, "setup_stop_head": head, "setup_stop_ref": ref}, **more)


LABELS = ["autopilot", "needs-human"]


class World:
    """o/r with its open autopilot pull request #8 at HEAD, closing issue #7:
    gh stood in, logging the calls."""

    def __init__(self, tmp_path, monkeypatch, node, board=None, latest=ENGINE_B, runs=None):
        fx = tmp_path / "fx"
        fx.mkdir()
        for k, v in (("RECEIPTS_FIXTURE", str(fx)), ("GITHUB_REPOSITORY", "o/r"), ("DX_BOT_APP", "dilux-bot"),
                     ("DX_BOT_LOGIN", "dilux-bot[bot]"), ("LATEST_REF", latest), ("GITHUB_RUN_ID", "4242")):
            monkeypatch.setenv(k, v)
        for k in ("PR", "NUMBER", "BODY", "CHECKS_AT_HEAD"):
            monkeypatch.delenv(k, raising=False)
        self.ap = ap = autopilot()
        if board:
            ap.set_board("o/r", 8, "pr", **board)
        self.node = node
        self.runs = [{"id": 55, "name": "Pipeline", "workflow_id": 1, "status": "completed", "conclusion": "failure", "head_sha": HEAD,
                      "created_at": "2026-12-01T00:00:00Z"},
                     {"id": 56, "name": "Conventions", "workflow_id": 2, "status": "completed", "conclusion": "success", "head_sha": HEAD,
                      "created_at": "2026-12-01T00:00:00Z"}] if runs is None else runs
        self.calls = []

        def fake_gh(*args, input_text=None):
            a = [str(x) for x in args]
            self.calls.append(a)
            if a[:2] == ["api", "graphql"]:
                return json.dumps([{"data": {"repository": {"pullRequests": {"pageInfo": {"hasNextPage": False}, "nodes": [self.node]}}}}])
            if a[:1] == ["api"] and a[1].startswith("repos/o/r/actions/runs?"):
                return json.dumps([{"workflow_runs": self.runs, "total_count": len(self.runs)}])
            if a[:3] == ["pr", "view", "8"]:
                # Only the fields asked for after --json, as gh answers: a
                # stub that answers every field hides a wrong field name.
                asked = a[a.index("--json") + 1].split(",")
                return json.dumps({k: v for k, v in {"number": 8, "body": "## Why\n\nCloses #7.\n", "headRefName": "fix/7-x", "isCrossRepository": False,
                                   "author": {"login": "dilux-bot[bot]"}, "labels": [{"name": "autopilot"}, {"name": "needs-human"}],
                                   "closingIssuesReferences": [{"number": 7}], "headRefOid": HEAD}.items() if k in asked})
            return ""

        monkeypatch.setattr(ap, "gh", fake_gh)
        # #1547: issue #7 accepted by the one predicate, no run of it in
        # progress, unless a test says otherwise.
        self.accepted = (True, "a person's `accepted`")
        self.busy = []
        self.asked = []

        def fake_accepted(repo, number, pol, var):
            self.asked.append(number)
            if isinstance(self.accepted, Exception):
                raise self.accepted
            return (*self.accepted, {"number": number})

        monkeypatch.setattr(ap, "accepted_now", fake_accepted)
        monkeypatch.setattr(ap, "runs_busy", lambda repo, number, *a, **k: list(self.busy))

    def reran(self):
        """The runs asked to run their failed jobs again."""
        return [c[3] for c in self.calls if c[:3] == ["api", "-X", "POST"] and c[3].endswith("/rerun-failed-jobs")]

    def board(self):
        st, intact = self.ap.board_state("o/r", 8, "pr")
        assert intact
        return st


# C1 -------------------------------------------------------------------------

def test_the_cause_names_the_ways_setup_alone():
    ap = autopilot()
    assert ap.setup_stop_cause({"reasons": [SETUP], "lines": ["x"]}).startswith("Test first: `tests/test_x.py` could not run at the base: Setting up the way failed")
    assert "took longer than the way's 15 minutes" in ap.setup_stop_cause({"reasons": [SLOW], "lines": ["x"]})
    # The repository's own test setup is its fault, not the engine's.
    assert ap.setup_stop_cause({"reasons": [OWN_SETUP], "lines": ["x"]}) == ""
    assert ap.setup_stop_cause({}) == "" and ap.setup_stop_cause(None) == ""
    # Untrusted log text: scrubbed and cut to 300 characters.
    long = SETUP + " ghp_" + "A" * 36 + " " + "y" * 400
    got = ap.setup_stop_cause({"reasons": [long], "lines": ["x"]})
    assert len(got) <= 300 and "ghp_" + "A" * 36 not in got


def test_a_stop_on_the_setup_under_an_older_engine_is_rerun():
    ap = autopilot()
    assert ap.setup_rerun(pr(), stopped(), LABELS, ENGINE_B)[0] == "rerun"
    # Once per head and release.
    assert ap.setup_rerun(pr(), stopped(setup_rerun_head=HEAD, setup_rerun_ref=ENGINE_B), LABELS, ENGINE_B)[0] == ""


def test_nothing_without_a_newer_release_or_off_the_autopilots_own():
    ap = autopilot()
    # The same engine that stopped it: nothing has changed.
    assert ap.setup_rerun(pr(), stopped(ref=ENGINE_B), LABELS, ENGINE_B)[0] == ""
    # The latest release could not be read.
    assert ap.setup_rerun(pr(), stopped(), LABELS, "")[0] == ""
    # Not the autopilot's own pull request.
    assert ap.setup_rerun(pr(author="someone"), stopped(), LABELS, ENGINE_B)[0] == ""
    assert ap.setup_rerun(pr(labels=("needs-human",)), stopped(), LABELS, ENGINE_B)[0] == ""
    # needs-human already off: a person or the engine has taken it on.
    assert ap.setup_rerun(pr(), stopped(), ["autopilot"], ENGINE_B)[0] == ""
    # A new head: its own checks decide.
    assert ap.setup_rerun(pr(head="e" * 40), stopped(), LABELS, ENGINE_B)[0] == ""
    # Checks still running.
    assert ap.setup_rerun(pr(running_nodes()), stopped(), LABELS, ENGINE_B)[0] == ""


def test_checks_stop_records_the_cause_the_head_and_the_engine(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, pr())
    monkeypatch.setenv("PR", "8")
    job = {"id": 900, "name": "test-first / Test first", "html_url": "https://x/900"}
    monkeypatch.setattr(w.ap, "failed_checks_of", lambda repo, n: [job])
    log = SETUP + "\nLast error lines of `tests/test_x.py` at the base:\n```\nnpm ERR! boom\n```\n"
    monkeypatch.setattr(w.ap, "job_log", lambda repo, j: (log, ""))
    monkeypatch.setattr(w.ap, "engine_commit", lambda: ENGINE_A)
    assert w.ap.main(["checks-stop"]) == 0
    st = w.board()
    assert st.get("setup_stop", "").startswith("Test first: `tests/test_x.py` could not run at the base: Setting up the way failed")
    assert st.get("setup_stop_head") == HEAD and st.get("setup_stop_ref") == ENGINE_A


def test_the_sweep_reruns_the_failed_runs_once_and_records_it(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, pr(), board=stopped())
    assert w.ap.main(["sweep", "setup-rerun"]) == 0
    assert w.reran() == ["repos/o/r/actions/runs/55/rerun-failed-jobs"], w.calls
    st = w.board()
    assert st.get("setup_rerun_head") == HEAD and st.get("setup_rerun_ref") == ENGINE_B
    # The next sweep, its checks red again under the same release: nothing.
    w.calls.clear()
    assert w.ap.main(["sweep", "setup-rerun"]) == 0
    assert not w.reran(), w.calls


def test_a_rerun_github_refuses_is_recorded_and_not_asked_every_hour(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, pr(), board=stopped())
    real = w.ap.gh

    def refusing(*args, input_text=None):
        if [str(x) for x in args[:3]] == ["api", "-X", "POST"]:
            w.calls.append([str(x) for x in args])
            raise RuntimeError("HTTP 403: Unable to retry this workflow run because it was created over a month ago")
        return real(*args, input_text=input_text)

    monkeypatch.setattr(w.ap, "gh", refusing)
    assert w.ap.main(["sweep", "setup-rerun"]) == 0
    assert w.board().get("setup_rerun_ref") == ENGINE_B
    w.calls.clear()
    assert w.ap.main(["sweep", "setup-rerun"]) == 0
    assert not w.reran()


def test_a_board_that_cannot_be_written_reruns_nothing(tmp_path, monkeypatch):
    # The board is written before the re-run is asked: when it cannot be,
    # nothing re-runs, so the next sweep cannot re-run a red head twice
    # under one release.
    w = World(tmp_path, monkeypatch, pr(), board=stopped())
    real = w.ap.set_board

    def failing(repo, n, kind, **keys):
        if "setup_rerun_head" in keys:
            raise RuntimeError("HTTP 502")
        return real(repo, n, kind, **keys)

    monkeypatch.setattr(w.ap, "set_board", failing)
    assert w.ap.main(["sweep", "setup-rerun"]) != 0
    assert not w.reran(), w.calls


def test_checks_stop_records_the_head_the_failed_run_ran_on(tmp_path, monkeypatch):
    # A push between the failed run and checks-stop: the head recorded is
    # the failed job's, not the pull request's newer one.
    w = World(tmp_path, monkeypatch, pr())
    monkeypatch.setenv("PR", "8")
    ran = "f" * 40
    job = {"id": 900, "name": "test-first / Test first", "html_url": "https://x/900", "head_sha": ran}
    monkeypatch.setattr(w.ap, "failed_checks_of", lambda repo, n: [job])
    monkeypatch.setattr(w.ap, "job_log", lambda repo, j: (SETUP + "\nLast error lines of `tests/test_x.py` at the base:\n```\nnpm ERR! boom\n```\n", ""))
    monkeypatch.setattr(w.ap, "engine_commit", lambda: ENGINE_A)
    assert w.ap.main(["checks-stop"]) == 0
    assert w.board().get("setup_stop_head") == ran


STEP = "Run again the checks an engine set-up failure stopped"


def python3_stub(latest="exit 0", sweep="exit 0"):
    """A python3 that answers engine-ref.py latest and autopilot.py sweep."""
    return f'''case "$1" in
  *engine-ref.py) {latest} ;;
  *autopilot.py) echo "LATEST_REF=$LATEST_REF GITHUB_REPOSITORY=$GITHUB_REPOSITORY" >> "$RUNNER_TEMP/env"
    echo "$REPO_AUTONOMY" > "$RUNNER_TEMP/autonomy-path"; {sweep} ;;
esac'''


# The repository's .github/autonomy.yml, as gh api reads it (#1547).
GH_AUTONOMY = 'echo "lanes: {}"'
GH_NO_AUTONOMY = 'echo "gh: Not Found (HTTP 404)" >&2; exit 1'
GH_UNREAD = 'echo "gh: Bad Gateway (HTTP 502)" >&2; exit 1'


def test_the_sweep_runs_the_step_with_the_latest_release(tmp_path):
    s = step("autopilot-sweep.yml", STEP)
    assert "${{ matrix.repo }}" not in s["run"], "untrusted values reach run: through env: alone"
    ran = run(s, tmp_path, exprs={"matrix.repo": "o/x", "vars.DX_AUTOPILOT": "on"},
              stubs={"python3": python3_stub(latest=f"echo {ENGINE_C}"), "gh": GH_AUTONOMY})
    assert ran.code == 0, ran.stdout + ran.stderr
    sweeps = [c for c in ran.of("python3") if c[0].endswith("autopilot.py")]
    assert sweeps == [[".dx-central/scripts/autopilot.py", "sweep", "setup-rerun"]], ran.calls
    assert (ran.temp / "env").read_text().split() == [f"LATEST_REF={ENGINE_C}", "GITHUB_REPOSITORY=o/x"]
    # #1547: the repository's own policy, for the acceptance the sweep's
    # other re-runs and continues hold on.
    assert s["env"].get("DX_AUTOPILOT") == "${{ vars.DX_AUTOPILOT }}"
    assert ["api", "repos/o/x/contents/.github/autonomy.yml", "-H", "Accept: application/vnd.github.raw"] in ran.of("gh"), ran.calls
    path = Path((ran.temp / "autonomy-path").read_text().strip())
    assert path.read_text().strip() == "lanes: {}"


def test_no_autonomy_file_is_an_empty_policy_and_an_unread_one_reruns_nothing(tmp_path):
    s = step("autopilot-sweep.yml", STEP)
    ran = run(s, tmp_path / "a", exprs={"matrix.repo": "o/x"}, stubs={"python3": python3_stub(latest=f"echo {ENGINE_C}"), "gh": GH_NO_AUTONOMY})
    assert ran.code == 0, ran.stdout + ran.stderr
    assert Path((ran.temp / "autonomy-path").read_text().strip()).read_text() == ""
    ran = run(s, tmp_path / "b", exprs={"matrix.repo": "o/x"}, stubs={"python3": python3_stub(latest=f"echo {ENGINE_C}"), "gh": GH_UNREAD})
    assert ran.code == 1 and "::error::o/x" in ran.stdout
    assert not [c for c in ran.of("python3") if c[0].endswith("autopilot.py")], ran.calls


def test_an_unread_release_sweeps_with_no_ref(tmp_path):
    ran = run(step("autopilot-sweep.yml", STEP), tmp_path, exprs={"matrix.repo": "o/x"},
              stubs={"python3": python3_stub(latest="exit 1"), "gh": GH_AUTONOMY})
    assert ran.code == 0, ran.stdout + ran.stderr
    assert "::warning::" in ran.stdout
    assert (ran.temp / "env").read_text().split() == ["LATEST_REF=", "GITHUB_REPOSITORY=o/x"]


def test_a_failed_sweep_fails_the_step(tmp_path):
    ran = run(step("autopilot-sweep.yml", STEP), tmp_path, exprs={"matrix.repo": "o/x"},
              stubs={"python3": python3_stub(latest=f"echo {ENGINE_C}", sweep="exit 1"), "gh": GH_AUTONOMY})
    assert ran.code == 1 and "::error::o/x" in ran.stdout


def test_scripts_older_than_1515_rerun_nothing(tmp_path):
    work = tmp_path / "work" / ".dx-central" / "scripts"
    work.mkdir(parents=True)
    (work / "autopilot.py").write_text("# old\n")
    ran = run(step("autopilot-sweep.yml", STEP), tmp_path, exprs={"matrix.repo": "o/x"},
              stubs={"python3": python3_stub(), "gh": GH_AUTONOMY}, central=False)
    assert ran.code == 0 and ran.of("python3") == [] and ran.of("gh") == []


# C2 -------------------------------------------------------------------------

def test_green_after_the_rerun_continues_the_round():
    ap = autopilot()
    board = stopped(setup_rerun_head=HEAD, setup_rerun_ref=ENGINE_B)
    assert ap.setup_rerun(pr(green_nodes()), board, LABELS, ENGINE_B)[0] == "continue"
    # Green after the re-run even when a newer release came out meanwhile.
    assert ap.setup_rerun(pr(green_nodes()), board, LABELS, ENGINE_C)[0] == "continue"
    # Still running: not yet.
    assert ap.setup_rerun(pr(running_nodes()), board, LABELS, ENGINE_B)[0] == ""


def test_the_sweep_takes_needs_human_off_and_continues_the_issue(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, pr(green_nodes()), board=stopped(setup_rerun_head=HEAD, setup_rerun_ref=ENGINE_B))
    assert w.ap.main(["sweep", "setup-rerun"]) == 0
    assert ["issue", "edit", "7", "--repo", "o/r", "--add-label", "autopilot:continue"] in w.calls, w.calls
    assert ["api", "-X", "DELETE", "repos/o/r/issues/8/labels/needs-human"] in w.calls, w.calls
    # The continue is asked for before needs-human comes off.
    order = [i for i, c in enumerate(w.calls) if "autopilot:continue" in c or c[-1:] == ["repos/o/r/issues/8/labels/needs-human"]]
    assert "autopilot:continue" in w.calls[order[0]]
    assert not w.reran()
    st = w.board()
    assert not any(st.get(k) for k in ("setup_stop", "setup_stop_head", "setup_stop_ref", "setup_rerun_head", "setup_rerun_ref")), st


def test_a_continue_that_cannot_be_asked_for_leaves_needs_human_on(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, pr(green_nodes()), board=stopped(setup_rerun_head=HEAD, setup_rerun_ref=ENGINE_B))
    real = w.ap.gh

    def refusing(*args, input_text=None):
        if [str(x) for x in args[:2]] == ["issue", "edit"]:
            raise RuntimeError("HTTP 502")
        return real(*args, input_text=input_text)

    monkeypatch.setattr(w.ap, "gh", refusing)
    assert w.ap.main(["sweep", "setup-rerun"]) == 1
    assert not any(c[:3] == ["api", "-X", "DELETE"] for c in w.calls)
    assert w.board().get("setup_rerun_head") == HEAD, "kept, so the next sweep tries again"


# C3 -------------------------------------------------------------------------

def test_red_again_under_the_same_release_waits_for_a_newer_one():
    ap = autopilot()
    # Re-run under B, red again; the run's checks-stop recorded B, or not.
    for board in (stopped(setup_rerun_head=HEAD, setup_rerun_ref=ENGINE_B),
                  stopped(ref=ENGINE_B, setup_rerun_head=HEAD, setup_rerun_ref=ENGINE_B)):
        assert ap.setup_rerun(pr(red_nodes()), board, LABELS, ENGINE_B)[0] == ""
        # A newer release: once more.
        assert ap.setup_rerun(pr(red_nodes()), board, LABELS, ENGINE_C)[0] == "rerun"


def test_the_sweep_reruns_nothing_until_a_newer_release(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, pr(red_nodes()), board=stopped(ref=ENGINE_B, setup_rerun_head=HEAD, setup_rerun_ref=ENGINE_B))
    for _ in range(2):
        assert w.ap.main(["sweep", "setup-rerun"]) == 0
        assert not w.reran(), w.calls
        assert not any("autopilot:continue" in c for c in w.calls)
    monkeypatch.setenv("LATEST_REF", ENGINE_C)
    assert w.ap.main(["sweep", "setup-rerun"]) == 0
    assert w.reran() == ["repos/o/r/actions/runs/55/rerun-failed-jobs"]
    assert w.board().get("setup_rerun_ref") == ENGINE_C


# C4 -------------------------------------------------------------------------

def checks_stop_with(w, monkeypatch, log, name="test-first / Test first"):
    monkeypatch.setenv("PR", "8")
    job = {"id": 900, "name": name, "html_url": "https://x/900"}
    monkeypatch.setattr(w.ap, "failed_checks_of", lambda repo, n: [job])
    monkeypatch.setattr(w.ap, "job_log", lambda repo, j: (log, ""))
    monkeypatch.setattr(w.ap, "engine_commit", lambda: ENGINE_A)
    return w.ap.main(["checks-stop"])


def test_a_stop_on_the_changes_own_failure_is_never_rerun(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, pr())
    # The change's own failing test: no stop at all (a fix round), nothing recorded.
    assert checks_stop_with(w, monkeypatch, "FAILED tests/test_x.py::test_y - AssertionError: 1 != 2\n") == 1
    assert not w.board().get("setup_stop")
    # A release ships: the sweep re-runs nothing.
    monkeypatch.setenv("LATEST_REF", ENGINE_C)
    assert w.ap.main(["sweep", "setup-rerun"]) == 0
    assert not w.reran() and not any("autopilot:continue" in c for c in w.calls), w.calls


def test_a_stop_on_the_repositorys_own_test_setup_is_never_rerun(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, pr())
    log = OWN_SETUP + "\nLast error lines of `tests/test_x.py` at the head:\n```\nteardown failed\n```\n"
    # A stop, but not the engine's: nothing recorded.
    assert checks_stop_with(w, monkeypatch, log) == 0
    assert not w.board().get("setup_stop")
    monkeypatch.setenv("LATEST_REF", ENGINE_C)
    assert w.ap.main(["sweep", "setup-rerun"]) == 0
    assert not w.reran(), w.calls


def test_another_stop_at_the_head_clears_an_older_setup_record(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, pr(), board=stopped())
    log = OWN_SETUP + "\nLast error lines of `tests/test_x.py` at the head:\n```\nteardown failed\n```\n"
    assert checks_stop_with(w, monkeypatch, log) == 0
    st = w.board()
    assert not st.get("setup_stop") and not st.get("setup_stop_head") and not st.get("setup_stop_ref")
    assert ap_rerun(w) == ""


def ap_rerun(w):
    st = w.board()
    return w.ap.setup_rerun(pr(), st, LABELS, ENGINE_C)[0]


def test_a_board_edited_by_hand_or_a_persons_pull_request_reruns_nothing():
    ap = autopilot()
    assert ap.setup_rerun(pr(), {}, LABELS, ENGINE_C)[0] == ""
    assert ap.setup_rerun(pr(author="someone"), stopped(), LABELS, ENGINE_C)[0] == ""


# #1547 -----------------------------------------------------------------------
# The hold every other re-run and continue of the sweep keeps: nothing for a
# pull request whose issue the one predicate does not say is accepted.

def test_an_issue_not_accepted_is_held_no_rerun(tmp_path, monkeypatch, capsys):
    w = World(tmp_path, monkeypatch, pr(), board=stopped())
    w.accepted = (False, "nobody accepted it\nmore")
    assert w.ap.main(["sweep", "setup-rerun"]) == 0
    assert w.asked == [7]
    assert not w.reran(), w.calls
    assert not w.board().get("setup_rerun_head"), "nothing written: the pass after `accepted` is back goes on"
    assert "#8: held: its issue #7 is not accepted (nobody accepted it): no check re-run, no continue asked" in capsys.readouterr().out
    # Accepted again: the next pass re-runs it.
    w.accepted = (True, "a person's `accepted`")
    assert w.ap.main(["sweep", "setup-rerun"]) == 0
    assert w.reran() == ["repos/o/r/actions/runs/55/rerun-failed-jobs"]


def test_an_issue_not_accepted_is_held_no_continue(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, pr(green_nodes()), board=stopped(setup_rerun_head=HEAD, setup_rerun_ref=ENGINE_B))
    w.accepted = (False, "its text changed after the seal")
    assert w.ap.main(["sweep", "setup-rerun"]) == 0
    assert not any("autopilot:continue" in c for c in w.calls), w.calls
    assert not any(c[:3] == ["api", "-X", "DELETE"] for c in w.calls), w.calls
    assert w.board().get("setup_stop"), "the record stays"


def test_an_acceptance_that_cannot_be_read_waits_for_the_next_pass(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, pr(), board=stopped())
    w.accepted = RuntimeError("HTTP 502")
    assert w.ap.main(["sweep", "setup-rerun"]) == 1
    assert not w.reran() and not w.board().get("setup_rerun_head"), w.calls


def test_a_pull_request_closing_no_issue_or_several_reruns_nothing(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, pr(), board=stopped())
    real = w.ap.gh

    def none_closed(*args, input_text=None):
        if [str(x) for x in args[:3]] == ["pr", "view", "8"]:
            return json.dumps({"closingIssuesReferences": []})
        return real(*args, input_text=input_text)

    monkeypatch.setattr(w.ap, "gh", none_closed)
    assert w.ap.main(["sweep", "setup-rerun"]) == 1
    assert not w.reran() and w.asked == []


def test_a_claimed_or_a_forks_pull_request_or_a_run_in_progress_reruns_nothing(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, pr(labels=("autopilot", "needs-human", "claimed")), board=stopped())
    assert w.ap.main(["sweep", "setup-rerun"]) == 0
    assert not w.reran()
    w.node = dict(pr(), isCrossRepository=True)
    assert w.ap.main(["sweep", "setup-rerun"]) == 0
    assert not w.reran()
    # Never under its issue's run (#934): left for the next pass.
    w.node = pr()
    w.busy = [123]
    assert w.ap.main(["sweep", "setup-rerun"]) == 0
    assert not w.reran() and not w.board().get("setup_rerun_head")
