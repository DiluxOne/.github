"""The "Test first" check runs a WordPress plugin's network specs on a
network (#1032, kinds/wordpress-plugin/pack.yml, scripts/test-first.py): a
spec under tests/e2e/network/ runs through the pack's `browser-network`
way, on the tests site turned into a subdirectory network with the plugin
network-activated (kinds/wordpress-plugin/network-setup.sh) and the
repository's playwright.network.config.ts; every other spec keeps the
single-site `browser` way, as before.

Each case builds a `wordpress-plugin` repository in `tmp_path` with real
commits at a base and a head and drives `plan` (and `run`, with `npx`
stubbed on PATH) as the workflow does."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
KIND = ROOT / "kinds" / "wordpress-plugin"


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


TF = load("test-first")
WAYS = load("repro-ways")
PACK = WAYS.read(str(KIND / "pack.yml"))


class Repo:
    def __init__(self, path):
        import subprocess
        self.path = path
        self.run = subprocess.run
        self.git("init", "-q", ".")

    def git(self, *args):
        return self.run(["git", *args], cwd=self.path, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, files, message):
        for name, text in files.items():
            target = self.path / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "-c", "user.name=t", "-c", "user.email=t@t",
                 "commit", "-qm", message)
        return self.git("rev-parse", "HEAD")


@pytest.fixture
def fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("DX_REPRO_UNCONFINED", "1")
    monkeypatch.setenv("REPO", "Acme/none-such")
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    (tmp_path / "repo").mkdir()
    return Repo(tmp_path / "repo")


def plan_of(repo, spec, title="fix: a"):
    base = repo.commit({".github/review-policy.yml": "kind: wordpress-plugin\n", "plugin.php": "<?php\n"}, "chore: base")
    head = repo.commit({spec: "x\n"}, title)
    return TF.plan(str(repo.path), str(ROOT), title, base, head, "none-such", 7), base, head


def test_c1_a_network_spec_plans_the_network_way(fresh):
    plan, _, _ = plan_of(fresh, "tests/e2e/network/x.spec.ts")
    assert plan["result"] == "run", plan["message"]
    [test] = plan["tests"]
    assert (test["test"], test["way"], test["sandbox"]) == ("tests/e2e/network/x.spec.ts", "browser-network", "")
    spec = test["spec"]
    kind = str(KIND)
    # The single site's setup, then the network on it.
    assert spec["setup"][:4] == ["npm ci --no-audit --no-fund", "npx playwright install --with-deps chromium",
                                 f"cp {kind}/playwright.dx-repro-network.config.ts playwright.dx-repro-network.config.ts",
                                 "npx wp-env start"]
    assert spec["setup"][4] == f'bash {kind}/network-setup.sh "${{PWD##*/}}"'
    assert spec["run"] == "npx playwright test -c playwright.dx-repro-network.config.ts --project=chromium tests/e2e/network/x.spec.ts"
    browser = PACK["repro"]["ways"]["browser"]
    assert (spec["junit"], spec["teardown"], spec["minutes"]) == (browser["junit"], browser["teardown"], browser["minutes"])


def test_c1_the_network_way_is_declared_after_the_browser_way_so_a_reproduction_keeps_the_single_site():
    ways = list(PACK["repro"]["ways"])
    assert ways.index("browser") < ways.index("browser-network")
    assert WAYS.pick(WAYS.merged(PACK, {}), "browser")[0] == "browser"
    assert WAYS.problems(WAYS.merged(PACK, {})) == []
    assert PACK["repro"]["ways"]["browser-network"]["needs"] == [".wp-env.json", "package.json", "playwright.network.config.ts"]


def test_c1_the_network_configuration_builds_on_the_repositorys_network_one():
    config = (KIND / "playwright.dx-repro-network.config.ts").read_text(encoding="utf-8")
    assert "import base from './playwright.network.config';" in config
    for said in ("retries: 0", "outputFile: 'build/dx-repro-junit.xml'", "name: 'chromium'", "testMatch: /\\.spec\\.ts$/"):
        assert said in config, said
