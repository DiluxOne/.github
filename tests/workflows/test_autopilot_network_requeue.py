"""C2, C3 (#1329): a round that GitHub's network kept from starting.

On 2026-12-18 the work job's checkout could not reach github.com, the
central scripts were never there, and the end read the round as the
agent's failure: `needs-human`, silent. Now, when the work job failed with
its agent's step never run (no outcome, or `skipped`) and its log shows
github.com unreachable, the run is free on the board and the round is
queued again once, through #1062's `infra_rerun` and the hourly sweep. A
second attempt that fails the same way gets `needs-human`, with a stop that
names the network. `end` runs here with gh stood in, as in
test_autopilot_infra_rerun.py."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_autopilot_infra_rerun import World, autopilot  # noqa: E402

CHECKOUT = ("2026-12-18T19:56:41.1234567Z fatal: unable to access 'https://github.com/DiluxOne/dilux-agentic-workflow/': "
            "Failed to connect to github.com port 443 after 134 ms: Couldn't connect to server")
LOG = ("2026-12-18T19:56:40Z Run set -euo pipefail\n" + CHECKOUT + "\n"
       "2026-12-18T19:56:42Z ##[error]Process completed with exit code 128.")


def world(tmp_path, monkeypatch, attempt, log=LOG):
    w = World(tmp_path, monkeypatch, attempt, log=log)
    monkeypatch.setenv("AGENT_OUTCOME", "skipped")
    return w


def test_the_log_says_whether_the_network_kept_it_from_starting():
    ap = autopilot()
    for line in (CHECKOUT,
                 "fatal: unable to access 'https://github.com/DiluxOne/.github/': Could not resolve host: github.com",
                 "python3: can't open file '/home/runner/work/r/r/.dx-central/scripts/autopilot.py': [Errno 2] No such file or directory",
                 "##[error]The central scripts could not be fetched from DiluxOne/.github (github.com could not be reached after 5 tries); nothing of this job ran."):
        assert ap.network_failure("ok\n" + line + "\nmore") == line, line
    # A bad ref, an auth error, an agent's own failure: not the network.
    for log in ("fatal: couldn't find remote ref refs/heads/nope",
                "remote: Invalid username or password.\nfatal: Authentication failed for 'https://github.com/o/r/'",
                "AssertionError: expected 3, got 2", "", None):
        assert ap.network_failure(log) == "", log


def test_a_round_never_started_when_its_agent_did_not_run():
    ap = autopilot()
    assert ap.never_started("failure", "skipped") and ap.never_started("failure", "")
    assert not ap.never_started("failure", "failure") and not ap.never_started("failure", "success")
    assert not ap.never_started("success", "skipped") and not ap.never_started("cancelled", "skipped")


def test_it_is_queued_again_once():
    ap = autopilot()
    assert ap.network_plan(1, CHECKOUT) == "rerun"
    assert ap.network_plan("x", CHECKOUT) == "rerun"
    assert ap.network_plan(2, CHECKOUT) == "stop"
    assert ap.network_plan(1, "") == ""


def test_c2_the_first_attempt_is_queued_again_free_and_with_no_needs_human(tmp_path, monkeypatch):
    w = world(tmp_path, monkeypatch, 1)
    assert w.end() == 0
    assert w.verdict() == "rerun"
    assert not w.labelled("needs-human") and not w.labelled("autopilot:continue"), w.calls
    assert not w.said(), w.said()
    st, intact = w.ap.board_state("o/r", 7)
    assert intact and st.get("infra_rerun") == 55
    # The run does not count towards the cap: its entry is free.
    pr_board, _ = w.ap.board_state("o/r", 8, "pr")
    assert pr_board["runs"] == [{"n": 1, "free": True}], pr_board


def test_an_agent_skipped_for_another_reason_keeps_todays_way(tmp_path, monkeypatch):
    w = world(tmp_path, monkeypatch, 1, log="fatal: couldn't find remote ref refs/heads/nope\n##[error]Process completed with exit code 128.")
    w.end()
    assert w.verdict() != "rerun"
    st, _ = w.ap.board_state("o/r", 7)
    assert not st.get("infra_rerun")


def test_c3_a_second_attempt_that_never_starts_stops_naming_the_network(tmp_path, monkeypatch):
    w = world(tmp_path, monkeypatch, 2)
    # #1439 C3: once its infrastructure retries are spent; before, it waits
    # for the runner pool (tests/workflows/test_autopilot_capacity.py).
    w.ap.set_board("o/r", 7, infra_retries=3)
    w.end()
    assert w.labelled("needs-human"), w.calls
    assert any("--add-label" in a and a[a.index("--add-label") + 1] == "needs-human" for a in w.calls)
    bodies = [a[a.index("--body") + 1] for a in w.said()]
    assert len(bodies) == 1, bodies
    assert "GitHub's network" in bodies[0]
    assert "not the agent's failure" in bodies[0]
    assert "Failed to connect to github.com port 443" in bodies[0]
    assert "after two re-runs" not in bodies[0]
    assert bodies[0].count("**Next:**") == 1
    st, _ = w.ap.board_state("o/r", 7)
    assert not st.get("infra_rerun")
