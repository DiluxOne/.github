"""A token that runs out in the middle of a job (#1400 C3, C4): the
review's model step runs again with the next token that has room, when the
job has `token-switch-minutes` left; the autopilot's, whose agent has a
shell, ends as a wait that has already passed, which the next sweep
continues with the next token."""
import json
import sys
import time
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import steps  # noqa: E402
from test_model_limit import End, execution_file  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
ACTION = ".dx-central/.github/actions/claude-token"
FIRST = "CLAUDE_CODE_OAUTH_TOKEN"


def chooser_of(s):
    return str(s.get("uses", "")).endswith("/.github/actions/claude-token")


def job_steps(wf, job):
    return steps.workflow(wf)["jobs"][job]["steps"]


def by_id(ss):
    return {s.get("id"): s for s in ss if s.get("id")}


def run_switch(tmp_path, s, log_text, started, timeout):
    tmp_path.mkdir(parents=True, exist_ok=True)
    log = execution_file(tmp_path / "log.json", log_text, is_error=log_text != "OK")
    exprs = {k: "" for k in ()}
    env = {"LOG": str(log), "NAME": FIRST, "STARTED": str(int(started)), "TIMEOUT": str(timeout)}
    return steps.run(s, tmp_path, env=env, exprs=exprs)


def assert_repeat(ss, model, switch, chooser, repeat):
    """MODEL runs again as REPEAT after the SWITCH step, with the token of
    the CHOOSER that passes over the refused one."""
    ids = [s.get("id") for s in ss]
    ids_ = by_id(ss)
    assert ids.index("token") < ids.index(model) < ids.index(switch) < ids.index(chooser) < ids.index(repeat), ids
    assert chooser_of(ids_["token"]) and chooser_of(ids_[chooser])
    assert ids_[chooser]["uses"].startswith("./"), "the engine's own action, never the caller's"
    assert "steps." + switch + ".outputs.skip" in ids_[chooser]["with"]["skip"]
    assert "steps." + switch + ".outputs.go == 'true'" in ids_[repeat]["if"]
    assert ids_[model]["with"]["claude_code_oauth_token"].endswith("steps.token.outputs.token }}")
    assert ids_[repeat]["with"]["claude_code_oauth_token"] == "${{ steps." + chooser + ".outputs.token }}"
    assert ids_[repeat]["with"]["anthropic_api_key"] == "${{ steps." + chooser + ".outputs.api-key }}"
    # The same step, from the files and commits it already has.
    for key in ("prompt", "claude_args", "github_token"):
        assert ids_[repeat]["with"].get(key) == ids_[model]["with"].get(key), key
    assert ids_[repeat]["uses"] == ids_[model]["uses"]
    assert "--resume" not in ids_[repeat]["with"]["claude_args"] or "--resume" in ids_[model]["with"]["claude_args"]
    return ids_


def test_c3_no_other_token_reaches_a_machine_where_the_agent_ran():
    """The agent of the Spec and the work has a shell, and may leave there
    what the next step runs: after it, no step names a token or the key."""
    for job, model in (("spec", "spec"), ("work", "work")):
        ss = job_steps("autopilot.yml", job)
        at = [s.get("id") for s in ss].index(model)
        assert "Bash" in ss[at]["with"]["claude_args"]
        for s in ss[at + 1:]:
            text = json.dumps(s)
            assert "secrets.CLAUDE_CODE_OAUTH_TOKEN" not in text and "secrets.ANTHROPIC_API_KEY" not in text, s.get("name")
            assert ".outputs.token }}" not in text and not chooser_of(s), s.get("name")


def run_after(tmp_path, s, log_text, loaded):
    tmp_path.mkdir(parents=True, exist_ok=True)
    log = execution_file(tmp_path / "log.json", log_text, is_error=log_text != "OK")
    return steps.run(s, tmp_path, env={"LOG": str(log), "NAME": FIRST, "LOADED": loaded, "REPEAT": s["env"]["REPEAT"]}, exprs={})


def test_c3_the_autopilot_goes_on_with_the_next_token(tmp_path, monkeypatch):
    assert (ROOT / ".github/actions/claude-token/action.yml").is_file(), "the chooser is a composite action"
    pol = yaml.safe_load((ROOT / "policy/autonomy.yml").read_text(encoding="utf-8"))
    assert pol.get("token-switch-minutes") == 20, "token-switch-minutes is data in policy/autonomy.yml"
    limit = "You've hit your weekly limit · resets 7am (UTC)"
    for job in ("work", "spec"):
        s = by_id(job_steps("autopilot.yml", job))[f"{job}-switch"]
        assert s["env"]["LOADED"] == "${{ steps.token.outputs.loaded }}" and "steps.token.outputs.verdict != 'wait'" in s["if"]
        assert steps.workflow("autopilot.yml")["jobs"][job]["outputs"]["token-short"] == f"${{{{ steps.{job}-switch.outputs.short }}}}"
        # Refused for its limit with three loaded: a wait already passed.
        got = run_after(tmp_path / f"{job}3", s, limit, "3")
        assert got.code == 0 and got.output["short"] == "true" and got.output["go"] == "false", got.stderr
        # One loaded: its own reset, as before (C1). Not a limit: nothing.
        assert run_after(tmp_path / f"{job}1", s, limit, "1").output["short"] == "false"
        assert run_after(tmp_path / f"{job}x", s, "API Error: 529 Overloaded", "3").output.get("short", "") != "true"

    # The end's passed wait: no round nor run counted, nobody asked, and the
    # hourly sweep continues it at once.
    end = steps.step("autopilot.yml", "end")
    assert "needs.work.outputs.token-short" in end["env"]["TOKEN_SHORT"] and "needs.spec.outputs.token-short" in end["env"]["TOKEN_SHORT"]
    w = End(tmp_path / "end", monkeypatch, "fix")
    monkeypatch.setenv("TOKEN_SHORT", "true")
    before = time.time()
    assert w.ap.main(["end"]) == 0
    assert w.verdict() == "model_limited"
    after, intact = w.ap.board_state("o/r", 8, "pr")
    assert intact and after.get("rounds") == 1 and after.get("runs") == w.before.get("runs")
    reset = w.ap.model_reset(after.get("model_limited"))
    assert before - 1 <= reset <= time.time() + 1, "a wait that has already passed"
    assert w.ap.model_limit_step(after, now=time.time() + 1)[0] == "continue"
    assert not w.for_a_person(), w.calls


REVIEW_MODELS = ("claude", "more1", "more2", "more3", "verify")


def resolve(text, ctx):
    """TEXT with each `${{ }}` evaluated on CTX, a path it lacks being ''."""
    def one(m):
        names = steps.TOKEN.findall(m.group(1))
        full = dict({n: "" for n in names if "." in n}, **ctx)
        return str(steps.evaluate(m.group(1), full))
    return steps.EXPR.sub(one, str(text))


def test_c4_the_review_goes_on_with_the_next_token(tmp_path):
    assert (ROOT / ".github/actions/claude-token/action.yml").is_file(), "the chooser is a composite action"
    ss = job_steps("claude-review.yml", "review")
    for m in REVIEW_MODELS:
        ids = assert_repeat(ss, m, f"{m}-switch", f"{m}-token", f"{m}-next")
        assert ids[f"{m}-next"].get("continue-on-error") is True, m
        assert "steps.token.outputs.verdict != 'wait'" in ids[f"{m}-switch"]["if"]
    # A reused or a fixed review still leaves the verifier to run: the token is chosen then too.
    assert "reuse" not in by_id(ss)["token"]["if"] and "fixedrev" not in by_id(ss)["token"]["if"]
    assert "steps.token.outputs.token" in by_id(ss)["verify"]["with"]["claude_code_oauth_token"]
    second = job_steps("claude-review.yml", "second-review")
    assert_repeat(second, "second-model", "second-model-switch", "second-model-token", "second-model-next")
    review = steps.workflow("claude-review.yml")["jobs"]["review"]
    verdict = by_id(review["steps"])["verdict"]
    # The verdict reads the repeat's answer and log when it ran.
    for m, var in (("claude", "EXECUTION_FILE"), ("more1", "MORE1_EXECUTION_FILE"), ("more2", "MORE2_EXECUTION_FILE"),
                   ("more3", "MORE3_EXECUTION_FILE"), ("verify", "VERIFY_EXECUTION_FILE")):
        assert f"steps.{m}-next.outputs.execution_file || steps.{m}.outputs.execution_file" in verdict["env"][var], var
    assert "steps.claude-next.outputs.structured_output || steps.claude.outputs.structured_output" in verdict["env"]["OUT"]
    # L0 refused for its limit, its repeat with the next token answered:
    # the files the verdict reads show no limit, so neither model_limited
    # nor blocking comes of it.
    refused = execution_file(tmp_path / "l0.json", "You've hit your weekly limit · resets 7am (UTC)")
    answered = execution_file(tmp_path / "l0-next.json", "{}", is_error=False)
    ctx = {"steps.claude.outputs.execution_file": str(refused), "steps.claude-next.outputs.execution_file": str(answered),
           "steps.claude.outputs.structured_output": "", "steps.claude-next.outputs.structured_output": '{"blocking": false}'}
    files = [resolve(verdict["env"][v], ctx) for v in ("EXECUTION_FILE", "MORE1_EXECUTION_FILE", "VERIFY_EXECUTION_FILE")]
    assert files[0] == str(answered)
    assert resolve(verdict["env"]["OUT"], ctx) == '{"blocking": false}'
    import subprocess
    got = subprocess.run([sys.executable, str(ROOT / "scripts/autopilot.py"), "model-limit", *files], capture_output=True, text=True)
    assert got.returncode == 0 and got.stdout.strip() == "", "no limit: the review is not model_limited"
    # Without the repeat, the same refusal is #1330's wait, as before.
    alone = {k: v for k, v in ctx.items() if "-next" not in k}
    got = subprocess.run([sys.executable, str(ROOT / "scripts/autopilot.py"), "model-limit", resolve(verdict["env"]["EXECUTION_FILE"], alone)],
                         capture_output=True, text=True)
    assert got.stdout.strip().isdigit()
