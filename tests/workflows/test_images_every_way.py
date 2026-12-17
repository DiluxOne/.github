"""Every way a plugin's environment starts pulls its images from the mirror (#1287).

#1278 moved the images wp-env starts to the organisation's mirror for the
plugin workflows' wp-env step alone. The autopilot's `make pre-pr` (whose
`make install` runs the pack's `docker run composer:2`) and Test first's
ways still pulled from Docker Hub anonymously, and its rate limit threw away
two hours of an agent's work. The kind's list (kinds/wordpress-plugin/
images.yml) names every image dx.mk and wp-env use; the autopilot's pre-pr
steps and repro-run.sh's setup pull them from the mirror first
(images.sh pull), and one the mirror lacks falls back to Docker Hub with a
warning that names it."""
import os
import sys

import yaml

sys.path.insert(0, os.path.dirname(__file__))
from steps import ROOT  # noqa: E402

KIND = ROOT / "kinds" / "wordpress-plugin"


def listed():
    return yaml.safe_load((KIND / "images.yml").read_text(encoding="utf-8"))["images"]


def test_c1_the_list_covers_dx_mk_images():
    pack = yaml.safe_load((KIND / "pack.yml").read_text(encoding="utf-8"))
    # The image dx.mk runs composer, php and wp in (pre-pr.py in_image).
    dx_mk = pack["pre-pr-make"]["image"]
    assert dx_mk == "composer:2"
    images = listed()
    assert dx_mk in images, f"the mirror's list lacks dx.mk's image {dx_mk}"
    # And wp-env's own, as before.
    for image in ("mariadb:lts", "wordpress:php{php}", "wordpress:cli-php{php}"):
        assert image in images, image
