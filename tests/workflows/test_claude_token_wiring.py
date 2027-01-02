"""Several Claude tokens (#1400): how they reach the model. Only the
chooser's step (.github/actions/claude-token) names the numbered secrets,
the model's step gets one token from its output, and no value is printed."""
import hashlib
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


def step_of(name):
    return next(s for s in action()["runs"]["steps"] if s.get("id") == name)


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
    s = step_of("choose")
    stub, envs = tmp_path / "claude", tmp_path / "envs.txt"
    tmp_path.mkdir(parents=True, exist_ok=True)
    stub.write_text(STUB.format(envs=envs), encoding="utf-8")
    stub.chmod(0o755)
    env = {f"TOKEN_{i}": tokens.get(i, "") for i in range(1, 11)}
    env.update(CLI=str(stub), API_KEY=api_key, MODEL="claude-opus-5-5", SKIP="", ACTION_PATH=str(ACTION.parent))
    ran = steps.run(s, tmp_path, env=env, central=False)
    return ran, (envs.read_text(encoding="utf-8") if envs.exists() else ""), (tmp_path / "summary")


def test_c11_the_cli_comes_from_a_step_that_holds_no_token(tmp_path):
    """A process can read the environment of another of the same user: the
    download has a step of its own, with no token nor key in it, and nothing
    of what it brings runs unless its checksum is the expected one."""
    ids = [s.get("id") for s in action()["runs"]["steps"]]
    assert ids == ["cli", "choose"]
    s = step_of("cli")
    assert not s.get("env") and "inputs." not in s["run"] and "secrets." not in s["run"]
    assert "curl" not in step_of("choose")["run"], "nothing is downloaded where the tokens are"
    assert step_of("choose")["env"]["CLI"] == "${{ steps.cli.outputs.path }}"
    stubs, ran_it = tmp_path / "bin", tmp_path / "ran.txt"
    stubs.mkdir()
    body = f"#!/bin/bash\ntouch {ran_it}\n"
    (stubs / "curl").write_text("#!/bin/bash\nwhile [ $# -gt 0 ]; do [ \"$1\" = -o ] && out=$2; shift; done\n"
                                f"printf '%s' '{body}' > \"$out\"\n", encoding="utf-8")
    (stubs / "sleep").write_text("#!/bin/bash\n", encoding="utf-8")
    (stubs / "uname").write_text("#!/bin/bash\n[ \"$1\" = -m ] && echo x86_64 || echo Linux\n", encoding="utf-8")
    for f in stubs.iterdir():
        f.chmod(0o755)
    s = dict(s, run=f'export PATH="{stubs}:$PATH"\n' + s["run"])
    # Another program than the expected one: no path, and it never ran.
    got = steps.run(s, tmp_path / "other", env={}, central=False)
    assert got.code == 0 and not got.output.get("path") and not ran_it.exists(), got.stdout + got.stderr
    # The expected one: its path, executable, not run here either.
    good = hashlib.sha256(body.encode()).hexdigest()
    s = dict(s, run=re.sub(r"(linux-x64 sum=)[0-9a-f]{64}", rf"\g<1>{good}", s["run"]))
    got = steps.run(s, tmp_path / "right", env={}, central=False)
    assert got.code == 0 and os.access(got.output["path"], os.X_OK) and not ran_it.exists(), got.stdout + got.stderr


def test_c11_no_value_is_printed_and_the_model_gets_one_token(tmp_path):
    a = action()
    run = step_of("choose")["run"]
    # Every value is masked before anything else is done with it.
    assert run.index("::add-mask::") < run.index("env -i") and run.index("::add-mask::") < run.index("python3")
    # A value is read only to mask it, test it, call with it alone, or give it as the output.
    uses = [line.strip() for line in run.splitlines() if "${!v" in line]
    allowed = ('if [ -n "${!v:-}" ]; then echo "::add-mask::${!v}"; fi', 'if [ -n "${!v:-}" ]; then loaded+=("$(name_of "$i")"); first=${first:-$i}; fi',
               '[ -n "${!v:-}" ] || continue', '(cd "$work/cwd" && env -i HOME="$work/home" PATH=/usr/bin:/bin CLAUDE_CODE_OAUTH_TOKEN="${!v}" \\',
               'if [ -n "$number" ]; then v="TOKEN_$number"; token="${!v:-}"; fi')
    assert set(uses) <= set(allowed), set(uses) - set(allowed)

    tokens = {1: "sk-ant-oat-one", 2: "sk-ant-oat-two", 3: "sk-ant-oat-three"}
    ran, envs, summary = run_action(tmp_path / "a", tokens, api_key="sk-ant-api-key")
    assert ran.code == 0, ran.stdout + ran.stderr
    assert ran.output["name"] == "CLAUDE_CODE_OAUTH_TOKEN_2" and ran.output["token"] == "sk-ant-oat-two"
    assert ran.output["loaded"] == "3"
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


def test_2062_the_cli_stays_only_for_the_job_that_asks_for_it(tmp_path):
    """`keep-cli` leaves the CLI and gives its path, fetched for the API key
    alone too; without it the CLI goes with the action, as before."""
    a = action()
    assert a["inputs"].get("keep-cli", {}).get("default") == "false", "off unless a job asks"
    assert a["outputs"]["cli"]["value"] == "${{ steps.choose.outputs.cli }}"
    fetched = step_of("cli")["if"]
    ctx = {f"inputs.token-{n}": "" for n in range(1, 11)}
    fetch = lambda **k: bool(steps.evaluate(fetched, dict(ctx, **{"inputs.api-key": "", "inputs.keep-cli": "false", **k})))
    assert (fetch(), fetch(**{"inputs.token-2": "t"}), fetch(**{"inputs.api-key": "k"}), fetch(**{"inputs.api-key": "k", "inputs.keep-cli": "true"}),
            fetch(**{"inputs.keep-cli": "true"})) == (False, True, False, True, False)

    def choose(name, keep, tokens, api_key=""):
        home = tmp_path / name / "claude-cli.abc"
        home.mkdir(parents=True)
        cli = home / "claude"
        cli.write_text(STUB.format(envs=tmp_path / "envs.txt"), encoding="utf-8")
        cli.chmod(0o755)
        env = {f"TOKEN_{i}": tokens.get(i, "") for i in range(1, 11)}
        env.update(CLI=str(cli), API_KEY=api_key, MODEL="m", SKIP="", ACTION_PATH=str(ACTION.parent), KEEP_CLI=keep)
        ran = steps.run(step_of("choose"), tmp_path / name, env=env, central=False)
        assert ran.code == 0, ran.stdout + ran.stderr
        return ran.output.get("cli", ""), cli.exists(), str(cli), ran.output
    given, left, path, _ = choose("on", "true", {2: "sk-ant-oat-two"})
    assert (given, left) == (path, True)
    given, left, path, out = choose("key", "true", {}, "sk-ant-api-key")
    assert (given, left, out["api-key"], out["token"]) == (path, True, "sk-ant-api-key", "")
    for name, keep in (("off", "false"), ("unset", "")):
        assert choose(name, keep, {2: "sk-ant-oat-two"})[:2] == ("", False)
    # One job asks for it, and agent-keys.py holds what that job may have.
    asks = [(name, job) for name, wf in workflows().items() for job, j in (wf.get("jobs") or {}).items() for s in j.get("steps") or []
            if chooser(s) and "keep-cli" in (s.get("with") or {})]
    assert asks == [("autopilot.yml", "refute")]


def test_c13_only_the_chooser_names_the_tokens():
    """Every step that gives the model a token takes it from the output of a
    `.github/actions/claude-token` step that comes before it in its job; no
    other step names a token's secret, the numbered ones included. Outside
    the steps, only the reusable workflows' `secrets:` declarations and the
    callers' pass-throughs name them."""
    action()
    secret = re.compile(r"secrets\.(CLAUDE_CODE_OAUTH_TOKEN(?:_\d+)?)\b")
    choosers = 0
    for name, wf in workflows().items():
        for job, j in (wf.get("jobs") or {}).items():
            # A caller's job passes them on, by name, to the reusable workflow.
            if "uses" in j:
                for k, v in (j.get("secrets") or {}).items() if isinstance(j.get("secrets"), dict) else ():
                    for n in secret.findall(str(v)):
                        assert n == k, (name, job, k)
            ids = {}
            for i, s in enumerate(j.get("steps") or []):
                if s.get("id"):
                    ids[s["id"]] = (i, s)
                text = json.dumps(s)
                if chooser(s):
                    choosers += 1
                    w = s.get("with") or {}
                    assert {f"token-{n}" for n in range(1, 11)} <= set(w), (name, job)
                    for n in range(1, 11):
                        assert w[f"token-{n}"] == "${{ secrets.%s }}" % NAMES[n - 1], (name, job, n)
                    assert w["api-key"] == "${{ secrets.ANTHROPIC_API_KEY }}"
                    assert not secret.findall(json.dumps({k: v for k, v in s.items() if k != "with"})), (name, job)
                    continue
                assert not secret.findall(text), (name, job, s.get("id") or s.get("name"))
                given = [str((s.get("with") or {}).get("claude_code_oauth_token", ""))] + [str((s.get("env") or {}).get("CLAUDE_CODE_OAUTH_TOKEN", ""))]
                for g in [g for g in given if g]:
                    m = FROM_CHOOSER.match(g)
                    assert m, (name, job, s.get("id"), g)
                    for ref in re.findall(r"steps\.([\w-]+)\.outputs\.token", g):
                        assert ref in ids and ids[ref][0] < i and chooser(ids[ref][1]), (name, job, ref)
            # Nothing in the job's own keys names them either.
            rest = {k: v for k, v in j.items() if k not in ("steps", "secrets")}
            assert not secret.findall(json.dumps(rest)), (name, job)
    assert choosers >= 20
    # The engine's scripts agree: agent-keys.py refuses a numbered token anywhere else.
    import subprocess
    assert subprocess.run([sys.executable, str(ROOT / "scripts/agent-keys.py")], cwd=ROOT, capture_output=True).returncode == 0
    assert subprocess.run([sys.executable, str(ROOT / "scripts/agent-keys.py"), "--test"], capture_output=True).returncode == 0


def callers():
    """(path, job, job) of every job, in the workflows and the templates,
    that calls a reusable workflow taking CLAUDE_CODE_OAUTH_TOKEN."""
    takes = set()
    for name, wf in workflows().items():
        on = wf.get("on", wf.get(True)) or {}
        call = on.get("workflow_call") if isinstance(on, dict) else None
        if isinstance(call, dict) and "CLAUDE_CODE_OAUTH_TOKEN" in (call.get("secrets") or {}):
            takes.add(name)
            # The reusable workflow declares the ten, each optional.
            for n in NAMES:
                assert call["secrets"].get(n) == {"required": False}, (name, n)
    out = []
    for path in sorted(list((ROOT / ".github/workflows").glob("*.yml")) + list((ROOT / "workflow-templates").glob("*.yml"))):
        wf = yaml.safe_load(path.read_text(encoding="utf-8"))
        for job, j in (wf.get("jobs") or {}).items():
            uses = str(j.get("uses", ""))
            # The called workflow's file name: the path's last part, before any @ref.
            target = re.fullmatch(r"(?:.*/)?([^/@]*)(?:@.*)?", uses)
            if target and target.group(1) in takes:
                out.append((path.relative_to(ROOT).as_posix(), job, j))
    return takes, out


def test_c14_every_caller_inherits_or_names_the_tokens_its_engine_takes():
    takes, found = callers()
    assert {"autopilot.yml", "claude-review.yml", "issue-triage.yml", "nightly-review.yml", "security-fix.yml"} <= takes
    named = set()
    for path, job, j in found:
        sec = j.get("secrets")
        if sec == "inherit":
            continue
        assert isinstance(sec, dict), (path, job)
        if not any(k.startswith("CLAUDE_CODE_OAUTH_TOKEN") for k in sec):
            continue
        if path.startswith("workflow-templates/"):
            # #1734: a template calls the released engine (`@v7`), and GitHub
            # refuses a whole workflow that passes it a secret it does not
            # declare: the numbered ones wait for a release that does.
            assert [k for k in sec if k.startswith("CLAUDE_CODE_OAUTH_TOKEN")] == NAMES[:1], (path, job)
            continue
        for n in NAMES:
            assert sec.get(n) == "${{ secrets.%s }}" % n, (path, job, n)
        named.add(path)
    assert ".github/workflows/issues.yml" in named


def test_c11_a_chooser_that_cannot_choose_goes_on_as_before(tmp_path):
    """The script failing (an engine fetched without a file it imports, say)
    never stops the job: it goes on with the first loaded token, as before."""
    a = step_of("choose")
    broken = tmp_path / "engine"
    (broken / "scripts").mkdir(parents=True)
    (broken / "scripts" / "claude-token.py").write_text("import sys\nsys.exit(3)\n", encoding="utf-8")
    (broken / ".github" / "actions" / "claude-token").mkdir(parents=True)
    stub = tmp_path / "claude"
    stub.write_text("#!/usr/bin/env bash\necho '{}'\n", encoding="utf-8")
    stub.chmod(0o755)
    s = a
    env = {f"TOKEN_{i}": "" for i in range(1, 11)}
    env.update(CLI=str(stub), TOKEN_2="sk-ant-oat-x", TOKEN_3="sk-ant-oat-y", API_KEY="", MODEL="m", SKIP="",
               ACTION_PATH=str(broken / ".github" / "actions" / "claude-token"))
    ran = steps.run(s, tmp_path / "run", env=env, central=False)
    assert ran.code == 0, ran.stdout + ran.stderr
    assert (ran.output["verdict"], ran.output["name"], ran.output["token"]) == ("error", "CLAUDE_CODE_OAUTH_TOKEN_2", "sk-ant-oat-x")
