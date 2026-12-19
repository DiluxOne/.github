"""#1347 C6: only a decider's answer, written by the engine, keeps the
acceptance. A comment by anyone else writes and seals nothing, and an edit
of the accepted PRD by anyone else, or of anything the answer does not
cover, no longer matches the seal and takes the acceptance off, as before
(the `unseal` job), after an answer's seal too."""
import importlib.util
import json
from pathlib import Path

from steps import ROOT, run, step

WF = "issue-accepted.yml"
PRD = ("### Problem\n\nThe board does not say who owns a file.\n\n### Scope\n\n- Show each file's owner on the board.\n\n"
       "### Out of scope\n\nNothing.\n\n### Acceptance criteria\n\n"
       "C1: Given a file with an owner, when the board is built, then it shows that owner.\n\n### Criticality\n\nNormal\n")
URL = "https://github.com/o/r/issues/5#issuecomment-30"
ANSWER = "The owner is the first code owner in CODEOWNERS."

GH = r"""
case "$*" in
  *"/comments --paginate"*) cat "$DX_COMMENTS" ;;
  "api repos/o/r/issues/5 --jq .body // \"\"") cat "$DX_BODY" ;;
  "issue edit 5 --repo o/r --body-file "*) cp "${@: -1}" "$DX_EDITED" ;;
  "pr list "*) ;;
  "issue view 5 "*) cat "$DX_BODY" ;;
esac
"""


def receipts():
    spec = importlib.util.spec_from_file_location("receipts_c6", ROOT / "scripts" / "receipts.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def setup(tmp_path, login):
    tmp_path.mkdir(parents=True, exist_ok=True)
    fx = tmp_path / "receipts"
    (fx / "issues" / "5").mkdir(parents=True)
    sealed = receipts().seal(5, PRD, "boss", "abc", "2026-01-01T00:00:00Z")
    (fx / "issues" / "5" / "prd-2026-01-01T00:00:00Z.json").write_text(json.dumps(sealed), encoding="utf-8")
    (tmp_path / "body.md").write_text(PRD, encoding="utf-8")
    comments = [{"id": 10, "login": "dilux-bot[bot]", "type": "Bot", "body": "<!-- dx-autopilot-stop -->\nWhere is a file's owner recorded?"},
                {"id": 30, "login": login, "type": "User", "body": ANSWER}]
    (tmp_path / "comments.json").write_text(json.dumps(comments), encoding="utf-8")
    deciders, org = tmp_path / "deciders.json", tmp_path / "org.yml"
    deciders.write_text(json.dumps({"roles": {"boss": "admin", "mallory": "read"}, "codeowners": None, "files": []}), encoding="utf-8")
    org.write_text("{}\n", encoding="utf-8")
    return fx, {"GH_TOKEN": "t", "NUMBER": "5", "LOGIN": login, "COMMENT_ID": "30", "COMMENT_URL": URL, "COMMENT_BODY": ANSWER,
                "DX_BOT_APP": "dilux-bot", "DX_COMMENTS": str(tmp_path / "comments.json"), "DX_BODY": str(tmp_path / "body.md"),
                "DX_EDITED": str(tmp_path / "edited.md"), "RECEIPTS_FIXTURE": str(fx), "ISSUE_TYPE": "Feature",
                "DECIDERS_FIXTURE": str(deciders), "DX_ORG_YML": str(org), "DX_REPOS_YML": str(org),
                "EDITS_JSON": "[]", "LABEL": "accepted"}


def answered(tmp_path, login):
    fx, env = setup(tmp_path, login)
    ran = run(step(WF, "answer", job="answer"), tmp_path, stubs={"gh": GH}, env=env)
    assert ran.code == 0, ran.stdout + ran.stderr
    return fx, env, ran


def unsealed(tmp_path, env, body, sender):
    ran = run(step(WF, "Take the acceptance off and say what changed", job="unseal"), tmp_path, stubs={"gh": GH},
              env={**env, "BODY_TEXT": body, "SENDER": sender})
    assert ran.code == 0, ran.stdout + ran.stderr
    return ["issue", "edit", "5", "--repo", "o/r", "--remove-label", "accepted"] in ran.of("gh")


def test_anyone_elses_comment_writes_and_seals_nothing(tmp_path):
    fx, _, ran = answered(tmp_path, "mallory")
    assert sorted(p.name for p in (Path(fx) / "issues" / "5").glob("prd-*.json")) == ["prd-2026-01-01T00:00:00Z.json"]
    assert not (tmp_path / "edited.md").exists()
    assert not any(c[:2] == ["issue", "edit"] for c in ran.of("gh"))


def test_another_edit_after_the_answer_takes_the_acceptance_off(tmp_path):
    _, env, _ = answered(tmp_path / "answer", "boss")
    resealed = (tmp_path / "answer" / "edited.md").read_text(encoding="utf-8")
    # The engine's own edit stands.
    assert not unsealed(tmp_path / "engine", env, resealed, "dilux-bot[bot]")
    # Anything the answer does not cover, by anyone: withdrawn, as today.
    other = resealed.replace("The board does not say who owns a file.", "The board must also say who reviewed a file.")
    assert unsealed(tmp_path / "other", env, other, "mallory")
    # The answer's own line, edited by someone else: withdrawn too.
    reworded = resealed.replace("the first code owner", "every code owner")
    assert unsealed(tmp_path / "reworded", env, reworded, "boss")
