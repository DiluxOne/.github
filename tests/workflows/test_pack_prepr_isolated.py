"""#1203: the wordpress-plugin pack's `make pre-pr` runs in a mature plugin
without touching its host: composer, php and wp in the pack's PHP image, a
wp-env of its own on its own ports (destroyed at the end), the integration
suite on a network as CI runs it, and the steps the repository runs itself
left out of its dx.mk."""
import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
KIND = ROOT / "kinds" / "wordpress-plugin"
PACK = KIND / "pack.yml"

pytestmark = pytest.mark.skipif(not (shutil.which("make") and shutil.which("bash") and shutil.which("git") and shutil.which("jq")),
                                reason="make, bash, git and jq run the rendered dx.mk")


def pre_pr():
    spec = importlib.util.spec_from_file_location("pre_pr_1203", ROOT / "scripts" / "pre-pr.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# Each stub records how it was called, one JSON line: the command, its
# arguments, the directory and the wp-env ports it saw.
STUB = """#!/usr/bin/env bash
python3 -c 'import json, os, sys; print(json.dumps({"cmd": sys.argv[1], "args": sys.argv[2:], "cwd": os.getcwd(),
  "port": os.environ.get("WP_ENV_PORT", ""), "tests_port": os.environ.get("WP_ENV_TESTS_PORT", "")}))' "$(basename "$0")" "$@" >> "$DX_LOG"
"""


def make_pre_pr(tmp_path, policy=None, own_makefile="", fail_on=None, relative=False):
    """`make pre-pr` of a plugin checkout with the pack's dx.mk (the gate
    left out, it is tested on its own), against a central whose own
    scripts do nothing but the kind's, and with every outside command a
    stub: what ran, each as a dict of STUB. FAIL_ON: a text that fails
    the docker command that holds it. RELATIVE: DX_CENTRAL given from the
    checkout, as its default (.dx-central) is."""
    central = tmp_path / "central"
    (central / "scripts").mkdir(parents=True)
    for name in ("e2e-run.sh", "unit-suite.py", "repro-ways.py", "stage-plugin.sh"):
        (central / "scripts" / name).write_text("")
    shutil.copy(ROOT / "scripts" / "pre-pr.py", central / "scripts" / "pre-pr.py")
    for name in ("policy.py", "repos_conf.py"):
        shutil.copy(ROOT / "scripts" / name, central / "scripts" / name)
    (central / "kinds").symlink_to(ROOT / "kinds")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("docker", "composer", "php", "wp", "npm", "npx"):
        (bin_dir / name).write_text(STUB + (f'case "$*" in *{fail_on}*) exit 3 ;; esac\n' if fail_on and name == "docker" else ""))
        (bin_dir / name).chmod(0o755)
    work = tmp_path / "my-plugin"
    work.mkdir()
    (work / ".wp-env.json").write_text(json.dumps({"core": None, "plugins": ["."], "mappings": {"wp-content/mu-plugins/x": "./tests/mu"}}))
    if policy is not None:
        (work / ".github").mkdir()
        (work / ".github" / "review-policy.yml").write_text(yaml.safe_dump(policy))
    module = pre_pr()
    if policy is not None:
        dx_mk = module.render_kind("wordpress-plugin", own=module.own_steps(policy), gate=False)
    else:
        dx_mk = module.render(yaml.safe_load(PACK.read_text())["pre-pr-make"], gate=False)
    (work / "dx.mk").write_text(dx_mk)
    (work / "Makefile").write_text(own_makefile + "include dx.mk\n")
    env = {**os.environ, "DX_CENTRAL": os.path.relpath(central, work) if relative else str(central), "DX_LOG": str(tmp_path / "log.jsonl"),
           "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "TMPDIR": str(tmp_path)}
    for name in ("WP_ENV_PORT", "WP_ENV_TESTS_PORT", "WP_ENV_CORE", "DX_TOOLS", "DX_RUN"):
        env.pop(name, None)
    subprocess.run(["git", "init", "-q", str(work)], check=True, env=env)
    done = subprocess.run(["make", "-s", "pre-pr"], cwd=work, env=env, capture_output=True, text=True, timeout=120)
    log = tmp_path / "log.jsonl"
    ran = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    return done, ran, work


def test_c1_no_php_on_the_host(tmp_path):
    done, ran, work = make_pre_pr(tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    on_host = [(r["cmd"], r["args"][:2]) for r in ran if r["cmd"] in ("composer", "php", "wp")]
    assert on_host == [], f"composer, php or wp ran on the host: {on_host}"
    image = yaml.safe_load(PACK.read_text())["pre-pr-make"]["image"]
    docker = [r["args"] for r in ran if r["cmd"] == "docker"]
    assert docker and all(a[0] == "run" and image in a for a in docker), docker
    inside = [a[a.index(image) + 1:] for a in docker]
    assert ["composer", "lint"] in inside and ["composer", "stan"] in inside, inside
    assert any(a[0] == "php" and a[1].endswith("review-rules.php") for a in inside), inside
    assert any(a[0] == "php" and a[1].endswith("/wp") and a[2:4] == ["i18n", "make-pot"] for a in inside), inside
    # The checkout is mounted where it is, and run from there.
    assert all(f"{work}:{work}" in a and a[a.index("-w") + 1] == str(work) for a in docker), docker


def wp_env_calls(ran):
    return [r for r in ran if r["cmd"] == "npx" and r["args"][:1] == ["wp-env"]]


def test_c2_maintainer_env_untouched_own_ports_destroyed(tmp_path):
    done, ran, work = make_pre_pr(tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    own = work / "build" / "pre-pr"
    calls = wp_env_calls(ran)
    assert calls, "make pre-pr started no wp-env"
    # Every wp-env call is the pre-pr's own: its config under build/pre-pr,
    # never the checkout's, which is the one `make env` runs.
    assert [c["args"] for c in calls if c["cwd"] != str(own)] == [], calls
    # On its own ports, never wp-env's defaults (8888, 8889), which the
    # maintainer's environment holds.
    ports = {(c["port"], c["tests_port"]) for c in calls}
    assert len(ports) == 1, ports
    port, tests_port = ports.pop()
    assert port and tests_port and {port, tests_port}.isdisjoint({"8888", "8889"}), (port, tests_port)
    config = json.loads((own / ".wp-env.json").read_text())
    assert (str(config.get("port")), str(config.get("testsPort"))) == (port, tests_port), config
    # The checkout's own config, its paths read from build/pre-pr: the plugin
    # is mounted under the checkout's folder name, its mappings kept.
    assert config["plugins"] == ["../.."], config
    assert config["mappings"] == {"wp-content/mu-plugins/x": "../../tests/mu"}, config
    assert (work / ".wp-env.json").read_text() == json.dumps({"core": None, "plugins": ["."], "mappings": {"wp-content/mu-plugins/x": "./tests/mu"}})
    # Destroyed at the end, never only stopped.
    assert calls[0]["args"][:2] == ["wp-env", "start"] and calls[-1]["args"][:3] == ["wp-env", "destroy", "--force"], calls
    assert not [c for c in calls if c["args"][:2] == ["wp-env", "stop"]], calls


def test_c2_destroyed_even_when_a_step_fails(tmp_path):
    done, ran, work = make_pre_pr(tmp_path, fail_on="review-rules.php")
    assert done.returncode != 0
    calls = wp_env_calls(ran)
    assert calls and calls[-1]["args"][:3] == ["wp-env", "destroy", "--force"] and calls[-1]["cwd"] == str(work / "build" / "pre-pr"), calls


def test_c3_integration_on_a_network(tmp_path):
    done, ran, work = make_pre_pr(tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    calls = [c["args"] for c in wp_env_calls(ran)]
    suite = [i for i, a in enumerate(calls) if "phpunit-integration.xml" in " ".join(a)]
    assert len(suite) == 1, calls
    # Before it, the tests site is a network with the plugin network-activated,
    # as plugin-tests-wp.yml's integration job does (network-setup.sh).
    before = calls[:suite[0]]
    assert ["wp-env", "run", "tests-cli", "wp", "core", "is-installed", "--network"] in before, before
    assert ["wp-env", "run", "tests-cli", "wp", "plugin", "activate", work.name, "--network"] in before, before
    assert calls.index(["wp-env", "start"]) < before.index(["wp-env", "run", "tests-cli", "wp", "plugin", "activate", work.name, "--network"])


def test_c4_declared_own_steps_skipped_and_dx_tools_exported(tmp_path):
    # The repository says which of the pack's steps it runs itself, in its
    # .github/review-policy.yml; its dx.mk, rendered for it, leaves them out.
    repo = tmp_path / "repo"
    (repo / ".github").mkdir(parents=True)
    (repo / ".github" / "review-policy.yml").write_text("kind: wordpress-plugin\npre-pr-own: [lint, e2e]\n")
    rendered = subprocess.run(["python3", str(ROOT / "scripts" / "pre-pr.py"), "render", "wordpress-plugin", str(repo)],
                              capture_output=True, text=True)
    assert rendered.returncode == 0, rendered.stderr
    assert "composer lint" not in rendered.stdout and "e2e-run.sh" not in rendered.stdout, rendered.stdout
    assert "composer stan" in rendered.stdout and "phpunit-integration.xml" in rendered.stdout
    # And make pre-pr runs the rest, not those.
    done, ran, work = make_pre_pr(tmp_path / "run", policy={"kind": "wordpress-plugin", "pre-pr-own": ["lint", "e2e"]},
                                  own_makefile='where:\n\t@printf %s "$$DX_TOOLS" > where.txt\n')
    assert done.returncode == 0, done.stdout + done.stderr
    docker = [r["args"] for r in ran if r["cmd"] == "docker"]
    assert not [a for a in docker if a[-2:] == ["composer", "lint"]] and [a for a in docker if a[-2:] == ["composer", "stan"]], docker
    # A step the pack does not have is refused, naming the ones it has.
    (repo / ".github" / "review-policy.yml").write_text("kind: wordpress-plugin\npre-pr-own: [lnit]\n")
    refused = subprocess.run(["python3", str(ROOT / "scripts" / "pre-pr.py"), "render", "wordpress-plugin", str(repo)],
                             capture_output=True, text=True)
    assert refused.returncode != 0 and "lnit" in refused.stderr and "lint" in refused.stderr.replace("lnit", ""), refused.stderr
    # DX_TOOLS, the folder make pre-pr installs its tools in, is there for
    # any target of the Makefile, the repository's own too.
    where = subprocess.run(["make", "-s", "where"], cwd=work, capture_output=True, text=True,
                           env={k: v for k, v in os.environ.items() if k != "DX_TOOLS"})
    assert where.returncode == 0, where.stderr
    assert (work / "where.txt").read_text() == str(work / ".git" / "dx-tools")
    # The pack's tools line installs there when DX_TOOLS says so.
    line = next(l for l in yaml.safe_load(PACK.read_text())["pre-pr-make"]["run"] if l.startswith("dx_tools="))
    got = subprocess.run(["bash", "-e", "-c", f'{line}; printf %s "$dx_tools"'], cwd=work, capture_output=True, text=True,
                         env={"PATH": os.environ["PATH"], "DX_TOOLS": str(tmp_path / "elsewhere")})
    assert got.stdout == str(tmp_path / "elsewhere"), got.stderr


def test_c3_a_relative_central_reaches_the_network_setup(tmp_path):
    # DX_CENTRAL's default is relative to the checkout (.dx-central); the
    # steps that run from build/pre-pr still find its scripts.
    done, ran, work = make_pre_pr(tmp_path, relative=True)
    assert done.returncode == 0, done.stdout + done.stderr
    calls = [c["args"] for c in wp_env_calls(ran)]
    assert ["wp-env", "run", "tests-cli", "wp", "plugin", "activate", work.name, "--network"] in calls, calls
