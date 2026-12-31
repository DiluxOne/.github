"""#2002: the release pull request says what it ships, so the review compares
its changelog with the right range. Its body, from the plan alone, names the
previous version and the full commit the scenarios tried, the one the tag
points at (C1), and says that what merged after it goes in the next version
(C2). The review's lesson on release notes takes its range from there (C3).
The lane runs on `lane.Fake`, release-lane.py's fake gh and
git, with main past that commit."""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
_spec = importlib.util.spec_from_file_location("release_lane_2002", ROOT / "scripts/release-lane.py")
lane = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lane)
import org  # noqa: E402

TRIED, MAIN, MERGE = "a1" * 20, "b2" * 20, "c3" * 20
PLAN = dict(lane.plan({"last": "7.71.0", "next": "7.71.1", "bump": "patch", "pending": True},
                      ["fix(release): a failed read is tried again (#1995)"]), sha=TRIED)


def released(root, open_pulls=()):
    """release() of PLAN with main past the commit tried, on a fake GitHub
    with OPEN_PULLS open on the release's branch: what it ran."""
    fake = lane.Fake()

    def view(argv):
        if fake.has("gh", "pr", "merge"):
            return json.dumps({"mergedAt": "2026-12-31T05:00:00Z", "mergeCommit": {"oid": MERGE}, "state": "MERGED", "headRefOid": "h1"})
        return json.dumps({"mergedAt": None, "state": "OPEN", "headRefOid": "h1", "mergeStateStatus": "CLEAN",
                           "statusCheckRollup": [{"name": "ci", "status": "COMPLETED"}]})

    def release_view(argv):
        raise RuntimeError("release not found")
    fake.answers = {"rev-parse origin/main": MAIN + "\n", f"rev-parse {MERGE}^": MAIN + "\n", "gh pr list": json.dumps(list(open_pulls)),
                    "gh pr create": "https://github.com/O/.github/pull/900\n",
                    "gh pr view": view, "gh pr checks": json.dumps([{"name": "ci", "bucket": "pass"}]),
                    "diff --name-only": "CHANGELOG.md\n", "changelog.py build": "# Changelog\n", "changelog.py notes": "notes\n",
                    "gh release view": release_view}
    out = lane.release(PLAN, "O/.github", run=fake, sleep=lambda s: None, minutes=5, root=str(root))
    assert out.get("version") == "v7.71.1" and "error" not in out, out
    return fake


def body_given_to(fake, verb):
    """The `--body` of the one `gh pr VERB` the lane ran."""
    calls = [c for c in fake.calls if c[:3] == ("gh", "pr", verb)]
    assert len(calls) == 1, calls
    return calls[0][calls[0].index("--body") + 1]


def own_pull():
    """The release pull request an earlier lane left open, with its old body."""
    return {"number": 690, "body": f"{lane.MARK}\nThe release lane's release of v7.71.1.\n", "author": {"login": f"app/{org.APP}", "is_bot": True}}


def test_c1_the_body_names_the_previous_version_and_the_commit_the_tag_points_at():
    body = lane.release_pull(PLAN)["body"]
    assert f"The tag `v7.71.1` points at `{TRIED}`, the commit the scenarios tried" in body
    assert "the previous version, `v7.71.0`" in body
    assert f"`v7.71.0..{TRIED}`" in body
    # The case the tag is the merge's: only with nothing merged after it.
    assert "only if nothing merged after that commit, at this pull request's merge, which adds `CHANGELOG.md` alone to it" in body


def test_c1_the_title_the_branch_and_the_first_lines_stay():
    pr = lane.release_pull(PLAN)
    assert (pr["title"], pr["branch"]) == ("chore: release v7.71.1", "chore/release-v7.71.1")
    assert pr["body"].startswith(f"{lane.MARK}\nThe release lane's release of v7.71.1: every release scenario passed at `v7-next`.\n")


def test_c1_the_pull_request_opened_names_the_commit_that_is_tagged(tmp_path):
    fake = released(tmp_path)
    body = body_given_to(fake, "create")
    assert f"`{TRIED}`" in body and "`v7.71.0`" in body
    assert MAIN not in body
    assert fake.has("git", "-C", str(tmp_path), "tag", "v7.71.1", TRIED)


def test_c1_an_earlier_lanes_pull_request_is_edited_to_name_it(tmp_path):
    body = body_given_to(released(tmp_path, [own_pull()]), "edit")
    assert f"`{TRIED}`" in body and "`v7.71.0`" in body


NEXT = "What merged after that commit is not in this version: it goes in the next one."


def test_c2_the_body_says_what_merged_after_goes_in_the_next_version():
    body = lane.release_pull(PLAN)["body"]
    assert NEXT in body
    # "That commit" is the one tried, named before it, and no other is.
    assert TRIED in body[:body.index(NEXT)]


def test_c2_the_pull_request_opened_and_the_one_edited_say_it(tmp_path):
    assert NEXT in body_given_to(released(tmp_path), "create")
    assert NEXT in body_given_to(released(tmp_path, [own_pull()]), "edit")


def lesson():
    """The review's one lesson on release notes, a line of the profile."""
    lines = (ROOT / "review-profiles/general.md").read_text(encoding="utf-8").splitlines()
    found = [line for line in lines if line.startswith("- When a release pull request carries a generated changelog or release notes")]
    assert len(found) == 1, found
    return found[0]


def test_c3_the_lesson_compares_with_the_range_to_the_commit_the_pull_request_says_it_tags():
    text = lesson()
    assert "`git log --no-merges <previous tag>..<the commit the pull request says it tags>`" in text
    assert "not at the release commit nor at its parent" in text
    assert "..<release commit>" not in text


def test_c3_the_lesson_says_a_commit_merged_after_it_is_not_missing():
    text = lesson()
    assert "A commit merged after the one it tags is not missing: it goes in the next version." in text
    # What is still a finding, and a pull request that names no commit.
    assert "A commit inside that range with no entry is a finding." in text
    assert "When the pull request names no commit, the range ends at the release commit." in text
