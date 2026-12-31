"""#2021: GitHub answers the bot's role with HTTP 200 and
`{"permission":"none","role_name":""}`: a complete answer, no role, read once.
"""
import importlib.util
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_200_with_permission_none_and_an_empty_role_name_is_the_role_none_after_one_read():
    deciders = load("deciders")
    reads, waits = [], []

    def run(args, **_):
        reads.append(args)
        body = '{"permission":"none","role_name":""}'
        return subprocess.CompletedProcess(args, 0, f"HTTP/2.0 200 OK\r\ncontent-type: application/json\r\n\r\n{body}", "")

    try:
        got = deciders._api_role("o/r", "dilux-bot[bot]", run, waits.append)
    except RuntimeError as err:
        got = f"RuntimeError: {err}"
    assert (got, len(reads)) == ("none", 1)
