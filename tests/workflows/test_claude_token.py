"""Several Claude tokens (#1400): scripts/claude-token.py chooses the one a
job runs with, from the probes of the loaded tokens, with no stored state."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "claude-token.py"
FIXTURES = ROOT / "scripts" / "fixtures" / "claude-token"
# 2026-12-21 05:00 UTC: the limit fixture resets at 7am (UTC), two hours on.
NOW = 1797829200
SEVEN = NOW + 2 * 3600
NAMES = ["CLAUDE_CODE_OAUTH_TOKEN"] + [f"CLAUDE_CODE_OAUTH_TOKEN_{n}" for n in range(2, 11)]


def tool():
    assert SCRIPT.is_file(), "scripts/claude-token.py is the one place that chooses the token"
    spec = importlib.util.spec_from_file_location("claude_token", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def probe(kind, code=None):
    """A probe's (stdout, exit code), from the fixture KIND."""
    text = (FIXTURES / f"{kind}.json").read_text(encoding="utf-8")
    return text, (0 if kind == "ok" else 1) if code is None else code


def limit_at(hour):
    """The limit refusal that resets at HOUR (UTC) today."""
    return json.dumps({"type": "result", "subtype": "success", "is_error": True,
                       "result": f"You've hit your weekly limit · resets {hour}am (UTC)"}), 1


def run(tmp_path, loaded, probes, skip="", api_key=""):
    """The script's CLI as the action runs it: probes in a directory."""
    d = tmp_path / "probes"
    d.mkdir(exist_ok=True)
    for name, (text, code) in probes.items():
        (d / f"{name}.out").write_text(text, encoding="utf-8")
        (d / f"{name}.code").write_text(str(code), encoding="utf-8")
    out, summary = tmp_path / "out", tmp_path / "summary"
    p = subprocess.run([sys.executable, str(SCRIPT), "choose", "--dir", str(d), "--loaded", " ".join(loaded), "--skip", skip,
                        "--now", str(NOW), "--output", str(out), "--summary", str(summary)] + (["--api-key"] if api_key else []),
                       capture_output=True, text=True)
    got = dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines()) if out.exists() else {}
    return p.returncode, got, summary.read_text(encoding="utf-8") if summary.exists() else "", p.stdout + p.stderr


def test_one_token_behaves_as_today(tmp_path):
    """C1: one token that answers is used; one at its limit is the wait of
    #1330, with that reset, run with the same token so its refusal writes it."""
    ct = tool()
    one = ["CLAUDE_CODE_OAUTH_TOKEN"]
    got = ct.choose(one, {"CLAUDE_CODE_OAUTH_TOKEN": probe("ok")}, now=NOW)
    assert (got["verdict"], got["name"], got["passed"]) == ("use", "CLAUDE_CODE_OAUTH_TOKEN", [])
    got = ct.choose(one, {"CLAUDE_CODE_OAUTH_TOKEN": probe("limit")}, now=NOW)
    assert (got["verdict"], got["name"], got["reset"]) == ("wait", "CLAUDE_CODE_OAUTH_TOKEN", SEVEN)
    # The same through the CLI the action runs.
    code, out, summary, _ = run(tmp_path, one, {"CLAUDE_CODE_OAUTH_TOKEN": probe("ok")})
    assert code == 0 and out["verdict"] == "use" and out["name"] == "CLAUDE_CODE_OAUTH_TOKEN"
    assert "`CLAUDE_CODE_OAUTH_TOKEN`" in summary
    code, out, _, _ = run(tmp_path, one, {"CLAUDE_CODE_OAUTH_TOKEN": probe("limit")})
    assert code == 0 and (out["verdict"], out["name"], out["reset"]) == ("wait", "CLAUDE_CODE_OAUTH_TOKEN", str(SEVEN))
    # The script's own cases pass.
    assert subprocess.run([sys.executable, str(SCRIPT), "--test"], capture_output=True).returncode == 0


def test_three_tokens_the_first_at_its_limit_runs_with_the_second(tmp_path):
    """C2: the first's call refused for its limit, the job runs with the
    second, and its summary names that secret (and the first's reset)."""
    tool()
    three = NAMES[:3]
    code, out, summary, _ = run(tmp_path, three, {NAMES[0]: probe("limit"), NAMES[1]: probe("ok")})
    assert code == 0 and (out["verdict"], out["name"], out["number"]) == ("use", "CLAUDE_CODE_OAUTH_TOKEN_2", "2")
    assert "runs with the secret `CLAUDE_CODE_OAUTH_TOKEN_2`" in summary
    assert "`CLAUDE_CODE_OAUTH_TOKEN` passed over: its usage limit" in summary and "2026-12-21 07:00 UTC" in summary
    # The third was never called: the probes stop at the first that answers.
    assert NAMES[2] not in summary


def test_every_token_at_its_limit_waits_for_the_earliest_reset(tmp_path):
    """C5: every loaded token at its limit, the job waits as #1330 does,
    until the earliest reset among them, and runs its step with that token
    so its refusal writes that wait."""
    tool()
    code, out, summary, _ = run(tmp_path, NAMES[:3], {NAMES[0]: limit_at(9), NAMES[1]: limit_at(6), NAMES[2]: limit_at(8)})
    six = NOW + 3600
    assert code == 0 and (out["verdict"], out["name"], out["reset"]) == ("wait", NAMES[1], str(six))
    assert "earliest reset, 2026-12-21 06:00 UTC" in summary
    # The token it names is refused at once, with that same reset: the wait #1330 writes.
    ap = tool().autopilot()
    assert ap.model_limit(limit_at(6)[0], NOW) == six


def test_a_token_that_answers_again_is_used_again_with_nothing_stored(tmp_path):
    """C6: the first token refused for its limit in one job and answering
    in the next: the next job uses it, from its own calls alone."""
    tool()
    one, _ = tmp_path / "one", None
    one.mkdir()
    code, out, _, _ = run(one, NAMES[:2], {NAMES[0]: probe("limit"), NAMES[1]: probe("ok")})
    assert code == 0 and out["name"] == NAMES[1]
    two = tmp_path / "two"
    two.mkdir()
    code, out, _, _ = run(two, NAMES[:2], {NAMES[0]: probe("ok")})
    assert code == 0 and (out["verdict"], out["name"]) == ("use", NAMES[0])
    # The script writes nowhere but its output and summary: nothing carries over.
    assert sorted(p.name for p in one.iterdir()) == ["out", "probes", "summary"]
    assert "--state" not in SCRIPT.read_text(encoding="utf-8") and "open(" not in tool().choose.__code__.co_names


def test_a_refused_credential_is_skipped_and_named_to_replace(tmp_path):
    """C7: the captured 401 answer on the first token, the second works:
    the job runs with the second, and its summary names the secret to
    replace."""
    tool()
    text, code_ = probe("invalid")
    assert json.loads(text) == {"type": "result", "subtype": "success", "is_error": True,
                                "result": "Failed to authenticate. API Error: 401 OAuth access token is invalid.",
                                "api_error_status": 401, "total_cost_usd": 0} and code_ == 1
    code, out, summary, _ = run(tmp_path, NAMES[:2], {NAMES[0]: probe("invalid"), NAMES[1]: probe("ok")})
    assert code == 0 and (out["verdict"], out["name"], out["replace"]) == ("use", NAMES[1], NAMES[0])
    assert "Replace the secret `CLAUDE_CODE_OAUTH_TOKEN`" in summary and "runs with the secret `CLAUDE_CODE_OAUTH_TOKEN_2`" in summary
    # An expired or a revoked token is told by the same status, whatever its text.
    other = json.dumps({"type": "result", "is_error": True, "result": "OAuth token has expired", "api_error_status": 401})
    assert tool().classify(other, 1, NOW) == ("invalid", 0)


def test_every_token_refused_as_invalid_fails_with_no_wait(tmp_path):
    """C8: every loaded token refused as expired, revoked or invalid: the
    job fails naming the secrets to replace, and no wait is written."""
    tool()
    code, out, summary, said = run(tmp_path, NAMES[:2], {NAMES[0]: probe("invalid"), NAMES[1]: probe("invalid")})
    assert code != 0
    assert (out["verdict"], out["name"], out["reset"]) == ("invalid", "", "")
    assert out["replace"] == f"{NAMES[0]} {NAMES[1]}"
    assert "::error::" in said and NAMES[0] in said and NAMES[1] in said
    assert "Secrets to replace: `CLAUDE_CODE_OAUTH_TOKEN`, `CLAUDE_CODE_OAUTH_TOKEN_2`." in summary
    # The action's step fails with it, so the model's step never runs on it.
    action = (ROOT / ".github/actions/claude-token/action.yml").read_text(encoding="utf-8")
    assert 'exit "$rc"' in action


def test_an_empty_number_is_skipped(tmp_path):
    """C9: tokens 1 and 3, no 2, the first at its limit: the job runs
    with the third."""
    tool()
    code, out, summary, _ = run(tmp_path, [NAMES[0], NAMES[2]], {NAMES[0]: probe("limit"), NAMES[2]: probe("ok")})
    assert code == 0 and (out["verdict"], out["name"], out["number"]) == ("use", "CLAUDE_CODE_OAUTH_TOKEN_3", "3")
    assert "CLAUDE_CODE_OAUTH_TOKEN_2" not in summary


def test_any_other_error_changes_no_token(tmp_path):
    """C10: an overloaded service or a network error moves no token on:
    the job goes on with that token, and ends as it does today."""
    tool()
    for kind, probes in (("overloaded", {NAMES[0]: probe("overloaded")}), ("network", {NAMES[0]: ("", 124)}),
                         ("not json", {NAMES[0]: ("curl: (6) Could not resolve host", 1)})):
        d = tmp_path / kind
        d.mkdir()
        code, out, summary, _ = run(d, NAMES[:3], probes)
        assert code == 0 and (out["verdict"], out["name"], out["replace"], out["reset"]) == ("error", NAMES[0], "", ""), kind
        assert "` passed over" not in summary, kind
    # The action stops at the first call that is neither a limit nor a 401.
    action = (ROOT / ".github/actions/claude-token/action.yml").read_text(encoding="utf-8")
    assert "case \"$what\" in limit*|invalid*) ;; *) break ;; esac" in action


def test_running_out_of_tokens_never_uses_the_api_key(tmp_path):
    """C12: every token at its limit and ANTHROPIC_API_KEY loaded: the job
    waits, and the API key is not given to the model."""
    tool()
    code, out, summary, _ = run(tmp_path, NAMES[:2], {NAMES[0]: probe("limit"), NAMES[1]: limit_at(9)}, api_key="loaded")
    assert code == 0 and out["verdict"] == "wait" and out["use-api-key"] == "false"
    assert "ANTHROPIC_API_KEY" not in summary
    # With no token loaded at all, the API key is used, as before.
    d = tmp_path / "none"
    d.mkdir()
    code, out, summary, _ = run(d, [], {}, api_key="loaded")
    assert code == 0 and (out["verdict"], out["name"], out["use-api-key"]) == ("none", "", "true")
    # The action gives `api-key` only on that answer.
    action = (ROOT / ".github/actions/claude-token/action.yml").read_text(encoding="utf-8")
    assert ("if grep -qx 'use-api-key=true' \"$result\"; then echo \"api-key=$API_KEY\" >> \"$GITHUB_OUTPUT\"; "
            "else echo \"api-key=\" >> \"$GITHUB_OUTPUT\"; fi") in action


def test_a_caller_passing_only_the_first_secret_works_as_today(tmp_path):
    """C15: only `token-1` given (a caller not yet brought up to date):
    the same choice and outputs as today's single secret."""
    tool()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_claude_token_wiring import run_action
    ran, envs, summary = run_action(tmp_path / "one", {1: "sk-ant-oat-two"}, api_key="sk-ant-api-key")
    assert ran.code == 0, ran.stdout + ran.stderr
    assert (ran.output["verdict"], ran.output["name"], ran.output["token"], ran.output["api-key"]) == \
        ("use", "CLAUDE_CODE_OAUTH_TOKEN", "sk-ant-oat-two", "")
    assert envs.splitlines() == ["CLAUDE_CODE_OAUTH_TOKEN=sk-ant-oat-two"]
    # At its limit, the model's step still gets it, and #1330's wait follows, as today.
    ran, _, _ = run_action(tmp_path / "limit", {1: "sk-ant-oat-one"})
    assert ran.code == 0 and (ran.output["verdict"], ran.output["token"]) == ("wait", "sk-ant-oat-one")
    # No token: the API key alone, as today.
    ran, envs, _ = run_action(tmp_path / "none", {}, api_key="sk-ant-api-key")
    assert ran.code == 0 and (ran.output["verdict"], ran.output["token"], ran.output["api-key"]) == ("none", "", "sk-ant-api-key")
    assert envs == "", "no call is made with no token"
