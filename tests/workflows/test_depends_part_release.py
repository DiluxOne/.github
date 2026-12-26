"""#1370 C3: a part of a split that needs a part of another repository of
the organisation waits for that repository's release. When the other part
merges and no published vX.Y.Z release of its repository carries its merge
commit, the part waits (`release`); once the release is published, it
starts. Only a part merged with a type that brings a release (feat, fix,
perf or a `!`) waits; one of any other type never brings one, and its merge
is enough. A blocker that is no part, a part in the same repository, and a
repository that never published a vX.Y.Z release keep the rule of #1363:
the merge is enough.

The release is the newest published vX.Y.Z; it carries the merge when
GitHub's compare of it with the merge commit says `behind` or `identical`.
The hourly sweep's start pass reads it again (test_depends_release_wait)."""
import json
import os
import subprocess
import sys

from steps import ROOT

AUTOPILOT = ROOT / "scripts" / "autopilot.py"
PART = "This part, P1 of o/r#9: the API's export.\n\n### Problem\n\nx\n"


def blockers(tmp_path, home="o/r", where="o/x", body=PART, released=False, releases=True, title="feat(api): x", unread=False, failed=""):
    blocker = {"number": 4, "state": "closed", "state_reason": "completed", "body": body,
               "repository_url": f"https://api.github.com/repos/{where}"}
    api = {f"repos/{home}": {"private": False}, f"repos/{where}": {"private": False},
           f"repos/{home}/issues/5/dependencies/blocked_by?per_page=100": [blocker],
           f"repos/{where}/issues/4": blocker,
           f"closing {where}#4": [{"number": 40, "merged": True, "title": title, "sha": "abc123", "labels": ["autopilot"]}],
           f"repos/{where}/releases?per_page=100": ([{"tag_name": "v1.2.0", "draft": False, "prerelease": False},
                                                     {"tag_name": "v1.3.0", "draft": True, "prerelease": False}] if releases else []),
           f"repos/{where}/compare/v1.2.0...abc123": {"status": "identical" if released else "ahead"}}
    if unread:
        del api[f"repos/{where}/releases?per_page=100"]
    if failed:
        api[f"repos/{where}/releases?per_page=100"] = failed
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "api.json"
    path.write_text(json.dumps(api), encoding="utf-8")
    env = dict(os.environ, GITHUB_REPOSITORY=home, NUMBER="5", DX_API_FIXTURE=str(path), RECEIPTS_FIXTURE=str(tmp_path / "receipts"))
    out = subprocess.run([sys.executable, str(AUTOPILOT), "blockers"], env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_c3_the_other_part_merged_with_no_release_holds_it(tmp_path):
    got = blockers(tmp_path, released=False)
    assert [(e["ref"], e["why"]) for e in got] == [("o/x#4", "release")]
    state = {"issue": {"state": "OPEN", "labels": ["accepted"], "blocked_by": got}, "repo": "o/r",
             "lane": "human-issue", "may_start": [True, "ok"], "seal": "match", "spec": False, "prs": []}
    out = subprocess.run([sys.executable, str(AUTOPILOT), "next-step"], input=json.dumps(state), capture_output=True, text=True)
    step_ = json.loads(out.stdout)
    assert step_["action"] == "wait" and "release" in step_["why"]
    # The board says what it waits on, of its repository, not the engine's.
    assert "engine" not in step_["why"]


def test_c3_it_starts_once_the_release_is_published(tmp_path):
    assert blockers(tmp_path, released=True) == []


def test_c3_a_released_type_of_part_waits_for_the_release(tmp_path):
    for i, title in enumerate(["fix(api): x", "perf: x", "refactor!: x"]):
        assert [e["why"] for e in blockers(tmp_path / str(i), title=title)] == ["release"], title


def test_a_part_of_a_type_that_never_releases_starts_on_its_merge(tmp_path):
    """A release is cut only for feat, fix, perf or a `!` (next-version.py):
    a part merged as docs, refactor, test, chore or ci never brings one, so
    it is done on its merge, never held forever (review of #1754)."""
    for i, title in enumerate(["docs: x", "refactor(api): x", "chore: x"]):
        assert blockers(tmp_path / str(i), title=title) == [], title


def test_a_repository_with_no_release_keeps_the_merge(tmp_path):
    assert blockers(tmp_path, releases=False) == []


def test_a_blocker_that_is_no_part_keeps_the_merge(tmp_path):
    assert blockers(tmp_path, body="### Problem\n\nx\n") == []


def test_a_part_in_the_same_repository_waits_only_for_its_merge(tmp_path):
    assert blockers(tmp_path, where="o/r") == []


def test_releases_the_token_cannot_read_keep_the_merge(tmp_path):
    """The dependency token reads issues and pull requests alone: a private
    repository's releases answer 404, and the part never waits forever."""
    assert blockers(tmp_path, unread=True) == []


def test_a_release_read_that_fails_otherwise_waits(tmp_path):
    """Only a 404 means the releases cannot be read: a 5xx, a rate limit or
    a network error is not known, so the part waits (`unreadable`) and the
    sweep reads it again, never starts before the release (review of #1754)."""
    for i, failed in enumerate(["HTTP 502 Bad Gateway", "HTTP 403 API rate limit exceeded"]):
        got = blockers(tmp_path / str(i), failed=failed)
        assert [(e["ref"], e["why"]) for e in got] == [("o/x#4", "unreadable")], got
