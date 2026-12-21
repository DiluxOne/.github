"""#1459 C2: on an accepted issue that G1 found incomplete, the rewrite with
a decider's answers is sealed again (how `answer`, the comment's URL)
before the body is edited, so the `unseal` run of that edit reads it as
sealed and `accepted` stays; then the fit check, with an enough verdict,
takes `incomplete` off, never adds `awaiting-acceptance`, leaves `accepted`
and starts the autopilot (`autopilot:continue`). With gaps, its G1 comment
says the answers go in one comment.

Driven through issue-accepted.yml's steps with a stub `gh`, the receipts
branch read from a fixture."""
import importlib.util
import json
import os
import subprocess
from pathlib import Path

from steps import ROOT, run, step

WF = "issue-accepted.yml"
PRD = ("### Problem\n\nThe board does not say who owns a file.\n\n### Scope\n\n- Show each file's owner on the board.\n\n"
       "### Out of scope\n\nNothing.\n\n### Acceptance criteria\n\n"
       "C1: Given a file with an owner recorded, when the board is built, then it shows that owner.\n\n### Criticality\n\nNormal\n")
NEW = PRD.replace("- Show each file's owner on the board.\n",
                  "- Show each file's owner on the board.\n- A file's owner is its first code owner in CODEOWNERS.\n")
URL = "https://github.com/o/r/issues/5#issuecomment-30"
FIT = "<!-- dx-g1 -->\n<!-- dx-fit: " + "0" * 64 + " -->\n**Issue incomplete (G1):** ...\n"


def receipts():
    spec = importlib.util.spec_from_file_location("receipts_1459", ROOT / "scripts" / "receipts.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def seals(fx):
    return sorted(p.name for p in (Path(fx) / "issues" / "5").glob("prd-*.json"))


def setup(tmp_path, accepted=True, edit_fails=False, labels="accepted incomplete"):
    tmp_path.mkdir(parents=True, exist_ok=True)
    fx = tmp_path / "receipts"
    (fx / "issues" / "5").mkdir(parents=True)
    if accepted:
        first = receipts().seal(5, PRD, "boss", "abc", "2026-01-01T00:00:00Z")
        (fx / "issues" / "5" / "prd-2026-01-01T00:00:00Z.json").write_text(json.dumps(first), encoding="utf-8")
    edit = 'exit 1' if edit_fails else 'ls "$RECEIPTS_FIXTURE/issues/5" | wc -l > "$DX_SEALS_AT_EDIT"; cp "${@: -1}" "$DX_EDITED"'
    gh = f"""
case "$*" in
  *"/labels"*) printf '%s\n' $DX_LABELS ;;
  *"/comments --paginate"*) ;;
  "issue edit 5 --repo o/r --body-file "*) {edit} ;;
esac
"""
    files = {"../temp/body.md": PRD, "../temp/fit.md": FIT}
    env = {"GH_TOKEN": "t", "NUMBER": "5", "LOGIN": "boss", "OUT": json.dumps({"body": NEW}), "ACCEPTED": "true" if accepted else "false",
           "COMMENT_URL": URL, "LABEL": "accepted", "DX_LABELS": labels, "DX_BOT_APP": "dilux-bot", "RECEIPTS_FIXTURE": str(fx), "ISSUE_TYPE": "Feature",
           "DX_EDITED": str(tmp_path / "edited.md"), "DX_SEALS_AT_EDIT": str(tmp_path / "seals-at-edit")}
    return gh, env, fx, files


def test_the_rewrite_is_sealed_before_the_body_is_edited(tmp_path):
    gh, env, fx, files = setup(tmp_path)
    ran = run(step(WF, "shaped", job="shape"), tmp_path, stubs={"gh": gh}, env=env, files=files)
    assert ran.code == 0, ran.stdout + ran.stderr
    edited = (tmp_path / "edited.md").read_text(encoding="utf-8")
    assert "first code owner in CODEOWNERS" in edited
    # Two seals already when the body was edited: the new one came first.
    assert (tmp_path / "seals-at-edit").read_text().strip() == "2"
    names = seals(fx)
    new = json.loads((Path(fx) / "issues" / "5" / names[-1]).read_text(encoding="utf-8"))
    assert (new["how"], new["accepted_by"], new["answer"]) == ("answer", "boss", URL)
    got = subprocess.run(["python3", str(ROOT / "scripts" / "receipts.py"), "verify-prd"], capture_output=True, text=True,
                         env={**os.environ, "RECEIPTS_FIXTURE": str(fx), "GITHUB_REPOSITORY": "o/r", "NUMBER": "5", "BODY": str(tmp_path / "edited.md")})
    assert got.stdout.strip() == "match", got.stdout + got.stderr
    # The acceptance is never taken off by the rewrite.
    assert not any("accepted" in c for c in ran.of("gh") if "--remove-label" in c)
    assert ran.output.get("fit") == "true"


def test_a_failed_edit_puts_the_previous_seal_back(tmp_path):
    gh, env, fx, files = setup(tmp_path, edit_fails=True)
    ran = run(step(WF, "shaped", job="shape"), tmp_path, stubs={"gh": gh}, env=env, files=files)
    assert ran.code == 1, ran.stdout + ran.stderr
    names = seals(fx)
    assert len(names) == 3, names
    back = json.loads((Path(fx) / "issues" / "5" / names[-1]).read_text(encoding="utf-8"))
    assert back["restored"] == "2026-01-01T00:00:00Z"
    said = [c for c in ran.of("gh") if c[:2] == ["issue", "comment"]]
    assert len(said) == 1 and "sealed again as it was" in said[0][-1]


# The fit check: GitHub as test_prd_fit_missing_data.py stands it in.
GH = r"""
case "$*" in
  *graphql*) echo "2026-01-01T00:00:00Z" ;;
  *"/labels"*) printf '%s\n' $DX_LABELS ;;
  *dx-g1*) ;;
  *"/comments"*) echo "[]" ;;
  "api repos/o/r/issues/5 --jq .body // \"\"") cat "$DX_BODY" ;;
  *"issues?state=open"*) echo '[]' ;;
esac
"""


def fit(tmp_path, out, accepted="true", labels="accepted incomplete"):
    body = tmp_path / "body.md"
    body.write_text(NEW, encoding="utf-8")
    ran = run(step(WF, "apply", job="fit"), tmp_path, stubs={"gh": GH}, env={
        "GH_TOKEN": "t", "NUMBER": "5", "OUT": json.dumps(out), "ACCEPTED": accepted, "RUN_URL": "https://github.com/o/r/actions/runs/100",
        "DX_BOT_APP": "dilux-bot", "DX_BODY": str(body), "LABEL": "accepted", "DX_LABELS": labels})
    assert ran.code == 0, ran.stdout + ran.stderr
    calls = ran.of("gh")
    added = [c[c.index("--add-label") + 1] for c in calls if "--add-label" in c]
    removed = [c[c.index("--remove-label") + 1] for c in calls if "--remove-label" in c]
    return ran, calls, added, removed


def test_enough_on_an_accepted_issue_keeps_it_and_starts(tmp_path):
    ran, calls, added, removed = fit(tmp_path, {"enough": True, "gaps": [], "dependencies": []})
    assert "incomplete" in removed and "accepted" not in removed, calls
    assert not any("awaiting-acceptance" in a for a in added), calls
    assert "autopilot:continue" in added, calls


def test_gaps_on_an_accepted_issue_ask_for_one_comment(tmp_path):
    gap = {"enough": False, "dependencies": [],
           "gaps": [{"criterion": "C1", "missing": "the owner", "question": "Where?", "proposal": "CODEOWNERS"}]}
    ran, calls, added, removed = fit(tmp_path, gap)
    assert "incomplete" in added and "autopilot:continue" not in added and "accepted" not in removed, calls
    comments = [c[c.index("--body") + 1] for c in calls if c[:2] == ["issue", "comment"] and "--body" in c]
    assert len(comments) == 1, calls
    assert "Answer these in one comment (someone who decides here)" in comments[0]
    assert "seals it again" in comments[0] and "for a maintainer to read before accepting it" not in comments[0]
