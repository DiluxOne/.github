"""The engine's version follows what a caller must do (#1732): the review
never suggests `version:major` for the engine for a large capability (C4),
and a pull request of the engine that closes only Bugs and adds nothing a
caller can use counts as a patch (C5)."""
import importlib.util
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
ENGINE_RULE = "never make that suggestion in the engine"


def module(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def review_prompts():
    wf = yaml.safe_load((ROOT / ".github/workflows/claude-review.yml").read_text(encoding="utf-8"))
    out = {}
    for job in wf["jobs"].values():
        for step in job.get("steps", []):
            if step.get("id") in ("claude", "claude-next"):
                out[step["id"]] = step["with"]["prompt"]
    return out


def test_c4_both_review_prompts_keep_the_suggestion_for_a_product_and_never_make_it_in_the_engine():
    prompts = review_prompts()
    assert set(prompts) == {"claude", "claude-next"}
    for key, prompt in prompts.items():
        flat = " ".join(prompt.split())
        assert "suggestion of the version:major label" in flat, key
        assert ENGINE_RULE in flat, key
        # The prompt names the repository, read from the run, and the engine
        # by what it is, never hard-wired to one organisation.
        assert "This is ${{ github.repository }}: never make" in flat, key
        assert "the organisation's `.github` repository (org.yml `central`)" in flat, key
        assert "a caller must change something" in flat, key


def test_c4_the_review_profile_says_the_same():
    flat = " ".join((ROOT / "review-profiles/general.md").read_text(encoding="utf-8").split())
    assert "looks like a new capability: `version:major` if the maintainer agrees" in flat
    assert ENGINE_RULE in flat
    assert "docs/versioning.md" in flat


# C5: a pull request of the engine that closes only Bugs and adds nothing a
# caller can use is a patch, whatever its type:* label but type:breaking
# (C2: a breaking change is always a major); a version:* label a person set
# still wins, and anything else is counted as today.
def nv():
    return module("next_version", "next-version.py")


def test_c5_only_bugs_and_no_addition_is_a_patch_whatever_the_type():
    m = nv()
    for labels in (["type:feat"], ["type:fix"], ["type:refactor"], []):
        assert m.engine_bump(labels, ["Bug"], False) == "patch", labels
        assert m.engine_bump(labels, ["Bug", "Bug"], False) == "patch", labels


def test_c2_a_bug_only_pull_marked_breaking_stays_a_major():
    m = nv()
    assert m.engine_bump(["type:breaking"], ["Bug"], False) == "major"
    assert m.engine_bump(["type:breaking", "risk:high"], ["Bug", "Bug"], False) == "major"
    d = m.decide((7, 58, 0), [(1, ["type:breaking"], {"closes": ["Bug"], "adds": False})], 1)
    assert (d["bump"], d["next"]) == ("major", "8.0.0")


def test_c5_a_version_label_a_person_set_wins():
    m = nv()
    assert m.engine_bump(["type:feat", "version:minor"], ["Bug"], False) == "minor"
    assert m.engine_bump(["type:fix", "version:major"], ["Bug"], False) == "major"


def test_c5_anything_else_counts_as_today():
    m = nv()
    assert m.engine_bump(["type:feat"], ["Bug"], True) == "minor", "it adds something a caller can use"
    assert m.engine_bump(["type:feat"], ["Bug", "Feature"], False) == "minor", "not only Bugs"
    assert m.engine_bump(["type:feat"], [], False) == "minor", "closes nothing"
    assert m.engine_bump(["type:feat"], [None], False) == "minor", "an issue with no Type"
    assert m.engine_bump(["type:feat"], None, False) == "minor", "closes not read"
    assert m.engine_bump(["type:feat"], ["Bug"], None) == "minor", "adds not read"


def test_c5_decide_uses_the_engine_fields_when_a_pull_carries_them_and_keeps_its_keys():
    m = nv()
    d = m.decide((7, 58, 0), [(1, ["type:feat"], {"closes": ["Bug"], "adds": False}), (2, ["type:docs"])], 2)
    assert (d["bump"], d["next"]) == ("patch", "7.58.1")
    assert d["pulls"] == {"patch": [1], "none": [2]}
    assert set(d) == {"last", "bump", "pending", "next", "dev", "commits_since", "pulls"}
    d = m.decide((7, 58, 0), [(1, ["type:feat"], {"closes": ["Bug"], "adds": True})], 2)
    assert d["next"] == "7.59.0"


def test_c5_saved_pulls_without_the_fields_fall_back_to_the_labels():
    m = nv()
    listed = [{"number": 1, "merged_at": "2026-01-02T00:00:00Z", "merge_commit_sha": "a", "labels": ["type:feat"]},
              {"number": 2, "merged_at": "2026-01-02T00:00:00Z", "merge_commit_sha": "b", "labels": ["type:feat"],
               "closes": ["Bug"], "adds": False}]
    pulls = m.merged_since(listed, {"a", "b"}, None)
    assert pulls[0] == (1, ["type:feat"])
    assert m.decide((1, 0, 0), pulls[:1], 1)["next"] == "1.1.0"
    assert m.decide((1, 0, 0), pulls[1:], 1)["next"] == "1.0.1"


def test_c5_the_rule_is_the_engines_alone():
    m = nv()
    central = module("org", "org.py").CENTRAL
    assert m.is_engine(central, "v")
    assert not m.is_engine(central, "")
    assert not m.is_engine("DiluxOne/some-plugin", "v")


def test_c5_the_engine_fields_are_read_lazily_and_a_failed_read_is_missing():
    m = nv()
    listed = [{"number": 1, "merged_at": "x", "merge_commit_sha": "a", "labels": ["type:feat"]},
              {"number": 2, "merged_at": "x", "merge_commit_sha": "b", "labels": ["type:feat"]},
              {"number": 3, "merged_at": "x", "merge_commit_sha": "c", "labels": ["type:feat"]}]
    closes = {1: ["Bug"], 2: ["Feature"], 3: None}
    asked = []

    def adds_of(sha):
        asked.append(sha)
        return False

    got = m.with_engine_fields(listed, lambda n: closes[n], adds_of)
    assert asked == ["a"], "the surface is compared only where every issue closed is a Bug"
    assert got[0]["closes"] == ["Bug"] and got[0]["adds"] is False
    assert got[1]["closes"] == ["Feature"] and "adds" not in got[1]
    assert "closes" not in got[2]
    pulls = m.merged_since(got, {"a", "b", "c"}, None)
    assert m.decide((7, 0, 0), pulls, 3)["pulls"] == {"patch": [1], "minor": [2, 3]}


def _git(repo, *args):
    import subprocess
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def test_c5_adds_compares_a_merge_commit_with_its_first_parent(tmp_path):
    m = nv()
    repo = tmp_path / "r"
    (repo / ".github/workflows").mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    wf = repo / ".github/workflows/w.yml"
    wf.write_text("on:\n  workflow_call: {}\njobs: {}\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "one")
    (repo / "script.py").write_text("print(1)\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "a fix")
    fix = _git(repo, "rev-parse", "HEAD")
    wf.write_text("on:\n  workflow_call:\n    inputs: {x: {required: false}}\njobs: {}\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "an input")
    feat = _git(repo, "rev-parse", "HEAD")
    assert m.adds_of(str(repo), fix) is False
    assert m.adds_of(str(repo), feat) is True
    assert m.adds_of(str(repo), "0" * 40) is None, "a commit not fetched is not read as no addition"
    assert m.adds_of(str(repo), None) is None
