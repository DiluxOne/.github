"""#2072, #2106: what decides the next step in each repository, asked of the
real repos.yml through the command the hourly sweep asks: the table in
DiluxOne/diluxone-fm (`decision-engine: table`, #2030); today's passes with the
table beside them in two (`compare`, #2029); today's passes alone in every
other one (`today`)."""
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
TABLE = "diluxone-fm"
COMPARE = [".github", "dilux-agentic-workflow"]
# From the file, so that a repository added later is covered.
OTHERS = [n for n in yaml.safe_load((ROOT / "repos.yml").read_text(encoding="utf-8"))["repos"] if n not in (TABLE, *COMPARE)]


def engine(name):
    """What the command prints for a repository. It warns of a value it does
    not know, or a file it cannot read, and prints `today`: no warning here."""
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "settings.py"), "decision-engine", f"DiluxOne/{name}"],
                         capture_output=True, text=True, cwd=ROOT)
    assert (out.returncode, out.stderr) == (0, ""), out.stdout + out.stderr
    return out.stdout.strip()


def test_c1_the_table_decides_in_diluxone_fm():
    assert engine(TABLE) == "table"


@pytest.mark.parametrize("name", COMPARE)
def test_c1_each_of_the_three_compares(name):
    assert engine(name) == "compare"


def test_c2_every_other_repository_is_at_today():
    assert OTHERS, "repos.yml names no other repository"
    assert {n: engine(n) for n in OTHERS} == dict.fromkeys(OTHERS, "today")
