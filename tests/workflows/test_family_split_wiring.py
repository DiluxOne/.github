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


def draft(tmp_path, read="yes", body=None, gh=GH):
    central(tmp_path)
    (tmp_path / "body.md").write_text((body or family_prd(2)) + SPEC, encoding="utf-8")
    (tmp_path / "temp").mkdir(parents=True, exist_ok=True)
    (tmp_path / "temp" / "family.json").write_text(json.dumps(FAMILY), encoding="utf-8")
    log = tmp_path / "log.jsonl"
    log.write_text("")
    s = step("autopilot.yml", "draft", job="draft")
    return run(s, tmp_path, central=False, stubs={"gh": gh, "git": ""},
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


def test_a_part_a_person_accepted_goes_to_no_split_by_its_body_or_its_parent_link(tmp_path):
    # Review of #1700: the human lane gives no parent; the part's body,
    # else its parent link, says it is one, and it is never split again.
    import importlib.util
    spec = importlib.util.spec_from_file_location("split_wiring", SPLIT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    from split_fx import offer_and_use
    part = mod.part_body(family_prd(2), offer_and_use(lib="o/lib", app="o/r"), "P2", "o/r#3", (), "o/r")
    ran = draft(tmp_path / "body", body=part)
    assert ran.code == 0, ran.stderr
    assert ran.output.get("split") != "propose", ran.output
    linked = GH.replace("esac", '  *"parent_issue_url"*) echo https://api.github.com/repos/o/r/issues/3 ;;\nesac')
    ran = draft(tmp_path / "link", gh=linked)
    assert ran.code == 0, ran.stderr
    assert ran.output.get("split") != "propose", ran.output
    # With no parent, the same PRD goes to the split (the stand-in works).
    ran = draft(tmp_path / "none")
    assert ran.output.get("split") == "propose", ran.output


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


NO_HASH = "no view or no hash"
ACROSS = {"parts": [{"id": "P1", "repo": "o/lib"}, {"id": "P2", "repo": "o/r"}]}
WITHIN = {"parts": [{"id": "P1", "repo": "o/r"}, {"id": "P2"}]}


def open_with(tmp_path, proposal, **env):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "family.json").write_text(json.dumps(FAMILY), encoding="utf-8")
    (tmp_path / "proposal.json").write_text(json.dumps(proposal), encoding="utf-8")
    (tmp_path / "body.md").write_text(family_prd(2), encoding="utf-8")
    return split_cmd("open", tmp_path, FAMILY=str(tmp_path / "family.json"), PROPOSAL=str(tmp_path / "proposal.json"),
                     BODY=str(tmp_path / "body.md"), PATH=str(tmp_path), **env)


def test_a_split_across_the_family_with_no_hash_opens_nothing(tmp_path):
    # Review of #1700 at 7dbb913: an empty family view skipped the check
    # that the family did not change; across the family it fails closed,
    # before anything is read or opened (no gh on PATH: none is called).
    got = open_with(tmp_path, ACROSS)
    assert got.returncode == 2 and NO_HASH in got.stderr, (got.returncode, got.stderr)
    got = open_with(tmp_path / "empty", ACROSS, FAMILY_SHA="")
    assert got.returncode == 2 and NO_HASH in got.stderr, (got.returncode, got.stderr)
    # An alias the model saw counts as another repository too.
    aliased = {"parts": [{"id": "P1", "repo": "o/a-private-repository-1"}, {"id": "P2", "repo": "o/r"}]}
    got = open_with(tmp_path / "alias", aliased)
    assert got.returncode == 2 and NO_HASH in got.stderr, (got.returncode, got.stderr)


def test_a_split_within_one_repository_with_no_hash_goes_on(tmp_path):
    # It goes past the check, to the board's read (no gh here: exit 2 on
    # that read, never on the family's hash).
    got = open_with(tmp_path, WITHIN)
    assert NO_HASH not in got.stderr, got.stderr
    assert "could not all be opened" in got.stderr, got.stderr


def parts_step(tmp_path, view, proposal):
    (tmp_path / "temp").mkdir(parents=True, exist_ok=True)
    (tmp_path / "temp" / "family.json").write_text(json.dumps(FAMILY), encoding="utf-8")
    gh = 'case "$*" in *"/issues/"*) echo "body" ;; *) exit 1 ;; esac\n'
    s = step("autopilot.yml", "The parts opened, or the issue coded whole", job="parts")
    return run(s, tmp_path, stubs={"gh": gh},
               env={"GH_TOKEN": "t", "SWEEP_TOKEN": "", "NUMBER": "7", "PROPOSAL_JSON": json.dumps(proposal), "WHY3": "",
                    "LOST": "", "RATE_LIMITED": "", "SPLIT_RESULT": "success", "SPLIT": "propose", "WORKFLOW_REF": "w",
                    "FAMILY_READ": "yes", "FAMILY_VIEW": view, "CANDIDATES": "", "PARTS_TOKEN": "p"})


def test_the_parts_job_with_an_empty_family_view_fails_closed_across_the_family(tmp_path):
    # The job as the runner runs it: no view, or a view with no hash, and
    # a split across the family: nothing opens, and the job says why.
    for name, view in (("none", ""), ("nohash", json.dumps({"members": []})), ("bad", "not json")):
        ran = parts_step(tmp_path / name, view, ACROSS)
        assert ran.code == 1, (name, ran.stdout, ran.stderr)
        assert NO_HASH in ran.stderr, (name, ran.stderr)
        assert not any(c[:2] == ["issue", "create"] for c in ran.of("gh")), name
    # Within one repository it goes on past the check, as before.
    ran = parts_step(tmp_path / "within", "", WITHIN)
    assert NO_HASH not in ran.stderr, ran.stderr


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
    assert names.index("famhome") < names.index("famrecord") < names.index("famrepos") < names.index("famparts")
    assert "families.py names" in step("autopilot.yml", "famhome", job="parts")["run"]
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


# A search that answers as GitHub's would: the bot's record in o/tickets,
# and an issue with the same title someone else opened in o/other, which
# only a search without the bot's author filter returns.
FAKE_SEARCH = """case "$*" in
  *"among its family"*)
    case "$*" in *"--author app/dilux-bot "*) ;; *"--author"*) exit 0 ;; *) echo o/other ;; esac
    echo o/tickets ;;
esac
"""


def test_the_sweep_lists_only_the_repositories_of_records_the_bot_opened(tmp_path):
    # Merge verdict of #1700: an issue anyone opens with the record's
    # title must add no repository to the sweep.
    ran = run(step("autopilot-sweep.yml", "list", job="repos"), tmp_path, central=False, stubs={"gh": FAKE_SEARCH},
              files={".dx-central/scripts/autopilot.py": ""},
              env={"GH_TOKEN": "t", "REPO": "", "OWNER": "o", "DX_BOT_APP": "dilux-bot"})
    assert ran.code == 0, ran.stderr
    assert json.loads(ran.output["list"]) == ["o/tickets"], ran.output
    # With no bot configured, no record's repository is listed.
    ran = run(step("autopilot-sweep.yml", "list", job="repos"), tmp_path / "nobot", central=False, stubs={"gh": FAKE_SEARCH},
              files={".dx-central/scripts/autopilot.py": ""},
              env={"GH_TOKEN": "t", "REPO": "", "OWNER": "o", "DX_BOT_APP": ""})
    assert ran.code == 0, ran.stderr
    assert json.loads(ran.output["list"]) == [], ran.output


MARK = "<!-- dx-split-record origin=o/web#7 acceptor=ann -->"
RECORDS = [{"number": 3, "author": None, "body": MARK},
           {"number": 4, "author": {"login": "mallory"}, "body": MARK},
           {"number": 5, "author": {"login": "app/dilux-bot"}, "body": MARK}]


def test_the_sweep_reads_the_bots_records_and_an_issue_with_no_author_is_not_its(tmp_path):
    # Review of #1700: a deleted account's issue (its author null) must
    # not make the step fail; it is not the bot's, and neither is one
    # someone else opened.
    (tmp_path / "records.json").write_text(json.dumps(RECORDS), encoding="utf-8")
    gh = f'case "$*" in *"issue list"*) cat {str(tmp_path / "records.json")!r} ;; esac\n'
    ran = run(step("autopilot-sweep.yml", "famwhere", job="sweep"), tmp_path, central=False, stubs={"gh": gh},
              files={".dx-central/scripts/split.py": "def model_view(doc, own):\n    pass\n",
                     ".dx-central/scripts/families.py": "print('no')\n"},
              env={"GH_TOKEN": "t", "REPO": "o/tickets", "DX_BOT_APP": "dilux-bot"})
    assert ran.code == 0, ran.stderr
    assert (ran.temp / "records.txt").read_text() == "5 o/web\n"
    assert ran.output.get("read") == "yes"


def famwhere(tmp_path, records, bot):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "records.json").write_text(json.dumps(records), encoding="utf-8")
    gh = f'case "$*" in *"issue list"*) cat {str(tmp_path / "records.json")!r} ;; esac\n'
    return run(step("autopilot-sweep.yml", "famwhere", job="sweep"), tmp_path, central=False, stubs={"gh": gh},
               files={".dx-central/scripts/split.py": "def model_view(doc, own):\n    pass\n",
                      ".dx-central/scripts/families.py": "print('no')\n"},
               env={"GH_TOKEN": "t", "REPO": "o/tickets", "DX_BOT_APP": bot})


def test_with_no_app_name_no_record_is_the_bots_and_it_says_so(tmp_path):
    # Review of #1700 at d04365da: with DX_BOT_APP empty, an issue whose
    # author is null was taken as the bot's.
    ran = famwhere(tmp_path, RECORDS, "")
    assert ran.code == 0, ran.stderr
    assert (ran.temp / "records.txt").read_text() == ""
    assert "read" not in ran.output
    assert "::warning::" in ran.stdout and "DX_BOT_APP" in ran.stdout


def test_the_sweep_takes_the_marker_only_at_the_start_of_the_body(tmp_path):
    # Review of #1700 at 7dbb913: a part the bot opened carries a person's
    # Problem section, which may hold the marker after other text; it is
    # no record. A real record, its marker first, still is.
    records = [{"number": 6, "author": {"login": "app/dilux-bot"}, "body": "### Problem\n\nDates.\n" + MARK},
               {"number": 7, "author": {"login": "app/dilux-bot"}, "body": " " + MARK},
               {"number": 5, "author": {"login": "app/dilux-bot"}, "body": MARK + "\nThe record of o/web#7's split."}]
    ran = famwhere(tmp_path, records, "dilux-bot")
    assert ran.code == 0, ran.stderr
    assert (ran.temp / "records.txt").read_text() == "5 o/web\n"


def test_a_full_page_of_records_says_there_may_be_more(tmp_path):
    # Review of #1700 at d04365da: the list is cut at 100 with no sign.
    full = [{"number": n, "author": {"login": "app/dilux-bot"}, "body": MARK} for n in range(1, 101)]
    ran = famwhere(tmp_path, full, "dilux-bot")
    assert ran.code == 0, ran.stderr
    assert "::warning::" in ran.stdout and "100" in ran.stdout
    ran = famwhere(tmp_path / "fewer", full[:99], "dilux-bot")
    assert ran.code == 0, ran.stderr
    assert "::warning::" not in ran.stdout


FAKE_FAMILIES = """import importlib.util, json, os, sys
spec = importlib.util.spec_from_file_location("families_real", {real!r})
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
doc = json.loads(os.environ["FAKE_FAMILY"])
mod.members = lambda *a, **k: (True, doc)
sys.exit(mod.main(sys.argv[1:]))
"""


def names_step(tmp_path, own_private):
    """The draft job's read of the family's names, as the runner runs it,
    the real families.py with its GitHub read stood in."""
    scripts = tmp_path / "work" / ".dx-central" / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    (scripts / "families.py").write_text(FAKE_FAMILIES.format(real=str(ROOT / "scripts" / "families.py")), encoding="utf-8")
    doc = {"members": family("o/r", "o/vault", "o/lib", private=("o/vault",) + (("o/r",) if own_private else ())), "tickets": ""}
    return run(step("autopilot.yml", "famnames", job="draft"), tmp_path, central=False, env={"FAKE_FAMILY": json.dumps(doc)})


def test_the_draft_job_masks_nothing_so_what_it_hands_on_is_never_dropped(tmp_path):
    # Review of #1700: GitHub drops a job output that holds a masked
    # value; the draft job hands on the PRD and the family's view, so it
    # masks nothing, and its log names no private repository: from a
    # public repository its token reads the public ones alone.
    ran = names_step(tmp_path / "public", own_private=False)
    assert ran.code == 0, ran.stderr
    assert "add-mask" not in ran.stdout and "vault" not in ran.stdout
    assert ran.output == {"names": "r,lib"}
    # From a private repository, whose log is private, every one.
    ran = names_step(tmp_path / "private", own_private=True)
    assert ran.code == 0 and ran.output == {"names": "r,vault,lib"}, (ran.stderr, ran.output)
    # The sections read are those of the repositories its token covers.
    assert '--sections-of "$NAMES"' in step("autopilot.yml", "family", job="draft")["run"]
    assert step("autopilot.yml", "famcode", job="draft")["with"]["repositories"] == "${{ steps.famnames.outputs.names }}"


SCOPED_FAMILIES = """import importlib.util, sys
spec = importlib.util.spec_from_file_location("families_real", {real!r})
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
# The contents token is scoped to the public names: a private member's
# metadata answers 404, and the AGENTS.md of the public ones is read.
mod.members = lambda *a, **k: (False, {{}})
mod.get_file = lambda token, repo, path, **k: ("failed", "") if repo == "o/vault" else ("found", "## Repo family\\nOffers dates.\\n")
sys.exit(mod.main(sys.argv[1:]))
"""


def test_the_family_read_of_a_public_repository_with_a_private_member_holds(tmp_path):
    # Review of #1700: the draft job's contents token is scoped to the
    # public names, so it cannot read a private member's metadata. The
    # visibility is the one the metadata token read (famnames), and that
    # token reads the public members' AGENTS.md alone.
    assert names_step(tmp_path, own_private=False).output == {"names": "r,lib"}
    scripts = tmp_path / "work" / ".dx-central" / "scripts"
    (scripts / "families.py").write_text(SCOPED_FAMILIES.format(real=str(ROOT / "scripts" / "families.py")), encoding="utf-8")
    ran = run(step("autopilot.yml", "family", job="draft"), tmp_path, central=False,
              env={"SECTION": "yes", "READ": "", "NAMES": "r,lib", "REPOS_TOKEN": "t", "FAMILIES_TOKEN": "t", "OWNER": "o"})
    assert ran.code == 0 and ran.output == {"read": "yes"}, (ran.stderr, ran.output)
    got = json.loads((tmp_path / "temp" / "family.json").read_text(encoding="utf-8"))
    assert [(m["repo"], m["private"], m["section"]) for m in got["members"]] == [
        ("o/r", False, "Offers dates."), ("o/vault", True, ""), ("o/lib", False, "Offers dates.")]


def test_no_job_that_masks_a_name_hands_on_what_could_hold_it():
    # Review of #1700: a job that masks the private names (families.py
    # names with no --unmasked) has no output but digits.
    for wf in ("autopilot.yml", "autopilot-sweep.yml"):
        for name, job in workflow(wf)["jobs"].items():
            runs = [s.get("run") or "" for s in job.get("steps") or []]
            masks = any("add-mask" in r or ("families.py names" in r and "--unmasked" not in r) for r in runs)
            if masks:
                assert set(job.get("outputs") or {}) <= {"rate-limited"}, (wf, name, job.get("outputs"))


FAKE_SPLIT = """import json, os, sys
cmd = sys.argv[1]
if cmd == "after":
    print("open")
elif cmd == "open":
    print(json.dumps({"refused": "P2's text names a private repository of the family as code: nothing opens"}))
    sys.exit(3)
elif cmd == "whole":
    open(os.environ["FAKE_WHY"], "w").write(os.environ.get("WHY", ""))
"""


def test_a_refused_public_text_is_said_on_the_board_when_coded_whole(tmp_path):
    # Review of #1700: split.py open refuses a public text (exit 3); the
    # PRD is not coded whole in silence: the board's reason says which
    # text and why, never the private name.
    scripts = central(tmp_path)
    (scripts / "split.py").unlink()
    (scripts / "split.py").write_text(FAKE_SPLIT, encoding="utf-8")
    (tmp_path / "temp").mkdir(parents=True, exist_ok=True)
    (tmp_path / "temp" / "family.json").write_text(json.dumps(FAMILY), encoding="utf-8")
    (tmp_path / "log.jsonl").write_text("")
    s = step("autopilot.yml", "The parts opened, or the issue coded whole", job="parts")
    ran = run(s, tmp_path, central=False, stubs={"gh": "exit 0"},
              env={"GH_TOKEN": "t", "SWEEP_TOKEN": "s", "NUMBER": "7", "PROPOSAL_JSON": "{}", "WHY3": "", "LOST": "",
                   "RATE_LIMITED": "", "SPLIT_RESULT": "success", "SPLIT": "propose", "FAMILY_READ": "yes", "FAMILY_VIEW": "",
                   "FAKE_LOG": str(tmp_path / "log.jsonl"), "FAKE_WHY": str(tmp_path / "why")})
    assert ran.code == 0, ran.stdout + ran.stderr
    why = (tmp_path / "why").read_text()
    assert why == "coded whole: P2's text names a private repository of the family as code: nothing opens", why
    assert "vault" not in why


def test_a_private_reopen_mints_the_parts_token_over_its_records_parts_alone(tmp_path, monkeypatch, capsys):
    # Review of #1700: a private split left half open reopens from its
    # record; the record is read first, with a token that only reads its
    # home, and the parts' token covers the repositories its parts name,
    # no wider; only a record that names none falls back to the family.
    import importlib.util
    spec = importlib.util.spec_from_file_location("split_reopen_scope", SPLIT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    fam = {"members": family("o/r", "o/vault", "o/lib", "o/keys", private=("o/vault", "o/keys")), "tickets": ""}
    (tmp_path / "family.json").write_text(json.dumps(fam), encoding="utf-8")
    seen = {}
    record = {"decided": "opening", "origin": "o/r#7", "proposal": {"parts": [{"id": "P1", "repo": "o/vault"}, {"id": "P2", "repo": "o/r"}]}}

    def gh_io(repo, number, home=""):
        seen["home"] = home
        return {"record_split": lambda: (seen.update(token=os.environ.get("GH_TOKEN")), record)[1]}
    monkeypatch.setattr(mod, "board_get", lambda r, n: {"split": {"decided": "opening", "private": True}})
    monkeypatch.setattr(mod, "_gh_io", gh_io)
    monkeypatch.setenv("FAMILY", str(tmp_path / "family.json"))
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("NUMBER", "7")
    monkeypatch.setenv("GH_TOKEN", "bot")
    monkeypatch.setenv("RECORD_TOKEN", "record")
    monkeypatch.delenv("PROPOSAL", raising=False)
    assert mod.main(["record-home"]) == 0
    assert capsys.readouterr().out.strip() == ".families"
    assert mod.main(["repos"]) == 0
    assert capsys.readouterr().out.strip() == ".families,vault"
    assert seen == {"home": "o/.families", "token": "record"} and os.environ["GH_TOKEN"] == "bot"
    # A record that names no part: the family, as before.
    record = {"decided": "opening", "origin": "o/r#7"}
    assert mod.main(["repos"]) == 0
    assert capsys.readouterr().out.strip() == ".families,keys,lib,vault"
    # A record that cannot be read opens nothing (exit 2).
    monkeypatch.setattr(mod, "_gh_io", lambda *a: {"record_split": lambda: (_ for _ in ()).throw(RuntimeError("gh: 502"))})
    assert mod.main(["repos"]) == 2
    # The token that reads it only reads, over the record's home alone.
    w = token("parts", "famrecord")
    assert {k: v for k, v in w.items() if k.startswith("permission-")} == {"permission-contents": "read", "permission-issues": "read"}
    assert w["repositories"] == "${{ steps.famhome.outputs.record }}"
    assert step("autopilot.yml", "famrepos", job="parts")["env"]["RECORD_TOKEN"] == "${{ steps.famrecord.outputs.token }}"
