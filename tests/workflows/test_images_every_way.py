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
import json
import os
import subprocess
import sys

import yaml

sys.path.insert(0, os.path.dirname(__file__))
from steps import ROOT, run, step, steps_of  # noqa: E402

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


# --- C2 ---------------------------------------------------------------------
STEP = "The images from the organisation's mirror"
POLICY = {".github/review-policy.yml": "kind: wordpress-plugin\n", ".wp-env.json": '{"phpVersion": "8.4"}'}
# docker, stubbed: each call one line of LOG (or of the step's record).
DOCKER = 'printf "docker %s\\n" "$*" >> "${LOG:-/dev/null}"; case " $* " in *" $FAIL "*) [ -z "$FAIL" ] ;; *) : ;; esac'


def names(job):
    return [s.get("name") for _, s in steps_of("autopilot.yml", job)]


def way(tmp_path, fail):
    """repro-run.sh run on a plugin's tree whose way's setup starts with a
    docker command, docker stubbed (FAIL: the reference it fails on); its
    process and the docker log."""
    tree, bin_dir, log = tmp_path / "tree", tmp_path / "bin", tmp_path / "log"
    for d in (tree / ".github", bin_dir):
        d.mkdir(parents=True)
    for rel, text in POLICY.items():
        (tree / rel).write_text(text)
    (bin_dir / "docker").write_text("#!/usr/bin/env bash\n" + DOCKER + "\n")
    (bin_dir / "docker").chmod(0o755)
    (tmp_path / "src.ts").write_text("x\n")
    junit = '<testsuites><testsuite><testcase name="x" classname="issue-1.spec.ts"/></testsuite></testsuites>'
    spec = {"setup": ["docker run --rm composer:2 true"], "run": f"printf %s '{junit}' > build/j.xml",
            "junit": "build/j.xml", "minutes": 1}
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "RUNNER_"))}
    env.update({"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "LOG": str(log), "FAIL": fail,
                "DX_REPRO_UNCONFINED": "1", "SPEC": json.dumps(spec), "TEST": "tests/e2e/repro/issue-1.spec.ts",
                "RUNNER_TEMP": str(tmp_path)})
    # Unset: repro-run.sh pulls by default.
    env.pop("DX_IMAGES_PULL", None)
    proc = subprocess.run(["bash", str(ROOT / "scripts" / "repro-run.sh"), "run", str(tmp_path / "src.ts"), str(tmp_path / "out")],
                          cwd=tree, env=env, capture_output=True, text=True, timeout=120)
    return proc, log


def test_c2_pre_pr_and_ways_pull_from_the_mirror_first(tmp_path):
    # The autopilot: in `work` before the agent (whose `check` runs make
    # pre-pr), in `verify` before `make pre-pr`, and after the room on the
    # runner's disk, which removes the Docker images the runner caches.
    for job, first in (("work", "Claude works"), ("verify", "make pre-pr")):
        n = names(job)
        assert STEP in n, f"{job} pulls no image from the mirror"
        assert n.index("Room on the runner's disk") < n.index(STEP) < n.index(first), job
        s = step("autopilot.yml", STEP, job)
        ran = run(s, tmp_path / job, stubs={"docker": DOCKER}, files=POLICY, env={"FAIL": ""})
        assert ran.code == 0, ran.stderr
        docker = ran.of("docker")
        for image in ("composer:2", "mariadb:lts", "wordpress:php8.4", "wordpress:cli-php8.4"):
            assert ["pull", "--quiet", f"ghcr.io/diluxone/{image}"] in docker, (job, image)
            assert ["tag", f"ghcr.io/diluxone/{image}", image] in docker, (job, image)
        # A repository of another kind pulls nothing.
        other = run(s, tmp_path / f"{job}-other", stubs={"docker": DOCKER},
                    files={".github/review-policy.yml": "kind: engine-test\n"}, env={"FAIL": ""})
        assert other.code == 0 and other.of("docker") == [], other.stderr
        # And so does one with no review policy.
        none = run(s, tmp_path / f"{job}-none", stubs={"docker": DOCKER}, env={"FAIL": ""})
        assert none.code == 0 and none.of("docker") == [], none.stderr

    # Test first's ways: repro-run.sh pulls them before the way's setup,
    # whose first command is the docker one.
    proc, log = way(tmp_path, "")
    assert proc.returncode == 0, proc.stderr
    assert "outcome=passed" in proc.stdout, proc.stdout
    calls = log.read_text().splitlines()
    first = calls.index("docker run --rm composer:2 true")
    for image in ("composer:2", "mariadb:lts", "wordpress:cli-php8.4"):
        assert calls.index(f"docker pull --quiet ghcr.io/diluxone/{image}") < first, image
        assert calls.index(f"docker tag ghcr.io/diluxone/{image} {image}") < first, image


def test_c3_a_missing_image_falls_back_with_a_warning(tmp_path):
    lacks = "ghcr.io/diluxone/composer:2"
    # The autopilot's pre-pr steps: the step goes on, warns by name, and
    # leaves composer:2 untagged, for Docker to pull from Docker Hub.
    for job in ("work", "verify"):
        s = step("autopilot.yml", STEP, job)
        ran = run(s, tmp_path / job, stubs={"docker": DOCKER}, files=POLICY, env={"FAIL": lacks})
        assert ran.code == 0, ran.stderr
        warned = [line for line in (ran.stdout + ran.stderr).splitlines() if line.startswith("::warning::")]
        assert any("composer:2" in line and "Docker Hub" in line for line in warned), (job, ran.stdout)
        assert ["tag", lacks, "composer:2"] not in ran.of("docker"), job
        # The others still from the mirror.
        assert ["tag", "ghcr.io/diluxone/mariadb:lts", "mariadb:lts"] in ran.of("docker"), job

    # Test first's ways: the same warning, and the way's setup still runs.
    proc, log = way(tmp_path, lacks)
    assert proc.returncode == 0, proc.stderr
    assert "outcome=passed" in proc.stdout, proc.stdout
    assert any(line.startswith("::warning::") and "composer:2" in line and "Docker Hub" in line
               for line in proc.stdout.splitlines()), proc.stdout
    calls = log.read_text().splitlines()
    assert f"docker tag {lacks} composer:2" not in calls
    assert "docker run --rm composer:2 true" in calls
