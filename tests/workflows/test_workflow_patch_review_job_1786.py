"""#1786 C7: the job that asks the second review about a workflow patch
before its push (autopilot.yml's `workflows-review`) holds the Claude keys,
so it holds no permission or token that may write, runs none of the pull
request's code and checks none out: git alone reads the head, and the model
has the tools that read. The job that pushes keeps the token that may write
workflows and gets no Claude key. Read from the workflow's definition; the
docs and the workflow's header say the same."""
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "workflows"))
import steps  # noqa: E402

TEXT = (ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8")
JOBS = yaml.safe_load(TEXT)["jobs"]
CLAUDE = re.compile(r"secrets\.(CLAUDE_CODE_OAUTH_TOKEN(?:_\d+)?|ANTHROPIC_API_KEY)")


def job():
    assert "workflows-review" in JOBS, "autopilot.yml has no job that asks the second review of a workflow patch"
    return JOBS["workflows-review"]


def uses(j, name):
    return [s for s in j["steps"] if name in str(s.get("uses", ""))]


def test_c7_it_holds_no_permission_or_token_that_may_write():
    j = job()
    assert j["permissions"] == {}
    [mint] = uses(j, "create-github-app-token")
    scopes = {k: v for k, v in mint["with"].items() if k.startswith("permission-")}
    assert scopes == {"permission-contents": "read", "permission-issues": "read", "permission-pull-requests": "read"}
    assert mint["with"]["repositories"] == "${{ github.event.repository.name }}"
    # No other token or key reaches it: the App's to mint that one, Claude's.
    named = set(re.findall(r"secrets\.([A-Z0-9_]+)", json.dumps(j)))
    assert {n for n in named if not CLAUDE.match(f"secrets.{n}")} == {"DILUX_BOT_PRIVATE_KEY"}
    assert [s for s in j["steps"] if "DILUX_BOT_PRIVATE_KEY" in json.dumps(s)] == [mint]
    assert "github.token" not in json.dumps(j) and "secrets.GITHUB_TOKEN" not in json.dumps(j)


def test_c7_it_checks_out_none_of_the_pull_request_s_code_and_runs_none():
    j = job()
    assert uses(j, "actions/checkout") == []
    assert j["runs-on"] == "ubuntu-latest"
    runs = "\n".join(s["run"] for s in j["steps"] if "run" in s)
    # The engine's own scripts, from DiluxOne/.github, and nothing else.
    assert set(re.findall(r"(?:python3|bash) (\S+)", runs)) <= {
        ".dx-central/scripts/autopilot.py", ".dx-central/scripts/config-overlay.sh", ".dx-central/scripts/gh-wait.sh"}
    assert not re.search(r"\b(make|npm|composer|pip|source)\b", runs)
    assert "workflows-check" not in runs and "workflows-push" not in runs
    # Nothing untrusted is expanded in a script.
    assert "${{" not in runs


def test_c7_the_model_only_reads():
    [model] = uses(job(), "claude-code-action")
    args = model["with"]["claude_args"]
    assert '--allowedTools "Read,Glob,Grep"' in args and "--permission-mode dontAsk" in args
    assert re.search(r'--disallowedTools "Bash,Write,Edit', args)
    assert model["with"]["github_token"] == "${{ steps.bot.outputs.token }}"
    # The same pinned action and the model of the head's second review.
    second = steps.workflow("claude-review.yml")["jobs"]["second-review"]
    assert model["uses"] == uses(second, "claude-code-action")[0]["uses"]
    assert "--model ${{ steps.ask.outputs.model }}" in args
    answer = json.loads(re.search(r"--json-schema '(.*)'", args).group(1))
    item = answer["properties"]["files"]["items"]
    assert item["properties"]["asks"]["enum"] == item["properties"]["exposes"]["enum"] == ["yes", "no", "unsure"]
    assert set(item["required"]) == {"path", "asks", "exposes", "why"} and item["additionalProperties"] is False


def test_c7_a_model_is_paid_only_when_the_review_is_asked():
    paid = uses(job(), "claude-code-action") + uses(job(), "actions/claude-token")
    assert len(paid) == 2
    for s in paid:
        assert s["if"].startswith("steps.ask.outputs.ask == 'true'"), s.get("name")


def test_c7_the_job_that_pushes_gets_no_claude_key_and_no_model():
    pushes = json.dumps(JOBS["workflows"])
    assert not CLAUDE.search(pushes) and "claude-code-action" not in pushes and "claude-token" not in pushes
    writers = [n for n, j in JOBS.items() for s in uses(j, "create-github-app-token") if s["with"].get("permission-workflows") == "write"]
    assert writers == ["workflows"]


def test_c7_the_docs_and_the_header_say_so():
    # The header's comments start their lines; a job's are indented.
    header = "\n".join(line for line in TEXT.splitlines() if line.startswith("#"))
    assert "`workflows-review`" in header and "#1786" in header
    for doc in ("docs/agents.md", "docs/model.md", "docs/pull-requests.md"):
        lines = [l for l in re.split(r"\n\s*\n|\n(?=- )", (ROOT / doc).read_text(encoding="utf-8")) if "#1786" in l]
        assert lines, f"{doc} does not name it"
        text = " ".join(" ".join(lines).split())
        assert "second review" in text and "before" in text, doc
