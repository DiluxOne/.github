"""#1702: the release lane asked for the merge of its release pull request
before the review's check was reported, so GitHub turned auto-merge on; the
review did not finish, the auto-merge decision turned it off, and the lane
waited an hour for a merge nobody would do. It now asks only when GitHub can
merge, and asks again when the merge was called off. `lane.Fake` is
release-lane.py's fake gh and git; each poll reads the next of STEPS, the
last one kept."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("release_lane_1702", ROOT / "scripts/release-lane.py")
lane = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lane)

MERGED = {"mergedAt": "2026-12-25T07:00:00Z", "mergeCommit": {"oid": "m1"}, "state": "MERGED", "headRefOid": "h1"}


def poll(state="CLEAN", bucket="pass", stands=None, merged=False):
    """One poll: GitHub's merge state, the review's bucket ("" when it is
    not reported yet) and whether the merge asked for stands (None: the
    answer cannot be read)."""
    return {"state": state, "bucket": bucket, "stands": stands, "merged": merged}


def go(steps, minutes=10):
    """What merge_when_checked returned, or its error, and its fake."""
    fake, at = lane.Fake(), [-1]

    def now():
        return steps[min(at[0], len(steps) - 1)]

    def view(argv):
        at[0] += 1
        if now()["merged"]:
            return json.dumps(MERGED)
        return json.dumps({"mergedAt": None, "state": "OPEN", "headRefOid": "h1", "mergeStateStatus": now()["state"],
                           "statusCheckRollup": [{"name": "ci", "status": "COMPLETED"}]})

    def checks(argv):
        got = [{"name": "ci", "bucket": "pass"}]
        if now()["bucket"]:
            got.append({"name": "review / Claude review", "bucket": now()["bucket"]})
        return json.dumps(got)

    def stands(argv):
        if now()["stands"] is None:
            raise RuntimeError("HTTP 502")
        return json.dumps({"data": {"repository": {"pullRequest": {"isInMergeQueue": now()["stands"], "autoMergeRequest": None}}}})
    fake.answers = {"gh pr view": view, "gh pr checks": checks, "gh api graphql": stands}
    try:
        return lane.merge_when_checked("O/.github", "700", run=fake, sleep=lambda s: None, minutes=minutes), "", fake
    except RuntimeError as err:
        return "", str(err), fake


def asked(fake):
    return len([c for c in fake.calls if c[:3] == ("gh", "pr", "merge")])


def test_c1_a_required_check_not_reported_yet_is_waited_for():
    out, err, fake = go([poll("BLOCKED", bucket="")] * 3, minutes=1)
    assert asked(fake) == 0
    assert out == "" and "BLOCKED" in err


def test_c1_it_asks_once_github_can_merge():
    out, err, fake = go([poll("BLOCKED", bucket=""), poll(), poll(merged=True)])
    assert (out, err, asked(fake)) == ("m1", "", 1)


def test_c2_a_merge_called_off_is_asked_for_again():
    out, err, fake = go([poll(), poll(stands=True), poll(stands=False), poll(stands=False), poll(merged=True)])
    assert (out, err, asked(fake)) == ("m1", "", 2)


def test_c2_a_merge_called_off_every_time_stops_the_lane():
    out, err, fake = go([poll(stands=False)], minutes=60)
    assert "called off each time" in err
    assert out == "" and asked(fake) == lane.MERGE_ASKS


def test_c3_a_check_that_failed_after_the_merge_was_asked_for_stops_it():
    bad = poll("BLOCKED", bucket="fail", stands=False)
    out, err, fake = go([poll(), bad, bad, bad])
    assert "review / Claude review" in err and "nothing tagged" in err
    assert out == "" and asked(fake) == 1


def test_c4_a_merge_that_stands_is_not_asked_for_again():
    out, err, fake = go([poll(), poll(stands=True), poll(stands=True), poll(merged=True)])
    assert (out, err, asked(fake)) == ("m1", "", 1)


def test_c4_one_poll_out_of_the_queue_or_an_unread_answer_asks_for_nothing():
    out, err, fake = go([poll(), poll(stands=False), poll(stands=None), poll(stands=False), poll(merged=True)])
    assert (out, err, asked(fake)) == ("m1", "", 1)
