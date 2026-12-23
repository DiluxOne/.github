"""The engine proposes the families of repositories (#1368).

`scripts/family-proposal.py` reads every repository for evidence (a plugin
header that requires another, a manifest's requirement, a hook or a REST
namespace one defines and another uses), groups the linked ones into
families and draws the table a maintainer corrects in words and accepts. A
likeness of names is only a hint. Every test runs on stand-ins: no network,
no model."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "family-proposal.py"


def proposal():
    assert SCRIPT.exists(), "scripts/family-proposal.py is missing"
    spec = importlib.util.spec_from_file_location("family_proposal", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def plugin(name, requires="", description="", extra=""):
    head = f"<?php\n/**\n * Plugin Name: {name}\n * Description: {description}\n"
    if requires:
        head += f" * Requires Plugins: {requires}\n"
    return head + " */\n" + extra


def test_c1_a_plugin_header_that_requires_another_makes_one_family():
    mod = proposal()
    repos = {
        "shop-core": {"files": {"shop-core.php": plugin("Shop Core", description="The catalogue")}},
        "pay-addon": {"files": {"pay-addon.php": plugin("Pay", requires="shop-core", description="Payments")}},
        "blog": {"files": {"blog.php": plugin("Blog", description="Posts")}},
    }
    facts = {name: mod.facts(r["files"]) for name, r in repos.items()}
    edges = mod.edges(facts)
    fams = mod.families_of(sorted(repos), edges)
    assert len(fams) == 1, fams
    assert sorted(fams[0]["repos"]) == ["pay-addon", "shop-core"]
    rows = mod.table(facts, edges, {})
    by_repo = {r["repo"]: r for r in rows["rows"]}
    assert by_repo["pay-addon"]["family"] == by_repo["shop-core"]["family"] != ""
    assert by_repo["blog"]["family"] == ""
    evidence = " ".join(by_repo["pay-addon"]["evidence"])
    assert "pay-addon.php" in evidence and "Requires Plugins: shop-core" in evidence, evidence
    assert by_repo["pay-addon"]["what"] == "Payments"
    assert "Requires Plugins: shop-core" in mod.render(rows)
