"""#1260: Test first writes the whole of a way's run to the job log, so the
setup's groups, at the start of what the run printed, can be read when a
test could not run."""
import importlib.util
import io
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load_test_first():
    spec = importlib.util.spec_from_file_location("test_first_1260", ROOT / "scripts" / "test-first.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_c1_the_whole_run_reaches_the_log(monkeypatch, tmp_path):
    mod = load_test_first()
    first = "::group::bash network-setup.sh plugin"
    printed = first + "\n" + "x" * 9000 + "\noutcome=passed\n"
    monkeypatch.setattr(mod.subprocess, "run",
                        lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=printed, stderr="last words\n"))
    log = io.StringIO()
    monkeypatch.setattr(mod.sys, "stderr", log)
    test = {"test": "tests/e2e/network/a.spec.ts", "sandbox": "", "spec": {"run": "true"}, "kind": "wordpress-plugin"}
    assert mod.run_one(str(tmp_path), str(ROOT), test, "base", "head", str(tmp_path / "out")) == "passed"
    assert first in log.getvalue(), "the run's first line (the setup's group) is not in the log"
    assert "last words" in log.getvalue()
