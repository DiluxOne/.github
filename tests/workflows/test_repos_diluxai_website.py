"""#1294: DiluxOne/diluxai-website (diluxai.com) is in repos.yml, unclassified
like diluxone-website, with its own Project, so the sync and the drift check
cover it."""
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import repos_conf  # noqa: E402

NAME = "diluxai-website"


def conf():
    return yaml.safe_load((ROOT / "repos.yml").read_text(encoding="utf-8"))


def test_c1_listed_unclassified_with_a_project():
    c = conf()
    found = repos_conf.entry(c, NAME)
    assert found, "repos.yml has no diluxai-website entry"
    assert found.get("kinds") == []
    project = repos_conf.value(c, NAME, "project")
    assert isinstance(project, int) and not isinstance(project, bool) and project > 0
    assert NAME not in (c.get("exclude") or [])
    assert NAME not in (c.get("no-workflows") or [])


def sync():
    import importlib.util
    spec = importlib.util.spec_from_file_location("sync_repos_1294", ROOT / "scripts" / "sync-repos.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_c2_no_drift_after_the_sync_and_linked_to_its_project(capsys):
    mod = sync()
    c = conf()
    calls = []

    class Out:
        returncode, stdout, stderr = 0, "", ""

    def gh(*args, **kwargs):
        calls.append(args)
        return Out()

    # The state after org-adopt's sync: adopted, the configuration attached.
    mod.gh = gh
    mod.ORG = "DiluxOne"
    mod.property_values = lambda names, prop=None: {n: "true" for n in names}
    mod.security_configuration = lambda conf, visibility=None: (7, "dx", "all")
    mod.attached_configuration = lambda full: 7
    assert mod.listed(NAME) is not None, "sync-repos.py does not see it in repos.yml"
    assert mod.adoption_drift({"name": NAME}, c) == []

    mod.sync_project({"name": NAME}, c, False)
    project = repos_conf.value(c, NAME, "project")
    assert ("project", "link", str(project), "--owner", "DiluxOne", "--repo", f"DiluxOne/{NAME}") in calls
    assert f"linked to the Project {project}" in capsys.readouterr().out
