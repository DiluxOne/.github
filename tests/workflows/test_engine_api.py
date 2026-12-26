"""The engine's public surface against its last release (#1732): what a
caller uses (reusable workflows, composite actions, their inputs, outputs,
secrets and the permissions they ask of the calling job) is compared with the
highest vX.Y.Z tag, and a change that breaks a caller fails the check unless
the pull request is marked as breaking."""
import os
import subprocess
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/engine-api.py"

TRIAGE = """\
on:
  workflow_call:
    inputs:
      central-ref:
        type: string
        required: false
        default: main
      mode:
        type: string
        required: false
    outputs:
      verdict:
        value: ${{ jobs.run.outputs.verdict }}
    secrets:
      app-key:
        required: true
      extra:
        required: false
permissions:
  contents: read
jobs:
  run:
    runs-on: ubuntu-latest
    permissions:
      issues: write
      contents: read
    steps:
      - run: echo hi
"""

GONE = """\
on:
  workflow_call: {}
permissions: {}
jobs:
  run:
    runs-on: ubuntu-latest
    steps:
      - run: echo hi
"""

ACTION = """\
name: Token
inputs:
  key:
    required: false
outputs:
  token:
    value: x
runs:
  using: composite
  steps:
    - run: echo
      shell: bash
"""

NOT_REUSABLE = """\
on: pull_request
permissions:
  contents: read
jobs:
  run:
    runs-on: ubuntu-latest
    steps:
      - run: echo hi
"""


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


def write(repo, files):
    for rel, text in files.items():
        path = repo / rel
        if text is None:
            if path.exists():
                path.unlink()
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text), encoding="utf-8")


BASE = {
    ".github/workflows/issue-triage.yml": TRIAGE,
    ".github/workflows/gone.yml": GONE,
    ".github/workflows/pull-request.yml": NOT_REUSABLE,
    ".github/actions/claude-token/action.yml": ACTION,
}


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "engine"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.email", "t@example.com")
    git(r, "config", "user.name", "t")
    write(r, BASE)
    git(r, "add", "-A")
    git(r, "commit", "-qm", "base")
    git(r, "tag", "v1.4.0")
    # An older tag the check must not pick.
    git(r, "tag", "v1.3.9")
    return r


def check(repo, title="feat: something", labels="[]", *extra):
    env = dict(os.environ, TITLE=title, LABELS=labels)
    env.pop("GITHUB_STEP_SUMMARY", None)
    return subprocess.run(["python3", str(SCRIPT), "check", "--root", str(repo), *extra], env=env, capture_output=True, text=True)


def test_c1_each_breaking_change_fails_the_check_and_says_what_a_caller_does(repo):
    triage = TRIAGE.replace("""\
      mode:
        type: string
        required: false
""", """\
      mode:
        type: string
        required: true
      model:
        type: string
        required: true
""").replace("""\
    outputs:
      verdict:
        value: ${{ jobs.run.outputs.verdict }}
""", "").replace("""\
      extra:
        required: false
""", """\
      extra:
        required: true
""").replace("""\
      issues: write
      contents: read
""", """\
      issues: write
      contents: read
      pull-requests: read
""")
    action = ACTION.replace("""\
inputs:
  key:
    required: false
""", "inputs: {}\n")
    write(repo, {".github/workflows/issue-triage.yml": triage, ".github/workflows/gone.yml": None,
                 ".github/actions/claude-token/action.yml": action})
    out = check(repo)
    assert out.returncode == 1, out.stdout + out.stderr
    said = out.stdout
    assert "v1.4.0" in said
    for needle in (
        "gone.yml",                       # a workflow removed or renamed
        "`mode`",                         # an input that becomes required
        "`model`",                        # a new required input with no default
        "`verdict`",                      # an output removed
        "`extra`",                        # a secret that becomes required
        "`pull-requests: read`",          # a permission it did not ask for
        "claude-token",                   # an action's input removed
        "`key`",
    ):
        assert needle in said, f"{needle} not named in:\n{said}"
    assert "add it to the `permissions:` of the job that calls it" in said
    assert "pass `model`" in said
    assert "stop reading" in said and "stop passing `key`" in said


def test_c1_a_removed_secret_or_input_and_a_higher_permission_level_break(repo):
    triage = TRIAGE.replace("""\
      app-key:
        required: true
""", "").replace("""\
      central-ref:
        type: string
        required: false
        default: main
""", "").replace("      issues: write\n      contents: read\n", "      issues: write\n      contents: write\n")
    write(repo, {".github/workflows/issue-triage.yml": triage})
    out = check(repo)
    assert out.returncode == 1, out.stdout + out.stderr
    assert "`app-key`" in out.stdout and "`central-ref`" in out.stdout
    assert "`contents: write`" in out.stdout


def test_c1_a_whole_action_removed_breaks(repo):
    write(repo, {".github/actions/claude-token/action.yml": None})
    out = check(repo)
    assert out.returncode == 1
    assert "claude-token" in out.stdout


def test_c1_a_repository_with_no_release_tag_fails_rather_than_compare_with_nothing(tmp_path):
    r = tmp_path / "bare"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.email", "t@example.com")
    git(r, "config", "user.name", "t")
    write(r, BASE)
    git(r, "add", "-A")
    git(r, "commit", "-qm", "base")
    out = check(r)
    assert out.returncode == 1
    assert "vX.Y.Z" in out.stdout + out.stderr


def test_c1_the_script_carries_its_self_test_run_by_the_scripts_job():
    assert subprocess.run(["python3", str(SCRIPT), "--test"], capture_output=True, text=True).returncode == 0
    assert "python3 scripts/engine-api.py --test" in (ROOT / ".github/workflows/pull-request.yml").read_text(encoding="utf-8")


def test_c1_the_check_runs_on_the_engines_pull_requests_with_the_tags_and_untrusted_text_in_env():
    import yaml
    wf = yaml.safe_load((ROOT / ".github/workflows/engine-api.yml").read_text(encoding="utf-8"))
    on = wf.get(True, wf.get("on"))
    assert set(on["pull_request"]["types"]) >= {"opened", "synchronize", "reopened"}
    assert "pull_request_target" not in on
    assert wf["permissions"] == {"contents": "read"}
    job = next(iter(wf["jobs"].values()))
    checkout = next(s for s in job["steps"] if str(s.get("uses", "")).startswith("actions/checkout@"))
    assert checkout["with"]["fetch-depth"] == 0
    run = next(s for s in job["steps"] if "engine-api.py check" in str(s.get("run", "")))
    assert run["env"]["TITLE"] == "${{ github.event.pull_request.title }}"
    assert "github.event.pull_request.labels" in run["env"]["LABELS"]
    assert "${{" not in run["run"]
    # Its own changes alone: the base is the merge commit's first parent.
    assert "--pr-base HEAD^1" in run["run"]


def test_c1_a_label_or_an_edit_starts_no_run_of_the_check():
    """#1740: a run started by a label or an edit supersedes the check suite
    the published review went in, and GitHub stops counting it: the pull
    request stays blocked with every check green."""
    import yaml
    wf = yaml.safe_load((ROOT / ".github/workflows/engine-api.yml").read_text(encoding="utf-8"))
    on = wf.get(True, wf.get("on"))
    types = set(on["pull_request"]["types"])
    assert not types & {"labeled", "unlabeled", "edited"}, sorted(types)
    assert types == {"opened", "synchronize", "reopened"}


def _merged_breaking(repo):
    """Main after a pull request marked `!` removed gone.yml, merged after
    the release: the pull request's base already differs from the tag."""
    write(repo, {".github/workflows/gone.yml": None})
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "feat!: drop gone.yml")
    return git(repo, "rev-parse", "HEAD").strip()


def test_c1_a_breaking_change_already_on_main_fails_no_later_unrelated_pull_request(repo):
    base = _merged_breaking(repo)
    write(repo, {"README.md": "an unrelated change\n"})
    out = check(repo, "docs: readme", '["type:docs"]', "--pr-base", base)
    assert out.returncode == 0, out.stdout + out.stderr
    # Still said, against the release: the next version is a major.
    assert "gone.yml" in out.stdout
    assert "already on main" in out.stdout


def test_c1_a_new_breaking_change_on_a_base_that_differs_from_the_tag_still_fails(repo):
    base = _merged_breaking(repo)
    write(repo, {".github/actions/claude-token/action.yml": None})
    out = check(repo, "feat: drop the action", '["type:feat"]', "--pr-base", base)
    assert out.returncode == 1
    assert "claude-token" in out.stdout


def test_c1_taking_back_what_main_added_since_the_release_breaks_no_pinned_caller(repo):
    write(repo, {".github/workflows/new.yml": GONE})
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "feat: new.yml")
    base = git(repo, "rev-parse", "HEAD").strip()
    write(repo, {".github/workflows/new.yml": None})
    assert check(repo, "fix: drop new.yml", '["type:fix"]', "--pr-base", base).returncode == 0


def test_c1_a_base_that_cannot_be_read_fails_rather_than_pass_for_empty(repo):
    out = check(repo, "feat: x", "[]", "--pr-base", "refs/no/such/ref")
    assert out.returncode == 1
    assert "Could not read" in out.stdout


def _break(repo):
    write(repo, {".github/workflows/gone.yml": None})


@pytest.mark.parametrize("title,labels", [
    ("feat!: drop gone.yml", "[]"),
    ("refactor(engine)!: drop gone.yml", '["risk:low"]'),
    ("feat: drop gone.yml", '["type:breaking", "risk:high"]'),
    ("feat: drop gone.yml", "type:breaking"),
])
def test_c2_the_same_change_marked_as_breaking_passes_and_says_major(repo, title, labels):
    _break(repo)
    out = check(repo, title, labels)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "gone.yml" in out.stdout
    assert "the next version is a major" in out.stdout


def test_c2_a_bang_after_the_colon_is_not_a_mark(repo):
    _break(repo)
    assert check(repo, "feat: drop it!", '["type:feat"]').returncode == 1


def test_c2_type_breaking_makes_the_next_version_a_major():
    import importlib.util
    spec = importlib.util.spec_from_file_location("next_version", ROOT / "scripts/next-version.py")
    nv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(nv)
    assert nv.decide((7, 58, 0), [(1, ["type:breaking"]), (2, ["type:feat"])], 2)["next"] == "8.0.0"


def test_c3_only_additions_pass_and_are_listed_as_additions(repo):
    triage = TRIAGE.replace("""\
      mode:
        type: string
        required: false
""", """\
      mode:
        type: string
        required: false
      fresh:
        type: boolean
        required: false
      with-default:
        type: string
        required: true
        default: x
""").replace("""\
    outputs:
      verdict:
        value: ${{ jobs.run.outputs.verdict }}
""", """\
    outputs:
      verdict:
        value: ${{ jobs.run.outputs.verdict }}
      reason:
        value: ${{ jobs.run.outputs.reason }}
""").replace("""\
      extra:
        required: false
""", """\
      extra:
        required: false
      token-2:
        required: false
""").replace("      issues: write\n      contents: read\n", "      issues: write\n")
    write(repo, {".github/workflows/issue-triage.yml": triage, ".github/workflows/new-flow.yml": GONE,
                 ".github/actions/claude-token/action.yml": ACTION.replace("  key:\n    required: false\n", "  key:\n    required: false\n  more:\n    required: false\n"),
                 ".github/actions/new-one/action.yml": ACTION})
    out = check(repo, "feat: more", '["type:feat"]')
    assert out.returncode == 0, out.stdout + out.stderr
    for needle in ("`fresh`", "`with-default`", "`reason`", "`token-2`", "`new-flow.yml`", "`new-one`", "`more`"):
        assert needle in out.stdout, f"{needle} not listed in:\n{out.stdout}"
    assert "breaking:" not in out.stdout
    assert "No change breaks a caller." in out.stdout


def test_c3_no_change_passes(repo):
    out = check(repo, "fix: nothing a caller sees", '["type:fix"]')
    assert out.returncode == 0, out.stdout + out.stderr
    assert "nothing a caller uses changed" in out.stdout


def test_c3_a_workflow_that_is_not_reusable_is_not_surface(repo):
    write(repo, {".github/workflows/pull-request.yml": None, ".github/workflows/other.yml": NOT_REUSABLE})
    assert check(repo).returncode == 0


# #1740: a label or an edit starts no run, so a mark put after the check
# failed is read on the next push (the event payload, no new permission).
def test_1740_c2_marked_passes_and_unmarked_says_how_to_mark_and_run_again(repo):
    _break(repo)
    assert check(repo, "feat!: drop gone.yml").returncode == 0
    assert check(repo, "feat: drop gone.yml", '["type:breaking"]').returncode == 0
    out = check(repo, "feat: drop gone.yml", '["type:feat"]')
    assert out.returncode == 1, out.stdout + out.stderr
    said = out.stdout
    assert "put `!` before the `:` of its title" in said
    # How the check runs again: a label or an edit does not start it.
    assert "A label or an edit does not run it again" in said
    assert "push a commit (an empty one will do)" in said
    assert "the autopilot's next push" in said


def test_1740_c2_the_mark_comes_from_the_event_payload_with_no_new_permission():
    import yaml
    doc = yaml.safe_load((ROOT / ".github/workflows/engine-api.yml").read_text())
    job = doc["jobs"]["check"]
    assert doc["permissions"] == {"contents": "read"}
    assert job["permissions"] == {"contents": "read"}
    step = next(s for s in job["steps"] if "TITLE" in (s.get("env") or {}))
    assert step["env"]["TITLE"] == "${{ github.event.pull_request.title }}"
    assert "github.event.pull_request.labels" in step["env"]["LABELS"]
