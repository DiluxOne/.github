"""One version of each tool, the same locally and in CI (#1068 C1, C2):
each tool the checks and `make pre-pr` both run has its version written once, in
tools/versions.yml; the shared workflows and each kind's `make pre-pr`
install it from there with scripts/tool.sh, and nothing else writes it."""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERSIONS = ROOT / "tools" / "versions.yml"
TOOL = ROOT / "scripts" / "tool.sh"
CHECKS = ROOT / ".github" / "workflows" / "plugin-checks-wp.yml"
PACK = ROOT / "kinds" / "wordpress-plugin" / "pack.yml"

# What writes a tool's version or its download, anywhere but the file.
PINNED = (re.compile(r"wp-cli-\d+\.\d+"), re.compile(r"wp-cli/releases/download/v\d"),
          re.compile(r"\b[0-9a-f]{128}\b"), re.compile(r"wordpress:cli(?:-[\d.]+)?\b"))


def version_of(tool):
    assert VERSIONS.exists() and TOOL.exists(), "no tools/versions.yml and scripts/tool.sh"
    out = subprocess.run(["bash", str(TOOL), "version", tool], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


def test_ci_and_make_pre_pr_install_wp_cli_from_the_same_file():
    version = version_of("wp-cli")
    assert re.fullmatch(r"\d+\.\d+\.\d+", version), version
    checks = CHECKS.read_text(encoding="utf-8")
    # Both i18n jobs install it with the script, from a checkout that has it.
    assert checks.count('bash .dx-central/scripts/tool.sh wp-cli "$RUNNER_TEMP/wp"') == 2
    assert checks.count("            scripts/tool.sh\n            tools/versions.yml\n") == 2
    # make pre-pr, as dx.mk renders it, installs the same one first on PATH.
    rendered = subprocess.run(["python3", str(ROOT / "scripts" / "pre-pr.py"), "render", "wordpress-plugin"],
                              capture_output=True, text=True, check=True).stdout
    assert 'bash "$$central/scripts/tool.sh" wp-cli "$$dx_tools/wp"' in rendered
    assert 'export PATH="$$dx_tools:$$PATH"' in rendered


def test_make_pre_pr_uses_that_wp_cli_as_the_i18n_check_does(tmp_path):
    """The pinned WP-CLI is used: the last line of `make pre-pr` extracts
    the shipped tree's strings with it, and a warning fails it, as the pull
    request's i18n check does."""
    import yaml
    line = yaml.safe_load(PACK.read_text(encoding="utf-8"))["pre-pr-make"]["run"][-1]
    stub = tmp_path / "bin"
    stub.mkdir()
    (tmp_path / "tree").mkdir()

    def run_with(output):
        (stub / "wp").write_text(f"#!/bin/sh\necho \"$*\" > {tmp_path}/args\nprintf '%s\\n' '{output}'\n", encoding="utf-8")
        (stub / "wp").chmod(0o755)
        return subprocess.run(["bash", "-c", f'tree={tmp_path}/tree; {line}'], capture_output=True, text=True,
                              cwd=tmp_path, env={"PATH": f"{stub}:/usr/bin:/bin"})

    assert run_with("Success: POT file successfully generated.").returncode == 0
    args = (tmp_path / "args").read_text().split()
    assert args[:3] == ["i18n", "make-pot", f"{tmp_path}/tree"]
    # The domain is the plugin's `Text Domain` header, never the folder's name.
    assert not [a for a in args if a.startswith(("--domain", "--slug"))]
    warned = run_with("Warning: The string uses a dynamic domain.")
    assert warned.returncode == 1 and "make-pot reported warnings" in warned.stderr


def test_no_workflow_or_pack_writes_a_tools_version():
    """Nothing else changes the version: no workflow, workflow template or
    pack holds a WP-CLI version, its download or a checksum of its own."""
    version_of("wp-cli")
    files = (list((ROOT / ".github" / "workflows").glob("*.yml")) + list((ROOT / "workflow-templates").glob("*.yml"))
             + list((ROOT / "kinds").glob("*/pack.yml")))
    found = [(f.name, p.pattern) for f in files for p in PINNED if p.search(f.read_text(encoding="utf-8"))]
    assert found == [], found


def test_a_makefile_with_its_own_wp_cli_image_is_drift():
    """The drift check reports a Makefile that runs another WP-CLI (Offload
    and Users ran the unpinned `wordpress:cli`, 3.0.1 when CI pinned 2.12.0)."""
    version = version_of("wp-cli")
    import importlib.util
    spec = importlib.util.spec_from_file_location("pre_pr_1068", ROOT / "scripts" / "pre-pr.py")
    pre_pr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pre_pr)
    drift = getattr(pre_pr, "tool_drift", lambda text: [])
    assert len(drift("WP_CLI_IMAGE ?= wordpress:cli\n")) == 1
    assert len(drift("WP_CLI_IMAGE ?= wordpress:cli-0.0.1\n")) == 1
    assert drift(f"WP_CLI_IMAGE ?= wordpress:cli-{version}\n") == []


def test_the_tools_folder_is_in_the_git_directory_or_outside_any_tree(tmp_path):
    """make pre-pr puts WP-CLI in the git directory, never in the tree, and
    still runs outside a git checkout (a folder of TMPDIR)."""
    import yaml
    line = next(l for l in yaml.safe_load(PACK.read_text(encoding="utf-8"))["pre-pr-make"]["run"] if l.startswith("dx_tools="))
    env = {"PATH": "/usr/bin:/bin", "TMPDIR": str(tmp_path / "tmp"), "HOME": str(tmp_path)}
    plain = tmp_path / "plain"
    plain.mkdir()
    out = subprocess.run(["bash", "-e", "-c", f'{line}; printf %s "$dx_tools"'], cwd=plain, env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert out.stdout == f"{tmp_path}/tmp/dx-pre-pr/dx-tools"
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True, env=env)
    out = subprocess.run(["bash", "-e", "-c", f'{line}; printf %s "$dx_tools"'], cwd=repo, env=env, capture_output=True, text=True)
    assert out.returncode == 0 and out.stdout == f"{repo}/.git/dx-tools", out.stderr
