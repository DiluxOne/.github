"""#1125: a plugin whose phpunit.xml.dist sets colors="true" prints
"\\e[30;42mOK (14 tests, 18 assertions)\\e[0m", exit 0, and Test first read it
as broken: the sandbox's verdict anchors "^OK (" and "^FAILURES!", which a
coloured line never matches (DiluxOne/diluxone-events-wordpress#66, job
150885997213). The sandbox strips the colours from PHPUnit's output before
its verdict, so a coloured pass is passed and a coloured failure reproduced."""
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SANDBOX = ROOT / "scripts" / "repro-sandbox.sh"

PASS = "PHPUnit 13.5.2 by Sebastian Bergmann and contributors.\n\n..   2 / 2 (100%)\n\n\x1b[30;42mOK (2 tests, 2 assertions)\x1b[0m\n"
FAIL = ("PHPUnit 13.5.2 by Sebastian Bergmann and contributors.\n\nF   1 / 1 (100%)\n\nThere was 1 failure:\n\n"
        "1) Tests\\Unit\\Repro\\Issue7Test::testIt\nFailed asserting that false is true.\n\n"
        "\x1b[37;41mFAILURES!\x1b[0m\n\x1b[37;41mTests: 1, Assertions: 1, Failures: 1.\x1b[0m\n")


def verdict_after_the_run(tmp_path, text, rc):
    """The verdict the sandbox gives a run that printed TEXT and exited RC:
    its own functions, sourced from the script, as `run` calls them."""
    out = tmp_path / "phpunit.txt"
    out.write_text(text, encoding="utf-8")
    script = (f"eval \"$(sed -n '/^plain() {{/,/^}}/p;/^verdict() {{/,/^}}/p' {SANDBOX})\"\n"
              f"type plain >/dev/null 2>&1 && plain {out}\n"
              f"verdict {rc} {out}\n")
    done = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
    return done.stdout.strip()


@pytest.mark.parametrize("text, rc, want", [(PASS, 0, "passed"), (FAIL, 1, "reproduced")])
def test_a_coloured_phpunit_run_gets_its_verdict(tmp_path, text, rc, want):
    assert verdict_after_the_run(tmp_path, text, rc) == want


def test_the_run_strips_the_colours_before_each_verdict():
    text = SANDBOX.read_text(encoding="utf-8")
    assert 'rc=$?\n  plain "$out"' in text, "the test's own run is judged with its colours"
    assert 'src=$?\n    plain "$suite"' in text, "the suite's run is judged with its colours"
