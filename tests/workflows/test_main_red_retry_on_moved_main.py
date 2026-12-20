"""#1392 C12, C13: a pull request the autopilot stopped on a check that
failed on main too, or on a tool the runner lacked, is tried once more when
main moved past the commit the stop was compared with (its dx-main-sha
mark, or the last commit of main before the stop for an older one) and
that check passes there: the sweep takes `needs-human` off and adds
`autopilot:continue`, whose round merges main and runs the checks. At the
same main it is never tried twice. Pure `main_red_retry` and
`main_stop_of`, `main_red_retry_apply` with gh stood in, and the sweep's
wiring."""
import importlib.util
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import step  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OLD, NEW = "a" * 40, "b" * 40


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_main_red_retry", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def stop(ap, sha=OLD):
    jobs = [{"name": "unit", "html_url": "https://github.com/o/r/actions/runs/1/job/2"}]
    return {"author": {"login": ap.BOT_LOGINS[0]}, "createdAt": "2026-12-19T10:00:00Z",
            "body": ap.main_red_stop_comment(5, "https://github.com/o/r/issues/5", jobs, "##[error]make: *** [unit] Error 1", "It failed.", sha)}


def test_c12_the_stop_records_the_commit_of_main_it_was_compared_with():
    ap = autopilot()
    got = ap.main_stop_of([stop(ap)])
    assert got == {"cause": "main-red", "sha": OLD, "at": "2026-12-19T10:00:00Z", "line": "##[error]make: *** [unit] Error 1",
                   "key": ap.error_key("##[error]make: *** [unit] Error 1")}
    # A missing tool's stop carries it too.
    tool = ap.prepr_comment(ap.ENGINE, "sh: 1: wp-env: not found", "u", False, main_sha=OLD)
    assert ap.main_stop_of([{"author": {"login": ap.BOT_LOGINS[0]}, "body": tool}])["cause"] == "tool"
    assert ap.MAIN_SHA_MARK.format(sha=OLD) in tool
    # Someone else's comment, or a later stop of another cause, is not it.
    assert ap.main_stop_of([dict(stop(ap), author={"login": "mallory"})]) is None
    assert ap.main_stop_of([stop(ap), {"author": {"login": ap.BOT_LOGINS[0]}, "body": ap.stop_comment("Other.")}]) is None


def test_c12_main_moved_and_passes_there_it_is_tried_again():
    ap = autopilot()
    assert ap.main_red_retry(OLD, NEW, "success", None)[0] == "retry"
    # A check that does not run on main counts as passing.
    assert ap.main_red_retry(OLD, NEW, None, None)[0] == "retry"
    assert ap.main_red_retry(OLD, NEW, "red", None)[0] == ""
    assert ap.main_red_retry(OLD, OLD, "success", None)[0] == ""
    assert ap.main_red_retry("", NEW, "success", None)[0] == ""


def fake(ap, monkeypatch, labels, board, main=NEW, verdict="green", comments=None):
    calls, written = [], []

    def gh(*args):
        calls.append(args)
        if args[:2] == ("pr", "view"):
            return json.dumps({"comments": comments if comments is not None else [stop(ap)], "labels": [{"name": l} for l in labels], "isDraft": True})
        if args[:2] == ("issue", "view"):
            return json.dumps([])
        return ""

    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap, "main_sha_now", lambda repo: main)
    monkeypatch.setattr(ap, "main_head_compare", lambda repo, line, key=None: (verdict, [], main))
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item="issue": (dict(board), True))
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", **k: written.append((n, item, k)))
    return calls, written


def test_c12_the_engine_merges_main_and_tries_once_more_with_no_person(monkeypatch):
    ap = autopilot()
    calls, written = fake(ap, monkeypatch, ["autopilot", "needs-human"], {"main_red_stop": True})
    what, why = ap.main_red_retry_apply("o/r", 9, 7)
    assert what == "retry" and NEW[:7] in why
    assert written == [(9, "pr", {"main_red_retry_sha": NEW})]
    assert ("pr", "edit", "9", "--repo", "o/r", "--remove-label", "needs-human") in calls
    assert ("issue", "edit", "7", "--repo", "o/r", "--add-label", "autopilot:continue") in calls
    # Still red on main: nothing.
    calls, written = fake(ap, monkeypatch, ["autopilot"], {}, verdict="red")
    assert ap.main_red_retry_apply("o/r", 9, 7)[0] == "" and written == []


def test_c12_an_older_stop_reads_main_before_its_date(monkeypatch):
    ap = autopilot()
    old = stop(ap, sha="")
    calls, written = fake(ap, monkeypatch, ["autopilot"], {}, comments=[old])
    seen = []
    monkeypatch.setattr(ap, "main_sha_at", lambda repo, when: seen.append(when) or OLD)
    assert ap.main_red_retry_apply("o/r", 9, 7)[0] == "retry" and seen == ["2026-12-19T10:00:00Z"]


def test_c13_at_the_same_main_it_is_not_tried_again(monkeypatch):
    ap = autopilot()
    assert ap.main_red_retry(OLD, NEW, "success", NEW)[0] == ""
    # The new try stopped again for the same cause at that main: its mark is that main.
    assert ap.main_red_retry(NEW, NEW, "success", NEW)[0] == ""
    calls, written = fake(ap, monkeypatch, ["autopilot", "needs-human"], {"main_red_retry_sha": NEW}, comments=[stop(ap, sha=NEW)])
    assert ap.main_red_retry_apply("o/r", 9, 7)[0] == "" and written == []
    assert not any(c[:2] in (("pr", "edit"), ("issue", "edit")) for c in calls)
    # A later main that passes: once more.
    assert ap.main_red_retry(NEW, "c" * 40, "success", NEW)[0] == "retry"


def test_the_sweep_asks_for_it_never_under_a_run():
    run = step("autopilot-sweep.yml", "Bring each one in step")["run"]
    assert re.search(r"runs-busy.*\n.*if \[ -z \"\$busy\" \]; then\n.*autopilot\.py main-red-retry", run)


def test_c12_a_backtick_or_long_line_is_compared_by_its_key_and_main_still_red_is_not_retried(monkeypatch):
    ap = autopilot()
    raw = "##[error]`wp` not found: " + "x" * 400
    jobs = [{"name": "unit", "html_url": "https://github.com/o/r/actions/runs/1/job/2"}]
    body = ap.main_red_stop_comment(5, "https://github.com/o/r/issues/5", jobs, raw, "It failed.", OLD)
    got = ap.main_stop_of([{"author": {"login": ap.BOT_LOGINS[0]}, "createdAt": "2026-12-19T10:00:00Z", "body": body}])
    # The quoted line is not the log's; the key is.
    assert got["line"] != raw and got["key"] == ap.error_key(raw)
    # Main still fails that step: its log has the raw line, and it reads red, never green.
    runs = [{"status": "completed", "conclusion": "failure"}]
    logs = [({"name": "unit"}, "2026-12-20T10:00:00Z " + raw, "")]
    assert ap.main_head_verdict(got["line"], runs, logs)[0] == "green"  # what the quoted line alone would say
    assert ap.main_head_verdict(got["line"], runs, logs, got["key"])[0] == "red"
    # The sweep compares with the key: still red on main, nothing changes.
    seen = []
    calls, written = fake(ap, monkeypatch, ["autopilot", "needs-human"], {}, comments=[{"author": {"login": ap.BOT_LOGINS[0]},
                                                                                       "createdAt": "2026-12-19T10:00:00Z", "body": body}])
    monkeypatch.setattr(ap, "main_head_compare", lambda repo, line, key=None: seen.append(key) or (ap.main_head_verdict(line, runs, logs, key)[0], [], NEW))
    assert ap.main_red_retry_apply("o/r", 9, 7)[0] == "" and written == [] and seen == [got["key"]]
    # An older stop with no key, whose quoted line quoting changed: unknown, never green.
    seen.clear()
    old = re.sub(r"\n<!-- dx-main-key: .*? -->", "", body)
    calls, written = fake(ap, monkeypatch, ["autopilot", "needs-human"], {}, comments=[{"author": {"login": ap.BOT_LOGINS[0]},
                                                                                      "createdAt": "2026-12-19T10:00:00Z", "body": old}])
    monkeypatch.setattr(ap, "main_head_compare", lambda repo, line, key=None: seen.append(line) or ("green", [], NEW))
    assert ap.main_red_retry_apply("o/r", 9, 7)[0] == "" and written == [] and seen == []


def test_c12_a_continue_that_cannot_be_asked_for_leaves_the_pull_request_as_it_was(monkeypatch):
    ap = autopilot()
    calls, written = fake(ap, monkeypatch, ["autopilot", "needs-human"], {"main_red_stop": True})
    inner = ap.gh

    def gh(*args):
        if args[:2] == ("issue", "edit"):
            calls.append(args)
            raise RuntimeError("HTTP 502")
        return inner(*args)

    monkeypatch.setattr(ap, "gh", gh)
    try:
        ap.main_red_retry_apply("o/r", 9, 7)
        raise AssertionError("it should raise")
    except RuntimeError:
        pass
    # needs-human stays, and the mark is put back: the next sweep tries again.
    assert not any(c[:2] == ("pr", "edit") for c in calls)
    assert written == [(9, "pr", {"main_red_retry_sha": NEW}), (9, "pr", {"main_red_retry_sha": None})]
    # When it is asked for, needs-human comes off after it.
    calls, written = fake(ap, monkeypatch, ["autopilot", "needs-human"], {"main_red_stop": True})
    ap.main_red_retry_apply("o/r", 9, 7)
    edits = [c for c in calls if c[1:2] == ("edit",)]
    assert [c[0] for c in edits] == ["issue", "pr"]
