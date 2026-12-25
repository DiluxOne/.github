#!/usr/bin/env python3
"""Which Claude token a job runs with (#1400).

An organisation may load from 1 to 10 tokens, each in its own secret:
CLAUDE_CODE_OAUTH_TOKEN, then CLAUDE_CODE_OAUTH_TOKEN_2 up to
CLAUDE_CODE_OAUTH_TOKEN_10; an empty number is skipped. Right before the
model's step, the composite action .github/actions/claude-token makes one
minimal call with each loaded token, in order (the Claude Code CLI,
`claude -p "Reply with OK only" --output-format stream-json --verbose
--model <model>`), and stops at the first whose `result` event is not a
limit nor a refused credential. This script reads those calls' outputs and
chooses; it never sees a token's value, only the secrets' names, and
nothing is recorded between jobs: a token whose limit has reset is used
again as soon as its call answers.

What a call says (classify):
  ok       its `result` event has `is_error: false`
  limit    the usage limit's refusal, read by autopilot.py's model_limit
           (#1330) as it is, with its reset
  invalid  `is_error: true` with `api_error_status: 401`: the token is
           expired, revoked or invalid, and its secret needs replacing
  error    anything else (the network, an overloaded service): it moves
           no token on, and the job goes on with it as today

The verdict (choose):
  use      the first loaded token that answered
  wait     every loaded token passed over, at least one at its limit: the
           earliest reset among them; `name` is that token, so the model's
           step it runs is refused at once and #1330's path writes the wait
           with that reset, as it does today with one token
  invalid  every loaded token refused as invalid: the job fails, naming
           the secrets to replace, and no wait is written
  none     no token loaded: ANTHROPIC_API_KEY is used, as today
  error    a call that is neither: the job goes on with that token, as
           today, so it ends as it does today
ANTHROPIC_API_KEY is given to the model only on `none`: running out of
tokens never falls back to it, since it is billed per use.

A token refused in the middle of a job (`--skip NAME@RESET`) is passed
over for the rest of that job without calling it again (#1400 C3, C4).
`switch` says whether the job still has `token-switch-minutes`
(policy/autonomy.yml) before its timeout to run its model's step again
with the next token; with less it ends as a wait that has already passed.

    claude-token.py classify FILE CODE
    claude-token.py choose --dir DIR --loaded "NAME ..." [--skip "NAME[@RESET] ..."]
                           [--now EPOCH] [--output FILE] [--summary FILE] [--api-key]
    claude-token.py switch --started EPOCH --timeout MINUTES [--now EPOCH]
    claude-token.py after  (env: LOG, NAME, STARTED, TIMEOUT, STEP) the step
                           after a model's step: `go`, `skip`, `minutes` for
                           its repeat, or `short` (a wait already passed).
                           REPEAT=false (the autopilot, whose agent has a
                           shell): never `go`, `short` when LOADED is over 1
    claude-token.py --test
"""
import importlib.util
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MAX_TOKENS = 10
FIRST = "CLAUDE_CODE_OAUTH_TOKEN"
NAMES = [FIRST] + [f"{FIRST}_{n}" for n in range(2, MAX_TOKENS + 1)]
SWITCH_MINUTES = 20
# The fixtures' exit codes, as the CLI gave them when they were captured.
FIXTURE_CODES = {"ok": 0, "limit": 1, "invalid": 1, "overloaded": 1}

_autopilot = None


def autopilot():
    """scripts/autopilot.py, for its model_limit (#1330), loaded once."""
    global _autopilot
    if _autopilot is None:
        sys.path.insert(0, HERE)
        spec = importlib.util.spec_from_file_location("autopilot", os.path.join(HERE, "autopilot.py"))
        _autopilot = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_autopilot)
    return _autopilot


def name_of(n):
    """The secret's name of token number N (1 to 10). Pure."""
    return FIRST if n == 1 else f"{FIRST}_{n}"


def number_of(name):
    """The number of the secret NAME, or 0 when it is none of the ten. Pure."""
    return NAMES.index(name) + 1 if name in NAMES else 0


def result_event(text):
    """The last `result` event of a call's stream-json output, or None. Pure."""
    if not isinstance(text, str):
        return None
    found = None
    try:
        events = json.loads(text)
        events = events if isinstance(events, list) else [events]
    except ValueError:
        events = []
        for line in text.splitlines():
            try:
                events.append(json.loads(line))
            except ValueError:
                continue
    for e in events:
        if isinstance(e, dict) and e.get("type") == "result":
            found = e
    return found


def classify(text, code=0, now=None):
    """(ok | limit | invalid | error, reset) of one call's output TEXT and
    exit CODE. Pure but for the clock."""
    reset = autopilot().model_limit(text, now)
    if reset:
        return "limit", int(reset)
    e = result_event(text)
    if e is None:
        return "error", 0
    if e.get("is_error") is False and str(code) in ("0", ""):
        return "ok", 0
    if e.get("is_error") is True and e.get("api_error_status") == 401:
        return "invalid", 0
    return "error", 0


def parse_skip(text, now=None):
    """{name: reset} of `--skip`, "NAME[@RESET] ...": a name with no reset
    is taken for now + MODEL_RETRY. Pure but for the clock."""
    now = int(time.time() if now is None else now)
    out = {}
    for part in str(text or "").replace(",", " ").split():
        name, _, reset = part.partition("@")
        if not number_of(name):
            continue
        out[name] = int(reset) if reset.isdigit() and int(reset) > 0 else now + autopilot().MODEL_RETRY
    return out


def choose(loaded, probes, skip=None, now=None):
    """The token to use, from LOADED (the secrets' names that hold a value,
    in order), PROBES ({name: (text, code)}, the calls made, in order, up to
    the first that answered) and SKIP ({name: reset}, refused earlier in
    this job). Returns {verdict, name, reset, passed: [{name, reason,
    reset}], replace: [names]}. Pure but for the clock."""
    skip = skip or {}
    loaded = sorted((n for n in loaded or () if number_of(n)), key=number_of)
    passed = []
    out = {"verdict": "none", "name": "", "reset": 0, "passed": passed, "replace": []}
    if not loaded:
        return out
    for name in loaded:
        if name in skip:
            passed.append({"name": name, "reason": "limit", "reset": int(skip[name]), "skipped": True})
            continue
        if name not in (probes or {}):
            # Not called (the CLI could not be had): the job goes on with it, as today.
            out.update(verdict="error", name=name)
            break
        text, code = probes[name]
        what, reset = classify(text, code, now)
        if what == "ok":
            out.update(verdict="use", name=name)
            break
        if what == "error":
            out.update(verdict="error", name=name)
            break
        passed.append({"name": name, "reason": what, "reset": reset})
    out["replace"] = [p["name"] for p in passed if p["reason"] == "invalid"]
    if out["name"]:
        return out
    limits = [p for p in passed if p["reason"] == "limit"]
    if limits:
        first = min(limits, key=lambda p: (p["reset"], number_of(p["name"])))
        out.update(verdict="wait", name=first["name"], reset=first["reset"])
    else:
        out.update(verdict="invalid")
    return out


def when(reset):
    """The reset as #1330 says it, in UTC. Pure."""
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(int(reset)))


def summary(got):
    """The job's summary of the choice: names, reasons and resets, never a
    value. Pure."""
    lines = ["### The model's token (#1400)", ""]
    v, name = got["verdict"], got["name"]
    if v == "use":
        lines.append(f"This job runs with the secret `{name}`.")
    elif v == "error":
        lines.append(f"This job runs with the secret `{name}`: its call did not answer (neither a limit nor a refused credential), "
                     "so no token was passed over and the job goes on as before.")
    elif v == "wait":
        lines.append(f"Every loaded token is at its usage limit: the job waits for the earliest reset, {when(got['reset'])} "
                     f"(`{name}`), and goes on by itself after it (#1330).")
    elif v == "invalid":
        lines.append("Claude refused every loaded token as expired, revoked or invalid: the job fails, and no wait is written.")
    else:
        lines.append("No token is loaded: the job runs with `ANTHROPIC_API_KEY`, as before.")
    for p in got["passed"]:
        if p["reason"] == "limit":
            how = "refused earlier in this job" if p.get("skipped") else "its call was refused"
            lines.append(f"- `{p['name']}` passed over: its usage limit ({how}), until {when(p['reset'])}.")
        else:
            lines.append(f"- `{p['name']}` passed over: Claude refused it as expired, revoked or invalid. Replace the secret `{p['name']}`.")
    if got["replace"]:
        lines.append("")
        lines.append("Secrets to replace: " + ", ".join(f"`{n}`" for n in got["replace"]) + ".")
    return "\n".join(lines) + "\n"


def outputs(got, api_key=False):
    """The action's outputs, as `key=value` lines: never a value, only names
    (`api-key` says whether the API key is given, on `none` alone). Pure."""
    return {"verdict": got["verdict"], "name": got["name"], "number": str(number_of(got["name"]) or ""),
            "reset": str(got["reset"] or ""), "replace": " ".join(got["replace"]),
            "use-api-key": "true" if got["verdict"] == "none" and api_key else "false"}


def policy_minutes():
    """`token-switch-minutes` of policy/autonomy.yml, or SWITCH_MINUTES."""
    try:
        sys.path.insert(0, HERE)
        import autonomy
        value = (autonomy.policy_in_force() or {}).get("token-switch-minutes")
    except (ImportError, OSError, ValueError, SystemExit, subprocess.SubprocessError):
        value = None
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else SWITCH_MINUTES


def switch(started, timeout, now=None, minutes=None):
    """(go, minutes left) for running the model's step again with the next
    token: go when the job STARTED (epoch) with TIMEOUT minutes has at least
    MINUTES (token-switch-minutes) left. Pure but for the clock."""
    now = time.time() if now is None else now
    minutes = SWITCH_MINUTES if minutes is None else minutes
    try:
        left = int((int(started) + int(timeout) * 60 - now) // 60)
    except (TypeError, ValueError):
        return False, 0
    return left >= minutes, max(left, 0)


def after(log_text, name, started, timeout, step=None, now=None, minutes=None, margin=None, before=""):
    """What follows a model's step run with NAME whose log is LOG_TEXT, in a
    job STARTED (epoch) with TIMEOUT minutes, the step's own timeout STEP:
    {} when it was not refused for its limit; else {limited, skip:
    "NAME@RESET", go, minutes (the repeat's timeout: STEP at most, and the
    job's margin after it kept: TIMEOUT - STEP, or MARGIN), short (no
    repeat: a wait already passed)}. BEFORE, the names already refused in
    this job, stay in `skip`. Pure but for the clock."""
    now = time.time() if now is None else now
    reset = autopilot().model_limit(log_text or "", now)
    if not reset or not number_of(name):
        return {}
    go, left = switch(started, timeout, now, minutes)
    try:
        margin = int(margin) if str(margin or "").isdigit() else max(int(timeout) - int(step), 0) if step else 0
        cap = int(step) if step else left
    except (TypeError, ValueError):
        margin, cap = 0, left
    run_for = min(cap, left - margin)
    go = go and run_for > 0
    kept = [p for p in str(before or "").split() if p.partition("@")[0] != name]
    return {"limited": "true", "skip": " ".join(kept + [f"{name}@{int(reset)}"]), "go": "true" if go else "false",
            "minutes": str(max(run_for, 0)), "short": "false" if go else "true"}


def after_agent(log_text, name, loaded, now=None):
    """What follows the autopilot's model step (#1400 C3), whose agent has a
    shell: no other token is given to that machine, so the step never runs
    again there. {} when it was not refused for its limit; else {limited,
    go: "false", short}: `short` when more than one token is LOADED, a wait
    already passed, whose next run chooses again; with one, its own reset,
    as before. Pure but for the clock."""
    if not autopilot().model_limit(log_text or "", now) or not number_of(name):
        return {}
    more = str(loaded or "").isdigit() and int(loaded) > 1
    return {"limited": "true", "go": "false", "short": "true" if more else "false"}


def args_of(argv, flags):
    out, rest = {}, list(argv)
    while rest:
        a = rest.pop(0)
        if a in flags:
            out[a] = True
        elif a.startswith("--") and rest:
            out[a] = rest.pop(0)
    return out


def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return None


def cli_choose(argv):
    a = args_of(argv, {"--api-key"})
    now = int(a["--now"]) if str(a.get("--now", "")).isdigit() else None
    loaded = str(a.get("--loaded", "")).split()
    probes = {}
    d = a.get("--dir", "")
    for name in loaded:
        text = read(os.path.join(d, f"{name}.out")) if d else None
        if text is None:
            continue
        code = (read(os.path.join(d, f"{name}.code")) or "").strip()
        probes[name] = (text, code)
    got = choose(loaded, probes, parse_skip(a.get("--skip", ""), now), now)
    out = outputs(got, bool(a.get("--api-key")))
    lines = "".join(f"{k}={v}\n" for k, v in out.items())
    print(lines, end="")
    if a.get("--output"):
        with open(a["--output"], "a", encoding="utf-8") as fh:
            fh.write(lines)
    if a.get("--summary"):
        with open(a["--summary"], "a", encoding="utf-8") as fh:
            fh.write(summary(got))
    if got["verdict"] == "invalid":
        print("::error::Claude refused every loaded token as expired, revoked or invalid. Replace: " + ", ".join(got["replace"]) + ".")
        return 1
    return 0


def self_test():
    failed = 0

    def check(label, got, want):
        nonlocal failed
        print(("ok   " if got == want else "FAIL ") + label + ("" if got == want else f": got {got!r}, want {want!r}"))
        failed |= got != want

    fx = os.path.join(HERE, "fixtures", "claude-token")

    def probe(kind):
        return read(os.path.join(fx, f"{kind}.json")), FIXTURE_CODES[kind]

    now = 1797829200  # 2026-12-21 05:00 UTC: the limit fixture resets at 7am (UTC)
    seven = now + 7200
    ok, limit, invalid, busy = probe("ok"), probe("limit"), probe("invalid"), probe("overloaded")
    check("the fixtures classify", [classify(*p, now=now)[0] for p in (ok, limit, invalid, busy)], ["ok", "limit", "invalid", "error"])
    check("a limit's reset is #1330's", classify(*limit, now=now), ("limit", seven))
    check("no output is an error", classify("", 124, now=now), ("error", 0))
    check("names and numbers", (name_of(1), name_of(3), number_of(f"{FIRST}_10"), number_of("OTHER")), (FIRST, f"{FIRST}_3", 10, 0))
    pick = lambda loaded, probes, skip=None: (lambda g: (g["verdict"], g["name"], g["reset"]))(choose(loaded, probes, skip, now))
    check("one token that answers", pick([FIRST], {FIRST: ok}), ("use", FIRST, 0))
    check("one token at its limit waits with it", pick([FIRST], {FIRST: limit}), ("wait", FIRST, seven))
    check("the second after the first's limit", pick(NAMES[:3], {FIRST: limit, NAMES[1]: ok}), ("use", NAMES[1], 0))
    check("an empty number is skipped", pick([FIRST, NAMES[2]], {FIRST: limit, NAMES[2]: ok}), ("use", NAMES[2], 0))
    check("a 401 is passed over", pick(NAMES[:2], {FIRST: invalid, NAMES[1]: ok}), ("use", NAMES[1], 0))
    check("every 401 is invalid, no reset", pick(NAMES[:2], {FIRST: invalid, NAMES[1]: invalid}), ("invalid", "", 0))
    check("an error moves nothing", pick(NAMES[:2], {FIRST: busy}), ("error", FIRST, 0))
    check("no call made goes on with the first", pick(NAMES[:2], {}), ("error", FIRST, 0))
    check("no token is the API key's", pick([], {}), ("none", "", 0))
    check("a skipped token is not called", pick(NAMES[:2], {NAMES[1]: ok}, {FIRST: seven}), ("use", NAMES[1], 0))
    check("the earliest reset", pick(NAMES[:2], {FIRST: limit, NAMES[1]: (limit[0].replace("7am", "6am"), 1)}), ("wait", NAMES[1], now + 3600))
    check("a skip with no reset", parse_skip(f"{FIRST} {NAMES[1]}@{seven} BAD@1", now), {FIRST: now + autopilot().MODEL_RETRY, NAMES[1]: seven})
    check("the API key only on none", (outputs(choose([], {}, None, now), True)["use-api-key"],
                                       outputs(choose([FIRST], {FIRST: limit}, None, now), True)["use-api-key"]), ("true", "false"))
    check("the switch with 20 minutes", (switch(now - 115 * 60, 135, now, 20), switch(now - 116 * 60, 135, now, 20)), ((True, 20), (False, 19)))
    check("the switch's policy number", policy_minutes(), 20)
    lim = limit[0]
    check("after a limit, time left", after(lim, FIRST, now - 60 * 60, 135, 120, now, 20),
          {"limited": "true", "skip": f"{FIRST}@{seven}", "go": "true", "minutes": "60", "short": "false"})
    check("after a limit, too little time", after(lim, FIRST, now - 116 * 60, 135, 120, now, 20)["short"], "true")
    check("after a limit, the job's own margin and what was refused before",
          after(lim, NAMES[1], now - 5 * 60, 30, 25, now, 20, 3, f"{FIRST}@{seven}"),
          {"limited": "true", "skip": f"{FIRST}@{seven} {NAMES[1]}@{seven}", "go": "true", "minutes": "22", "short": "false"})
    check("after anything else, nothing", (after(busy[0], FIRST, now, 135, 120, now, 20), after(ok[0], FIRST, now, 135, 120, now, 20)), ({}, {}))
    check("after the agent's step: more tokens, a passed wait; one, its own reset; no limit, nothing",
          (after_agent(lim, FIRST, "3", now), after_agent(lim, FIRST, "1", now), after_agent(busy[0], FIRST, "3", now)),
          ({"limited": "true", "go": "false", "short": "true"}, {"limited": "true", "go": "false", "short": "false"}, {}))
    print("all tests passed" if not failed else "FAILED")
    return 1 if failed else 0


def main(argv):
    if argv == ["--test"]:
        return self_test()
    if argv[:1] == ["classify"] and len(argv) == 3:
        what, reset = classify(read(argv[1]) or "", argv[2])
        print(what if not reset else f"{what} {reset}")
        return 0
    if argv[:1] == ["choose"]:
        return cli_choose(argv[1:])
    if argv[:1] == ["after"]:
        e = os.environ
        log = read(e.get("LOG", "")) if e.get("LOG") else ""
        got = after_agent(log, e.get("NAME", ""), e.get("LOADED")) if e.get("REPEAT") == "false" else after(
                    log, e.get("NAME", ""), e.get("STARTED") or e.get("DX_STARTED"),
                    e.get("TIMEOUT"), e.get("STEP") or None, None, policy_minutes(), e.get("MARGIN") or None, e.get("SKIPPED", ""))
        lines = "".join(f"{k}={v}\n" for k, v in got.items()) or "go=false\n"
        print(lines, end="")
        if e.get("GITHUB_OUTPUT"):
            with open(e["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
                fh.write(lines)
        if got.get("short") == "true":
            print(f"::notice::{e.get('NAME')} reached its usage limit and the next token does not go on in this job: "
                  "the run ends as a wait that has already passed, and the next sweep continues it (#1400).")
        return 0
    if argv[:1] == ["switch"]:
        a = args_of(argv[1:], set())
        now = int(a["--now"]) if str(a.get("--now", "")).isdigit() else None
        go, left = switch(a.get("--started"), a.get("--timeout"), now, policy_minutes())
        print(f"go={'true' if go else 'false'}\nminutes={left}")
        return 0
    print(__doc__, file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
