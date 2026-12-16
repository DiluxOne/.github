"""A new release of a pinned tool reaches tools/versions.yml through one pull
request that bumps it there and nothing else, opened by dilux-bot so every
check runs on it (#1068 C2, the Spec's option A: tool-bumps.yml and
scripts/tool-bumps.py)."""
import base64
import contextlib
import hashlib
import importlib.util
import io
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "tool-bumps.py"
WORKFLOW = ROOT / ".github" / "workflows" / "tool-bumps.yml"
VERSIONS = ROOT / "tools" / "versions.yml"


def load():
    assert SCRIPT.exists() and VERSIONS.exists(), "no scripts/tool-bumps.py and tools/versions.yml"
    spec = importlib.util.spec_from_file_location("tool_bumps_c2", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_a_new_release_opens_one_pull_request_that_changes_the_file_alone():
    bumps = load()
    text = VERSIONS.read_text(encoding="utf-8")
    current = bumps.parse(text)["wp-cli"]["version"]
    major = int(re.match(r"\d+", current).group()) + 1
    new_version = f"{major}.0.0"
    plan = bumps.plan(text, lambda releases: new_version if releases == "wp-cli/wp-cli" else None, lambda url: b"the new phar")
    assert [(p["tool"], p["to"], p["sha512"]) for p in plan] == [("wp-cli", new_version, hashlib.sha512(b"the new phar").hexdigest())]
    calls = []

    def gh(*args, input_text=None):
        calls.append((args, input_text))
        if args[1].endswith("git/ref/heads/main"):
            return json.dumps({"object": {"sha": "f" * 40}})
        if "pulls?state=open" in args[1]:
            return "[]"
        if args[0] == "api" and len(args) == 2 and "/contents/" in args[1]:
            return json.dumps({"sha": "blob", "content": base64.b64encode(text.encode()).decode()})
        if args[0] == "pr":
            return "https://github.com/DiluxOne/.github/pull/1\n"
        return "{}"

    with contextlib.redirect_stdout(io.StringIO()):
        opened = bumps.open_bumps("DiluxOne/.github", plan, run=gh)
    assert opened == ["https://github.com/DiluxOne/.github/pull/1"]
    writes = [(a, json.loads(i)) for a, i in calls if a[:3] == ("api", "-X", "PUT")]
    # One commit, to tools/versions.yml alone, on the bump's branch.
    assert [a[3] for a, _ in writes] == ["repos/DiluxOne/.github/contents/tools/versions.yml"]
    written = base64.b64decode(writes[0][1]["content"]).decode()
    before, after = text.split("\n"), written.split("\n")
    assert len(before) == len(after)
    changed = [(a, b) for a, b in zip(before, after) if a != b]
    assert [re.match(r"\s*(\w+):", b).group(1) for _, b in changed] == ["version", "sha512"]
    assert bumps.parse(written)["wp-cli"]["version"] == new_version
    pr = next(a for a, _ in calls if a[0] == "pr")
    assert pr[pr.index("--title") + 1] == f"build(deps): bump wp-cli to {new_version}"


def test_a_branch_left_behind_is_reset_and_one_failure_spares_the_others():
    """A branch left by a closed bump, or by a run that stopped half way, is
    reset to main; one bump that fails is a warning, the next still opens."""
    bumps = load()
    items = [{"tool": "wp-cli", "from": "1.0.0", "to": "9.0.0", "url": "https://x/9.0.0", "sha512": "a" * 128},
             {"tool": "other", "from": "1.0.0", "to": "2.0.0", "url": "https://x/2.0.0", "sha512": "b" * 128}]
    text = VERSIONS.read_text(encoding="utf-8") + "other:\n  version: 1.0.0\n  url: https://x/{version}\n  sha512: " + "c" * 128 + "\n"
    calls = []

    def gh(*args, input_text=None):
        calls.append(args)
        if args[1].endswith("git/ref/heads/main"):
            return json.dumps({"object": {"sha": "f" * 40}})
        if "pulls?state=open" in args[1]:
            return "[]"
        if args[0] == "api" and len(args) == 2 and "/contents/" in args[1]:
            return json.dumps({"sha": "blob", "content": base64.b64encode(text.encode()).decode()})
        if args[:3] == ("api", "-X", "POST") and args[3].endswith("git/refs"):
            raise RuntimeError("gh: Reference already exists (HTTP 422)")
        if args[0] == "pr" and "build/bump-wp-cli-9.0.0" in args:
            raise RuntimeError("gh: GraphQL: something went wrong")
        if args[0] == "pr":
            return "https://github.com/DiluxOne/.github/pull/2\n"
        return "{}"

    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        opened = bumps.open_bumps("DiluxOne/.github", items, run=gh)
    resets = [a for a in calls if a[:3] == ("api", "-X", "PATCH")]
    assert [a[3] for a in resets] == ["repos/DiluxOne/.github/git/refs/heads/build/bump-wp-cli-9.0.0",
                                      "repos/DiluxOne/.github/git/refs/heads/build/bump-other-2.0.0"]
    assert all(f"sha={'f' * 40}" in a and "force=true" in a for a in resets)
    assert opened == ["https://github.com/DiluxOne/.github/pull/2"]
    assert "::warning::build/bump-wp-cli-9.0.0" in out.getvalue()


def test_a_current_tool_opens_nothing():
    bumps = load()
    text = VERSIONS.read_text(encoding="utf-8")
    current = bumps.parse(text)["wp-cli"]["version"]
    assert bumps.plan(text, lambda releases: current, None) == []


def test_the_bot_runs_it_daily_with_its_own_token():
    assert WORKFLOW.exists(), "no tool-bumps.yml"
    flow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    on = flow.get(True) or flow.get("on") or {}
    assert [c["cron"].split()[2:] for c in on.get("schedule") or []] == [["*", "*", "*"]]
    job = flow["jobs"]["bump"]
    token = next(s for s in job["steps"] if "create-github-app-token" in str(s.get("uses")))
    assert token["with"]["permission-contents"] == "write" and token["with"]["permission-pull-requests"] == "write"
    runs = " ".join(str(s.get("run") or "") for s in job["steps"])
    assert "tool-bumps.py plan" in runs and "tool-bumps.py open" in runs
    assert all(s["env"]["GH_TOKEN"] == "${{ steps.bot.outputs.token }}" for s in job["steps"] if "tool-bumps.py" in str(s.get("run")))
