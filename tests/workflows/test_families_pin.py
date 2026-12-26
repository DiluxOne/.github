"""The copy of the family reader is pinned (#1367 C2).

scripts/families/PIN.yml records the upstream repository, its version and
the sha256 of every copied file; `scripts/families.py verify` fails, naming
each file, when a copy differs from its pin, is missing, or is not pinned.
It runs in the scripts job and in `make pre-pr`."""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "families.py"
HOME = ROOT / "scripts" / "families"


def need(path):
    assert path.exists(), f"{path.relative_to(ROOT)} is missing"


def verify(home):
    need(SCRIPT)
    return subprocess.run([sys.executable, str(SCRIPT), "verify", "--root", str(home)], capture_output=True, text=True, timeout=60)


def copy(tmp_path):
    need(HOME / "PIN.yml")
    dest = tmp_path / "families"
    shutil.copytree(HOME, dest)
    return dest


def test_c2_the_pin_names_upstream_its_version_and_every_file():
    need(HOME / "PIN.yml")
    pin = (HOME / "PIN.yml").read_text(encoding="utf-8")
    assert "upstream: DiluxOne/dilux-agentic-workflow" in pin
    assert "\nversion: " in pin
    assert "reader.py:" in pin and "schema.json:" in pin and "examples/invalid-duplicate-across/family.yml:" in pin


def test_c2_the_copy_as_pinned_passes():
    got = verify(HOME)
    assert got.returncode == 0, got.stdout + got.stderr


def test_c2_a_copy_changed_by_one_byte_fails_naming_it(tmp_path):
    dest = copy(tmp_path)
    reader = dest / "reader.py"
    data = bytearray(reader.read_bytes())
    data[-2] = (data[-2] + 1) % 256
    reader.write_bytes(bytes(data))
    got = verify(dest)
    assert got.returncode == 1, got.stdout + got.stderr
    assert "reader.py" in got.stdout + got.stderr


def test_c2_a_changed_example_fails_too(tmp_path):
    dest = copy(tmp_path)
    example = dest / "examples" / "valid-minimal" / "expected.json"
    example.write_text(example.read_text(encoding="utf-8") + " ", encoding="utf-8")
    got = verify(dest)
    assert got.returncode == 1
    assert "examples/valid-minimal/expected.json" in got.stdout + got.stderr


def test_c2_a_file_missing_or_not_pinned_fails(tmp_path):
    dest = copy(tmp_path)
    (dest / "schema.json").unlink()
    (dest / "extra.py").write_text("print(1)\n", encoding="utf-8")
    got = verify(dest)
    assert got.returncode == 1
    out = got.stdout + got.stderr
    assert "schema.json" in out and "extra.py" in out


def test_c2_verify_runs_in_the_scripts_job_and_in_pre_pr():
    workflow = (ROOT / ".github" / "workflows" / "pull-request.yml").read_text(encoding="utf-8")
    assert "python3 scripts/families.py --test" in workflow
    assert "python3 scripts/families.py verify" in workflow
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert "families.py verify" in makefile
