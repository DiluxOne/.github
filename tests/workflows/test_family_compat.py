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

from steps import ROOT, evaluate, run, step, workflow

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


def test_c2_the_new_function_added_and_the_old_kept_passes(tmp_path):
    compat = load()
    head = section(["export_row", "export_rows", "import_row"], [])
    assert compat.check(BASE, head, view(SHOP)) == []
    (tmp_path / "base.md").write_text("# API\n\n## Repo family\n\n" + BASE, encoding="utf-8")
    (tmp_path / "head.md").write_text("# API\n\n## Repo family\n\n" + head, encoding="utf-8")
    (tmp_path / "view.json").write_text(json.dumps(view(SHOP)), encoding="utf-8")
    out = subprocess.run([sys.executable, str(SCRIPT), "check", "--base", str(tmp_path / "base.md"), "--head", str(tmp_path / "head.md"),
                          "--family", str(tmp_path / "view.json")], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout


def test_c2_the_old_one_goes_once_no_release_nor_main_needs_it():
    compat = load()
    moved = {"repo": "o/shop", "private": False,
             "release": {"tag": "v1.5.0", "section": section(["cart"], ["export_rows"])},
             "main": section(["cart"], ["export_rows"])}
    old_and_new = section(["export_row", "export_rows", "import_row"], [])
    assert compat.check(old_and_new, section(["export_rows", "import_row"], []), view(moved)) == []
    # Main moved on, its release not yet: still refused, by the release.
    half = dict(moved, release={"tag": "v1.4.0", "section": section(["cart"], ["export_row"])})
    lines = compat.check(old_and_new, section(["export_rows", "import_row"], []), view(half))
    assert len(lines) == 1 and "v1.4.0" in lines[0]


def _repo(tmp_path, base_md, head_md):
    work = tmp_path / "work"
    work.mkdir(parents=True)
    git = lambda *a: subprocess.run(["git", "-C", str(work), *a], check=True, capture_output=True, text=True).stdout.strip()
    git("init", "-q")
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    (work / "AGENTS.md").write_text(base_md, encoding="utf-8")
    git("add", "AGENTS.md")
    git("commit", "-qm", "base")
    base = git("rev-parse", "HEAD")
    (work / "AGENTS.md").write_text(head_md, encoding="utf-8")
    (work / ".dx-verify").mkdir()
    (work / ".dx-verify" / "verify.json").write_text(json.dumps({"head": "abc", "rc": 0}), encoding="utf-8")
    (work / ".dx-verify" / "pre-pr.log").write_text("make pre-pr passed\n", encoding="utf-8")
    return work, base


def _verify_step(tmp_path, head, family=None):
    work, base = _repo(tmp_path, "# API\n\n## Repo family\n\n" + BASE, "# API\n\n## Repo family\n\n" + head)
    s = step("autopilot.yml", "The family's contracts (#1370)", job="verify")
    ran = run(s, tmp_path, env={"VIEW": json.dumps(family if family is not None else view(SHOP)), "DX_BASE": base})
    return ran, json.loads((work / ".dx-verify" / "verify.json").read_text()), (work / ".dx-verify" / "pre-pr.log").read_text()


def test_c2_the_verify_job_passes_the_old_one_kept(tmp_path):
    ran, result, _ = _verify_step(tmp_path, section(["export_row", "export_rows", "import_row"], []))
    assert ran.code == 0 and result["rc"] == 0


def test_c1_the_verify_job_fails_a_removal_naming_both(tmp_path):
    ran, result, log = _verify_step(tmp_path, section(["import_row"], []))
    assert result["rc"] == 1
    assert "`export_row`" in log and "o/shop" in log and "v1.4.0" in log


def test_c1_the_verify_job_fails_closed_with_no_view(tmp_path):
    work, base = _repo(tmp_path, "## Repo family\n" + BASE, "## Repo family\n" + BASE)
    ran = run(step("autopilot.yml", "The family's contracts (#1370)", job="verify"), tmp_path, env={"VIEW": "", "DX_BASE": base})
    assert json.loads((work / ".dx-verify" / "verify.json").read_text())["rc"] == 1


def test_the_wiring_reads_before_the_agent_and_checks_after():
    wf = workflow("autopilot.yml")
    draft = wf["jobs"]["draft"]
    assert draft["outputs"]["family-compat"] == "${{ steps.compat.outputs.view }}"
    read = step("autopilot.yml", "The family's releases (#1370)", job="draft")["run"]
    assert "families.py members --at release" in read and "family-compat.py view" in read
    verify = wf["jobs"]["verify"]
    assert verify["permissions"] == {"contents": "read"}
    assert "needs.draft.outputs.family-read == 'yes'" in verify["if"]
    names = [x.get("name") for x in verify["steps"]]
    assert names.index("make pre-pr") < names.index("The family's contracts (#1370)") < names.index("Its verdict")
    passed = next(x for x in wf["jobs"]["apply"]["steps"] if x.get("id") == "end")["env"]["PREPR_PASSED"]
    # The agent's own pass counts only when `verify` did not run: a verify
    # that ran and left no `pass` (a fail, a time-out, the engine, or no
    # verdict at all when it died first) never marks the head ready, so the
    # family check fails closed (review of #1754).
    assert "(needs.work.outputs.checked == 'true' && needs.verify.result == 'skipped')" in passed
    assert "verdict != 'fail'" not in passed


def test_make_pre_pr_runs_unless_verify_need_is_false(tmp_path):
    # VERIFY_NEED unset (a caller of the step that predates it) or empty
    # runs `make pre-pr`; only false skips it for the family check alone.
    script = step("autopilot.yml", "make pre-pr", job="verify")["run"]
    assert '"${VERIFY_NEED:-true}" = false' in script
    probe = script.replace("python3 .dx-central/scripts/autopilot.py verify run .dx-verify", "echo RAN")
    for env, ran in (({}, True), ({"VERIFY_NEED": ""}, True), ({"VERIFY_NEED": "true"}, True), ({"VERIFY_NEED": "false"}, False)):
        work = tmp_path / f"w{len(env)}{env.get('VERIFY_NEED', 'unset')}"
        work.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=work, check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x"], cwd=work, check=True)
        done = subprocess.run(["bash", "-c", probe], cwd=work, capture_output=True, text=True,
                              env={"PATH": "/usr/bin:/bin", **env})
        assert done.returncode == 0, done.stderr
        assert ("RAN" in done.stdout) is ran, (env, done.stdout)


def _if(expr, ctx):
    return evaluate(expr.strip().removeprefix("${{").removesuffix("}}"), ctx)


def _fix_round_ctx(**over):
    """The paths the jobs' `if`s read in a fix round: no draft job ran."""
    ctx = {"needs.prep.outputs.go": "true", "needs.prep.outputs.mode": "fix", "needs.work.outputs.verify": "false",
           "needs.work.outputs.checked": "true", "needs.draft.outputs.family-read": "", "needs.family.outputs.read": "yes"}
    ctx.update(over)
    return ctx


def test_a_fix_round_after_a_failed_family_check_fails_again(tmp_path):
    """Review of #1754: the draft job runs in `start` alone, so in a fix
    round the family job reads the view again, `verify` runs for the check,
    and a removal that failed once fails again while it stays."""
    wf = workflow("autopilot.yml")
    family, verify = wf["jobs"]["family"], wf["jobs"]["verify"]
    assert _if(family["if"], _fix_round_ctx()) is True
    assert _if(family["if"], _fix_round_ctx(**{"needs.prep.outputs.mode": "start"})) is False
    assert "family" in verify["needs"]
    assert _if(verify["if"], _fix_round_ctx()) is True
    assert _if(verify["if"], _fix_round_ctx(**{"needs.family.outputs.read": "none"})) is False
    s = step("autopilot.yml", "The family's contracts (#1370)", job="verify")
    assert _if(s["if"], _fix_round_ctx()) is True
    work, base = _repo(tmp_path, "# API\n\n## Repo family\n\n" + BASE, "# API\n\n## Repo family\n\n" + section(["import_row"], []))
    ran = run(s, tmp_path, exprs={"needs.family.outputs.compat": json.dumps(view(SHOP)), "needs.work.outputs.base": base})
    assert json.loads((work / ".dx-verify" / "verify.json").read_text())["rc"] == 1
    assert "`export_row`" in (work / ".dx-verify" / "pre-pr.log").read_text()


def test_the_family_job_reads_with_no_code_and_a_failed_read_fails_closed(tmp_path):
    """It holds the bot's tokens, so it checks out none of the pull
    request's code; a read that fails is no view, never no family."""
    wf = workflow("autopilot.yml")
    family = wf["jobs"]["family"]
    assert family["permissions"] == {}
    assert family["outputs"]["read"] == "${{ steps.family.outputs.read }}" and family["outputs"]["compat"] == "${{ steps.compat.outputs.view }}"
    assert not any("actions/checkout" in str(x.get("uses", "")) for x in family["steps"])
    s = step("autopilot.yml", "The family (#1369)", job="family")
    for i, (env, read) in enumerate((({"SECTION": "no"}, "none"), ({"SECTION": "failed"}, "yes"), ({"SECTION": "yes", "READ": "none"}, "none"),
                                     ({"SECTION": "yes", "READ": "failed"}, "yes"), ({"SECTION": "yes", "NAMES": ""}, "yes"))):
        ran = run(s, tmp_path / str(i), env={"READ": "", "NAMES": "x", "REPOS_TOKEN": "t", **env})
        assert ran.code == 0, ran.stderr
        assert ran.output.get("read") == read, (env, ran.output)
        assert ran.output.get("view", "") == ("none" if read == "yes" else ""), (env, ran.output)
    compat = step("autopilot.yml", "The family's releases (#1370)", job="family")
    assert "steps.family.outputs.view != 'none'" in compat["if"]
    assert compat["run"] == step("autopilot.yml", "The family's releases (#1370)", job="draft")["run"]
