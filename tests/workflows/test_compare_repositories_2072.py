"""#2072: the three repositories where the table of the next step runs beside
today's passes (`decision-engine: compare`, #2029), asked of the real
repos.yml through the command the hourly sweep asks."""
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
COMPARE = [".github", "dilux-agentic-workflow", "diluxone-fm"]
# From the file, so that a repository added later is covered.
OTHERS = [n for n in yaml.safe_load((ROOT / "repos.yml").read_text(encoding="utf-8"))["repos"] if n not in COMPARE]


def engine(name):
    """What the command prints for a repository. It warns of a value it does
    not know, or a file it cannot read, and prints `today`: no warning here."""
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "settings.py"), "decision-engine", f"DiluxOne/{name}"],
                         capture_output=True, text=True, cwd=ROOT)
    assert (out.returncode, out.stderr) == (0, ""), out.stdout + out.stderr
    return out.stdout.strip()


@pytest.mark.parametrize("name", COMPARE)
def test_c1_each_of_the_three_compares(name):
    assert engine(name) == "compare"


def test_c2_every_other_repository_is_at_today():
    assert OTHERS, "repos.yml names no other repository"
    assert {n: engine(n) for n in OTHERS} == dict.fromkeys(OTHERS, "today")
