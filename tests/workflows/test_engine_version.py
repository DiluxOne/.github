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
