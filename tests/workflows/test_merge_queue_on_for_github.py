"""#1084: .github merges through the merge queue, and the by-hand merge
script works with one (gh refuses --delete-branch on a queued branch)."""
import pathlib
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_c1_github_has_the_queue_on():
    repos = yaml.safe_load((ROOT / "repos.yml").read_text(encoding="utf-8"))["repos"]
    assert repos[".github"]["merge-queue"] == "on"


def test_c2_squash_merge_does_not_delete_the_branch_itself():
    script = (ROOT / "scripts" / "squash-merge.sh").read_text(encoding="utf-8")
    merge = [l for l in script.splitlines() if l.startswith("gh pr merge")]
    assert merge and all("--delete-branch" not in l for l in merge)
