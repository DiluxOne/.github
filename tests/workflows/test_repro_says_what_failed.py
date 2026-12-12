"""#1098: a test that does not pass in Test first or the reproduction
leaves what failed in the log, from the JUnit report its verdict came from."""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
REPORT = ('<testsuites><testsuite><testcase name="ok" classname="a.spec.ts"/>'
          '<testcase name="switching off" classname="lifecycle.spec.ts">'
          '<failure message="Error: expect(received).toBe(expected)">Expected: 1\nReceived: 2</failure>'
          '</testcase></testsuite></testsuites>')


def failures(path):
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "repro-ways.py"), "failures", str(path)],
                          capture_output=True, text=True).stdout.splitlines()


def test_c1_the_failed_case_and_its_message(tmp_path):
    report = tmp_path / "j.xml"
    report.write_text(REPORT, encoding="utf-8")
    assert failures(report) == ["lifecycle.spec.ts › switching off", "  Error: expect(received).toBe(expected)",
                                "  Expected: 1", "  Received: 2"]


def test_c1_nothing_for_a_report_that_cannot_be_read(tmp_path):
    got = subprocess.run([sys.executable, str(ROOT / "scripts" / "repro-ways.py"), "failures", str(tmp_path / "none.xml")],
                         capture_output=True, text=True)
    assert (got.returncode, got.stdout) == (0, "")


def test_c2_the_run_prints_it_only_when_not_passed():
    out = subprocess.run(["bash", str(ROOT / "scripts" / "repro-run.sh"), "--test"], capture_output=True, text=True).stdout
    assert "ok   #1098 C2 a test that is not passed: the log says what failed" in out
    assert "ok   #1098 C2 a passing test: nothing said" in out
