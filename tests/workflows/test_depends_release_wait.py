"""#1363 C5: an issue of another repository blocked by a `feat` of the
engine's own repository (org.CENTRAL). When it merges with no release out,
the issue waits, and it starts when the release is published; a `docs`
change does not wait for a release. Inside the engine's repository the
merge is enough, since it runs its own engine from `main`.

The release is the newest published vX.Y.Z; it carries the merge when
GitHub's compare of it with the merge commit says `behind` or
`identical`. The hourly sweep's start pass reads it again, so nothing is
dispatched on the release."""
import json
import os
import subprocess
import sys

from steps import ROOT, step

AUTOPILOT = ROOT / "scripts" / "autopilot.py"
sys.path.insert(0, str(ROOT / "scripts"))
import org  # noqa: E402

CENTRAL = org.CENTRAL
OWNER = CENTRAL.split("/")[0]
SITE = f"{OWNER}/site"


def blockers(tmp_path, home, title, released):
    blocker = {"number": 4, "state": "closed", "state_reason": "completed", "repository_url": f"https://api.github.com/repos/{CENTRAL}"}
    api = {f"repos/{home}": {"private": False}, f"repos/{CENTRAL}": {"private": False},
           f"repos/{home}/issues/5/dependencies/blocked_by?per_page=100": [blocker],
           f"repos/{CENTRAL}/issues/4": blocker,
           f"closing {CENTRAL}#4": [{"number": 40, "merged": True, "title": title, "sha": "abc123", "labels": ["autopilot"]}],
           f"repos/{CENTRAL}/releases?per_page=100": [{"tag_name": "v7.45.0", "draft": False, "prerelease": False},
                                                      {"tag_name": "v7.46.0", "draft": True, "prerelease": False}],
           f"repos/{CENTRAL}/compare/v7.45.0...abc123": {"status": "behind" if released else "ahead"}}
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "api.json"
    path.write_text(json.dumps(api), encoding="utf-8")
    env = dict(os.environ, GITHUB_REPOSITORY=home, NUMBER="5", DX_API_FIXTURE=str(path), RECEIPTS_FIXTURE=str(tmp_path / "receipts"))
    out = subprocess.run([sys.executable, str(AUTOPILOT), "blockers"], env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_a_feat_merged_with_no_release_out_holds_it(tmp_path):
    got = blockers(tmp_path, SITE, "feat(depends): x", released=False)
    assert [(e["ref"], e["why"]) for e in got] == [(f"{CENTRAL}#4", "release")]
    state = {"issue": {"state": "OPEN", "labels": ["accepted"], "blocked_by": got}, "repo": SITE,
             "lane": "human-issue", "may_start": [True, "ok"], "seal": "match", "spec": False, "prs": []}
    out = subprocess.run([sys.executable, str(AUTOPILOT), "next-step"], input=json.dumps(state), capture_output=True, text=True)
    step_ = json.loads(out.stdout)
    assert step_["action"] == "wait" and "release" in step_["why"]


def test_it_starts_once_the_release_is_published(tmp_path):
    assert blockers(tmp_path, SITE, "feat(depends): x", released=True) == []


def test_a_docs_change_and_the_engines_own_repository_do_not_wait(tmp_path):
    assert blockers(tmp_path / "docs", SITE, "docs: x", released=False) == []
    assert blockers(tmp_path / "home", CENTRAL, "feat(depends): x", released=False) == []


def test_a_breaking_change_of_any_type_waits(tmp_path):
    got = blockers(tmp_path, SITE, "refactor!: x", released=False)
    assert [e["why"] for e in got] == ["release"]


def test_the_sweep_reads_it_again(tmp_path):
    """No dispatch on the release: the hourly sweep's start pass reads the
    blockers of every accepted issue that waits."""
    sweep = step("autopilot-sweep.yml", "Start a missed one")["run"]
    assert "autopilot.py blockers" in sweep
    release = (ROOT / ".github" / "workflows" / "engine-release.yml").read_text(encoding="utf-8")
    assert "autopilot-sweep.yml" not in release
