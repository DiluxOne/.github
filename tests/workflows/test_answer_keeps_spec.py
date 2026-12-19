"""#1384 C1: the `answer` job of issue-accepted.yml builds the body it
writes from the body read again right before each edit try, never from the
copy it read before the seal: a Spec the continue appended meanwhile
(`### Spec:` sections, autopilot.py append_section) is kept, and the PRD
part of what it writes is the one it sealed. When the PRD itself changed
meanwhile, nothing is edited, the seal it replaced is put back and the
issue says so.

Driven through the job's step with a stub `gh` whose body read returns the
PRD at the first read and a later body at every read after it."""
import json
from pathlib import Path

from steps import run, step
from test_answer_reseals_prd import PRD, URL, WF, receipts, seals, setup

SPEC = ("\n### Spec: approach\n\nThe owner is read from CODEOWNERS.\n\n### Spec: files\n\n- scripts/board.py\n\n"
        "### Spec: tests\n\n- C1 → tests/test_board.py\n")

# The first body read returns DX_BODY; every read after it returns DX_LATER.
GH = r"""
case "$*" in
  *"/comments --paginate"*) cat "$DX_COMMENTS" ;;
  "api repos/o/r/issues/5 --jq .body // \"\"")
    if [ -f "$DX_READ" ]; then cat "$DX_LATER"; else touch "$DX_READ"; cat "$DX_BODY"; fi ;;
  "issue edit 5 --repo o/r --body-file "*) cp "${@: -1}" "$DX_EDITED" ;;
esac
"""


def arrange(tmp_path, later):
    _, env, fx = setup(tmp_path)
    (tmp_path / "later.md").write_text(later, encoding="utf-8")
    env = {**env, "DX_LATER": str(tmp_path / "later.md"), "DX_READ": str(tmp_path / "read-once")}
    return env, fx


def test_a_spec_appended_meanwhile_is_kept(tmp_path):
    env, fx = arrange(tmp_path, PRD + SPEC)
    ran = run(step(WF, "answer", job="answer"), tmp_path, stubs={"gh": GH, "sleep": ""}, env=env)
    assert ran.code == 0, ran.stdout + ran.stderr
    edited = (tmp_path / "edited.md").read_text(encoding="utf-8")
    assert f"- Answered by @boss ({URL}): The owner is the first code owner in CODEOWNERS." in edited
    for heading in ("### Spec: approach", "### Spec: files", "### Spec: tests"):
        assert heading in edited, edited
    names = seals(fx)
    assert len(names) == 2, names
    new = json.loads((Path(fx) / "issues" / "5" / names[-1]).read_text(encoding="utf-8"))
    assert (new["how"], new["prd_sha256"]) == ("answer", receipts().prd_hash(edited))


def test_a_prd_edited_meanwhile_is_not_written_over(tmp_path):
    other = PRD.replace("- Show each file's owner on the board.", "- Show each file's owner and its age on the board.")
    env, fx = arrange(tmp_path, other)
    ran = run(step(WF, "answer", job="answer"), tmp_path, stubs={"gh": GH, "sleep": ""}, env=env)
    assert not (tmp_path / "edited.md").exists(), ran.stdout + ran.stderr
    assert not any(c[:2] == ["issue", "edit"] for c in ran.of("gh"))
    names = seals(fx)
    assert len(names) == 3, names
    back = json.loads((Path(fx) / "issues" / "5" / names[-1]).read_text(encoding="utf-8"))
    assert (back.get("how"), back["accepted_by"], back["restored"]) == (None, "boss", "2026-01-01T00:00:00Z")
    said = [c for c in ran.of("gh") if c[:2] == ["issue", "comment"]]
    assert len(said) == 1, said
    assert "was not written into the accepted PRD" in said[0][-1]
    assert "changed" in said[0][-1] and "sealed again as it was" in said[0][-1]


# An edit that lands but reports failure the first time: every later read
# returns what it wrote.
GH_LANDED = r"""
case "$*" in
  *"/comments --paginate"*) cat "$DX_COMMENTS" ;;
  "api repos/o/r/issues/5 --jq .body // \"\"")
    if [ -f "$DX_READ" ]; then cat "$DX_LATER"; else touch "$DX_READ"; cat "$DX_BODY"; fi ;;
  "issue edit 5 --repo o/r --body-file "*)
    cp "${@: -1}" "$DX_EDITED"; cp "${@: -1}" "$DX_LATER"
    if [ -f "$DX_READ.edit" ]; then exit 0; fi; touch "$DX_READ.edit"; exit 1 ;;
esac
"""


def test_a_retry_after_an_edit_that_landed_adds_no_second_answer(tmp_path):
    env, fx = arrange(tmp_path, PRD + SPEC)
    ran = run(step(WF, "answer", job="answer"), tmp_path, stubs={"gh": GH_LANDED, "sleep": ""}, env=env)
    assert ran.code == 0, ran.stdout + ran.stderr
    edited = (tmp_path / "edited.md").read_text(encoding="utf-8")
    assert edited.count("- Answered by @boss") == 1, edited
    assert "### Spec: tests" in edited, edited
    names = seals(fx)
    assert len(names) == 2, names
    new = json.loads((Path(fx) / "issues" / "5" / names[-1]).read_text(encoding="utf-8"))
    assert (new["how"], new["prd_sha256"]) == ("answer", receipts().prd_hash(edited))
    said = [c for c in ran.of("gh") if c[:2] == ["issue", "comment"]]
    assert len(said) == 1 and "now the last line of its Scope" in said[0][-1], said
