"""#1977: a person's role is read up to 3 times, and a read GitHub did not
answer is never "has no access". Each test is one criterion: the real
deciders.py (and the real accept-guard.sh), with a fake `gh`."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# The fake gh: it writes each call to $GH_DIR/calls (a JSON line), and answers
# a permission read from $GH_DIR/answers.json, {login: [[exit, stdout,
# stderr], …]}: one for each read of that login, the last one again after it.
FAKE_GH = r"""#!/usr/bin/env python3
import json, os, sys
here, args = os.environ["GH_DIR"], sys.argv[1:]
calls = os.path.join(here, "calls")
seen = [json.loads(l)["args"] for l in open(calls)] if os.path.exists(calls) else []
with open(calls, "a") as fh:
    fh.write(json.dumps({"args": args, "tries": os.environ.get("DX_SERVER_TRIES")}) + "\n")
if args[:2] == ["api", "-i"] and args[2].endswith("/permission"):
    answers = json.load(open(os.path.join(here, "answers.json")))[args[2].split("/")[-2]]
    code, out, err = answers[min(seen.count(args), len(answers) - 1)]
    sys.stdout.write(out)
    sys.stderr.write(err)
    sys.exit(code)
if args[:2] in (["issue", "edit"], ["issue", "comment"]):
    sys.exit(0)
sys.exit("unexpected gh call: " + " ".join(args))
"""


def ok(body):
    return [0, f"HTTP/2.0 200 OK\r\ncontent-type: application/json\r\n\r\n{body}", ""]


def role(name):
    return ok(json.dumps({"permission": "read", "role_name": name}))


def failed(line, headers=""):
    return [1, f"HTTP/2.0 {line}\r\n{headers}\r\n<html>{line}</html>", f"gh: HTTP {line[:3]}\n"]


BAD = failed("502 Bad Gateway")


def run(tmp_path, args, answers, stdin="", **env):
    """(the finished process, the permission reads, every other gh call) of
    ARGS with ANSWERS, {login: its reads' answers}."""
    where = tmp_path / f"run-{len(list(tmp_path.iterdir()))}"
    where.mkdir()
    (where / "gh").write_text(FAKE_GH)
    (where / "gh").chmod(0o755)
    (where / "answers.json").write_text(json.dumps(answers))
    (where / "org.yml").write_text("who-decides: writers\n")
    (where / "repos.yml").write_text("{}\n")
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "DX_", "DECIDERS_"))}
    clean.update(PATH=f"{where}:{os.environ['PATH']}", GH_DIR=str(where), GH_TOKEN="x", GITHUB_REPOSITORY="o/r", NUMBER="7",
                 DX_ORG_YML=str(where / "org.yml"), DX_REPOS_YML=str(where / "repos.yml"), DX_SERVER_BACKOFF="0", **env)
    ran = subprocess.run(args, input=stdin, capture_output=True, text=True, env=clean, cwd=ROOT, timeout=60)
    calls = [json.loads(l) for l in (where / "calls").read_text().splitlines()] if (where / "calls").exists() else []
    reads = [c for c in calls if c["args"][-1].endswith("/permission")]
    return ran, reads, [c["args"] for c in calls if c not in reads]


def deciders(tmp_path, args, answers, **more):
    return run(tmp_path, [sys.executable, str(ROOT / "scripts" / "deciders.py"), *args], answers, **more)


def may(tmp_path, *answers):
    """`deciders.py may accepted ana`, her reads answered by ANSWERS."""
    ran, reads, _ = deciders(tmp_path, ["may", "accepted", "ana"], {"ana": answers})
    return ran, len(reads)


def test_c1_a_read_that_answers_after_a_502_says_the_person_may(tmp_path):
    # tests/repro/test_issue_1977.py holds one 502; two leave a third try.
    for failures in (1, 2):
        ran, reads = may(tmp_path, *[BAD] * failures, role("admin"))
        assert ran.returncode == 0, (failures, ran.stdout, ran.stderr)
        assert "@ana may add `accepted` (admin" in ran.stdout
        assert reads == failures + 1
        assert ran.stderr.count("::warning::") == failures, ran.stderr


def test_c2_a_502_on_the_3_tries_is_not_read_never_no_access(tmp_path):
    ran, reads = may(tmp_path, BAD)
    assert ran.returncode == 2, (ran.stdout, ran.stderr)
    assert "@ana's role could not be read on 3 tries: HTTP 502" in ran.stdout
    assert "no access" not in ran.stdout + ran.stderr
    assert reads == 3
    # Nor any other failure that says nothing about the person: a 401 (the
    # token's), and a gh that got no answer at all.
    for answer, said in ((failed("401 Unauthorized"), "HTTP 401"), ([1, "", "error connecting to api.github.com\n"], "no HTTP status")):
        ran, reads = may(tmp_path, answer)
        assert (ran.returncode, reads) == (2, 3), (ran.stdout, ran.stderr)
        assert f"@ana's role could not be read on 3 tries: {said}" in ran.stdout
        assert "no access" not in ran.stdout + ran.stderr


def test_c2_the_waiting_gh_ends_inside_the_callers_timeout(tmp_path):
    # Where `gh` is gh-wait.sh, it tries each 5xx DX_SERVER_TRIES times.
    _, reads, _ = deciders(tmp_path, ["may", "accepted", "ana"], {"ana": [BAD]}, DX_SERVER_TRIES="4")
    assert [c["tries"] for c in reads] == ["3"] * 3


def test_c3_a_200_that_holds_no_role_is_no_answer(tmp_path):
    for body, said in (("<html>", "no JSON object"), ("", "no JSON object"), ("[]", "no JSON object"),
                       ('{"permission": "admin"}', "no `role_name`"), ('{"role_name": ""}', "no `role_name`"),
                       ('{"role_name": null}', "no `role_name`"), ('{"role_name": ["admin"]}', "no `role_name`")):
        ran, reads = may(tmp_path, ok(body))
        assert (ran.returncode, reads) == (2, 3), (body, ran.stdout, ran.stderr)
        assert "@ana's role could not be read on 3 tries: HTTP 200" in ran.stdout and said in ran.stdout
        assert "no access" not in ran.stdout + ran.stderr
        # The next try's answer decides, as after a 502.
        ran, reads = may(tmp_path, ok(body), role("write"))
        assert (ran.returncode, reads) == (0, 2), (body, ran.stdout, ran.stderr)


def test_c4_github_s_answer_that_they_may_not_is_read_once(tmp_path):
    for answer, had in ((role("none"), "no"), (role("read"), "read"), (failed("404 Not Found"), "no")):
        ran, reads = may(tmp_path, answer, role("admin"))
        assert (ran.returncode, reads) == (1, 1), (had, ran.stdout, ran.stderr)
        assert f"@ana has {had} access here" in ran.stdout
        assert "::warning::" not in ran.stderr
        # Also when it comes after a read that got none.
        ran, reads = may(tmp_path, BAD, answer, role("admin"))
        assert (ran.returncode, reads) == (1, 2), (had, ran.stdout, ran.stderr)


def test_2021_permission_none_with_an_empty_role_name_is_no_access(tmp_path):
    roleless = ok('{"permission": "none", "role_name": ""}')
    for before in ([], [BAD]):
        ran, reads = may(tmp_path, *before, roleless, role("admin"))
        assert (ran.returncode, reads) == (1, len(before) + 1), (ran.stdout, ran.stderr)
        assert "@ana has no access here" in ran.stdout
        assert ran.stderr.count("::warning::") == len(before), ran.stderr


def test_2021_any_other_200_without_a_role_is_still_no_answer(tmp_path):
    for body in ('{"permission": "none"}', '{"permission": "none", "role_name": null}', '{"permission": "read", "role_name": ""}',
                 '{"permission": "write", "role_name": ""}', '{"permission": "admin", "role_name": ""}'):
        ran, reads = may(tmp_path, ok(body))
        assert (ran.returncode, reads) == (2, 3), (body, ran.stdout, ran.stderr)
        assert "@ana's role could not be read on 3 tries: HTTP 200" in ran.stdout
        assert "no access" not in ran.stdout + ran.stderr


def test_2021_a_200_with_neither_role_name_nor_permission_is_read_again(tmp_path):
    for body in ("{}", '{"user": {"login": "ana"}}'):
        ran, reads = may(tmp_path, ok(body))
        assert (ran.returncode, reads) == (2, 3), (body, ran.stdout, ran.stderr)
        assert "@ana's role could not be read on 3 tries: HTTP 200: its answer has no `role_name`" in ran.stdout
        assert "no access" not in ran.stdout + ran.stderr
        # A try that then answers decides.
        ran, reads = may(tmp_path, ok(body), role("write"))
        assert (ran.returncode, reads) == (0, 2), (body, ran.stdout, ran.stderr)


def test_c5_the_rate_limit_ends_the_read_at_once(tmp_path):
    limits = (failed("403 Forbidden", "X-Ratelimit-Remaining: 0\r\nX-Ratelimit-Reset: 1900000000\r\n"),
              failed("429 Too Many Requests", "X-Ratelimit-Remaining: 0\r\nX-Ratelimit-Reset: 1900000000\r\n"))
    for limited in limits:
        for before in range(3):
            ran, reads = may(tmp_path, *[BAD] * before, limited, role("admin"))
            assert (ran.returncode, reads) == (3, before + 1), (before, ran.stdout, ran.stderr)
            assert ran.stdout.splitlines()[-1] == "rate_limited=1900000000"
            assert "no access" not in ran.stdout + ran.stderr


def test_c6_the_guard_says_it_could_not_be_read(tmp_path):
    def guard(name, *answers):
        output = tmp_path / name
        # The real deciders.py, from this tree.
        ran, reads, others = run(tmp_path, ["bash", str(ROOT / "scripts" / "accept-guard.sh")], {"ana": answers},
                                 DX_CENTRAL=str(ROOT), GITHUB_OUTPUT=str(output), LABEL="accepted", SENDER="ana")
        assert ran.returncode == 0, ran.stdout + ran.stderr
        return output.read_text(), len(reads), others

    for answer in (BAD, ok("<html>"), ok('{"permission": "admin"}')):
        output, reads, others = guard("unread", answer)
        (tmp_path / "unread").unlink()
        assert (output, reads) == ("refused=true\n", 3)
        edit, comment = others
        assert edit == ["issue", "edit", "7", "--repo", "o/r", "--remove-label", "accepted"]
        assert comment[:5] == ["issue", "comment", "7", "--repo", "o/r"]
        said = comment[comment.index("--body") + 1]
        assert "**Not accepted:**" in said and "Who may add it could not be read now" in said
        assert "no access" not in said and "@ana" not in said
    # A read that then answers accepts, and touches nothing.
    assert guard("read", BAD, role("admin")) == ("passed=true\n", 2, [])


def test_c7_a_list_with_a_login_it_cannot_read_exits_2_without_it(tmp_path):
    # The whole list or none (#2021): what a caller asks for when it concludes
    # something from a login that is not in it.
    answers = {"ana": [role("admin")], "bea": [BAD], "cai": [role("write")]}
    ran, reads, _ = deciders(tmp_path, ["list", "answer", "--whole"], answers, stdin="cai\nbea\nana\n")
    assert ran.returncode == 2, (ran.stdout, ran.stderr)
    lines = ran.stdout.splitlines()
    assert "bea" not in lines
    assert "@bea's role could not be read on 3 tries: HTTP 502" in lines[-1]
    # It stops there: the logins read before it stay, none after it is read.
    assert lines[:-1] == ["ana"]
    assert [Path(c["args"][-1]).parent.name for c in reads] == ["ana", "bea", "bea", "bea"]
    # Read on the last try, the list is whole.
    ran, _, _ = deciders(tmp_path, ["list", "answer", "--whole"], dict(answers, bea=[BAD, BAD, role("write")]), stdin="cai\nbea\nana\n")
    assert (ran.returncode, ran.stdout.splitlines()) == (0, ["ana", "bea", "cai"])
