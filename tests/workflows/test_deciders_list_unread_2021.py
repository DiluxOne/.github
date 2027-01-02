"""#2021: `deciders.py list` keeps the logins it could read. One whose role
GitHub did not say is warned about and left out, never printed, and no longer
drops everybody else's answers. The real deciders.py with a fake `gh`, as in
test_role_read_tries_1977.py."""
from pathlib import Path

from test_role_read_tries_1977 import deciders, ok, role

ROOT = Path(__file__).resolve().parents[2]
BOT = "dilux-bot[bot]"
# What GitHub answers for the App's own login: no role, in a 200.
ROLELESS = ok('{"permission": "none", "role_name": ""}')


def listed(tmp_path, answers, *more):
    """`deciders.py list answer` over ANSWERS' logins: (the finished process,
    its stdout's lines, the logins read, one for each read)."""
    ran, reads, _ = deciders(tmp_path, ["list", "answer", *more], answers, stdin="\n".join(answers) + "\n")
    return ran, ran.stdout.splitlines(), [Path(c["args"][-1]).parent.name for c in reads]


# C3


def test_c3_the_bot_without_a_role_leaves_the_maintainer_in_the_list(tmp_path):
    ran, lines, reads = listed(tmp_path, {BOT: [ROLELESS], "maintainer": [role("maintain")]})
    assert (ran.returncode, lines) == (0, ["maintainer"]), ran.stderr
    assert reads == [BOT, "maintainer"]
    assert "::warning::" not in ran.stderr
