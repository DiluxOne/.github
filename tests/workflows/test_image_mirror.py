"""The images a plugin's wp-env starts come from the organisation's mirror (#1277).

Docker Hub rate-limits anonymous pulls per IP, and GitHub's runners share
theirs: a plugin's wp-env jobs went red before any test ran. The kind's pack
lists the images (kinds/wordpress-plugin/images.yml); image-mirror.yml copies
each to ghcr.io/diluxone under the same tag, and before `npx wp-env start`
the kind's setup (offline-setup.sh apply, kinds/wordpress-plugin/images.sh
pull) pulls them from there and tags them under Docker Hub's names, so
wp-env finds them locally. An image the mirror lacks falls back to Docker Hub
with a warning."""
import os
import sys

import yaml

sys.path.insert(0, os.path.dirname(__file__))
from steps import ROOT, run, step, steps_of, workflow  # noqa: E402

IMAGES = ROOT / "kinds" / "wordpress-plugin" / "images.yml"
MIRROR = ROOT / ".github" / "workflows" / "image-mirror.yml"
PACK = ROOT / "kinds" / "wordpress-plugin" / "pack.yml"


def listed():
    assert IMAGES.is_file(), "the kind's pack lists no images (kinds/wordpress-plugin/images.yml)"
    data = yaml.safe_load(IMAGES.read_text(encoding="utf-8"))
    assert data["mirror"] == "ghcr.io/diluxone"
    return data["images"]


def pack_php():
    php = yaml.safe_load(PACK.read_text(encoding="utf-8"))["settings"]["php"]
    return sorted({php["tools"], php["minimum"]})


def mirrored():
    """The Docker Hub references the mirror must hold: each listed image, on
    every PHP of the pack where it names one."""
    out = []
    for image in listed():
        out += [image.replace("{php}", v) for v in pack_php()] if "{php}" in image else [image]
    return out


def mirror_step(tmp_path, stubs, env=None):
    assert MIRROR.is_file(), "no mirror workflow (.github/workflows/image-mirror.yml)"
    work = tmp_path / "work"
    work.mkdir(parents=True, exist_ok=True)
    (work / "kinds").symlink_to(ROOT / "kinds")
    return run(step("image-mirror.yml", "Copy the images to the mirror"), tmp_path,
               stubs=stubs, env={"DX_MIRROR_WAIT": "0", **(env or {})})


def test_c1_every_listed_image_is_copied(tmp_path):
    want = mirrored()
    assert "mariadb:lts" in want and any(i.startswith("wordpress:cli-php") for i in want)
    wf = workflow("image-mirror.yml")
    on = wf.get("on", wf.get(True))
    assert "schedule" in on, "the mirror runs daily"
    assert "kinds/wordpress-plugin/images.yml" in on["push"]["paths"], "and when the list changes"
    assert on["push"]["branches"] == ["main"]
    job = wf["jobs"]["mirror"]
    assert job["permissions"] == {"contents": "read", "packages": "write"}
    assert "refs/heads/main" in job["if"] and "DiluxOne/.github" in job["if"]

    ran = mirror_step(tmp_path, {"docker": ":"})
    assert ran.code == 0, ran.stderr
    created = [c for c in ran.of("docker") if c[:3] == ["buildx", "imagetools", "create"]]
    for image in want:
        name = image if "/" in image else f"library/{image}"
        assert ["buildx", "imagetools", "create", "--tag", f"ghcr.io/diluxone/{image}", f"docker.io/{name}"] in created, image
        assert ["buildx", "imagetools", "inspect", f"ghcr.io/diluxone/{image}"] in ran.of("docker"), image
    assert len(created) == len(want)

    # One that cannot be copied fails the run, naming it, after the others.
    bad = next(i for i in want if i.startswith("wordpress:cli-php"))
    failing = f'[ "$1 $2 $3" = "buildx imagetools create" ] && [ "$5" = "ghcr.io/diluxone/{bad}" ] && exit 1; :'
    ran = mirror_step(tmp_path / "again", {"docker": failing})
    assert ran.code != 0
    assert bad in ran.stdout + ran.stderr
    done = [c[4] for c in ran.of("docker") if c[:3] == ["buildx", "imagetools", "create"]]
    assert {f"ghcr.io/diluxone/{i}" for i in want} <= set(done)
