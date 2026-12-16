"""#1248: offline-setup.sh `apply` mounts wp-content/mu-plugins as a folder
of the run (build/dx-offline/mu-plugins/, the runner's own), so a plugin's
tests can still write must-use plugins of their own through the cli
container; a single-file mount made Docker create the folder as root. A
repository that maps the folder itself keeps its mapping."""
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KIND = ROOT / "kinds" / "wordpress-plugin"


def apply(where, override=None):
    if override is not None:
        (where / ".wp-env.override.json").write_text(json.dumps(override), encoding="utf-8")
    done = subprocess.run(["bash", str(KIND / "offline-setup.sh"), "apply"], cwd=where, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return json.loads((where / ".wp-env.override.json").read_text())["mappings"]


def test_c1_mu_plugins_is_a_folder_of_the_run(tmp_path):
    mappings = apply(tmp_path)
    assert mappings.get("wp-content/mu-plugins") == "./build/dx-offline/mu-plugins", mappings
    assert "wp-content/mu-plugins/dx-offline.php" not in mappings, mappings
    assert (tmp_path / "build/dx-offline/mu-plugins/dx-offline.php").read_bytes() == (KIND / "offline-mu-plugin.php").read_bytes()


def test_c2_a_repository_folder_mapping_stays(tmp_path):
    mappings = apply(tmp_path, {"mappings": {"wp-content/mu-plugins": "./tests/mu"}})
    assert mappings["wp-content/mu-plugins"] == "./tests/mu", mappings
    assert mappings.get("wp-content/mu-plugins/dx-offline.php") == "./build/dx-offline/mu-plugins/dx-offline.php", mappings
