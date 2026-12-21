"""Several Claude tokens (#1400): how they reach the model. Only the
chooser's step (.github/actions/claude-token) names the numbered secrets,
the model's step gets one token from its output, and no value is printed."""
import json
import os
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import steps  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
ACTION = ROOT / ".github" / "actions" / "claude-token" / "action.yml"
MODEL_ACTION = "anthropics/claude-code-action"
NAMES = ["CLAUDE_CODE_OAUTH_TOKEN"] + [f"CLAUDE_CODE_OAUTH_TOKEN_{n}" for n in range(2, 11)]
FROM_CHOOSER = re.compile(r"^\$\{\{ (steps\.[\w-]+\.outputs\.token)( \|\| steps\.[\w-]+\.outputs\.token)* \}\}$")


def action():
    assert ACTION.is_file(), "the chooser is the composite action .github/actions/claude-token"
    return yaml.safe_load(ACTION.read_text(encoding="utf-8"))


def workflows():
    return {p.name: yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted((ROOT / ".github/workflows").glob("*.yml"))}


def chooser(s):
    return str(s.get("uses", "")).endswith("/.github/actions/claude-token")


STUB = """#!/usr/bin/env bash
env | grep -E '^(CLAUDE_CODE_OAUTH_TOKEN|ANTHROPIC_API_KEY|TOKEN_)' | sort >> "{envs}"
case "$CLAUDE_CODE_OAUTH_TOKEN" in
  sk-ant-oat-one) echo '{{"type":"result","is_error":true,"result":"You\\u2019ve hit your session limit \\u00b7 resets 7am (UTC)"}}'; exit 1 ;;
  sk-ant-oat-two) echo '{{"type":"result","is_error":false,"result":"OK sk-ant-oat-two"}}' ;;
  *) echo '{{"type":"result","is_error":true,"api_error_status":401,"result":"Failed to authenticate."}}'; exit 1 ;;
esac
"""


def run_action(tmp_path, tokens, api_key=""):
    """The action's step, the CLI stood in by a stub that records its environment."""
    s = action()["runs"]["steps"][0]
    stub, envs = tmp_path / "claude", tmp_path / "envs.txt"
    tmp_path.mkdir(parents=True, exist_ok=True)
    stub.write_text(STUB.format(envs=envs), encoding="utf-8")
    stub.chmod(0o755)
    assert 'cli="$work/home/.local/bin/claude"' in s["run"]
    s = dict(s, run=s["run"].replace('cli="$work/home/.local/bin/claude"', f'cli="{stub}"'))
    env = {f"TOKEN_{i}": tokens.get(i, "") for i in range(1, 11)}
    env.update(API_KEY=api_key, MODEL="claude-opus-5-5", SKIP="", ACTION_PATH=str(ACTION.parent))
    ran = steps.run(s, tmp_path, env=env, central=False)
    return ran, (envs.read_text(encoding="utf-8") if envs.exists() else ""), (tmp_path / "summary")


def test_c11_no_value_is_printed_and_the_model_gets_one_token(tmp_path):
    a = action()
    run = a["runs"]["steps"][0]["run"]
    # Every value is masked before anything else is done with it.
    assert run.index("::add-mask::") < run.index("env -i") and run.index("::add-mask::") < run.index("python3")
    # A value is read only to mask it, test it, call with it alone, or give it as the output.
    uses = [line.strip() for line in run.splitlines() if "${!v" in line]
    allowed = ('if [ -n "${!v:-}" ]; then echo "::add-mask::${!v}"; fi', 'if [ -n "${!v:-}" ]; then loaded+=("$(name_of "$i")"); fi',
               '[ -n "${!v:-}" ] || continue', '(cd "$work/cwd" && env -i HOME="$work/home" PATH=/usr/bin:/bin CLAUDE_CODE_OAUTH_TOKEN="${!v}" \\',
               'if [ -n "$number" ]; then v="TOKEN_$number"; token="${!v:-}"; fi')
    assert set(uses) <= set(allowed), set(uses) - set(allowed)

    tokens = {1: "sk-ant-oat-one", 2: "sk-ant-oat-two", 3: "sk-ant-oat-three"}
    ran, envs, summary = run_action(tmp_path / "a", tokens, api_key="sk-ant-api-key")
    assert ran.code == 0, ran.stdout + ran.stderr
    assert ran.output["name"] == "CLAUDE_CODE_OAUTH_TOKEN_2" and ran.output["token"] == "sk-ant-oat-two"
    assert ran.output["api-key"] == "", "the API key only when no token is loaded"
    # Each call held its token alone: no other token, no API key.
    calls = [line for line in envs.splitlines()]
    assert calls == ["CLAUDE_CODE_OAUTH_TOKEN=sk-ant-oat-one", "CLAUDE_CODE_OAUTH_TOKEN=sk-ant-oat-two"], calls
    # No value in the log but its mask, none in the summary, none in the script's outputs.
    log = ran.stdout + ran.stderr
    for value in list(tokens.values()) + ["sk-ant-api-key"]:
        assert all(line.startswith("::add-mask::") for line in log.splitlines() if value in line), value
        assert value not in summary.read_text(encoding="utf-8"), value
        assert value not in "".join(f"{k}={v}\n" for k, v in ran.output.items() if k != "token"), value
    assert "OK sk-ant" not in log, "the call's text is never printed"

    # The model's steps: each gets one token, from a chooser's output, and
    # names no secret of the model.
    seen = 0
    for name, wf in workflows().items():
        for job, j in (wf.get("jobs") or {}).items():
            for s in j.get("steps") or []:
                w = s.get("with") or {}
                if MODEL_ACTION in str(s.get("uses", "")):
                    seen += 1
                    assert FROM_CHOOSER.match(str(w.get("claude_code_oauth_token", ""))), (name, job, s.get("id"))
                    assert "secrets.CLAUDE_CODE_OAUTH_TOKEN" not in json.dumps(s) and "secrets.ANTHROPIC_API_KEY" not in json.dumps(s), (name, job)
                env = s.get("env") or {}
                if "CLAUDE_CODE_OAUTH_TOKEN" in env:
                    assert FROM_CHOOSER.match(str(env["CLAUDE_CODE_OAUTH_TOKEN"])), (name, job, s.get("name"))
    assert seen >= 27
