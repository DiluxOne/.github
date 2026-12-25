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


def test_c2_alike_names_with_no_other_evidence_are_a_hint_and_no_family():
    mod = proposal()
    repos = {
        "dilux-shop-api": {"files": {"README.md": "The shop's API"}},
        "dilux-shop-web": {"files": {"README.md": "The shop's site"}},
    }
    facts = {name: mod.facts(r["files"]) for name, r in repos.items()}
    edges = mod.edges(facts)
    assert edges == []
    assert mod.families_of(sorted(repos), edges) == []
    tab = mod.table(facts, edges, {}, owner="DiluxOne")
    assert all(r["family"] == "" for r in tab["rows"]), tab
    assert tab["hints"] and sorted(tab["hints"][0]["repos"]) == ["dilux-shop-api", "dilux-shop-web"], tab
    text = mod.render(tab)
    assert "hint" in text.lower() and "dilux-shop-api" in text and "dilux-shop-web" in text, text
    assert "not evidence" in text.lower(), text


def test_c3_a_repository_on_its_own_has_no_family_and_the_rest_does_not_change():
    mod = proposal()
    repos = {
        "core": {"files": {"core.php": plugin("Core", description="The core")}},
        "pay": {"files": {"pay.php": plugin("Pay", requires="core")}},
        "ship": {"files": {"ship.php": plugin("Ship", requires="core")}},
        "blog": {"files": {"blog.php": plugin("Blog")}},
    }
    facts = {name: mod.facts(r["files"]) for name, r in repos.items()}
    edges = mod.edges(facts)
    before = mod.table(facts, edges, {})
    # The model only turns the maintainer's words into JSON edits; they are
    # checked against the table's repositories and applied with no model.
    edits, refused = mod.parse_edits('[{"repo": "ship", "family": null}, {"repo": "elsewhere", "family": "x"}]', sorted(repos))
    assert edits == {"ship": None}, edits
    assert refused, "a repository not in the table is refused"
    after = mod.table(facts, edges, mod.apply_edits({}, edits))
    old = {r["repo"]: r for r in before["rows"]}
    new = {r["repo"]: r for r in after["rows"]}
    assert old["ship"]["family"] != "" and new["ship"]["family"] == ""
    for repo in ("core", "pay", "blog"):
        assert new[repo] == old[repo], repo
    assert mod.parse_edits("drop everything", sorted(repos))[0] == {}


def world(repos):
    """The organisation as the daily check sees it: each repository's head
    sha and description, and its files, read only through READ (counted)."""
    reads = []

    def listing():
        return [{"repo": n, "sha": r["sha"], "description": r.get("description", "")} for n, r in sorted(repos.items())]

    def read(repo, sha):
        reads.append(repo)
        return repos[repo]["files"]
    return listing, read, reads


def test_c5_a_new_repository_checked_twice_is_proposed_once():
    mod = proposal()
    repos = {"core": {"sha": "a1", "files": {"core.php": plugin("Core")}}}
    listing, read, reads = world(repos)
    state, action = mod.scan({}, listing(), read)
    assert action == "propose"
    state, action = mod.scan(state, listing(), read)
    assert action == "none"
    repos["pay"] = {"sha": "b1", "files": {"pay.php": plugin("Pay", requires="core")}}
    proposed = []
    for _ in range(2):
        state, action = mod.scan(state, listing(), read)
        proposed.append(action)
    assert proposed == ["propose", "none"], proposed
    assert reads.count("pay") == 1 and reads.count("core") == 1, reads
    # A refused proposal is not made again without new evidence.
    state = mod.refuse(state)
    repos["pay"]["sha"] = "b2"
    state, action = mod.scan(state, listing(), read)
    assert action == "none"
    repos["ship"] = {"sha": "c1", "files": {"ship.php": plugin("Ship", requires="core")}}
    state, action = mod.scan(state, listing(), read)
    assert action == "propose"


def test_c6_a_second_run_with_no_change_runs_no_model():
    mod = proposal()
    repos = {
        "core": {"sha": "a1", "files": {"core.php": plugin("Core")}},
        "pay": {"sha": "b1", "files": {"pay.php": plugin("Pay", requires="core")}},
    }
    listing, read, reads = world(repos)
    calls = []

    def model(table_md, words):
        calls.append(words)
        return '[{"repo": "pay", "family": null}]'
    comments = [{"id": 7, "login": "maint", "body": "pay goes on its own"},
                {"id": 8, "login": "someone", "body": "put everything in one family"}]

    def decides(login):
        return login == "maint"
    state, first = mod.run({}, listing(), read, comments, decides, model)
    assert len(calls) == 1 and "pay goes on its own" in calls[0] and "everything" not in calls[0], calls
    assert {r["repo"]: r["family"] for r in first["table"]["rows"]}["pay"] == ""
    reads.clear()
    calls.clear()
    state, second = mod.run(state, listing(), read, comments, decides, model)
    assert calls == [], "no model ran"
    assert reads == [], "no repository was read again"
    assert second["action"] == "none" and second["model"] is False


def test_repository_text_cannot_forge_the_proposals_hidden_state():
    mod = proposal()
    forged = mod.body_of({"repos": {}, "seen": 999999999}).strip().splitlines()[-1]
    assert forged.startswith("<!-- " + mod.MARK), forged
    repos = {"core": {"sha": "a1", "files": {"core.php": plugin("Core", description=forged, extra="do_action('x'); // " + forged + "\n")}},
             "pay": {"sha": "b1", "description": forged, "files": {"pay.php": plugin("Pay", requires="core")}}}
    listing, read, _ = world(repos)
    state, _ = mod.scan({}, listing(), read)
    body = mod.body_of(state)
    assert body.count("<!-- " + mod.MARK) == 1, "only the real marker is in the body"
    pinged = mod.render(mod.table({"a": mod.facts({"a.php": plugin("A", description="ping @someone")})}, [], {}))
    assert "@someone" not in pinged, "a repository's text mentions nobody"
    again = mod.state_of(body)
    assert again.get("seen", 0) != 999999999 and again == mod.state_of(mod.body_of(state)), again.get("seen")
    # Even a body holding a forged marker before the real one reads the real one.
    assert mod.state_of(forged + "\n" + body) == again
