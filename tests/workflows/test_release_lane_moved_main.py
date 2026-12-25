"""#1185 C2/C3: the release step releases the commit the scenarios tried
(the plan's sha, X) even when main moved past it to Y before the step
began. The release pull request carries X's changelog on Y (#1695: a
branch made at X is refused when main changed a workflow meanwhile), is
brought up to date if main moves again, and merged; vX.Y.Z and `v7`
then point at X, never at Y or the merge, and only when the merge changed
CHANGELOG.md alone (#925's rule). With main still at X, it is released as
before: the tag at the merge commit, no update. `lane.Fake` is
release-lane.py's fake gh and git."""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
_spec = importlib.util.spec_from_file_location("release_lane_1185", ROOT / "scripts/release-lane.py")
lane = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lane)

PLAN = dict(lane.plan({"last": "7.27.0", "next": "7.27.1", "bump": "patch", "pending": True},
                      ["fix(autopilot): a retitle runs the checks again (#1185)"]), sha="x1")


def lane_run(main="y1"):
    """origin/main at MAIN when the release step starts; the plan tried x1.
    The release pull request #900 opens at h1; with main past x1 it is
    BEHIND until the lane updates it (head h2), then merged as m1 onto
    MAIN, its diff CHANGELOG.md alone."""
    fake = lane.Fake()
    moved = main != PLAN["sha"]

    def view(argv):
        if fake.has("gh", "pr", "merge"):
            return json.dumps({"mergedAt": "2026-12-14T05:00:00Z", "mergeCommit": {"oid": "m1"}, "state": "MERGED",
                               "headRefOid": "h2" if moved else "h1"})
        updated = fake.has("gh", "pr", "update-branch")
        behind = moved and not updated
        return json.dumps({"mergedAt": None, "state": "OPEN", "headRefOid": "h2" if updated else "h1",
                           "mergeStateStatus": "BEHIND" if behind else "BLOCKED",
                           "statusCheckRollup": [{"name": "ci", "status": "COMPLETED"}]})

    def release_view(argv):
        raise RuntimeError("release not found")
    fake.answers = {"rev-parse origin/main": main + "\n", "rev-parse m1^": main + "\n", "gh pr list": "[]",
                    "gh pr create": "https://github.com/O/.github/pull/900\n",
                    "gh pr view": view, "gh pr checks": json.dumps([{"name": "ci", "bucket": "pass"}]),
                    "diff --name-only": "CHANGELOG.md\n", "api-commit.py": "chore/release-v7.27.1 is at h1 on GitHub\n",
                    "changelog.py build": "# Changelog\n", "changelog.py notes": "notes\n", "gh release view": release_view}
    return fake


def tags(fake):
    return [c for c in fake.calls if c[3:4] == ("tag",)]


def test_c2_main_moved_releases_the_commit_the_scenarios_tried(tmp_path):
    fake = lane_run(main="y1")
    root = str(tmp_path)
    out = lane.release(PLAN, "O/.github", run=fake, sleep=lambda s: None, minutes=5, root=root)
    assert out.get("do") != "none"
    assert out.get("version") == "v7.27.1" and "error" not in out
    # The changelog of the commit the scenarios tried, never main's.
    assert [c for c in fake.named("changelog.py") if "build" in c][0][-1] == "x1"
    # Brought up to date with the moved main, then merged at its new head.
    assert fake.has("gh", "pr", "update-branch", "900")
    assert fake.has("gh", "pr", "merge", "900", "--repo", "O/.github", "--squash", "--match-head-commit", "h2")
    # vX.Y.Z and v7 at x1: never at main (y1) nor at the merge (m1).
    assert fake.has("git", "-C", root, "tag", "v7.27.1", "x1")
    assert fake.has("git", "-C", root, "tag", "-f", "v7", "x1^{commit}")
    assert [c[-1] for c in tags(fake)] == ["x1", "x1^{commit}"]
    assert fake.has("gh", "release", "create", "v7.27.1")


def test_1695_c1_the_release_branch_is_made_on_the_moved_main(tmp_path):
    """The branch's workflow files are main's own: GitHub refuses a new
    branch with one that no branch has any more (HTTP 403)."""
    fake = lane_run(main="y1")
    lane.release(PLAN, "O/.github", run=fake, sleep=lambda s: None, minutes=5, root=str(tmp_path))
    made = [c[-1] for c in fake.calls if c[3:5] == ("checkout", "-B")]
    assert made == ["y1"]


def test_1695_c3_the_release_branch_is_made_on_the_commit_tried_when_main_did_not_move(tmp_path):
    fake = lane_run(main="x1")
    lane.release(PLAN, "O/.github", run=fake, sleep=lambda s: None, minutes=5, root=str(tmp_path))
    assert [c[-1] for c in fake.calls if c[3:5] == ("checkout", "-B")] == ["x1"]


def test_c2_a_merge_that_is_not_the_changelog_alone_still_tags_nothing(tmp_path):
    fake = lane_run(main="y1")
    fake.answers["diff --name-only"] = "CHANGELOG.md\nscripts/autopilot.py\n"
    try:
        lane.release(PLAN, "O/.github", run=fake, sleep=lambda s: None, minutes=5, root=str(tmp_path))
        raised = ""
    except RuntimeError as err:
        raised = str(err)
    assert "nothing tagged" in raised
    assert tags(fake) == []


def test_c2_a_commit_not_on_main_releases_nothing(tmp_path):
    """Main no longer holds the commit the scenarios tried (history
    rewritten): nothing is opened, pushed or tagged."""
    fake = lane_run(main="y1")

    def not_below(argv):
        raise RuntimeError("exit 1")
    fake.answers = {"merge-base --is-ancestor x1 origin/main": not_below, **fake.answers}
    out = lane.release(PLAN, "O/.github", run=fake, sleep=lambda s: None, minutes=5, root=str(tmp_path))
    assert out.get("do") == "none" and "x1" in out.get("why", "")
    assert not fake.has("gh", "pr") and tags(fake) == []
    assert not fake.named("api-commit.py")


def test_c3_main_still_at_the_commit_tried_releases_it_as_before(tmp_path):
    fake = lane_run(main="x1")
    root = str(tmp_path)
    out = lane.release(PLAN, "O/.github", run=fake, sleep=lambda s: None, minutes=5, root=root)
    assert out.get("version") == "v7.27.1"
    assert not fake.has("gh", "pr", "update-branch")
    assert fake.has("gh", "pr", "merge", "900", "--repo", "O/.github", "--squash", "--match-head-commit", "h1")
    assert fake.has("git", "-C", root, "tag", "v7.27.1", "m1")
    assert fake.has("git", "-C", root, "tag", "-f", "v7", "m1^{commit}")
