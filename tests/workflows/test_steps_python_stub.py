"""#1580: a stub of `python3` records its call once. The recorder looked
`python3` up on PATH, where the stub itself is first, and started copies of
itself until the machine had no memory left."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import STUB, run  # noqa: E402


def test_the_recorder_never_looks_python3_up():
    # Read, not run: running a recorder that calls itself has no end.
    recorder = STUB.format(name="python3", body="", python=sys.executable).splitlines()[1]
    assert recorder.startswith(f'"{sys.executable}" '), recorder


def test_a_python3_stub_records_its_call_once(tmp_path):
    test_the_recorder_never_looks_python3_up()
    ran = run({"run": "python3 a.py b"}, tmp_path, stubs={"python3": "echo hi"})
    assert (ran.code, ran.stdout, ran.calls) == (0, "hi\n", [["python3", "a.py", "b"]])
