"""#1369, the workflows: a split runs among the family from an accepted issue.

The draft job reads the family and hands the `split` job the family as it
may see it (from a public repository, each private one aliased, with no
section: a step's inputs and environment print in its public log). The
`parts` job reads it again, maps the model's aliases back, and opens the
parts with a token minted for that step alone, scoped to the repositories
the parts open in, with `issues: write` and the `contents: read` a board's
write needs, never beside the model. The sweep orders a split's record.

The draft job's step runs as the runner does (split_fx), the rest through
scripts/split.py's commands and the workflows' YAML."""
import json
import os
import subprocess
import sys

from split_fx import central, family, family_prd
from steps import ROOT, run, step, workflow

SPLIT = ROOT / "scripts" / "split.py"
SPEC = ("\n### Spec: approach\n\nOne date format.\n\n### Spec: files\n\n- scripts/dates.py\n\n"
        "### Spec: tests\n\n- C1 → tests/test_dates.py\n- C2 → tests/test_dates.py\n"
        "\n### Spec: impact\n\nThe dates alone.\n\n### Spec: threats\n\n- None: it reads no input.\n\n"
        "### Spec: architecture\n\nOne script.\n")
FAMILY = {"members": family("o/r", "o/vault", "o/lib", private=("o/vault",)), "tickets": ""}
GH = """case "$*" in
  *"--json comments"*) echo 0 ;;
  *"--json body"*) cat "$FAKE_BODY" ;;
  *"--json title"*) echo "feat: dates" ;;
  *".type.name"*) echo Feature ;;
esac
"""


def draft(tmp_path, read="yes"):
    central(tmp_path)
    (tmp_path / "body.md").write_text(family_prd(2) + SPEC, encoding="utf-8")
    (tmp_path / "temp").mkdir(parents=True, exist_ok=True)
    (tmp_path / "temp" / "family.json").write_text(json.dumps(FAMILY), encoding="utf-8")
    log = tmp_path / "log.jsonl"
    log.write_text("")
    s = step("autopilot.yml", "draft", job="draft")
    return run(s, tmp_path, central=False, stubs={"gh": GH, "git": ""},
               env={"GH_TOKEN": "t", "NUMBER": "7", "LANE": "human-issue", "STARTED": "2026-01-01T00:00:00Z",
                    "DX_BOT_APP": "dilux-bot", "FAKE_LOG": str(log), "FAKE_BODY": str(tmp_path / "body.md"),
                    "FAKE_BOARD": "{}", "RUN_URL": "u", "FAMILY_READ": read})


def split_cmd(cmd, tmp_path, **env):
    full = {**os.environ, "GITHUB_REPOSITORY": "o/r", "NUMBER": "7", **env}
    return subprocess.run([sys.executable, str(SPLIT), cmd], capture_output=True, text=True, env=full, cwd=tmp_path)


def test_an_accepted_issue_of_a_family_goes_to_the_split_with_no_private_name(tmp_path):
    ran = draft(tmp_path)
    assert ran.code == 0, ran.stderr
    assert ran.output.get("split") == "propose", ran.output
    view = json.loads(ran.output["family"])
    assert [m["repo"] for m in view["members"]] == ["o/r", "o/a-private-repository-1", "o/lib"]
    # Neither the private repository's name nor what it offers reaches the
    # output the `split` job's log prints.
    assert "vault" not in ran.output["family"]


def test_a_family_that_could_not_be_read_opens_no_draft_and_splits_nothing(tmp_path):
    ran = draft(tmp_path, read="failed")
    assert ran.code == 0, ran.stderr
    assert "split" not in ran.output
    assert "family could not be read" in ran.output.get("why", "")


def test_the_parts_job_maps_the_aliases_back_and_scopes_its_token_to_them(tmp_path):
    (tmp_path / "family.json").write_text(json.dumps(FAMILY), encoding="utf-8")
    told = {"parts": [{"id": "P1", "repo": "o/a-private-repository-1"}, {"id": "P2", "repo": "o/lib"}, {"id": "P3", "repo": "o/r"}]}
    (tmp_path / "proposal.json").write_text(json.dumps(told), encoding="utf-8")
    got = split_cmd("repos", tmp_path, FAMILY=str(tmp_path / "family.json"), PROPOSAL=str(tmp_path / "proposal.json"))
    assert got.returncode == 0, got.stderr
    # The private part's repository, the public one's, and the record's home.
    assert got.stdout.strip() == ".families,lib,vault"


def test_a_family_changed_since_the_proposal_opens_nothing(tmp_path):
    (tmp_path / "family.json").write_text(json.dumps(FAMILY), encoding="utf-8")
    (tmp_path / "proposal.json").write_text("{}", encoding="utf-8")
    (tmp_path / "body.md").write_text(family_prd(2), encoding="utf-8")
    got = split_cmd("open", tmp_path, FAMILY=str(tmp_path / "family.json"), PROPOSAL=str(tmp_path / "proposal.json"),
                    BODY=str(tmp_path / "body.md"), FAMILY_SHA="another", PATH=str(tmp_path))
    # 2: nothing written; the next start proposes again.
    assert got.returncode == 2 and "family changed" in got.stderr, (got.returncode, got.stderr)


def token(job, sid, wf="autopilot.yml"):
    return step(wf, sid, job=job)["with"]


def test_the_parts_token_is_minted_for_the_opening_alone_scoped_and_minimal():
    wf = workflow("autopilot.yml")
    w = token("parts", "famparts")
    perms = {k: v for k, v in w.items() if k.startswith("permission-")}
    assert perms == {"permission-contents": "read", "permission-issues": "write"}
    assert w["repositories"] == "${{ steps.famrepos.outputs.names }}"
    used = [s for s in wf["jobs"]["parts"]["steps"] if "steps.famparts.outputs.token" in json.dumps(s.get("env") or {})]
    assert [s["name"] for s in used] == ["The parts opened, or the issue coded whole"]
    # The names are masked before the token names them: families.py names
    # runs in an earlier step of the same job.
    names = [s.get("id") for s in wf["jobs"]["parts"]["steps"]]
    assert names.index("famrepos") < names.index("famparts")
    assert "families.py names" in step("autopilot.yml", "famrepos", job="parts")["run"]
    # No model in the job that holds it (#287).
    assert not any("claude-code-action" in str(s.get("uses")) for s in wf["jobs"]["parts"]["steps"])


def test_the_model_gets_the_family_as_data_and_holds_no_key():
    wf = workflow("autopilot.yml")
    job = wf["jobs"]["split"]
    assert not any("create-github-app-token" in str(s.get("uses")) for s in job["steps"])
    assert step("autopilot.yml", "inputs", job="split")["env"].get("FAMILY_VIEW") == "${{ needs.draft.outputs.family }}"
    w = token("draft", "famcode")
    assert {k: v for k, v in w.items() if k.startswith("permission-")} == {"permission-contents": "read"}


def test_the_sweep_orders_a_splits_record_with_the_familys_token():
    s = step("autopilot-sweep.yml", "Order a split's record (#1369)", job="sweep")
    assert s["env"]["GH_TOKEN"] == "${{ steps.famsweep.outputs.token }}" and "split.py end" in s["run"]
    w = token("sweep", "famsweep", "autopilot-sweep.yml")
    assert w["repositories"] == "${{ steps.famnames.outputs.names }}"
    assert "among its family" in step("autopilot-sweep.yml", "list", job="repos")["run"]
