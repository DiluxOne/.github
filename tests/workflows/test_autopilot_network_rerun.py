"""#1345 C6: a check of the repository's own that failed because the runner's
network or a registry failed (a clone of WordPress cut short, a host that
did not resolve, a registry's rate limit), not because of the change, runs
again without spending a round, at most two times: autopilot.py's
`rerunnable` reads the job's log (TRANSIENT, RUNNER_NETWORK, INFRA's
registry lines), `waiting.rerun_plan` runs it again on its first and second
attempts, and own-fix never takes such a log for the change's to fix. A
third failure goes the way it goes today (C7)."""
import importlib.util
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_waiting_transient_rerun import LOG_TEST, reruns, run_update  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]

# The log of https://github.com/DiluxOne/diluxone-offload-wordpress/pull/196's
# failed check, in its shape: a clone of WordPress cut by the network.
LOG_CLONE = ("2026-12-15T10:02:11Z Cloning into '/tmp/wordpress'...\n"
             "2026-12-15T10:04:40Z error: RPC failed; curl 56 GnuTLS recv error (-9): The TLS connection was non-properly terminated.\n"
             "2026-12-15T10:04:40Z error: 5096 bytes of body are still expected\n"
             "2026-12-15T10:04:40Z fetch-pack: unexpected disconnect while reading sideband packet\n"
             "2026-12-15T10:04:40Z fatal: early EOF\n"
             "2026-12-15T10:04:40Z fatal: fetch-pack: invalid index-pack output\n"
             "##[error]Process completed with exit code 128.\n")
NETWORK = (LOG_CLONE, "fatal: the remote end hung up unexpectedly", "curl: (6) Could not resolve host: downloads.wordpress.org",
           "fatal: unable to access 'https://develop.svn.wordpress.org/': Failed to connect to develop.svn.wordpress.org port 443 after 130 ms",
           "npm ERR! code ECONNRESET", "npm ERR! network request to https://registry.npmjs.org/x failed", "curl: (28) Operation timed out",
           "curl: (35) OpenSSL SSL_connect: SSL_ERROR_SYSCALL", "curl: (52) Empty reply from server", "curl: (56) Recv failure: Connection reset",
           "Error: connect ETIMEDOUT 1.2.3.4:443",
           # INFRA's registry lines (#1272).
           "Error response from daemon: toomanyrequests: You have reached your pull rate limit.", "HTTP 429 Too Many Requests")


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_rerunnable_reads_the_runners_network_and_the_registries():
    ap = load("autopilot_1345_c6", "autopilot.py")
    assert callable(getattr(ap, "rerunnable", None)), "autopilot.py has no rerunnable"
    for log in NETWORK:
        assert ap.rerunnable(log), log
    # GitHub's transient errors, as before (#928 C3).
    assert ap.rerunnable("gh: HTTP 504")
    for log in (LOG_TEST, "fatal: repository 'https://github.com/o/missing/' not found", "curl: (22) The requested URL returned error: 404",
                "npm ERR! 404 Not Found", "", None):
        assert not ap.rerunnable(log), log


def test_rerun_plan_runs_it_again_at_most_two_times():
    wt = load("waiting_1345_c6", "waiting.py")
    assert wt.rerun_plan([(1, LOG_CLONE)], {1: 1}) == [1]
    assert wt.rerun_plan([(1, LOG_CLONE)], {1: 2}) == [1]
    assert wt.rerun_plan([(1, LOG_CLONE)], {1: 3}) == []
    assert wt.rerun_plan([(1, LOG_CLONE), (2, LOG_TEST)], {1: 1, 2: 1}) == []


def tries(n, log=LOG_CLONE):
    return [{"id": 10 + i, "name": "PHPUnit", "status": "completed", "conclusion": "failure", "app": "github-actions", "log": log} for i in range(n)]


def test_a_clone_cut_by_the_network_runs_again_and_nobody_is_mentioned(monkeypatch):
    # #1392: the hourly sweep runs it again (autopilot.py head-checks).
    ap = load("autopilot_1345_c6_sweep", "autopilot.py")
    assert ap.head_check_steps([], tries(1), [])[0]["step"] == "rerun"
    waiting, waits, calls = run_update(monkeypatch, log=LOG_CLONE)
    assert reruns(calls) == [] and waits["role"] == waiting.AUTOPILOT and "who" not in waits


def test_a_second_attempt_runs_again_too():
    ap = load("autopilot_1345_c6_second", "autopilot.py")
    assert ap.head_check_steps([], tries(2), [])[0]["step"] == "rerun"


def test_a_third_failure_is_a_fix_round_never_a_person_asked_to_run_it():
    ap = load("autopilot_1345_c6_third", "autopilot.py")
    assert ap.head_check_steps([], tries(3), [])[0]["step"] == "fix"


def test_no_round_is_spent_on_it():
    ap = load("autopilot_1345_c6_own", "autopilot.py")
    job = {"id": 1, "name": "PHPUnit", "workflow_name": "Tests", "conclusion": "failure"}
    main = [{"id": 9, "name": "PHPUnit", "workflow_name": "Tests", "status": "completed", "conclusion": "success"}]
    got = ap.own_fixable([job], main, {1: LOG_CLONE}, {}, "h1")
    assert got["fix"] is False and "network" in got["why"]
    assert ap.own_fixable([job], main, {1: LOG_TEST}, {}, "h1")["fix"] is True
