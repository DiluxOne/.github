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


# What wp-env starts for a site on PHP 8.5 (@wordpress/env: the database, and
# the WordPress and WP-CLI images it builds its own from).
WP_ENV_85 = ["mariadb:lts", "wordpress:php8.5", "wordpress:cli-php8.5"]


def setup_step(tmp_path, job, docker=":"):
    """The job's setup before `npx wp-env start`, as GitHub's runner runs it."""
    s = step("plugin-tests-wp.yml", "Offline (mounted)", job=job)
    return run(s, tmp_path, stubs={"docker": docker},
               env={"GITHUB_ACTIONS": "true", "WP_ENV_PHP_VERSION": "8.5"},
               files={".wp-env.json": '{"plugins": ["."]}'})


def test_c2_mirrored_images_are_tagged_before_wp_env(tmp_path):
    wf = workflow("plugin-tests-wp.yml")
    for job in ("integration", "e2e"):
        assert wf["jobs"][job]["env"]["WP_ENV_PHP_VERSION"], job
        order = [s.get("name") or s.get("run") for _, s in steps_of(wf, job)]
        assert order.index("Offline (mounted)") < order.index("npx wp-env start"), job

        ran = setup_step(tmp_path / job, job)
        assert ran.code == 0, ran.stderr
        docker = ran.of("docker")
        for image in WP_ENV_85:
            pulled = ["pull", "--quiet", f"ghcr.io/diluxone/{image}"]
            tagged = ["tag", f"ghcr.io/diluxone/{image}", image]
            assert pulled in docker and tagged in docker, (job, image, docker)
            assert docker.index(pulled) < docker.index(tagged)
        # Nothing comes from Docker Hub: every pull is the mirror's.
        assert all(c[-1].startswith("ghcr.io/diluxone/") for c in docker if c[0] == "pull"), docker
        assert "::warning::" not in ran.stdout + ran.stderr


def test_c3_a_missing_image_falls_back_with_a_warning(tmp_path):
    missing = "wordpress:cli-php8.5"
    lacks = f'[ "$1" = pull ] && [ "$3" = "ghcr.io/diluxone/{missing}" ] && exit 1; :'
    for job in ("integration", "e2e"):
        ran = setup_step(tmp_path / job, job, docker=lacks)
        assert ran.code == 0, ran.stderr
        warnings = [line for line in (ran.stdout + ran.stderr).splitlines() if line.startswith("::warning::")]
        assert len(warnings) == 1 and missing in warnings[0] and "Docker Hub" in warnings[0], warnings
        docker = ran.of("docker")
        # Not tagged, so wp-env pulls it from Docker Hub as before; the
        # others still come from the mirror.
        assert not any(c[0] == "tag" and c[-1] == missing for c in docker), docker
        for image in WP_ENV_85:
            if image != missing:
                assert ["tag", f"ghcr.io/diluxone/{image}", image] in docker, (job, image)


def test_c4_only_the_plugin_step_asks_for_the_pull(tmp_path):
    """The pull is keyed on DX_IMAGES_PULL, which plugin-tests-wp.yml's step
    alone sets, never on GITHUB_ACTIONS: every test that runs
    `offline-setup.sh apply` inherits GITHUB_ACTIONS=true from the runner,
    and pulled the real images from ghcr.io until Scripts (self-tests) ran
    out of time (#1278)."""
    for job in ("integration", "e2e"):
        env = step("plugin-tests-wp.yml", "Offline (mounted)", job=job).get("env") or {}
        assert env.get("DX_IMAGES_PULL") == "true", (job, env)
    apply = {"run": "bash .dx-central/kinds/wordpress-plugin/offline-setup.sh apply"}
    ran = run(apply, tmp_path, stubs={"docker": ":"},
              env={"GITHUB_ACTIONS": "true", "WP_ENV_PHP_VERSION": "8.5", "DX_IMAGES_PULL": ""},
              files={".wp-env.json": '{"plugins": ["."]}'})
    assert ran.code == 0, ran.stderr
    assert ran.of("docker") == [], ran.of("docker")
