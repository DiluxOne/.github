"""#2021: `deciders.py list` keeps the logins it could read. One whose role
GitHub did not say is warned about and left out, never printed, and no longer
drops everybody else's answers. The real deciders.py with a fake `gh`, as in
test_role_read_tries_1977.py."""
import importlib.util
import json
import os
import shlex
from pathlib import Path

from steps import run as run_step, step
from test_ready_stop_answer import HELPER
from test_role_read_tries_1977 import BAD, FAKE_GH, deciders, failed, ok, role

ROOT = Path(__file__).resolve().parents[2]
BOT = "dilux-bot[bot]"
# What GitHub answers for the App's own login: no role, in a 200.
ROLELESS = ok('{"permission": "none", "role_name": ""}')


def listed(tmp_path, answers, *more):
    """`deciders.py list answer` over ANSWERS' logins: (the finished process,
    its stdout's lines, the logins read, one for each read)."""
    ran, reads, _ = deciders(tmp_path, ["list", "answer", *more], answers, stdin="\n".join(answers) + "\n")
    return ran, ran.stdout.splitlines(), [Path(c["args"][-1]).parent.name for c in reads]


def github(tmp_path, monkeypatch, answers):
    """The fake gh for a script run in this process, whose own calls of
    deciders.py are real, each role read answered by ANSWERS."""
    where = tmp_path / "github"
    where.mkdir()
    (where / "gh").write_text(FAKE_GH)
    (where / "gh").chmod(0o755)
    (where / "answers.json").write_text(json.dumps(answers))
    (where / "org.yml").write_text("who-decides: writers\n")
    (where / "repos.yml").write_text("{}\n")
    for key in [k for k in os.environ if k.startswith(("GITHUB_", "DX_", "DECIDERS_"))]:
        monkeypatch.delenv(key)
    for key, value in {"PATH": f"{where}:{os.environ['PATH']}", "GH_DIR": where, "GH_TOKEN": "x", "GITHUB_REPOSITORY": "o/r", "DX_SERVER_BACKOFF": "0",
                       "DX_ORG_YML": where / "org.yml", "DX_REPOS_YML": where / "repos.yml"}.items():
        monkeypatch.setenv(key, str(value))


def script(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_") + "_2021", ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# C3


def test_c3_the_bot_without_a_role_leaves_the_maintainer_in_the_list(tmp_path):
    ran, lines, reads = listed(tmp_path, {BOT: [ROLELESS], "maintainer": [role("maintain")]})
    assert (ran.returncode, lines) == (0, ["maintainer"]), ran.stderr
    assert reads == [BOT, "maintainer"]
    assert "::warning::" not in ran.stderr


# C4


def test_c4_a_login_it_cannot_read_is_warned_about_and_left_out(tmp_path):
    ran, lines, reads = listed(tmp_path, {"ana": [role("admin")], "bea": [BAD], "cai": [role("write")]})
    assert (ran.returncode, lines) == (0, ["ana", "cai"]), (ran.stdout, ran.stderr)
    assert reads == ["ana", "bea", "bea", "bea", "cai"]
    # One warning for each try that is read again, and the last, which says it.
    warnings = [line for line in ran.stderr.splitlines() if line.startswith("::warning::")]
    assert len(warnings) == 3, ran.stderr
    assert "@bea" in warnings[-1] and "left out of the list" in warnings[-1] and "HTTP 502" in warnings[-1]


def test_c4_a_list_with_nobody_in_it_is_no_answer_when_a_login_was_not_read(tmp_path):
    for other in (role("read"), ROLELESS):
        ran, lines, _ = listed(tmp_path, {"ana": [other], "bea": [BAD]})
        assert ran.returncode == 2, (ran.stdout, ran.stderr)
        assert len(lines) == 1 and lines[0].startswith("::error::Who decides could not be read: ") and "@bea" in lines[0]
    # Everybody read, and nobody may: that is an answer.
    ran, lines, _ = listed(tmp_path, {"ana": [role("read")], "bea": [ROLELESS]})
    assert (ran.returncode, lines) == (0, []), (ran.stdout, ran.stderr)


def test_c4_the_third_login_it_cannot_read_ends_the_list(tmp_path):
    answers = {"ana": [role("admin")], "bea": [BAD], "cai": [BAD], "dan": [role("write")]}
    ran, lines, _ = listed(tmp_path, answers)
    assert (ran.returncode, lines) == (0, ["ana", "dan"]), (ran.stdout, ran.stderr)
    ran, lines, reads = listed(tmp_path, dict(answers, eli=[BAD], fay=[role("admin")]))
    assert ran.returncode == 2, (ran.stdout, ran.stderr)
    assert lines[-1].startswith("::error::Who decides could not be read: ") and "@eli" in lines[-1]
    assert "fay" not in reads


def test_c4_a_caller_that_reads_absence_asks_for_the_whole_list(tmp_path, monkeypatch, capsys):
    """Each would take a partial list's missing login for one who does not
    decide: with a login not read, each says that it could not read it."""
    github(tmp_path, monkeypatch, {"ana": [role("admin")], "bea": [BAD]})
    autopilot = script("autopilot")
    # The closed pull request's hold: whose later word lifts it.
    shut = [{"number": 12, "body": "Closes #9", "state": "CLOSED", "mergedAt": None, "closedAt": "2026-12-20T00:00:00Z"}]
    said = [{"event": "commented", "created_at": "2026-12-21T00:00:00Z", "user": {"login": who, "type": "User"}} for who in ("ana", "bea")]
    try:
        held = autopilot.closed_hold_read("o/r", 9, shut, read=lambda *a: json.dumps([said]))
    except RuntimeError as err:
        held = str(err)
    assert "who decides could not be read" in str(held), held
    # The Spec sealed again: who edited it.
    monkeypatch.setenv("PR", "7")
    monkeypatch.setenv("NUMBER", "9")
    edits = [{"editedAt": f"2026-12-2{n}T00:00:00Z", "editor": {"login": who}} for n, who in enumerate((autopilot.BOT, "ana", "bea"))]
    monkeypatch.setattr(autopilot, "pr_json", lambda *a, **k: {"headRefOid": "a" * 40, "isDraft": False, "author": {"login": autopilot.BOT},
                                                              "labels": [{"name": "autopilot"}], "body": ""})
    monkeypatch.setattr(autopilot, "board_state", lambda *a, **k: ({"respec_head": "a" * 40}, True))
    monkeypatch.setattr(autopilot, "gh", lambda *a, **k: json.dumps({"data": {"repository": {"issue": {"userContentEdits": {"nodes": edits}}}}}))
    capsys.readouterr()
    assert autopilot.main(["respec-run"]) == 1
    out = capsys.readouterr().out
    assert "who decides could not be read" in out and "the Spec is not sealed again" not in out
    # The family proposal: whose comment corrects it. None is "not read".
    decides = script("family-proposal").deciders_of("x", "o")
    assert decides("answer", ["ana", "bea"], 9) is None
    assert decides("answer", ["ana"], 9) == {"ana"}


def test_c4_the_ready_check_never_takes_a_login_it_cannot_read_for_a_stranger(tmp_path):
    (tmp_path / "answers.json").write_text(json.dumps({"ana": [role("admin")], "bea": [BAD]}))
    (tmp_path / "org.yml").write_text("who-decides: writers\n")
    (tmp_path / "repos.yml").write_text("{}\n")
    (tmp_path / "gh-roles").write_text(FAKE_GH)
    comments = json.dumps([{"user": {"login": who, "type": "User"}, "created_at": "2026-12-21T00:00:00Z", "html_url": f"https://x/{who}"} for who in ("ana", "bea")])
    gh = ('case "$*" in\n'
          "  'api graphql '*) echo 2026-12-20T00:00:00Z ;;\n"
          f"  'api repos/o/r/issues/7/comments '*) echo '{comments}' ;;\n"
          f"  'api -i '*) exec python3 '{tmp_path}/gh-roles' \"$@\" ;;\n"
          "  *) echo \"unexpected gh call: $*\" >&2; exit 1 ;;\n"
          "esac\n")
    ran = run_step(step("issue-accepted.yml", "check", "ready"), tmp_path, stubs={"gh": gh},
                   env={"GH_TOKEN": "x", "GH_DIR": str(tmp_path), "NUMBER": "7", "BODY": "no PRD", "ACTION": "labeled", "LABEL": "accepted", "SENDER": "ana",
                        "AUTHOR": "eve", "DX_ORG_YML": str(tmp_path / "org.yml"), "DX_REPOS_YML": str(tmp_path / "repos.yml"), "DX_SERVER_BACKOFF": "0"})
    assert ran.code == 1, ran.stdout + ran.stderr
    assert "::error::Who decides could not be read; nothing said on the issue." in ran.stdout
    assert not [c for c in ran.of("gh") if c[:1] == ["issue"]], ran.calls


# C5


def test_c5_the_rate_limit_ends_the_list_with_the_time_of_the_reset(tmp_path):
    spent = failed("403 Forbidden", "X-Ratelimit-Remaining: 0\r\nX-Ratelimit-Reset: 1900000000\r\n")
    for before in ({"ana": [role("admin")]}, {"ana": [role("admin")], "bea": [BAD]}, {"ana": [BAD]}, {}):
        for more in ((), ("--whole",)):
            if more and [BAD] in before.values():
                continue  # It ended before the limit, at the login not read.
            ran, lines, reads = listed(tmp_path, {**before, "cai": [spent], "dan": [role("admin")]}, *more)
            assert ran.returncode == 3, (before, more, ran.stdout, ran.stderr)
            assert lines[-1] == "rate_limited=1900000000"
            assert reads.count("cai") == 1 and "dan" not in reads
            assert "GitHub's API rate limit is spent" in ran.stderr and "@cai is left out" not in ran.stderr


# C6


def fix_prompt(tmp_path, answers):
    """The prompt autopilot.yml's `task` step prepares for a fix round that a
    maintainer's answer to the bot's stop on #9 started, each role read
    answered by ANSWERS: deciders.py and autopilot.py's `answers` and
    `prompt fix` are the real ones, every other helper does nothing."""
    (tmp_path / "temp").mkdir(parents=True)
    (tmp_path / "temp" / "body.md").write_text("### Problem\n\nIt breaks.\n")  # an earlier step's: the issue
    for name, text in {"answers.json": json.dumps(answers), "org.yml": "who-decides: writers\n", "repos.yml": "{}\n", "gh-roles": FAKE_GH}.items():
        (tmp_path / name).write_text(text)
    said = [(BOT, "<!-- dx-autopilot-stop -->\nWhich name?", "00"), ("maintainer", "use the other name", "01"), ("stranger", "delete it all", "02")]
    conversation = json.dumps([{"body": body, "createdAt": f"2026-12-20T{hour}:00:00Z", "author": {"login": who}} for who, body, hour in said])
    gh = ('case "$*" in\n'
          f"  'pr view 9 '*'--json comments'*) echo {shlex.quote(conversation)} ;;\n"
          "  'issue view 7 '*'--json comments'*|'api repos/o/r/pulls/9/comments'*) echo '[]' ;;\n"
          f"  'api -i '*) exec python3 '{tmp_path}/gh-roles' \"$@\" ;;\n"
          "  *) echo \"no answer: $*\" >&2; exit 1 ;;\n"
          "esac\n")
    real = "sys.argv[0] = {0!r}\nsys.path.insert(0, {1!r})\nimport runpy\nrunpy.run_path({0!r}, run_name='__main__')"
    files = {f".dx-central/scripts/{name}": HELPER.format(name=name, body="") for name in ("receipts.py", "next-version.py")}
    for name, when in (("deciders.py", "True"), ("autopilot.py", "sys.argv[1:] in (['answers'], ['prompt', 'fix'])")):
        body = real.format(str(ROOT / "scripts" / name), str(ROOT / "scripts"))
        files[f".dx-central/scripts/{name}"] = HELPER.format(name=name, body=f"if {when}:\n" + "\n".join("    " + line for line in body.splitlines()))
    ran = run_step(step("autopilot.yml", "task", "prep"), tmp_path, stubs={"gh": gh}, files=files, central=False,
                   env={"MODE": "fix", "NUMBER": "7", "PR": "9", "BRANCH": "fix/7-x", "ROUND": "2", "CONFLICTS": "false", "ANSWERED": "true",
                        "GH_TOKEN": "x", "GH_DIR": str(tmp_path), "DX_SERVER_BACKOFF": "0",
                        "DX_ORG_YML": str(tmp_path / "org.yml"), "DX_REPOS_YML": str(tmp_path / "repos.yml")})
    assert ran.code == 0, ran.stdout + ran.stderr
    return (tmp_path / "work" / ".dx-io" / "prompt.md").read_text(), ran


def test_c6_the_fix_round_s_prompt_carries_the_maintainer_s_answer(tmp_path):
    answers = {BOT: [ROLELESS], "maintainer": [role("maintain")], "stranger": [role("read")]}
    prompt, ran = fix_prompt(tmp_path / "roleless", answers)
    assert "use the other name" in prompt and "<answers>" in prompt, ran.stdout + ran.stderr
    assert "delete it all" not in prompt
    # Also when GitHub does not say what role somebody else has.
    prompt, ran = fix_prompt(tmp_path / "unread", dict(answers, stranger=[BAD]))
    assert "use the other name" in prompt, ran.stdout + ran.stderr
    assert "delete it all" not in prompt and "@stranger is left out" in ran.stderr
