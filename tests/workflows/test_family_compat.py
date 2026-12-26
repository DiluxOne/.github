"""#1370 C1, C2: a part of a family works with the released version of the
others. scripts/family-compat.py reads the part's own `## Repo family`
section at its base and at its head, and every other member's section at
its newest published vX.Y.Z release and on its `main`. A name the base
offers and the head no longer offers, which a member's needs list at
either ref, fails the check, naming both the name and the member; a name
added and the old one kept passes, so add-then-remove is the only way
through."""
import importlib.util
import json
import subprocess
import sys

from steps import ROOT

SCRIPT = ROOT / "scripts" / "family-compat.py"


def load():
    spec = importlib.util.spec_from_file_location("family_compat", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def section(offers, needs):
    return ("This repository is one of a family of repositories that form one product.\n\n"
            f"- **Offers**: The functions {', '.join(f'`{o}`' for o in offers)}.\n"
            f"- **Needs**: {'The functions ' + ', '.join(f'`{n}`' for n in needs) + '.' if needs else 'Nothing.'}\n")


BASE = section(["export_row", "import_row"], [])
SHOP = {"repo": "o/shop", "private": False,
        "release": {"tag": "v1.4.0", "section": section(["cart"], ["export_row"])},
        "main": section(["cart"], ["export_row"])}


def view(*members, own_private=False):
    return {"repo": "o/api", "private": own_private, "members": list(members)}


def test_c1_removing_a_function_the_release_uses_fails_naming_both():
    compat = load()
    head = section(["import_row"], [])
    lines = compat.check(BASE, head, view(SHOP))
    assert lines, "the removal must fail"
    assert any("`export_row`" in line and "o/shop" in line and "v1.4.0" in line for line in lines), lines


def test_c1_a_use_on_main_alone_fails_too_and_says_main():
    compat = load()
    shop = dict(SHOP, release=None)
    lines = compat.check(BASE, section(["import_row"], []), view(shop))
    assert len(lines) == 1 and "`export_row`" in lines[0] and "o/shop" in lines[0] and "on main" in lines[0]


def test_c1_a_private_member_is_not_named_from_a_public_run():
    compat = load()
    secret = dict(SHOP, repo="o/vault", private=True)
    lines = compat.check(BASE, section(["import_row"], []), view(secret))
    assert lines and not any("vault" in line or "v1.4.0" in line for line in lines)
    assert "a private repository of the family" in lines[0]
    # From a private repository, its log is private: it is named.
    assert "o/vault" in compat.check(BASE, section(["import_row"], []), view(secret, own_private=True))[0]


def test_c1_the_command_fails_naming_both(tmp_path):
    # The command reads whole AGENTS.md files, the base's and the head's.
    (tmp_path / "base.md").write_text("# API\n\n## Repo family\n\n" + BASE, encoding="utf-8")
    (tmp_path / "head.md").write_text("# API\n\n## Repo family\n\n" + section(["import_row"], []), encoding="utf-8")
    (tmp_path / "view.json").write_text(json.dumps(view(SHOP)), encoding="utf-8")
    out = subprocess.run([sys.executable, str(SCRIPT), "check", "--base", str(tmp_path / "base.md"), "--head", str(tmp_path / "head.md"),
                          "--family", str(tmp_path / "view.json")], capture_output=True, text=True)
    assert out.returncode == 1
    assert "`export_row`" in out.stdout and "o/shop" in out.stdout


def test_c1_no_family_view_fails_closed_with_a_section_and_skips_without(tmp_path):
    (tmp_path / "base.md").write_text("## Repo family\n" + BASE, encoding="utf-8")
    (tmp_path / "head.md").write_text("# A\n\n## Repo family\n" + BASE, encoding="utf-8")
    (tmp_path / "plain.md").write_text("# A\n", encoding="utf-8")
    run = lambda base, head: subprocess.run([sys.executable, str(SCRIPT), "check", "--base", str(base), "--head", str(head),
                                             "--family", str(tmp_path / "missing.json")], capture_output=True, text=True)
    assert run(tmp_path / "base.md", tmp_path / "head.md").returncode == 1
    assert run(tmp_path / "plain.md", tmp_path / "plain.md").returncode == 0


def test_c1_the_script_carries_its_own_test():
    out = subprocess.run([sys.executable, str(SCRIPT), "--test"], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr
